---
name: illustrated-audiobook-cut
description: >-
  Direct the illustrated-audiobook edit: plates are inventory, the cut is
  taste. Use when assembling animatics, timing stills against VO, writing or
  revising a cut YAML, or when picture changes feel like a slideshow / too
  algorithmic.
---

# Illustrated audiobook cut

**North star:** the cut is one stage of an unattended script-to-movie pass
(canonical:
[`.cursor/rules/operating-architecture.mdc`](../../rules/operating-architecture.mdc)).
Direct straight through and let the gates catch you; never pause for the
operator, and never bank on a note arriving mid-run. Time is not the
constraint. A cut that reuses one prompt across a scene, labels a
hold-filling angle as a spectacle so drift is not measured, or sits on the
hold cap to avoid another angle is not directed. `python3
scripts/chapter_status.py N` says what the cut is owed before you start.

## Where things live

| Layer | Home | Owns |
|---|---|---|
| **D-rule text (canonical)** | `rules/director/D*.yaml` + `rules/harvest/P*.yaml` | **D1–D17**, **R-P1–P13**, and the bans each guards — one record per rule |
| Compiled for the console | `docs/director_rules_catalog.json` | build artifact of `scripts/compile_rules.py`; never hand-edit it |
| Thresholds | `config/thresholds.yaml` | every number a gate judges by, with what it guards and where it came from |
| Director judgment | **this skill** | how to think about the cut; workflow; pacing |
| Classification | `rules/classification/R*.yaml` + `docs/classification-rules.md` | dialog / narration / description |
| Plate inventory | `scripts/build_plates.py` (R-P1…R-P11) | description harvest + judged narration scenery + supplemental spectacle |
| Source screens | `scripts/harvest_source_figures.py` (P13) | a device card, chart, or figure the published page already draws |
| **The cut** | `movie/*_cut.yaml` | which plate is on screen when, and **why** |
| **Sound map** | `movie/*_sound.yaml` | place beds + source-named accent hits under VO |
| Dumb executor | `scripts/assemble_segment_animatic.py` | dissolves, Ken Burns, mix, mux — **never invents cuts or cues** |

Do not put taste in the assembler. Do not put R1–R5 classification into this
skill. Do not restate D-rule bodies here — cite `D{n}` and read the catalog;
this skill duplicating the catalog is how the two surfaces drifted last time.

## Core stance

- **Plates are inventory, not a shot list.** Harvest many; the cut selects.
  Unused plates are fine — starving long VO of picture is not.
- **Most of the visual writing is spoken.** Classification asks "is this said out
  loud", not "is this a picture", so in prose like this the concourse, the empty
  yard beside the busy warehouse, the light on the canal all land in `narration`.
  Harvest that reads `description` only builds inventory out of what was left
  over — stage directions and crumbs — and then the cut parks leftovers under
  scenic VO. That is how a tip goes D16-clean, framing-clean and still scores
  sub-5: it looks starved beside the words it is reading (operator 2026-08-06).
  Narrated place is legitimate picture material under the judged R-P5 class, and
  it is cut **onto the words it quotes** (R-P11). See *Growing inventory*.
- **A screen the page draws is the still (P13).** `harvest_source_figures.py`
  renders each device card, chart, or figure in the published HTML. Seat that
  still on the words that address it, once. Do not generate a photograph of
  someone looking at the device in its place, and do not read the screen's own
  words as voice.
- **Harvest before you cut.** If a scene's spoken bed is long and its distinct
  usable plates are few, the fix is **more inventory** — derived off the scene
  anchor (see *Growing inventory* below), *then* selection. Stretching holds or recycling the
  same plate to cover thin inventory is the primary lazy-cut failure
  (D16 / audit class 25) — it reads as "images lasting too long" in the render.
  Inventory-richness precheck is per tip segment: zero in-range plates under a
  long spoken bed is a **harvest blocker**, not a license to D5-split foreign
  geography (ch02 TGV S257–S332) and **not** a license to bridge earlier-place
  leftovers under later VO (tourist Edinburgh under apartment / Franklin /
  night-Aineko). Tip masters must not pin any cut whose notes, brief, or whys
  admit `bridging` / `place-hold` / `until inventory lands`.
  **Framing-fail substitution is banned:** if `validate_plates` FAILs a still,
  regenerate it or harvest a same-scene multi-angle — never clear F1–F3 by
  swapping a foreign / prior-scene plate into the cut (`framing-safe swap`).
  Mechanical precheck before tip pin:
  `python3 scripts/validate_cut.py --cut <segment>` must PASS with **near-zero
  WARN floods** (D12 rate, long-hold p50); a green PASS that prints hundreds of
  D12/long-hold WARNs is not tip-grade. Repeated images are no longer a WARN —
  they FAIL, per segment and again across the master.
- **12s is a cap, not a target.** `MAX_HOLD_SECONDS` (12.0s, `scripts/cut_timing.py`)
  is the D5 emergency ceiling. Author most holds in the **3–5s** range; expect
  `validate_cut` to WARN at ≥5s and **FAIL** when median hold ≥8s (authored
  toward the cap — ch04 free-TTS segments rode p50=10.5s under an 11s floor)
  **or** when ≥80% of shots share one identical `hold_seconds` (metronome
  under the p50 gate — remade tip fixed every shot at 6–7s)
  **or** when a shot is at or under 1.0s, or three consecutive shots each sit
  under the 2.8s authoring floor (a burst). One short beat between readable
  holds is a cut. Vary holds with
  the beat. A segment whose **median** hold sits near the cap was authored to
  the cap — redo it. Holds are *not* the lever for thin inventory: a longer
  hold and a repeated image are the same defect wearing different clothes.
- **A capped hold must not open a hole.** When every angle of a sentence is
  already at 12s and speech remains before the next picture, pull the next
  angle back to the cap and give whatever is left to the following shots'
  unused room under the cap. `seat_on_words.py` stops at the cap and leaves
  that remainder untiled; `validate_cut` then FAILs the gap. Close it in the
  cut. Do not invent silence, and do not start a later sentence's only picture
  so early that its own words fall outside the shot.
- **Runtime is the spoken bed.** No inserted silence to advance inventory or pad
  duration. Directed pickup before a spoken unit is D9's job (cap ≤2.5s;
  assembler never invents it).
- **A picture of quoted words lands on those words (R-P11).** Right sentence is
  not right moment: a scenic line can run twenty words and name its subject last,
  so a plate quoting *"the robotized warehouse next door"* must not be on screen
  while the narrator is still on *"its emptiness is a sign of the times"*. Place
  it with `at_offset_seconds` — `validate_cut` maps the quoted phrase onto the
  clip's measured speech and FAILs a shot that misses it, WARNs on a near miss.
  Covering the whole sentence with one long hold to be safe is the wrong answer
  (that is D5 drag); cut the sentence into its beats instead.
- **Cut on intention** — every shot carries a one-line `why`; if you cannot say
  why, drop the shot. Identical-why angle ping-pong is fair-share, not D11.
- **The picture must belong to the words.** A plate under VO either stages a
  concrete spoken claim (D10), coheres as established place/atmosphere **of the
  same continuous scene / place-family** (D4/D7), or gets cut. Parking leftover /
  next-inventory / earlier-place plates under unrelated VO is D12 — treat every
  `WARN D12 signal` as a defect until the `why` defends it. Bridging is never a
  defense. **`place_hold` + identical `d12_defense` stamps are not a defense** —
  that was the ch04 laundering move (100% place_hold on a zero-inventory
  segment, green gate). **Cycling in-range inventory under foreign VO until
  out-of-segment D12 stays at 0% is the same laundering class** — `validate_cut`
  FAILs when ≥50% of shots have source_unit disjoint from the spoken span
  (D4 place holds are occasional, not a majority). D4 allows rare same-scene
  atmosphere holds of a plate that still *reads* with the spoken place; it does
  not license cycling prior-segment event/body plates under later thesis VO, and
  it does not clear a harvest blocker. Tip notes must not say `place-locked` /
  `place-hold` / `bridging`.
- **Figurative VO is not a picture brief (D17).** Idiom, metaphor, finance slang,
  internal sensation (*Moldovan pyramid scheme*) → hold airport/place, never
  literalize the trope. Do not GenerateImage from narration/dialog text unless
  it is a marked D10 supplemental spectacle. Diegetic media-on-screen (*Barney
  in her viewport*) stays **in the established place** (viewport / habitat) —
  do not promote the media subject into a foreign geography (desert dino).
- **Directed means judged, not generated.** A tip `_cut_vN` is authored scene by
  scene by an agent reading the spoken beat and choosing a plate for a reason.
  Generator scripts (`author_*.py`) may emit **scaffolds only** — label
  `authored_by: scaffold` and never pin one in a master. Rewriting the generator
  so its output *looks* directed is the banned move that shipped two 2/10s:
  `validate_cut` now FAILs template whys (≥50% sharing a normalized stem),
  scaffold stems (`bridging still`, `under "…" hold`, `#N … plate_…`),
  **rotating multi-template stamp families** (≥50% matching a closed set —
  legacy `same-scene body/place` / `picture the beat` / … **and** the ch04
  paste-set `VO "…" needs …` / `claim "…" → show …` / `under "…" keep …` /
  `narration spine:` / `make "…" visible via …` / `carried by plate_S…`
  **and** the remade-tip set `answers the line` / `listener catches` /
  `turn lands on` / `pressure of` / `reply beat` / `spoken "…" needs the
  faces…readable` / `picture carries` / `establish "…" with` / `hold …
  while VO says` / `beat "…" — … stays on screen`),
  high out-of-segment **or** ≥50% source-disjoint D12 rate, zero in-range
  inventory, ≥40% `place_hold+d12_defense`, identical `d12_defense` on ≥8
  shots, **uniform hold** (≥80% of shots sharing one identical
  `hold_seconds` — metronome under the p50≥8 gate), any repeated image, and
  algorithmic-why strings (D1∩D3). Numbering every why uniquely does **not**
  evade the gate. A `why` names the **spoken beat's content and the intention**
  — good: *"land the reclaim-office dead end before the suitcase gag turns"*;
  banned shapes: pasting `stages_phrase` under foreign VO, *"<place>: hold
  <stages_phrase> under S<n>"*, chronological / forward-only / next-inventory,
  and the rotating stamp family above. **Clearing place_hold bans by inventing
  a new stamp vocabulary is the same violation** — widen `STAMP_FAMILY` in
  `validate_cut.py`, do not ship green.
- **Chapter-cast refs on every GenerateImage (D15).** `reference_images` must
  derive from characters named in the plate's source text — never a silent
  wrong-chapter default (ch04 shipped Manfred refs on Amber habitat plates).
  `build_plates.py --default-identity` is the chapter protagonist fallback;
  `validate_plate_provenance` FAILs when a named character's `refs/<name>/`
  is omitted.
- **Free-TTS first tips are not a cut holiday.** `macos_say` / local TTS may
  replace Venice for voice quality, but every other rail (directed cut, D8
  accent hits, provenance, character refs, hold discipline) still ships.
  Beds-without-hits while spoken bed names sonic events remains a class-20
  work item — free voice does not excuse silent thrusters / docking rings /
  plasma rockets.
- **One image, once, per movie (D16).** A movie may not put the same image on
  screen twice — not a second shot in the segment, not a dialogue A/B return,
  not a re-establish three segments later. Image identity is the **delivered
  bytes**: two plate ids sharing a `still_path` or holding twin stills are one
  image and get one shot between them. There is no reuse budget to ride; the
  old ≥2×-warn / ≤3-narration / ≤4-spread / ≥5×-FAIL thresholds are gone
  (operator 2026-08-06 — the tips rode them to 197 images under 382 shots).
  **Dialogue is no longer an exemption:** an exchange is covered by harvesting
  a *fresh* angle per beat (speaker single, reverse, reaction insert, hands,
  wider two-shot) — the coverage-set idea survives only as a harvest brief,
  never as a licence to return to a used still.
  So the arithmetic runs the other way now: `distinct usable in-range plates ≥
  shots ≈ spoken_seconds / 4s`, plus headroom for framing FAILs, **before**
  cutting. One-plate-per-description-unit harvest cannot satisfy that —
  multi-angle harvest (R-P2 `plate_S{n}_2`, `_3`, …) is mandatory on any scene
  with real spoken length, and those angles are **derived from the scene
  anchor**, never re-rolled from the sentence (*Growing inventory* below).
  A bed the local harvest cannot cover uniquely is a **harvest blocker**:
  derive more angles. Do not cover the gap with a return, a longer hold, a
  foreign / prior-scene leftover, or place_hold stamps. When authoring via `scripts/author_directed_cut.py`: **local
  inventory only**, drawn without replacement across the whole chapter. Prefer
  underrepresented composition sizes and prompt prefixes so used inventory
  stays under `validate_plate_variety` MAX_PREFIX_SHARE. Spine-end snap that
  shortens holds is banned under the tight-capacity budget.
- **Compose the inventory like coverage, not a contact sheet of mediums (D16).**
  Every GenerateImage prompt states its shot size; per scene the harvest spans
  ≥3 composition classes (wide/establishing, medium, close/insert,
  over-shoulder, environment-only). **Multi-angle ranks ≥2 must cycle
  non-medium compositions** so topping up capacity cannot push the segment's
  8-word prompt-prefix share over the variety gate — if the pool itself is
  medium-majority, add non-medium angles (or regenerate) before cutting; do
  not relabel prompts on existing plate ids. Person-bearing lines (named
  characters including Alan/Gianni/Franklin/Bob/Jack, pronouns *him/her/they*)
  must never stamp `environment only`. No subject gazing into the lens unless
  the source stages being addressed; affect matches the beat's tone (D14 —
  a lens-smirk under grief VO is a break). Gate:
  `python3 scripts/validate_plate_variety.py --cut …` FAILs prompt-template
  and shot-size monoculture.
- **Chapter stills only.** `plate_S{n}_*` ids are **not** globally unique across
  chapters. Select only plates whose `still_path` lives under this chapter's
  `out/ch0N/stills/` and whose bytes are not twins of another chapter's same id.
  Run `python3 scripts/validate_plate_provenance.py --master movie/ch0N_master.yaml`
  before assemble (audit class 27). Never copy or reuse another chapter's PNG
  under a colliding id.
- **Locks hold**: prop scale/state (D13), VO body-staging (D14), recurring
  non-human + place geography via `refs/<name>/canonical.*` (D15).
- Full rule text, worked instances, banned list: `docs/director_rules_catalog.json`.

## Where inventory comes from: description **and** judged narration (R-P5)

Two sources, one bar. Description units harvest as they always did (R-P1). Spoken
units are read a second time, line by line, and most of them harvest nothing —
what you are looking for is prose a camera could be pointed at.

Emit the sheets, judge them, ingest the judgment:

```bash
python3 scripts/build_plates.py --chapter N --emit-scenery-sheets
#   → data/scenery_batches_ch0N/_judge_sheets/batch_*.txt   (commit these)
#   an agent reads each sheet and answers three tests per harvested line:
#     photographable  — name what the frame would hold (place, light, crowd,
#                       structure, prop-in-state, body-in-location)
#     literal         — the noun does literal work, not figure of speech
#     scene_member    — belongs to a locked scene, or names a NEW place that
#                       needs its own lock card
python3 scripts/build_plates.py --chapter N --scenery data/scenery_batches_ch0N/judged.yaml \
    --plates movie/ch0N_plates.yaml --locks movie/ch0N_scene_locks.yaml
python3 scripts/validate_scenery_harvest.py --plates movie/ch0N_plates.yaml --buckets movie/ch0N_buckets_v1.yaml
```

What makes a line harvest, worked both ways:

| Spoken line | Verdict |
|---|---|
| *"The robotized warehouse next door is, in contrast, frenetically busy, packing parcels"* | harvest — loading bay, handling robots, pallet stacks; literally there |
| *"the global reputation market has gone nonlinear"* | nothing — market abstraction, hold place (D17) |
| *"He can see the Stalinist lines of control chaining it to the cash register"* | nothing — concrete nouns inside a metaphor (audit class 28) |
| *"Manfred decides he's going to make himself temporarily rich"* | nothing — a decision is not a picture |

Non-negotiables, because this class is the easiest one in the pipeline to fake:

- **`stages_phrase` is quoted, never paraphrased** (R-P3). The quote is what pins
  the picture to the sentence and tells the cut when to land it.
- **The three answers are the judgment** and get written down per line. A keyword
  sweep for `street|room|sky` is the generatable substitute — same violation as
  ch02's regex classifier, and it will literalize every metaphor in the book.
- **Sheets are committed.** They are the evidence the chapter was read.
- **The quoted words decide who is in frame.** An unpeopled place takes no face
  ref and no protagonist default — otherwise a warehouse plate grows a Manfred.
- **A watchlist hit needs an argument.** Simile, market abstraction, interior
  sensation and thesis language force a written `figurative_defense` naming what
  is literally in frame; the honest answer is usually to harvest nothing.

## Growing inventory: one anchor, then derivations (R-P2 / R-P8)

One image per shot means a scene needs many images, and the tempting way to get
them — call the generator again on the same sentence with a different framing
line — is the thing that makes a cut feel like it was assembled from four
different rooms. Each text roll re-invents the place, and **the thinner the
description, the more it invents**: three ch03 stills of the same opening scene
measured 139° of hue and a third of exposure apart. So inventory grows by
derivation:

1. **Lock the scene once.** Write the scene's card in
   `movie/ch0N_scene_locks.yaml` — place, interior/exterior, layout, light,
   time of day, cast, props *with state*, palette — reading the whole scene, not
   one sentence. Everything the text does not say goes under `invented:` with the
   reason. That list is the honest part: a scene the text barely describes has a
   long `invented` list, decided **once** and then held, instead of forty silent
   re-inventions.
2. **Anchor it.** The scene's first plate is its anchor: one text-to-image roll
   composed from the lock card + character refs, judged and framing-gated. If the
   anchor is wrong, fix the anchor — everything downstream inherits it.
3. **Plan the ladder against the beats.** Read the spoken bed, count the shots
   you need, and assign each one an operator for a *reason*: `wider` to give the
   place scale, `closer` when the beat turns on a person, `insert` when the words
   land on a prop, `reverse`/`ots` on an exchange, `empty` when the scene is
   emptied or waiting, `depth` when attention moves off the subject, `hands` on
   gesture and handling, `orbit` when the same moment needs a second read. The
   operator is a *why*, not a slot to fill — a `closer` under narration about the
   room is as arbitrary as any stamp. Repeat an operator on one anchor only for a
   different `subject`.
4. **Write records mechanically, generate against the anchor.**
   `python3 scripts/build_plates.py --derive --plan movie/ch0N_derivation_plan.yaml
   --plates movie/ch0N_plates.yaml --locks movie/ch0N_scene_locks.yaml`, then
   GenerateImage each with `reference_image_paths` exactly as written — anchor
   still first, character refs after. A derivation inherits its anchor's
   `stages_phrase`: a second camera position is not a second claim about the text.
5. **Measure it.** `validate_plates.py --write` for framing, then
   `validate_plate_derivation.py`, which compares the delivered pixels to the
   anchor (illumination, palette, face geometry vs the declared operator). A
   derivation that drifted gets regenerated from the anchor — not accepted
   because the prompt asked nicely. The lock's continuity fields — place,
   light, wardrobe, body, props, direction, action, scale, cast — are carried
   into that derivation prompt when the card has them. Layout is not pasted
   back in; the anchor photograph is the room. A later plate with no
   `derived_from` is not served, and `stills_queue.py copy` will not land it.
   `chapter_status` treats that parentless plate as framing still owed, so
   the runner does not walk past it to the audit.

```yaml
# movie/ch0N_scene_locks.yaml — one card per scene, written before any image
scenes:
  - id: sc_041_051
    units: [41, 51]
    place: "Amber's cabin aboard the Sanger"
    interior_exterior: interior
    layout: "sleeping bag slung across a curtained nook; locker wall camera left"
    light: "single warm sconce, low from the left; no daylight"
    time_of_day: "ship night"
    cast: [amber]
    props:
      - {name: velour curtain, state: half drawn}
    palette: "amber and dull steel"
    invented:
      - "sconce position — text names no light source"

# movie/ch0N_derivation_plan.yaml — judgment: which operator serves which beat
scenes:
  - scene: sc_041_051
    anchor: plate_S41_1
    derivations:
      - {operator: closer, subject: amber, beat: 44, why: "the decision lands on her face"}
      - {operator: insert, subject: curtain, beat: 46, why: "VO turns on what she is hiding behind"}
      - {operator: empty, beat: 50, why: "she is gone and the cabin keeps waiting"}
```

**A derivation may not add content.** If the shot you want needs an object,
person or place that is in neither the anchor nor the scene's text, it is a new
claim: either the text supports it as a D10 spectacle plate, or it does not
belong in the movie. Same-scene means same place. A second anchor is a new
moment in that place (light, occupancy, prop state) and it must say so in
`anchor_reason` — and it is still generated from the scene's first still.
`reference_images` lists that still first. A reason without it is a fresh text
roll, and the stills queue will not serve the plate or accept the file.
`scripts/watch_chapter.py` lays every later shot beside that first still so the
audit can see whether the scene stayed one place. The continuity pass is the
other sheet it writes: `pairs/`, each frame beside the frame before it. A plate
can keep the anchor's light and face size and still replace the person, the
clothes, or a prop. That is a break when the words on that cut do not do it.
Matching the operator's face size is not the same person.

**When the ladder runs out.** Nine operators on a scene with two people and a
corridor eventually stops yielding distinct pictures. That is a real corner, and
D16 does not bend: declare it in the cut instead —

```yaml
ladder_exhausted:
  - scene: sc_041_051
    operators_tried: [wider, closer, insert, reverse, empty, depth]
    note: "two-hander in a bare cabin; every in-range image is on screen once"
```

`validate_cut` accepts it only when ≥6 operators were tried **and** every
in-range image is already used, and then downgrades the hold-p50 FAIL to a WARN.
It is an admission, so spend it well: give those holds the motion the plate was
granted. It never licenses repeating an image.

## Workflow

```
Task:
- [ ] 1. Read spoken units + durations in range
- [ ] 2. Inventory-richness precheck: distinct **unspent** in-range plates must
        be ≥ the segment's shot count (≈ spoken_seconds / 4s) — plates used
        elsewhere in this movie do not count — AND composition spread (≥3 shot
        sizes; prompts state size).
        Thin or monocultural scene → grow inventory, in this order:
        (a) judged narration scenery — did the spoken bed's own scenic lines get
            harvested at all? (--emit-scenery-sheets → judge → --scenery)
        (b) derivation ladder off each scene's anchor (--derive)
        then:
        python3 scripts/validate_scenery_harvest.py --plates … --buckets …
        python3 scripts/validate_plates.py --plates … --write   # derive framing
        python3 scripts/validate_plate_derivation.py --plates … --locks …
- [ ] 3. Write a scene brief (intention, not plate IDs)
- [ ] 4. Author / revise movie/<segment>_cut.yaml **scene by scene, by judgment**
        (holds 3–5s typical; 12s = cap; **every image once in the whole movie**;
        place-coherent only — no earlier-place rotation; whys from the spoken
        beat, never a template; plates quoting spoken words placed ON those words
        with at_offset_seconds — R-P11)
- [ ] 5. Author / revise movie/<segment>_sound.yaml (beds + hits)
- [ ] 6. python3 scripts/render_scene_sound.py --sound …
- [ ] 7. python3 scripts/validate_cut.py --cut …
        WARN lines are WORK ITEMS, not noise: fix D12 signals and long holds —
        or defend each in the shot's why. Repeated images FAIL here.
- [ ] 7b. python3 scripts/validate_cut.py --cut movie/ch0N_master.yaml
        Cross-segment repeats only show at master level — run it whenever a
        segment is re-cut, not just before assemble.
- [ ] 8. python3 scripts/validate_plate_variety.py --cut …   # monoculture gate
- [ ] 9. python3 scripts/validate_sound.py --cut … --sound …
- [ ] 10. python3 scripts/assemble_segment_animatic.py --cut …
```

### Scene brief (before plate IDs)

For each scene (split on source `* * *`):

- **Intention** — one sentence (e.g. “infect him with the city, then settle into waiting”).
- **Picture changes** — subject, power, tone, named spectacle, or a new angle of the same scene.
- **Hold through** — which VO stretches keep related coverage on purpose (not one marathon still).

Then map plates under that brief. Inventory first; selection second.

### Cut YAML shape

```yaml
package_id: ch01_units_1-37_cut
unit_range: [1, 37]
scene_brief:
  - scene: 1
    units: [1, 8]
    intention: "…"
shots:
  - plate_id: plate_S10_1
    from_spoken: 15
    pre_roll_seconds: 1.6   # D9: silence on VO spine BEFORE S15 audio
    hold_seconds: 5.4         # measured from unit start (includes pre-roll)
    why: "scene-break pickup: land brewery before the windmill thesis speaks"
  - plate_id: plate_S14_2
    from_spoken: 15
    at_offset_seconds: 5.4    # into the unit (after pre-roll + settle)
    through_spoken: 15
    why: "image and thesis lock once VO is into the argument"
```

`pre_roll_seconds` is only legal on a shot that opens a spoken unit (`at_offset_seconds`
absent/0). Offsets and holds are measured from unit start, which includes any pre-roll.
Shots must be contiguous across the VO bed (no gaps, no overlaps). `validate_cut.py`
enforces that, plus: plate exists, still file exists, `why` non-empty, spoken refs are
narration/dialog in range, pre-roll ≤2.5s.

## Anti-patterns (reject)

Canonical banned list: `docs/director_rules_catalog.json` `banned[]` — read it;
do not trust a paraphrase here. Skill-owned additions (not rule matters):

- Authoring holds to the cap: a segment whose hold-stats p50 ≈ `MAX_HOLD_SECONDS`
- Covering thin inventory with long holds / reuse instead of harvesting plates
- A second angle produced by re-prompting the sentence instead of deriving from
  the scene anchor — including "regenerate with a different framing brief"
- Harvesting only `description` units and then covering scenic narration with
  leftovers, place holds, or longer holds (R-P1 / audit class 13)
- Finding scenery by pattern-matching narration for place words instead of
  judging each line on a sheet — and stamping `narration_scenery` on the result
- A scenery plate on screen away from the words it quotes when `at_offset_seconds`
  would put it on them (R-P11 / audit class 29)
- A scene whose images predate its lock card, or whose unstated look decisions
  never got written down as `invented`
- Assigning derivation operators by rotation to fill shot slots (a ladder cycled
  `closer/insert/wider/closer…` against the beats is a stamp in camera clothing)
- `ladder_exhausted` declared to buy long holds while harvest sits unused
- Shipping a cut with unexamined `WARN` lines from `validate_cut`
- Tip use of ANY generator-authored cut (`author_*.py` — hold-latest or
  "improved") as the shipped cut — scaffold only; pin judgment-authored
  `_cut_vN` in the master. Upgrading the generator until its output passes
  gates is the same violation with extra steps.
- Template whys — one stamped pattern with the plate phrase pasted in
  (`"<place>: hold <stages_phrase> under S<n>"`)
- One-template plate prompts / all-medium inventory (`validate_plate_variety`
  FAILs this; fix at harvest, not by re-cutting the same mediums)
- Subject eye-lining the lens or mugging against the beat's tone (D14)
- Assembler inventing an edit, pre-roll, ambience, or SFX cues
- One-off still swaps with no `why` and no cut revision
- Copying finished masters to `~/Downloads/` (use `out/video/` only)

## Deliverable location

Segment animatics and the chapter **master** land **only** under `out/video/`.
Do **not** copy to `~/Downloads/` unless the operator explicitly asks.

### Master vs segment versions

- **Master tip:** `out/video/ch0N_master.mp4` — continuous cut from S1, stitched
  from pinned segment animatics in `movie/ch0N_master.yaml`.
- **Rebuild:** `python3 scripts/assemble_master.py --master movie/ch0N_master.yaml`
- **Isolated segment updates version:** write
  `movie/<segment>_cut_vN.yaml` + `out/video/<segment>_animatic_vN.mp4` — do
  **not** overwrite prior `_vN`. Pin the new paths in `movie/ch0N_master.yaml`,
  bump `version_out`, then re-run `assemble_master.py`.
- Segment files without `_vN` may exist as tips; the master pin is authoritative.

## Assembler duties only

- Build continuous VO bed from current `narration`/`dialog` units
- Honour directed `pre_roll_seconds` (silence before speech; never invent it)
- Resolve cut → absolute in/out times
- Ken Burns + cross-dissolve
- Mix directed place beds + accent hits under VO (from sound YAML)
- Mux; fail if cut/sound invalid or assets missing

## Pacing (why the bed shouldn't drag)

Kokoro's stock read is ~141 wpm — under the 150–160 wpm audiobook norm — and it
bakes ~0.3s of dead air onto every clip head. A flat post-line pad stalls quick
dialog. Three derived fixes, all in `scripts/pacing.py` + `data/voice_cast.yaml`:

- **Speed** — per-speaker `speed` (default 1.12; Kokoro honors it ~linearly).
  Style-preamble / Gemini voices also take `speed`, but Gemini under-delivers
  raw wpm on heavy-accent speakers (e.g. one ch01 caller needed 1.85 for
  ~130 wpm). Set per-speaker `target_wpm` (default aim 150);
  `render_venice_tts.py` applies measured `atempo` capped so
  speed×atempo ≤ 1.25 (`MAX_COMPOUND_STRETCH`); the audit gate
  `validate_tts_pacing.py` enforces the same cap on the manifest. Accent lives
  in the style preamble; pace is a separate cast dial.
- **Lead/tail trim** — every synthesized clip is silence-trimmed on write.
- **Context breath pad** — `breath_pad(unit)`: snappy dialog ~0.10s, mid-thought
  ~0.15s, long sentence end ~0.42s. Shared by renderer, validator, assembler so
  bed timing can't drift.

Target ~150–155 wpm effective. If a speaker still drags, raise that speaker's
`speed` in `data/voice_cast.yaml` and re-render — don't post-hoc time-stretch
the finished mp4.

## Related

- **Canonical D1–D16 + banned list:** `docs/director_rules_catalog.json` (console sticky renders from it — `python3 scripts/render_cut_html.py`)
- Tip lineage: `movie/ch0N_master.yaml` `segments[].cut` (+ sibling `_sound` / `_plates` / framing / TTS) — the fresh rails, not legacy `units_*` files
- Hold-cap splitter: `scripts/enforce_hold_cap.py` + `movie/ch0N_fresh_hold_alt_map.yaml`
- Plate harvest gates: `scripts/build_description_plates.py`
- Derivation contract (operators, prompt scaffold, drift metrics): `scripts/derivation.py`;
  gate `scripts/validate_plate_derivation.py`; records `scripts/build_plates.py --derive`
- Narration-scenery contract (stageability tests, D17 watchlist, sheet schema):
  `scripts/scenery.py`; gate `scripts/validate_scenery_harvest.py`; phrase timing
  `cut_timing.phrase_window`
- Sound: `scripts/render_scene_sound.py` / `scripts/validate_sound.py`
- TTS pacing gate: `scripts/validate_tts_pacing.py`
- Voice casting (accent cues): `scripts/harvest_voice_cast.py`, `CLAUDE.md` system-fix principle
- Worked example (ch01, historical): `movie/ch01_fresh_s001-084_cut.yaml`
