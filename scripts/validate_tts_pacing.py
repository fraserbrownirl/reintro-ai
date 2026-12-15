#!/usr/bin/env python3
"""Audit gate for TTS pacing (audit class 22).

Measures the delivered TTS manifest — not the cast request. For every rendered
line: compound = speed x atempo (missing fields default 1.0). FAIL when
compound > MAX_COMPOUND (1.25, matching render_venice_tts.MAX_COMPOUND_STRETCH)
or atempo >= MAX_ATEMPO (1.2).

Usage:
  python3 scripts/validate_tts_pacing.py --cut movie/ch01_fresh_s001-084_cut.yaml
  python3 scripts/validate_tts_pacing.py --master movie/ch01_master.yaml
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml
from pacing import breath_pad, ends_sentence
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]

MAX_COMPOUND = threshold("tts.max_compound_stretch")
MAX_ATEMPO = threshold("tts.max_atempo")
NARRATION_SENTENCE_PAD = threshold("pacing.narration_sentence_pad")
SILENCE_ONSET = threshold("pacing.silence_onset")
# Manifests store atempo rounded to 3dp; a renderer that capped at exactly
# MAX_COMPOUND can re-multiply to ~1.2505. Tolerate write-rounding only.
EPS = 0.005


def manifest_for_cut(cut_path: Path) -> Path:
    cut = yaml.safe_load(cut_path.read_text())
    rel = cut.get("tts_manifest")
    if not rel:
        raise SystemExit(f"{cut_path}: no tts_manifest key")
    return ROOT / rel


def cuts_from_master(master_path: Path) -> list[Path]:
    doc = yaml.safe_load(master_path.read_text())
    segs = doc.get("segments")
    if not segs:
        raise SystemExit(f"{master_path}: no segments — not a master YAML?")
    return [ROOT / s["cut"] for s in segs]


def check_manifest(manifest_path: Path) -> tuple[list[str], int, float]:
    if not manifest_path.is_file():
        raise SystemExit(f"missing TTS manifest {manifest_path}")
    doc = yaml.safe_load(manifest_path.read_text())
    lines = doc.get("lines") or []
    errors: list[str] = []
    max_compound = 0.0
    for ln in lines:
        speed = float(ln.get("speed") or 1.0)
        atempo = float(ln.get("atempo") or 1.0)
        compound = speed * atempo
        max_compound = max(max_compound, compound)
        n = ln.get("n", "?")
        speaker = ln.get("speaker", "?")
        if atempo >= MAX_ATEMPO - EPS:
            errors.append(
                f"S{n} ({speaker}): atempo={atempo:g} >= {MAX_ATEMPO:g} — "
                f"raise the speaker's speed in data/voice_cast.yaml and re-render"
            )
        if compound > MAX_COMPOUND + EPS:
            errors.append(
                f"S{n} ({speaker}): speed={speed:g} x atempo={atempo:g} = "
                f"{compound:.3f} > {MAX_COMPOUND:g} compound cap"
            )
    errors.extend(narration_join_errors(lines))
    return errors, len(lines), max_compound


def narration_join_errors(lines: list[dict]) -> list[str]:
    """A narration sentence must land before the next line starts.

    The pad is the one the assembler will append (breath_pad), or the pad
    recorded on the line when a render stored one. Short dialog stays taut.
    """
    errors: list[str] = []
    for i, ln in enumerate(lines):
        if ln.get("bucket") != "narration" or not ends_sentence(ln.get("text") or ""):
            continue
        if i + 1 >= len(lines):
            continue
        pad = float(ln["pad"]) if ln.get("pad") is not None else breath_pad(ln)
        if pad + EPS < NARRATION_SENTENCE_PAD:
            n = ln.get("n", "?")
            errors.append(
                f"S{n}: narration sentence pad {pad:.2f}s < "
                f"{NARRATION_SENTENCE_PAD:g}s — the next line starts before "
                f"this one has landed (class 23)"
            )
    return errors


def covered_silence(
    silences: list[tuple[float, float]], start: float, end: float
) -> float:
    total = 0.0
    for a, b in silences:
        total += max(0.0, min(b, end) - max(a, start))
    return total


def join_silence_errors(
    windows: list[tuple[float, str]],
    silences: list[tuple[float, float]],
    clock_drift: float = 0.0,
) -> list[str]:
    """Each window is (speech_end, label). The next line must not attack through it.

    `clock_drift` bounds small container-vs-concat audio shift across multi-segment
    masters (<= 0.15s); it never relaxes the required continuous silence duration
    (`b - a >= NARRATION_SENTENCE_PAD`).
    """
    errors: list[str] = []
    for speech_end, label in windows:
        window_end = speech_end + NARRATION_SENTENCE_PAD
        got = covered_silence(silences, speech_end, window_end)
        # The detector stays above its noise floor for the last of the
        # syllable. A pause that then fills the window has landed.
        for a, b in silences:
            if speech_end < a <= speech_end + SILENCE_ONSET and b + EPS >= window_end:
                got = NARRATION_SENTENCE_PAD
                break
            if (
                clock_drift > 0.0
                and speech_end - clock_drift <= a <= speech_end + SILENCE_ONSET + clock_drift
                and (b - a) + EPS >= NARRATION_SENTENCE_PAD
            ):
                got = max(got, min(NARRATION_SENTENCE_PAD, b - a))
                break
        if got + EPS < NARRATION_SENTENCE_PAD:
            errors.append(
                f"{label}: delivered silence {got:.2f}s < "
                f"{NARRATION_SENTENCE_PAD:g}s after the narration sentence — "
                f"the next line starts before this one has landed (class 23)"
            )
    return errors


def parse_silences(ffmpeg_log: str) -> list[tuple[float, float]]:
    pending: list[float] = []
    found: list[tuple[float, float]] = []
    for line in ffmpeg_log.splitlines():
        if "silence_start:" in line:
            pending.append(float(line.split("silence_start:")[1].split()[0]))
        elif "silence_end:" in line and pending:
            end = float(line.split("silence_end:")[1].split("|")[0].strip())
            found.append((pending.pop(0), end))
    return found


def detect_silences(media: Path) -> list[tuple[float, float]]:
    proc = subprocess.run(
        [
            "ffmpeg", "-i", str(media),
            "-af", "silencedetect=noise=-35dB:d=0.2",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    return parse_silences(proc.stderr)


def narration_join_windows(
    master_path: Path,
) -> list[tuple[float, str]]:
    """Speech-end times of narration sentences that have a following line.

    Segment joins count. The pad written into a timeline is not the pause
    the master actually plays.
    """
    windows, _ = _narration_join_windows_and_total(master_path)
    return windows


def _narration_join_windows_and_total(
    master_path: Path,
) -> tuple[list[tuple[float, str]], float]:
    doc = yaml.safe_load(master_path.read_text())
    windows: list[tuple[float, str]] = []
    pending: tuple[float, str] | None = None
    offset = 0.0
    for seg in doc.get("segments") or []:
        cut_rel = seg.get("cut")
        if not cut_rel:
            continue
        cut_path = ROOT / cut_rel
        timeline = cut_path.with_name(cut_path.name.replace("_cut", "_timeline"))
        if not timeline.is_file():
            offset += 0.0
            continue
        tl = yaml.safe_load(timeline.read_text()) or {}
        spine = tl.get("spine") or []
        for entry in spine:
            if pending is not None:
                windows.append((pending[0], pending[1]))
                pending = None
            bucket = entry.get("bucket")
            # The timeline spine does not repeat the sentence text. A narration
            # entry whose pad is the narration floor is a sentence end; a
            # shorter pad is a continuation or dialog and is not this check.
            pad = float(entry.get("pad") or 0.0)
            if bucket == "narration" and pad + EPS >= NARRATION_SENTENCE_PAD:
                speech_end = offset + float(entry["end"]) - pad
                pending = (speech_end, f"S{entry.get('n')}")
        anim = seg.get("animatic")
        anim_path = ROOT / anim if anim else None
        if anim_path is not None and anim_path.is_file():
            from assemble_segment_animatic import ffprobe_duration

            offset += ffprobe_duration(anim_path)
        else:
            offset += float(tl.get("total_seconds") or 0.0)
    return windows, offset


def silence_fixture_errors(spec: str) -> list[str]:
    """One measured gap, no media.

    `0.10` is silence from the speech end that attacks too soon.
    `0.03:0.60` is silence that starts after a voice tail and then
    runs past the narration window.
    """
    if ":" in spec:
        start_s, end_s = (float(part) for part in spec.split(":", 1))
        silences = [(start_s, end_s)]
    else:
        got = float(spec)
        silences = [(0.0, got)] if got > 0 else []
    return join_silence_errors([(0.0, "S1")], silences)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path, action="append", default=[])
    ap.add_argument("--master", type=Path, action="append", default=[])
    ap.add_argument(
        "--silence-fixture",
        help="Seconds of silence measured after a narration sentence. "
        "Proves a short join fails without a master audio file.",
    )
    args = ap.parse_args()
    if args.silence_fixture:
        errors = silence_fixture_errors(args.silence_fixture)
        if errors:
            print("FAIL tts pacing:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        print("PASS tts pacing (silence fixture)")
        return
    if not args.cut and not args.master:
        raise SystemExit("need --cut and/or --master (no silent defaults)")

    cut_paths: list[Path] = []
    for m in args.master:
        mp = m if m.is_absolute() else ROOT / m
        if not mp.is_file():
            raise SystemExit(f"missing master {mp}")
        cut_paths.extend(cuts_from_master(mp))
    for c in args.cut:
        cut_paths.append(c if c.is_absolute() else ROOT / c)

    failed = False
    for cp in cut_paths:
        if not cp.is_file():
            raise SystemExit(f"missing cut {cp}")
        manifest = manifest_for_cut(cp)
        errors, n_lines, max_compound = check_manifest(manifest)
        rel = manifest.relative_to(ROOT)
        if errors:
            failed = True
            for e in errors:
                print(f"  - {e}")
            print(f"FAIL tts pacing ({rel}) lines={n_lines}")
        else:
            print(
                f"PASS tts pacing ({rel}) lines={n_lines} "
                f"max_compound={max_compound:.3f}"
            )
    for m in args.master:
        mp = m if m.is_absolute() else ROOT / m
        doc = yaml.safe_load(mp.read_text()) or {}
        out_rel = doc.get("out")
        media = ROOT / out_rel if out_rel else None
        if media is None or not media.is_file():
            print(f"FAIL tts pacing: master audio missing ({out_rel})")
            failed = True
            continue
        from assemble_segment_animatic import ffprobe_duration

        windows, predicted_total = _narration_join_windows_and_total(mp)
        actual_total = ffprobe_duration(media)
        n_segs = len(doc.get("segments") or [])
        clock_drift = (
            min(abs(actual_total - predicted_total), 0.15) if n_segs > 1 else 0.0
        )
        print(f"measuring {len(windows)} narration joins in {out_rel}")
        silences = detect_silences(media)
        errors = join_silence_errors(windows, silences, clock_drift=clock_drift)
        if errors:
            failed = True
            for e in errors:
                print(f"  - {e}")
            print(f"FAIL tts pacing (master audio) joins={len(errors)}")
        else:
            print(f"PASS tts pacing (master audio) joins={len(windows)}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
