# Architecture — skills, scripts, and the rules between them

**What this is for:** a script goes in, a movie comes out, in one unattended pass
(canonical statement:
[`.cursor/rules/operating-architecture.mdc`](../.cursor/rules/operating-architecture.mdc)).
Every structure below exists to make that pass survivable without a human in it,
and the *Accelerando* chapters are training runs that find the places it is not
yet. Read the architecture with that test in hand: a piece earns its place by
removing a reason someone would have to intervene.

How the pieces relate, for anyone (agent or operator) trying to work out where a
change belongs. The short version: **skills are read by an agent, scripts are run
by an agent, and neither contains the other's job.** Skills hold judgment that
cannot be computed; scripts hold mechanics and measurement that should not be
re-decided per chapter; the rule registry holds the normative statements that
both cite; and [`config/rail.yaml`](../config/rail.yaml) holds the order they run
in, evaluated against a chapter by `scripts/chapter_status.py`.

Every rule is one record under [`rules/`](../rules) — R1–R5, D1–D17, harvest
R-P1–P11, audit classes 1–29 — with its statement, rationale, gate, required
evidence, worked instances and the bans it guards as separate fields. The JSON
catalogs under `docs/` are **compiled** from those records by
`scripts/compile_rules.py`, which fails if one was hand-edited. Numbers a gate
judges by live in [`config/thresholds.yaml`](../config/thresholds.yaml) with what
each guards and where it came from, and `cases/<rule>/<case>/` holds executable
examples run by `pytest tests/` without any media. The pipeline order is
[`config/rail.yaml`](../config/rail.yaml) (the reasoning behind each stage stays
in [`AGENTS.md`](../AGENTS.md)); the roles and the north star are
[`.cursor/rules/operating-architecture.mdc`](../.cursor/rules/operating-architecture.mdc).

## 0. The entry point

```bash
python3 scripts/chapter_status.py 4   # what a one-shot run of ch04 still owes
```

Nothing else should be the first move on a chapter. It evaluates the rail against
the artifacts on disk and prints each stage's state, the D16 inventory
arithmetic measured off the **pinned** cut, the distance to a completed one-shot
pass, and the next command with its gate and rules. Two design rules follow:

- **A brief is a bug.** Anything an agent would otherwise have to be told
  (which stages are done, what the cut owes, which command is next) belongs in
  `rail.yaml` or this script. A prompt fixes one run; the rail fixes every run.
- **Measure the pinned artifact, never the glob.** Superseded cuts and timelines
  stay on disk beside the pinned ones, so a glob-derived figure is fiction — ch03
  read as 174 minutes at 10.9s average holds when the master actually pins 58
  minutes at 3.6s. Same class as the framing gate measuring delivered pixels.

## 1. Who owns what

```mermaid
flowchart TB
  operator["Operator - scores the movie, cites S numbers"]

  subgraph judgment [Judgment surfaces - prose, no code]
    cutSkill["illustrated-audiobook-cut/SKILL.md<br/>how to harvest, derive, cut, time"]
    auditSkill["production-audit/SKILL.md<br/>what to check, how to report"]
    catalogs["rules/ - one record per rule<br/>R1-R5, D1-D17, R-P1-P11, classes 1-29<br/>compiled to docs/*_catalog.json for the consoles"]
    limits["config/thresholds.yaml - every number a gate judges by<br/>with what it guards and where it came from"]
    cases["cases/ + tests/ - executable examples<br/>no novel, no API key, no media"]
    agentsMd["AGENTS.md - the rail, in order"]
  end

  subgraph agent [Agent session - the only thing that judges]
    buildRole["BUILD role"]
    auditRole["AUDIT role"]
  end

  subgraph judged [Judgment artifacts - agent-authored, committed as evidence]
    sheets["data/scenery_batches_ch0N/_judge_sheets + judged.yaml<br/>data/classify_batches_ch0N/_judge_sheets"]
    locks["movie/ch0N_scene_locks.yaml"]
    plan["movie/ch0N_derivation_plan.yaml"]
    cuts["movie/*_cut.yaml + *_sound.yaml"]
  end

  subgraph code [scripts/ - mechanics and measurement, no taste]
    contracts["CONTRACT MODULES<br/>framing.py derivation.py scenery.py cut_timing.py pacing.py"]
    writers["WRITERS<br/>build_plates.py segment_chapter.py harvest_*.py render_*_tts.py assemble_*.py"]
    gates["GATES<br/>validate_cut.py validate_plates.py validate_plate_derivation.py<br/>validate_scenery_harvest.py validate_plate_variety.py validate_plate_provenance.py"]
  end

  products["movie/ch0N_plates.yaml, out/ch0N/stills/, movie/ch0N_master.yaml, out/video/"]

  operator --> agentsMd
  agentsMd --> buildRole
  cutSkill --> buildRole
  auditSkill --> auditRole
  catalogs --> buildRole
  catalogs --> auditRole
  catalogs -->|"compile_rules.py"| gates
  limits --> gates
  cases -->|"prove a rule change"| catalogs

  buildRole --> judged
  judged --> writers
  writers --> products
  contracts --> writers
  contracts --> gates
  products --> gates
  gates -->|"PASS / FAIL with a reason"| buildRole
  products --> operator
  auditRole -->|"findings become GENERAL edits"| judgment
  auditRole --> gates
```

The arrow that matters most is the last one: the audit's product is edits to the
skills, rules and gates — not patches to the chapter it audited.

## 2. The writer / contract / gate triad

Every stage whose output another stage consumes has a **shared contract module**,
so the producer and the checker cannot drift apart. This is the pattern to
recognise when reading `scripts/`:

| Contract module | Writer that uses it | Gate that measures it | What it stops drifting |
|---|---|---|---|
| `framing.py` | `build_plates.py` (safe-area brief in prompts), `assemble_segment_animatic.py` (crop + Ken Burns) | `validate_plates.py` | The crop the assembler applies vs the composition the prompt asked for — the decapitated courier |
| `derivation.py` | `build_plates.py --derive` | `validate_plate_derivation.py`; shot size in `validate_plate_variety.py` | Which camera moves exist, and whether delivered pixels still match the scene anchor |
| `scenery.py` | `build_plates.py --scenery` | `validate_scenery_harvest.py`; marking check in `validate_cut.py` | What makes a narration line legitimately stageable, and the evidence required |
| `cut_timing.py` | `assemble_segment_animatic.py`, cut authors | `validate_cut.py` | Where every shot sits on the measured VO bed, including phrase-accurate landing |
| `pacing.py` | `render_venice_tts.py`, `render_local_tts.py` | `validate_tts_pacing.py` | Speech rate and breath pads, so bed timing cannot shift under a finished cut |

Read one triad end to end:

```mermaid
flowchart LR
  skill["SKILL.md<br/>'derive angles off the anchor,<br/>choose the operator per beat'"]
  contract["scripts/derivation.py<br/>OPERATORS, prompt scaffold,<br/>drift metrics"]
  writer["build_plates.py --derive<br/>writes ids, prompts, refs"]
  gate["validate_plate_derivation.py<br/>measures delivered pixels"]
  plan["derivation_plan.yaml<br/>WHICH operator, WHY - the judgment"]

  skill -->|"agent reads"| plan
  plan --> writer
  contract --> writer
  contract --> gate
  writer --> gate
  gate -->|"drifted: regenerate from anchor"| plan
```

The skill argues, the plan decides, the module defines, the writer records, the
gate measures.

## 3. The rail, with its gate at each step

```mermaid
flowchart TB
  s1["1. segment_chapter.py<br/>→ data/ch0N_segments.json"]
  s2["2. CLASSIFY - agent judgment on batch sheets<br/>→ movie/ch0N_buckets_v1.yaml"]
  g2["bucket_fidelity_check.py<br/>blind_judge_check.py (audit)"]
  s3["3. harvest_character_bible.py + refs/"]
  s4["4. harvest_voice_cast.py → data/voice_cast.yaml"]
  g4["validate_voice_cast.py"]
  s5a["5a. SCENE LOCKS - agent writes one card per scene"]
  s5b["5b. HARVEST: description units (R-P1)<br/>+ judged narration scenery (R-P5)"]
  g5b["validate_scenery_harvest.py"]
  s5c["5c. ANCHOR still per scene, then --derive the ladder"]
  g5c["validate_plates.py --write<br/>validate_plate_derivation.py<br/>validate_plate_variety.py<br/>validate_plate_provenance.py"]
  s6["6. render_local_tts.py / render_venice_tts.py<br/>→ measured clip durations"]
  g6["validate_tts_pacing.py"]
  s7["7. CUT - agent authors shot by shot<br/>+ sound map"]
  g7["validate_cut.py - uniqueness D16, holds D5,<br/>whys D6, phrase timing R-P11<br/>validate_sound.py"]
  s8["8. assemble_master.py → out/video/ch0N_master.mp4"]
  s9["9. AUDIT the tip in this run, then the gauge continues"]

  s1 --> s2 --> g2 --> s3 --> s4 --> g4 --> s5a --> s5b --> g5b --> s5c --> g5c --> s6 --> g6 --> s7 --> g7 --> s8 --> s9
  s9 -->|"general edits to SKILL.md / catalogs / gates"| s2
```

## Where does my change belong?

- **If it can be stated as a rule** → a record under `rules/`, widening an
  existing one before adding one, plus a case under `cases/` that fails without
  the change. Then `compile_rules.py --write`; never touch a compiled catalog.
- **If it is a number** → `config/thresholds.yaml`, recording what it guards and
  what observation set it. A limit whose provenance is `unrecorded` is a
  calibration candidate, not a fact to defend.
- **If it needs taste** → the relevant `SKILL.md`, as judgment guidance that
  transfers to any script, never as a chapter anecdote.
- **If it can be measured** → a gate, paired with the contract module the writer
  already uses.
- A lesson that fits none of these is not yet general enough to encode; park it
  as a finding rather than hard-coding an instance.

Two standing constraints that follow from this shape:

- **Judgment is not generatable.** Where a stage demands per-item judgment
  (classification, scenery harvest, operator choice, the cut), a generator
  producing judgment-shaped output is a violation even when every gate is green.
  The committed judge sheets exist to make that auditable.
- **A new chapter never gets a new script.** Stages take `--chapter` / `--plates`
  / `--buckets` arguments; the per-chapter copies in `scripts/_archive/` (for
  example `author_ch02_directed_cut_v4.py`) are what that rule exists to prevent.
