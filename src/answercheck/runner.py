"""Puts every question to the chatbot and marks the answers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from . import __version__
from .judge import JudgeError, fingerprint, judge_answer
from .rules import check_words
from .suite import Case, Suite
from .target import TargetError, ask

GIVE_UP_AFTER = 3  # failures in a row from the very start


class RunStopped(Exception):
    pass


def run_suite(suite: Suite, name: str, *, repeats: int = 1, progress: Callable[[dict, int, int], None] | None = None) -> dict:
    results, total = [], len(suite.cases) * repeats
    for attempt in range(1, repeats + 1):
        for case in suite.cases:
            result = _run_case(suite, case, attempt)
            results.append(result)
            if progress:
                progress(result, len(results), total)
            if len(results) == GIVE_UP_AFTER and all(r["error"] for r in results):
                raise RunStopped(f"The chatbot failed the first {GIVE_UP_AFTER} questions. {result['error']}")
    return {
        "answercheck": __version__,
        "suite": suite.name,
        "name": name,
        "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": suite.target.url,
        "judge": {"model": suite.judge.model, "fingerprint": fingerprint(suite.judge)},
        "repeats": repeats,
        "results": results,
    }


def judge_again(suite: Suite, run: dict, *, progress: Callable[[dict, int, int], None] | None = None) -> dict:
    """Marks a run's saved answers with the suite as it is now, without asking the chatbot anything."""
    cases, results = {c.id: c for c in suite.cases}, []
    for old in run["results"]:
        case = cases.get(old["id"])
        if case is None or (case.ask, list(case.history)) != (old["ask"], list(old["history"])):
            raise RunStopped(f"“{old['id']}” is a different question now, so its saved answer cannot be marked again.")
        result = old | {"critical": case.critical, "expect": case.expect, "fingerprint": case.fingerprint}
        results.append(result if old["error"] else _mark(suite, case, result))
        if progress:
            progress(results[-1], len(results), len(run["results"]))
    return run | {"judge": {"model": suite.judge.model, "fingerprint": fingerprint(suite.judge)}, "results": results}


def _run_case(suite: Suite, case: Case, attempt: int) -> dict:
    result = {
        "id": case.id,
        "try": attempt,
        "kind": case.kind,
        "critical": case.critical,
        "ask": case.ask,
        "history": case.history,
        "expect": case.expect,
        "fingerprint": case.fingerprint,
        "answer": None,
        "passages": None,
        "facts": None,
        "page": None,
        "seconds": None,
        "error": None,  # the chatbot failed
        "problems": [],  # rules it broke
        "verdict": None,  # what the judge said
        "judge_error": None,  # the judge failed
        "right": None,  # stays None when nobody could tell
        "found_passage": None,
        "offered_page": None,
    }
    try:
        reply = ask(suite.target, case.messages)
    except TargetError as e:
        return result | {"error": str(e)}

    result |= {"answer": reply.answer, "passages": reply.passages, "facts": reply.facts, "page": reply.page, "seconds": round(reply.seconds, 2)}
    if case.passages and reply.passages is not None:
        result["found_passage"] = any(p["id"] in case.passages for p in reply.passages)
    if case.page:
        result["offered_page"] = reply.page in case.page
    return _mark(suite, case, result)


def _mark(suite: Suite, case: Case, result: dict) -> dict:
    result = result | {"problems": check_words(result["answer"], case.include, case.exclude), "verdict": None, "judge_error": None, "right": None}
    if result["problems"]:
        return result | {"right": False}
    try:
        verdict = judge_answer(suite.judge, case, result["answer"], result["passages"], result["facts"])
    except JudgeError as e:
        return result | {"judge_error": str(e)}
    return result | {"right": verdict.right, "verdict": {"reason": verdict.reason, "meets_expectation": verdict.meets_expectation, "claims": verdict.claims, "checked_claims": verdict.checked_claims}}
