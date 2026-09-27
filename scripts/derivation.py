#!/usr/bin/env python3
"""Derivation contract: how a scene's second, third … image comes into being.

The defect this exists to prevent: D16 requires one image per shot, so a chapter
needs hundreds of stills. The old way to get them was to re-roll the *same
description sentence* with a different framing brief (`plate_S12_2`,
`plate_S12_3`), each call an independent text-to-image guess whose only anchors
were one sentence and the character face refs. Nothing carried the place — room
geometry, layout, light direction, time of day, wardrobe, prop state — so every
new angle re-invented the room. Thin description made it worse: the less the
text says, the more the generator invents, and the further the scene drifts.

So new inventory is **derived, not generated**:

  1. Scene lock card — the place is harvested from the text ONCE per scene
     (geometry, light, time, cast, wardrobe, props with state, palette), with
     everything the text underspecifies listed as `invented` (same discipline as
     the character bibles). One labelled invention per scene, not forty silent
     ones.
  2. Anchor still — the single text-to-image roll for that scene, composed from
     the lock card. Once it passes framing and judgment it is the scene's
     reference image.
  3. Derivations — every further image is generated FROM the anchor (anchor +
     character refs in reference_images) under a closed operator vocabulary that
     may only move the camera or the attention. A derivation may not introduce a
     nameable object, person, or place that is absent from both the scene's
     source text and the anchor still. If it needs one, it is not a derivation:
     it is a new claim and belongs to D10 / R-P5 or nowhere.
  4. Measurement — prompt text is a request, never a guarantee (the courier
     lesson). `validate_plate_derivation.py` measures the delivered pixels
     against the anchor: illumination/palette continuity per operator class, and
     face geometry consistent with the operator that was declared.

Derivations derive from an anchor only — never from another derivation, because
drift compounds along a chain.
"""

from __future__ import annotations

import math
import re

import cv2
import numpy as np

from framing import SAFE_AREA_BRIEF, staged_faces
from thresholds import threshold

# --- Scene lock card -------------------------------------------------------
# Required keys. `invented` may be an empty list, but it must be present: an
# absent list means nobody said which parts of the look the text did not give.
SCENE_LOCK_FIELDS = (
    "id",
    "units",
    "place",
    "interior_exterior",
    "layout",
    "light",
    "time_of_day",
    "cast",
    "props",
    "palette",
    "invented",
)

# --- Operator vocabulary ---------------------------------------------------
# Each operator states: what it changes, which composition class it delivers
# (so shot size is a declared fact, not a regex guess over prompt words), what
# the delivered pixels must look like relative to the anchor, and the prompt
# brief. `tolerance` selects how much palette drift is legal — reframing the
# whole place must keep the place's light; pushing into a face legitimately
# changes what fills the frame.
#
# `faces`:
#   none    — no staged subject may be in frame
#   bigger  — the staged subject must be larger than in the anchor
#   smaller — the staged subject must be smaller than in the anchor (or absent)
#   any     — not constrained
OPERATORS: dict[str, dict] = {
    "wider": {
        "size": "wide",
        "tolerance": "place",
        "faces": "smaller",
        "brief": (
            "Pull the camera back from the reference view to a true wide / "
            "establishing frame of the same place: same room and geometry, same "
            "light direction and time of day, same people in the same "
            "positions, now small in frame with the environment dominant"
        ),
    },
    "closer": {
        "size": "close",
        "tolerance": "subject",
        "faces": "bigger",
        "brief": (
            "Move the camera in on a subject already present in the reference "
            "view: tighter medium-close / close-up of that same person in that "
            "same place, same wardrobe, same light, same moment"
        ),
    },
    "insert": {
        "size": "close",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Frame a close insert of a prop or surface already visible in the "
            "reference view, in the same place and light and in the same state "
            "it holds there — no new object"
        ),
    },
    "reverse": {
        "size": "medium",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "Move the camera to the opposite side of the reference view's "
            "eyeline and shoot back: same room, same furniture layout, same "
            "light source, same moment, seen from the reverse angle — invent no "
            "new door, window, or wall feature"
        ),
    },
    "ots": {
        "size": "ots",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "True over-the-shoulder of the reference view: foreground "
            "shoulder/head of a person already present, the rest of the same "
            "scene beyond them, same light and layout"
        ),
    },
    "orbit": {
        "size": "medium",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "Step the camera around the reference view by no more than 45° "
            "(three-quarter or profile) at the same distance: same room, same "
            "furniture, same light direction, same moment"
        ),
    },
    "empty": {
        "size": "environment",
        "tolerance": "place",
        "faces": "none",
        "brief": (
            "The same place from the reference view with no people in frame at "
            "all: identical geometry, furniture, props and light, unpeopled"
        ),
    },
    "depth": {
        "size": "medium",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "Shift focus and framing onto an element already visible deeper in "
            "the reference view (background detail, doorway, window, far side "
            "of the room), same place and light"
        ),
    },
    "hands": {
        "size": "close",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Close detail of the hands / gesture / handled object already "
            "staged in the reference view, same wardrobe and light, same moment"
        ),
    },
}

# Coarse illumination-continuity bounds. These are not quality scores: they are
# wide enough that any legitimate reframe passes, and narrow enough to catch the
# gross failures — a day plate answered with a night plate, an interior answered
# with an exterior, a different room entirely.
TOLERANCE: dict[str, dict] = {
    "place": {"hist_corr_min": 0.30, "luma_ratio": (0.72, 1.38), "hue_delta_max": 22.0},
    "subject": {"hist_corr_min": None, "luma_ratio": (0.55, 1.75), "hue_delta_max": 32.0},
}

# Faces this much bigger / smaller (as a fraction of frame height) count as a
# real change of shot size rather than detector noise.
FACE_SIZE_RATIO = threshold("derivation.face_size_ratio")
MIN_CLOSE_FACE_FRAC = threshold("derivation.min_close_face_frac")

# Below this mean saturation a frame is effectively grey and its hue carries no
# information, so no hue verdict may be drawn from it.
MIN_HUE_SATURATION = threshold("derivation.min_hue_saturation")

METRIC_SIZE = (160, 90)


# Fixed scaffold every derivation prompt carries. Kept as one constant so the
# vocabulary check below can subtract it: craft language is not scene content.
PROMPT_TEMPLATE = (
    "{brief}. The first reference image is the scene anchor — match its place, "
    "light, wardrobe and prop state exactly; change only the camera. {locked} "
    'The moment being staged is still: "{phrase}". Introduce no object, person, '
    "or place that is not already in the anchor or that description. 16:9 "
    "photoreal cinematic still. Subject never looks into the camera lens unless "
    "the source stages being addressed. Affect matches the beat. Grounded "
    "realism, no caption text, no logos. {safe_area}"
)

LOCK_TEMPLATE = (
    "Place: {place} ({interior_exterior}). Layout: {layout}. "
    "Light: {light} ({time_of_day}). Palette: {palette}."
)


def prompt_for(operator: str, lock: dict, anchor_phrase: str) -> str:
    """Derivation prompt: the operator's camera move over the locked scene."""
    return PROMPT_TEMPLATE.format(
        brief=OPERATORS[operator]["brief"],
        locked=LOCK_TEMPLATE.format(**{k: lock[k] for k in (
            "place", "interior_exterior", "layout", "light", "time_of_day",
            "palette",
        )}),
        phrase=anchor_phrase,
        safe_area=SAFE_AREA_BRIEF,
    )


def illumination(path) -> dict:
    """Palette / illumination signature of a delivered still."""
    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"cannot read still: {path}")
    small = cv2.resize(img, METRIC_SIZE, interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hue = hsv[:, :, 0].astype(np.float64) * 2.0  # OpenCV hue is 0–179
    sat = hsv[:, :, 1].astype(np.float64)
    # Saturation-weighted circular mean: grey pixels carry no hue information.
    ang = np.deg2rad(hue)
    x = float((np.cos(ang) * sat).sum())
    y = float((np.sin(ang) * sat).sum())
    mean_hue = math.degrees(math.atan2(y, x)) % 360.0
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    return {
        "luma": float(lab[:, :, 0].mean()),
        "mean_hue": mean_hue,
        "saturation": float(sat.mean()),
        "hist": hist,
    }


def hue_delta(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def drift(anchor: dict, derived: dict) -> dict:
    """Measured difference between an anchor and one of its derivations."""
    corr = float(
        cv2.compareHist(anchor["hist"], derived["hist"], cv2.HISTCMP_CORREL)
    )
    luma = anchor["luma"] or 1.0
    return {
        "hist_corr": round(corr, 4),
        "luma_ratio": round(derived["luma"] / luma, 4),
        "hue_delta": round(hue_delta(anchor["mean_hue"], derived["mean_hue"]), 2),
        "saturation": round(min(anchor["saturation"], derived["saturation"]), 2),
    }


def drift_verdict(operator: str, measured: dict) -> str | None:
    """Reason the derivation broke scene continuity, or None when it holds."""
    tol = TOLERANCE[OPERATORS[operator]["tolerance"]]
    lo, hi = tol["luma_ratio"]
    if not (lo <= measured["luma_ratio"] <= hi):
        return (
            f"illumination changed (luma ratio {measured['luma_ratio']:.2f}, "
            f"legal {lo:.2f}–{hi:.2f}) — reads as a different time of day or a "
            f"day/night, interior/exterior flip"
        )
    # Circular mean hue is meaningless on a near-grey frame, so a hue verdict on
    # one would be the detector inventing a constraint.
    if measured["saturation"] >= MIN_HUE_SATURATION and (
        measured["hue_delta"] > tol["hue_delta_max"]
    ):
        return (
            f"colour of the light changed (hue delta {measured['hue_delta']:.0f}°"
            f" > {tol['hue_delta_max']:.0f}°) — different light source or grade"
        )
    floor = tol["hist_corr_min"]
    if floor is not None and measured["hist_corr"] < floor:
        return (
            f"palette does not match the anchor (histogram correlation "
            f"{measured['hist_corr']:.2f} < {floor:.2f}) — reads as a different "
            f"place, not another angle of this one"
        )
    return None


def biggest_face_fraction(size: tuple[int, int], faces: list) -> float:
    """Height of the largest staged face as a fraction of frame height."""
    _, h = size
    subjects, _ = staged_faces(h, faces)
    if not subjects:
        return 0.0
    return max(f[3] for f in subjects) / float(h)


def face_verdict(operator: str, anchor_frac: float, derived_frac: float) -> str | None:
    """Reason the delivered framing contradicts the declared operator."""
    want = OPERATORS[operator]["faces"]
    if want == "none" and derived_frac > 0.0:
        return (
            f"declared `empty` but a staged subject fills "
            f"{derived_frac:.0%} of frame height — that is not an unpeopled "
            f"plate"
        )
    if want == "bigger":
        if derived_frac <= 0.0:
            return (
                "declared `closer` but no staged subject was detected — a push "
                "onto a person must show that person (use `insert` for a prop)"
            )
        if anchor_frac > 0.0 and derived_frac < anchor_frac * FACE_SIZE_RATIO:
            return (
                f"declared `closer` but the subject is not tighter than the "
                f"anchor ({derived_frac:.0%} vs {anchor_frac:.0%} of frame "
                f"height) — same shot size, so the image is a near-duplicate"
            )
        if anchor_frac == 0.0 and derived_frac < MIN_CLOSE_FACE_FRAC:
            return (
                f"declared `closer` but the subject covers only "
                f"{derived_frac:.0%} of frame height"
            )
    if want == "smaller" and anchor_frac > 0.0 and derived_frac > anchor_frac:
        return (
            f"declared `wider` but the subject is larger than in the anchor "
            f"({derived_frac:.0%} vs {anchor_frac:.0%}) — that is a push, not a "
            f"pull-back"
        )
    return None


WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
# Camera / craft language the prompt scaffold itself contributes — subtracted so
# the vocabulary check only surfaces words that name *content*. Derived from the
# templates, so editing a brief can never leave the check emitting noise.
CRAFT_WORDS = frozenset(
    w.lower()
    for w in WORD.findall(
        " ".join(op["brief"] for op in OPERATORS.values())
        + " "
        + PROMPT_TEMPLATE
        + " "
        + LOCK_TEMPLATE
        + " "
        + SAFE_AREA_BRIEF
    )
)


def scene_vocabulary(lock: dict, source_texts: list[str]) -> frozenset[str]:
    """Words a derivation prompt may legitimately contain for this scene."""
    blob = " ".join(
        [
            str(lock.get(k) or "")
            if not isinstance(lock.get(k), (list, dict))
            else " ".join(str(v) for v in _flatten(lock.get(k)))
            for k in lock
        ]
        + list(source_texts)
    )
    return frozenset(w.lower() for w in WORD.findall(blob)) | CRAFT_WORDS


def _flatten(v) -> list:
    if isinstance(v, dict):
        out = []
        for k, sub in v.items():
            out.append(k)
            out.extend(_flatten(sub))
        return out
    if isinstance(v, list):
        out = []
        for sub in v:
            out.extend(_flatten(sub))
        return out
    return [v]


def foreign_nouns(prompt: str, vocabulary: frozenset[str]) -> list[str]:
    """Prompt words that name something outside the scene's own vocabulary."""
    seen: list[str] = []
    for w in WORD.findall(prompt):
        lw = w.lower()
        if len(lw) < 4 or lw in vocabulary or lw in seen:
            continue
        seen.append(lw)
    return seen
