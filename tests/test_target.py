import pytest

from answercheck.suite import Target
from answercheck.target import TargetError, ask

SAY = [{"role": "user", "content": "Hi"}]


def test_reads_the_answer_and_what_it_was_based_on(serve):
    seen = {}

    def reply(body, headers):
        seen.update(body=body, header=headers["x-answercheck"])
        return 200, {"content": "Hello", "action": {"target": "contact"}, "trace": {"passages": [{"id": "p1", "title": "T", "text": "Body"}], "facts": "A --uses--> B"}}

    t = Target(url=serve(reply), headers={"x-answercheck": "1"}, answer="content", passages="trace.passages", facts="trace.facts", page="action.target")
    r = ask(t, SAY)
    assert (r.answer, r.page, r.facts) == ("Hello", "contact", "A --uses--> B")
    assert r.passages == [{"id": "p1", "title": "T", "text": "Body"}]
    assert r.seconds >= 0 and seen == {"body": {"messages": SAY}, "header": "1"}


def test_missing_extras_are_fine(serve):
    r = ask(Target(url=serve(lambda b, h: (200, {"content": "Hello", "action": None}))), SAY)
    assert r.passages is None and r.page is None


@pytest.mark.parametrize(
    "status, body, message",
    [
        (500, {"error": "The assistant is unavailable right now."}, "500.*unavailable right now"),
        (200, "<html>", "not JSON"),
        (200, {"reply": "Hi"}, "no “content”"),
        (200, {"content": "  "}, "empty"),
    ],
)
def test_failures_are_reported_not_scored(serve, status, body, message):
    with pytest.raises(TargetError, match=message):
        ask(Target(url=serve(lambda b, h: (status, body))), SAY)


def test_nothing_listening():
    with pytest.raises(TargetError, match="Nothing answered"):
        ask(Target(url="http://127.0.0.1:9/chat"), SAY)


def test_secrets_come_from_the_environment(serve, monkeypatch):
    seen = {}
    url = serve(lambda b, h: (seen.update(auth=h["Authorization"]) or 200, {"content": "ok"}))
    target = Target(url=url, headers={"Authorization": "Bearer ${BOT_KEY}"})
    with pytest.raises(TargetError, match="BOT_KEY"):
        ask(target, SAY)
    monkeypatch.setenv("BOT_KEY", "abc")
    ask(target, SAY)
    assert seen["auth"] == "Bearer abc"
