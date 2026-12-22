"""Domain playbooks (pure stdlib): compact checklists injected per task.

Detection is keyword scoring over the task instruction text only —
never task IDs, file names of graders, or reference material. At most
two playbooks are injected, each short enough to fit a 16-32K local
context alongside the plan-verify protocol. Playbooks state method and
checks only; they contain no task answers and no invented constants:
every value must still come from the instruction, the input files, or
a computation the agent ran. Where a playbook names a standard or
formula family, the agent must use the edition/values the task gives
and say so when the task gives none.
"""

from __future__ import annotations

import re

_MECHANICAL = """DOMAIN PLAYBOOK — MECHANICAL (method only; values from the task):
- Free-body first: list loads, supports, load path, and the governing
  failure modes (yield, buckling, fatigue, deflection, wear) before sizing.
- Keep one consistent unit system; convert at the boundary, show units in
  every intermediate result, and sanity-check magnitudes (stress vs
  material strength, deflection vs span).
- For rotating/moving parts state speed, torque/power relation used, and
  check both strength and stiffness/serviceability, not strength alone.
- Tolerances/fits and manufacturability: name the process assumption;
  a dimension no stated process can hold is a finding, not a detail.
- Recompute the headline result by a second route (closed form vs code,
  limiting case) and record both."""

_ELECTRICAL = """DOMAIN PLAYBOOK — ELECTRICAL (method only; values from the task):
- Draw the circuit/topology in text first: sources, loads, protection,
  earthing/grounding, and where each measured quantity is taken.
- Check ratings in order: voltage, continuous current (with the task's
  derating/ambient assumptions), short-circuit withstand, then losses.
- Distinguish real/apparent/reactive power and per-phase vs three-phase
  quantities explicitly; most silent errors live in that conversion.
- Protection coordination: state trip/fuse characteristic assumed and
  verify the protected conductor/equipment is covered at both overload
  and fault levels, using only curves/values the task provides.
- Recompute headline values by a second route (e.g. power balance in =
  out + losses) and record both."""

_CIVIL = """DOMAIN PLAYBOOK — CIVIL/STRUCTURAL (method only; values from task):
- Load path first: actions, combinations, and partial factors exactly as
  the task's code/edition states them; never mix editions silently.
- Check ultimate and serviceability limit states separately; a member
  passing strength can still fail deflection, cracking, or vibration.
- Foundations/soil: state bearing/settlement model and parameters used,
  traced to the given ground data; flag missing data instead of assuming.
- Drawings/models: verify units, levels/datums, and member sizes against
  the calculation; a mismatch is a finding to report, not to hide.
- Independent check: total load in vs reactions out must balance."""

_THERMAL_FLUIDS = """DOMAIN PLAYBOOK — THERMAL/FLUIDS (method only; values from task):
- Control volume first: inlets, outlets, storage, and the balance used
  (mass, momentum, energy) with sign convention stated.
- Properties: name the source/table and the state (T, p) each property
  was taken at; never carry a property across a phase change silently.
- Check regime before correlation: Reynolds/Mach/phase as applicable,
  and confirm the correlation's stated range covers the operating point.
- Losses/efficiency: define the boundary; efficiency without a stated
  boundary is not a result.
- Sanity check: energy/mass in = out + stored, and limiting cases."""

_PLAYBOOKS = {
    "mechanical": _MECHANICAL,
    "electrical": _ELECTRICAL,
    "civil": _CIVIL,
    "thermal_fluids": _THERMAL_FLUIDS,
}

# Keyword stems per domain. Scoring counts distinct stems present, so a
# single repeated word cannot trigger a playbook on its own.
_KEYWORDS = {
    "mechanical": (
        "shaft", "gear", "bearing", "torque", "fatigue", "buckling",
        "stress", "strain", "deflection", "machining", "tolerance",
        "weld", "bolt", "spring", "vibration", "rotor", "coupling",
        "yield strength", "factor of safety", "free body",
    ),
    "electrical": (
        "voltage", "current", "circuit", "transformer", "motor",
        "generator", "breaker", "fuse", "earthing", "grounding",
        "three phase", "power factor", "impedance",
        "cable sizing", "short circuit", "relay",
        "switchgear", "busbar", "kva", "kw", "load flow",
    ),
    "civil": (
        "beam", "column", "slab", "foundation", "reinforced concrete",
        "rebar", "soil", "bearing capacity", "settlement", "retaining",
        "structural", "load combination", "eurocode", "ifc", "bim",
        "storey", "story", "footing", "pile",
    ),
    "thermal_fluids": (
        "heat exchanger", "thermodynamic", "enthalpy", "entropy",
        "reynolds", "pressure drop", "flow rate", "pump", "turbine",
        "compressor", "hvac", "thermal", "fluid", "viscosity",
        "heat transfer", "boiler", "condenser", "cfd",
    ),
}

_MIN_STEMS = 3
_MAX_PLAYBOOKS = 2


def detect_domains(instruction: str) -> list[str]:
    """Domains whose keyword stems appear >= _MIN_STEMS times (distinct).

    Deterministic: ordered by score descending, then domain name, capped
    at _MAX_PLAYBOOKS. Empty/weak instructions get no playbook rather
    than a guessed one.
    """
    text = " " + re.sub(r"[^a-z0-9]+", " ", (instruction or "").lower()) + " "
    scored = []
    for domain, stems in _KEYWORDS.items():
        hits = sum(
            1 for s in stems
            if re.search(r"\b" + re.escape(s) + r"(?:s|es)?\b", text)
        )
        if hits >= _MIN_STEMS:
            scored.append((-hits, domain))
    scored.sort()
    return [domain for _, domain in scored[:_MAX_PLAYBOOKS]]


def playbook_note(instruction: str) -> str:
    """Initial-message note with the detected playbooks, or ''."""
    domains = detect_domains(instruction)
    if not domains:
        return ""
    body = "\n\n".join(_PLAYBOOKS[d] for d in domains)
    return (
        "\n\nDomain playbook(s) matched from the instruction wording "
        "(method checklists only — every value still comes from the "
        "task, its files, or your own computation):\n\n" + body
    )
