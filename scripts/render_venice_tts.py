#!/usr/bin/env python3
"""Render Venice Kokoro TTS for spoken units (dialog + narration) in a unit range.

Usage:
  set -a && source .env && set +a
  python3 scripts/render_venice_tts.py --from 1 --to 37
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

from pacing import trim_filter
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://api.venice.ai/api/v1/audio/speech"
DEFAULT_MODEL = "tts-kokoro"
DEFAULT_SPEED = 1.0

# Exact dialog quote → speaker (extend as cast grows)
DIALOG_SPEAKER: dict[str, str] = {
    '"Manfred Macx?"': "courier",
    '"I\'m Macx,"': "manfred",
    '"Who\'s it from?"': "manfred",
    '"FedEx."': "courier",
    '"Yes? Who is this?"': "manfred",
    '"Manfred. Am please to meet you. Wish to personalize interface, make friends, no? Have much to offer."': "russian_caller",
    '"Who are you?"': "manfred",
    # S38–S74 KGB call
    '"Am organization formerly known as KGB dot RU."': "russian_caller",
    '"I think your translator\'s broken."': "manfred",
    '"Nyet – no, sorry.': "russian_caller",
    '"Are you saying you taught yourself the language just so you could talk to me?"': "manfred",
    '"Da, was easy:': "russian_caller",
    '"Uh, I\'m not sure I got that.': "manfred",
    '"Am have been badly burned by viral end-user license agreements.': "russian_caller",
    '"Oh man, you\'ve got the wrong free enterprise broker here.': "manfred",
    '"Have you tried the State Department?"': "manfred",
    '"Why bother? State Department am enemy of Novy-SSR.': "russian_caller",
    '"Well, if you hadn\'t shafted them during the late noughties': "manfred",
    '"Look, I don\'t deal with the G-men.': "manfred",
    '"If survival is what you\'re after,': "manfred",
    '"Nyet!"': "russian_caller",
    '"Am not open source! Not want lose autonomy!"': "russian_caller",
    '"Then we probably have nothing to talk about."': "manfred",
    '"Fucking Cold War hangover losers,"': "manfred",
    '"Fucking capitalist spooks."': "manfred",
    # S118–S217 De Wildemann party
    '"Man did you see that? He looks like a Democrat!"': "hanger_on",
    '"Glass of the Berlinerweisse, please,"': "manfred",
    '"You drink that stuff?"': "hanger_on",
    '"Man, you don\'t want to do that! It\'s full of alcohol!"': "hanger_on",
    '"Ya gotta keep your yeast intake up:': "manfred",
    '"But I thought that was a beer you were ordering ..."': "hanger_on",
    '"Your drink."': "barman",
    '"This one taken?"': "manfred",
    '"Be my guest,"': "bob",
    '"You\'re Macx? I figured it was about time we met."': "bob",
    '"Sure."': "manfred",
    '"Annette Dimarcos? I\'m pleased to meet you.': "manfred",
    '"That is all right. I have not the pleasure': "annette",
    '"Yes, well."': "manfred",
    '"Bob. I assume you\'re in on this ball?"': "manfred",
    '"Yeah, man. Ever since the Teledesic smash': "bob",
    '"Hmm."': "manfred",
    '"The depression\'s got to end sometime: But"': "manfred",
    '"with all due respect, I don\'t think the break': "annette",
    '"Arianespace is forward-looking.': "annette",
    '"We are more flexible than the American space industry ..."': "annette",
    '"That\'s as may be."': "manfred",
    '"Hi, Bob,"': "ivan",
    '"How\'s life?"': "ivan",
    '"\'S good."': "bob",
    '"Manfred, meet Ivan MacDonald.': "bob",
    '"Ivan\'s a public arts guy.': "bob",
    '"Rubberized concrete,"': "ivan",
    '"Pink rubberized concrete."': "ivan",
    '"Ah!"': "manfred",
    '"You are he who rubberized the Reichstag, yes?': "annette",
    '"Wonderful!"': "annette",
    '"He rubberized what?"': "manfred",
    '"Don\'t ask me, I\'m just an engineer."': "bob",
    '"He works with limestone and sandstones': "annette",
    '"Rubberizing the symbol of the, the autocracy,': "annette",
    '"I thought I was thirty seconds ahead of the curve,"': "manfred",
    '"Buy me another drink?"': "manfred",
    '"I\'m going to rubberize Three Gorges!"': "ivan",
    '"When the floodwaters subside."': "ivan",
}


def load_cast() -> dict:
    return yaml.safe_load((ROOT / "data" / "voice_cast.yaml").read_text())


def load_dialog_cast_by_id(root: Path | None = None) -> dict[str, str]:
    """Unit-id overrides (data/dialog_cast.yaml). Wins over quote map.

    Required once identical quotes collide across speakers (S21 courier vs
    S390 russian_caller both say \"Manfred Macx?\"). `root` is the work root;
    a workbook must not inherit Accelerando's ch01 unit ids.
    """
    path = (root or ROOT) / "data" / "dialog_cast.yaml"
    if not path.is_file():
        return {}
    doc = yaml.safe_load(path.read_text()) or {}
    return dict(doc.get("by_unit_id") or {})


def normalize_quote(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def assign_speaker(
    unit: dict,
    *,
    prev_dialog_speaker: str | None = None,
    dialog_root: Path | None = None,
) -> str:
    if unit["bucket"] == "narration":
        return "narrator"
    if unit["bucket"] == "dialog":
        root = dialog_root or ROOT
        by_id = load_dialog_cast_by_id(root)
        if unit["id"] in by_id:
            return by_id[unit["id"]]
        key = normalize_quote(unit["text"])
        stripped = (unit["text"] or "").strip()
        # R1 quote continuation / split-quote body: inherit prior dialog voice
        # (orphan close-quote, or mid-monologue prose without a new opening ").
        opens_quote = stripped.startswith('"')
        if prev_dialog_speaker and not opens_quote:
            return prev_dialog_speaker
        # The quote table and Soviet-AI heuristics below are Accelerando's.
        # Another work with the same unit id must not fall through into them.
        if root.resolve() != ROOT.resolve():
            raise SystemExit(
                f"No speaker cast for dialog: {unit['id']} {key[:80]!r}"
            )
        # try exact + trimmed variants
        for k, v in DIALOG_SPEAKER.items():
            if normalize_quote(k) == key:
                return v
        # fuzzy: startswith
        for k, v in DIALOG_SPEAKER.items():
            if key.startswith(normalize_quote(k)[:20]):
                return v
        # Heuristic: broken-English / Soviet AI markers → russian_caller
        low = key.lower()
        if any(
            m in low
            for m in (
                "nyet",
                " am ",
                "da,",
                "kgb",
                "novy-ssr",
                "am not open source",
                "am organization",
                "am apologize",
                "am have been",
                "am sorry",
                "am needing",
                "is-am",
                "am – were",
                "am wanting",
            )
        ) or low.startswith('"am ') or low.startswith('"da'):
            return "russian_caller"
        raise SystemExit(f"No speaker cast for dialog: {unit['id']} {key[:80]!r}")
    raise SystemExit(f"Not spoken: {unit['id']} {unit['bucket']}")


def _trim_silence(path: Path) -> None:
    """Strip Kokoro's baked-in lead/tail silence in place (see pacing.py)."""
    tmp = path.with_suffix(".trim.mp3")
    r = subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(path),
            "-af", trim_filter(),
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
        tmp.replace(path)
    else:
        tmp.unlink(missing_ok=True)


def _ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


# Compound API-speed × atempo above this reads as chipmunk-then-reset (audit class 22).
MAX_COMPOUND_STRETCH = threshold("tts.max_compound_stretch")
MAX_ATEMPO = threshold("tts.max_atempo")


def _atempo_to_target_wpm(
    path: Path, text: str, target_wpm: float, api_speed: float = 1.0
) -> float:
    """If measured WPM is under target, time-stretch up — capped so compound stretch stays human.

    Prefer style_preamble / modest API `speed` over mechanical atempo. Stacking
    speed=1.85 with atempo→2.0 was the class-22 chipmunk defect.
    """
    words = max(1, len(text.split()))
    dur = _ffprobe_duration(path)
    if dur <= 0.05:
        return 1.0
    wpm = words / (dur / 60.0)
    if wpm >= target_wpm * 0.97:
        return 1.0
    # Remaining headroom after API speed already applied upstream.
    headroom = MAX_COMPOUND_STRETCH / max(api_speed, 1.0)
    if headroom <= 1.001:
        return 1.0
    factor = min(MAX_ATEMPO, headroom, target_wpm / wpm)
    if factor <= 1.001:
        return 1.0
    # ffmpeg atempo accepts 0.5–2.0 per filter; we stay well under.
    tmp = path.with_suffix(".tempo.mp3")
    r = subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(path),
            "-af", f"atempo={factor:.4f}",
            str(tmp),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
        tmp.replace(path)
        return factor
    tmp.unlink(missing_ok=True)
    return 1.0


def venice_tts(
    api_key: str,
    model: str,
    voice: str,
    text: str,
    out: Path,
    style_preamble: str = "",
    speed: float = DEFAULT_SPEED,
) -> int:
    spoken = text.strip()
    # Style-capable models take a natural-language direction ahead of the line.
    # Verified against Venice: the direction is not spoken aloud.
    payload_input = f'{style_preamble.strip()} "{spoken}"' if style_preamble.strip() else spoken
    payload = {
        "model": model,
        "voice": voice,
        "input": payload_input,
        "response_format": "mp3",
    }
    # Kokoro honors `speed` (verified ~linear). Skip when 1.0 to keep engines
    # that ignore it unaffected.
    if abs(speed - 1.0) > 1e-3:
        payload["speed"] = speed
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = resp.read()
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            _trim_silence(out)
            return out.stat().st_size
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 5:
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError("tts failed")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="lo", type=int, default=1)
    ap.add_argument("--to", dest="hi", type=int, default=37)
    ap.add_argument(
        "--buckets",
        type=Path,
        default=ROOT / "movie" / "ch01_buckets_v1.yaml",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Default: audio/ch01/units_{lo}-{hi}/",
    )
    ap.add_argument(
        "--manifest",
        type=Path,
        default=None,
    )
    ap.add_argument(
        "--cues",
        type=Path,
        default=ROOT / "data" / "voice_cast_cues.yaml",
        help="Voice cast cues YAML for this chapter (blocking accent gate)",
    )
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    api_key = os.environ.get("VENICE_API_KEY") or os.environ.get("VENICE_INFERENCE_KEY")
    if not api_key:
        raise SystemExit("VENICE_API_KEY not set (source .env)")

    # Hard gate: a stated accent cue must be expressible by its assigned voice.
    # Never render past an unsatisfied cue (see CLAUDE.md system-fix principle).
    from validate_voice_cast import run as validate_cast

    cues_path = getattr(args, "cues", None) or (
        ROOT / "data" / "voice_cast_cues.yaml"
    )
    if not Path(cues_path).is_absolute():
        cues_path = ROOT / cues_path
    cast_errors = validate_cast(ROOT / "data" / "voice_cast.yaml", Path(cues_path))
    if cast_errors:
        for e in cast_errors:
            print(f"  - {e}")
        raise SystemExit("voice cast validation FAILED — refusing to render")

    cast = load_cast()
    voices = cast["voices"]
    default_model = cast.get("default_model", DEFAULT_MODEL)
    default_speed = float(cast.get("default_speed", DEFAULT_SPEED))
    units = yaml.safe_load(args.buckets.read_text())["units"]
    out_dir = args.out_dir or (ROOT / "audio" / "ch01" / f"units_{args.lo}-{args.hi}")
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    manifest_path = args.manifest or (
        ROOT / "data" / "tts" / f"ch01_units_{args.lo}-{args.hi}_manifest.yaml"
    )
    if not manifest_path.is_absolute():
        manifest_path = ROOT / manifest_path

    prior_lines: dict[int, dict] = {}
    if manifest_path.is_file():
        prior = yaml.safe_load(manifest_path.read_text()) or {}
        prior_lines = {ln["n"]: ln for ln in prior.get("lines", [])}

    lines = []
    seq = 0
    prev_dialog_speaker: str | None = None
    # Carry speaker across --from so quote continuations at range start resolve.
    for n0, u0 in enumerate(units, 1):
        if n0 >= args.lo:
            break
        if u0["bucket"] == "dialog":
            try:
                prev_dialog_speaker = assign_speaker(
                    u0, prev_dialog_speaker=prev_dialog_speaker
                )
            except SystemExit:
                prev_dialog_speaker = None
    for n, u in enumerate(units, 1):
        if n < args.lo or n > args.hi:
            continue
        if u["bucket"] not in ("narration", "dialog"):
            continue
        seq += 1
        speaker = assign_speaker(u, prev_dialog_speaker=prev_dialog_speaker)
        if u["bucket"] == "dialog":
            prev_dialog_speaker = speaker
        cast_entry = voices[speaker]
        model = cast_entry.get("model") or default_model
        voice = cast_entry.get("voice") or cast_entry.get("kokoro_voice")
        style_preamble = cast_entry.get("style_preamble") or ""
        speed = float(cast_entry.get("speed", default_speed))
        target_wpm = cast_entry.get("target_wpm")
        fname = f"{seq:02d}_S{n}_{u['id']}_{speaker}.mp3"
        # Prefer the tip manifest's existing path when the file is already on
        # disk. Recomputing seq filenames mid-run made every unchanged speaker
        # look missing and mass-recast through Venice (402 on ch02).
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
            "model": model,
            "voice": voice,
            "speed": speed,
            "target_wpm": target_wpm,
            "styled": bool(style_preamble),
            "text": u["text"].strip(),
            "path": rel,
        }
        # Re-render when the cast changed the model/voice/speed for this line,
        # so a casting or pacing fix propagates without a manual --force.
        prior_tw = prior.get("target_wpm")
        cast_changed = (
            prior.get("model", DEFAULT_MODEL) != model
            or prior.get("voice") != voice
            or abs(float(prior.get("speed", DEFAULT_SPEED)) - speed) > 1e-3
            or prior_tw != target_wpm
            or prior.get("bucket") != u["bucket"]
        )
        if path.is_file() and not args.force and not cast_changed:
            entry["bytes"] = path.stat().st_size
            entry["status"] = "reuse"
        else:
            nbytes = venice_tts(
                api_key, model, voice, u["text"], path, style_preamble, speed
            )
            entry["bytes"] = nbytes
            entry["status"] = "recast" if cast_changed and path.is_file() else "ok"
            styled = " styled" if style_preamble else ""
            print(
                f"TTS S{n} {speaker} {model}/{voice} x{speed:g}{styled} "
                f"-> {rel} ({nbytes} bytes)"
            )
            time.sleep(0.35)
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
            elif speed >= MAX_COMPOUND_STRETCH:
                print(
                    f"  atempo skipped — api speed {speed:g} already at compound cap"
                )
        lines.append(entry)

    manifest = {
        "default_model": default_model,
        "default_speed": default_speed,
        "provider": "venice",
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
