"""Writes the results as one web page that works without a server."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path

from .marks import Marks, answer_key
from .summary import compare_runs, summarise


def report_data(run: dict, marks: Marks, against: dict | None = None) -> dict:
    return {
        **{k: run[k] for k in ("suite", "name", "finished", "target", "repeats")},
        "judge": run["judge"]["model"],
        "summary": summarise(run, marks),
        "comparison": compare_runs(against, run, marks) if against else None,
        "results": [
            {k: v for k, v in r.items() if k not in ("fingerprint", "facts", "passages")}
            | {"passages": [p["title"] for p in r["passages"]] if r["passages"] is not None else None, "person": marks.get(answer_key(r)) if r["answer"] is not None else None}
            for r in run["results"]
        ],
    }


def write_report(run: dict, marks: Marks, path: Path, against: dict | None = None) -> Path:
    # Answers can contain anything, so "<" is escaped to keep them from closing the script tag.
    data = json.dumps(report_data(run, marks, against), ensure_ascii=False).replace("<", "\\u003c")
    page = files("answercheck").joinpath("pages/report.html").read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page.replace("/*DATA*/ null", data), encoding="utf-8")
    return path
