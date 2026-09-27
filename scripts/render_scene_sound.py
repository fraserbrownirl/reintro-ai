#!/usr/bin/env python3
"""Render directed sound stems with local ffmpeg procedural recipes.

No cloud SFX vendor in this build. Taste lives in movie/*_sound.yaml;
this script only materializes recipe → wav.

Usage:
  python3 scripts/render_scene_sound.py --sound movie/ch01_units_1-37_sound.yaml
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Callable

import yaml

ROOT = Path(__file__).resolve().parents[1]
SR = 48000


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(
            f"cmd failed ({r.returncode}): {' '.join(cmd)}\n{r.stderr[-2000:]}"
        )


def write_wav(out: Path, filter_complex: str, duration: float) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-filter_complex",
            filter_complex,
            "-map",
            "[out]",
            "-t",
            f"{duration:.3f}",
            "-ar",
            str(SR),
            "-ac",
            "1",
            str(out),
        ]
    )


RECIPES: dict[str, Callable[[float], str]] = {}


def recipe(name: str):
    def deco(fn: Callable[[float], str]):
        RECIPES[name] = fn
        return fn

    return deco


@recipe("plaza_summer")
def _plaza(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.28:r={SR}[n];"
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.12:r={SR}[p];"
        f"[n]lowpass=f=400,volume=0.55[n1];"
        f"[p]bandpass=f=1200:width_type=h:w=1800,volume=0.35[p1];"
        f"sine=f=95:d={dur:.3f},volume=0.04[rumb];"
        f"[n1][p1][rumb]amix=inputs=3:normalize=0,volume=0.7[out]"
    )


@recipe("brewery_terrace")
def _brewery(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.22:r={SR}[n];"
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.08:r={SR}[p];"
        f"[n]lowpass=f=280,volume=0.5[n1];"
        f"[p]bandpass=f=800:width_type=h:w=900,volume=0.22[p1];"
        f"sine=f=60:d={dur:.3f},volume=0.03[air];"
        f"[n1][p1][air]amix=inputs=3:normalize=0,volume=0.55[out]"
    )


@recipe("phone_intimate")
def _phone_bed(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.08:r={SR}[n];"
        f"[n]lowpass=f=200,volume=0.25[out]"
    )


@recipe("tram_bells")
def _tram(dur: float) -> str:
    return (
        f"sine=f=880:d=0.35,afade=t=in:st=0:d=0.01,afade=t=out:st=0.12:d=0.23,"
        f"volume=0.55,adelay=0[d1];"
        f"sine=f=784:d=0.35,afade=t=in:st=0:d=0.01,afade=t=out:st=0.12:d=0.23,"
        f"volume=0.45,adelay=1100[d2];"
        f"anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        f"[base][d1][d2]amix=inputs=3:normalize=0:dropout_transition=0,volume=0.9[out]"
    )


@recipe("phone_chirp")
def _chirp(dur: float) -> str:
    return (
        f"sine=f=1800:d=0.12,afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.04,"
        f"volume=0.5,adelay=0[c1];"
        f"sine=f=2100:d=0.12,afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.04,"
        f"volume=0.45,adelay=220[c2];"
        f"sine=f=1800:d=0.12,afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.04,"
        f"volume=0.5,adelay=900[c3];"
        f"sine=f=2100:d=0.12,afade=t=in:st=0:d=0.005,afade=t=out:st=0.08:d=0.04,"
        f"volume=0.45,adelay=1120[c4];"
        f"anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        f"[base][c1][c2][c3][c4]amix=inputs=5:normalize=0:dropout_transition=0[out]"
    )


@recipe("box_rings")
def _box(dur: float) -> str:
    parts: list[str] = []
    labels: list[str] = []
    for ci, base in enumerate((0, 1600)):
        for bi, (freq, off) in enumerate(((940, 0), (1180, 180), (940, 360))):
            lab = f"r{ci}{bi}"
            labels.append(lab)
            parts.append(
                f"sine=f={freq}:d=0.14,afade=t=in:st=0:d=0.005,"
                f"afade=t=out:st=0.09:d=0.05,volume=0.65,"
                f"adelay={base + off}[{lab}]"
            )
    labs = "".join(f"[{L}]" for L in labels)
    n = len(labels)
    return (
        ";".join(parts)
        + f";anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        + f"[base]{labs}amix=inputs={n + 1}:normalize=0:dropout_transition=0,"
        f"volume=0.95[out]"
    )


@recipe("canal_street")
def _canal(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.24:r={SR}[n];"
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.10:r={SR}[p];"
        f"[n]lowpass=f=350,volume=0.5[n1];"
        f"[p]bandpass=f=900:width_type=h:w=1400,volume=0.28[p1];"
        f"sine=f=70:d={dur:.3f},volume=0.035[water];"
        f"[n1][p1][water]amix=inputs=3:normalize=0,volume=0.65[out]"
    )


@recipe("hotel_room")
def _hotel(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.06:r={SR}[n];"
        f"[n]lowpass=f=180,volume=0.22[out]"
    )


@recipe("soft_room")
def _soft_room(dur: float) -> str:
    """Neutral quiet bed for auto cuts (ch02 fresh rail)."""
    return (
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.04:r={SR}[n];"
        f"[n]lowpass=f=220,volume=0.18[out]"
    )


@recipe("evening_street")
def _evening(dur: float) -> str:
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.20:r={SR}[n];"
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.09:r={SR}[p];"
        f"[n]lowpass=f=320,volume=0.48[n1];"
        f"[p]bandpass=f=1100:width_type=h:w=1200,volume=0.25[p1];"
        f"sine=f=88:d={dur:.3f},volume=0.03[air];"
        f"[n1][p1][air]amix=inputs=3:normalize=0,volume=0.6[out]"
    )


@recipe("water_splash")
def _splash(dur: float) -> str:
    # Soft splash + brief mid pop for lithium-cell deflagration under S71 VO.
    return (
        f"anoisesrc=d=0.45:c=white:a=0.55:r={SR},"
        f"afade=t=in:st=0:d=0.02,afade=t=out:st=0.18:d=0.27,"
        f"bandpass=f=600:width_type=h:w=900,volume=0.7,adelay=0[splash];"
        f"sine=f=240:d=0.08,afade=t=in:st=0:d=0.005,afade=t=out:st=0.04:d=0.04,"
        f"volume=0.55,adelay=280[pop];"
        f"anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        f"[base][splash][pop]amix=inputs=3:normalize=0:dropout_transition=0,"
        f"volume=0.9[out]"
    )


@recipe("brown_cafe_bar")
def _brown_cafe(dur: float) -> str:
    # Crowded beer-hall murmur: warm wood room + soft mid chatter band.
    return (
        f"anoisesrc=d={dur:.3f}:c=brown:a=0.26:r={SR}[n];"
        f"anoisesrc=d={dur:.3f}:c=pink:a=0.11:r={SR}[p];"
        f"[n]lowpass=f=300,volume=0.52[n1];"
        f"[p]bandpass=f=1000:width_type=h:w=1600,volume=0.30[p1];"
        f"sine=f=55:d={dur:.3f},volume=0.035[room];"
        f"[n1][p1][room]amix=inputs=3:normalize=0,volume=0.62[out]"
    )


@recipe("glass_clink")
def _glass_clink(dur: float) -> str:
    return (
        f"sine=f=1480:d=0.12,afade=t=in:st=0:d=0.002,afade=t=out:st=0.04:d=0.08,"
        f"volume=0.55,adelay=0[a];"
        f"sine=f=2200:d=0.10,afade=t=in:st=0:d=0.002,afade=t=out:st=0.03:d=0.07,"
        f"volume=0.35,adelay=40[b];"
        f"anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        f"[base][a][b]amix=inputs=3:normalize=0:dropout_transition=0,volume=0.9[out]"
    )


@recipe("beads_clatter")
def _beads(dur: float) -> str:
    parts: list[str] = []
    labels: list[str] = []
    for i, (freq, off) in enumerate(((620, 0), (740, 55), (580, 110), (690, 170))):
        lab = f"b{i}"
        labels.append(lab)
        parts.append(
            f"sine=f={freq}:d=0.06,afade=t=in:st=0:d=0.002,"
            f"afade=t=out:st=0.025:d=0.035,volume=0.4,adelay={off}[{lab}]"
        )
    labs = "".join(f"[{L}]" for L in labels)
    n = len(labels)
    return (
        ";".join(parts)
        + f";anullsrc=r={SR}:cl=mono,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[base];"
        + f"[base]{labs}amix=inputs={n + 1}:normalize=0:dropout_transition=0,"
        f"volume=0.85[out]"
    )


def render_entry(entry: dict, force: bool) -> Path:
    recipe_name = entry.get("recipe") or entry["id"]
    if recipe_name not in RECIPES:
        raise SystemExit(f"Unknown recipe {recipe_name!r} for {entry.get('id')}")
    out = ROOT / entry["path"]
    if out.is_file() and not force:
        print(f"  keep {entry['path']}")
        return out
    dur = float(entry.get("duration_seconds") or 8.0)
    fc = RECIPES[recipe_name](dur)
    print(f"  render {entry['path']}  recipe={recipe_name}  {dur:.1f}s")
    write_wav(out, fc, dur)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--sound",
        type=Path,
        default=ROOT / "movie" / "ch01_units_1-37_sound.yaml",
    )
    ap.add_argument("--force", action="store_true", help="Re-render existing stems")
    args = ap.parse_args()
    path = args.sound if args.sound.is_absolute() else ROOT / args.sound
    doc = yaml.safe_load(path.read_text())
    print(f"sound: {path.relative_to(ROOT)}  generator={doc.get('generator')}")
    for bed in doc.get("beds") or []:
        render_entry(bed, args.force)
    for hit in doc.get("hits") or []:
        render_entry(hit, args.force)
    print("done")


if __name__ == "__main__":
    main()
