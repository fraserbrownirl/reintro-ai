#!/usr/bin/env python3
"""Assemble an illustrated-audiobook animatic from a *directed* cut.

Taste lives in the cut YAML + `.cursor/skills/illustrated-audiobook-cut`.
This script only executes: VO bed, Ken Burns, cross-dissolves, sound mix, mux.

Usage:
  python3 scripts/validate_cut.py --cut movie/ch02_fresh_s001-008_cut_v5.yaml
  python3 scripts/validate_sound.py --cut movie/ch02_fresh_s001-008_cut_v5.yaml
  python3 scripts/assemble_segment_animatic.py --cut movie/ch02_fresh_s001-008_cut_v5.yaml
  # out/timeline default from cut stem: out/video/<seg>_v5.mp4 + movie/<seg>_timeline_v5.yaml
"""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FPS = 24
W, H = 1920, 1080
FADE = 0.6
PRESETS = ("push", "pull", "pan_r", "pan_l", "drift_up", "hold_breath")


def clip_render_seconds(shot_seconds: float, shot_count: int, fade: float = FADE) -> float:
    """How long each shot clip is rendered before the dissolve chain.

    A cross-dissolve overlaps the next shot by `fade`. Every clip in a
    multi-shot chain is rendered that much longer, including the last. The
    overlap is borrowed from the extension, and the chain lasts the sum of
    the holds. Leaving the last clip unextended makes the picture `fade`
    shorter than the voice, and the mux then cuts the narration breath off
    the end of the segment.
    """
    if shot_count > 1:
        return shot_seconds + fade
    return shot_seconds


def xfade_output_seconds(holds: list[float], fade: float = FADE) -> float:
    """Duration of the dissolve chain `build_video_track` writes.

    ffmpeg's xfade output lasts `offset + second_input`. With the offset this
    assembler uses (each hold, minus one fade), that equals the sum of the
    holds only when the last clip carries the same fade extension as the rest.
    """
    if not holds:
        return 0.0
    if len(holds) == 1:
        return holds[0]
    clips = [clip_render_seconds(s, len(holds), fade) for s in holds]
    acc = 0.0
    dur = clips[0]
    for i in range(1, len(clips)):
        acc += holds[i - 1]
        dur = (acc - fade) + clips[i]
    return dur

from cut_timing import build_spoken_spine, collect_pre_rolls
from framing import effective_preset, video_filter


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(
            f"cmd failed ({r.returncode}): {' '.join(cmd)}\n{r.stderr[-2000:]}"
        )


def ffprobe_duration(path: Path) -> float:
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


def render_shot(plate: Path, seconds: float, preset: str, fr: dict, out: Path) -> None:
    frames = max(int(round(seconds * FPS)), 1)
    run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-i", str(plate),
            "-t", f"{seconds:.3f}",
            "-vf", video_filter(fr, preset, frames, FPS),
            "-an", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            str(out),
        ]
    )


def resolve_shots(
    cut: dict, spine: list[dict], plates: dict[str, dict], framings: dict[str, dict]
) -> list[dict]:
    by_n = {s["n"]: s for s in spine}
    out: list[dict] = []
    for i, sh in enumerate(cut["shots"]):
        fn, tn = sh["from_spoken"], sh.get("through_spoken", sh["from_spoken"])
        start = by_n[fn]["start"] + float(sh.get("at_offset_seconds") or 0.0)
        if sh.get("hold_seconds") is not None:
            end = start + float(sh["hold_seconds"])
        else:
            end = by_n[tn]["end"]
        p = plates[sh["plate_id"]]
        over = [
            s["n"]
            for s in spine
            if s["start"] < end - 1e-6 and s["end"] > start + 1e-6
        ]
        fr = framings[sh["plate_id"]]
        wanted = sh.get("motion_preset") or PRESETS[i % len(PRESETS)]
        granted = effective_preset(fr, wanted)
        out.append(
            {
                "plate_id": sh["plate_id"],
                "plate": p["still_path"],
                "source_unit_n": p["source_unit_n"],
                "stages_phrase": p.get("stages_phrase", ""),
                "why": sh["why"],
                "from_spoken": fn,
                "through_spoken": tn,
                "start": round(start, 3),
                "seconds": round(end - start, 3),
                "spans_spoken_units": over,
                "motion_preset": granted,
                "motion_requested": wanted,
                "pre_roll_seconds": sh.get("pre_roll_seconds"),
                "framing": {
                    "crop": [fr["crop_x"], fr["crop_y"], fr["crop_w"], fr["crop_h"]],
                    "max_zoom": fr["max_zoom"],
                    "anchor": fr["anchor"],
                },
            }
        )
    return out


def build_video_track(clips: list[Path], durs: list[float], out: Path) -> None:
    if len(clips) == 1:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clips[0]),
             "-c", "copy", str(out)])
        return
    cmd: list[str] = ["ffmpeg", "-y", "-loglevel", "error"]
    for c in clips:
        cmd += ["-i", str(c)]
    parts: list[str] = []
    label = "0:v"
    offset = 0.0
    for i in range(1, len(clips)):
        offset += durs[i - 1]
        nxt = f"x{i}"
        parts.append(
            f"[{label}][{i}:v]xfade=transition=fade:duration={FADE:.3f}:"
            f"offset={offset - FADE:.3f}[{nxt}]"
        )
        label = nxt
    cmd += [
        "-filter_complex", ";".join(parts),
        "-map", f"[{label}]",
        "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        str(out),
    ]
    run(cmd)


def build_audio_bed(spine: list[dict], work: Path, out: Path) -> None:
    pads: list[Path] = []
    for i, s in enumerate(spine):
        pad = work / f"bed_{i:02d}_S{s['n']}.wav"
        pre = float(s.get("pre_roll") or 0.0)
        # Unit duration includes D9 pre-roll silence, then speech + breath pad.
        if pre > 1e-6:
            af = (
                f"adelay={int(round(pre * 1000))}|{int(round(pre * 1000))},"
                f"apad=whole_dur={s['seconds']:.3f}"
            )
        else:
            af = f"apad=whole_dur={s['seconds']:.3f}"
        run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(ROOT / s["audio"]),
                "-af", af,
                "-t", f"{s['seconds']:.3f}",
                "-ar", "48000", "-ac", "1",
                str(pad),
            ]
        )
        pads.append(pad)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        for p in pads:
            fh.write(f"file '{p}'\n")
        list_path = Path(fh.name)
    try:
        run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(list_path),
                "-ar", "48000", "-ac", "1",
                str(out),
            ]
        )
    finally:
        list_path.unlink(missing_ok=True)
        for p in pads:
            p.unlink(missing_ok=True)


def resolve_sound(
    sound: dict, spine: list[dict]
) -> tuple[list[dict], list[dict]]:
    """Map beds/hits onto absolute times from the spoken spine."""
    by_n = {s["n"]: s for s in spine}
    beds_out: list[dict] = []
    for bed in sound.get("beds") or []:
        fn, tn = bed["from_spoken"], bed["through_spoken"]
        start = by_n[fn]["start"]
        end = by_n[tn]["end"]
        beds_out.append(
            {
                **bed,
                "start": round(start, 3),
                "end": round(end, 3),
                "seconds": round(end - start, 3),
            }
        )
    hits_out: list[dict] = []
    for hit in sound.get("hits") or []:
        at = hit["at_spoken"]
        # Hits sync to speech, not to D9 pre-roll silence.
        speech0 = by_n[at].get("audio_start", by_n[at]["start"])
        start = speech0 + float(hit.get("at_offset_seconds") or 0.0)
        hits_out.append({**hit, "start": round(start, 3)})
    return beds_out, hits_out


def _loop_bed_segment(
    stem: Path,
    window_s: float,
    level_db: float,
    fade_in: float,
    fade_out: float,
    out: Path,
) -> None:
    """Loop stem to fill window_s, apply fades + level."""
    stem_dur = max(ffprobe_duration(stem), 0.05)
    # Build a long enough loop via stream_loop, then trim.
    loops = max(int(window_s / stem_dur) + 2, 1)
    vol = 10 ** (level_db / 20.0)
    fi = max(fade_in, 0.0)
    fo = max(fade_out, 0.0)
    fo_start = max(window_s - fo, 0.0)
    af = (
        f"volume={vol:.6f},"
        f"afade=t=in:st=0:d={fi:.3f},"
        f"afade=t=out:st={fo_start:.3f}:d={fo:.3f}"
    )
    run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-stream_loop", str(loops),
            "-i", str(stem),
            "-t", f"{window_s:.3f}",
            "-af", af,
            "-ar", "48000", "-ac", "1",
            str(out),
        ]
    )


def mix_vo_with_sound(
    vo: Path,
    beds: list[dict],
    hits: list[dict],
    total: float,
    work: Path,
    out: Path,
) -> None:
    """Mix VO + place beds + accent hits into one mono bed."""
    inputs: list[Path] = [vo]
    filters: list[str] = ["[0:a]aformat=sample_rates=48000:channel_layouts=mono[vo]"]
    mix_labels = ["[vo]"]

    for i, bed in enumerate(beds):
        seg = work / f"sfx_bed_{i:02d}_{bed['id']}.wav"
        _loop_bed_segment(
            ROOT / bed["path"],
            bed["seconds"],
            float(bed.get("level_db", -20)),
            float(bed.get("fade_in", 0.5)),
            float(bed.get("fade_out", 0.5)),
            seg,
        )
        # Pad with silence before/after to full timeline length.
        padded = work / f"sfx_bed_{i:02d}_{bed['id']}_pad.wav"
        delay_ms = int(round(bed["start"] * 1000))
        run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(seg),
                "-af",
                f"adelay={delay_ms}|{delay_ms},apad=whole_dur={total:.3f}",
                "-t", f"{total:.3f}",
                "-ar", "48000", "-ac", "1",
                str(padded),
            ]
        )
        idx = len(inputs)
        inputs.append(padded)
        lab = f"b{i}"
        filters.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=mono[{lab}]"
        )
        mix_labels.append(f"[{lab}]")

    for i, hit in enumerate(hits):
        stem = ROOT / hit["path"]
        idx = len(inputs)
        inputs.append(stem)
        delay_ms = int(round(hit["start"] * 1000))
        vol = 10 ** (float(hit.get("level_db", -14)) / 20.0)
        lab = f"h{i}"
        filters.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=mono,"
            f"volume={vol:.6f},adelay={delay_ms}|{delay_ms},"
            f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[{lab}]"
        )
        mix_labels.append(f"[{lab}]")

    n = len(mix_labels)
    filters.append(
        "".join(mix_labels)
        + f"amix=inputs={n}:normalize=0:dropout_transition=0[mix]"
    )
    cmd: list[str] = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in inputs:
        cmd += ["-i", str(p)]
    cmd += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[mix]",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-t",
        f"{total:.3f}",
        str(out),
    ]
    run(cmd)


def derived_outs(cut_path: Path) -> tuple[Path, Path]:
    """Map movie/<seg>_cut[_vN].yaml → out/video/<seg>[_vN].mp4 + timeline."""
    stem = cut_path.stem
    m = re.match(r"^(.*)_cut(_v\d+)?$", stem)
    if m:
        base, ver = m.group(1), m.group(2) or ""
        vid = f"{base}{ver}.mp4"
        tl = f"{base}_timeline{ver}.yaml"
    else:
        vid = f"{stem}.mp4"
        tl = f"{stem}_timeline.yaml"
    return ROOT / "out" / "video" / vid, cut_path.parent / tl


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--cut",
        type=Path,
        required=True,
        help="Directed cut YAML (required taste artifact)",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Animatic mp4 (default: derived from cut stem under out/video/)",
    )
    ap.add_argument(
        "--timeline-out",
        type=Path,
        default=None,
        help="Timeline YAML (default: derived from cut stem beside the cut)",
    )
    args = ap.parse_args()

    cut_path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    if not cut_path.is_file():
        raise SystemExit(
            f"No cut YAML at {cut_path}. Author one first "
            f"(see .cursor/skills/illustrated-audiobook-cut)."
        )
    derived_out, derived_tl = derived_outs(cut_path)
    out_path = (
        (args.out if args.out.is_absolute() else ROOT / args.out)
        if args.out
        else derived_out
    )
    timeline_path = (
        (
            args.timeline_out
            if args.timeline_out.is_absolute()
            else ROOT / args.timeline_out
        )
        if args.timeline_out
        else derived_tl
    )

    # Hard gate: cut must pass taste-structure validation before ffmpeg work.
    from validate_cut import validate
    from validate_sound import validate as validate_sound

    errors = validate(cut_path)
    if errors:
        for e in errors:
            print(f"  - {e}")
        raise SystemExit("cut validation FAILED — refusing to assemble")

    cut = yaml.safe_load(cut_path.read_text())
    sound_doc = None
    sound_beds: list[dict] = []
    sound_hits: list[dict] = []
    if cut.get("sound"):
        sound_path = ROOT / cut["sound"]
        s_errs = validate_sound(sound_path, cut_path)
        if s_errs:
            for e in s_errs:
                print(f"  - {e}")
            raise SystemExit("sound validation FAILED — refusing to assemble")
        sound_doc = yaml.safe_load(sound_path.read_text())

    lo, hi = cut["unit_range"]
    plates_path = ROOT / cut["plates"]
    plates_pkg = yaml.safe_load(plates_path.read_text())
    from source_figures import merged_plates

    plates_pkg["plates"] = merged_plates(plates_pkg.get("plates") or [], plates_path)
    plates = {p["id"]: p for p in plates_pkg["plates"]}

    # Hard gate: plate ids collide across chapters — refuse foreign twin bytes.
    import re
    from validate_plate_provenance import check_plates, work_root_for

    chapter = None
    for blob in (cut.get("package_id"), plates_pkg.get("package_id"), cut.get("buckets")):
        if not blob:
            continue
        m = re.search(r"ch0*(\d+)", str(blob))
        if m:
            chapter = int(m.group(1))
            break
    if chapter is None and cut.get("buckets"):
        buckets = yaml.safe_load((ROOT / cut["buckets"]).read_text())
        m = re.search(r"ch0*(\d+)", str(buckets.get("package_id") or ""))
        if m:
            chapter = int(m.group(1))
    if chapter is not None:
        tip_ids = {sh["plate_id"] for sh in cut.get("shots") or [] if sh.get("plate_id")}
        prov_errs, _ = check_plates(
            plates_pkg.get("plates") or [],
            chapter,
            only_ids=tip_ids,
            artifact_root=work_root_for(plates_path),
        )
        if prov_errs:
            for e in prov_errs:
                print(f"  - {e}")
            raise SystemExit(
                "plate provenance FAILED (audit class 27) — refusing to assemble "
                "foreign-chapter / wrong-package stills"
            )

        from validate_plate_derivation import check as check_derivation

        locks_path = plates_path.with_name(
            plates_path.name.split("_plates")[0] + "_scene_locks.yaml"
        )
        if locks_path.is_file():
            deriv_errs, _deriv_warns = check_derivation(
                plates_path, locks_path, tip_ids, require_stills=False
            )
            if deriv_errs:
                for e in deriv_errs:
                    print(f"  - {e}")
                raise SystemExit(
                    "plate derivation FAILED (R-P2 / class 24) — refusing to "
                    "assemble a fresh roll of a place the scene already locked"
                )

    # Hard gate: a plate whose composition cannot survive the 16:9 crop must be
    # regenerated, not silently decapitated on the way into the cut.
    # Gate only tip-selected plates — unused inventory may still be harvesting.
    from validate_plates import validate as validate_plates

    tip_ids = {sh["plate_id"] for sh in cut.get("shots") or [] if sh.get("plate_id")}
    p_errs, framing_doc = validate_plates(plates_path, only_ids=tip_ids)
    if p_errs:
        for e in p_errs:
            print(f"  - {e}")
        raise SystemExit("plate framing gate FAILED — refusing to assemble")
    framings = {f["plate_id"]: f for f in framing_doc["framings"]}
    # Framing resolve may repair lagged still_path → id-keyed file; assemble must
    # use the measured path, not the stale YAML cell.
    for fr in framing_doc["framings"]:
        if fr["plate_id"] in plates:
            plates[fr["plate_id"]]["still_path"] = fr["still_path"]

    framing_path = plates_path.with_name(
        plates_path.stem.replace("_plates", "") + "_framing.yaml"
    )
    # Merge tip framings into any existing chapter framing doc so progressive
    # assembly does not wipe measurements for other segments.
    if framing_path.exists():
        prev = yaml.safe_load(framing_path.read_text()) or {}
        by_id = {f["plate_id"]: f for f in (prev.get("framings") or [])}
        by_id.update(framings)
        framing_doc = dict(prev)
        framing_doc["framings"] = list(by_id.values())
        framing_doc["plate_count"] = len(framing_doc["framings"])
        framing_doc["failing"] = [
            f["plate_id"] for f in framing_doc["framings"] if not f.get("ok", True)
        ]
    # Rewriting an unchanged measurement bumps the file and the gauge sends
    # the run back to the cut, which depends on framing. Write only a change.
    previous = {}
    if framing_path.exists():
        previous = {
            f["plate_id"]: f
            for f in (yaml.safe_load(framing_path.read_text()) or {}).get("framings") or []
        }
    current = {f["plate_id"]: f for f in framing_doc["framings"]}
    if previous != current:
        framing_path.write_text(
            yaml.safe_dump(framing_doc, sort_keys=False, allow_unicode=True, width=100)
        )
    framings = {f["plate_id"]: f for f in framing_doc["framings"]}
    tts = yaml.safe_load((ROOT / cut["tts_manifest"]).read_text())
    tts_by_n = {ln["n"]: ln for ln in tts["lines"]}
    # Drop TTS lines whose units are no longer spoken (e.g. reclassified).
    units = yaml.safe_load((ROOT / cut["buckets"]).read_text())["units"]
    spoken_ns = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    }
    tts_by_n = {n: ln for n, ln in tts_by_n.items() if n in spoken_ns}

    pre_rolls = collect_pre_rolls(cut["shots"])
    spine = build_spoken_spine(
        units, lo, hi, tts_by_n, pre_rolls, ffprobe_duration, ROOT
    )
    shots = resolve_shots(cut, spine, plates, framings)
    total = spine[-1]["end"]
    if sound_doc:
        sound_beds, sound_hits = resolve_sound(sound_doc, spine)

    print(f"cut: {cut_path.relative_to(ROOT)}")
    for b in cut.get("scene_brief") or []:
        print(f"  scene {b['scene']} S{b['units'][0]}–S{b['units'][1]}: {b['intention'][:90]}")
    if sound_doc:
        print(
            f"  sound: {cut['sound']}  "
            f"{len(sound_beds)} beds · {len(sound_hits)} hits"
        )
    print(
        f"\nVO bed: {total:.2f}s | {len(shots)} directed shots "
        f"(inventory had {len(plates)} plates; "
        f"{len(plates) - len({s['plate_id'] for s in shots})} unused — OK)\n"
    )

    pkg = cut.get("package_id") or cut_path.stem
    work = ROOT / "out" / pkg / "_work"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("*.mp4"):
        old.unlink()
    for old in work.glob("*.wav"):
        old.unlink()

    clips: list[Path] = []
    durs: list[float] = []
    for i, sh in enumerate(shots):
        length = clip_render_seconds(sh["seconds"], len(shots))
        clip = work / f"shot_{i:02d}_{sh['plate_id']}.mp4"
        motion = sh["motion_preset"]
        if motion != sh["motion_requested"]:
            motion = f"{motion} (from {sh['motion_requested']}: framing too tight)"
        print(
            f"shot {i:02d} {sh['plate_id']:<14} "
            f"{sh['start']:6.2f}s +{sh['seconds']:5.2f}s "
            f"S{sh['spans_spoken_units']}  {motion}  — {sh['why'][:60]}"
        )
        render_shot(
            ROOT / sh["plate"], length, sh["motion_preset"],
            framings[sh["plate_id"]], clip,
        )
        clips.append(clip)
        durs.append(sh["seconds"])

    video = work / "_video_track.mp4"
    vo = work / "_vo_bed.wav"
    audio = work / "_audio_bed.wav"
    print("\nbuilding video track (cross-dissolves)…")
    build_video_track(clips, durs, video)
    print("building VO bed…")
    build_audio_bed(spine, work, vo)
    if sound_beds or sound_hits:
        print(
            f"mixing sound ({len(sound_beds)} beds, {len(sound_hits)} hits)…"
        )
        for b in sound_beds:
            print(
                f"  bed {b['id']:<18} {b['start']:6.2f}s–{b['end']:6.2f}s  "
                f"{b.get('level_db')}dB  — {b['why'][:60]}"
            )
        for h in sound_hits:
            print(
                f"  hit {h['id']:<18} @{h['start']:6.2f}s  "
                f"{h.get('level_db')}dB  — {h['why'][:60]}"
            )
        mix_vo_with_sound(vo, sound_beds, sound_hits, total, work, audio)
    else:
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(vo), "-c", "copy", str(audio)])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(video), "-i", str(audio),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(out_path),
        ]
    )

    timeline_doc = {
        "package_id": cut.get("package_id") or cut_path.stem,
        "cut": str(cut_path.relative_to(ROOT)),
        "sound": cut.get("sound"),
        "skill": ".cursor/skills/illustrated-audiobook-cut",
        "unit_range": [lo, hi],
        "generator_stills": "cursor_generate_image",
        "generator_tts": tts.get("provider") or tts.get("default_model") or "unknown",
        "generator_sfx": (sound_doc or {}).get("generator"),
        "framing": str(framing_path.relative_to(ROOT)),
        "prompt_source": plates_pkg.get("prompt_source") or "description_only",
        "out": str(out_path.relative_to(ROOT)),
        "total_seconds": round(total, 3),
        "shot_count": len(shots),
        "inventory_plate_count": len(plates),
        "scene_brief": cut.get("scene_brief"),
        "shots": shots,
        "spine": spine,
        "sound_beds": sound_beds,
        "sound_hits": sound_hits,
    }
    timeline_path.parent.mkdir(parents=True, exist_ok=True)
    timeline_path.write_text(
        yaml.safe_dump(timeline_doc, sort_keys=False, allow_unicode=True, width=100)
    )
    probed = ffprobe_duration(out_path)
    print(f"\nwrote {out_path} ({probed:.2f}s)")
    print(f"wrote {timeline_path}")
    # Keep cut console in sync with resolved timeline + director rules pane.
    import subprocess as _sp

    console_name = cut_path.stem + ".html"
    console_root = ROOT / "docs"
    work = cut_path.resolve().parent.parent
    if (work / "work.yaml").is_file():
        console_root = work / "docs"
    console_root.mkdir(parents=True, exist_ok=True)
    _sp.run(
        [
            "python3",
            str(ROOT / "scripts" / "render_cut_html.py"),
            "--cut",
            str(cut_path),
            "--timeline",
            str(timeline_path),
            "--out",
            str(console_root / console_name),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
