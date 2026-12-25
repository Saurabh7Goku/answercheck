"""Asks the chatbot one question."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .http import HttpProblem, post_json
from .suite import Target


class TargetError(Exception):
    """The chatbot gave no usable answer. That is a failed request, not a wrong answer."""


@dataclass(frozen=True)
class Reply:
    answer: str
    seconds: float
    passages: list[dict] | None = None  # None when the chatbot does not say what it used
    facts: str | None = None
    page: str | None = None


def ask(target: Target, messages: list[dict[str, str]]) -> Reply:
    started = time.perf_counter()
    try:
        body = post_json(target.url, {"messages": messages}, target.headers, target.timeout)
    except HttpProblem as e:
        raise TargetError(str(e)) from e
    seconds = time.perf_counter() - started

    answer = _dig(body, target.answer)
    if not isinstance(answer, str):
        raise TargetError(f"The reply has no “{target.answer}” text in it.")
    if not answer.strip():
        raise TargetError("The answer was empty.")
    passages, facts, page = (_dig(body, path) for path in (target.passages, target.facts, target.page))
    return Reply(
        answer=answer.strip(),
        seconds=seconds,
        passages=[{k: str(p.get(k, "")) for k in ("id", "title", "text")} for p in passages if isinstance(p, dict)] if isinstance(passages, list) else None,
        facts=facts if isinstance(facts, str) else None,
        page=page if isinstance(page, str) else None,
    )


def _dig(body: object, path: str) -> object:
    for key in path.split("."):
        body = body.get(key) if isinstance(body, dict) else None
    return body
