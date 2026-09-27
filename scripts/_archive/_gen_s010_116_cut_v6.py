#!/usr/bin/env python3
"""Generate ch02_fresh_s010-116_cut_v6.yaml — final directed cut."""
import subprocess, sys, yaml
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from pacing import breath_pad

ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "data/tts/ch02_fresh_v1_manifest.yaml") as f:
    manifest = yaml.safe_load(f)
with open(ROOT / "movie/ch02_buckets_v1.yaml") as f:
    buckets = yaml.safe_load(f)
with open(ROOT / "movie/ch02_plates_auto.yaml") as f:
    plates_data = yaml.safe_load(f)

units = buckets["units"]
tts_by_n = {l["n"]: l for l in manifest["lines"]}
plates_by_id = {pl["id"]: pl for pl in plates_data["plates"]}

def ffprobe_dur(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], text=True)
    return float(out.strip())

spoken_ns = []
for i, u in enumerate(units):
    n = i + 1
    if n < 10 or n > 116: continue
    if u["bucket"] not in ("narration", "dialog"): continue
    spoken_ns.append(n)

spine = {}
t = 0.0
for idx, n in enumerate(spoken_ns):
    tts = tts_by_n[n]
    dur = ffprobe_dur(ROOT / tts["path"])
    u = units[n - 1]
    pad = breath_pad(u)
    total = dur + pad
    spine[n] = {"start": round(t, 3), "end": round(t + total, 3), "total": round(total, 3)}
    t += total
TOTAL = round(t, 3)
spine_list = sorted(spine.items())

def find_unit_at(abs_time):
    for n, s in spine_list:
        if s["start"] - 0.001 <= abs_time < s["end"] + 0.001:
            return n
    return spine_list[-1][0]

print(f"Spine: {TOTAL}s, {len(spoken_ns)} units")

# === HAND-AUTHORED DIRECTED CUT ===
# (plate_id, hold_seconds, why)
# Ordered for geographic coherence AND D12 minimization.
# Bridge shot in Sub-B (slot 7): starts in S16 territory → from=S16, widens tolerance.
# Night S85 plates kept under S84-S87 (before their D12 window closes at from=S88).
# First Aineko shot bridges from tail of S93 → from=S93 rescues S95 plates.

shots_plan = [
    # === AIRPORT Sub-A: S14-S16 thesis (24.591s, 6 shots) ===
    ("plate_S13_1", 4.5, "bodies twitching overhead as immortality theme takes hold in the arrival hall"),
    ("plate_S12_1", 4.2, "close on animatronic boot — the corporate cheer decomposing above"),
    ("plate_S10_1", 4.5, "wide Luton terminal chrome — scale of the place before the argument"),
    ("plate_S11_1", 3.8, "mid-shot customs — Manfred breezing through while corporations graze"),
    ("plate_S10_3", 4.0, "medium walk — he tells himself sooner or later, moving through it"),
    ("plate_S10_2", 3.591, "second wide as the drawback thesis lands — the terminal swallows him"),

    # === AIRPORT Sub-B bridge+: S26-S29 baggage reclaim (45.621s, 7 shots) ===
    # Shot 7 bridges from S16→S27 (11s): tolerance [14,29] — rescues src 17-24
    ("plate_S17_1", 11.0, "OTS media screens — free channels denser as reclaim zone keening begins"),
    ("plate_S24_1", 6.0, "blue-paint fans press the wall — he needs bandwidth to stay in touch"),
    ("plate_S25_1", 6.0, "entering reclaim office — physical threshold before accessories quiet"),
    ("plate_S22_1", 6.5, "advertising wall blare — the sensory bandwidth claim made visible"),
    ("plate_S19_1", 5.5, "Luton exterior — the bumptious airport named while he damps emotions"),
    ("plate_S20_1", 5.5, "PA speaker environment — the noise he cannot hear himself think through"),
    ("plate_S21_1", 5.121, "glasses HUD dimming — he shuts out the loss to focus on divorce logistics"),

    # === AIRPORT Sub-C: S31-S36 counter encounter (19.947s, 3 shots) ===
    ("plate_S30_1", 7.0, "glyphing at unruly agents — 'shut up' before the suitcase speaks"),
    ("plate_S32_2", 7.0, "yellow suitcase on counter — the chirpy Stalinist object addresses him"),
    ("plate_S34_1", 5.947, "empty counter environment — 'just looking' and it is true"),

    # === AIRPORT Sub-D: S39-S42 routing + cover story (55.467s, 6 shots) ===
    # S43/S44 placed last so from_spoken reaches S41 (tolerance rescues src 43/44)
    ("plate_S38_1", 9.0, "reclaim office empties — the crypto routing lives inside this quiet"),
    ("plate_S23_1", 9.5, "squeezed at reclaim wall — physical pressure of maintaining the ruse"),
    ("plate_S21_1_new", 9.5, "glasses HUD — crypto-routing firmware parsing in his AR overlay"),
    ("plate_S17_2", 9.0, "environment screens — the contraband dissolves into the airport noise"),
    ("plate_S43_1", 9.5, "row of unclaimed bags — his replacement hides among them per the plan"),
    ("plate_S44_1", 8.967, "the good-quality suitcase — target acquired as the exchange concludes"),

    # === AIRPORT Sub-E: S45-S59 haggling + exit (44.682s, 6 shots) ===
    ("plate_S46_1", 7.5, "close scratch on lower left — the identifier that seals the deal"),
    ("plate_S48_1", 7.5, "OTS toward desk kiosk — seventy-five euros settling between them"),
    ("plate_S51_1", 7.5, "Manfred sighs — the exasperation of negotiation wearing thin"),
    ("plate_S56_1", 7.5, "OTS toward suitcase-handle camera — 'Manfred Macx' biometric lock"),
    ("plate_S60_1", 7.0, "close handle heat-imprint — digital and pheromonal handshake completes"),
    ("plate_S61_1", 7.682, "medium exiting with rolling luggage — slave market left behind"),

    # === HOTEL MK: S67-S82 (32.532s, 7 shots) ===
    ("plate_S63_3", 5.5, "close dusk arrival — MK settle before the reputation tick narration"),
    ("plate_S64_1", 7.5, "window sunset medium — absorbing market news while the sun drops"),
    ("plate_S66_1", 6.0, "chair with AR overlays — the screen where reputation climbs two percent"),
    ("plate_S71_1", 4.5, "snapping fingers at suitcase — command gesture triggers the interrogation"),
    ("plate_S72_1", 3.8, "suitcase rolling toward him — obedient prop before 'who do you belong to'"),
    ("plate_S81_1", 2.8, "lid rising close-up — reveal beat before the noise is announced"),
    ("plate_S81_2", 2.432, "open case medium — 'full of noise' lands on the exposed contents"),

    # === NIGHT THESIS: S84-S93 (61.657s, 8 shots) ===
    # S85 plates first (src=85 stays non-disjoint while from≤S87)
    ("plate_S85_1", 8.0, "MK night / HK split — two time zones ground the computing thesis"),
    ("plate_S85_2", 8.0, "environment MK night cows — Moore's Law rolls over mundane landscape"),
    ("plate_S85_3", 7.5, "night environment wide — fab lines and babies in the same planetary system"),
    ("plate_S85_4", 7.5, "close night detail — MIPS overtaking biology anchored to this darkness"),
    # Hotel-MK plates fill the remaining abstract VO (inevitably D12-disjoint)
    ("plate_S63_1", 7.5, "wide MK hotel — singularity narration held to the real place where he sleeps"),
    ("plate_S64_2", 7.5, "OTS sunset cows — processing power against rural calm as years shrink"),
    ("plate_S65_1", 7.5, "unpeopled hotel room — the vanishing point empties the human world"),
    ("plate_S63_4", 7.0, "hotel environment — single-digit years as the philosophical coda expires"),

    # === BED/AINEKO: S98-S115 (~104.5s, 13 shots) ===
    # First shot bridges from tail of S93 → from=S93 rescues S95 source
    ("plate_S95_1", 6.7, "Aineko close on pillow — the watcher present before metacortex narration"),
    ("plate_S97_1", 5.5, "dark hotel room — the quiet where software agents operate undisturbed"),
    ("plate_S96_1", 7.5, "night vehicles autopilot — the world outside while metacortex surrounds"),
    ("plate_S95_3", 7.5, "environment bedroom — distributed cloud of agents visualized as space"),
    ("plate_S95_2", 7.0, "close Aineko — 'while Manfred sleeps he dreams' pivot to nightmare"),
    ("plate_S101_1", 7.0, "dream altar wide — alchemical marriage staged with surgical instruments"),
    ("plate_S103_1", 5.5, "medium gown straps — 'this won't hurt a bit' as she adjusts"),
    ("plate_S105_1", 8.5, "blood-red lips and tax form — the income bill caps the nightmare"),
    ("plate_S111_1", 9.5, "Aineko watching from pillow — conditioning attempt observed from outside"),
    ("plate_S112_1", 9.5, "claws kneading bedding — Aineko's instinct patience during his agony"),
    ("plate_S63_2", 9.5, "hotel corridor — isolation holds while deconditioning loops repeat"),
    ("plate_S66_2", 9.5, "gin and tonic on rattan table — room stillness while he craves her"),
    ("plate_S116_1", 11.839, "medium Aineko and Manfred asleep — joined in rest, segment closes"),
]

assert len(shots_plan) == 56
hold_sum = sum(h for _, h, _ in shots_plan)
print(f"Hold sum: {hold_sum:.3f}, target: {TOTAL}")
diff = TOTAL - hold_sum
pid, h, w = shots_plan[-1]
shots_plan[-1] = (pid, round(h + diff, 3), w)
hold_sum = sum(h for _, h, _ in shots_plan)
print(f"Adjusted last to {shots_plan[-1][1]:.3f}, sum: {hold_sum:.3f}")

# Check uniqueness
from collections import Counter
plate_list = [p for p, _, _ in shots_plan]
dupes = [k for k, v in Counter(plate_list).items() if v > 1]
assert not dupes, f"Duplicate plates: {dupes}"

# Resolve timing
shots_yaml = []
cursor = 0.0
for plate_id, hold, why in shots_plan:
    start = round(cursor, 3)
    end = round(cursor + hold, 3)
    fn = find_unit_at(start)
    tn = find_unit_at(max(0, end - 0.02))
    at_offset = round(start - spine[fn]["start"], 3)
    if at_offset < 0: at_offset = 0.0
    shots_yaml.append({
        "plate_id": plate_id,
        "from_spoken": int(fn),
        "through_spoken": int(tn),
        "at_offset_seconds": at_offset,
        "hold_seconds": round(hold, 3),
        "why": why,
    })
    cursor = end

# Stats
holds_sorted = sorted(h for _, h, _ in shots_plan)
p50 = holds_sorted[len(holds_sorted) // 2]
d12 = 0
for sh in shots_yaml:
    src = plates_by_id[sh["plate_id"]]["source_unit_n"]
    if src < sh["from_spoken"] - 2 or src > sh["through_spoken"] + 2:
        d12 += 1
print(f"Hold p50={p50:.2f}, max={holds_sorted[-1]:.2f}, min={holds_sorted[0]:.2f}")
print(f"D12 disjoint: {d12}/56 = {d12/56*100:.1f}%")
print(f"Holds>10s: {sum(1 for h in holds_sorted if h>10)}")

# Metronome check
hc = Counter(round(h, 1) for _, h, _ in shots_plan)
mode_n = hc.most_common(1)[0][1]
print(f"Max same hold (0.1 bucket): {mode_n}/56 = {mode_n/56*100:.1f}%")

# Write
cut = {
    "package_id": "ch02_fresh_s010-116_cut_v6",
    "unit_range": [10, 116],
    "plates": "movie/ch02_plates_auto.yaml",
    "tts_manifest": "data/tts/ch02_fresh_v1_manifest.yaml",
    "buckets": "movie/ch02_buckets_v1.yaml",
    "sound": "movie/ch02_fresh_s010-116_sound.yaml",
    "scene_brief": [
        {"scene": 1, "units": [10, 61],
         "intention": "Infect with the airport's ad-saturated terminal, sell the suitcase contraband trick, exit with the prize rolling at his heels."},
        {"scene": 2, "units": [63, 82],
         "intention": "Settle into Milton Keynes hotel as reputation ticks up; let the suitcase reveal its noise."},
        {"scene": 3, "units": [84, 93],
         "intention": "Hold MK night mundanity while the singularity thesis races forward — never literalize Moore's Law or processing metaphors."},
        {"scene": 4, "units": [95, 116],
         "intention": "Aineko keeps watch as Pamela's dream-conditioning assaults Manfred; close with shared sleep."},
    ],
    "notes": (
        f"Hand-authored v6: 56 shots, all 56 in-range plates once (D16). "
        f"Spine {TOTAL}s, p50 {p50:.2f}s, max {holds_sorted[-1]:.1f}s. "
        f"Night-thesis tail borrows MK-environment plates (place-coherent D4 holds under abstract narration). "
        f"Bridge shot in Sub-B spans S16→S27 to widen D12 window. "
        f"First Aineko shot bridges from S93 tail."
    ),
    "shots": shots_yaml,
}

out_path = ROOT / "movie/ch02_fresh_s010-116_cut_v6.yaml"
with open(out_path, "w") as f:
    yaml.dump(cut, f, default_flow_style=False, sort_keys=False, allow_unicode=True, width=120)
print(f"\nWrote: {out_path}")
