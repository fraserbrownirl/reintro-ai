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
            "Wide establishing shot pulled back from the scene photograph: "
            "same architecture, lighting, and positions, with subjects smaller "
            "and the environment dominant"
        ),
    },
    "closer": {
        "size": "close",
        "tolerance": "subject",
        "faces": "bigger",
        "brief": (
            "Medium-close chest-up shot moving in on the named subject already "
            "visible in the scene photograph: same lighting and moment, with "
            "the face centered in the middle third and at least 20% open "
            "headroom above the top of the hair so nothing nears the top edge; "
            "when the subject is a person, the head occupies at least a tenth "
            "of the frame height"
        ),
    },
    "insert": {
        "size": "close",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Close insert of a prop or surface already visible in the scene "
            "photograph, in the same light and state"
        ),
    },
    "reverse": {
        "size": "medium",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "Reverse-angle medium shot from the opposite side of the scene "
            "photograph's eyeline: same room geometry, lighting, and moment"
        ),
    },
    "ots": {
        "size": "ots",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Over-the-shoulder shot from behind one person's blurred foreground "
            "shoulder facing the other person in the same scene and light; the "
            "foreground shoulder's owner is seen only from behind and never "
            "appears a second time facing the camera"
        ),
    },
    "orbit": {
        "size": "medium",
        "tolerance": "place",
        "faces": "any",
        "brief": (
            "Medium shot orbiting up to 45 degrees around the scene photograph "
            "at the same distance: same geometry, lighting, and moment"
        ),
    },
    "empty": {
        "size": "environment",
        "tolerance": "place",
        "faces": "none",
        "brief": (
            "Unpeopled frame of the exact same place from the scene photograph: "
            "identical geometry, props, and light, empty of people"
        ),
    },
    "depth": {
        "size": "medium",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Medium shot shifting focus onto a background element already "
            "visible deeper in the scene photograph, same place and light"
        ),
    },
    "hands": {
        "size": "close",
        "tolerance": "subject",
        "faces": "any",
        "brief": (
            "Close detail of the hands, gesture, or handled object already "
            "present in the scene photograph, same light and moment"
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


# Positive framing cue for image generation. SAFE_AREA_BRIEF stays in
# framing.py / delivery_contract for the gate; diffusion prompts stay concise.
POSITIVE_FRAMING_CUE = (
    "Photoreal 16:9 cinematic still, grounded natural light, candid eyelines, "
    "generous headroom above heads."
)

# Sentences that record provenance absences or governance rules rather than a
# visual look. Stripped when compiling prompts so the generator never receives
# meta-commentary or "no color is named" blanks.
PROMPT_POISON_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bno\s+[^.!?]{0,60}\b(?:is|are|was|were)\s+"
        r"(?:described|named|restated|given|stated|specified|chosen|mentioned)\b",
        re.I,
    ),
    re.compile(
        r"\bnot\s+(?:described|named|restated|a\s+new\s+costume|a\s+color\s+chosen)\b",
        re.I,
    ),
    re.compile(r"\bshould\s+not\s+exist\b", re.I),
    re.compile(r"\bthis\s+is\s+narrated\s+scenery\b", re.I),
    re.compile(r"\bcentre-?cropped\s+to\s+16:9\b", re.I),
    re.compile(r"\bwords\s+in\s+this\s+instruction\b", re.I),
    re.compile(r"\btop\s+and\s+bottom\s+bands\s+are\s+discarded\b", re.I),
)


def prompt_poison_matches(prompt: str) -> list[str]:
    """Return governance/absence disclaimer hits that must not appear in a prompt."""
    hits: list[str] = []
    for rx in PROMPT_POISON_PATTERNS:
        m = rx.search(prompt or "")
        if m:
            hits.append(m.group(0))
    return hits


def visual_clause(text: str, *, first_sentence_only: bool = False) -> str:
    """Keep positive visual description; drop provenance absence disclaimers."""
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ""
    kept: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", cleaned):
        s = sent.strip()
        if not s:
            continue
        if any(rx.search(s) for rx in PROMPT_POISON_PATTERNS):
            continue
        kept.append(s)
        if first_sentence_only:
            break
    return " ".join(kept).strip()


def reference_grounding(
    char_names: list[str] | None = None,
    *,
    has_scene_ref: bool = False,
    char_tags: dict[str, str] | None = None,
) -> str:
    """Name attached references by content (for multi-reference image models)."""
    bits: list[str] = []
    if has_scene_ref:
        bits.append(
            "Match the scene photograph's architecture, lighting, color grade, "
            "and spatial layout."
        )
    tags = {k.lower(): v for k, v in (char_tags or {}).items() if v}
    for name in char_names or []:
        key = str(name).strip().lower()
        label = key.replace("_", " ").title()
        if not label:
            continue
        tag = tags.get(key, "")
        if tag:
            bits.append(
                f"Match {label} ({tag}) appearance and wardrobe to {label}'s reference image."
            )
        else:
            bits.append(
                f"Match {label}'s appearance and wardrobe to {label}'s reference image."
            )
    if has_scene_ref or len(char_names or []) >= 2:
        bits.append(
            "Single continuous unsplit photograph in one shared physical space; "
            "never a split-screen, diptych, collage, or vertical divider."
        )
    return " ".join(bits)


# Fixed scaffold every derivation prompt carries. Kept as one constant so the
# vocabulary check below can subtract it: craft language is not scene content.
# Raw story prose (`stages_phrase`) stays in YAML metadata for gates (R-P11 /
# subject grounding) and is intentionally omitted here so text-capable models
# do not paint quoted sentences onto walls or literalize figurative terms.
PROMPT_TEMPLATE = "{brief}. Focus on {subject}. {refs} {locked} {framing}"

LOCK_TEMPLATE = (
    "Place: {place} ({interior_exterior}). Layout: {layout}. "
    "Light: {light} ({time_of_day}). Palette: {palette}."
)


# Every derivation names the light when positively specified. Pasting layout,
# cast, props, or invented[] makes the model paint later actions or blanks.
TIGHT_LOCK_TEMPLATE = "Light: {light} ({time_of_day}). Palette: {palette}."

# Optional continuity fields. Present on the lock, they are held in every
# derivation. Layout, cast, props, and action stay out. Wardrobe lives on the
# character canonical when character refs are attached.
CONTINUITY_HOLD = (
    ("place", "Place"),
    ("wardrobe", "Wardrobe"),
    ("body", "Body"),
    ("direction", "Direction"),
    ("scale", "Scale"),
)
HOLD_PREFACE = "Hold from the scene photograph:"


def _hold_text(key: str, val) -> str:
    """A continuity fact, not an inventory for the model to paint."""
    if isinstance(val, list):
        parts = []
        for item in val:
            if isinstance(item, dict) and item.get("name"):
                parts.append(str(item["name"]))
            else:
                parts.append(str(item))
        val = ", ".join(parts)
    return visual_clause(str(val), first_sentence_only=(key == "place"))


def continuity_hold(lock: dict, *, omit_wardrobe: bool = False) -> str:
    """The continuity facts the derivation must hold."""
    bits = []
    for key, label in CONTINUITY_HOLD:
        if omit_wardrobe and key == "wardrobe":
            continue
        val = lock.get(key)
        if val is None or val == "" or val == []:
            continue
        cleaned = _hold_text(key, val)
        if not cleaned:
            continue
        if not cleaned.endswith("."):
            cleaned = f"{cleaned}."
        bits.append(f"{label}: {cleaned}")
    if not bits:
        return ""
    return f"{HOLD_PREFACE} " + " ".join(bits)


def layout_pasted(prompt: str, layout: str) -> bool:
    """True when the derivation was asked to stage the lock's other events.

    The layout is every later action in the scene (who enters, whose hands go
    up). A prompt that contains it paints those actions onto a sentence that
    does not name them.
    """
    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip().lower()

    lay = norm(layout)
    if len(lay) < 24:
        return False
    return lay in norm(prompt)


# A person who arrives is absent from every earlier still. "Walked down the
# street" is not an arrival into a room; the verb has to be the entrance.
ARRIVAL_VERB = re.compile(
    r"\b(walked in|walks in|entered|enters|came in|comes in|"
    r"arrived|arrives|stepped in)\b",
    re.I,
)


def _role_token(role: str) -> str:
    return str(role).replace("_", " ").strip()


def _names_role(text: str, role: str) -> bool:
    token = _role_token(role)
    if not token:
        return False
    return re.search(rf"\b{re.escape(token)}\b", text, re.I) is not None


def arrival_bodies(plates: list[dict], lock: dict) -> dict[str, dict]:
    """The first anchor whose text says this cast role arrives.

    That still is the body. A later image of the same role that was rolled
    from an earlier photograph invents a second person.
    """
    roles = [
        r for r in (lock.get("cast") or [])
        if isinstance(r, str) and _role_token(r)
    ]
    ordered = sorted(
        (p for p in plates if str(p.get("scene")) == str(lock.get("id"))),
        key=lambda p: (int(p.get("source_unit_n") or 10**9), str(p.get("id"))),
    )
    found: dict[str, dict] = {}
    for role in roles:
        for plate in ordered:
            if not plate.get("anchor"):
                continue
            text = (
                f"{plate.get('stages_phrase') or ''} "
                f"{plate.get('description_text') or ''}"
            )
            if _names_role(text, role) and ARRIVAL_VERB.search(text):
                found[role] = plate
                break
    return found


def arrival_body_errors(
    plates: list[dict],
    locks: dict[str, dict],
    only_ids: set[str] | None = None,
) -> list[str]:
    """A later image of someone who arrives must be generated from that still."""
    by_scene: dict[str, list[dict]] = {}
    for plate in plates:
        by_scene.setdefault(str(plate.get("scene")), []).append(plate)
    errors: list[str] = []
    for sid, lock in locks.items():
        for role, intro in arrival_bodies(by_scene.get(sid, []), lock).items():
            still = str(intro.get("still_path") or "")
            who = _role_token(role)
            for plate in by_scene.get(sid, []):
                if plate.get("id") == intro.get("id"):
                    continue
                if only_ids is not None and plate.get("id") not in only_ids:
                    continue
                named_in = str(plate.get("subject") or "")
                if plate.get("anchor"):
                    named_in = (
                        f"{named_in} {plate.get('stages_phrase') or ''} "
                        f"{plate.get('description_text') or ''}"
                    )
                if not _names_role(named_in, role):
                    continue
                refs = [str(r) for r in (plate.get("reference_images") or [])]
                if still and refs and refs[0] == still:
                    continue
                errors.append(
                    f"{plate['id']}: names {who}, who arrives in {intro['id']}, "
                    f"but the first reference is not that still — a person who "
                    f"enters is one body (R-P2 / class 24)"
                )
    return errors


def _lock_visual_summary(lock: dict, *, include_place: bool = False) -> str:
    """Positive visual summary of place/light/palette without absence prose."""
    bits: list[str] = []
    if include_place:
        place = visual_clause(str(lock.get("place") or ""), first_sentence_only=True)
        ie = str(lock.get("interior_exterior") or "").strip()
        if place:
            place_s = place.rstrip(".")
            bits.append(f"Place: {place_s} ({ie})." if ie else f"Place: {place_s}.")
    light = visual_clause(str(lock.get("light") or ""))
    tod = str(lock.get("time_of_day") or "").strip()
    if light:
        light_s = light.rstrip(".")
        bits.append(f"Light: {light_s} ({tod})." if tod else f"Light: {light_s}.")
    elif tod:
        bits.append(f"Light: {tod}.")
    palette = visual_clause(str(lock.get("palette") or ""))
    if palette:
        bits.append(f"Palette: {palette.rstrip('.')}.")
    return " ".join(bits)


def scenery_prompt(
    framing: str,
    size_brief: str,
    phrase: str,
    lock: dict,
    *,
    char_names: list[str] | None = None,
    char_tags: dict[str, str] | None = None,
) -> str:
    """Positive-only anchor/scenery prompt. Never pastes layout or invented[]."""
    parts = [f"{framing.rstrip('.')}. {size_brief.rstrip('.')}."]
    beat = visual_clause(phrase).rstrip(".")
    if beat:
        parts.append(f"Scene beat: {beat}.")
    look = _lock_visual_summary(lock, include_place=True)
    if look:
        parts.append(look)
    refs = reference_grounding(char_names, has_scene_ref=False, char_tags=char_tags)
    if refs:
        parts.append(refs)
    parts.append(POSITIVE_FRAMING_CUE)
    return " ".join(p for p in parts if p).strip()


def prompt_for(
    operator: str,
    lock: dict,
    anchor_phrase: str,
    subject: str = "",
    *,
    char_names: list[str] | None = None,
    char_tags: dict[str, str] | None = None,
) -> str:
    """Derivation prompt: positive camera move over the scene photograph."""
    _ = anchor_phrase  # retained for signature compatibility; kept out of prompt
    look = _lock_visual_summary(lock, include_place=False)
    held = continuity_hold(lock, omit_wardrobe=bool(char_names))
    locked = " ".join(p for p in (look, held) if p)
    refs = reference_grounding(char_names, has_scene_ref=True, char_tags=char_tags)
    return " ".join(
        PROMPT_TEMPLATE.format(
            brief=OPERATORS[operator]["brief"],
            subject=subject or "the place",
            refs=refs,
            locked=locked,
            framing=POSITIVE_FRAMING_CUE,
        ).split()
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
    # Mean hue moves when a coloured object enters or leaves the frame. A
    # matching palette (high histogram correlation) is the same light; hue
    # only convicts a frame whose palette has also left the anchor.
    # A subject move (closer, insert, hands) is filled by the named object, so
    # its mean hue is that object's colour, not a new light on the place.
    # Luma still catches a day/night flip on those shots.
    exempt = threshold("derivation.hue_exempt_hist_corr")
    # A reverse puts the opposite wall in frame, so mean hue moves by that
    # wall's colour while the light is unchanged. Luma was already checked.
    # A larger hue move, or a palette that has left the anchor, still fails.
    opposite_wall = (
        operator == "reverse"
        and measured["hist_corr"] >= threshold("derivation.reverse_wall_hist_corr")
        and measured["hue_delta"] <= threshold("derivation.reverse_wall_hue_delta")
    )
    if (
        not opposite_wall
        and tol is not TOLERANCE["subject"]
        and measured["saturation"] >= MIN_HUE_SATURATION
        and measured["hue_delta"] > tol["hue_delta_max"]
        and measured["hist_corr"] < exempt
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


def subject_names_person(subject: str) -> bool:
    """A closer on a person is measured by that body. A closer on a prop is not.

    An empty subject keeps the face floor: an unlabeled push still has to
    land on someone. A capitalised token is a character name.
    """
    text = (subject or "").strip()
    if not text:
        return True
    if re.search(
        r"\b(he|she|him|her|they|them|man|woman|men|women|child|children|"
        r"boy|girl|crowd|person|people)\b",
        text,
        re.I,
    ):
        return True
    return bool(re.search(r"\b[A-Z][a-z]{2,}\b", text))


def face_verdict(
    operator: str,
    anchor_frac: float,
    derived_frac: float,
    subject: str = "",
) -> str | None:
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
            if anchor_frac <= 0.0:
                # Neither frame has a detectable face: the people are seen
                # from behind. The detector cannot tell a push from a miss.
                # Illumination still judges the plate.
                return None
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
            # The floor is the named person. A poster closer with two small
            # bystanders at the bottom is still a closer of the poster.
            if subject and not subject_names_person(subject):
                return None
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
        + HOLD_PREFACE
        + " "
        + " ".join(label for _, label in CONTINUITY_HOLD)
        + " "
        + POSITIVE_FRAMING_CUE
        + " "
        + reference_grounding(["character"], has_scene_ref=True)
        + " "
        + SAFE_AREA_BRIEF
    )
)


# Pure spatial/camera/framing/stop tokens allowed in a derivation's `subject`
# without having to appear verbatim in the sentence or props. Concrete objects
# (parcel, bouquet, helicopter) are NOT here.
GENERIC_SUBJECT_WORDS = frozenset(
    {
        "this", "that", "these", "those", "with", "from", "into", "onto",
        "over", "under", "near", "beside", "behind", "front", "side", "left",
        "right", "back", "between", "across", "along", "through", "around",
        "toward", "towards", "after", "before", "while", "where", "when",
        "here", "there", "same", "other", "both", "each", "every", "some",
        "only", "still", "more", "less", "very", "just", "away", "down",
        "ahead", "beyond", "above", "below", "inside", "outside", "place",
        "scene", "space", "view", "shot", "frame", "angle", "moment", "detail",
        "background", "foreground", "distance", "edge", "figure", "figures",
        "person", "people", "body", "bodies", "face", "faces", "head", "heads",
        "hand", "hands", "eyes", "shoulder", "shoulders", "pair", "group",
        "empty", "wide", "close", "medium", "tight", "whole", "entire",
        "looking", "standing", "walking", "sitting", "turning", "moving",
    }
)


def _stem(word: str) -> str:
    w = word.lower().strip("'-")
    for suf in ("ings", "ing", "ied", "ies", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def subject_grounding_error(
    plate: dict, anchor: dict, lock: dict | None
) -> str | None:
    """A derivation's subject must exist in the served sentence, anchor, or lock props.

    Excludes `layout` and `invented`: layout holds later actions, invented holds
    unstated gaps. An ungrounded subject (e.g. a parcel under a slope sentence
    when no parcel is in the anchor or props) is an invented claim, not an angle
    (P2).
    """
    subject = str(plate.get("subject") or "").strip()
    if not subject:
        return None
    sources = [
        str(plate.get("stages_phrase") or ""),
        str(plate.get("description_text") or ""),
        str(anchor.get("stages_phrase") or ""),
        str(anchor.get("description_text") or ""),
    ]
    if lock:
        sources.append(visual_clause(str(lock.get("place") or ""), first_sentence_only=True))
        sources.append(visual_clause(str(lock.get("light") or "")))
        sources.append(visual_clause(str(lock.get("palette") or "")))
        for key in ("cast", "props"):
            val = lock.get(key)
            if isinstance(val, (list, dict)):
                sources.extend(str(v) for v in _flatten(val))
            elif val:
                sources.append(str(val))
    allowed_raw = {w.lower() for w in WORD.findall(" ".join(sources))}
    allowed_stems = {_stem(w) for w in allowed_raw}
    ungrounded: list[str] = []
    for w in WORD.findall(subject):
        lw = w.lower()
        if len(lw) < 4 or lw in GENERIC_SUBJECT_WORDS or lw in CRAFT_WORDS:
            continue
        if lw in allowed_raw or _stem(lw) in allowed_stems:
            continue
        if lw not in ungrounded:
            ungrounded.append(lw)
    if ungrounded:
        return (
            f"derivation subject {subject!r} names {', '.join(ungrounded[:5])} "
            f"— absent from the served sentence, anchor, and lock props (R-P2)"
        )
    return None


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
        base = lw[:-2] if lw.endswith("'s") else lw
        if len(base) < 4 or lw in vocabulary or base in vocabulary or lw in seen:
            continue
        seen.append(lw)
    return seen
