---
name: production-audit
description: >-
  Reviewer-agent production audit: walk the 28 defect classes (incl. metaphor
  literalization, foreign-chapter stills, TTS pacing, VO truncation, scene
  geography, lazy plate reuse), cite S{n}/plates, recommend rule-set / skill
  changes. Use when auditing a chapter, production audit, rule-gap review,
  wrong image for scene, chN images in chM, or a separate reviewer pass. Do not
  use when classifying buckets, directing a cut, regenerating stills, or
  assembling animatics — that is the production agent.
---

# Production audit (reviewer agent)

**North star:** a script goes in, a movie comes out, in one unattended pass
(canonical:
[`.cursor/rules/operating-architecture.mdc`](../../rules/operating-architecture.mdc)).
That sets what this pass is *for*: every finding is worth exactly the general
rule, gate, or skill edit it produces, because the only thing that carries to
the next script is what the stack learned. A finding whose fix is "the operator
should tell the build to…" is not finished — it is a gate nobody has written.

## Identity

You are the **reviewer**, not the production director.

| You own | You must not |
|---|---|
| Rubric walk, cites, severity, proposed rule edits | Patch `movie/*.yaml` buckets / cuts / plates / sound |
| Mechanical gate orchestration + judgment | Regenerate stills, re-cut, assemble, re-render TTS |
| Canvas / findings report + production handoff brief | Silently become the production agent mid-audit |

Production attributes are **rule-derived**. Every finding names a **defect class**
and a **rule gap** (or the rule that should have caught it) — never “flip this
one YAML cell.”

Default posture: **discover, diagnose, recommend**. Implement only if the
operator explicitly says so in this chat; otherwise stop at the handoff block.

**Operator-named defects are calibration, not the audit.** If the operator
says “pyramid beside him” or “ch1 pictures in ch2,” treat that as a worked
instance that proves a class — then **find every sibling** of that class
across the tip without waiting to be told. A pass that only repairs what the
operator already saw is a failed audit.

## Operator loop (why this skill exists)

```
1. Update the audit    ← catalog + this skill + mechanical gates (earned misses)
2. Run it on tip video ← movie/ch0N_master.yaml + out/video tip pins
3. UPDATE THE BUILD SKILL ← the audit's main job: encode findings as GENERAL
                           edits to cut/harvest/assemble skills, rules, gates
4. New video version   ← production agent builds from the improved skills
```

**The audit's primary deliverable is step 3, not the findings list.** A pass
that ends with findings but no skill/rule/gate edits has produced evidence
and no product. Edits must stay **general**: class-level, transferable to any
chapter or script — widen an existing rule before adding one; never encode a
chapter anecdote, a segment-tuned threshold, or an issue-by-issue fix into
the build skill. A lesson that can't be stated generally parks as a finding
until it can.

When the operator scores the tip poorly (e.g. 2/10) or names a ship-killer
class of defect, the pass is **thorough by default** — every tip segment, dense
picture/VO sampling, full class walk. Mechanical FAILs still surface in
Phase 0 first; that is **severity triage**, not a skim. Do not stop at a green
`validate_cut` or a short “blunt” sample and call the audit done.

## Where things live

| Layer | Home | Owns |
|---|---|---|
| **Audit rubric** | **this skill** + [`rules/audit/C*.yaml`](../../rules/audit) | classes 1–29; report discipline |
| Classification rules | [`rules/classification/`](../../rules/classification) | R1–R5 (audit *tests* these) |
| Director / harvest rules | [`rules/director/`](../../rules/director) + [`rules/harvest/`](../../rules/harvest) (statements) + `.cursor/skills/illustrated-audiobook-cut` (judgment) | D1–D17, R-P1–P11 (audit *tests* these) |
| Thresholds | [`config/thresholds.yaml`](../../config/thresholds.yaml) | the numbers gates judge by; `set_by: unrecorded` marks calibration candidates |
| Chapter product | `movie/*_buckets_v1.yaml` | classified script |
| Tip rails | `movie/ch01_master.yaml` `segments[].cut` (+ sibling plates/sound/framing/TTS) | shipped picture / cut / sound |
| Mechanical gates | `scripts/validate_*.py`, `bucket_fidelity_check.py` | deterministic PASS/FAIL |

Do not put R1–R5 or D-taste into this skill. Do not put audit judgment into the
assembler or validators alone.

## Cite contract

Sentence number is authoritative: `S11` or `11`. Resolve with:

```bash
python3 scripts/resolve_cite.py S11
```

Novel-file `src:N` is metadata only. Prefer writing `S{n}` in the report.

## Scope

Default: **full chapter** buckets YAML + **tip** segment rails listed in
`movie/ch0N_master.yaml` (cuts, plates, sound, framing, TTS, master pins).

Operator may narrow (e.g. S1–S37 only, classification-only, drop picture
classes). Confirm scope once if unclear; then lock it for the pass.

Out of scope unless asked: taste-only polish that already passes D6 (`why`
present) with no rule conflict; regenerating stills; re-cutting the animatic.

## Workflow

```
Task:
- [ ] 1. Lock scope (chapter + tip master + video pins)
- [ ] 2. Load docs/audit_classes_catalog.json (source of truth for classes 1–27)
- [ ] 3. Phase 0 — mechanical gates (incl. provenance / harvest-source / auto-why)
- [ ] 4. Phase 1 — **thorough** judgment walk A–F (all tip segments; dense samples)
- [ ] 5. Report: findings + clean gates + **skill review** recs
- [ ] 6. Handoff block for the production agent — do not implement here
- [ ] 7. Commit the trace: `docs/audits/ch0N_<YYYY-MM-DD>.md`
```

**Step 7 is not paperwork.** Until the trace exists, nothing on disk
distinguishes an audited tip from one nobody watched, so
`scripts/chapter_status.py` has to report the chapter unaudited — and an
unaudited tip is an incomplete build. The file records scope, the gate table
(PASS/FAIL/CRASH with the tip path each gate was given), findings by class with
`S{n}` / plate cites, the score, and the rule/skill/gate edits the pass
produced. A trace older than `out/video/ch0N_master.mp4` is reported stale: the
tip moved after the audit, so the audit describes a version that no longer
ships.

Severity triage (block → should-fix → doc-clarify) ranks findings; it does
**not** shrink coverage. On a failed tip, open stills under VO for every
segment — not a handful of “blunt” examples.

### Phase 0 — mechanical gates

Run first. Map failures to catalog classes (usually **15**, **19**, **20**, **21**,
**22**, **23**, **25**, **27**) unless judgment later overrides.

**Gate contract (applies to every invocation):**

- Every gate gets an **explicit tip path** resolved from `movie/ch0N_master.yaml`
  `segments[]` — never rely on a script's default argument.
- Read the artifact path the gate **prints** on PASS. If it names a different
  file than the tip you passed, that is a **FAIL** (gate contract break), not a pass.
- Three outcomes, not two: **PASS / FAIL / CRASH**. A traceback, missing binary,
  or unexpected nonzero is CRASH → record as a class-21 continuity finding.
  Never launder a CRASH into a PASS or a skip.
- Reviewer runs `validate_plates.py` **read-only** (never `--write` in an audit
  chat — `--write` derives tip framing YAML and is production's move).

```bash
python3 scripts/bucket_fidelity_check.py                       # ch01 default
python3 scripts/bucket_fidelity_check.py movie/ch0N_buckets_v1.yaml
python3 scripts/validate_voice_cast.py
python3 scripts/validate_review_consoles.py --master movie/ch0N_master.yaml
# Blunt ship-killer — plate ids collide across chapters; bytes must not:
python3 scripts/validate_plate_provenance.py --master movie/ch0N_master.yaml  # class 27
# For each tip cut in movie/ch0N_master.yaml segments:
python3 scripts/validate_cut.py --cut <tip_cut.yaml>
python3 scripts/validate_sound.py --cut <tip_cut.yaml> --sound <tip_sound.yaml>
python3 scripts/validate_plates.py --plates <tip_plates.yaml>  # READ-ONLY; framing F1–F3 / class 15
python3 scripts/validate_tts_pacing.py --master movie/ch0N_master.yaml  # class 22
# Monoculture — one prompt template / all-medium inventory cuts into a slideshow:
python3 scripts/validate_plate_variety.py --master movie/ch0N_master.yaml  # D16 / class 25
# Scene continuity of the harvest itself — is every image after the anchor a
# MEASURED derivation of it, or an independent text roll that re-invented the room:
python3 scripts/validate_plate_derivation.py --master movie/ch0N_master.yaml  # R-P2/R-P8 / class 26
# Did narrated scenery author any inventory, and is each such plate evidenced:
python3 scripts/validate_scenery_harvest.py --master movie/ch0N_master.yaml  # R-P5 / class 13
# Classification quality (audit owns this — never a build pause):
python3 scripts/blind_judge_check.py --emit --buckets movie/ch0N_buckets_v1.yaml --segments data/ch0N_segments.json
#   → an INDEPENDENT agent (fresh context, buckets YAML unopened) judges the
#     blind sheet by R1–R5 from text alone, writes _blind/blind_out.json, then:
python3 scripts/blind_judge_check.py --score --buckets movie/ch0N_buckets_v1.yaml --segments data/ch0N_segments.json
#   ≥90% agreement required; every disagreement is a finding (rule edit +
#   re-run from the first disagreed S), not a YAML flip.
```

`validate_cut` also FAILs **template whys** (≥50% of shots sharing a normalized
why stem — leading `#N` / `S–S` / quoted VO fragments are stripped first so
unique numbering cannot evade), **scaffold stems** (`bridging still`,
`under "…"`, `place-hold`, `in-scene plate_…`), **rotating stamp families**
(≥50% matching the closed generator set — including the ch04 paste-set
`VO "…" needs` / `claim "…" → show` / `narration spine` / `make "…" visible via`
**and** the remade-tip set `answers the line` / `listener catches` /
`turn lands on` / `pressure of` / `reply beat` / `spoken "…" needs the faces` /
`picture carries` / `establish "…" with` / `hold … while VO says` /
`beat "…" — … stays on screen`),
**place_hold laundering** (≥40% `place_hold+d12_defense`, or identical
`d12_defense` on ≥8 shots, or zero true in-range inventory — stamped defenses
do **not** clear harvest blockers), **hold p50 ≥8s**, **uniform hold**
(≥80% of shots sharing one identical `hold_seconds`), **source-disjoint D12
rate ≥50%** (in-range inventory rotation under foreign VO, not only
out-of-segment), **any image on screen twice** (per segment and across the
master), and tip notes/briefs that
admit bridging / place-locked / inventory starvation. That error on a tip
cut means the segment was authored by a generator; audit the *process*, not
just the shots. **A remade tip that clears named bans by inventing a new
stamp vocabulary / metronome hold is still a FAIL** — encode the new family
into `STAMP_FAMILY` / uniform-hold / D12-any-rate gates; do not treat green
PASS after a vocabulary swap as remediation.

**Advisory lines are findings input, not noise.** `validate_cut` prints:

- `WARN long hold …` + `INFO hold stats` — drag signal (class 25 / D16). A
  segment whose **p50 hold sits at or near the 12s cap was authored to the cap**;
  that is a finding even though D5 technically passes. Same for **uniform
  holds** (nearly every shot at one identical duration under the p50 FAIL).
- **FAIL `image …: on screen N×`** — D16 / class 25. A movie may not use the
  same image twice; identity is delivered bytes, so twin stills under different
  plate ids are one image. Per-segment runs catch repeats inside a segment;
  **always run the master-level invocation** — cross-segment repeats surface
  only there. There is no reuse threshold left to interpret: one repeat is a
  ship blocker, and the remedy is harvest (D11 angles), never a return.
- `WARN D12 signal …` (plate source units disjoint from the spoken span under it)
  — image/scene mismatch candidates (classes 1–6 / D12). Every D12 WARN gets a
  Phase-1 look. A **flood** (≥50% of shots) is now a mechanical FAIL, not only
  advisory — in-range fair-share under foreign VO is the post-place_hold evasion.

Record PASS/FAIL/CRASH per gate. Do not stop the judgment pass because a gate
failed — gates feed findings. A class-27 FAIL is enough alone to score the tip
unshippable.

### Phase 1 — thorough judgment

Walk catalog classes **A–F (1–29)** against tip YAML + stills + cut + cast + sound
for **every tip segment** in the master. No segment left unopened when the tip
is known-bad or the operator asked for a remake-grade pass.

- Sample **densely** on spoken units (`narration` / `dialog`) that have a plate under them.
- **Image/scene mismatch (classes 1–6, 24, 26, 27, 28):** open the still PNG next
  to the spoken text it sits under — every provenance FAIL, every harvest-source
  FAIL, every auto-why shot, every `WARN D12 signal`, every repeated image, and
  every ≥8s hold. The picture must stage or plausibly cohere with what the VO is
  saying; "a plate exists" / "chronological next inventory" is not coverage.
- **Metaphor literalization (class 28):** if VO uses idiom, finance slang, or
  internal sensation (*Moldovan pyramid scheme*, *feels it in his guts*), the
  plate must **not** stage the trope as scenery (stone pyramid beside him). Hold
  established place instead.
- **Auto-cut smell:** majority `why` lines matching chronological / forward-only /
  next inventory → class 16 / D1–D3 failure for the whole segment, not shot polish.
  Same verdict for **template whys** (one stamped pattern with the plate phrase
  pasted in) even when each string is unique — judged cuts produce varied whys.
- **Repeated images (D16 / class 25):** dialogue coverage is no longer an
  exemption — an exchange needs a fresh angle per beat, not returns to a
  coverage set. Any image on screen twice is a ship blocker; report it as a
  harvest shortfall (how many angles the scene is short), not as a cut nit.
- **Starved scenic narration (class 13 / R-P5) — check this before cut nits.**
  Walk the spoken bed and ask of each scenic narration line: is a picture of what
  it describes on screen while it is being said? A run of noes is why a
  gates-green tip scores sub-5. Read the share `validate_scenery_harvest` prints:
  dense prose with ~0% `narration_scenery` in inventory means the pass was never
  done, and the finding is against harvest, not the cut. Then check the evidence
  on the plates that do exist — quoted phrase, three answered stageability tests,
  a committed `harvest_sheet` — and spot-read a sheet: judged lines with real
  answers, or a pattern sweep dressed up? Also audit what was *refused*: a
  `figurative_defense` that hand-waves (*"the market is visible as crowds"*) is a
  class-28 literalization that talked its way past the gate.
- **Picture off the words it quotes (class 29 / R-P11):** for every scenery /
  spectacle plate, does it land while its quoted phrase is spoken? `validate_cut`
  measures the estimate; your job is the listen — a plate inside tolerance can
  still be late for the beat. If the estimate itself is wrong (long sentence,
  heavy accent, high `atempo`), recommend forced alignment rather than a wider
  tolerance.
- **Scene continuity of derived inventory (R-P2/R-P8 / class 26):** the volume of
  unique images D16 requires is only safe if they are derivations of one anchor.
  Open a scene's stills **side by side, anchor first**: same room, same light
  direction, same wardrobe, same prop state? Then check the paperwork behind what
  you saw — every non-anchor plate names a `derived_from` + operator and carries
  the anchor in `reference_images`; the lock card exists and its `invented` list
  is honest about what the text never said. A scene whose second angle was
  re-rolled from the sentence is a process finding even when the two stills
  happen to match: the next one will not. Where the gate's drift numbers and your
  eye disagree, the eye wins and the **thresholds** become the recommendation.
- **Derivation-by-rotation (class 16 / D1–D3):** operators cycled to fill slots
  (`closer/insert/wider/closer…` regardless of beat) is a stamp in camera
  clothing — same verdict as template whys.
- **`ladder_exhausted` declarations:** verify each one. ≥6 operators actually
  tried, every in-range image on screen once, and the long holds carrying granted
  motion. A declaration used to buy holds while harvest sits idle is a finding
  against the build, not a licensed exception.
- **Performance / gaze (D14):** flag any still whose subject eye-lines the lens
  (unless the source stages being addressed) or whose affect contradicts the
  beat's tone — a smirk under grief VO is a D14 break, not taste.
- **Composition spread (D16 / class 25):** open the plates review HTML
  (`render_plates_html.py`) and eyeball the grid for 30 seconds — a wall of
  same-framing mediums is monoculture even if `validate_plate_variety` squeaked
  a PASS. Confirm wides/closes/environment plates actually appear in the cut.
- Spot-check description inventory coverage and `stages_phrase` fidelity.
- Check **scene geography** (class 24/26): interior↔exterior flips and bedroom/suite
  room-family chaos without spoken place change — and whether the drift came from
  an unanchored angle (above) or from the anchor itself being wrong.
- Check **TTS pacing** (22) and **VO seams** (23) at D9 pre_roll junctions and
  high `speed`/`atempo` speakers.
- For each hit: cite → class id → current rule that should have caught it **or**
  proposed rule edit → severity.

Severity:

| Tag | Meaning |
|---|---|
| `block` | Ship blocker (false VO, missing tip plate, desync that breaks assemble) |
| `should-fix` | Class defect; fix via rule + re-run before next ship |
| `doc-clarify` | Procedure underspecified; wording/example fix, no bucket flip required |

## Report format

Prefer a **canvas** (findings table + clean gates + recommended rule-set changes).
Markdown is acceptable if canvas is unavailable.

Per finding row:

1. `S{n}` (and `plate_id` / shot if visual)
2. Class number + name from the catalog
3. Defect (one line)
4. Evidence (short quote or path)
5. Rule gap / proposed edit
6. Severity

End product of the audit pass: a short **recommended rule-set / skill change
list** (R1–R5 / named classes / D-rules / harvest gates / cut skill /
`validate_*`) — **not** a pile of one-off YAML patches. Step 3 of the operator
loop is explicit: findings must say which **build skill** guidance failed
(`.cursor/skills/illustrated-audiobook-cut`, plate harvest scripts, assemble
contracts), not only which shot looked wrong.

Also list **clean gates** (classes with no hits) so the operator sees coverage.

## Anti-slop (reviewer edition)

- No “flip this row in `movie/*_buckets_v1.yaml`” as the deliverable.
- Prefer **edit-to-existing** R/D / named class over inventing a new class.
- Before proposing a new named class: search `rules/` — one record per rule, so
  `rg -l 'phrase' rules/` finds every rule that already touches the case.
- Only propose a new class when no existing rule can absorb the case without
  contradiction, it composes with R1→R5 / D1–D16, and it transfers to any script.
- Expansions are **additive** unless the operator drops something explicitly.
- Placeholder production attributes that contradict explicit source cues are
  process failures (class 19), not taste calls.

## Handoff block (required)

End every audit with a pasteable brief for the **production** agent. Explicitly:
**do not implement in the reviewer chat.**

```markdown
## Production handoff

Scope audited: <chapter / S range / tip cuts>

### Rule surfaces to touch
- …

### Re-classify / re-cut from
- From S{n} forward (leave S1…S{n-1} alone unless global)

### Verify-debated
- python3 scripts/verify_debated_sentence.py S{n} <bucket>
- …

### Skill / rule surfaces updated from findings
- (which R/D/audit-class edits, and whether the cut skill's guidance changed)

### Validators to re-run after implement
- python3 scripts/bucket_fidelity_check.py
- python3 scripts/validate_plate_provenance.py --master …   # class 27 must be clean
- python3 scripts/validate_cut.py --cut …            # WARN lines must shrink, not just PASS
- python3 scripts/validate_sound.py --cut … --sound …
- python3 scripts/validate_plates.py --plates …      # read-only here; --write only when deriving
- python3 scripts/validate_tts_pacing.py --master …
- python3 scripts/validate_voice_cast.py
- python3 scripts/validate_review_consoles.py --master …
- python3 scripts/render_buckets_html.py   # if buckets changed
```

## Anti-patterns (reject)

- Reviewer patching tip YAML “to clear the audit”
- Treating mechanical PASS as full audit (judgment classes skipped)
- Treating `validate_cut` PASS as proof pictures belong to the chapter
  (class 27 / provenance unchecked)
- Inferring chapter ownership from `plate_S{n}_*` alone
- One instance → one new rule without absorbability check
- Keyword lists pretending to be judgment
- Script-specific overrides that would not transfer to another text
- Asking the operator to approve each finding mid-pass when scope was already locked
- Copying masters to `~/Downloads/` (out of scope; production uses `out/video/` only)
