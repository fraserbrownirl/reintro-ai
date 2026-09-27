"""Rule registry — the one place a rule is authored.

A rule used to live in three hand-synced surfaces at once (agent `.mdc`,
operator `.md`, console JSON catalog), with its statement, thresholds, gate
name, instance history and withdrawn mechanisms fused into a single paragraph
of prose.  Nothing about it could be checked, rendered or reviewed granularly,
so every refinement was a careful multi-file edit and every drift was silent.

Here a rule is a record under `rules/`.  Every other surface is RENDERED from
it, and the JSON catalogs under `docs/` are compiled artifacts:
`compile_rules.py --check` fails when they drift, the way a lockfile fails.

That is also the contribution unit for outside work on these skills: propose a
rule record plus a case that fails before the change and passes after.

Layers and their compiled catalog:

    classification  rules/classification/*.yaml  -> docs/rules_catalog.json
    cut / harvest   rules/director/*.yaml        -> docs/director_rules_catalog.json
                    rules/harvest/*.yaml
    audit           rules/audit/*.yaml           -> docs/audit_classes_catalog.json
    framing         rules/framing/*.yaml         -> (no console; gate-enforced)

Framing has no sticky console column because nobody reviews F1–F3 by eye: the
gate measures the delivered pixels. The records exist so the rules are citable,
gate-linked and reviewable like every other rule, instead of living only as a
docstring in `framing.py` where `C15` could reference them into thin air.

Catalog-level prose (form, buckets, layer labels, severity vocabulary) lives in
`rules/_catalogs/<name>.yaml` beside the records it frames.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

ROOT = Path(__file__).resolve().parents[1]
RULES_DIR = ROOT / "rules"
CATALOG_DIR = RULES_DIR / "_catalogs"

# --- vocabulary -------------------------------------------------------------

CATALOGS = {
    "classification": {
        "dirs": ("classification",),
        "out": ROOT / "docs" / "rules_catalog.json",
    },
    "director": {
        "dirs": ("director", "harvest"),
        "out": ROOT / "docs" / "director_rules_catalog.json",
    },
    "audit": {
        "dirs": ("audit",),
        "out": ROOT / "docs" / "audit_classes_catalog.json",
    },
}

# A rule id says which family it belongs to, so nothing has to be declared twice.
ID_FORMS = {
    "classification": re.compile(r"^R\d+[a-z]?$"),
    "director": re.compile(r"^D\d+$"),
    "harvest": re.compile(r"^P\d+$"),
    "audit": re.compile(r"^C\d+$"),
    "framing": re.compile(r"^F\d+$"),
}

# Cross-references that name a rule, as opposed to a named class or a gate.
RULE_REF = re.compile(r"^(?:R-?P\d+|R\d+[a-z]?|D\d+|P\d+|C\d+|F\d+)$")

# Gate verdicts and audit severities are different vocabularies on purpose: a
# gate either stops a build or warns; an audit finding is triaged for a human.
SEVERITIES = {
    "classification": ("fail", "warn", "advisory"),
    "director": ("fail", "warn", "advisory"),
    "harvest": ("fail", "warn", "advisory"),
    "audit": ("block", "should-fix", "doc-clarify"),
    "framing": ("fail", "warn", "advisory"),
}

FIELDS = (
    "id",
    "family",
    "title",
    "statement",
    "rationale",
    "notes",
    "evidence",
    "severity",
    "bucket",
    "class",
    "related",
    "gates",
    "thresholds",
    "cases",
    "instances",
    "withdrawn",
    "banned",
)

REQUIRED = ("id", "title", "statement")


@dataclass
class Rule:
    id: str
    family: str
    title: str
    statement: str
    path: Path
    rationale: str = ""
    notes: str = ""
    evidence: str = ""
    severity: str = ""
    bucket: str = ""
    cls: str = ""
    related: list[str] = field(default_factory=list)
    gates: list[str] = field(default_factory=list)
    thresholds: list[str] = field(default_factory=list)
    cases: list[str] = field(default_factory=list)
    instances: list[dict[str, str]] = field(default_factory=list)
    withdrawn: str = ""
    banned: list[str] = field(default_factory=list)

    @property
    def number(self) -> str:
        """Display number in the console sticky column (`D16` renders as 16)."""
        return self.id[1:] if self.family in ("director", "classification") else self.id

    @property
    def sort_key(self) -> tuple[int, str]:
        m = re.match(r"^[A-Z](\d+)([a-z]?)$", self.id)
        return (int(m.group(1)), m.group(2)) if m else (0, self.id)


def _text(value: Any) -> str:
    """Catalog text is one paragraph; authored YAML is wrapped for review."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _listify(value: Any) -> list:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


# --- loading ----------------------------------------------------------------


def load_rules(rules_dir: Path = RULES_DIR) -> list[Rule]:
    rules: list[Rule] = []
    for family in ("classification", "director", "harvest", "audit", "framing"):
        for path in sorted((rules_dir / family).glob("*.yaml")):
            raw = yaml.safe_load(path.read_text()) or {}
            rules.append(
                Rule(
                    id=str(raw.get("id", path.stem)),
                    family=family,
                    title=_text(raw.get("title")),
                    statement=_text(raw.get("statement")),
                    path=path,
                    rationale=_text(raw.get("rationale")),
                    notes=_text(raw.get("notes")),
                    evidence=_text(raw.get("evidence")),
                    severity=str(raw.get("severity") or ""),
                    bucket=str(raw.get("bucket") or ""),
                    cls=str(raw.get("class") or ""),
                    related=[str(x) for x in _listify(raw.get("related"))],
                    gates=[str(x) for x in _listify(raw.get("gates"))],
                    thresholds=[str(x) for x in _listify(raw.get("thresholds"))],
                    cases=[str(x) for x in _listify(raw.get("cases"))],
                    instances=[
                        {"cite": _text(i.get("cite")), "note": _text(i.get("note"))}
                        if isinstance(i, dict)
                        else {"cite": "", "note": _text(i)}
                        for i in _listify(raw.get("instances"))
                    ],
                    withdrawn=_text(raw.get("withdrawn")),
                    banned=[_text(x) for x in _listify(raw.get("banned"))],
                )
            )
    return sorted(rules, key=lambda r: (r.family, r.sort_key))


def load_catalog_meta(name: str, rules_dir: Path = RULES_DIR) -> dict:
    path = rules_dir / "_catalogs" / f"{name}.yaml"
    return yaml.safe_load(path.read_text()) or {}


# --- validation -------------------------------------------------------------


def validate(rules: Iterable[Rule], *, check_paths: bool = True) -> list[str]:
    """Structural problems a reviewer should never have to catch by eye."""
    errors: list[str] = []
    seen: dict[str, Path] = {}
    known = {r.id for r in rules}

    for rule in rules:
        where = rule.path.relative_to(ROOT)

        if rule.id in seen:
            errors.append(f"{where}: duplicate id {rule.id} (also {seen[rule.id].name})")
        seen[rule.id] = rule.path

        form = ID_FORMS[rule.family]
        if not form.match(rule.id):
            errors.append(f"{where}: id {rule.id!r} does not match {form.pattern}")
        if rule.path.stem != rule.id:
            errors.append(f"{where}: filename must match id {rule.id}")

        for name in REQUIRED:
            if not getattr(rule, name, ""):
                errors.append(f"{where}: missing required field {name!r}")

        allowed = SEVERITIES[rule.family]
        if rule.severity and rule.severity not in allowed:
            errors.append(
                f"{where}: severity {rule.severity!r} not one of {', '.join(allowed)}"
            )

        # `related` mixes rule ids with named classes, gates and framing rules;
        # only the id-shaped entries are checkable, and a dangling one is a bug.
        for ref in rule.related:
            if RULE_REF.match(ref) and ref.replace("R-", "") not in known:
                errors.append(f"{where}: related {ref!r} is not a known rule id")

        # A rule whose gate was renamed or deleted is a rule nothing enforces.
        if check_paths:
            for gate in rule.gates:
                if not (ROOT / gate.split("::")[0]).exists():
                    errors.append(f"{where}: gate {gate!r} does not exist")

    return errors


# --- compilation ------------------------------------------------------------


def rule_text(rule: Rule) -> str:
    """The console paragraph, assembled from fields rather than authored."""
    parts = [rule.statement, rule.rationale, rule.notes]
    if rule.evidence:
        parts.append(f"Evidence: {rule.evidence}")
    if rule.withdrawn:
        parts.append(f"Withdrawn: {rule.withdrawn}")

    # Prose often names its gate with detail worth keeping ("per segment AND on
    # the master, by byte identity"); only append gates the prose leaves out.
    said = " ".join(p for p in parts if p)
    unsaid = [g for g in rule.gates if g.split("::")[0] not in said]
    if unsaid:
        parts.append(f"Gates: {', '.join(unsaid)}.")
    if rule.instances:
        shown = "; ".join(
            " ".join(x for x in (i["cite"], i["note"]) if x) for i in rule.instances
        )
        parts.append(f"Instances: {shown}.")
    return " ".join(p for p in parts if p)


def _banned(rules: list[Rule], meta: dict) -> list[str]:
    """Per-rule bans first (in rule order), then bans framing the whole layer."""
    out: list[str] = []
    for rule in rules:
        for item in rule.banned:
            if item not in out:
                out.append(item)
    for item in meta.get("banned") or []:
        item = _text(item)
        if item not in out:
            out.append(item)
    return out


def compile_catalog(name: str, rules: list[Rule], meta: dict) -> dict:
    families = CATALOGS[name]["dirs"]
    mine = [r for r in rules if r.family in families]

    if name == "classification":
        return {
            "form": meta["form"],
            "buckets": meta["buckets"],
            "rules": [
                {
                    k: v
                    for k, v in (
                        ("n", r.number),
                        ("title", r.title),
                        ("bucket", r.bucket or "—"),
                        ("class", r.cls),
                        ("text", rule_text(r)),
                    )
                    if v
                }
                for r in mine
            ],
            "banned": _banned(mine, meta),
        }

    if name == "director":
        directed = [r for r in mine if r.family == "director"]
        harvest = [r for r in mine if r.family == "harvest"]
        return {
            "form": meta["form"],
            "skill": meta["skill"],
            "layers": meta["layers"],
            "rules": [
                {"n": r.number, "title": r.title, "text": rule_text(r)} for r in directed
            ],
            "banned": _banned(mine, meta),
            "plate_harvest": [
                {"n": r.number, "title": r.title, "text": rule_text(r)} for r in harvest
            ],
        }

    return {
        "form": meta["form"],
        "skill": meta["skill"],
        "version": meta["version"],
        "severity": meta["severity"],
        "layers": meta["layers"],
        "classes": [
            {
                "id": int(r.id[1:]),
                "layer": r.cls,
                "name": r.title,
                "related": r.related,
                "severity_default": r.severity,
                "text": rule_text(r),
            }
            for r in mine
        ],
    }


def catalog_json(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


# --- authoring helpers ------------------------------------------------------


class _BlockDumper(yaml.SafeDumper):
    """Long prose as a literal block, so a rule record stays reviewable."""


def _present_str(dumper: yaml.SafeDumper, value: str):
    if "\n" in value or len(value) > 88:
        wrapped = re.sub(r"\s+", " ", value).strip()
        return dumper.represent_scalar("tag:yaml.org,2002:str", wrapped + "\n", style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


_BlockDumper.add_representer(str, _present_str)


def dump_rule(record: dict) -> str:
    ordered = {k: record[k] for k in FIELDS if record.get(k)}
    return yaml.dump(
        ordered, Dumper=_BlockDumper, sort_keys=False, width=88, allow_unicode=True
    )
