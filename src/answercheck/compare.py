"""Is the new version better, or did it just get lucky?

Both versions answer the same questions, so only the questions whose result changed say anything. If the
versions were equally good, each change would be as likely to go one way as the other. The chance of a gap
this big under that assumption is what decides the verdict.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass, field

LUCK = 0.05
COUNT_UP_TO = 14  # with more changes than this, sample the possibilities instead of listing them all


@dataclass(frozen=True)
class Comparison:
    verdict: str  # "better", "worse" or "too close to call"
    change: float  # difference in the share of right answers
    chance: float  # chance of a gap at least this big if the versions were equally good
    compared: int
    skipped: int  # questions only one of the versions answered
    fell: list[str] = field(default_factory=list)
    rose: list[str] = field(default_factory=list)


def compare_scores(old: dict[str, float], new: dict[str, float], *, seed: int = 7) -> Comparison:
    """Each score is the share of tries a question was answered right, from 0 to 1."""
    shared = [q for q in old if q in new]
    if not shared:
        raise ValueError("The two runs have no questions in common, so they cannot be compared.")
    gaps = {q: new[q] - old[q] for q in shared if abs(new[q] - old[q]) > 1e-9}
    chance = _chance(list(gaps.values()), seed)
    total = sum(gaps.values())
    verdict = "too close to call" if chance >= LUCK else "better" if total > 0 else "worse"
    return Comparison(
        verdict=verdict,
        change=total / len(shared),
        chance=chance,
        compared=len(shared),
        skipped=len(old.keys() ^ new.keys()),
        fell=[q for q, gap in gaps.items() if gap < 0],
        rose=[q for q, gap in gaps.items() if gap > 0],
    )


def _chance(gaps: list[float], seed: int) -> float:
    if not gaps:
        return 1.0
    seen = abs(sum(gaps)) - 1e-9
    if len(gaps) <= COUNT_UP_TO:
        flips = itertools.product((1, -1), repeat=len(gaps))
        return sum(abs(sum(s * g for s, g in zip(signs, gaps))) >= seen for signs in flips) / 2 ** len(gaps)
    rng, tries = random.Random(seed), 20_000
    hits = sum(abs(sum(g if rng.random() < 0.5 else -g for g in gaps)) >= seen for _ in range(tries))
    return (hits + 1) / (tries + 1)
