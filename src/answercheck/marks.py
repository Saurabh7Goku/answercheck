"""A person's own marks, kept in one file per suite so they carry over to later runs."""

from __future__ import annotations

import json
from pathlib import Path

from .suite import digest
from .trust import Agreement


def answer_key(result: dict) -> str:
    """The same answer to the same question only has to be marked once."""
    return digest(result["fingerprint"], result["answer"])


class Marks:
    def __init__(self, path: Path):
        self.path = path
        self._marks: dict[str, dict] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def get(self, key: str) -> bool | None:
        return self._marks.get(key, {}).get("right")

    def set(self, run: dict, key: str, right: bool | None) -> None:
        """Also notes what this run's judge said, because that is what the mark is compared with."""
        if right is None:
            self._marks.pop(key, None)
        else:
            result = next(r for r in run["results"] if r["answer"] is not None and answer_key(r) == key)
            entry = self._marks.setdefault(key, {"id": result["id"], "judges": {}})
            entry["right"] = right
            if result["right"] is not None:
                entry["judges"][run["judge"]["fingerprint"]] = result["right"]
        self._save()

    def note(self, run: dict) -> None:
        """Notes what this run's judge said about answers a person has already marked."""
        for r in run["results"]:
            if r["answer"] is not None and r["right"] is not None and (entry := self._marks.get(answer_key(r))):
                entry["judges"][run["judge"]["fingerprint"]] = r["right"]
        if self._marks:
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._marks, indent=1, ensure_ascii=False), encoding="utf-8")

    def agreement(self, judge: str) -> Agreement:
        return Agreement.from_pairs((m["right"], m["judges"][judge]) for m in self._marks.values() if judge in m["judges"])
