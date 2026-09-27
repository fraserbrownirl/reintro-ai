"""Read the numbers a gate judges by from one place.

Thresholds used to live as module constants next to the code that read them,
which is how the renderer came to cap atempo at 1.15 while the gate allowed 1.2
— a gate that could never fire on our own output — and how the author aimed at
a 0.48 prefix share against a 0.50 limit for undocumented reasons.

Modules keep their named constant so call sites are unchanged; only the value's
home moves:

    from thresholds import threshold
    MAX_HOLD_SECONDS = threshold("hold.max_seconds")

`config/thresholds.yaml` records, for each number, what error it guards against
and where the value came from — including `set_by: unrecorded`, which marks the
values that are candidates for calibration rather than facts to defend.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "thresholds.yaml"


@lru_cache(maxsize=1)
def _registry() -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(CONFIG.read_text()) or {}
    entries = data.get("thresholds") or {}
    for name, entry in entries.items():
        if "value" not in entry:
            raise SystemExit(f"threshold {name!r} has no value in {CONFIG.name}")
    return entries


def threshold(name: str) -> Any:
    try:
        return _registry()[name]["value"]
    except KeyError:
        raise SystemExit(
            f"unknown threshold {name!r} — declare it in config/thresholds.yaml"
        ) from None


def entry(name: str) -> dict[str, Any]:
    """The full record, for gates that want to print why a limit exists."""
    try:
        return dict(_registry()[name])
    except KeyError:
        raise SystemExit(f"unknown threshold {name!r}") from None


def all_entries() -> dict[str, dict[str, Any]]:
    return {k: dict(v) for k, v in _registry().items()}


def because(name: str) -> str:
    """One-line reason, for gate output: a limit should explain itself."""
    record = entry(name)
    guards = " ".join(str(record.get("guards") or "").split())
    return f"{name}={record['value']} — {guards}" if guards else f"{name}={record['value']}"
