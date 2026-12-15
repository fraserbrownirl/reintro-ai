#!/usr/bin/env python3
"""Framing gate between plate production and animatic assembly.

The pipeline used to assume every delivered still was 16:9 and cover-crop it if
it wasn't. Nothing verified that assumption, so a 3:2 delivery lost 7.8% off the
top and bottom plus whatever the Ken Burns push took, and a head could vanish
without a single check firing.

This gate measures the delivered pixels instead: it finds the faces, asks
`framing.solve_framing` for a crop window and motion budget that keeps them, and
writes the result for the assembler to obey. A plate whose composition cannot be
saved by any legal crop fails here rather than in the finished movie.

Usage:
  python3 scripts/validate_plates.py --plates movie/ch01_units_1-37_plates.yaml
  python3 scripts/validate_plates.py --overlay      # write crop-preview PNGs
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import yaml

from framing import (
    CANVAS_AR,
    FACE_MARGIN,
    MAX_ZOOM,
    SAFE_AREA_BRIEF,
    solve_framing,
    split_screen_error,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLATES = ROOT / "movie" / "ch01_units_1-37_plates.yaml"


def resolve_still(plate: dict) -> tuple[Path | None, str]:
    """Return (absolute path, repo-relative) for a plate still.

    Prefer the YAML `still_path` when the file exists. If it doesn't, fall back
    to `{parent}/{plate_id}.png` — plate ids are stable across cite renumbers,
    while hand-edited path strings sometimes lag.
    """
    rel = plate["still_path"]
    still = ROOT / rel
    if still.is_file():
        return still, rel
    alt = still.parent / f"{plate['id']}.png"
    if alt.is_file():
        return alt, str(alt.relative_to(ROOT))
    return None, rel


# YuNet, vendored so the gate is reproducible offline. Haar was tried first and
# rejected: it invented faces in empty sky and on a shoulder pad, and a detector
# that hallucinates constraints is worse than no gate at all.
MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"
CONF = 0.6

# Detect at this width — YuNet is trained near this scale, and running it on the
# full 1536px plate misses the smaller faces in wide shots.
DETECT_W = 640


def detect_faces(path: Path) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    img = cv2.imread(str(path))
    if img is None:
        raise SystemExit(f"cannot read still: {path}")
    h, w = img.shape[:2]
    if not MODEL.is_file():
        raise SystemExit(f"missing face model: {MODEL}")

    scale = DETECT_W / w
    small = cv2.resize(img, (DETECT_W, int(round(h * scale))))
    det = cv2.FaceDetectorYN_create(
        str(MODEL), "", (small.shape[1], small.shape[0]), CONF, 0.3, 5000
    )
    _, found = det.detect(small)
    boxes = []
    for f in found if found is not None else []:
        x, y, fw, fh = (float(v) / scale for v in f[:4])
        boxes.append((int(round(x)), int(round(y)), int(round(fw)), int(round(fh))))
    return w, h, boxes


def write_overlay(path: Path, fr: dict, faces: list, out: Path) -> None:
    """Preview of what survives: crop window green, faces cyan, lost area dim."""
    img = cv2.imread(str(path))
    x, y = fr.get("crop_x", 0), fr.get("crop_y", 0)
    cw, ch = fr["crop_w"], fr["crop_h"]
    dim = (img * 0.35).astype(img.dtype)
    if fr.get("ok"):
        dim[y:y + ch, x:x + cw] = img[y:y + ch, x:x + cw]
        z = fr["max_zoom"]
        zw, zh = int(cw / z), int(ch / z)
        zx, zy = x + (cw - zw) // 2, y + (ch - zh) // 2
        cv2.rectangle(dim, (zx, zy), (zx + zw, zy + zh), (0, 200, 255), 3)
        cv2.rectangle(dim, (x, y), (x + cw, y + ch), (0, 255, 0), 4)
    for fx, fy, fw, fh in faces:
        cv2.rectangle(dim, (fx, fy), (fx + fw, fy + fh), (255, 220, 0), 3)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), dim)


def validate(
    plates_path: Path,
    overlay: bool = False,
    only_ids: set[str] | None = None,
) -> tuple[list[str], dict]:
    """Measure framing for plates in `plates_path`.

    If `only_ids` is set, only those plate ids are gated (cut-selected inventory).
    Missing stills outside the set are ignored — unused harvest is fine.
    """
    pkg = yaml.safe_load(plates_path.read_text())
    from source_figures import merged_plates

    pkg["plates"] = merged_plates(pkg.get("plates") or [], plates_path)
    errors: list[str] = []
    report: list[dict] = []

    for p in pkg["plates"]:
        if only_ids is not None and p["id"] not in only_ids:
            continue
        still, still_rel = resolve_still(p)
        if still is None:
            errors.append(f"{p['id']}: missing still {p['still_path']}")
            continue
        # Prefer id-keyed file when YAML path lagged a cite renumber.
        p["still_path"] = still_rel
        w, h, faces = detect_faces(still)
        fr = solve_framing(w, h, faces)
        if fr["ok"] and p.get("inventory_kind") != "source_figure" and p.get("screen") is not True:
            split_err = split_screen_error(cv2.imread(str(still)))
            if split_err:
                fr["ok"] = False
                fr["reason"] = split_err
        fr["plate_id"] = p["id"]
        fr["still_path"] = still_rel
        fr["source_unit_n"] = p["source_unit_n"]
        report.append(fr)
        if not fr["ok"]:
            errors.append(f"{p['id']} (S{p['source_unit_n']}): {fr['reason']}")
        if overlay:
            write_overlay(
                still, fr, faces,
                ROOT / "out" / "ch01_units_1-37" / "framing" / f"{p['id']}.png",
            )

    doc = {
        "package_id": pkg["package_id"] + "_framing",
        "plates": str(plates_path.relative_to(ROOT)),
        "contract": {
            "F1_canvas_ar": round(CANVAS_AR, 4),
            "F2_face_margin_fraction": FACE_MARGIN,
            "F3_zoom_ceiling": MAX_ZOOM,
            "detector": "opencv haar frontal+profile",
            "safe_area_brief": SAFE_AREA_BRIEF,
        },
        "plate_count": len(report),
        "failing": [r["plate_id"] for r in report if not r["ok"]],
        "framings": report,
    }
    return errors, doc


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plates", type=Path, default=DEFAULT_PLATES)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--overlay", action="store_true", help="write preview PNGs")
    ap.add_argument(
        "--write",
        action="store_true",
        help="write framing YAML (default: read-only check against existing file)",
    )
    ap.add_argument(
        "--face-fixture",
        help="x,y,w,h,sw,sh of one detected face. Proves a head the frame "
        "already crops fails without a still.",
    )
    args = ap.parse_args()
    if args.face_fixture:
        from framing import solve_framing

        x, y, w, h, sw, sh = (int(p) for p in args.face_fixture.split(","))
        solved = solve_framing(sw, sh, [(x, y, w, h)])
        if not solved.get("ok"):
            print(f"FAIL framing: {solved.get('reason')}")
            raise SystemExit(1)
        print("PASS framing fixture")
        return

    plates_path = args.plates if args.plates.is_absolute() else ROOT / args.plates
    if not plates_path.is_file():
        print(f"FAIL: plates not found: {plates_path}", file=sys.stderr)
        raise SystemExit(1)
    out = args.out or plates_path.with_name(
        plates_path.stem.replace("_plates", "") + "_framing.yaml"
    )
    errors, doc = validate(plates_path, overlay=args.overlay)

    for r in doc["framings"]:
        if r["ok"]:
            tight = " TIGHT" if r["max_zoom"] < 1.02 else ""
            print(
                f"  OK   {r['plate_id']:<16} "
                f"{r['staged_faces']} staged +{r['incidental_faces']} extra  "
                f"crop y={r['crop_y']:<4} zoom<={r['max_zoom']:.3f}  "
                f"pan {r['pan_x']:.3f}/{r['pan_y']:.3f}{tight}"
            )
        else:
            print(f"  FAIL {r['plate_id']:<16} {r['reason']}")

    if args.write:
        out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100))
        print(f"\nwrote {out}")
    else:
        print(f"\nread-only (pass --write to update {out})")
        if out.is_file():
            prev = yaml.safe_load(out.read_text())
            prev_ids = {f["plate_id"]: f for f in (prev.get("framings") or []) if f.get("ok") is not None}
            for r in doc["framings"]:
                old = prev_ids.get(r["plate_id"])
                if old is None:
                    errors.append(
                        f"{r['plate_id']}: missing from existing framing YAML "
                        f"(re-run with --write)"
                    )
                    continue
                if bool(old.get("ok")) != bool(r.get("ok")):
                    errors.append(
                        f"{r['plate_id']}: framing ok drift vs {out.name} "
                        f"(re-run with --write)"
                    )

    if errors:
        print(f"\nframing gate FAILED — {len(errors)} plate(s) must be regenerated:")
        for e in errors:
            print(f"  - {e}")
        raise SystemExit(1)
    print("framing gate PASS")


if __name__ == "__main__":
    main()
