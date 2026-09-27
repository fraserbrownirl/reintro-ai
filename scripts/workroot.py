"""A workbook is a script that is not Accelerando.

Accelerando's artifacts already live at the repo root (`data/ch01_…`,
`movie/ch01_…`). Any other work lives under `works/<id>/` with that same
relative layout, so the rail's globs stay `data/ch{NN}_segments.json` and
only the root changes. Stages take `--work <id>`; the default `accelerando`
is the repo root, which is why existing chapter commands do not grow a flag.

A work other than accelerando must have `works/<id>/work.yaml`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
ACCELERANDO = "accelerando"


@dataclass(frozen=True)
class Work:
    id: str
    root: Path

    @property
    def flag(self) -> str:
        """What `{WORK}` expands to in a rail command. Empty for Accelerando."""
        if self.id == ACCELERANDO:
            return ""
        return f" --work {self.id}"

    def spec(self) -> dict:
        if self.id == ACCELERANDO:
            return {}
        return yaml.safe_load((self.root / "work.yaml").read_text()) or {}

    def chapter_source(self, chapter: int) -> Path:
        chapters = self.spec().get("chapters") or {}
        entry = chapters.get(chapter) or chapters.get(str(chapter))
        if not entry or not entry.get("source"):
            raise SystemExit(
                f"{self.id} has no source for chapter {chapter} "
                f"in {self.root / 'work.yaml'}"
            )
        path = self.root / entry["source"]
        if not path.is_file():
            raise SystemExit(f"missing source {path}")
        return path

    def still_root(self, chapter: int) -> str:
        """Repo-relative directory plate records store stills under."""
        base = f"out/ch{chapter:02d}/stills"
        if self.root == REPO:
            return base
        return f"{self.root.relative_to(REPO).as_posix()}/{base}"


def resolve_work(work_id: str | None) -> Work:
    work_id = (work_id or ACCELERANDO).strip() or ACCELERANDO
    if work_id == ACCELERANDO:
        return Work(id=ACCELERANDO, root=REPO)
    root = REPO / "works" / work_id
    if not (root / "work.yaml").is_file():
        raise SystemExit(
            f"unknown work {work_id!r} — expected {root / 'work.yaml'}"
        )
    return Work(id=work_id, root=root)


def add_work_argument(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--work",
        default=ACCELERANDO,
        help="workbook id (default accelerando: artifacts at the repo root; "
        "any other id reads and writes works/<id>/)",
    )
