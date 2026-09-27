#!/usr/bin/env python3
"""One-shot author of fresh cut+sound YAMLs for S253–S666. Not a pipeline stage."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {path.relative_to(ROOT)} ({len(data.get('shots', []))} shots)")


def cut(
    package_id: str,
    lo: int,
    hi: int,
    plates: str,
    tts: str,
    sound: str,
    brief: list[dict],
    shots: list[dict],
) -> dict:
    return {
        "package_id": package_id,
        "unit_range": [lo, hi],
        "plates": plates,
        "tts_manifest": tts,
        "buckets": "movie/ch01_buckets_v1.yaml",
        "sound": sound,
        "scene_brief": brief,
        "shots": shots,
    }


def sh(pid: str, fr: int, th: int | None = None, *, why: str, pre: float | None = None, off: float | None = None, hold: float | None = None, motion: str | None = None) -> dict:
    d: dict = {"plate_id": pid, "from_spoken": fr, "through_spoken": th if th is not None else fr, "why": why}
    if pre is not None:
        d["pre_roll_seconds"] = pre
    if off is not None:
        d["at_offset_seconds"] = off
    if hold is not None:
        d["hold_seconds"] = hold
    if motion is not None:
        d["motion_preset"] = motion
    return d


def sound_pkg(package_id: str, lo: int, hi: int, beds: list[dict], hits: list[dict] | None = None) -> dict:
    return {
        "package_id": package_id,
        "unit_range": [lo, hi],
        "generator": "procedural_ffmpeg",
        "beds": beds,
        "hits": hits or [],
    }


def bed(id_: str, fr: int, th: int, recipe: str, why: str, *, level: float = -21, dur: float = 24, prompt: str = "") -> dict:
    return {
        "id": id_,
        "from_spoken": fr,
        "through_spoken": th,
        "path": f"audio/ch01/ambience/{recipe}.wav",
        "recipe": recipe,
        "level_db": level,
        "fade_in": 0.7,
        "fade_out": 0.9,
        "loop": True,
        "duration_seconds": dur,
        "prompt": prompt or f"Soft looping {recipe.replace('_', ' ')} ambience — no music, no speech.",
        "why": why,
    }


def hit(id_: str, at: int, recipe: str, why: str, *, off: float = 0.1, level: float = -15, dur: float = 1.0, prompt: str = "") -> dict:
    return {
        "id": id_,
        "at_spoken": at,
        "at_offset_seconds": off,
        "path": f"audio/ch01/sfx/{recipe}.wav",
        "recipe": recipe,
        "level_db": level,
        "duration_seconds": dur,
        "prompt": prompt or f"Short {recipe.replace('_', ' ')} accent — no music, no speech.",
        "why": why,
    }


# ---------------------------------------------------------------------------
# 1) S253–275 — night walk → hotel → Aineko → shower → sleep
# ---------------------------------------------------------------------------
cut_253 = cut(
    "ch01_fresh_s253-275_cut",
    253,
    275,
    "movie/ch01_units_253-275_plates.yaml",
    "data/tts/ch01_fresh_v1_s253-275_manifest.yaml",
    "movie/ch01_fresh_s253-275_sound.yaml",
    [
        {
            "scene": 1,
            "units": [254, 259],
            "intention": "Night Amsterdam / meat-to-silicon montage, then stumble home under HUD stutter.",
            "picture_changes": "moon witches → Airbus overhead → HUD periphery",
            "hold_through": "Night sky family through singularity stack; HUD for glasses-jerking return.",
        },
        {
            "scene": 2,
            "units": [262, 270],
            "intention": "Hotel: grime → Aineko greeting → shower fog → jet-lag hammer.",
            "picture_changes": "clothes shed → Aineko ankle → pet → shower → towel yawn",
            "hold_through": "Aineko lock (D15) under Sony upgrade VO; shower under football-chat VO.",
        },
        {
            "scene": 3,
            "units": [272, 275],
            "intention": "Melatonin → lights dim → deep sleep / posthuman song.",
            "picture_changes": "pill insert → supine bed",
            "hold_through": "Bed family through metacortex lullaby.",
        },
    ],
    [
        sh("plate_S261_1", 254, 257, why="D9 night sky pickup: land moon/cloud-witches before the singularity census speaks.", pre=1.8, motion="drift_up"),
        sh("plate_S261_2", 258, 258, why="Airbus rumble overhead answers the lobster-meat punchline."),
        sh("plate_S260_1", 259, 259, why="D10: glasses still jerking — HUD widgets stutter at the periphery."),
        sh("plate_S265_2", 262, 262, why="Grime/three-day clothes — body sheds toward the en suite."),
        sh("plate_S263_1", 264, 264, why="D15 Aineko lock: white Sony cat strops the ankle under upgrade VO."),
        sh("plate_S266_1", 267, 268, why="Steamy shower (glasses on) under football-chat + nagging unease."),
        sh("plate_S269_1", 270, 270, why="Towel yawn sells the velvet jet-lag hammerblow."),
        sh("plate_S271_1", 272, 272, why="Pill insert as suite lights dim to neural-network command."),
        sh("plate_S271_2", 273, 275, why="Supine on the bed through sleep ocean → metacortex song."),
    ],
)
sound_253 = sound_pkg(
    "ch01_fresh_s253-275_sound",
    253,
    275,
    [
        bed("evening_street", 254, 259, "evening_street", "Night Amsterdam walk under singularity montage + hotel stumble.", prompt="Soft evening city walk: distant traffic, light air, muted crowd — no music, no speech."),
        bed("hotel_room", 262, 275, "hotel_room", "Quiet hotel suite / shower / sleep bed through Aineko and posthuman song.", level=-22, prompt="Very quiet hotel-room tone — soft HVAC hush, no music, no speech."),
    ],
    [],
)

# ---------------------------------------------------------------------------
# 2) S276–381 — wake → kitten box → basement Pam ambush
# ---------------------------------------------------------------------------
cut_276 = cut(
    "ch01_fresh_s276-381_cut",
    276,
    381,
    "movie/ch01_units_276-381_plates.yaml",
    "data/tts/ch01_fresh_v1_s276-381_manifest.yaml",
    "movie/ch01_fresh_s276-381_sound.yaml",
    [
        {
            "scene": 1,
            "units": [277, 287],
            "intention": "Vulnerable waking — dress, scrape, need stimulus — then breakfast can wait.",
            "picture_changes": "hotel room angles while he claws back into clothes",
            "hold_through": "Suite family through wake stack; box plates held for discovery.",
        },
        {
            "scene": 2,
            "units": [289, 304],
            "intention": "Damp cardboard box → decerebrated kitten → stalker dread → flee downstairs.",
            "picture_changes": "door/box → handwriting → kneel → tip → smell → skull → swear → stairs → basement",
            "hold_through": "Box reveal family; unused none — D12 needs the opened skull under Fuck!.",
        },
        {
            "scene": 3,
            "units": [306, 328],
            "intention": "Breakfast island → freeze on Pamela → tax bomb opens the duel.",
            "picture_changes": "basement → Pam opposite → Mona Lisa → suit → crispbread → frown → apology two-shot",
            "hold_through": "Breakfast-table family; D5 splits on long Pam monologues later.",
        },
        {
            "scene": 4,
            "units": [330, 353],
            "intention": "Riding-crop stare through Brian/family/kids/responsibility duel.",
            "picture_changes": "stare → snort → hand wave → earthed gloves",
            "hold_through": "Table angles through confrontation; gloves insert under Bygones.",
        },
        {
            "scene": 5,
            "units": [356, 371],
            "intention": "Agalmic rant vs IRS certainty — long dialog holds, changing table power.",
            "picture_changes": "nibble → carnivorous stare → sigh → fingertip offer",
            "hold_through": "Alternate Pam/Manfred table frames on S359 and S367 marathons.",
        },
        {
            "scene": 6,
            "units": [374, 381],
            "intention": "vCard touch → she stalks out → hypothalamus keys coda.",
            "picture_changes": "fingertip meet → table aftermath angles",
            "hold_through": "Exit energy on fingertip plates under vCard/orbit VO.",
        },
    ],
    [
        # Wake — reuse hotel suite angles via box-door plate as room establish
        sh("plate_S288_1", 277, 282, why="D9 hotel-room pickup: door/box geography before vulnerable-wake VO.", pre=1.6),
        sh("plate_S305_1", 283, 287, why="Anxious room scan under teeth-ache / something-went-bad / need-stimulus."),
        # Box discovery
        sh("plate_S288_1", 289, 289, why="D12: damp cardboard box on the carpet as he recognizes its kin."),
        sh("plate_S290_1", 292, 292, why="Childish handwriting insert — right weight confirmation."),
        sh("plate_S291_1", 295, 295, why="Kneeling pickup as he carries it in to open."),
        sh("plate_S296_1", 297, 299, why="D12: decerebrated kitten skull under Fuck! and madman-at-the-door dread."),
        sh("plate_S293_1", 300, 301, why="Tip/shift residue while agents hunt Dutch animal-cruelty law."),
        sh("plate_S294_1", 302, 304, why="Smell-recoil face under Aineko embarrassment / stolen neural maps."),
        # Flee + breakfast
        sh("plate_S305_2", 306, 306, why="Stairs tumble into breakfast as geological-time island opens."),
        sh("plate_S305_3", 307, 308, why="Basement breakfast room under cornflakes + coffee-not-alone."),
        sh("plate_S309_1", 310, 311, why="D12: someone opposite — Pamela seated before the tax bomb lands."),
        sh("plate_S312_1", 313, 313, why="Mona Lisa smile while sensorium goes on hold."),
        sh("plate_S314_1", 315, 318, why="Gray-suit Pam establish under beauty/chaperone + bogus-estimate snarl."),
        sh("plate_S319_1", 320, 321, why="Crispbread bite under ruin-my-breakfast / Manny."),
        sh("plate_S322_1", 323, 323, why="Pained frown as she threatens to leave."),
        sh("plate_S324_1", 325, 328, why="Apology two-shot through not-just-tax / what-brings-you."),
        sh("plate_S329_1", 330, 331, why="Riding-crop stare under don't-flatter-yourself / Brian probe."),
        sh("plate_S337_1", 333, 336, why="Snort-ready close-up under Brian name-without-face stack."),
        sh("plate_S337_1", 338, 342, why="Dismissive Pam under corset-burn story into traditional-family pitch."),
        sh("plate_S360_1", 343, 347, why="Crispbread nibble angle through generational latex VO + kids opener."),
        sh("plate_S360_2", 349, 353, why="Carnivorous stare through no-kids rant / responsibility duel / Bygones."),
        sh("plate_S355_1", 356, 358, why="D10: black earthed gloves under grow-up advice + heart flip-flop."),
        sh("plate_S309_1", 359, 359, why="Wide table master for Manfred's 58s agalmic rant — D5 will split."),
        sh("plate_S360_2", 361, 365, why="Carnivorous stare through singularity-too-far / why-matter-to-you."),
        sh("plate_S366_1", 367, 369, why="Weary sigh close-up for 70s IRS monologue — D5 will split."),
        sh("plate_S372_1", 371, 371, why="Fingertip extended as she offers days-around + neurodynamics exile."),
        sh("plate_S373_1", 374, 376, why="D12: fingertip meet under vCards + ankle flash as she stalks out."),
        sh("plate_S309_1", 377, 381, why="Empty-opposite table residue under hypothalamus-keys coda."),
    ],
)
sound_276 = sound_pkg(
    "ch01_fresh_s276-381_sound",
    276,
    381,
    [
        bed("hotel_room", 277, 304, "hotel_room", "Quiet hotel suite under wake, box horror, and Aineko dread.", level=-22, prompt="Very quiet hotel-room tone — soft HVAC hush, no music, no speech."),
        bed(
            "hotel_breakfast",
            306,
            381,
            "hotel_room",
            "Basement breakfast room tone through Pamela ambush and exit.",
            level=-21,
            dur=28,
            prompt="Soft hotel breakfast-room hush: muted crockery, distant corridor, no music, no speech.",
        ),
    ],
    [],
)

# ---------------------------------------------------------------------------
# 3) S382–428 — plaza walk → lobster/FSB renegotiation
# ---------------------------------------------------------------------------
cut_382 = cut(
    "ch01_fresh_s382-428_cut",
    382,
    428,
    "movie/ch01_units_382-428_plates.yaml",
    "data/tts/ch01_fresh_v1_s382-428_manifest.yaml",
    "movie/ch01_fresh_s382-428_sound.yaml",
    [
        {
            "scene": 1,
            "units": [383, 386],
            "intention": "Post-Pamela mood break — long walk past rubberized Centraal, cosmology catch-up.",
            "picture_changes": "scaffolded station → bouncing facade → HUD to tour boats",
            "hold_through": "Station/canal approach family before the call lands.",
        },
        {
            "scene": 2,
            "units": [390, 411],
            "intention": "Messenger interrupts ticket buy — FSB/Okhni NT lobster collective reveals itself.",
            "picture_changes": "kiosk+messenger → head scratch → Afghan rugs → wince",
            "hold_through": "Call geography: canal kiosk into antique-shop window under Moravec dump.",
        },
        {
            "scene": 3,
            "units": [413, 428],
            "intention": "Empathy essay for confused crusties → help us? → Golden Rule commitment.",
            "picture_changes": "rug insert → close window → open eyes → shake head",
            "hold_through": "Window/HUD family through essay and resolve.",
        },
    ],
    [
        sh("plate_S387_1", 383, 384, why="D9 Centraal scaffolding pickup before vivisectionist-mood + walk VO.", pre=1.8, motion="drift_up"),
        sh("plate_S387_2", 385, 386, why="Rubberized bounce facade under weirdness-beyond-M31 cosmology."),
        sh("plate_S388_1", 390, 391, why="D12: HUD already aimed at tour boats as the messenger call opens."),
        sh("plate_S389_1", 392, 398, why="Ticket-kiosk + blinking messenger under FSB rename / Okhni NT / defecting."),
        sh("plate_S399_1", 400, 405, why="Head-scratch puzzlement through why-defect / Pam-burn distraction."),
        sh("plate_S409_1", 406, 408, why="Antique-shop window as collective/Panulirus reveal makes him dizzy."),
        sh("plate_S409_2", 410, 411, why="D10: MiG/Kalashnikov rug insert under Moravec upload clarification."),
        sh("plate_S412_1", 413, 421, why="Wince beside cycle rack through lobster-empathy essay to Can you help us?"),
        sh("plate_S425_1", 423, 423, why="D12: dialogue window closing as he asks for time to think."),
        sh("plate_S425_2", 426, 427, why="Eyes open back to canal light under someday-I'll-be-a-lobster + Golden Rule."),
        sh("plate_S425_3", 428, 428, why="Head shake into the open question: what can he do?"),
    ],
)
sound_382 = sound_pkg(
    "ch01_fresh_s382-428_sound",
    382,
    428,
    [
        bed("canal_street", 383, 386, "canal_street", "Canal/station walk under post-Pam mood break.", prompt="Soft Amsterdam canal-street ambience: distant traffic, light water, bicycle whir — no music, no speech."),
        bed("phone_intimate", 390, 428, "phone_intimate", "Drop city bed so the lobster renegotiation call sits forward.", level=-22, dur=18, prompt="Very quiet intimate phone-call space — thin air, no music, no speech."),
    ],
    [
        hit("phone_chirp", 390, "phone_chirp", "Messenger-window onset accent as the call opens.", off=0.0, dur=1.5, prompt="Short digital messenger chirp — two quick tones, no music, no speech."),
    ],
)

# ---------------------------------------------------------------------------
# 4) S429–593 — bar: Pam reunion + Bob fab + lobster ethics
# ---------------------------------------------------------------------------
cut_429 = cut(
    "ch01_fresh_s429-593_cut",
    429,
    593,
    "movie/ch01_units_429-593_plates.yaml",
    "data/tts/ch01_fresh_v1_s429-593_manifest.yaml",
    "movie/ch01_fresh_s429-593_sound.yaml",
    [
        {
            "scene": 1,
            "units": [430, 438],
            "intention": "Early afternoon canal boat — DeMask gift patents, GPS toward red light.",
            "picture_changes": "canal boat → GPS HUD",
            "hold_through": "Boat family through patent boomerang.",
        },
        {
            "scene": 2,
            "units": [440, 483],
            "intention": "De Wildemann two-hander: Pam in purdah, gift, engagement, kitten dodge, KGB warn.",
            "picture_changes": "cafe door → back table → sit → purdah clothes → parcel → glass → slide gift → glance → chuckle → pull away → perplexed → frown",
            "hold_through": "Table two-shot family; unused none critical — Bob held for entrance.",
        },
        {
            "scene": 3,
            "units": [486, 521],
            "intention": "Bob Franklin arrives — fab crew problem; Pam as uneasy intermediary.",
            "picture_changes": "floor creak → Bob → intros → eyebrow → Pam glare → shrug → grin → HUD stare → uncomfortable → dubious → Pam glance → Pam smile",
            "hold_through": "Three-body table angles through DSN ask.",
        },
        {
            "scene": 4,
            "units": [522, 570],
            "intention": "Lobsters-as-crew reveal → Bezier/cats → kitten-rights ethics duel.",
            "picture_changes": "Manfred stop → stare-back → Bob lean → Pam unread → shrug → Pam stop → incline → Franklin nod → beer chug → hard stare → Pam stare",
            "hold_through": "Ethics-table family; D5 splits on long kitten-rights / utilitarianism holds.",
        },
        {
            "scene": 5,
            "units": [572, 593],
            "intention": "NDA/IP refusal → civil-rights closer → Bob bites on resourceful invertebrates.",
            "picture_changes": "throat clear → lazy smile → finger jab → head shake → Pam look-between → empty glass → innocent grin",
            "hold_through": "Closing power shifts on jab/shake/grin.",
        },
    ],
    [
        sh("plate_S433_1", 430, 432, why="D9 canal-boat pickup before early-afternoon patent VO.", pre=1.6, motion="drift_up"),
        sh("plate_S433_2", 434, 438, why="GPS HUD toward red-light under DeMask gift / patents-free boomerang."),
        sh("plate_S439_1", 440, 441, why="D12: decides to drop into De Wildemann's before bar RF / doppelbock VO."),
        sh("plate_S442_1", 445, 445, why="Back-table geography under Western-purdah establish."),
        sh("plate_S443_1", 447, 448, why="Sits opposite Pam for Manny? / how-did-you-know."),
        sh("plate_S444_1", 450, 453, why="Purdah clothes (combat pants/hoodie/DMs) under weblog-fan / gift-yes."),
        sh("plate_S454_1", 455, 456, why="D12: package slides toward her under effect-on-me."),
        sh("plate_S457_1", 458, 465, why="Pam scans the bar under badge-off / still-interested probe."),
        sh("plate_S466_1", 467, 472, why="Startled chuckle through outrageous-nerd / engagement-on-hold."),
        sh("plate_S473_1", 474, 474, why="Pulls wrist away as And the kittens? lands."),
        sh("plate_S475_1", 476, 477, why="Perplexed Pam under what-kittens / why-this-bar."),
        sh("plate_S478_1", 479, 483, why="Frown through KGB-spy rumor / be-careful order."),
        sh("plate_S484_1", 486, 487, why="D12: floor creak — look round before Bob memory / Miss Arianespace."),
        sh("plate_S485_1", 489, 492, why="Bob Franklin (dreads + HUD glasses) under intros / word-about-last-night."),
        sh("plate_S493_1", 494, 497, why="Raised eyebrow through FabLab crew-problem dump."),
        sh("plate_S498_1", 499, 500, why="Pam glare while Manfred is oblivious — what's going on."),
        sh("plate_S501_1", 502, 502, why="Franklin shrug (dreads clatter) under manufacturing problem."),
        sh("plate_S503_1", 504, 504, why="Grin as drink's on me."),
        sh("plate_S505_1", 507, 508, why="Pam watches Manfred lost in HUD under engagement-on-hold / too-formal."),
        sh("plate_S509_1", 510, 514, why="Franklin uncomfortable through research-help → DSN bandwidth ask."),
        sh("plate_S515_1", 516, 517, why="Dubious lean-back under gigabytes / Relax."),
        sh("plate_S518_1", 519, 519, why="Pam glance — tell him why."),
        sh("plate_S520_1", 521, 522, why="Pam smiles at Franklin — he makes more sense if…"),
        sh("plate_S523_1", 524, 525, why="Manfred stops mid-thought as KGB lobsters-as-crew lands / KGB?"),
        sh("plate_S532_1", 527, 531, why="Stare-back through spy denial / Moscow NT / Lobsters?"),
        sh("plate_S535_1", 533, 534, why="Bob leans on wall under Panulirus / Moscow."),
        sh("plate_S540_1", 536, 539, why="Unreadable Pam through how-did-you-hear / hard-to-stay-subsentient."),
        sh("plate_S543_1", 541, 545, why="Manfred shrug under Bezier / they-escaped / Bezier-ill."),
        sh("plate_S546_1", 547, 548, why="Pam stops herself — shouldn't talk work / no chaperone."),
        sh("plate_S550_1", 551, 551, why="Head incline confirming brain tumor."),
        sh("plate_S552_1", 553, 554, why="Franklin nod under cancer-rare-ones / Well then."),
        sh("plate_S555_1", 556, 557, why="Beer chug under uploading interest / Cats,"),
        sh("plate_S560_1", 559, 564, why="Hard stare through Pentagon smart-bomb cats / tax bills / lobsters sentient."),
        sh("plate_S568_1", 566, 570, why="Pam stare through kitten-rights rant / only-uploads / rain-check utilitarianism."),
        sh("plate_S571_1", 572, 572, why="Throat-clear interrupt into NDA-for-crusty-pilot."),
        sh("plate_S576_1", 574, 575, why="Lazy smile under buy-IP / No can do."),
        sh("plate_S579_1", 577, 581, why="Finger jab through free-citizens / patented / just-software / ethics jab."),
        sh("plate_S582_1", 583, 584, why="Franklin head-shake under human-equivalent / precedent-for-humans."),
        sh("plate_S585_1", 586, 588, why="Pam looks between them under how-much / few-million."),
        sh("plate_S589_1", 590, 591, why="Bob stares into empty glass — will talk / resourceful invertebrates."),
        sh("plate_S592_1", 593, 593, why="Innocent enthusiastic grin as adapt + civil-rights win lands."),
    ],
)
sound_429 = sound_pkg(
    "ch01_fresh_s429-593_sound",
    429,
    593,
    [
        bed("canal_street", 430, 438, "canal_street", "Canal boat under afternoon patent / DeMask gift VO.", prompt="Soft Amsterdam canal-street ambience: water, distant traffic — no music, no speech."),
        bed("brown_cafe_bar", 440, 593, "brown_cafe_bar", "De Wildemann brown-cafe bed through Pam reunion, Bob fab, lobster ethics.", dur=28, prompt="Soft looping Amsterdam brown-cafe bar ambience: low murmur, glass clink, warm wood — no music, no intelligible speech."),
    ],
    [
        hit("glass_clink", 441, "glass_clink", "Doppelbock / glass presence as he settles at the bar.", off=0.2, dur=0.6),
        hit("beads_clatter", 502, "beads_clatter", "Franklin dreadlock clatter under the manufacturing-problem shrug.", off=0.05, dur=0.8, prompt="Short soft clatter of beads/dreadlocks — close, dry, no music, no speech."),
        hit("glass_clink_empty", 590, "glass_clink", "Empty-glass beat as Bob stares and decides to talk.", off=0.1, dur=0.5),
    ],
)

# ---------------------------------------------------------------------------
# 5) S594–666 — hotel diary breach → restraint → marriage license
# ---------------------------------------------------------------------------
cut_594 = cut(
    "ch01_fresh_s594-666_cut",
    594,
    666,
    "movie/ch01_units_594-666_plates.yaml",
    "data/tts/ch01_fresh_v1_s594-666_manifest.yaml",
    "movie/ch01_fresh_s594-666_sound.yaml",
    [
        {
            "scene": 1,
            "units": [596, 610],
            "intention": "Diary privilege abuse → stun/truss setup → sensory takeover as work of art.",
            "picture_changes": "black dress door → stun → trussed bed → electrodes → goggles aside → goggles on → 3D apparatus → inspect → socks/glue → A/C off → strain",
            "hold_through": "Picture-led setup under sparse diary/art VO, then sensory-deprivation stack.",
        },
        {
            "scene": 2,
            "units": [612, 631],
            "intention": "Whispered lecture: hear me → tetraplegia → tax debt → meat vs mind.",
            "picture_changes": "whisper → twitch → gag/fingers → grunt → straddle → Cambridge HUD → kneel whisper → head roll → lean-in",
            "hold_through": "Restraint angles under Pam monologues; D5 splits on tetraplegic lecture.",
        },
        {
            "scene": 3,
            "units": [634, 646],
            "intention": "Consummation → fertility glue lock → marriage-license ultimatum.",
            "picture_changes": "pouch tear → ease down → aftermath glue → gag loosen staging held for next",
            "hold_through": "Bed aftermath family through license tomorrow.",
        },
        {
            "scene": 4,
            "units": [649, 666],
            "intention": "Gag off → property-rights confession → exit → kitten box / alchemical wedding.",
            "picture_changes": "cheek kiss → cough lookaway → chest tap → dress pull → acetone unlock → doorway → blow kiss",
            "hold_through": "Exit logistics; kitten box is spoken (S665) so plate can stay on doorway/kiss.",
        },
    ],
    [
        sh("plate_S595_1", 596, 596, why="D9: Pam in black dress at the door before diary-privilege VO.", pre=2.0),
        sh("plate_S597_1", 603, 603, why="Stun out of shower — work-of-art thesis needs the abduction onset."),
        sh("plate_S597_2", 607, 608, why="Trussed/gagged spread-eagle under sensory-deprivation setup VO."),
        sh("plate_S600_1", 609, 610, why="D14: goggles eased over eyes — high-bandwidth fake metacortex channel."),
        sh("plate_S611_1", 612, 612, why="Lean-whisper: Manfred, can you hear me?"),
        sh("plate_S614_1", 615, 618, why="Gag + glued fingertips under Good / powerless / tetraplegic lecture."),
        sh("plate_S620_1", 623, 623, why="Straddle as twelve-million tax / what-you-owe-me lands."),
        sh("plate_S621_1", 625, 629, why="D10: Cambridge soup-kitchen/hospice HUD under slap + millions-away rant."),
        sh("plate_S630_1", 631, 631, why="Lean until she feels his breath — meat and mind."),
        sh("plate_S632_1", 634, 635, why="D12: gel pouch torn away under sensation / grabbing arms."),
        sh("plate_S633_1", 636, 637, why="Ease-down consummation through intensity → spasm."),
        sh("plate_S638_1", 639, 643, why="Aftermath glue lock under fertility certainty → naked eyes."),
        sh("plate_S647_1", 644, 646, why="Gag loosened / cheek kiss as marriage-license tomorrow + ceremony-later."),
        sh("plate_S648_1", 649, 649, why="Swallow/cough/look-away into Why this way?"),
        sh("plate_S650_1", 651, 655, why="Chest tap through property-rights / agalmic bridge / Didn't I?"),
        sh("plate_S656_1", 657, 657, why="Dress pull-down under give-too-much-away."),
        sh("plate_S658_1", 660, 660, why="Acetone unlock cuff as see-you-tomorrow-after-breakfast."),
        sh("plate_S661_1", 662, 663, why="Doorway pause under Why! / spreading memes."),
        sh("plate_S664_1", 665, 666, why="Blow-kiss / close door under kitten-box outside + alchemical wedding."),
    ],
)
sound_594 = sound_pkg(
    "ch01_fresh_s594-666_sound",
    594,
    666,
    [
        bed("hotel_room", 596, 666, "hotel_room", "Intimate hotel suite bed through restraint scene and exit.", level=-22, dur=28, prompt="Very quiet hotel-room tone — soft hush, no music, no speech."),
    ],
    [],
)

# ---------------------------------------------------------------------------
# Hold alt map — same-scene pairs for every plate used
# ---------------------------------------------------------------------------
alts: dict[str, str] = {
    # 253-275
    "plate_S260_1": "plate_S261_1",
    "plate_S261_1": "plate_S261_2",
    "plate_S261_2": "plate_S261_1",
    "plate_S263_1": "plate_S265_1",
    "plate_S265_1": "plate_S265_2",
    "plate_S265_2": "plate_S265_1",
    "plate_S266_1": "plate_S269_1",
    "plate_S269_1": "plate_S266_1",
    "plate_S271_1": "plate_S271_2",
    "plate_S271_2": "plate_S271_1",
    # 276-381
    "plate_S288_1": "plate_S305_1",
    "plate_S290_1": "plate_S291_1",
    "plate_S291_1": "plate_S293_1",
    "plate_S293_1": "plate_S294_1",
    "plate_S294_1": "plate_S293_1",
    "plate_S296_1": "plate_S294_1",
    "plate_S305_1": "plate_S288_1",
    "plate_S305_2": "plate_S305_3",
    "plate_S305_3": "plate_S305_2",
    "plate_S309_1": "plate_S314_1",
    "plate_S312_1": "plate_S314_1",
    "plate_S314_1": "plate_S309_1",
    "plate_S319_1": "plate_S324_1",
    "plate_S322_1": "plate_S324_1",
    "plate_S324_1": "plate_S309_1",
    "plate_S329_1": "plate_S337_1",
    "plate_S337_1": "plate_S329_1",
    "plate_S354_1": "plate_S355_1",
    "plate_S355_1": "plate_S354_1",
    "plate_S360_1": "plate_S360_2",
    "plate_S360_2": "plate_S360_1",
    "plate_S366_1": "plate_S360_2",
    "plate_S372_1": "plate_S373_1",
    "plate_S373_1": "plate_S372_1",
    # 382-428
    "plate_S387_1": "plate_S387_2",
    "plate_S387_2": "plate_S387_1",
    "plate_S388_1": "plate_S389_1",
    "plate_S389_1": "plate_S399_1",
    "plate_S399_1": "plate_S389_1",
    "plate_S409_1": "plate_S409_2",
    "plate_S409_2": "plate_S409_1",
    "plate_S412_1": "plate_S409_1",
    "plate_S425_1": "plate_S425_2",
    "plate_S425_2": "plate_S425_3",
    "plate_S425_3": "plate_S425_1",
    # 429-593
    "plate_S433_1": "plate_S433_2",
    "plate_S433_2": "plate_S433_1",
    "plate_S439_1": "plate_S442_1",
    "plate_S442_1": "plate_S443_1",
    "plate_S443_1": "plate_S444_1",
    "plate_S444_1": "plate_S443_1",
    "plate_S446_1": "plate_S454_1",
    "plate_S449_1": "plate_S454_1",
    "plate_S454_1": "plate_S443_1",
    "plate_S457_1": "plate_S466_1",
    "plate_S466_1": "plate_S475_1",
    "plate_S473_1": "plate_S475_1",
    "plate_S475_1": "plate_S478_1",
    "plate_S478_1": "plate_S475_1",
    "plate_S484_1": "plate_S485_1",
    "plate_S485_1": "plate_S488_1",
    "plate_S488_1": "plate_S485_1",
    "plate_S493_1": "plate_S501_1",
    "plate_S498_1": "plate_S505_1",
    "plate_S501_1": "plate_S503_1",
    "plate_S503_1": "plate_S501_1",
    "plate_S505_1": "plate_S498_1",
    "plate_S509_1": "plate_S515_1",
    "plate_S515_1": "plate_S509_1",
    "plate_S518_1": "plate_S520_1",
    "plate_S520_1": "plate_S518_1",
    "plate_S523_1": "plate_S532_1",
    "plate_S532_1": "plate_S523_1",
    "plate_S535_1": "plate_S540_1",
    "plate_S540_1": "plate_S543_1",
    "plate_S543_1": "plate_S540_1",
    "plate_S546_1": "plate_S550_1",
    "plate_S550_1": "plate_S552_1",
    "plate_S552_1": "plate_S550_1",
    "plate_S555_1": "plate_S560_1",
    "plate_S560_1": "plate_S568_1",
    "plate_S568_1": "plate_S560_1",
    "plate_S571_1": "plate_S576_1",
    "plate_S576_1": "plate_S579_1",
    "plate_S579_1": "plate_S582_1",
    "plate_S582_1": "plate_S579_1",
    "plate_S585_1": "plate_S589_1",
    "plate_S589_1": "plate_S592_1",
    "plate_S592_1": "plate_S589_1",
    # 594-666
    "plate_S595_1": "plate_S597_1",
    "plate_S597_1": "plate_S597_2",
    "plate_S597_2": "plate_S606_1",
    "plate_S598_1": "plate_S598_2",
    "plate_S598_2": "plate_S598_1",
    "plate_S599_1": "plate_S600_1",
    "plate_S600_1": "plate_S602_1",
    "plate_S601_1": "plate_S602_1",
    "plate_S602_1": "plate_S606_1",
    "plate_S604_1": "plate_S604_2",
    "plate_S604_2": "plate_S604_1",
    "plate_S605_1": "plate_S606_1",
    "plate_S606_1": "plate_S597_2",
    "plate_S611_1": "plate_S613_1",
    "plate_S613_1": "plate_S614_1",
    "plate_S614_1": "plate_S619_1",
    "plate_S619_1": "plate_S614_1",
    "plate_S620_1": "plate_S622_1",
    "plate_S621_1": "plate_S622_1",
    "plate_S622_1": "plate_S620_1",
    "plate_S624_1": "plate_S630_1",
    "plate_S630_1": "plate_S624_1",
    "plate_S632_1": "plate_S633_1",
    "plate_S633_1": "plate_S632_1",
    "plate_S638_1": "plate_S647_1",
    "plate_S647_1": "plate_S648_1",
    "plate_S648_1": "plate_S650_1",
    "plate_S650_1": "plate_S648_1",
    "plate_S656_1": "plate_S658_1",
    "plate_S658_1": "plate_S659_1",
    "plate_S659_1": "plate_S658_1",
    "plate_S661_1": "plate_S664_1",
    "plate_S664_1": "plate_S661_1",
}


def main() -> None:
    pairs = [
        (ROOT / "movie/ch01_fresh_s253-275_cut.yaml", cut_253, ROOT / "movie/ch01_fresh_s253-275_sound.yaml", sound_253),
        (ROOT / "movie/ch01_fresh_s276-381_cut.yaml", cut_276, ROOT / "movie/ch01_fresh_s276-381_sound.yaml", sound_276),
        (ROOT / "movie/ch01_fresh_s382-428_cut.yaml", cut_382, ROOT / "movie/ch01_fresh_s382-428_sound.yaml", sound_382),
        (ROOT / "movie/ch01_fresh_s429-593_cut.yaml", cut_429, ROOT / "movie/ch01_fresh_s429-593_sound.yaml", sound_429),
        (ROOT / "movie/ch01_fresh_s594-666_cut.yaml", cut_594, ROOT / "movie/ch01_fresh_s594-666_sound.yaml", sound_594),
    ]
    for cut_path, cdata, sound_path, sdata in pairs:
        dump(cut_path, cdata)
        dump(sound_path, sdata)
    alt_path = ROOT / "movie/ch01_fresh_hold_alt_map.yaml"
    dump(alt_path, {"alts": alts})


if __name__ == "__main__":
    main()
