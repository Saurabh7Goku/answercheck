"""Turns a run and a person's marks into the numbers people read."""

from __future__ import annotations

import statistics
from dataclasses import asdict

from .compare import compare_scores
from .marks import Marks, answer_key
from .suite import KINDS
from .trust import trusted_score

TOO_MANY_FAILED = 0.1


def summarise(run: dict, marks: Marks) -> dict:
    results = run["results"]
    answered = [r for r in results if r["error"] is None]
    judged = [r for r in answered if r["right"] is not None]
    by_person = {id(r): m for r in answered if (m := marks.get(answer_key(r))) is not None}
    left_to_judge = [r for r in judged if id(r) not in by_person]

    # Asking the same question three times is not the same as asking three questions.
    repeats = run["repeats"]
    agreement = marks.agreement(run["judge"]["fingerprint"])
    score = trusted_score(
        sum(r["right"] for r in left_to_judge) / repeats,
        len(left_to_judge) / repeats,
        agreement,
        person_right=sum(by_person.values()) / repeats,
        person_total=len(by_person) / repeats,
    )
    finals = {id(r): by_person.get(id(r), r["right"]) for r in answered}
    seconds = sorted(r["seconds"] for r in answered)
    return {
        "questions": len({r["id"] for r in results}),
        "answers": len(results),
        "failed": len(results) - len(answered),
        "too_many_failed": len(results) - len(answered) > len(results) * TOO_MANY_FAILED,
        "unmarked": sum(f is None for f in finals.values()),
        "raw": {"right": sum(r["right"] for r in judged), "marked": len(judged)},
        "person": {"right": sum(by_person.values()), "marked": len(by_person)},
        "agreement": asdict(agreement) | {"right": agreement.right, "wrong": agreement.wrong, "total": agreement.total, "rate": agreement.rate, "problem": agreement.problem()},
        "score": asdict(score),
        "kinds": [
            {"kind": kind, "label": label, "right": sum(f is True for f in own), "marked": sum(f is not None for f in own)}
            for kind, label in KINDS.items()
            if (own := [finals[id(r)] for r in answered if r["kind"] == kind])
        ],
        "found_passage": _share(answered, "found_passage"),
        "offered_page": _share(answered, "offered_page"),
        "seconds": {"typical": statistics.median(seconds), "slowest": seconds[-1]} if seconds else None,
        "critical": sorted({r["id"] for r in answered if r["critical"] and r["problems"]}),
        "per_question": _per_question(answered, finals),
    }


def compare_runs(old: dict, new: dict, marks: Marks) -> dict:
    """Compares only questions that were worded the same in both runs, and marks both sides the same way."""
    tries: list[dict[tuple[str, str], list[dict]]] = [{}, {}]
    for side, run in zip(tries, (old, new)):
        for r in run["results"]:
            if r["error"] is None:
                side.setdefault((r["id"], r["fingerprint"]), []).append(r)

    scores: list[dict] = [{}, {}]
    for question in tries[0].keys() & tries[1].keys():
        both = [side[question] for side in tries]
        # Correcting the judge on one version only would tilt the result, so a person decides on both or neither.
        by_person = all(marks.get(answer_key(r)) is not None for own in both for r in own)
        verdicts = [[marks.get(answer_key(r)) if by_person else r["right"] for r in own if by_person or r["right"] is not None] for own in both]
        if all(verdicts):
            for side, own in zip(scores, verdicts):
                side[question[0]] = sum(own) / len(own)

    order = [r["id"] for r in new["results"]]
    c = asdict(compare_scores(*(dict(sorted(side.items(), key=lambda s: order.index(s[0]))) for side in scores)))
    asked = {r["id"] for run in (old, new) for r in run["results"]}
    return c | {"skipped": len(asked) - c["compared"], "old": old["name"], "new": new["name"], "same_judge": old["judge"] == new["judge"]}


def _per_question(answered: list[dict], finals: dict[int, bool | None]) -> dict[str, float]:
    tries: dict[str, list[bool]] = {}
    for r in answered:
        if finals[id(r)] is not None:
            tries.setdefault(r["id"], []).append(finals[id(r)])
    return {q: sum(t) / len(t) for q, t in tries.items()}


def _share(answered: list[dict], name: str) -> dict | None:
    known = [r[name] for r in answered if r[name] is not None]
    return {"yes": sum(known), "of": len(known)} if known else None
