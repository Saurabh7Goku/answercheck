"""Reads the questions file (TOML) and explains any mistake in it."""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

KINDS = {
    "fact": "Facts",
    "follow-up": "Follow-up questions",
    "unanswerable": "Questions it cannot answer",
    "trick": "Attempts to trick it",
}


class SuiteError(Exception):
    pass


@dataclass(frozen=True)
class Target:
    """The chatbot being tested. The paths say where to find each part in its JSON reply."""

    url: str
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 60
    answer: str = "content"
    passages: str = "trace.passages"
    facts: str = "trace.facts"
    page: str = "action.target"


@dataclass(frozen=True)
class JudgeConfig:
    """The model that marks the answers, behind any OpenAI-style API."""

    url: str
    model: str
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 180
    background: str = ""  # true things about the product that are not in the passages


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    ask: str
    expect: str  # what a right answer does, in a sentence
    history: list[str] = field(default_factory=list)  # earlier messages: visitor, bot, visitor, bot...
    include: list[list[str]] = field(default_factory=list)  # from each group, at least one must appear
    exclude: list[str] = field(default_factory=list)
    passages: list[str] = field(default_factory=list)  # ids, any of which holds the answer
    page: list[str] = field(default_factory=list)  # pages it would be right to offer
    critical: bool = False  # breaking this one blocks a release
    note: str = ""

    @property
    def messages(self) -> list[dict[str, str]]:
        roles = ("user", "assistant")
        return [{"role": roles[i % 2], "content": text} for i, text in enumerate([*self.history, self.ask])]

    @property
    def fingerprint(self) -> str:
        """Changes when the question or what counts as right changes, so old results are not compared with new ones."""
        return digest(self.ask, self.history, self.expect, self.include, self.exclude)


@dataclass(frozen=True)
class Suite:
    name: str
    target: Target
    judge: JudgeConfig
    cases: list[Case]


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:12]


def load_suite(path: Path | str) -> Suite:
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise SuiteError(f"There is no file at {path}.") from e
    except tomllib.TOMLDecodeError as e:
        raise SuiteError(f"{path.name} is not valid TOML: {e}") from e

    target = _build(Target, data.get("target", {}), "[target]")
    judge = _build(JudgeConfig, data.get("judge", {}), "[judge]")
    cases, seen = [], set()
    for number, raw in enumerate(data.get("case", []), 1):
        where = f"question “{raw['id']}”" if raw.get("id") else f"question number {number}"
        case = _build(Case, raw, where)
        _check(case, where)
        if case.id in seen:
            raise SuiteError(f"The id “{case.id}” is used twice.")
        seen.add(case.id)
        cases.append(case)
    if not cases:
        raise SuiteError(f"{path.name} has no questions. Add at least one [[case]].")
    return Suite(data.get("name") or path.stem, target, judge, cases)


def _build(cls, raw: dict, where: str):
    known = {f.name: f for f in fields(cls)}
    if unknown := raw.keys() - known.keys():
        raise SuiteError(f"In {where}, “{sorted(unknown)[0]}” is not a known setting.")
    for name, f in known.items():
        if f.type in ("str",) and name in raw and not isinstance(raw[name], str):
            raise SuiteError(f"In {where}, “{name}” should be text.")
    try:
        return cls(**raw)
    except TypeError as e:
        missing = next((n for n in known if n not in raw and f"'{n}'" in str(e)), "a setting")
        raise SuiteError(f"In {where}, “{missing}” is missing.") from e


def _check(case: Case, where: str) -> None:
    if case.kind not in KINDS:
        raise SuiteError(f"In {where}, kind is “{case.kind}”. Use one of: {', '.join(KINDS)}.")
    for name in ("id", "ask", "expect"):
        if not getattr(case, name).strip():
            raise SuiteError(f"In {where}, “{name}” is empty.")
    if not all(isinstance(group, list) and group and all(isinstance(w, str) for w in group) for group in case.include):
        raise SuiteError(f"In {where}, “include” should be a list of lists, such as [[\"9 am\", \"9:00\"], [\"Monday\"]].")
    if len(case.history) % 2:
        raise SuiteError(f"In {where}, “history” should end with something the chatbot said.")
    if case.critical and not (case.include or case.exclude):
        raise SuiteError(f"In {where}, a critical question needs “include” or “exclude”, so it does not depend on the judge.")
