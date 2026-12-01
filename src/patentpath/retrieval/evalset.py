"""Your questions, each with the place where its answer is: the yardstick for retrieval."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Case:
    """One retrieval question and its expected source locations."""

    q: str
    expect: list[dict[str, Any]] = field(default_factory=list)

    @property
    def answerable(self) -> bool:
        return bool(self.expect)


def load_cases(path: Path | str = "eval/retrieval_set.jsonl") -> list[Case]:
    """Read JSONL cases line by line, skipping unfinished TODO entries."""
    cases = []
    path = Path(path)

    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip() or "TODO" in line.upper():
            continue

        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} line {number}: invalid JSON") from exc

        if not isinstance(row, dict):
            raise ValueError(f"{path} line {number}: expected a JSON object")

        question = row.get("q")
        expect = row.get("expect")

        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"{path} line {number}: 'q' must be a non-empty string")

        if not isinstance(expect, list):
            raise ValueError(f"{path} line {number}: 'expect' must be a list")

        cases.append(Case(question.strip(), expect))

    return cases


def matches(expect: dict[str, Any], row: dict[str, Any]) -> bool:
    """Does this result come from the expected document and optional page?"""
    wanted = str(expect.get("doc", "")).casefold()

    place = " ".join(str(row.get(key) or "") for key in ("document", "url", "path")).casefold()

    if not wanted or wanted not in place:
        return False

    page = expect.get("page")
    if page is None:
        return True

    try:
        page_no = int(row["page_no"])
        page_end = int(row.get("page_end", page_no))
        return page_no <= int(page) <= page_end
    except (KeyError, TypeError, ValueError):
        return False


def first_hit(case: Case, rows: list[dict[str, Any]]) -> int | None:
    """Return the one-based rank of the first expected result."""
    for rank, row in enumerate(rows, start=1):
        if any(matches(expect, row) for expect in case.expect):
            return rank
    return None


def summarise(ranks: list[int | None], k: int = 5) -> dict[str, float]:
    """Calculate hit@k and mean reciprocal rank."""
    if not ranks:
        return {"hit": 0.0, "mrr": 0.0}

    hit = sum(rank is not None and rank <= k for rank in ranks) / len(ranks)
    mrr = sum(1 / rank for rank in ranks if rank is not None and rank > 0) / len(ranks)

    return {"hit": round(hit, 3), "mrr": round(mrr, 3)}
