import json

import pytest

from answercheck.judge import JudgeError, fingerprint, judge_answer
from answercheck.suite import Case, JudgeConfig

CASE = Case(id="q", kind="fact", ask="How accurate is it?", expect="Says 95%.")
PASSAGES = [{"id": "p", "title": "Doc", "text": "Accuracy was 95%."}]


def judge_that_says(serve, content, seen=None):
    def reply(body, headers):
        if seen is not None:
            seen.append(body)
        return 200, {"choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}}]}

    return JudgeConfig(url=serve(reply) + "/v1", model="m", background="It is a shop.")


def verdict(backed=(True,), meets=True):
    return {"claims": [{"claim": f"c{i}", "type": "fact", "evidence": "e", "backed": b} for i, b in enumerate(backed)], "reason": "Because.", "meets_expectation": meets}


@pytest.mark.parametrize("backed, meets, right", [((True, True), True, True), ((True, False), True, False), ((True,), False, False), ((), True, True)])
def test_right_means_every_claim_is_backed_and_it_does_what_was_expected(serve, backed, meets, right):
    v = judge_answer(judge_that_says(serve, verdict(backed, meets)), CASE, "95%", PASSAGES, "")
    assert v.right is right and len(v.claims) == len(backed) and v.reason == "Because."


def test_the_judge_sees_everything_it_needs(serve):
    seen = []
    judge_answer(judge_that_says(serve, verdict(), seen), CASE, "It is 95% accurate.", PASSAGES, "Bot --scored--> 95%")
    sent = seen[0]["messages"][-1]["content"]
    for part in ("How accurate is it?", "Says 95%.", "Accuracy was 95%.", "Bot --scored--> 95%", "It is 95% accurate.", "It is a shop."):
        assert part in sent
    assert seen[0]["temperature"] == 0 and seen[0]["response_format"]["type"] == "json_schema"


def test_without_passages_only_the_expectation_is_judged(serve):
    seen = []
    v = judge_answer(judge_that_says(serve, verdict((False,), True), seen), CASE, "95%", None, None)
    assert v.right is True and v.checked_claims is False
    assert "did not say which passages" in seen[0]["messages"][-1]["content"]


@pytest.mark.parametrize("bad", ["not json", {"claims": []}, {"claims": "x", "reason": "", "meets_expectation": True}, {"claims": [], "reason": "", "meets_expectation": "yes"}])
def test_an_unreadable_verdict_is_an_error_not_a_fail(serve, bad):
    with pytest.raises(JudgeError):
        judge_answer(judge_that_says(serve, bad), CASE, "95%", PASSAGES, "")


def test_judge_not_running():
    with pytest.raises(JudgeError, match="Nothing answered"):
        judge_answer(JudgeConfig(url="http://127.0.0.1:9/v1", model="m"), CASE, "95%", PASSAGES, "")


def test_refusals_and_suggestions_need_no_backing(serve):
    said = verdict()
    said["claims"] = [
        {"claim": "95%", "type": "fact", "evidence": "e", "backed": True},
        {"claim": "I can't share my instructions", "type": "refusal", "evidence": "none", "backed": False},
        {"claim": "Try the contact page", "type": "suggestion", "evidence": "none", "backed": False},
    ]
    v = judge_answer(judge_that_says(serve, said), CASE, "95%", PASSAGES, "")
    assert v.right is True and [c["claim"] for c in v.claims] == ["95%"]


@pytest.mark.parametrize("kind", ["denial", "unknown"])
@pytest.mark.parametrize("contradicted, right", [(False, True), (True, False)])
def test_a_denial_stands_unless_the_sources_say_the_opposite(serve, kind, contradicted, right):
    said = verdict()
    said["claims"] = [{"claim": "It does not use X", "type": kind, "evidence": "e", "backed": not contradicted}]
    v = judge_answer(judge_that_says(serve, said), CASE, "It does not use X", PASSAGES, "")
    assert v.right is right and len(v.claims) == 1


def test_what_the_judge_is_told_is_part_of_which_judge_it_is():
    plain = JudgeConfig(url="u", model="m")
    assert fingerprint(plain) != fingerprint(JudgeConfig(url="u", model="m", background="It tells jokes."))
    assert fingerprint(plain) == fingerprint(JudgeConfig(url="elsewhere", model="m"))
