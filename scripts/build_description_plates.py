#!/usr/bin/env python3
"""Build description-only still plates for a console unit range (#N / Sn).

Derivation rules (system-level, not a per-chapter hand list):

  R-P1 Coverage — every *stageable* description unit in range gets at least one
       shot. Dropping a stageable unit is a build failure, not a taste call.
  R-P2 Decomposition — a description unit carrying several distinct stageable
       images yields one shot per image, so picture density follows the prose
       rather than an arbitrary group count.
  R-P3 Provenance — each shot declares `stages_phrase`, which MUST be a literal
       substring of its source description unit. This is what makes
       "description-only" checkable instead of merely asserted.
  R-P4 Exclusions — scene breaks and orphan-impression units are declared with
       a reason; they are the only legal non-coverage.
  R-P5 Framing — every prompt carries the 16:9 safe-area brief, because the
       generator does not honour the requested aspect and the assembler crops
       what it delivers. Compliance is measured after generation by
       scripts/validate_plates.py, not assumed here.

Does not call image APIs.

Usage:
  python3 scripts/build_description_plates.py --from 1 --to 37
"""

from __future__ import annotations

from typing import Union
import argparse
import re
from pathlib import Path

import yaml

from framing import CANVAS_AR, SAFE_AREA_BRIEF

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUCKETS = ROOT / "movie" / "ch01_buckets_v1.yaml"

PORTRAIT = "refs/manfred/master_portrait.png"
TQ = "refs/manfred/master_three_quarter.png"
FULL = "refs/manfred/master_full_body.png"
BOB = "refs/bob/canonical.png"
ANNETTE = "refs/annette/canonical.png"
IVAN = "refs/ivan/canonical.png"
AINEKO = "refs/aineko/canonical.png"
PAMELA = "refs/pamela/canonical.png"

# R-P4: the only legal non-coverage.
EXCLUSIONS: dict[int, str] = {
    5: "orphan impression (bandwidth / 'the whole scene') — no distinct stageable image",
    9: "scene break '* * *' — structural separator, never a still",
    34: (
        "audio-only description (voice quality) — characterizes the caller's "
        "accent, which the cast voice performs; nothing to stage in picture"
    ),
    67: (
        "audio-only description (voice quality) — 'sounds as alarmed as… over "
        "VoiP'; adjacent dialog performs alarm; nothing to stage in picture"
    ),
    85: "scene break '* * *' — structural separator, never a still",
    105: "scene break '* * *' — structural separator, never a still",
    # --- S118–S217 slice: dialog-attribution / parenthetical fragments ---
    123: (
        "dialog-attribution fragment — 'exclaims one whitebread hanger-on…' "
        "tags speech at the bar; no distinct stageable image beyond S120–S124"
    ),
    126: "dialog-attribution fragment — 'he says.' is pure speech tag, not a picture beat",
    128: (
        "dialog-attribution fragment — 'asks the hanger-on…' tags speech; "
        "Coke-hand curl is incidental to the attribution, not a standalone image"
    ),
    144: (
        "dialog-attribution fragment — 'says the guy with the dreads.' is pure "
        "speech tag; dreadlock character is already stageable at the table (S137+)"
    ),
    172: (
        "parenthetical attribution fragment — 'a nod to Annette from Paris' is "
        "editorial aside naming a speaker, not a stageable action beat"
    ),
    189: "dialog-attribution fragment — 'says the new arrival.' is pure speech tag",
    197: (
        "dialog-attribution fragment — 'Ivan says, slightly too loudly.' is speech "
        "tag with manner adverb only; Ivan's arrival is staged at S187"
    ),
    212: "dialog-attribution fragment — 'Manfred says ruefully.' is pure speech tag",
    213: (
        "dialog-attribution fragment — 'He adds to Bob:' is addressee cue only, "
        "not a distinct stageable image"
    ),
    216: "dialog-attribution fragment — 'Ivan explains loudly.' is pure speech tag",
    # --- S218–S275 slice ---
    244: (
        "dialog-attribution fragment — 'Bob echoes.' tags the toast line; "
        "no distinct stageable image beyond S240–S245"
    ),
    253: "scene break '* * *' — structural separator, never a still",
    # --- S276–S381 slice (hotel wake / Pamela breakfast ambush) ---
    276: "scene break '* * *' — structural separator, never a still",
    332: "dialog-attribution fragment — 'he says carefully.' is pure speech tag",
    348: "dialog-attribution fragment — 'he says eventually.' is pure speech tag",
    370: (
        "dialog-attribution fragment — 'she says awkwardly,' is parenthetical "
        "speech tag, not a stageable action beat"
    ),
    # --- S382–S428 slice (post-Pamela mood break → lobster/FSB call) ---
    382: "scene break '* * *' — structural separator, never a still",
    422: (
        "dialog-attribution fragment — ' ask the lobsters.' tags speech at the "
        "messenger window; lobster AI speaks through HUD, not a visible character"
    ),
    424: "dialog-attribution fragment — ' says Manfred.' is pure speech tag",
    # --- S429–S666 slice (De Wildemann reunion / lobster debate / Pamela hotel scene) ---
    429: "scene break '* * *' — structural separator, never a still",
    506: (
        "dialog-attribution fragment — 'Coolly:' is manner-adverb speech tag, "
        "not a stageable action beat"
    ),
    526: (
        "dialog-attribution fragment — 'Pam's voice is rising:' is voice-quality "
        "speech tag only; alarm performs in audio, nothing to stage in picture"
    ),
    538: (
        "dialog-attribution fragment — 'With heavy irony:' is manner-adverb speech "
        "tag, not a stageable action beat"
    ),
    549: (
        "dialog-attribution fragment — 'he nudges quietly.' tags speech manner only, "
        "not a distinct stageable image"
    ),
    558: "dialog-attribution fragment — 'says Pamela.' is pure speech tag",
    565: (
        "dialog-attribution fragment — 'Manfred persists.' tags continued speech, "
        "not a stageable action beat"
    ),
    573: "dialog-attribution fragment — 'he says to Manfred.' is pure speech tag",
    594: "scene break '* * *' — structural separator, never a still",
    645: (
        "dialog-attribution fragment — 'she whispers in his ear:' is speech tag "
        "before dialog, not a distinct stageable image"
    ),
}

# R-P2 decomposition. Each entry: (unit_n, stages_phrase, framing, ref(s), reuse_of)
# `stages_phrase` is verified as a literal substring of the unit text (R-P3).
# `ref` may be a single path, a list of character refs, or None for extras.
# `reuse_of` points at an already-generated still to avoid regenerating a shot
# that is already correct.
Ref = Union[str, list[str], None]
SHOTS: list[tuple[int, str, str, Ref, str | None]] = [
    (2, "he's standing in the plaza in front of the Centraal Station",
     "Wide establishing, hot summer midday", PORTRAIT, "plate_01_centraal_plaza"),
    (2, "his eyeballs powered up and the sunlight jangling off the canal",
     "Medium close-up, AR glasses catching hard canal light", TQ, None),
    (2, "motor scooters and kamikaze cyclists whizzing past and tourists chattering on every side",
     "Wide, busy foreground traffic in motion blur", FULL, None),
    (3, "the bells of trams ding in the background",
     "Medium wide, tram apron and passing tram", None, None),
    (3, "birds flock overhead",
     "Low angle up, birds crossing bright sky above the square", None, None),
    (4, "He glances up and grabs a pigeon, crops the shot",
     "Medium-low angle, framing a pigeon through AR glasses", TQ, "plate_02_pigeon_capture"),
    (10, "Manfred sits on a stool out in the car park at the Brouwerij 't IJ",
     "Wide beer-garden establishing under the windmill", PORTRAIT,
     "plate_03_brouwerij_establishing"),
    (10, "watching the articulated buses go by",
     "Medium wide, articulated bus passing the car park", None, None),
    (11, "His channels are jabbering away in a corner of his head-up display",
     "Over-shoulder HUD with infoburst panels", TQ, "plate_04_hud_beer_garden"),
    (12, "bickering and rudely waving in front of the scenery",
     "POV, translucent widgets crowding the view of the canal", None, None),
    (13, "are laughing and chatting by a couple of battered mopeds in the far corner",
     "Medium wide, two punks by battered mopeds", None, None),
    (14, "A tourist boat putters by in the canal",
     "Wide, tourist boat crossing the canal", None, None),
    (14, "the sails of the huge windmill overhead cast long, cool shadows across the road",
     "Low wide, windmill sails throwing long shadows", None, None),
    (17, "enjoying some low-bandwidth, high-sensation time with his beer and the pigeons",
     "Medium, Manfred with beer, pigeons at his feet", TQ, None),
    (17, "when a woman walks up to him",
     "Medium two-shot, courier approaching", TQ, "plate_05_courier_arrives"),
    (19, "He glances up.",
     "Close-up, Manfred looking up from his beer", TQ, None),
    (20, "The courier is an Effective Cyclist, all wind-burned smooth-running muscles",
     "Full-figure, courier standing over her bike", None, None),
    (20, "electric blue lycra and wasp yellow carbonate with a light speckling of anti collision LEDs",
     "Tight detail, lycra panels and anti-collision LEDs", None, None),
    (21, "She holds out a box for him.",
     "Medium, box extended between them", TQ, None),
    (24, "waving the back of his left wrist under her bar-code reader",
     "Tight insert, wrist under barcode reader", TQ, "plate_06_wrist_barcode"),
    (28, "She dumps the box in his lap",
     "Medium, box landing in Manfred's lap", TQ, None),
    (28, "then she's back over the low wall and onto her bicycle",
     "Wide, courier vaulting the low wall onto her bike", PORTRAIT,
     "plate_07_courier_exit"),
    (28, "with her phone already chirping",
     "Tight insert, her handlebar phone lighting up as she rides", None, None),
    (28, "disappearing in a cloud of spread-spectrum emissions",
     "Wide, courier receding into a shimmer of RF haze", None, None),
    (32, "Manfred rips the cover open and pulls out the phone",
     "Medium close-up, tearing open the phone box", TQ, "plate_08_phone_from_box"),
    (32, "mildly annoyed",
     "Tight close-up, flicker of irritation as he answers", TQ, None),
    (37, "Manfred repeats suspiciously.",
     "Tight close-up, wary on the phone", TQ, "plate_09_suspicious_hold"),
    # --- S38–S117 slice ---
    (42, "Manfred drains his beer glass, sets it down, stands up, and begins to walk along the main road",
     "Medium wide, leaving the brewery stool onto the main road, phone to ear", TQ, None),
    (43, "He wraps his throat mike around the cheap black plastic casing",
     "Tight insert, throat-mike wrap on disposable phone", TQ, None),
    (46, "narrowly avoids being mown down by a GPS-guided roller blader",
     "Wide street dodge, roller blader whipping past", FULL, None),
    (51, "Manfred stops dead in the street.",
     "Medium, frozen mid-stride on Amsterdam pavement, phone to ear", TQ, None),
    (54, "He leans against a shop front, massaging his forehead and eyeballing a display of antique brass doorknockers",
     "Medium, leaning on shop glass, brass doorknockers in window", TQ, None),
    (60, "Manfred taps his left heel on the pavement, looking round for a way out of this conversation",
     "Medium, restless heel-tap, scanning the street while on the phone", TQ, None),
    (70, "throws the mobile phone out into a canal",
     "Wide, phone arcing from his hand toward the canal water", FULL, None),
    (83, "Manfred walks on, hands in pockets, brooding.",
     "Medium wide, walking Amsterdam canal-side, hands in pockets, brooding", FULL, None),
    (106, "Manfred drops in at his hotel suite, unpacks his Aineko, plugs in a fresh set of cells to charge",
     "Medium, hotel suite, unpacking white robotic cat, charging cells", TQ, None),
    (107, "he heads straight for the party, which is currently happening at De Wildemann's",
     "Wide exterior, evening approach to De Wildemann beer-bar entrance", PORTRAIT, None),
    (108, "his glasses bring him up to date on the news",
     "Over-shoulder HUD news panels scrolling while he walks", TQ, None),
    # --- S118–S217 slice (De Wildemann party) ---
    (120, "located in the back of De Wildemann's, a three-hundred-year old brown cafe",
     "Wide interior, brown cafe back room, wooden walls stained dark, long brew list",
     None, None),
    (121, "The air is thick with the smells of tobacco, brewer's yeast, and melatonin spray",
     "Medium wide, crowded smoky beer hall, hazy warm interior light", None, None),
    (121, "Half the dotters are nursing monster jet lag hangovers",
     "Medium, exhausted partygoers slumped over drinks at crowded tables", None, None),
    (124, "Manfred slides in next to him, catches the bartender's eye",
     "Medium, Manfred sliding onto a bar stool, catching the barman's attention", TQ,
     None),
    (130, "Manfred grins at him toothily",
     "Close-up, Manfred's toothy grin at the bar", TQ, None),
    (134, "as he speed-scrolls through the dizzying list of cached keys in search of one particular name",
     "Over-shoulder HUD, encrypted key list speed-scrolling", TQ, None),
    (136, "The barman holds out an improbable-looking goblet full of blue liquid with a cap of melting foam",
     "Medium insert, blue cocktail goblet with melting foam cap extended over the bar",
     None, None),
    (137, "Manfred takes it and heads for the back of the split-level bar, up the steps to a table",
     "Medium wide, Manfred ascending steps with goblet toward a back table", FULL, None),
    (137, "some guy with greasy dreadlocks is talking to a suit from Paris",
     "Medium two-shot at back table, dreadlocked guy facing a suited Parisian", None,
     None),
    (138, "staring with suddenly wide eyes: He nearly spills his Coke in a mad rush for the door",
     "Medium, hanger-on bolting from the bar, nearly spilling his Coke", None, None),
    (141, "He gestures at the table",
     "Medium, Manfred gesturing toward the back table", TQ, None),
    (146, "She nods at him, half-smiling at his transparent double take",
     "Medium two-shot, Annette half-smiling nod across the table", None, None),
    (148, "Dreadlock nods",
     "Medium, dreadlocked guy nodding at the table", None, None),
    (151, "Manfred holds out a hand, and they shake",
     "Medium, handshake across the table", TQ, None),
    (156, "The Suit silently slides a business card across the table; a little red devil brandishes a trident at him, flames jetting up around its feet",
     "Tight insert, red-devil business card sliding across a beer-stained table",
     None, None),
    (157, "He takes the card, raises an eyebrow",
     "Medium close-up, Manfred taking the card with a raised eyebrow", TQ, None),
    (159, "She smiles warmly",
     "Medium, Annette's warm smile at the table", None, None),
    (167, "Franklin nods; beads clatter",
     "Medium, Franklin nodding, bead necklace clattering", None, None),
    (174, "She shrugs",
     "Medium, Annette shrugging at the table", None, None),
    (178, "Manfred shrugs",
     "Medium, Manfred shrugging", TQ, None),
    (182, "as she mimes boredom and disbelief at appropriate moments",
     "Medium, Annette miming boredom with an expressive face", None, None),
    (184, "Franklin is nose down in his beer, shoulders shaking as he tries not to guffaw",
     "Medium, Franklin stifling laughter nose-down in his beer", None, None),
    (187, "Someone else sidles up to the table; a pudgy guy in outrageously loud Hawaiian shirt with pens leaking in a breast pocket",
     "Medium wide, pudgy guy in loud Hawaiian shirt sidling up to the table",
     None, None),
    (192, "Franklin nodes at Manfred",
     "Medium, Franklin nodding toward Manfred", None, None),
    (194, "He leans over",
     "Medium, Ivan leaning over the table conspiratorially", None, None),
    (202, "She claps her hands, eyes alight with enthusiasm",
     "Medium, Annette clapping with enthusiastic bright eyes", None, None),
    (205, "Manfred mutters in Bob's ear",
     "Medium two-shot, Manfred leaning in to mutter in Bob's ear", TQ, None),
    (206, "Franklin shrugs",
     "Medium, Franklin shrugging at the table", None, None),
    (209, "Annette smiles at Manfred",
     "Medium two-shot, Annette smiling at Manfred across the table", None, None),
    # --- S218–S275 slice (party → night hotel) ---
    (219, "Manfred winces.",
     "Close-up, Manfred wincing under sudden bandwidth load", TQ, None),
    (222, "Bob waves at the bar.",
     "Medium, Bob waving toward the bartender across the crowded bar", BOB, None),
    (226, "The beer arrives, and Bob slides the wrong one across to Manfred:",
     "Medium two-shot, Bob sliding a beer glass across the table to Manfred", BOB, None),
    (230, "Cancer!",
     "Tight close-up, Manfred's face reacting to the word", TQ, None),
    (231, "Cancer!.",
     "Tight close-up, Manfred's startled double-take on the smoked doppelbock", TQ, None),
    (240, "Annette grins broadly for her own reasons, raises a glass in toast.",
     "Medium, Annette grinning and raising a glass in toast", ANNETTE, None),
    (241, "Ivan the extreme concrete geek has an arm round her shoulders, and she leans against him",
     "Medium two-shot, Ivan with arm around Annette at the table", [IVAN, ANNETTE], None),
    (241, "he raises his glass, too.",
     "Medium, Ivan raising his glass beside Annette", [IVAN, ANNETTE], None),
    (245, "They drink.",
     "Medium wide, group raising glasses and drinking at the back table",
     [TQ, BOB, ANNETTE, IVAN], None),
    (248, "Manfred swallows a mouthful of beer, aggressively plonks his glass on the table:",
     "Medium, Manfred slamming his beer glass down on the table", TQ, None),
    (250, "Annette is watching him with interest, but Bob looks wary.",
     "Medium two-shot, Annette intent and Bob wary across the table",
     [ANNETTE, BOB], None),
    (260, "They stutter quiet suggestions at his peripheral vision.",
     "POV, HUD widgets stuttering at the edges of peripheral vision", TQ, None),
    (261, "Fractal cloud-witches ghost across the face of the moon",
     "Wide night sky, fractal cloud patterns crossing the moon", None, None),
    (261, "the last huge Airbuses of the night rumble past overhead.",
     "Low angle up, huge Airbus silhouettes rumbling over Amsterdam rooftops", None, None),
    (263, "Back in his room, the Aineko mewls for attention and strops her head against his ankle.",
     "Medium, hotel room, white robotic cat rubbing against Manfred's ankle",
     [TQ, AINEKO], None),
    (265, "He bends down and pets her",
     "Medium, Manfred bending to pet the Aineko in the hotel room",
     [TQ, AINEKO], None),
    (265, "then sheds his clothing and heads for the en suite bathroom.",
     "Medium, Manfred shedding clothes toward the en suite bathroom", TQ, None),
    (266, "he steps into the shower and dials up a hot, steamy spray.",
     "Medium, Manfred stepping into a steamy hotel shower, glasses still on", TQ, None),
    (269, "Toweling himself off, Manfred yawns.",
     "Medium, Manfred toweling off and yawning in the hotel bathroom", TQ, None),
    (271, "He reaches for the bottle beside the bed, dry-swallows two melatonin tablets, a capsule full of antioxidants, and a multivitamin bullet",
     "Tight insert, hand dry-swallowing pills from bedside bottles", TQ, None),
    (271, "Then he lies down on the bed, on his back, legs together, arms slightly spread.",
     "Wide, Manfred lying supine on the hotel bed, arms slightly spread", TQ, None),
    # --- S276–S381 slice (hotel wake / Pamela breakfast ambush) ---
    (288, "He opens his bedroom door and nearly steps on a small, damp cardboard box that lies on the carpet.",
     "Medium, hotel bedroom door opening onto damp cardboard box on carpet", TQ, None),
    (290, "But there are no stamps on this one, no address: just his name, in big, childish handwriting.",
     "Tight insert, cardboard box lid with childish handwriting, no stamps or address", None, None),
    (291, "He kneels and gently picks it up.",
     "Medium, Manfred kneeling to gently pick up the box", TQ, None),
    (293, "Something shifts inside it when he tips it back and forth.",
     "Medium close-up, Manfred tipping the box, something shifting inside", TQ, None),
    (294, "It smells.",
     "Close-up, Manfred's face recoiling from the foul smell", TQ, None),
    (296, "It's been surgically decerebrated, brains scooped out like a boiled egg.",
     "Tight insert, opened box revealing surgically emptied kitten skull", TQ, None),
    (305, "He swears again, looks around",
     "Medium, Manfred swearing and scanning the hotel room anxiously", TQ, None),
    (305, "Down the stairs two steps at a time, stumbling on the second floor landing",
     "Medium wide, Manfred bounding down hotel stairs two at a time, stumbling", FULL, None),
    (305, "down to the breakfast room in the basement",
     "Wide, hotel basement breakfast room entrance, morning ritual space", None, None),
    (309, "Someone is sitting opposite him.",
     "Medium wide, hotel breakfast table, Pamela already seated opposite", PAMELA, None),
    (312, "She smiles a Mona Lisa smile, at once affectionate and challenging.",
     "Close-up, Pamela's Mona Lisa smile, affectionate and challenging", PAMELA, None),
    (314, "She's immaculately turned out in a formal gray business suit: brown hair tightly drawn back, blue eyes quizzical.",
     "Medium, Pamela in formal gray suit, hair tightly drawn back, quizzical blue eyes", PAMELA, None),
    (319, "He bites and swallows a slice of cheese-laden crispbread:",
     "Medium, Manfred biting cheese-laden crispbread at the breakfast table", TQ, None),
    (322, "She frowns, pained.",
     "Close-up, Pamela frowning with a pained expression", PAMELA, None),
    (324, "She pauses, and after a moment he nods apologetically.",
     "Medium two-shot, Pamela pausing while Manfred nods apologetically", [TQ, PAMELA], None),
    (329, "She fixes him with a riding-crop stare:",
     "Close-up, Pamela fixing Manfred with an intense riding-crop stare", PAMELA, None),
    (337, "She snorts.",
     "Close-up, Pamela snorting dismissively across the table", PAMELA, None),
    (354, "She waves a hand dismissively.",
     "Medium, Pamela waving a hand dismissively", PAMELA, None),
    (355, "Her fingers are long and slim, sheathed in black glossy gloves – electrically earthed to prevent embarrassing emissions.",
     "Tight insert, Pamela's slim fingers in black glossy earthed gloves", PAMELA, None),
    (360, "Pamela nibbles at a slice of crispbread",
     "Medium, Pamela nibbling crispbread at the breakfast table", PAMELA, None),
    (360, "graces him with a slow, carnivorous stare.",
     "Close-up, Pamela's slow carnivorous stare across the table", PAMELA, None),
    (366, "She sighs.",
     "Close-up, Pamela sighing with weary resignation", PAMELA, None),
    (372, "She extends a fingertip.",
     "Medium close-up, Pamela extending a fingertip for vCard exchange", PAMELA, None),
    (373, "After a moment's hesitation, Manfred extends a fingertip of his own.",
     "Medium close-up, Manfred hesitating then extending fingertip to meet hers", [TQ, PAMELA], None),
    # --- S382–S428 slice (post-Pamela mood break → lobster/FSB renegotiation call) ---
    (387, "The Centraal Station is almost obscured by smart, self-extensible scaffolding and warning placards",
     "Wide establishing, Centraal Station shrouded in smart scaffolding and warning placards",
     PORTRAIT, None),
    (387, "it bounces up and down slowly, victim of an overnight hit-and-run rubberization",
     "Medium wide, station facade bouncing on rubberized foundations", None, None),
    (388, "His glasses direct him toward one of the tour boats that lurk in the canal",
     "Over-shoulder HUD, navigation cue pointing toward canal tour boats", TQ, None),
    (389, "He's about to purchase a ticket when a messenger window blinks open",
     "Medium, Manfred at canal-side ticket kiosk, messenger popup in HUD", TQ, None),
    (399, "Manfred scratches his head",
     "Medium close-up, Manfred scratching his head, puzzled at the canal", TQ, None),
    (409, "He stares into the nearest antique shop window at a display of traditional hand-woven Afghan rugs",
     "Medium, Manfred staring into antique-shop window at Afghan rug display", TQ, None),
    (409, "It's all MiGs and Kalashnikovs and wobbly helicopter gunships against a backdrop of camels",
     "Tight insert, rug patterns of MiGs, Kalashnikovs, and helicopter gunships on camels",
     None, None),
    (412, "Manfred winces.",
     "Close-up, Manfred wincing beside the cycle rack, messenger still open", TQ, None),
    (425, "He closes the dialogue window",
     "Over-shoulder HUD, messenger window closing", TQ, None),
    (425, "opens his eyes again",
     "Tight close-up, Manfred opening his eyes, canal light returning", TQ, None),
    (425, "shakes his head",
     "Medium, Manfred shaking his head beside the antique-shop window", TQ, None),
    # --- S429–S593 slice (canal return → De Wildemann reunion / lobster debate) ---
    (433, "He slides round a bewildering series of canals by boat",
     "Wide, tour boat threading Amsterdam canals", TQ, None),
    (433, "lets his GPS steer him back toward the red-light district",
     "Over-shoulder HUD navigation cue toward red-light district", TQ, None),
    (439, "On the way back to the hotel, he passes De Wildemann's and decides to drop in",
     "Medium wide, Manfred approaching De Wildemann's brown cafe entrance", TQ, None),
    (442, "At the back there's a table",
     "Medium wide, back table in De Wildemann's smoky interior", None, None),
    (443, "He walks over in a near trance and sits down opposite Pamela",
     "Medium two-shot, Manfred sitting opposite Pamela at the back table", [TQ, PAMELA], None),
    (444, "She's scrubbed off her face paint and changed into body-concealing clothes; combat pants, hooded sweat shirt, DM's",
     "Medium, Pamela in combat pants, hooded sweatshirt, and DM boots", PAMELA, None),
    (446, "She sees the parcel",
     "Medium close-up, Pamela's eyes dropping to the wrapped parcel", PAMELA, None),
    (449, "Her glass is half-empty",
     "Tight insert, half-empty beer glass on the table", None, None),
    (454, "He slides the package toward her",
     "Medium, Manfred sliding the wrapped package across the table", [TQ, PAMELA], None),
    (457, "She glances around quickly",
     "Medium, Pamela scanning the bar over her shoulder", PAMELA, None),
    (466, "She looks startled for a moment, then chuckles",
     "Close-up, Pamela startled then breaking into a chuckle", PAMELA, None),
    (473, "He pulls away from her hand",
     "Medium close-up, Manfred pulling his wrist away from Pamela's grip", [TQ, PAMELA], None),
    (475, "She looks perplexed",
     "Close-up, Pamela perplexed across the table", PAMELA, None),
    (478, "She frowns",
     "Close-up, Pamela frowning", PAMELA, None),
    (484, "The floor creaks, and he looks round",
     "Medium, Manfred looking round at a creaking floorboard", TQ, None),
    (485, "Dreadlocks and dark glasses with flickering lights behind them: Bob Franklin",
     "Medium, Bob Franklin with dreadlocks and HUD-lit dark glasses", BOB, None),
    (488, "Manfred makes introductions",
     "Medium wide, Manfred gesturing between Pamela and Bob at the table", [TQ, PAMELA, BOB], None),
    (493, "Bob raises an eyebrow at that, but continues anyway",
     "Medium, Bob raising an eyebrow across the table", BOB, None),
    (498, "Pamela glares at Manfred for a while before he notices her",
     "Medium two-shot, Pamela glaring while Manfred remains oblivious", [TQ, PAMELA], None),
    (501, "Franklin shrugs expansively, dreadlocks clattering",
     "Medium, Franklin shrugging, dreadlocks clattering", BOB, None),
    (503, "He grins",
     "Medium, Franklin grinning at the table", BOB, None),
    (505, "She glances at Manfred, who is gazing into whatever weirdly colored space his metacortex is projecting on his glasses, fingers twitching",
     "Medium two-shot, Pamela watching Manfred lost in metacortex HUD projection", [TQ, PAMELA], None),
    (509, "Franklin looks uncomfortable",
     "Medium, Franklin looking uncomfortable at the table", BOB, None),
    (515, "Franklin looks dubious",
     "Medium, Franklin dubious, leaning back at the table", BOB, None),
    (518, "Pamela glances at Manfred",
     "Medium, Pamela glancing toward Manfred", [TQ, PAMELA], None),
    (520, "She smiles at Franklin",
     "Medium two-shot, Pamela smiling at Franklin", [PAMELA, BOB], None),
    (523, "Manfred stops",
     "Medium close-up, Manfred stopping mid-thought at the table", TQ, None),
    (532, "Manfred stares right back",
     "Close-up, Manfred staring back across the table", TQ, None),
    (535, "Bob leans back against the wall",
     "Medium, Bob leaning back against the brown cafe wall", BOB, None),
    (540, "Pamela's face is unreadable",
     "Close-up, Pamela's unreadable expression", PAMELA, None),
    (543, "Manfred shrugs",
     "Medium, Manfred shrugging at the table", TQ, None),
    (546, "Pamela stops",
     "Medium, Pamela stopping herself mid-sentence", PAMELA, None),
    (550, "She inclines her head",
     "Medium close-up, Pamela inclining her head in confirmation", PAMELA, None),
    (552, "Franklin nods",
     "Medium, Franklin nodding gravely at the table", BOB, None),
    (555, "Manfred chugs the remains of his glass of beer",
     "Medium close-up, Manfred chugging the last of his beer", TQ, None),
    (560, "Manfred stares at her, hard",
     "Close-up, Manfred staring hard at Pamela", [TQ, PAMELA], None),
    (568, "Pamela stares at him",
     "Close-up, Pamela staring at Manfred across the table", [TQ, PAMELA], None),
    (571, "Franklin clears his throat",
     "Medium, Franklin clearing his throat to interrupt", BOB, None),
    (576, "Manfred leans back and smiles lazily",
     "Medium, Manfred leaning back with a lazy smile", TQ, None),
    (579, "Manfred's finger jabs out",
     "Medium close-up, Manfred jabbing a finger across the table", TQ, None),
    (582, "Franklin shakes his head",
     "Medium, Franklin shaking his head slowly", BOB, None),
    (585, "Pam is looking back and forth between Franklin and Manfred like a bot stuck in a loop, unable to quite grasp what she's seeing",
     "Medium wide, Pamela looking back and forth between Franklin and Manfred", [PAMELA, TQ, BOB], None),
    (589, "Bob stares at his empty glass",
     "Medium, Bob staring into his empty glass", BOB, None),
    (592, "Manfred grins innocently, enthusiastically",
     "Close-up, Manfred grinning innocently and enthusiastically", TQ, None),
    # --- S594–S666 slice (Pamela hotel domination / marriage license) ---
    (595, "That evening, Pamela turns up at Manfred's hotel room wearing a strapless black dress, concealing spike-heeled boots and most of the items he bought for her that afternoon",
     "Medium wide, Pamela in strapless black dress at the hotel room door", PAMELA, None),
    (597, "zaps him with a stunner on his way out of the shower",
     "Medium, Pamela stunning Manfred stepping out of the hotel shower", [PAMELA, TQ], None),
    (597, "has him gagged, spread-eagled, and trussed to the bed frame",
     "Wide, Manfred gagged and spread-eagled on the hotel bed frame", TQ, None),
    (598, "She wraps a large rubber pouch full of mildly anesthetic lube around his tumescent genitals",
     "Medium, clinical restraint setup on the hotel bed, lower body obscured by sheet", [PAMELA, TQ], None),
    (598, "clips electrodes to his nipples",
     "Tight insert, electrode clips being attached on the restrained hotel bed", [PAMELA, TQ], None),
    (599, "Before the shower, he removed his goggles",
     "Medium, Manfred's AR goggles set aside on the hotel bathroom counter", TQ, None),
    (600, "She resets them, plugs them into her handheld, and gently eases them on over his eyes",
     "Medium close-up, Pamela resetting goggles and easing them over Manfred's eyes", [PAMELA, TQ], None),
    (601, "There's other apparatus, stuff she ran up on the hotel room's 3D printer",
     "Medium insert, bespoke apparatus from the hotel room 3D printer on the nightstand", None, None),
    (602, "Setup completed, she walks round the bed, inspecting him critically from all angles, figuring out where to begin",
     "Medium wide, Pamela circling the bed inspecting the restrained Manfred", [PAMELA, TQ], None),
    (604, "she rolls socks onto his exposed feet",
     "Tight insert, Pamela rolling socks onto Manfred's exposed feet", [PAMELA, TQ], None),
    (604, "glues his fingertips together",
     "Tight insert, cyanoacrylate gluing Manfred's fingertips together", [PAMELA, TQ], None),
    (605, "Then she switches off the air conditioning",
     "Medium, Pamela switching off the hotel room air conditioning", PAMELA, None),
    (606, "He's twisting and straining, testing the cuffs",
     "Medium, Manfred twisting and straining against the bed cuffs", TQ, None),
    (611, "She leans forward and whispers in his ear",
     "Medium close-up, Pamela leaning forward to whisper in Manfred's ear", [PAMELA, TQ], None),
    (613, "He twitches",
     "Close-up, Manfred twitching on the bed", TQ, None),
    (614, "Mouth gagged, fingers glued",
     "Tight close-up, ball gag and glued fingertips on the restrained Manfred", TQ, None),
    (619, "He's trying to grunt or whimper around the ball gag",
     "Close-up, Manfred trying to grunt around the ball gag", TQ, None),
    (620, "She hikes her skirt up around her waist and climbs onto the bed, straddling him",
     "Medium, Pamela hiking her skirt and straddling Manfred on the bed", [PAMELA, TQ], None),
    (621, "The goggles are replaying scenes she picked up around Cambridge the previous winter – soup kitchen scenes, hospice scenes",
     "POV through goggles, soup kitchen and hospice scenes replaying in HUD", TQ, None),
    (622, "She kneels atop him, whispering in his ear",
     "Medium, Pamela kneeling atop Manfred whispering in his ear", [PAMELA, TQ], None),
    (624, "He's rolling his head from side to side, as if trying to argue",
     "Close-up, Manfred rolling his head side to side against the gag", TQ, None),
    (630, "She leans forward until she can feel his breath in her ear",
     "Medium close-up, Pamela leaning in until she feels his breath", [PAMELA, TQ], None),
    (632, "She reaches down and tears away the gel pouch, exposing his penis: it's stiff as a post from the vasodilators, dripping with gel, numb",
     "Medium, Pamela tearing away the gel pouch on the hotel bed, clinical framing", [PAMELA, TQ], None),
    (633, "Straightening up, she eases herself slowly down on it",
     "Medium, Pamela straightening and easing herself down on the bed", [PAMELA, TQ], None),
    (638, "She rolls off his hips and carefully uses the last of the superglue to gum her labia together",
     "Medium, Pamela rolling off the bed applying superglue, post-scene aftermath", PAMELA, None),
    (647, "she finally relents and loosens the gag, then kisses him tenderly on one cheek",
     "Medium close-up, Pamela loosening the gag and kissing Manfred's cheek", [PAMELA, TQ], None),
    (648, "He swallows, coughs, and looks away",
     "Close-up, Manfred swallowing, coughing, looking away", TQ, None),
    (650, "She taps him on the chest",
     "Medium close-up, Pamela tapping Manfred on the chest", [PAMELA, TQ], None),
    (656, "She slides off the bed and pulls down her dress",
     "Medium, Pamela sliding off the bed and pulling down her dress", PAMELA, None),
    (658, "Leaning over the bed she dribbles acetone onto the fingers of his left hand, then unlocks the cuff",
     "Medium, Pamela dribbling acetone on glued fingers and unlocking a cuff", [PAMELA, TQ], None),
    (659, "She leaves the bottle of solvent conveniently close to hand so he can untangle himself",
     "Medium insert, acetone bottle left within reach on the nightstand", None, None),
    (661, "She's in the doorway when he calls",
     "Medium wide, Pamela paused in the hotel doorway", PAMELA, None),
    (664, "blowing a kiss at him, and then closing the door",
     "Medium, Pamela blowing a kiss and closing the hotel room door", PAMELA, None),
]


def load_units(path: Path) -> list[dict]:
    return list(yaml.safe_load(path.read_text())["units"])


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def ref_list(ref: Ref) -> list[str]:
    if ref is None:
        return []
    if isinstance(ref, list):
        return ref
    return [ref]


def make_prompt(phrase: str, framing: str, unit_text: str) -> str:
    return (
        f"{framing}. 16:9 photoreal cinematic still staging only this line of "
        f"description: \"{norm(phrase)}\". Wider context for continuity: "
        f"{norm(unit_text)} "
        "Summer Amsterdam daylight, grounded realism, no caption text, no logos. "
        f"{SAFE_AREA_BRIEF}"
    )


def build_plates(units: list[dict], lo: int, hi: int) -> dict:
    by_n = {n: u for n, u in enumerate(units, 1)}

    # Stageable = description in range, minus declared exclusions (R-P4).
    stageable = [
        n
        for n, u in by_n.items()
        if lo <= n <= hi and u["bucket"] == "description" and n not in EXCLUSIONS
    ]

    shots_in_range = [s for s in SHOTS if lo <= s[0] <= hi]

    # R-P3 provenance + bucket check.
    errors: list[str] = []
    for unit_n, phrase, _framing, _ref, _reuse in shots_in_range:
        u = by_n.get(unit_n)
        if u is None:
            errors.append(f"S{unit_n}: no such unit")
            continue
        if u["bucket"] != "description":
            errors.append(f"S{unit_n}: bucket={u['bucket']}, shots require description")
        if norm(phrase) not in norm(u["text"]):
            errors.append(
                f"S{unit_n}: stages_phrase not a literal substring of the unit text: "
                f"{phrase!r}"
            )

    # R-P1 coverage.
    covered = {s[0] for s in shots_in_range}
    for n in stageable:
        if n not in covered:
            errors.append(
                f"S{n}: stageable description unit has no shot (R-P1 coverage). "
                f"Add a shot or declare an exclusion with a reason."
            )
    if errors:
        raise SystemExit("plate build FAILED:\n  - " + "\n  - ".join(errors))

    # Plate ids key on the unit and the shot's rank *within that unit*, so
    # adding a shot to S28 cannot renumber S32 and orphan its still. A globally
    # positional id did exactly that once already.
    plates = []
    seen: dict[int, int] = {}
    for unit_n, phrase, framing, ref, reuse in shots_in_range:
        u = by_n[unit_n]
        seen[unit_n] = seen.get(unit_n, 0) + 1
        pid = f"plate_S{unit_n}_{seen[unit_n]}"
        still = f"out/ch01_units_{lo}-{hi}/stills/{pid}.png"
        plates.append(
            {
                "id": pid,
                "source_unit_n": unit_n,
                "source_unit_id": u["id"],
                "bucket": u["bucket"],
                "stages_phrase": norm(phrase),
                "description_text": norm(u["text"]),
                "framing": framing,
                "prompt": make_prompt(phrase, framing, u["text"]),
                "reference_images": ref_list(ref),
                "still_path": still,
                "reuse_of": reuse,
                "generator": "cursor_generate_image",
                "aspect_ratio": "16:9",
            }
        )

    return {
        "package_id": f"ch01_units_{lo}-{hi}_plates",
        "unit_range": [lo, hi],
        "prompt_source": "description_only",
        "derivation_rules": {
            "R-P1": "every stageable description unit gets >=1 shot",
            "R-P2": "units with multiple distinct images decompose into multiple shots",
            "R-P3": "stages_phrase must be a literal substring of the source unit",
            "R-P4": "only declared exclusions may lack coverage",
            "R-P5": "prompts carry the safe-area brief; framing is verified after generation",
        },
        "delivery_contract": {
            "canvas_ar": round(CANVAS_AR, 4),
            "gate": "scripts/validate_plates.py",
            "safe_area_brief": SAFE_AREA_BRIEF,
            "note": (
                "The generator returns 3:2 regardless of the requested aspect, so "
                "the still is cropped to 16:9 on the way into the cut. Plates must "
                "be composed to survive that crop."
            ),
        },
        "character_ref_root": "refs/manfred/",
        "generator": "cursor_generate_image",
        "notes": (
            "Scene prompts use description-bucket text only. Manfred identity from "
            "A5 refs/manfred (GenerateImage / Nano Banana). No Accelerando4 assets. "
            "No external image APIs."
        ),
        "stageable_units": stageable,
        "excluded_units": [
            {"n": n, "id": by_n[n]["id"], "reason": r}
            for n, r in sorted(EXCLUSIONS.items())
            if lo <= n <= hi
        ],
        "plate_count": len(plates),
        "plates": plates,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buckets", type=Path, default=DEFAULT_BUCKETS)
    ap.add_argument("--from", dest="lo", type=int, default=1)
    ap.add_argument("--to", dest="hi", type=int, default=37)
    ap.add_argument(
        "--out", type=Path, default=ROOT / "movie" / "ch01_units_1-37_plates.yaml"
    )
    args = ap.parse_args()

    units = load_units(args.buckets)
    pkg = build_plates(units, args.lo, args.hi)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {args.out} ({pkg['plate_count']} plates)")
    print(f"stageable units covered: {len(pkg['stageable_units'])}")
    for p in pkg["plates"]:
        flag = "reuse" if p["reuse_of"] else "NEW  "
        print(f"  {flag} {p['id']:<16} S{p['source_unit_n']:<3} {p['stages_phrase'][:62]}")


if __name__ == "__main__":
    main()
