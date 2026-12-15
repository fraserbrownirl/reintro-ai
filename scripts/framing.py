#!/usr/bin/env python3
"""Framing contract shared by plate production and animatic assembly.

The defect this exists to prevent: a still gets composed at whatever aspect the
generator feels like returning (empirically 1536x1024 = 3:2, never the 16:9 we
ask for), the assembler cover-crops it to 16:9 and then Ken-Burns-zooms in, so
the top and bottom of the composition are deleted with nothing checking what was
in them. On plate_19_S21 that removed the courier's head above the nose.

Both sides of the pipeline import this module, so the numbers cannot drift:

  F1 Canvas — delivery is 1920x1080. A still of any aspect is cropped, never
     padded, so the composition has to survive the crop.
  F2 Safe area — no face may sit outside the region that survives the crop at
     the plate's motion ceiling. Enforced by measuring the delivered pixels
     (scripts/validate_plates.py), not by asserting it in the prompt.
  F3 Motion budget — zoom and pan are *granted per plate* by the gate, not
     picked freely by the assembler. A tight composition gets less motion; a
     composition that cannot satisfy F2 even with zero motion is a build
     failure and the plate is regenerated with headroom.

`solve_framing` is the whole contract: give it the delivered pixel size and the
faces found in it, and it returns the crop window plus the motion the plate can
afford — or refuses.
"""

from __future__ import annotations
from thresholds import threshold

CANVAS_W, CANVAS_H = 1920, 1080
CANVAS_AR = CANVAS_W / CANVAS_H

# Ceiling on Ken Burns zoom across every motion preset. Part of the contract:
# the gate guarantees faces survive at this zoom, so no preset choice can
# decapitate a subject.
MAX_ZOOM = threshold("framing.max_zoom")

# Largest pan travel any preset may request, as a fraction of the crop window.
MAX_PAN = threshold("framing.max_pan")

# A head must clear the safe-area edge by this fraction of the crop height.
FACE_MARGIN = threshold("framing.face_margin")

# A face box covers brow-to-chin, not the head. These grow it to the whole head
# (as fractions of the detected face box) so the crop protects hair and jaw
# rather than slicing at the hairline.
HEAD_ABOVE, HEAD_BELOW, HEAD_SIDES = 0.55, 0.18, 0.18

# The contract protects *staged* subjects, not every face in the frame. Extras
# in a beer-garden crowd are texture; letting a 20px background head veto a push
# on the hero would hand the edit over to the detector.
STAGED_MIN_FRAC = threshold("framing.staged_min_frac")
STAGED_MIN_REL = threshold("framing.staged_min_rel")

# Composition guidance handed to the image generator. Kept here so the prompt
# text and the crop that will be applied to the result come from one place.
SAFE_AREA_BRIEF = (
    "Compose for a 16:9 safe area: the delivered frame is centre-cropped to "
    "16:9 and then pushed in slightly, so the top and bottom bands are "
    "discarded. Keep every head, face, hand and key action well inside the "
    "central 16:9 region. Leave ≥15% of frame height empty above the tallest "
    "head/hairline and breathing room below the lowest chin or prop — never "
    "flush a face to the top or bottom edge, even on close-ups."
)


def crop_window(sw: int, sh: int) -> tuple[float, float]:
    """Largest 16:9 rect that fits inside a source image, in source pixels."""
    if sw / sh > CANVAS_AR:
        return sh * CANVAS_AR, float(sh)
    return float(sw), sw / CANVAS_AR


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def staged_faces(
    sh: int, faces: list[tuple[int, int, int, int]]
) -> tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]:
    """Split detections into subjects the crop must protect, and extras."""
    if not faces:
        return [], []
    biggest = max(f[3] for f in faces)
    floor = max(STAGED_MIN_FRAC * sh, STAGED_MIN_REL * biggest)
    return (
        [f for f in faces if f[3] >= floor],
        [f for f in faces if f[3] < floor],
    )


def solve_framing(sw: int, sh: int, faces: list[tuple[int, int, int, int]]) -> dict:
    """Derive the crop window and motion budget for one delivered still.

    `faces` are (x, y, w, h) boxes in source pixels. Returns the framing the
    assembler must use, or ``ok: False`` with a reason when no crop of this
    image can keep the faces — which means the plate has to be regenerated
    rather than salvaged.
    """
    cw, ch = crop_window(sw, sh)
    cx_lo, cx_hi = cw / 2, sw - cw / 2
    cy_lo, cy_hi = ch / 2, sh - ch / 2
    lost = 1.0 - (cw * ch) / (sw * sh)
    subjects, extras = staged_faces(sh, faces)

    base = {
        "source_size": [sw, sh],
        "source_ar": round(sw / sh, 4),
        "crop_w": int(round(cw)),
        "crop_h": int(round(ch)),
        "cropped_area_fraction": round(lost, 4),
        "face_count": len(faces),
        "staged_faces": len(subjects),
        "incidental_faces": len(extras),
    }
    faces = subjects

    if not faces:
        return {
            **base,
            "ok": True,
            "crop_x": int(round(cx_lo + (cx_hi - cx_lo) / 2 - cw / 2)),
            "crop_y": int(round(cy_lo + (cy_hi - cy_lo) / 2 - ch / 2)),
            "max_zoom": MAX_ZOOM,
            "pan_x": MAX_PAN,
            "pan_y": MAX_PAN,
            "anchor": "centre",
            "note": "no staged subject — centre crop, full motion budget",
        }

    # Grow each face to a head, add the safety margin, then clamp to the image:
    # content that was never delivered cannot be a reason to fail a crop.
    m = FACE_MARGIN * ch
    heads = [
        (
            x - HEAD_SIDES * fw - m,
            y - HEAD_ABOVE * fh - m,
            x + fw + HEAD_SIDES * fw + m,
            y + fh + HEAD_BELOW * fh + m,
        )
        for x, y, fw, fh in faces
    ]
    # Do not clamp the head into the frame before the test. Clamping is what
    # let a face already cut by the delivery count as safe: the missing
    # forehead was discarded, then the crop was declared fine.
    fx0 = min(h[0] for h in heads)
    fy0 = min(h[1] for h in heads)
    fx1 = max(h[2] for h in heads)
    fy1 = max(h[3] for h in heads)

    # Centring the crop on the faces is what maximises the zoom the plate can
    # afford, so anchor there and clamp the centre back inside the image.
    cx = _clamp((fx0 + fx1) / 2, cx_lo, cx_hi)
    cy = _clamp((fy0 + fy1) / 2, cy_lo, cy_hi)

    # Largest zoom whose visible rect still contains every face.
    reach_x = max(abs(fx0 - cx), abs(fx1 - cx))
    reach_y = max(abs(fy0 - cy), abs(fy1 - cy))
    z_x = cw / (2 * reach_x) if reach_x > 0 else MAX_ZOOM
    z_y = ch / (2 * reach_y) if reach_y > 0 else MAX_ZOOM
    zoom = min(MAX_ZOOM, z_x, z_y)

    # The delivery is already 16:9, so the crop removes nothing. A face box
    # that sits inside that frame is on screen at zoom 1. The guessed hair
    # above a close-up can stick out of the picture without the crop having
    # cut the head; refusing the plate there only asks for the same close-up
    # again. The push is withheld, which is what would cut the face.
    already_canvas = abs(sw / sh - CANVAS_AR) < 0.01
    boxes_inside = all(
        x > 0 and y > 0 and x + fw < sw and y + fh < sh
        for x, y, fw, fh in faces
    )
    if zoom < 1.0 and already_canvas and boxes_inside:
        return {
            **base,
            "ok": True,
            "crop_x": 0,
            "crop_y": 0,
            "max_zoom": 1.0,
            "pan_x": 0.0,
            "pan_y": 0.0,
            "anchor": "faces",
            "face_box": [int(fx0), int(fy0), int(fx1), int(fy1)],
            "note": (
                "already 16:9 and the face boxes are inside the frame — "
                "no crop remains, so the push is withheld"
            ),
        }

    if zoom < 1.0:
        short = []
        if z_x < 1.0:
            short.append(f"horizontally by {(1 / z_x - 1) * 100:.0f}%")
        if z_y < 1.0:
            short.append(f"vertically by {(1 / z_y - 1) * 100:.0f}%")
        return {
            **base,
            "ok": False,
            "reason": (
                "faces fall outside every legal 16:9 crop of this image "
                f"({' and '.join(short)}) — composition has no safe-area "
                "headroom, regenerate the plate"
            ),
            "max_zoom": round(zoom, 4),
        }

    # How far the visible rect may travel while still holding every face.
    half_w, half_h = cw / (2 * zoom), ch / (2 * zoom)
    travel_x = max(min(cx - (fx1 - half_w), (fx0 + half_w) - cx), 0.0)
    travel_y = max(min(cy - (fy1 - half_h), (fy0 + half_h) - cy), 0.0)
    slack = 1.0 - 1.0 / zoom
    pan_x = min(MAX_PAN, slack, 2 * travel_x / cw)
    pan_y = min(MAX_PAN, slack, 2 * travel_y / ch)

    return {
        **base,
        "ok": True,
        "crop_x": int(round(cx - cw / 2)),
        "crop_y": int(round(cy - ch / 2)),
        "max_zoom": round(zoom, 4),
        "pan_x": round(pan_x, 4),
        "pan_y": round(pan_y, 4),
        "anchor": "faces",
        "face_box": [int(fx0), int(fy0), int(fx1), int(fy1)],
    }


def video_filter(fr: dict, preset: str, frames: int, fps: int) -> str:
    """ffmpeg -vf that honours a plate's granted crop and motion budget."""
    d = max(frames, 1)
    span = max(d - 1, 1)
    pre = (
        f"crop={fr['crop_w']}:{fr['crop_h']}:{fr['crop_x']}:{fr['crop_y']},"
        f"scale={CANVAS_W * 2}:{CANVAS_H * 2},setsar=1"
    )
    s = f"s={CANVAS_W}x{CANVAS_H}:fps={fps}"
    z = fr["max_zoom"]
    px, py = fr["pan_x"], fr["pan_y"]
    centre = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"

    if preset == "push":
        step = (z - 1.0) / span
        zp = f"zoompan=z='min(zoom+{step:.6f},{z:.4f})':{centre}:d={d}:{s}"
    elif preset == "pull":
        step = (z - 1.0) / span
        zp = (
            f"zoompan=z='if(eq(on,1),{z:.4f},max(zoom-{step:.6f},1.0))':"
            f"{centre}:d={d}:{s}"
        )
    elif preset in ("pan_r", "pan_l") and px > 0.001:
        zoom = min(z, 1.0 / (1.0 - px)) if px < 1 else z
        ramp = f"iw*{px:.4f}*on/{span}"
        x = (
            f"min({ramp},iw-iw/zoom)"
            if preset == "pan_r"
            else f"max(iw*{px:.4f}*(1-on/{span}),0)"
        )
        zp = (
            f"zoompan=z='{zoom:.4f}':x='{x}':y='ih/2-(ih/zoom/2)':d={d}:{s}"
        )
    elif preset == "drift_up" and py > 0.001:
        zoom = min(z, 1.0 / (1.0 - py)) if py < 1 else z
        zp = (
            f"zoompan=z='{zoom:.4f}':x='iw/2-(iw/zoom/2)':"
            f"y='max(ih*{py:.4f}*(1-on/{span}),0)':d={d}:{s}"
        )
    else:
        hold = min(z, 1.04)
        zp = f"zoompan=z='{hold:.4f}':{centre}:d={d}:{s}"

    return f"{pre},{zp},format=yuv420p"


def effective_preset(fr: dict, preset: str) -> str:
    """A pan the plate cannot afford degrades to a hold, and says so."""
    if preset in ("pan_r", "pan_l") and fr["pan_x"] <= 0.001:
        return "hold_breath"
    if preset == "drift_up" and fr["pan_y"] <= 0.001:
        return "hold_breath"
    if preset in ("push", "pull") and fr["max_zoom"] < 1.01:
        return "hold_breath"
    return preset


def split_screen_error(img) -> str | None:
    """Detect a synthetic split-screen / diptych vertical divider seam.

    Multi-reference image models occasionally stitch two portrait references
    side-by-side with a crisp vertical border running the full height of the
    central band. Real architectural pillars break across floors, tables, or
    subjects; a split-screen seam runs unbroken from top to bottom (>=85% of
    central 90% height) with a sharp horizontal intensity jump.
    """
    import cv2
    import numpy as np

    if img is None or getattr(img, "ndim", 0) < 2:
        return None
    h, w = img.shape[:2]
    if min(h, w) < 128:
        return None
    gray = (
        cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if img.ndim == 3
        else img.astype(np.float32)
    )
    r0, r1 = int(h * 0.05), int(h * 0.95)
    x0, x1 = int(w * 0.35), int(w * 0.65)
    if r1 <= r0 or x1 <= x0 + 2:
        return None
    band = gray[r0:r1, :]
    col_diff = np.abs(np.diff(band, axis=1))
    wide_diff = np.abs(band[:, 3:] - band[:, :-3])
    best_frac = 0.0
    best_x = x0
    for x in range(x0, x1):
        jump = np.maximum(col_diff[:, x], wide_diff[:, x - 1])
        frac = float((jump > 25.0).mean())
        if frac > best_frac:
            best_frac = frac
            best_x = x
    if best_frac >= 0.85:
        return (
            f"split-screen vertical divider detected at x={best_x} "
            f"(seam covers {best_frac:.0%} of frame height) — regenerate as "
            f"one continuous unsplit photograph"
        )
    return None
