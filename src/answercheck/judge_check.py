"""Tests the judge itself, on answers that were written to be right or wrong."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from pathlib import Path

from .judge import JudgeError, judge_answer
from .suite import Case, JudgeConfig, SuiteError


def check_judge(path: Path | str, progress: Callable[[dict], None] | None = None) -> list[dict]:
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        config, items = JudgeConfig(**data["judge"]), data["item"]
    except FileNotFoundError as e:
        raise SuiteError(f"There is no file at {path}.") from e
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as e:
        raise SuiteError(f"{path} needs a [judge] section and at least one [[item]]: {e}") from e

    results = []
    for item in items:
        case = Case(id=item["id"], kind="fact", ask=item["ask"], expect=item["expect"], history=item.get("history", []))
        result = {"id": item["id"], "right": item["right"], "mistake": item.get("mistake", ""), "said": None, "why": ""}
        try:
            verdict = judge_answer(config, case, item["answer"], [{"title": "Passage", "text": item["passage"]}], None)
            unbacked = [c["claim"] for c in verdict.claims if not c["backed"]]
            result |= {"said": verdict.right, "why": f"Not backed: {'; '.join(unbacked)}" if unbacked else verdict.reason}
        except JudgeError as e:
            result["why"] = str(e)
        results.append(result)
        if progress:
            progress(result)
    return results
