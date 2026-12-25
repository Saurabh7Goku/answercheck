import json
import urllib.error
import urllib.request

import pytest

from answercheck.cli import main
from answercheck.marks import Marks, answer_key
from answercheck.marking import start_marking
from answercheck.report import write_report
from answercheck.runner import RunStopped, judge_again, run_suite
from answercheck.suite import load_suite
from answercheck.summary import compare_runs, summarise

ANSWERS = {"Q-good": "It uses Redis.", "Q-bad": "It uses Kafka.", "Q-words": "It uses LangChain.", "Q-broken": None}


@pytest.fixture
def bot(serve):
    """A chatbot with fixed answers, and a judge that dislikes Kafka."""
    answers = dict(ANSWERS)

    def chat(body, headers):
        answer = answers[body["messages"][-1]["content"]]
        if answer is None:
            return 500, {"error": "down"}
        return 200, {"content": answer, "action": {"target": "contact"}, "trace": {"passages": [{"id": "p1", "title": "One", "text": "Uses Redis."}], "facts": ""}}

    def judge(body, headers):
        ok = "Kafka" not in body["messages"][-1]["content"]
        said = {"claims": [{"claim": "c", "type": "fact", "evidence": "e", "backed": ok}], "reason": "r", "meets_expectation": ok}
        return 200, {"choices": [{"message": {"content": json.dumps(said)}}]}

    return answers, serve(chat), serve(judge)


@pytest.fixture
def suite_path(bot, suite_file):
    _, chat, judge = bot

    def write(*asks, extra=""):
        cases = "".join(
            f'[[case]]\nid = "{a}"\nkind = "fact"\nask = "{a}"\nexpect = "Says Redis."\npassages = ["p1"]\n'
            + ('exclude = ["LangChain"]\ncritical = true\n' if a == "Q-words" else 'page = ["about"]\n' if a == "Q-bad" else "")
            for a in asks
        )
        return suite_file(f'name = "Bot"\n[target]\nurl = "{chat}"\n[judge]\nurl = "{judge}/v1"\nmodel = "m"\n{cases}{extra}')

    return write


def test_a_run_keeps_wrong_failed_and_unmarked_apart(suite_path):
    run = run_suite(load_suite(suite_path("Q-good", "Q-bad", "Q-words", "Q-broken")), "first")
    good, bad, words, broken = run["results"]
    assert [r["right"] for r in run["results"]] == [True, False, False, None]
    assert "500" in broken["error"] and broken["verdict"] is None
    assert words["problems"] == ["Mentions “LangChain”."] and words["verdict"] is None
    assert good["found_passage"] is True and good["offered_page"] is None and bad["offered_page"] is False


def test_a_run_never_stores_header_values(suite_file, bot, monkeypatch):
    _, chat, judge = bot
    monkeypatch.setenv("SECRET", "hunter2")
    path = suite_file(f'[target]\nurl = "{chat}"\nheaders = {{ Authorization = "Bearer ${{SECRET}}" }}\n[judge]\nurl = "{judge}/v1"\nmodel = "m"\n[[case]]\nid = "a"\nkind = "fact"\nask = "Q-good"\nexpect = "x"')
    text = json.dumps(run_suite(load_suite(path), "x"))
    assert "hunter2" not in text and "Authorization" not in text


def test_a_dead_chatbot_stops_the_run_early(suite_path, bot):
    answers, *_ = bot
    answers.update({k: None for k in answers})
    with pytest.raises(RunStopped, match="down"):
        run_suite(load_suite(suite_path("Q-good", "Q-bad", "Q-words", "Q-broken")), "x")


def test_a_dead_judge_leaves_answers_unmarked(suite_path):
    path = suite_path("Q-good")
    text = path.read_text(encoding="utf-8")
    judge_url = text.split("[judge]\nurl = \"")[1].split('"')[0]
    path.write_text(text.replace(judge_url, "http://127.0.0.1:9/v1"), encoding="utf-8")
    result = run_suite(load_suite(path), "x")["results"][0]
    assert result["right"] is None and "Nothing answered" in result["judge_error"] and result["answer"]


def test_marks_override_the_judge_and_measure_it(suite_path, tmp_path):
    run = run_suite(load_suite(suite_path("Q-good", "Q-bad", "Q-words")), "x")
    marks = Marks(tmp_path / "marks.json")
    marks.set(run, answer_key(run["results"][1]), True)  # the person disagrees with the judge about Kafka
    marks = Marks(tmp_path / "marks.json")  # read back from disk
    s = summarise(run, marks)
    assert s["raw"] == {"right": 1, "marked": 3}
    assert s["person"] == {"right": 1, "marked": 1}
    assert s["agreement"]["right_miss"] == 1
    assert s["score"]["value"] is None and "Mark 29 more" in s["score"]["reason"]
    marks.set(run, answer_key(run["results"][1]), None)
    assert summarise(run, marks)["person"]["marked"] == 0


def test_marks_made_against_another_judge_do_not_measure_this_one(suite_path, tmp_path):
    run = run_suite(load_suite(suite_path("Q-good")), "x")
    marks = Marks(tmp_path / "m.json")
    marks.set({**run, "judge": {**run["judge"], "fingerprint": "other"}}, answer_key(run["results"][0]), True)
    s = summarise(run, marks)
    assert s["person"]["marked"] == 1 and s["agreement"]["total"] == 0


def test_repeats_do_not_pretend_to_be_more_questions(suite_path, tmp_path):
    marks = Marks(tmp_path / "m.json")
    once = summarise(run_suite(load_suite(suite_path("Q-good", "Q-bad")), "x"), marks)
    thrice = summarise(run_suite(load_suite(suite_path("Q-good", "Q-bad")), "x", repeats=3), marks)
    assert thrice["answers"] == 6 and thrice["questions"] == once["questions"] == 2
    assert thrice["per_question"] == {"Q-good": 1.0, "Q-bad": 0.0}


def test_comparing_ignores_questions_that_were_rewritten(suite_path, tmp_path):
    old = run_suite(load_suite(suite_path("Q-good", "Q-bad")), "old")
    new = json.loads(json.dumps(old))
    new["results"][1]["fingerprint"] = "changed"
    c = compare_runs(old, new, Marks(tmp_path / "m.json"))
    assert c["compared"] == 1 and c["skipped"] == 1 and c["verdict"] == "too close to call"


def test_the_command_line_from_run_to_report(suite_path, tmp_path, capsys, monkeypatch, bot):
    monkeypatch.chdir(tmp_path)
    path = str(suite_path("Q-good", "Q-bad"))
    assert main(["run", path, "--name", "one"]) == 0
    assert main(["run", path, "--name", "one"]) == 2  # never overwrites a run by accident
    assert "already" in capsys.readouterr().err
    assert main(["run", path, "--name", "two"]) == 0
    assert main(["compare", "one", "two"]) == 0
    assert "Too close to call" in capsys.readouterr().out
    assert main(["report", "two", "--against", "one"]) == 0
    assert (tmp_path / "reports" / "two.html").exists()


def test_a_broken_critical_question_blocks_the_release(suite_path, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = str(suite_path("Q-good", "Q-words"))
    assert main(["run", path, "--name", "one"]) == 1
    assert "Q-words" in capsys.readouterr().out
    assert main(["compare", "one", "one"]) == 1


def test_too_many_failed_requests_is_not_a_pass(suite_path, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["run", str(suite_path("Q-good", "Q-broken")), "--name", "one"]) == 2
    assert "1 of 2" in capsys.readouterr().out


def test_mistakes_on_the_command_line_are_short(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["report", "nope"]) == 2
    err = capsys.readouterr().err
    assert "nope" in err and "Traceback" not in err


def test_text_in_an_answer_cannot_break_out_of_the_report(suite_path, tmp_path, bot):
    bot[0]["Q-good"] = "Redis </script><img src=x onerror=alert(1)><!--"
    run = run_suite(load_suite(suite_path("Q-good")), "x")
    out = write_report(run, Marks(tmp_path / "m.json"), tmp_path / "r.html").read_text(encoding="utf-8")
    assert "</script><img" not in out and "<!--" not in out.split("<body")[1]


def test_the_marking_page_hides_the_verdict_and_saves_marks(suite_path, tmp_path):
    run = run_suite(load_suite(suite_path("Q-good", "Q-bad", "Q-broken")), "x")
    marks = Marks(tmp_path / "m.json")
    server, url = start_marking(run, marks, port=0)
    try:
        data = json.load(urllib.request.urlopen(url + "answers"))
        assert len(data["answers"]) == 2  # nothing to mark where the request failed
        assert not {"verdict", "right", "problems", "judge_error"} & set(data["answers"][0]) and data["answers"][0]["mark"] is None

        def mark(body, **headers):
            request = urllib.request.Request(url + "mark", json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
            return urllib.request.urlopen(request).status

        key = data["answers"][0]["key"]
        with pytest.raises(urllib.error.HTTPError, match="403"):  # another website cannot send marks
            mark({"key": key, "right": True})
        with pytest.raises(urllib.error.HTTPError, match="400"):
            mark({"key": "unknown", "right": True}, **{"X-AnswerCheck": "mark"})
        assert mark({"key": key, "right": True}, **{"X-AnswerCheck": "mark"}) == 204
        assert Marks(tmp_path / "m.json").get(key) is True
        with pytest.raises(urllib.error.HTTPError, match="403"):  # nor reach the page under another name
            urllib.request.urlopen(urllib.request.Request(url + "answers", headers={"Host": "evil.example"}))
    finally:
        server.shutdown()
        server.server_close()


def test_another_address_and_a_few_questions(suite_path, tmp_path, monkeypatch, serve):
    monkeypatch.chdir(tmp_path)
    other = serve(lambda b, h: (200, {"content": "Redis, from the preview."}))
    assert main(["run", str(suite_path("Q-good", "Q-bad")), "--name", "preview", "--url", other, "--only", "Q-good"]) == 0
    run = json.loads((tmp_path / "runs" / "preview.json").read_text(encoding="utf-8"))
    assert run["target"] == other and [r["answer"] for r in run["results"]] == ["Redis, from the preview."]


def test_marks_on_one_version_only_do_not_tilt_the_comparison(suite_path, tmp_path):
    old = run_suite(load_suite(suite_path("Q-good", "Q-bad")), "old")
    new = json.loads(json.dumps(old))
    new["results"][1]["answer"] = "It uses Kafka, mostly."  # judged wrong in both versions
    marks = Marks(tmp_path / "m.json")
    marks.set(new, answer_key(new["results"][1]), True)
    assert compare_runs(old, new, marks)["rose"] == []
    marks.set(old, answer_key(old["results"][1]), False)  # now a person has marked both, so that decides
    assert compare_runs(old, new, marks)["rose"] == ["Q-bad"]


def test_judging_saved_answers_again_keeps_the_marks(suite_file, suite_path, tmp_path, serve):
    path = suite_path("Q-good", "Q-bad", "Q-words", "Q-broken")
    run = run_suite(load_suite(path), "first")
    marks = Marks(tmp_path / "m.json")
    marks.set(run, answer_key(run["results"][1]), False)

    def lenient(body, headers):
        said = {"claims": [], "reason": "fine", "meets_expectation": True}
        return 200, {"choices": [{"message": {"content": json.dumps(said)}}]}

    text = path.read_text(encoding="utf-8").replace('model = "m"', 'model = "kinder"')
    old_judge = load_suite(path).judge.url
    suite = load_suite(suite_file(text.replace(old_judge, f"{serve(lenient)}/v1").replace(load_suite(path).target.url, "http://127.0.0.1:9/never-asked")))
    again = judge_again(suite, run)

    assert [r["answer"] for r in again["results"]] == [r["answer"] for r in run["results"]]
    assert [r["right"] for r in again["results"]] == [True, True, False, None]  # rules still count, a failure stays a failure
    assert again["judge"]["model"] == "kinder" and run["results"][1]["right"] is False
    assert marks.agreement(again["judge"]["fingerprint"]).total == 0
    marks.note(again)
    assert marks.agreement(again["judge"]["fingerprint"]).wrong_miss == 1


def test_an_answer_to_a_reworded_question_is_not_judged_again(suite_path, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = suite_path("Q-good")
    assert main(["run", str(path), "--name", "first"]) == 0
    assert main(["judge-again", "first", str(path)]) == 0
    path.write_text(path.read_text(encoding="utf-8").replace('ask = "Q-good"', 'ask = "Another question"'), encoding="utf-8")
    assert main(["judge-again", "first", str(path)]) == 2
    assert "Q-good" in capsys.readouterr().err
