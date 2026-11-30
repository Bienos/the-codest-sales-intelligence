"""How far each buying signal can be trusted, from ``rules/signal_verdicts.yaml`` (the audit of 30 Nov 2026).

``core`` signals have good evidence (or are the purchase itself) and a source we can check; ``test`` signals are shown but measured before
they count; ``cut`` signals are weak, unusable or legally risky. A rule the file does not list is ``test``. The file is read once per process.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PATH = Path(__file__).resolve().parents[2] / "rules" / "signal_verdicts.yaml"
VERDICTS = ("core", "test", "cut")
EVIDENCE = ("A", "B", "C", "D")
DEFAULT = {"verdict": "test", "evidence": "C", "note": None}


@lru_cache(maxsize=1)
def table(path: Path = PATH) -> dict[str, dict[str, Any]]:
    """Every listed rule's verdict, evidence grade and note. Raises on an unknown verdict or grade, so a typo fails the tests, not the page."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, dict[str, Any]] = {}
    for rule_id, v in (raw.get("verdicts") or {}).items():
        verdict, evidence = v.get("verdict"), v.get("evidence")
        if verdict not in VERDICTS or evidence not in EVIDENCE:
            raise ValueError(f"signal_verdicts.yaml: {rule_id} has verdict {verdict!r} and evidence {evidence!r}")
        out[str(rule_id)] = {"verdict": verdict, "evidence": evidence, "note": v.get("note")}
    return out


def of(rule_id: str) -> dict[str, Any]:
    """The verdict, evidence grade and note for one rule (``test`` when the rule is not listed)."""
    return table().get(rule_id, DEFAULT)


def is_core(rule_id: str) -> bool:
    return of(rule_id)["verdict"] == "core"
