"""Authoritative unit cites = chapter sentence numbers.

Primary form:
  S{n}   — nth sentence/claim-unit in chapter reading order (1-based)

A sentence here is what the segmenter emits: prose between full stops
(and quote spans / scene breaks as their own units). That matches how
units[] is built. Source-file line numbers (`source_lines`) stay as
secondary metadata for fidelity reconstruct — they are **not** cites.

Accepts: S11, s11, 11. Legacy #11 (same index) still resolves.
Legacy L9.2 source-line cites are rejected with a clear error.
"""

from __future__ import annotations

import re
from typing import Any

_S_RE = re.compile(r"^[Ss](\d+)$")
_BARE_RE = re.compile(r"^(\d+)$")
_HASH_RE = re.compile(r"^#(\d+)$")
_LEGACY_L_RE = re.compile(r"^(?:L|src:)\d+", re.IGNORECASE)


def source_line(unit: dict[str, Any]) -> int:
    sl = unit["source_lines"]
    return int(sl[0])


def assign_cites(units: list[dict[str, Any]]) -> list[str]:
    """Return S1..SN in units[] order (authoritative sentence numbers)."""
    return [f"S{i}" for i in range(1, len(units) + 1)]


def stamp_cites(units: list[dict[str, Any]]) -> list[str]:
    """Write unit['cite'] and unit['sentence'] on each unit."""
    cites = assign_cites(units)
    for i, (u, c) in enumerate(zip(units, cites), start=1):
        u["cite"] = c
        u["sentence"] = i
    return cites


def parse_cite(token: str) -> int:
    """Parse cite → 1-based sentence index."""
    t = token.strip()
    if _LEGACY_L_RE.match(t) or re.match(r"^\d+\.\d+$", t):
        raise ValueError(
            f"bad cite {token!r}: source-line cites (L9.2) are retired; "
            f"use sentence numbers S11 or 11"
        )
    for rx in (_S_RE, _HASH_RE, _BARE_RE):
        m = rx.match(t)
        if m:
            return int(m.group(1))
    raise ValueError(f"bad cite {token!r}: use S11 or 11")


def resolve(units: list[dict[str, Any]], token: str) -> list[dict[str, Any]]:
    """Resolve sentence cite to the matching unit (list of one)."""
    n = parse_cite(token)
    if n < 1 or n > len(units):
        raise IndexError(f"S{n} out of range 1..{len(units)}")
    return [units[n - 1]]


def cite_for_unit(units: list[dict[str, Any]], unit: dict[str, Any]) -> str:
    for i, u in enumerate(units, start=1):
        if u is unit or u.get("id") == unit.get("id"):
            return f"S{i}"
    raise KeyError("unit not in list")
