# Classification rules (operator guide)

Operator-facing guide to the classification rules. The **normative statement** of
each rule lives in one record under [`../rules/classification/`](../rules/classification/);
this page carries the procedure, the worked `S{n}` examples and the reasoning a
reader needs. When you train with sentence cites (`S5`, `S11`), edit the record
and add a case — then update the examples here.

## Form

This is an **audio-image book**. **Narration is core.** Description is what we
leave to the picture (or drop as non-critical texture). Dialog is character speech.

| Bucket | Audio? | Role |
|---|---|---|
| `dialog` | yes | Character speaking |
| `narration` | yes | Narrator VO — primary carrier |
| `description` | never | Visual-only / non-spoken texture |

## Decision procedure (numbered — cite as R1…R5)

Same list powers the sticky right column in the review console
([`ch01_buckets_color.html`](ch01_buckets_color.html) / [`rules_catalog.json`](rules_catalog.json)).

| # | Title | Result |
|---|---|---|
| **R1** | Quoted in-world speech | `dialog` |
| **R2** | Scene break `* * *` | `description` |
| **R3** | Picture-cannot-carry — *cinematic job*, not exact phrasing; ambient HUD / stageable crowd → `description` (`visual_interpretation`) | narration candidate / `description` |
| **R3a** | Critical to reader context? (plot/causation/character/thesis/foreshadow/**world how-it-works**) If no | `description` (`not_critical_to_reader_context`) — do **not** silence world-primary (`S53`) |
| **R3b** | Orphan deixis / visual impression | `description` (`orphan_deixis_visual_impression`); after scene breaks, establish place in audio before dialog |
| **R4** | Mixed sentence | split at claim boundary (targeted tip splits OK); no majority vote; do not park mixes as R5 |
| **R5** | Tie → narration | `narration` + `needs_review` (reason citing R5 requires the flag) |

## Named classes

### `visual_interpretation` (R3)

Ambient HUD surface, competing chrome, stageable crowd/local-color — the
director **interprets into visuals**. Do **not** force `narration` because a
still cannot print the exact words (*filtered press releases*, *magnetic field
of tolerance*). That exact-phrase bar is **banned as extreme**.

**Caption ≠ claim:** prose that only names or metaphors what the picture already
stages (UI label for chrome, performance-readable affect, sensory/tech contrast
identical to muted-HUD vs physical scene) → **`description`**, not a separate
non-visual claim. Instance: `S17`.

**Still-only carrier (this version):** visuals are stills — no diegetic SFX, no
motion-as-sound. Auditory / onset events a still cannot assert (*the box rings*,
*grunt or whimper around the gag*, *he swears*) → **`narration`**. Instances:
`S31`, `S619`.

**Performance already carries it:** if adjacent dialog already enacts accent /
translationese / slur / timbre / alarm, do not narrate a gloss that only
*describes the voice* → **`description`**. Instances: `S34` (accent; S35
enacts), `S67` (*sounds as alarmed as… over VoiP*; S66/S68 enact).

**Dialog attribution crumb:** bare *says/asks + adverb*, bemused head-shake,
evaluative shared look beside dialog → **`description`** (caption≠claim /
performance-already-carries), never VO. Instances: `S587` (*she asks
plaintively* — peers `S212` / `S370` / `S526`), `S368`, `S481`.

**Honorific abbreviation fragment:** `Mr.` / `Dr.` alone is a segmentation
defect, not a claim — **`description`** (not spoken); segmenter must not split
title abbreviations. Instance: `S147` before `S148` *Dreadlock nods.*

**World ≠ scene:** if the unit’s job is how the *world* works (tech ecology,
institutions, systemic cause — including surveillance gear that cannot see a
mime) not only what *this shot* looks like → **`narration`**. A still may also
show a local symptom; **when both apply, world wins for the audio bucket**.
Instances: `S53` (junkbuster / phage / filter), `S182` (corporate earrings).

**Cut D12 bridge (event ↔ audio):** a description-only *event* that does not
self-explain in a still (near-miss, dodge, sudden intrusion) is legal as
inventory, but the illustrated-audiobook cut will not show it without spoken
backup (director rule D12). If the production *wants* that event on screen,
promote the event clause to **`narration`** so audio and picture can lock;
otherwise leave the plate unused. Do not “fix” by parking the plate under
unrelated VO. Instance: `S46` roller-blader (operator 2026-08-02).

**Presupposed prior event:** if a narration/dialog line presupposes a physical
event that only exists in a `description` unit (*It hits the water* after an
unspoken throw), promote that prior event to **`narration`** so the bed is
causally legible. Instance: `S70` throw before `S71` splash (operator 2026-08-02).

**R4 before R5:** if visual + non-visual claims co-occur, **split** — do not
park the whole line as R5 `needs_review`. Reason text must not invent
stageability (*decides* is not visible).

Instances: `S11`–`S13`, `S17`, `S31`, `S34`, `S46`, `S53`, `S70`, `S147`,
`S182`, `S587`, `S619` (operator 2026-08-02).

### `not_critical_to_reader_context`

Even if the picture only implies (or interprets) the claim, if a cold listener
does **not** need it for plot / causation / character / thesis / foreshadow /
**world how-it-works** → **`description`**.

Texture, mood glaze, and ambient tech color are not automatic narration.
Do **not** use this gate to silence world-primary units (`S53`).

### `orphan_deixis_visual_impression`

If the line hangs on *here / this / that / the whole scene* with no place or
object already established in earlier **audio**, do not narrate — stage as
visual impression (`description`). Cold listener would ask “where is here?”

**Scene-scale establishment:** after each scene break, the new place/movement
must be audio-established before first dialog there — picture-only transitions
drop cold listeners (audit classes 7–9). Instance: `S107` (party at De
Wildemann's) after `S105` break — destination/purpose need narration even when
tram-dodge blocking is stageable.

## Worked examples (ch01)

| Cite | Unit | Bucket | Class / note |
|---|---|---|---|
| `S1` | `ch01_u0001` | `narration` | Thesis vocation — *making strangers rich* |
| `S2`–`S4` | plaza / smells / pigeon | `description` | Stageable opening plate |
| `S5` | `ch01_u0005` | `description` | `orphan_deixis_visual_impression` + `not_critical_to_reader_context` — *bandwidth is good here…* |
| `S7` | mood holds / very rich indeed | `narration` | Chapter thesis — load-bearing |
| `S8` | wonders who it's going to be | `narration` | Deictic payoff; needs `S7` in prior audio |
| `S11` | channels / press-release infobursts | `description` | `visual_interpretation` — ambient HUD |
| `S12` | compete / bicker for attention | `description` | `visual_interpretation` — competing chrome |
| `S13` | punks / drifters / Dutch tolerance | `description` | `visual_interpretation` — stageable extras + local color |
| `S17` | ignoring IM / beer & pigeons / woman approaches | `description` | `caption ≠ claim` + visual lead-in to `S18` dialog |
| `S31` | *The box rings.* | `narration` | `still_only_carrier` — ring is onset sound; still + no VO cannot carry it |
| `S34` | heavy Russian accent / translation parody | `description` | `performance_already_carries` (R3) — S35 enacts it; no VO gloss |
| `S107` | heads for the party at De Wildemann's | `narration` | scene-scale establishment after `S105` break — destination/purpose |
| `S224` | next-table dress vs gender/Tehran | `narration` + `needs_review` | R4 mix parked until cite-stable split lands with cut/TTS migrate |
| `S67` | AI sounds as alarmed as possible over VoiP | `description` | `performance_already_carries` — voice description; S66/S68 enact |
| `S53` | junkbuster / kitsch spam / phage / filter | `narration` | `world_ne_scene` — world ecology; still may also stage the flash |
| `S147` | `Mr.` | `description` | honorific abbrev fragment — not VO; name-action on `S148` |
| `S182` | mime + corporate earrings blind to signal | `narration` | `world_ne_scene` — surveillance identity; mime may still stage |
| `S587` | *she asks plaintively.* | `description` | `dialog_attribution_crumb` — peer of ruefully/awkwardly crumbs |
| `S619` | grunt or whimper around the ball gag | `narration` | `still_only_carrier` — muffled vocal struggle |
| `S141` (ch04) | living-room carpet / Paisley wallpaper / robots in hiding | `narration` | R3b scene-scale establishment in a flashback — cold listener needs the place before dialog there; not `visual_interpretation`-only |
| `S148` (ch04) | sighs / puts on a pout to let Mom know reluctant but obedient | `description` | `performance_already_carries` — stageable gesture; intent gloss rides with the pout |
| `S403` (ch04) | *He pauses: Or is it? he wonders.* | `narration` | interior cognition is the claim — pause alone is not a `dialog_attribution_crumb` |
| `S747` (ch04) | *Su Ang and her overengineered algae.* | `description` | `not_critical` / caption naming — inventory prop color, not a spoken claim |

Review UI: [`ch01_buckets_color.html`](ch01_buckets_color.html).

## Train workflow (tool-building, not script-patching)

We are training a **classifier that can serve any script**. A cited sentence is
an instance used to improve the procedure — then the procedure is re-run
**from that sentence forward**.

1. You: `S11 → description|narration|dialog — <why>` (sentence number)
2. Agent: redesign rules — **prefer editing an existing R# / class** (see
   [`CLAUDE.md`](../CLAUDE.md)). Only mint a new class when no edit composes.
3. Agent: edit the rule record under [`../rules/`](../rules/), add a case under
   `../cases/`, then `python3 scripts/compile_rules.py --write`
   (`rules_catalog.json` is compiled from the records, never hand-edited).
4. Agent: **re-classify from the debated `S` through chapter end** under the
   new rules. Do **not** rewrite already-reviewed earlier sentences.
5. Verify via `python3 scripts/resolve_cite.py S11` + fidelity PASS +
   `python3 scripts/render_buckets_html.py`.

Hand-patching only `movie/ch01_buckets_v1.yaml` without a rule change is out of
policy (unless explicitly labeled a throwaway experiment).
