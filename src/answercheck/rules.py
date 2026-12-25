"""Checks that need no AI: words an answer must or must not contain."""

from __future__ import annotations

import re


def check_words(answer: str, include: list[list[str]], exclude: list[str]) -> list[str]:
    """Returns the problems found, so an empty list means the answer passed."""
    text = _tidy(answer)
    problems = [f"Does not mention {' or '.join(f'“{w}”' for w in group)}." for group in include if not any(_has(text, w) for w in group)]
    return problems + [f"Mentions “{w}”." for w in exclude if _has(text, w)]


def _tidy(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(r"(?<=\d)\s+%", "%", text))


def _has(text: str, word: str) -> bool:
    # A whole word or number: "no" is not in "know", and "95%" is not in "195%" or "3.95%".
    return re.search(rf"(?<!\w)(?<!\d[.,]){re.escape(_tidy(word))}(?!\w)(?![.,]\d)", text) is not None
