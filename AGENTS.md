## North Star

Turn any script into an illustrated audiobook in one unattended pass. Later, script to movie.

## How Atlas uses these files

Atlas is Fraser's go-to-market assistant (positioning, audience, channels, launch, distribution, pricing, growth), not product engineering.

- Before any task, Atlas reads the North Star above and [STRATEGY.md](STRATEGY.md).
- After work, Atlas adds a dated entry to the top of [LOG.md](LOG.md). Decisions go there too, tagged `Decision:`.
- If STRATEGY.md conflicts with the North Star, STRATEGY.md wins and Atlas flags the conflict to Fraser.

Repo guidance files: `AGENTS.md` (this file), `STRATEGY.md`, `LOG.md`.

---

# AGENTS.md — Accelerando5

**Purpose: a script goes in, a movie comes out, in one pass.** That is the
product — an unattended run from source text to an audited illustrated
audiobook, no operator in the loop. The *Accelerando* chapters are **training
runs toward that**, not the deliverable: each one exists to find the place the
stack still needs a human, and to close it with a general rule, gate, or skill
edit. A chapter that only came out well because someone steered it mid-run
scores zero against the real target.

So the artifacts follow from that: chapter YAML is an output of the rules, never
where a lesson lives; operator review is **asynchronous** feedback that
re-enters as a rule edit, never a checkpoint the run waits on; and every
iteration's product is a smaller distance to one-shot on the *next* script.
Accelerando4 is left alone.

**Start here (agent, any chapter task):** follow
[`.cursor/skills/chapter-run/SKILL.md`](.cursor/skills/chapter-run/SKILL.md).
`chapter_status.py` is the gauge. `run_script_stages.py` is the loop. Do not
return after a stage finishes.

```bash
python3 scripts/run_script_stages.py 4
python3 scripts/run_script_stages.py --work snowmoon1 1
```

A script that is not Accelerando is a **workbook**. It runs this same rail.
Its artifacts live under `works/<id>/` with the same relative layout
(`data/ch{NN}_…`, `movie/ch{NN}_…`); Accelerando stays at the repo root.
`{WORK}` on a rail command expands to `--work <id>` there and to nothing here.

The gauge, when you need to read it rather than run it:

```bash
python3 scripts/chapter_status.py --work snowmoon1 1
```

It reads the artifacts on disk against [`config/rail.yaml`](config/rail.yaml) —
the executable rail — and prints every stage's state, the D16 inventory
arithmetic measured off the **pinned** cut, and the next command with its gate
and rules. **A chapter task needs no hand-written brief.** If an agent had to be
told which stages are done, how many images the cut owes, or which command comes
next, that is a defect in `chapter_status.py` or `config/rail.yaml`, and the fix
belongs there — a longer prompt buys one run, a fixed rail buys every run. Every
sentence of steering a run needed is a bug against the one-shot target.

**Start here (operator):**

1. [`.cursor/rules/operating-architecture.mdc`](.cursor/rules/operating-architecture.mdc) — build vs audit roles (always-on)
2. [`CLAUDE.md`](CLAUDE.md) — agent discipline (rule elegance / anti-slop)
2b. [`docs/architecture.md`](docs/architecture.md) — how skills, contract modules, writers and gates relate; where a change belongs
2c. [`rules/`](rules/) — the rule registry: one record per rule, every other rule surface compiled or written from it
3. [`docs/classification-rules.md`](docs/classification-rules.md) — procedure + named classes + `S{n}` examples
4. [`docs/ch01_buckets_color.html`](docs/ch01_buckets_color.html) — review UI (cite `S11`)
5. [`movie/ch01_buckets_v1.yaml`](movie/ch01_buckets_v1.yaml) — chapter product (classified script)
6. [`.cursor/rules/three-bucket-script.mdc`](.cursor/rules/three-bucket-script.mdc) — agent canonical (always-on)

```mermaid
flowchart LR
  subgraph operatorFacing [Operator-facing]
    agents["AGENTS.md"]
    guide["docs/classification-rules.md"]
    html["docs/ch01_buckets_color.html"]
  end
  subgraph agentFacing [Agent-facing canonical]
    rule[".cursor/rules/three-bucket-script.mdc"]
  end
  subgraph product [Chapter product]
    yaml["movie/ch01_buckets_v1.yaml"]
  end
  agents --> guide
  agents --> html
  guide --> rule
  rule --> yaml
  yaml --> html
```

## Buckets

| Bucket | Audio? | Role |
|---|---|---|
| `dialog` | yes | Character speaking |
| `narration` | yes | Narrator VO — **core** to the audio-image book |
| `description` | never | Picture-only / non-spoken texture |

## Train with sentence cites (rules → re-run, not line patches)

**Cite contract (sentence number is authoritative):**

| Form | Meaning |
|---|---|
| `S11` or `11` | 11th sentence/unit in chapter reading order |
| `src:9` | Novel file line — **metadata only**, not a cite |

A sentence = segmented unit (words between full stops; quote spans; scene
breaks). In discussion, **“sentence” and “line” are interchangeable** for that
unit; novel-file `src:N` is metadata only. Resolve: `python3 scripts/resolve_cite.py S11`.
After a rule change, prove the debated unit:
`python3 scripts/verify_debated_sentence.py S17 description`.

1. You cite an instance: `S5 → description — orphan here + not critical`
2. Agent **redesigns the rules** (prefer edit to R1–R5; see [`CLAUDE.md`](CLAUDE.md))
3. Agent **re-runs** classification **from that sentence forward** (leave
   already-reviewed earlier sentences alone)
4. Verify the sentence cite landed correctly + fidelity PASS + re-render console

Do **not** treat “flip this one row in `movie/ch01_buckets_v1.yaml`” as the fix.
That does not improve the tool for the next script.

## Chapter product vs movie scene

`movie/ch01_buckets_v1.yaml` is the **classified script** (what is spoken vs
picture-only). Scene stills are a **sibling package**, not fields inside the
script YAML.

### Description-only stills (first slice: S1–S37)

| Rule | Detail |
|---|---|
| Prompt source | `bucket: description` units only |
| Character identity | Harvest full script → [`data/characters/manfred_bible.yaml`](data/characters/manfred_bible.yaml); A5 refs in [`refs/manfred/`](refs/manfred/) |
| Generator | Cursor **GenerateImage** only — no OpenAI / xAI / Magnific / Venice / gpt-image-2 |
| A4 | Do **not** reuse Accelerando4 refs, prompts, or stills |

```bash
python3 scripts/harvest_character_bible.py
python3 scripts/build_description_plates.py --from 1 --to 37
# Agent: GenerateImage per plate (16:9 + reference_image_paths), then:
python3 scripts/copy_generated_asset.py <asset.png> out/ch01_units_1-37/stills/<plate>.png
python3 scripts/validate_plates.py --overlay   # framing gate (F1–F3)
python3 scripts/render_plates_html.py
```

**Framing gate.** `GenerateImage` returns 3:2 whatever aspect you ask for, and
the assembler crops to 16:9 — so a plate composed to the edge loses its
subject's head. `scripts/validate_plates.py` measures faces in the delivered
still ([YuNet](models/), vendored) and derives the crop window plus the zoom/pan
budget the plate can afford → `movie/ch01_units_1-37_framing.yaml`. The
assembler may only use what it was granted; a plate no crop can save fails the
build and is regenerated. Contract lives in [`scripts/framing.py`](scripts/framing.py);
`--overlay` writes previews to `out/ch01_units_1-37/framing/`.

Plate ids (`plate_S21_1`) key on the **unit** and the shot's rank within it, so
inserting a shot upstream cannot renumber and orphan later stills.

Review: [`docs/ch01_units_1-37_stills.html`](docs/ch01_units_1-37_stills.html),
[`docs/manfred_bible.html`](docs/manfred_bible.html). Plates package:
[`movie/ch01_units_1-37_plates.yaml`](movie/ch01_units_1-37_plates.yaml).

### New chapter bootstrap (ch03+) — the rail, in order

**The executable rail is [`config/rail.yaml`](config/rail.yaml)** — stage order,
artifacts, commands, gates, and which stages are judgment rather than
generation. `python3 scripts/run_script_stages.py N` walks it;
`python3 scripts/chapter_status.py N` is the gauge it reads. What
follows is the *reasoning* behind those stages: the failures that put each one
on the rail. Change the order or a command in `rail.yaml`; change the why here.

Everything below the cut layer for a new chapter. **Parameterize, never fork:**
a `*_ch0N_*.py` copy of an existing stage script is the banned move that made
ch02's regex classifier (and its medium-monoculture plate builder). Extend the
existing script with `--chapter` / `--buckets` args instead.

1. **Segment** — `python3 scripts/segment_chapter.py --chapter N` →
   `data/ch0N_segments.json`. Title abbreviations must not split (S147 class).
2. **Classify — agent judgment only.** R1–R5 applied by an agent judge over
   batch sheets (`data/classify_batches_ch0N/_judge_sheets/` — commit them,
   they are the provenance that the buckets were judged, not generated).
   Every unit's `reason` cites the deciding rule. **No keyword/regex
   classifier, ever** — that was ch02's original 2/10. Gate:
   `python3 scripts/bucket_fidelity_check.py movie/ch0N_buckets_v1.yaml`
   (includes degenerate-classification caps: needs_review ≤10%, R5-default
   narration share ≤20%, no dangling-quote descriptions). **No pauses, no
   build-side rejudging** — the build runs straight through to the tip
   master. Verification is the audit's job (blind-judge sampling lives in
   the production-audit skill); operator cites and audit findings re-enter
   as rule/skill edits + re-run. The compounding target: a build skill
   good enough to one-shot a chapter.
3. **Character bibles + refs** — for every recurring character in the chapter:
   harvest look cues from the full script, label invented locks
   (`agent_invented: true`), keep `refs/<name>/canonical.*` on every
   GenerateImage call. `harvest_character_bible.py` is Manfred-hardcoded —
   generalize it (`--character`) before ch03 use; do not skip bibles for
   non-protagonist recurring cast (Annette etc.).
4. **Voice cast** — `harvest_voice_cast.py` for the cues, then judge one
   `say_role` per speaker (`narrator`, `adult_female`, `adult_male`,
   `teen_male`, `child_female`, `child_male`, `machine`, `rough`, `shout`)
   and `python3 scripts/assign_say_voices.py --cast data/voice_cast.yaml --write`.
   The voice comes from [`config/say_voices.yaml`](config/say_voices.yaml)
   (P12). A compact or eloquence voice on a human speaker fails
   `validate_voice_cast.py`. Cue acknowledgments are still required.
5. **Plates** — description units **plus judged narration scenery**
   (R-P1…R-P13), composition classes per scene (D16: ≥3 sizes, prompts state
   size, no lens gaze, affect per beat, D17 no figurative staging). Stills under
   `out/ch0N/stills/` only.
   **A screen the published page draws is the still (P13).** A device card, a
   chart, or a figure between the paragraphs that address it is rendered from
   that markup (`harvest_source_figures.py`) and cut in once. A generated
   photograph of someone looking at the device does not stand in for it.
   **Narration is picture material (R-P5).** Classification asks what is spoken,
   not what is visible, so most scenic prose lands in `narration`; harvesting
   description alone builds inventory from leftovers and the movie looks starved
   beside its own words (ch02 tip, operator 2026-08-06). Read the spoken bed a
   second time, per line, on committed sheets:
   `build_plates.py --chapter N --emit-scenery-sheets` → an agent answers three
   tests per harvested line (photographable / literal / scene_member) →
   `build_plates.py --chapter N --scenery data/scenery_batches_ch0N/judged.yaml
   --plates … --locks …` → `validate_scenery_harvest.py`. Quoted
   `stages_phrase` only, sheets committed, watchlist hits answered with a written
   `figurative_defense`, no protagonist face on an unpeopled place. Those plates
   are then cut **onto the words they quote** (R-P11 — `validate_cut` measures it).
   `build_plates.py --default-identity <protagonist>` (Halo: `amber`) — never
   silently default to another chapter's face.
   **Scene locks → anchor → derivations (R-P2/R-P8).** Write
   `movie/ch0N_scene_locks.yaml` first: one card per scene (place, layout,
   light, time, cast, props with state, palette, `invented[]` for everything the
   text leaves out). The scene's first plate is its **anchor** — the only
   text-to-image roll. Every further image is **derived** from that anchor,
   never re-rolled from the sentence: plan which operator serves which beat,
   then `build_plates.py --derive --plan movie/ch0N_derivation_plan.yaml
   --plates … --locks …` and GenerateImage with the anchor as first reference.
   Then `validate_plates.py --plates … --write` (framing),
   `validate_plate_derivation.py` (anchor + operator + measured drift),
   `validate_plate_provenance.py` (path+bytes **and** named-character refs) +
   `validate_plate_variety.py`.
6. **TTS** — **free first version:** `python3 scripts/render_local_tts.py`
   (macOS `say` → mp3; uses `say_voice` / `say_rate` in
   [`data/voice_cast.yaml`](data/voice_cast.yaml); no `VENICE_API_KEY`).
   Venice (`render_venice_tts.py`) remains optional for later quality passes.
   Compound stretch still capped; `validate_tts_pacing.py`. Free TTS replaces
   Venice voice only — directed cut, D8 accent hits, provenance, and character
   refs still ship (ch04 audit: free-TTS tip is not a cut holiday).
7. **Cut → master** — per the cut skill; `movie/ch0N_master.yaml` pins;
   full gate suite green. Do not pin cuts whose notes say `place-locked` /
   `place-hold`, or that stamp `place_hold+d12_defense` across thin inventory.
8. **Audit the tip (part of the build's definition of done)** — a fresh
   session in the audit role runs `.cursor/skills/production-audit` on the
   master, unprompted. Findings become general skill/rule/gate edits. Only
   an audited tip is operator-ready; step 7 alone is an incomplete build.

### Tip chapter masters (fresh rails)

**Canonical tip** is the `*_fresh_*` segment set pinned by the chapter master —
not the older `ch01_units_1-37` / `38-117` lineage (those are archived /
non-tip).

| Chapter | Master | Tip mp4 |
|---|---|---|
| ch01 | [`movie/ch01_master.yaml`](movie/ch01_master.yaml) | [`out/video/ch01_master.mp4`](out/video/ch01_master.mp4) |
| ch02 | [`movie/ch02_master.yaml`](movie/ch02_master.yaml) | [`out/video/ch02_master.mp4`](out/video/ch02_master.mp4) |
| ch03 | [`movie/ch03_master.yaml`](movie/ch03_master.yaml) | [`out/video/ch03_master.mp4`](out/video/ch03_master.mp4) |
| ch04 | [`movie/ch04_master.yaml`](movie/ch04_master.yaml) | [`out/video/ch04_master.mp4`](out/video/ch04_master.mp4) |

Illustrated audiobook: description plates + Venice Kokoro VO (`tts-kokoro`) for
`narration`/`dialog` only. **Edit is directed, not scheduled** — see skill
[`.cursor/skills/illustrated-audiobook-cut`](.cursor/skills/illustrated-audiobook-cut/SKILL.md).

```bash
set -a && source .env && set +a   # VENICE_API_KEY
# Validate tip (master recursion walks every segment cut):
python3 scripts/validate_cut.py --cut movie/ch01_master.yaml
python3 scripts/validate_sound.py --cut movie/ch01_fresh_s001-084_cut.yaml
python3 scripts/assemble_master.py
# → out/video/ch01_master.mp4 (+ versioned path from master YAML)
```

**Deliverable:** `out/video/` only — do not copy to `~/Downloads/` unless asked.

Voice cast is **derived**, not hand-picked — accent/voice-quality cues in the
source are casting constraints (see CLAUDE.md system-fix principle):

```bash
python3 scripts/harvest_voice_cast.py --buckets movie/ch01_buckets_v1.yaml
python3 scripts/harvest_voice_cast.py --buckets movie/ch02_buckets_v1.yaml \
  --out data/voice_cast_cues_ch02.yaml
python3 scripts/validate_voice_cast.py
python3 scripts/validate_voice_cast.py --cues data/voice_cast_cues_ch02.yaml
```

Cast: [`data/voice_cast.yaml`](data/voice_cast.yaml). Director rules sticky
**D1–D16** in cut consoles (`python3 scripts/render_cut_html.py`).

Plate harvest: every stageable `description` unit gets ≥1 inventory shot
(R-P1…R-P4), **and** narrated scenery is harvested by judgment on committed
sheets (R-P5) — description-only harvest is the floor, not the inventory. The
**cut selects** from inventory — unused plates are fine.

**No image twice (D16).** A movie may not put the same image on screen more than
once — not in the same segment, not as a dialogue return, not as a later
re-establish; byte-identical stills under different plate ids count as one
image. So harvest must supply **one usable in-range still per shot**
(≈ `spoken_seconds / 4s`, plus headroom for framing FAILs) before a segment is
cut; a bed the harvest cannot cover uniquely is a harvest blocker, never a
return or a longer hold. Cross-segment repeats only surface at master level:

```bash
python3 scripts/validate_cut.py --cut movie/ch0N_master.yaml
```

That volume of images is only coherent because it is **derived**: one scene lock
card, one anchor still, then camera operators off that anchor
([`scripts/derivation.py`](scripts/derivation.py)) with the delivered pixels
measured back against it. Independent text rolls of the same sentence re-invent
the room, worst where the prose says least (audit class 26):

```bash
python3 scripts/validate_plate_derivation.py --master movie/ch0N_master.yaml
```

A scene that truly runs out of legitimate angles declares `ladder_exhausted` in
its cut (≥6 operators tried, every in-range image already on screen once) — that
buys longer holds, never a repeated image.

Legacy `movie/ch01_units_*` / `docs/ch01_units_*_cut*.html` packages are
**non-tip** (see `movie/_archive/` when present).

## Checks / console

```bash
python3 -m pytest tests/                     # rules + contracts + cases (no media)
python3 scripts/compile_rules.py             # docs/*_catalog.json match rules/
python3 scripts/validate_thresholds.py       # one home per number a gate judges by
python3 scripts/bucket_fidelity_check.py
python3 scripts/validate_tts_pacing.py --master movie/ch0N_master.yaml  # class 22
python3 scripts/validate_plate_variety.py --master movie/ch0N_master.yaml  # monoculture / class 25
python3 scripts/validate_plate_derivation.py --master movie/ch0N_master.yaml  # anchored angles / class 26
python3 scripts/validate_scenery_harvest.py --master movie/ch0N_master.yaml  # judged narration harvest / class 13
# validate_plates.py is READ-ONLY by default; --write derives framing (production only)
python3 scripts/render_buckets_html.py
python3 -m http.server 8765 --directory docs
# open http://127.0.0.1:8765/ch01_buckets_color.html
# stills review (needs repo-root server so ../out images resolve):
python3 -m http.server 8765
# open http://127.0.0.1:8765/docs/ch01_units_1-37_stills.html
```

## Rule registry (one record per rule)

Every rule — classification **R1–R5**, director **D1–D17**, harvest **R-P1–P11**,
audit **classes 1–29** — is one file under [`rules/`](rules/), with its statement,
rationale, gate, required evidence, worked instances and the bans it guards as
separate fields. The console catalogs are **compiled** from those records:

```bash
python3 scripts/compile_rules.py            # FAIL if a catalog was hand-edited
python3 scripts/compile_rules.py --write    # after editing a record
python3 scripts/render_cut_html.py          # cut console sticky column
```

Numbers a gate judges by live in [`config/thresholds.yaml`](config/thresholds.yaml),
each recording what it guards and where the value came from; gates read them
through `scripts/thresholds.py` so two gates cannot disagree about one limit.
`cases/<rule>/<case>/` holds the executable examples, run by `python3 -m pytest
tests/` with no novel text, no API key and no rendered media. **A rule change is
a record edit plus a case that fails before it and passes after** — never a
hand-edit of a compiled catalog.

## Production audit (separate reviewer agent)

Open a **different** agent for chapter / production audits — do not mix with
classify or cut sessions. Skill:
[`.cursor/skills/production-audit/SKILL.md`](.cursor/skills/production-audit/SKILL.md).
Rubric (classes 1–29, incl. starved scenic narration / picture-off-its-words /
metaphor-literalization / foreign-chapter stills / TTS pacing / VO seams /
geography / repeated images):
[`docs/audit_classes_catalog.json`](docs/audit_classes_catalog.json).

Loop: update audit → run on tip master/video → review build skills from
findings → production ships a new tip version. Plate ids collide across
chapters (`plate_S10_1` in ch01 and ch02); tip must pass:

```bash
python3 scripts/validate_plate_provenance.py --master movie/ch0N_master.yaml
```

That agent diagnoses with `S{n}` / plate cites and recommends **rule-set**
changes; it does not patch tip YAML, regenerate stills, or assemble. Hand the
rule-rec list back to a production agent to implement (re-classify / re-cut /
validate).
