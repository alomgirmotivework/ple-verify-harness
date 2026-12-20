"""Serve-side file inspection (pure stdlib, lazy, clipped summaries).

Goal: let the agent verify what a deliverable/input actually contains
without burning context on raw dumps. Every inspector returns a small
dict; heavy parsers (pypdfium2, ezdxf, IfcOpenShell, openpyxl) are
optional upgrades guarded by import, never required. Generic: keyed on
file type, never on task identity.
"""

from __future__ import annotations

import csv
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

MAX_SAMPLE = 12


def inspect_pdf(path: str | Path) -> dict:
    data = Path(path).read_bytes()
    if not data.startswith(b"%PDF"):
        return {"kind": "pdf", "ok": False, "error": "missing %PDF header"}
    pages = len(re.findall(rb"/Type\s*/Page[^s]", data))
    if pages == 0:  # fall back to /Count on the pages tree
        m = re.search(rb"/Count\s+(\d+)", data)
        pages = int(m.group(1)) if m else 0
    text_ops = len(re.findall(rb"\b(Tj|TJ)\b", data))
    return {
        "kind": "pdf", "ok": pages > 0, "bytes": len(data),
        "pages": pages, "text_show_ops": text_ops,
        "has_text_layer_hint": text_ops > 0,
        "version": data[5:8].decode("ascii", "replace"),
    }


def inspect_dxf(path: str | Path) -> dict:
    lines = Path(path).read_text(errors="replace").splitlines()
    pairs = list(zip(lines[0::2], lines[1::2]))
    entities: Counter[str] = Counter()
    layers: set[str] = set()
    in_entities = False
    for code, value in pairs:
        code, value = code.strip(), value.strip()
        if code == "2" and value == "ENTITIES":
            in_entities = True
        elif code == "0" and value == "ENDSEC":
            in_entities = False
        elif in_entities and code == "0":
            entities[value] += 1
        elif code == "8":
            layers.add(value)
    return {
        "kind": "dxf", "ok": sum(entities.values()) > 0,
        "entities": dict(entities.most_common(MAX_SAMPLE)),
        "entity_total": sum(entities.values()),
        "layers": sorted(layers)[:MAX_SAMPLE], "layer_count": len(layers),
    }


def inspect_ifc(path: str | Path) -> dict:
    text = Path(path).read_text(errors="replace")
    schema = re.search(r"FILE_SCHEMA\(\('([^']+)'\)\)", text)
    types = Counter(re.findall(r"^#\d+\s*=\s*([A-Z0-9_]+)\(", text, re.M))
    return {
        "kind": "ifc", "ok": bool(types),
        "schema": schema.group(1) if schema else None,
        "entity_total": sum(types.values()),
        "top_types": dict(types.most_common(MAX_SAMPLE)),
    }


def inspect_xlsx(path: str | Path) -> dict:
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        sheets: list[str] = []
        if "xl/workbook.xml" in names:
            root = ElementTree.fromstring(zf.read("xl/workbook.xml"))
            sheets = [s.get("name", "?") for s in root.iter(f"{{{ns['m']}}}sheet")]
        formula_cells = 0
        value_cells = 0
        for name in names:
            if re.match(r"xl/worksheets/sheet\d+\.xml$", name):
                blob = zf.read(name)
                formula_cells += blob.count(b"<f>") + blob.count(b"<f ")
                value_cells += blob.count(b"<v>")
    return {
        "kind": "xlsx", "ok": bool(sheets), "sheets": sheets[:MAX_SAMPLE],
        "sheet_count": len(sheets), "formula_cells": formula_cells,
        "value_cells": value_cells,
    }


def inspect_csv(path: str | Path) -> dict:
    with Path(path).open(newline="", errors="replace") as fh:
        rows = list(csv.reader(fh))
    header = rows[0] if rows else []
    numeric_cols = 0
    for i in range(len(header)):
        vals = [r[i] for r in rows[1:] if i < len(r) and r[i].strip()]
        if vals and all(re.fullmatch(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", v.strip()) for v in vals):
            numeric_cols += 1
    return {
        "kind": "csv", "ok": len(rows) > 1, "rows": max(len(rows) - 1, 0),
        "columns": header[:MAX_SAMPLE], "numeric_columns": numeric_cols,
    }


_INSPECTORS = {
    ".pdf": inspect_pdf, ".dxf": inspect_dxf, ".ifc": inspect_ifc,
    ".xlsx": inspect_xlsx, ".csv": inspect_csv,
}


def inspect_file(path: str | Path) -> dict:
    """Dispatch by suffix; unknown types report size only, never raise."""
    p = Path(path)
    if not p.is_file():
        return {"kind": p.suffix.lstrip(".") or "?", "ok": False, "error": "not a file"}
    fn = _INSPECTORS.get(p.suffix.lower())
    if fn is None:
        return {"kind": p.suffix.lstrip(".") or "?", "ok": p.stat().st_size > 0,
                "bytes": p.stat().st_size}
    try:
        return fn(p)
    except Exception as exc:  # inspection must never crash the harness
        return {"kind": p.suffix.lstrip("."), "ok": False, "error": type(exc).__name__}
