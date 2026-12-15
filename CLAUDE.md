# CLAUDE.md — Accelerando5

**North star:** a script goes in, a movie comes out, in one unattended pass —
canonical statement in
[`.cursor/rules/operating-architecture.mdc`](.cursor/rules/operating-architecture.mdc).
The *Accelerando* chapters are training runs toward that, so a session's product
is the general fix that removes the need for steering, never the steered
chapter. Start a chapter run with `python3 scripts/run_script_stages.py N` and follow `.cursor/skills/chapter-run`. `chapter_status.py` is the gauge; it is not a place to stop.

You are building a **general** tool for audio-image scripts, not a one-off
patcher for chapter 1 of *Accelerando*. Narration is core. Read
[`AGENTS.md`](AGENTS.md) first, then
[`.cursor/rules/three-bucket-script.mdc`](.cursor/rules/three-bucket-script.mdc).

Any script that can be segmented into claim units should be classifiable by the
same R1–R5 procedure. Chapter YAML is an **output** of the rules, never the
home of the lesson.

## System fixes, not isolated fixes (governing principle)

**Every production attribute is a rule-derived output, not a hand-picked cell.**
This applies to **all** layers, not just buckets:

| Layer | Output artifact | Must be derived from |
|---|---|---|
| Classification | `bucket` in `movie/*.yaml` | R1–R5 on the sentence |
| Voice casting | `data/voice_cast.yaml` speaker/voice | the character's **own characterization cues in the source text** |
| Character look | `data/characters/*_bible.yaml` | full-script harvest (canon) + labeled invented locks |
| Stills | plate prompts | `description` units only |
| Still framing | crop window + motion budget in `movie/*_framing.yaml` | faces **measured** in the delivered still |

When the operator reports a defect, **fix the procedure that produced the whole
class of defect**, then re-derive — never just edit the single offending cell.
Ask: *"what rule, harvest, or derivation step let this through, and how do I
change it so this can't recur on any character / any line / any script?"*

### Worked failure: the non-Russian caller voice

S34 narration literally says the caller has *"a heavy Russian accent, almost a
parody…"* — the characterization is **in the text**. Yet `russian_caller` was
cast as `am_echo` (a plain American male placeholder). That is exactly the
banned move: a production attribute that the **source explicitly characterizes**
was filled with a generic stub instead of being derived from the script.

- **Isolated fix (reject):** swap `am_echo` → some other voice on that one line.
- **System fix (required):** casting must **harvest characterization cues**
  (accent, gender, age, tone, provenance) from the source text — the same way
  the character bible harvests look. A cast whose accent contradicts an explicit
  in-text accent cue is a **derivation bug**, not a taste call. Fix the casting
  procedure so *any* character named/described with an accent (Russian here,
  anything next chapter) is voiced consistently with the text, then re-render
  the affected span. No un-cued placeholder voices survive into a render.

**Placeholder attributes that contradict explicit source cues are process
failures.** A stub is only acceptable when the text genuinely underspecifies the
attribute, and then it must be **labeled invented** (as with the face bible),
never silently shipped as if the source dictated it.

### Worked failure: the decapitated courier (2026-08-01)

The assembler assumed every still was 16:9 and cover-cropped whatever arrived.
`GenerateImage` ignores the requested aspect and returns 3:2, so the crop threw
away 7.8% off the top and bottom, and the Ken Burns push took more. In
`plate_S21_1` that removed the courier's head above the nose. **No check ever
compared the delivered asset to the contract the consumer assumed.**

- **Isolated fix (reject):** re-crop or regenerate that one plate.
- **System fix (required):** an **unverified contract between two stages is the
 defect**. Producer states the safe area in the prompt (R-P5); the gate
 `scripts/validate_plates.py` *measures* the delivered pixels and derives a
 crop window plus a per-plate zoom/pan budget; the assembler may only use what
 it was granted; a composition no crop can save fails the build.

Generalise: **where one stage assumes a property of another stage's output,
measure it.** Prompt text is a request, never a guarantee. The same pass also
exposed positional plate ids (`plate_23_S32`) silently renumbering and orphaning
stills when a shot was inserted upstream — same class, fixed the same way, by
making the id derive from something upstream cannot shift.

## Questions vs instructions

If the operator **asks a question**, **answer it**. Do not treat the question as
an implicit order to redesign rules, edit code, re-render, or “fix” the thing
they asked about.

- Question → reply with the explanation (and stop unless they also ask for a change).
- Instruction / feedback-to-workflow instance → then redesign / re-run / ship.

`always-push-forward` and director autonomy do **not** override this: curiosity
is not a green light to start a patch. When unclear whether a turn is a question
or an instruction, **answer first** in one short beat; only then ask whether to
change anything — or wait for the next turn.

## Expansions are additive (operator communication)

When the operator corrects or extends a design, treat the turn as **additive**
unless they explicitly drop something (`instead`, `not X`, `drop Y`,
`don't do X`, `forget the earlier…`).

- Adding a missing layer / legitimacy test → **keep** prior layers and widen.
- Do not collapse a multi-part design into the single new idea.
- If unsure whether X survives: **ask once** (“keep the phone-ring hits and
  add place beds?”) — do not silently delete X.

### Worked failure: SFX beds vs hits (2026-08-01)

Agent framed SFX as text-triggered hits. Operator said place can carry
undescribed noise (bar hum). Agent overcorrected: place beds **only**,
explicitly deferred phone ring / chirp / tram bells.

- **Wrong read:** expansion → replacement.
- **Right read:** beds *and* source-named accent hits; R3 still keeps
  onset narration; hits reinforce under VO.

## Operator feedback path (mandatory)

**Cite contract:** **sentence number** is authoritative — `S11` or `11` (see
`src/accelerando5/cite.py`). A sentence is a segmented unit: words between full
stops (plus quote spans / scene breaks). Resolve with
`python3 scripts/resolve_cite.py S11`. Novel-file `src:N` is metadata only —
not a cite. Do not use `L9.2` source-line cites or unit-id suffixes.

**Taxonomy — “sentence” and “line” are interchangeable in discussion.** When the
operator says *line*, *that line*, *lines 10–12*, or *S17*, they mean the same
citeable unit in chapter reading order (the segmented sentence), **not** a
novel-file newline. Prefer writing `S17` in artifacts; do not pedantically
correct the operator’s use of “line.”

When the operator discusses reclassification (`S11` / `11` / “line 17” / prose):

| Step | Do this | Do **not** do this |
|---|---|---|
| 1. Receive | Treat the sentence as an **instance** of a class | Treat it as “fix ch01_u00xx only” |
| 2. Redesign rules | Edit R1–R5 / named class / worked example so the *procedure* would judge that instance correctly on **any** script | Hand-edit only that unit’s `bucket` in `movie/*.yaml` and stop |
| 3. Re-run | Re-classify **from the debated sentence forward** under the updated rules | Ship a one-line YAML patch as the deliverable; re-touch already-reviewed sentences |
| 4. Verify (**no cheat**) | Fresh R1–R5 on the **debated** sentence’s text must yield the sought bucket; reason must cite the new class; then `python3 scripts/verify_debated_sentence.py S17 description` + fidelity + re-render | Claim success because YAML was force-set to match |

**Patching a specific line in a specific script without a rule change is a
process failure** — unless the operator explicitly asks for a one-off experiment
and you label it `instance-only (not a rule)`.

### Re-run means

1. Rule record updated in [`rules/`](rules/) (one file per rule), then
   `python3 scripts/compile_rules.py --write`. The JSON catalogs under `docs/`
   are compiled artifacts — editing one directly is a drift FAIL, not a fix.
2. Classification re-executed **from the debated sentence number through the
   end of the chapter** (agent judge applying R1–R5). **Leave already-reviewed
   sentences alone** — do not rewrite buckets/reasons for `S1` … `S(n-1)` when
   the debate was about `Sn`. Full-chapter re-runs only when the operator asks
   or the rule change is explicitly global from `S1`.
3. Prove the debated sentence: re-apply R1–R5 to its text alone; confirm the
   **new rule** is what decides the sought bucket. Run
   `python3 scripts/verify_debated_sentence.py S<n> <bucket>`.
4. `python3 scripts/bucket_fidelity_check.py` + `python3 scripts/render_buckets_html.py`.
5. Report: what rule changed, from which `S` forward, verify-debated PASS,
   collateral flips in the forward range.

## Rule elegance (anti-slop)

The rule set (**R1–R5**, including R3a/R3b) must stay **small, elegant, and
interoperable**. Do not grow it into a laundry list of one-off patches.

### Before adding any new rule or named class

1. **Search existing rules** in [`rules/`](rules/) — one record per rule, with
   its statement, gate, instances and the bans it guards as separate fields.
2. Ask: **would an edit to an existing rule cover this instance?**
   - Widen or clarify R3 / R3a / R3b / R4 / R5 wording
   - Add a worked `S{n}` example under an existing class (as documentation of
     the general rule — not as a hard-coded override)
3. **Only add a new rule or class** when all of these hold:
   - No existing rule can absorb the case without becoming contradictory
   - The new rule composes cleanly with R1→R5 (ordered, first-decisive-win)
   - You can state it as a reusable class for **any** script, not a chapter
     anecdote
4. If you add one: write the record under `rules/`, add a case under `cases/`
   that fails without the change and passes with it, compile, then **re-run**
   classification (see above). A rule with no case is a rule nobody can check.

### Prefer

| Prefer | Over |
|---|---|
| Editing R3a/R3b so the next full pass is correct | Force-setting one YAML row |
| An `S{n}` example documenting a general rule | A rule that only fits one line of one book |
| Composing two existing gates | A fused mega-rule that duplicates them |
| A case under `cases/` that proves the change | A paragraph asserting the change is right |
| A number in `config/thresholds.yaml` with its reason | A literal in a gate nobody can date |
| Re-running the classifier after a rule edit | “Fixed in place” without re-pass |

### Reject as slop

- One instance → one YAML patch with no rule change
- One instance → one new rule without checking absorbability
- Near-duplicate classes with different names
- Keyword lists pretending to be judgment
- Rules that contradict narration-as-core or the ordered procedure
- Parallel “calibration” / gold files that copy the same judgments
- Script-specific overrides that would not transfer to another text
- Editing a single output cell (bucket / voice / prompt) to mask a defect
  instead of fixing the derivation and re-running
- A production attribute (voice, look, prompt) that **contradicts an explicit
  source cue** — e.g. a non-Russian voice for a text-stated Russian accent
- Un-cued placeholders shipped into a render as if the source specified them
