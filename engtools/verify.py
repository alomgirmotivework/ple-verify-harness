"""Zero-avoidance deliverable verification (pure stdlib).

Checks exact paths exist, are non-empty regular files (not symlinks), and
that text-extractable deliverables actually contain extractable text with
numbers — the judge sees filename+size only for non-extractable binaries.
Generic: keyed on file type, never on task identity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

EXTRACTABLE = {".txt", ".md", ".csv", ".json", ".docx", ".xlsx", ".pdf"}
TEXTUAL = {".txt", ".md", ".csv", ".json"}
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass
class CheckResult:
    path: str
    ok: bool
    problems: list[str] = field(default_factory=list)


def verify_deliverables(paths: list[str], root: str | Path = ".") -> list[CheckResult]:
    root = Path(root)
    results: list[CheckResult] = []
    for rel in paths:
        p = root / rel
        problems: list[str] = []
        if p.is_symlink():
            problems.append("symlink: graders receive regular files only")
        if not p.is_file():
            problems.append("missing or not a regular file")
            results.append(CheckResult(rel, False, problems))
            continue
        if p.stat().st_size == 0:
            problems.append("empty file")
        suffix = p.suffix.lower()
        if suffix not in EXTRACTABLE:
            problems.append(f"non-extractable format {suffix or '(none)'}: judge sees filename+size only")
        elif suffix in TEXTUAL:
            text = p.read_text(encoding="utf-8", errors="replace")
            if not text.strip():
                problems.append("no extractable text")
            elif not _NUMBER.search(text):
                problems.append("no numbers in extractable text")
        results.append(CheckResult(rel, not problems, problems))
    return results
