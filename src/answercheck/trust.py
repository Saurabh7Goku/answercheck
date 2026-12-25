"""How far can the judge's score be trusted?

A person marks some answers. Those marks show how often the judge passes a right answer and how often it
catches a wrong one. Knowing both, the judge's raw pass rate can be turned into a likely true score, with a
range that is wide when there are few marks and narrow when there are many.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass

MIN_MARKS = 30  # marks needed before the judge is measured at all
MIN_EACH = 5  # of those, how many must be right answers, and how many wrong ones
MIN_SKILL = 0.2  # 0 is a coin flip, 1 is a perfect judge


@dataclass(frozen=True)
class Agreement:
    """Marks from a person, split by whether the judge said the same."""

    right_agree: int = 0
    right_miss: int = 0  # right answer, judge said wrong
    wrong_agree: int = 0
    wrong_miss: int = 0  # wrong answer, judge said right

    @classmethod
    def from_pairs(cls, pairs: Iterable[tuple[bool, bool]]) -> Agreement:
        """Each pair is (what the person said, what the judge said)."""
        n = {(p, j): 0 for p in (True, False) for j in (True, False)}
        for person, judge in pairs:
            n[bool(person), bool(judge)] += 1
        return cls(n[True, True], n[True, False], n[False, False], n[False, True])

    @property
    def right(self) -> int:
        return self.right_agree + self.right_miss

    @property
    def wrong(self) -> int:
        return self.wrong_agree + self.wrong_miss

    @property
    def total(self) -> int:
        return self.right + self.wrong

    @property
    def rate(self) -> float | None:
        return (self.right_agree + self.wrong_agree) / self.total if self.total else None

    def problem(self) -> str | None:
        """Why these marks cannot be used yet, or None if they can."""
        if self.total < MIN_MARKS:
            return f"Mark {MIN_MARKS - self.total} more answers to find out how good the judge is."
        for name, count in (("right", self.right), ("wrong", self.wrong)):
            if count < MIN_EACH:
                return f"Only {count} of the marked answers are {name}. At least {MIN_EACH} are needed to test the judge on those."
        if self.right_agree / self.right + self.wrong_agree / self.wrong - 1 < MIN_SKILL:
            return "The judge does little better than a guess on the marked answers, so its score means nothing."
        return None


@dataclass(frozen=True)
class Score:
    raw: float | None  # the judge's pass rate, uncorrected
    value: float | None = None
    low: float | None = None
    high: float | None = None
    reason: str | None = None  # why there is no score


def trusted_score(
    judged_right: int,
    judged: int,
    agreement: Agreement,
    *,
    person_right: int = 0,
    person_total: int = 0,
    draws: int = 1500,
    seed: int = 7,
) -> Score:
    """The likely true share of right answers, with a 95% range.

    `judged` counts answers only the judge has seen. `person_*` counts answers a person marked in the same run:
    those are evidence in their own right and do not go through the judge.
    """
    raw = judged_right / judged if judged else None
    if not judged and not person_total:
        return Score(raw, reason="No answers were marked.")
    if judged and (problem := agreement.problem()):
        return Score(raw, reason=problem)

    rng = random.Random(seed)
    # Plausible judges, given the marks. The halves keep 0 mistakes in 10 from being read as "never wrong".
    judges = [
        (
            rng.betavariate(agreement.right_agree + 0.5, agreement.right_miss + 0.5),
            rng.betavariate(agreement.wrong_agree + 0.5, agreement.wrong_miss + 0.5),
        )
        for _ in range(draws if judged else 0)
    ]
    best = _log_likelihood(raw, judged_right, judged) if judged else 0.0

    # Try every possible true score, and weigh it by how well it explains what was seen.
    steps = 200
    grid = [(i + 0.5) / steps for i in range(steps)]
    weights = []
    for truth in grid:
        weight = math.exp(_log_likelihood(truth, person_right, person_total) - _log_likelihood(person_right / person_total, person_right, person_total)) if person_total else 1.0
        if judges and weight > 1e-12:
            weight *= sum(
                math.exp(_log_likelihood(truth * passes + (1 - truth) * (1 - catches), judged_right, judged) - best)
                for passes, catches in judges
            ) / len(judges)
        weights.append(weight)

    total = sum(weights)
    low, value, high = (_percentile(grid, weights, total * share) for share in (0.025, 0.5, 0.975))
    return Score(raw, value, low, high)


def _log_likelihood(p: float, hits: int, n: int) -> float:
    p = min(max(p, 1e-9), 1 - 1e-9)
    return hits * math.log(p) + (n - hits) * math.log(1 - p)


def _percentile(grid: list[float], weights: list[float], target: float) -> float:
    seen = 0.0
    for value, weight in zip(grid, weights):
        seen += weight
        if seen >= target:
            return value
    return grid[-1]
