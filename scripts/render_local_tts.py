#!/usr/bin/env python3
"""Render free local TTS (macOS `say`) for spoken units — same manifest contract as Venice.

No VENICE_API_KEY. Writes mp3 paths + speed/atempo fields that cut/assemble already consume.

Usage:
  python3 scripts/render_local_tts.py \\
    --buckets movie/ch04_buckets_v1.yaml \\
    --out-dir audio/ch04/fresh_v1 \\
    --manifest data/tts/ch04_fresh_v1_manifest.yaml \\
    --cues data/voice_cast_cues_ch04.yaml
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

import yaml

from pacing import trim_filter
from render_venice_tts import (
    MAX_ATEMPO,
    MAX_COMPOUND_STRETCH,
    _atempo_to_target_wpm,
    _ffprobe_duration,
    assign_speaker,
    load_cast,
)

ROOT = Path(__file__).resolve().parents[1]

from workroot import add_work_argument, resolve_work  # noqa: E402
DEFAULT_RATE = 185  # say -r words-per-minute-ish
DEFAULT_SPEED = 1.0


def _trim_silence(path: Path) -> None:
    tmp = path.with_suffix(".trim.mp3")
    r = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-af",
            trim_filter(),
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
        tmp.replace(path)
    else:
        tmp.unlink(missing_ok=True)


def macos_say_tts(voice: str, text: str, out: Path, rate: int) -> int:
    """say → AIFF → mp3; strip lead/tail silence."""
    spoken = (text or "").strip()
    if not spoken:
        raise SystemExit(f"empty TTS text for {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="a5_say_") as td:
        aiff = Path(td) / "clip.aiff"
        # -o writes AIFF/CAF; avoid interactive playback.
        r = subprocess.run(
            ["say", "-v", voice, "-r", str(rate), "-o", str(aiff), spoken],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0 or not aiff.is_file():
            raise RuntimeError(
                f"say failed voice={voice!r}: {r.stderr or r.stdout or r.returncode}"
            )
        mp3_tmp = Path(td) / "clip.mp3"
        r2 = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(aiff),
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "4",
                str(mp3_tmp),
            ],
            capture_output=True,
            text=True,
        )
        if r2.returncode != 0 or not mp3_tmp.is_file():
            raise RuntimeError(f"ffmpeg mp3 failed: {r2.stderr or r2.returncode}")
        out.write_bytes(mp3_tmp.read_bytes())
    _trim_silence(out)
    return out.stat().st_size


def say_rate_for(entry: dict, default_rate: int, default_speed: float) -> int:
    if entry.get("say_rate") is not None:
        return int(entry["say_rate"])
    speed = float(entry.get("speed", default_speed))
    # Map Venice-style speed multipliers onto say -r.
    return max(120, min(280, int(round(default_rate * speed))))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="lo", type=int, default=1)
    ap.add_argument("--to", dest="hi", type=int, default=10_000)
    # Every per-chapter path derives from --chapter. These used to default to
    # ch04, so a bare run rendered ch04's voice over whatever chapter you meant.
    ap.add_argument(
        "--chapter", type=int, default=None, help="derives buckets/cues/manifest/out-dir"
    )
    add_work_argument(ap)
    ap.add_argument("--buckets", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--manifest", type=Path, default=None)
    ap.add_argument("--cues", type=Path, default=None)
    ap.add_argument(
        "--cast",
        type=Path,
        default=None,
        help="Cast YAML; free path uses say_voice / say_rate per speaker. "
        "Default: <work>/data/voice_cast.yaml",
    )
    ap.add_argument("--force", action="store_true")
    ap.add_argument(
        "--skip-cast-validate",
        action="store_true",
        help="Dev only — skip validate_voice_cast gate",
    )
    args = ap.parse_args()
    work = resolve_work(args.work)
    root = work.root
    if args.cast is None:
        args.cast = root / "data" / "voice_cast.yaml"

    if args.chapter:
        nn = f"{args.chapter:02d}"
        args.buckets = args.buckets or root / "movie" / f"ch{nn}_buckets_v1.yaml"
        args.cues = args.cues or root / "data" / f"voice_cast_cues_ch{nn}.yaml"
        args.manifest = args.manifest or (
            root / "data" / "tts" / f"ch{nn}_fresh_v1_manifest.yaml"
        )
        args.out_dir = args.out_dir or root / "audio" / f"ch{nn}" / "fresh_v1"
    missing = [
        name
        for name in ("buckets", "cues", "manifest", "out_dir")
        if getattr(args, name) is None
    ]
    if missing:
        raise SystemExit(
            f"give --chapter N, or all of: {', '.join('--' + m.replace('_', '-') for m in missing)}"
        )

    cast_path = args.cast if args.cast.is_absolute() else ROOT / args.cast
    cues_path = args.cues if args.cues.is_absolute() else ROOT / args.cues
    if not args.skip_cast_validate:
        from validate_voice_cast import run as validate_cast

        cast_errors = validate_cast(cast_path, cues_path)
        if cast_errors:
            for e in cast_errors:
                print(f"  - {e}")
            raise SystemExit("voice cast validation FAILED — refusing to render")

    cast = yaml.safe_load(cast_path.read_text())
    voices = cast["voices"]
    default_speed = float(cast.get("free_default_speed", cast.get("default_speed", DEFAULT_SPEED)))
    default_rate = int(cast.get("free_default_rate", DEFAULT_RATE))
    units = yaml.safe_load(args.buckets.read_text())["units"]
    out_dir = args.out_dir if args.out_dir.is_absolute() else ROOT / args.out_dir
    manifest_path = (
        args.manifest if args.manifest.is_absolute() else ROOT / args.manifest
    )

    prior_lines: dict[int, dict] = {}
    if manifest_path.is_file():
        prior = yaml.safe_load(manifest_path.read_text()) or {}
        prior_lines = {ln["n"]: ln for ln in prior.get("lines", [])}

    lines = []
    seq = 0
    prev_dialog_speaker: str | None = None
    for n0, u0 in enumerate(units, 1):
        if n0 >= args.lo:
            break
        if u0["bucket"] == "dialog":
            try:
                prev_dialog_speaker = assign_speaker(
                    u0,
                    prev_dialog_speaker=prev_dialog_speaker,
                    dialog_root=root,
                )
            except SystemExit:
                prev_dialog_speaker = None

    for n, u in enumerate(units, 1):
        if n < args.lo or n > args.hi:
            continue
        if u["bucket"] not in ("narration", "dialog"):
            continue
        seq += 1
        speaker = assign_speaker(
            u, prev_dialog_speaker=prev_dialog_speaker, dialog_root=root
        )
        if u["bucket"] == "dialog":
            prev_dialog_speaker = speaker
        if speaker not in voices:
            raise SystemExit(f"No cast entry for speaker {speaker!r} (S{n})")
        cast_entry = voices[speaker]
        voice = cast_entry.get("say_voice") or cast_entry.get("voice")
        if not voice:
            raise SystemExit(f"{speaker}: missing say_voice for free TTS")
        rate = say_rate_for(cast_entry, default_rate, default_speed)
        # Manifest speed: normalize say rate to ~1.0 baseline for pacing gate.
        speed = round(rate / float(default_rate), 3)
        target_wpm = cast_entry.get("target_wpm")
        fname = f"{seq:02d}_S{n}_{u['id']}_{speaker}.mp3"
        prior = prior_lines.get(n) or {}
        prior_rel = prior.get("path")
        prior_path = (ROOT / prior_rel) if prior_rel else None
        if prior_path is not None and prior_path.is_file():
            path = prior_path
            rel = str(prior_rel)
        else:
            path = out_dir / fname
            rel = str(path.relative_to(ROOT))
        entry = {
            "seq": seq,
            "n": n,
            "id": u["id"],
            "bucket": u["bucket"],
            "speaker": speaker,
            "model": "macos_say",
            "voice": voice,
            "speed": speed,
            "say_rate": rate,
            "target_wpm": target_wpm,
            "styled": False,
            "text": u["text"].strip(),
            "path": rel,
        }
        cast_changed = (
            prior.get("model") != "macos_say"
            or prior.get("voice") != voice
            or abs(float(prior.get("speed", DEFAULT_SPEED)) - speed) > 1e-3
            or prior.get("say_rate") != rate
            or prior.get("target_wpm") != target_wpm
            or prior.get("bucket") != u["bucket"]
        )
        if path.is_file() and not args.force and not cast_changed:
            entry["bytes"] = path.stat().st_size
            entry["status"] = "reuse"
        else:
            nbytes = macos_say_tts(voice, u["text"], path, rate)
            entry["bytes"] = nbytes
            entry["status"] = "recast" if cast_changed and path.is_file() else "ok"
            print(f"TTS S{n} {speaker} say/{voice} -r{rate} -> {rel} ({nbytes} bytes)")
        if target_wpm is not None and path.is_file():
            factor = _atempo_to_target_wpm(
                path, u["text"].strip(), float(target_wpm), api_speed=speed
            )
            entry["atempo"] = round(factor, 3)
            entry["bytes"] = path.stat().st_size
            if factor > 1.001:
                print(
                    f"  atempo x{factor:.3f} → target_wpm={target_wpm} "
                    f"(compound≤{MAX_COMPOUND_STRETCH} with speed={speed:g})"
                )
        lines.append(entry)

    manifest = {
        "default_model": "macos_say",
        "default_speed": default_speed,
        "default_rate": default_rate,
        "provider": "macos_say",
        "unit_range": [args.lo, args.hi],
        "count": len(lines),
        "lines": lines,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=100)
    )
    print(f"wrote {manifest_path} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
