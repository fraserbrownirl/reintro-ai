"""Prove the threshold registry is the only home for the numbers.

Three failures this catches, all of which had already happened:

  * two gates disagreeing about one limit (renderer 1.15 vs gate 1.2 atempo),
  * a declared threshold nothing reads, so editing it changes nothing,
  * a module keeping a literal after the registry claimed that number.

    python3 scripts/validate_thresholds.py
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from thresholds import ROOT, all_entries

# Numbers that are implementation, not judgment: buffer sizes, detector input,
# frame rate, float tolerances. Declaring these would be noise.
EXEMPT_CONSTANTS = {
    "CHUNK", "DETECT_W", "FPS", "FADE", "CONF", "EPS", "ATTR_WINDOW",
    "SHEET_BATCH", "DEFAULT_RATE", "DEFAULT_SPEED", "CANVAS_W", "CANVAS_H",
    "HEAD_ABOVE", "HEAD_BELOW", "HEAD_SIDES", "TARGET_HOLD", "CHAPTER",
    "PAIR_H",
    "MIN_PHRASE_CHARS", "VERSION",
}
CONSTANT_RX = re.compile(r"^([A-Z][A-Z0-9_]{2,})\s*=\s*(-?\d+(?:\.\d+)?)\s*(?:#.*)?$")


def declared_values() -> dict[str, float]:
    return {name: entry["value"] for name, entry in all_entries().items()}


def module_reads(path: Path) -> set:
    """Threshold ids a module reads, wherever it reads them.

    Both shapes count: a module-level `NAME = threshold("id")` constant, and a
    `threshold("id")` at the point of use. Insisting on the first shape would
    force a caller that needs one number once to hoist a constant it does not
    want, which is the gate dictating style rather than checking provenance.
    """
    ids = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "threshold"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            ids.add(node.args[0].value)
    return ids


def main() -> int:
    entries = all_entries()
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Every consumer a threshold names must actually read it.
    for name, entry in entries.items():
        consumers = entry.get("consumers") or []
        if not consumers:
            errors.append(f"{name}: no consumers declared — nothing reads this limit")
        for rel in consumers:
            path = ROOT / rel
            if not path.exists():
                errors.append(f"{name}: consumer {rel} does not exist")
                continue
            if name not in module_reads(path):
                errors.append(f"{name}: {rel} does not read it via threshold()")

    # 2. No module may keep a judgment literal the registry should own.
    for path in sorted((ROOT / "scripts").glob("*.py")):
        if path.name.startswith("_"):
            continue
        for line in path.read_text().splitlines():
            found = CONSTANT_RX.match(line.strip())
            if not found:
                continue
            const, value = found.group(1), found.group(2)
            if const in EXEMPT_CONSTANTS:
                continue
            warnings.append(
                f"{path.name}: {const} = {value} is a bare limit — declare it in "
                f"config/thresholds.yaml or add it to EXEMPT_CONSTANTS"
            )

    # 3. A number two gates share must be one entry, not two.
    by_value: dict[tuple[float, str], list[str]] = {}
    for name, entry in entries.items():
        by_value.setdefault((entry["value"], str(entry.get("unit", ""))), []).append(name)
    for (value, unit), names in sorted(by_value.items()):
        if len(names) > 1 and unit:
            warnings.append(
                f"{value} {unit} declared {len(names)}x ({', '.join(names)}) — "
                f"same limit or genuinely different judgments?"
            )

    unrecorded = [n for n, e in entries.items() if str(e.get("set_by")) == "unrecorded"]

    for line in warnings:
        print(f"WARN {line}")
    for line in errors:
        print(f"  {line}")
    print(
        f"{len(entries)} thresholds, {len(warnings)} warnings, "
        f"{len(unrecorded)} with no recorded provenance"
    )
    if errors:
        print(f"FAIL threshold registry ({len(errors)} problems)")
        return 1
    print("PASS thresholds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
