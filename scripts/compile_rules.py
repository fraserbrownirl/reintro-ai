"""Compile `rules/` into the JSON catalogs, or fail if they have drifted.

The catalogs under `docs/` are build artifacts. Edit the rule record, not the
catalog: `--check` is the gate that makes that stick.

    python3 scripts/compile_rules.py            # check (CI / pre-ship)
    python3 scripts/compile_rules.py --write    # regenerate after a rule edit
"""

from __future__ import annotations

import argparse
import difflib
from pathlib import Path

from rules_registry import (
    CATALOGS,
    ROOT,
    catalog_json,
    compile_catalog,
    load_catalog_meta,
    load_rules,
    validate,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="regenerate the catalogs")
    ap.add_argument("--diff", action="store_true", help="show drift as a unified diff")
    args = ap.parse_args()

    rules = load_rules()
    errors = validate(rules)
    if errors:
        print(f"FAIL registry ({len(errors)} problems)")
        for line in errors:
            print(f"  {line}")
        return 1

    drifted: list[str] = []
    for name in CATALOGS:
        out: Path = CATALOGS[name]["out"]
        payload = compile_catalog(name, rules, load_catalog_meta(name))
        text = catalog_json(payload)
        current = out.read_text() if out.exists() else ""

        if args.write:
            out.write_text(text)
            print(f"wrote {out.relative_to(ROOT)}")
            continue

        if text != current:
            drifted.append(name)
            print(f"DRIFT {out.relative_to(ROOT)} — not compiled from rules/")
            if args.diff:
                for line in difflib.unified_diff(
                    current.splitlines(), text.splitlines(),
                    fromfile=f"{out.name} (on disk)", tofile="compiled from rules/",
                    lineterm="", n=1,
                ):
                    print(f"  {line}")

    counted = ", ".join(
        f"{fam} {sum(1 for r in rules if r.family == fam)}"
        for fam in ("classification", "director", "harvest", "audit")
    )
    if args.write:
        print(f"PASS compiled {len(rules)} rules ({counted})")
        return 0
    if drifted:
        print(f"FAIL {len(drifted)} catalog(s) drifted — run --write")
        return 1
    print(f"PASS catalogs match rules/ ({counted})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
