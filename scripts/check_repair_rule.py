#!/usr/bin/env python3
"""The rule for repairs of a translation's text, tried on made-up cases and on the repair file.

A repair rests on facts a program can check (src/quran_ebook/repair_rule.py):
the source's own words moved, a text served twice, a second public copy whose
ayah the served text is the start of, a correction the source announced. This
check shows on made-up entries that the rule lets through what it should and
refuses what it should (a refusal counts only after it was seen to refuse),
holds the repair file itself to it, and compares what the file records with
the sources on this machine.

    python scripts/check_repair_rule.py            # the made-up cases, the file, the evidence
    python scripts/check_repair_rule.py --list     # also every entry with its ground and standing

Offline. It reads data/translation_patches.json and data/source_watch.json, and
for the evidence the data cache and the texts bundled here: what is not on
this machine is counted, not judged.
"""
import copy
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quran_ebook import repair_rule as rule  # noqa: E402

passed = failed = 0
NOTES = rule.notes_on_record()
FILE = json.loads((ROOT / "data" / "translation_patches.json").read_text(encoding="utf-8"))
REAL = {k: v for k, v in FILE.items() if not k.startswith("_")}


def check(ok, what):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAILED:", what)


def standing(entries, key):
    return rule.standings(entries, NOTES)[key][0]


def stands(entries, want, *keys):
    got = rule.standings(entries, NOTES)
    return all(got[k][0] == want for k in (keys or entries))


def refused(entries, *keys):
    return stands(entries, "refused", *(keys or entries))


W = {"what": "a second copy", "address": "https://example.org/copy", "read": "2026-01-01"}


def wit(text):
    return {**W, "text": text}


def moved(upstream, fixed, taken_from, witness=None, **more):
    return {"upstream": upstream, "fixed": fixed, "ground": "moved", "from": taken_from,
            "placed_by": "second-copy", "witness": wit(fixed if witness is None else witness), **more}


def second(upstream, fixed, witness=None, **more):
    return {"upstream": upstream, "fixed": fixed, "ground": "second-copy",
            "witness": wit(fixed if witness is None else witness), **more}


# ---------------------------------------------------------------- moved, placed by a second copy
shift = {"9:1:1": moved("Two two.", "One one.", ["1:2"]), "9:1:2": moved("One one.", "Two two.", ["1:1"])}
check(stands(shift, "by-copy"), "moved: two ayahs that hold each other's text rest on the second copy (they are not called proven)")
check(refused({**shift, "9:1:1": moved("Two two.", "One one. Amen.", ["1:2"])}, "9:1:1"),
      "moved: a word that the source has nowhere is refused")
check(refused({**shift, "9:1:1": moved("Two two.", "One, one.", ["1:2"])}, "9:1:1"),
      "moved: a comma of the repairer's own is refused")
check(refused({**shift, "9:1:1": moved("Two two.", "One one.", ["1:2"], "One one.")}, "9:1:1"),
      "moved: a mark that is no plain space between two words is refused")
check(refused({"9:1:1": {**shift["9:1:1"], "from": ["1:7"], "from_texts": {"1:7": "One one."}}}, "9:1:1"),
      "moved: a text taken from an ayah that has no entry (it would keep its text) is refused")
check(refused({**shift, "9:1:1": {**shift["9:1:1"], "from": ["2:2"]}}, "9:1:1"),
      "moved: an ayah of another surah is refused")
check(refused({**shift, "9:1:1": {k: v for k, v in shift["9:1:1"].items() if k != "placed_by"}}, "9:1:1"),
      "moved: an entry that does not say what places the text is refused")
check(refused({"9:1:1": moved("Two two.", "One one.", ["1:2"], "Two two."),
               "9:1:2": moved("One one.", "Two two.", ["1:1"], "One one.")}, "9:1:1"),
      "moved: a second copy that has the texts where the source serves them is refused")
long_a, long_b = "In the first of the two ayahs it says this.", "But the second of them says another thing."
typed = {"9:1:1": moved(long_b, long_a, ["1:2"], "In the first of the two ayas it says this"),
         "9:1:2": moved(long_a, long_b, ["1:1"], "But the secnd of them says another thing")}
check(stands(typed, "by-copy"), "moved: a second copy that types the texts a little otherwise still places them")
check(refused({"9:1:1": moved("Two two.", "One one.", ["1:2"], "None gone."),
               "9:1:2": moved("One one.", "Two two.", ["1:1"], "Zzz.")}, "9:1:1"),
      "moved: a 'second copy' that has neither text is refused")
check(refused({**shift, "9:1:1": {**shift["9:1:1"], "placed_by": "names"}}, "9:1:1"),
      "moved: a text placed by the Arabic's names outside the listed runs is refused")
check(refused({**shift, "9:1:7": moved("Seven, the real text of seven.", "One one.", ["1:2"])}),
      "moved: a served text taken by two entries (a copy) is refused, and with it every moved entry of the surah")
check(refused({**shift, "9:1:8": moved("Eight.", "One one. One one.", ["1:2", "1:2"])}, "9:1:8"),
      "moved: an ayah named twice (its text doubled) is refused")
check(stands({"9:1:1": moved("Two two.", "One one.", ["1:2"]), "9:1:2": moved("One one.", "Three.", ["1:3"]),
              "9:1:3": moved("Three.", "Two two.", ["1:1"])}, "by-copy"), "moved: three ayahs whose texts are turned round")
check(refused({"9:1:1": moved("Two two.", "One one.", ["1:2"]),
               "9:1:2": second("One one.", "One one. And more.")}, "9:1:1"),
      "moved: an entry whose own served text no entry takes is refused (words would be lost)")
check(refused({**shift, "9:1:1": moved("Two two.", "One one.<sup foot_note=3>1</sup>", ["1:2"])}, "9:1:1"),
      "moved: a note mark in a moved text is refused")
check(refused({**shift, "9:1:1": moved("Two two.", "One&#12;one.", ["1:2"], "One one.")}, "9:1:1"),
      "moved: a control character written as a reference is refused")
stays = {"9:1:1": second("One one.", "One one. And more."), "9:1:2": moved("Two two.", "One one.", ["1:1"]),
         "9:1:3": moved("Three.", "Two two.", ["1:2"]), "9:1:4": moved("44.", "Three.", ["1:3"])}
check(refused(stays, "9:1:2"), "moved: a text that also stays at the ayah it is taken from is refused")
more_than_served = {"9:1:1": moved("a b", "P.", ["1:3"]), "9:1:2": moved("b c", "Q.", ["1:4"]),
                    "9:1:3": moved("P.", "a b c", ["1:1", "1:2"]), "9:1:4": moved("Q.", "b", ["1:1"]),
                    "9:1:5": moved("55.", "b", ["1:2"])}
check(refused(more_than_served), "moved: a served word printed more often than it is served is refused (five entries)")

# two ayahs served as one; an ayah's end served at the next ayah
split = {"9:1:1": moved("First part. They said: second part.", "First part.", ["1:1"]),
         "9:1:2": moved("Third.", "They said: second part.", ["1:1"]),
         "9:1:3": moved("44.", "Third.", ["1:2"])}
check(stands(split, "by-copy"), "moved: two ayahs served as one, cut in two; the last ayah of the run held only a label")
check(refused({**split, "9:1:2": moved("Third.", "They said: part.", ["1:1"])}, "9:1:2"),
      "moved: a stretch with a word left out of its middle is refused")
check(refused({"9:1:1": split["9:1:1"]}, "9:1:1"),
      "moved: an ayah that keeps a part of its text while nothing takes the rest (a cut) is refused")
join = {"9:1:1": moved("The ayah's start", "The ayah's start and its end.", ["1:1", "1:2"], "The ayah's beginning and its end."),
        "9:1:2": moved("and its end. The next ayah.", "The next ayah.", ["1:2"], "The next aya.")}
check(stands(join, "by-copy"), "moved: an ayah's end that is served at the next ayah, with a second copy that types both a little otherwise")
check(refused({**join, "9:1:1": {**join["9:1:1"], "from": ["1:2", "1:1"]}}, "9:1:1"),
      "moved: the stretches in another order than the entry says are refused")
check(stands({"9:1:5": moved("With hardship is ease. With hardship is ease.", "With hardship is ease.", ["1:5"]),
              "9:1:6": moved("7.", "With hardship is ease.", ["1:5"])}, "by-copy"),
      "moved: two ayahs with the same wording served as one are cut in two")
check(stands({"9:1:1": moved("Two two.", "One one.", ["1:2"]),
              "9:1:2": moved("One one.", "Then he would would not find a helper.", ["1:3"]),
              "9:1:3": moved("Then he would would not find a helper.", "Two two.", ["1:1"])}, "by-copy"),
      "moved: three texts turned round, one of them with a doubled word")
slow = {"9:1:1": moved(" ".join(["a"] * 60), " ".join(["a"] * 60) + " b", ["1:1", "1:2", "1:3"]),
        "9:1:2": moved(" ".join(["a"] * 60), "x", ["1:1"]), "9:1:3": moved(" ".join(["a"] * 60), "y", ["1:1"])}
began = time.time()
standing(slow, "9:1:1")
check(time.time() - began < 2, "moved: a text of one repeated word does not make the check run long")

# ---------------------------------------------------------------- moved, placed by the names of the Arabic
(run_text, run_surah), (first, last) = next(iter(rule.PLACED_BY_NAMES.items()))


def run_key(ayah):
    return f"{run_text}:{run_surah}:{ayah}"


def named(upstream, fixed, taken_from):
    return {"upstream": upstream, "fixed": fixed, "ground": "moved", "placed_by": "names",
            "from": [f"{run_surah}:{a}" for a in taken_from]}


whole_run = {run_key(a): named(f"T{a + 1}.", f"T{a}.", [a - 1 if a > first else last]) for a in range(first, last + 1)}
whole_run[run_key(last)]["upstream"] = f"T{first}."
check(stands(whole_run, "by-names"),
      "names: a listed run whose texts are turned round by one ayah rests on the names (it is not called proven)")
outside = copy.deepcopy(whole_run)
outside[f"{run_text}:{run_surah}:{last + 19}"] = second("Far.", "Far. More.")
outside[run_key(first + 3)]["from"] = [f"{run_surah}:{last + 19}"]
outside[run_key(first + 3)]["fixed"] = "Far."
check(refused(outside, run_key(first + 3)), "names: a text pulled in from outside the run is refused")
far = copy.deepcopy(whole_run)
far[run_key(first + 8)], far[run_key(first + 18)] = (
    {**far[run_key(first + 8)], "fixed": far[run_key(first + 18)]["fixed"], "from": far[run_key(first + 18)]["from"]},
    {**far[run_key(first + 18)], "fixed": far[run_key(first + 8)]["fixed"], "from": far[run_key(first + 8)]["from"]})
check(refused(far, run_key(first + 8)), "names: two texts of a run exchanged ten ayahs apart are refused")
near = copy.deepcopy(whole_run)
a, b = run_key(first + 8), run_key(first + 9)
near[a], near[b] = ({**near[a], "fixed": near[b]["upstream"], "from": [f"{run_surah}:{first + 9}"]},
                    {**near[b], "fixed": near[a]["upstream"], "from": [f"{run_surah}:{first + 8}"]})
check(refused(near, a), "names: two neighbours of a run exchanged are refused")
ends_only = {run_key(first): named("A1 A2.", "Z1 Z2.", [last]), run_key(last): named("Z1 Z2.", "A1 A2.", [first])}
check(refused(ends_only), "names: a run's two ends exchanged, with nothing turned round between them, are refused")
recut = {run_key(first + 8): named("A1 A2 A3 A4.", "A1 A2", [first + 8]),
         run_key(first + 9): named("B1 B2.", "A3 A4. B1 B2.", [first + 8, first + 9])}
check(refused(recut), "names: a text cut in two at a word the repairer chooses does not rest on the names, and is refused")
real_far = copy.deepcopy(REAL)
if "42:17:40" in real_far and "42:17:60" in real_far:
    real_far["42:17:40"] = {**real_far["42:17:40"], "fixed": real_far["42:17:60"]["fixed"], "from": real_far["42:17:60"]["from"]}
    check(rule.counts(real_far, NOTES)["refused"] > 0,
          "names, on the repair file itself: one entry given another's text and source is refused")

# ---------------------------------------------------------------- doubled
twice = {"9:2:1": {"upstream": "A sentence here. A sentence here.", "fixed": "A sentence here.", "ground": "doubled"}}
check(stands(twice, "proven"), "doubled: one text twice in a row is proven")
check(refused({"9:2:1": {**twice["9:2:1"], "upstream": "A sentence here. A sentence there."}}, "9:2:1"),
      "doubled: two sentences that differ in a word are refused")
check(refused({"9:2:1": {**twice["9:2:1"], "fixed": "A sentence&#12;here."}}, "9:2:1"),
      "doubled: a control character written as a reference, where a book would decode it, is refused")
tail = {"9:2:2": {"upstream": "Enter among them! And enter My garden!", "fixed": "Enter among them!", "ground": "doubled",
                  "from": ["2:3"], "from_texts": {"2:3": "and enter my garden!"}}}
check(stands(tail, "proven"), "doubled: the next ayah's whole text at the ayah's end, capitals aside, is proven")
part = {"9:2:2": {**tail["9:2:2"], "upstream": "Enter among them! Enter My garden!"}}
check(refused(part, "9:2:2"), "doubled: the next ayah's text but for a word fits no kind, and is refused")
check(refused({"9:2:2": {**part["9:2:2"], "owner": {"words": "keep it", "day": "2026-12-08"}}}, "9:2:2"),
      "the same entry with an 'owner' is refused: only the entries the rule names can be kept on the owner's word")
check(refused({"9:2:2": {**tail["9:2:2"], "from_texts": {"2:3": "And then enter into My garden!"}}}, "9:2:2"),
      "doubled: an end that the next ayah words otherwise is refused")
check(refused({"9:2:2": {**tail["9:2:2"], "from": ["2:9"], "from_texts": {"2:9": "And enter My garden!"}}}, "9:2:2"),
      "doubled: an ayah that is not the one before or after is refused")
check(refused({"9:2:2": {"upstream": "One. Odd words. Two.", "fixed": "One. Two.", "ground": "doubled",
                         "from": ["2:3"], "from_texts": {"2:3": "Odd words."}}}, "9:2:2"),
      "doubled: words taken out of the middle of an ayah are refused")
check(refused({"9:2:2": tail["9:2:2"],
               "9:2:3": {"upstream": "Something else is served at three. Something else is served at three.",
                         "fixed": "Something else is served at three.", "ground": "doubled"}}, "9:2:2"),
      "doubled: a recorded text for a neighbour that has an entry of its own is not used")
check(refused({"9:2:5": {"upstream": "P words. Q words.", "fixed": "P words.", "ground": "doubled", "from": ["2:6"]},
               "9:2:6": {"upstream": "Q words. P words.", "fixed": "Q words.", "ground": "doubled", "from": ["2:5"]}}),
      "doubled: two entries that would prove each other are refused")
check(refused({"9:2:4": {"upstream": "He said: “Go.” ***", "fixed": "He said: “Go.”", "ground": "doubled",
                         "from": ["2:5"], "from_texts": {"2:5": "…"}}}, "9:2:4"),
      "doubled: a cut that holds no letter is refused")

# ---------------------------------------------------------------- second copy
whole = {"9:3:1": second("It stops in the", "It stops in the middle.")}
check(stands(whole, "by-copy"), "second copy: a served text that is the start of the witness's ayah rests on the second copy")
check(refused({"9:3:1": second("It stops in the", "It stops in the middle!", "It stops in the middle.")}, "9:3:1"),
      "second copy: another mark at the end than the witness has is refused")
check(refused({"9:3:1": second("It stops in the", "It stops in themiddle.", "It stops in the middle.")}, "9:3:1"),
      "second copy: the witness's end put in without the witness's space before it is refused")
check(refused({"9:3:1": second("It stops in the", "It stops in the&#12;middle.", "It stops in the middle.")}, "9:3:1"),
      "second copy: a control character written as a reference is refused")
put = {"9:3:2": second("He said to Musa: “Strike the sea.", "He said to Musa: “Strike the sea.” So it parted.",
                       'He said to Mūsā: "Strike the sea.” So it parted.')}
check(stands(put, "by-copy"), "second copy: the witness's end put in, the rest in the served text's own typing")
check(refused({"9:3:2": {**put["9:3:2"], "fixed": "He said to Musa: “Strike the sea.” Then it parted."}}, "9:3:2"),
      "second copy: a word that the witness does not have is refused")
check(refused({"9:3:2": {**put["9:3:2"], "fixed": "He said to Musa: “Strike the sea. ” So it parted."}}, "9:3:2"),
      "second copy: a space at the join that the witness does not have is refused")
check(refused({"9:3:2": {k: v for k, v in put["9:3:2"].items() if k != "witness"}}, "9:3:2"),
      "second copy: an entry without its witness is refused")
check(refused({"9:3:2": {**put["9:3:2"], "witness": {**W, "read": "2026-13-45", "text": put["9:3:2"]["witness"]["text"]}}}, "9:3:2"),
      "second copy: a witness whose day is no day is refused")
for n, (up, fx, w) in enumerate([
        ("And God said to them", "And God said to them.", "Unrelated words about them."),
        ("He told Moses to strike the sea.", "He told Moses to strike the sea. and it parted.",
         "We inspired Moses: Strike with your staff the sea, and it parted."),
        ("And", "And so it parted.", "We struck the sea. And so it parted.")]):
    check(refused({"9:3:9": second(up, fx, w)}, "9:3:9"),
          f"second copy: a witness that is another text but ends the same way is refused ({n + 1})")
check(refused({"9:3:3": second("They were told and they left.", "They were told to go and they left.")}, "9:3:3"),
      "second copy: words the witness has INSIDE the ayah and the served text lacks are refused (which copy is right is a reading)")
check(refused({"9:3:4": second("Ha. Min.", "Ha. Mim.")}, "9:3:4"),
      "second copy: one word that the two copies write otherwise is refused")
more = {"9:3:5": second("The ayah. And a piece more.", "The ayah.")}
check(refused(more, "9:3:5"), "second copy: a stretch that the served text has more than the witness is refused")
check(refused({"9:3:5": {**more["9:3:5"], "waits": "nothing shows which copy is right"}}, "9:3:5"),
      "an entry that fits no kind cannot be made to wait: only the entries the rule names can")
hole = {"9:3:6": second("Text of seven.", "Text of six, from the witness"), "9:3:7": moved("44.", "Text of seven.", ["3:6"])}
check(stands(hole, "by-copy", "9:3:6"), "second copy: an ayah whose whole served text another entry moves away is filled from the same second copy")
check(refused({"9:3:6": hole["9:3:6"]}, "9:3:6"), "second copy: the same ayah without that move is refused")
other_copy = copy.deepcopy(hole)
other_copy["9:3:6"]["witness"] = {**W, "what": "a copy of another translation", "text": other_copy["9:3:6"]["fixed"]}
check(refused(other_copy, "9:3:6"), "second copy: an emptied ayah filled from ANOTHER copy than the one that places the move is refused")
check(refused({"9:3:1": second("He said: ", "He said: &quotGo to the sea,&quot and they went.",
                               'He said: "Go to the sea," and they went.')}, "9:3:1"),
      "a character reference that a book would not decode does not pass for the character")
check(refused({"9:3:1": second("It stops in the", "It stops in the\x1fmiddle.", "It stops in the middle.")}, "9:3:1"),
      "a control character in the new text is refused")
check(refused({"9:3:1": second("It stops<sup foot_note=7>1</sup> in the", "It stops in the middle.<sup foot_note=7>1</sup>",
                               "It stops in the middle.")}, "9:3:1"), "a note mark moved to another place of the ayah is refused")
check(stands({"9:3:1": second("It stops<sup foot_note=7>1</sup> in the", "It stops<sup foot_note=7>1</sup> in the middle.",
                              "It stops in the middle.")}, "by-copy"), "a note mark that stays where the served text has it is let through")
check(refused({"9:3:1": second("It stops in the", "It stops in the middle.<sup foot_note=1>1</sup>", "It stops in the middle.")}, "9:3:1"),
      "a note mark that the served text does not have is refused")

# ---------------------------------------------------------------- announced
on_record = next(((n, note) for n, note in sorted(NOTES.get("qul", {}).items())
                  if re.search(r"ayah \d+:\d+", note.get("title") or "") and "quran_api:" in (note.get("ours") or "")), None)
check(on_record is not None, "a note of a source that names an ayah of one of our texts is on record")
if on_record:
    n, note = on_record
    place = re.search(r"ayah (\d+:\d+)", note["title"]).group(1)
    text = re.search(r"quran_api:(\d+)", note["ours"]).group(1)
    key = f"{text}:{place}"
    said = {key: {"upstream": "the All-Mercifol", "fixed": "the All-Merciful", "ground": "announced",
                  "announcement": {"place": "qul", "n": n}, "witness": wit("the All-Merciful")}}
    check(stands(said, "proven"), "announced: the source's note names this ayah of this text, and its corrected ayah is the new text")
    check(refused({key: {**said[key], "announcement": {"place": "qul", "n": 999999}}}, key), "announced: a note that is not on record is refused")
    check(refused({key: {**said[key], "fixed": "the Most Merciful"}}, key), "announced: another correction than the source's own is refused")
    check(refused({f"{text}:99:99": said[key]}, f"{text}:99:99"), "announced: a note about another ayah is refused")
    check(refused({f"9{text}:{place}": said[key]}, f"9{text}:{place}"), "announced: a note about another text is refused")
    check(refused({key: {**said[key], "announcement": {"place": "nowhere", "n": n}}}, key), "announced: a place that keeps no notes is refused")
    check(rule.judge(key, said[key], said, {"qul": {n}})[0] == "refused", "announced: notes handed over in a form that is no record are refused, without a crash")

# ---------------------------------------------------------------- every entry, and the two named lists
check(refused({"9:5:1": {"upstream": "A.", "fixed": "B."}}, "9:5:1"), "an entry without a ground is refused")
check(refused({"9:5:1": {"upstream": "A.", "fixed": "B.", "ground": "a reading"}}, "9:5:1"), "a ground of another kind is refused")
check(refused({"9:5:1": {"upstream": "A  b.", "fixed": "A b.", "ground": "doubled"}}, "9:5:1"), "a repair that changes nothing is refused")
for bad in ("nocolons", "9:1:x", "9:1:", "9:3:01", "9:0:1"):
    with_bad = {**shift, bad: shift["9:1:1"]}
    check(refused(with_bad, bad) and stands(with_bad, "by-copy", "9:1:1", "9:1:2"),
          f"a key that is no place ({bad}) is refused, and the entries beside it stand")
check(refused({**shift, "9:1:2": {**shift["9:1:2"], "witness": "a string"}}, "9:1:2"), "a witness that is no record is refused, without a crash")
for key in sorted(rule.WAITING):
    check(key in REAL and standing(REAL, key) == "waits", f"the entry {key} waits for the owner's word")
for key in sorted(rule.OWNER_KEPT):
    check(key in REAL and standing(REAL, key) == "owner", f"the entry {key} is kept on the owner's word")
a_kept = sorted(rule.OWNER_KEPT)[0]
if a_kept in REAL:
    check(refused({**REAL, a_kept: {**REAL[a_kept], "fixed": REAL[a_kept]["fixed"] + " "}}, a_kept),
          "a kept entry stands byte for byte: a space added to its text is refused")
    check(refused({**REAL, a_kept: {**REAL[a_kept], "fixed": REAL[a_kept]["fixed"] + "\udc80"}}, a_kept),
          "a kept entry with a character that is no character is refused, without a crash")
    check(refused({**REAL, a_kept: {**REAL[a_kept], "owner": {"words": "keep", "day": "0000-99-99"}}}, a_kept),
          "the owner's word with a day that is no day is refused")
    check(refused({**REAL, a_kept: {**REAL[a_kept], "waits": "x"}}, a_kept), "an entry with 'owner' and 'waits' is refused")
# No entry of the file waits since the owner ruled on the eight that did (2026-12-08). The standing is still the
# rule's: it is tried on a made-up entry that the rule's own list names for the length of these cases, through the
# path a real one takes.
made = {"9:3:5": {**more["9:3:5"], "waits": "nothing shows which copy is right"}}
rule.WAITING["9:3:5"] = rule.pin(made["9:3:5"])
try:
    check(stands(made, "waits"), "an entry the rule names as waiting, with its two texts as pinned, waits")
    check(list(rule.waiting(made, NOTES)) == ["9:3:5"], "the list of waiting entries, which the gate prints, names it")
    check(refused({"9:3:5": {**made["9:3:5"], "fixed": made["9:3:5"]["fixed"] + " "}}, "9:3:5"),
          "a waiting entry stands byte for byte: a space added to its text is refused")
    check(refused({"9:3:5": {**made["9:3:5"], "waits": " "}}, "9:3:5"), "a 'waits' that says nothing is refused")
    kept_in_the_file_alone = {k: v for k, v in made["9:3:5"].items() if k != "waits"}
    kept_in_the_file_alone["owner"] = {"words": "keep", "day": "2026-12-08"}
    check(refused({"9:3:5": kept_in_the_file_alone}, "9:3:5"),
          "a waiting entry does not become a kept one in the file alone: the rule's list of kept entries must name it")
finally:
    del rule.WAITING["9:3:5"]
check(refused(made, "9:3:5"), "without its name in the rule's list the same entry is refused again")
try:
    rule.require({"9:5:1": {"upstream": "A.", "fixed": "B."}}, NOTES)
    check(False, "the loader's stop is raised")
except rule.RepairRuleError as err:
    check("9:5:1" in str(err), "the loader's stop names the entry")

# ---------------------------------------------------------------- the loader itself
from quran_ebook.data import quran_api  # noqa: E402

kept_file = quran_api._translation_patches


def loads(entries, served):
    """What the loader gives for a made-up surah, or the stop it raises."""
    quran_api._translation_patches = dict(entries)
    try:
        return [v["text"] for v in quran_api._apply_translation_patches(9, 1, [{"text": t} for t in served])]
    except rule.RepairRuleError as err:
        return err
    finally:
        quran_api._translation_patches = kept_file


check(loads(shift, ["Two two.", "One one."]) == ["One one.", "Two two."], "the loader applies two entries that fit")
check(isinstance(loads(shift, ["Two two.", "Something else."]), rule.RepairRuleError),
      "the loader stops when ONE of two entries no longer fits (it does not leave the surah half repaired)")
check(isinstance(loads({"9:1:9": shift["9:1:1"]}, ["Two two.", "One one."]), rule.RepairRuleError),
      "the loader stops at an entry for an ayah that the surah does not have")
check(loads(shift, ["One one.", "Two two."]) == ["One one.", "Two two."], "the loader leaves a surah alone that the source has repaired itself")
half = {"9:1:1": moved("Start. End words.", "Start.", ["1:1"]), "9:1:2": moved("Two.", "End words. Two.", ["1:1", "1:2"])}
check(isinstance(loads(half, ["Start.", "Two.", "End words."]), rule.RepairRuleError),
      "the loader stops when the source has repaired one ayah of a surah and not the ayahs that rest on it")

# ---------------------------------------------------------------- the evidence layer
def evidence_of(key, **witness):
    entry = copy.deepcopy(REAL[key])
    entry["witness"] = {**entry["witness"], **witness}
    return rule.evidence({key: entry}, ROOT)[1]


with_witness = next((k for k, e in REAL.items() if "by_range?from=" in e.get("witness", {}).get("address", "")), None)
check(with_witness is not None, "an entry with a witness at a public address is on file")
if with_witness:
    place = rule.place_of(with_witness)[1]
    check(bool(evidence_of(with_witness, address="https://example.org/another/place")),
          "the evidence: a witness at an address the check cannot read is not let through")
    check(bool(evidence_of(with_witness, address=REAL[with_witness]["witness"]["address"].replace(place, "99:1"))),
          "the evidence: a witness whose address names another ayah is not let through")
    on_machine = not rule.evidence({with_witness: REAL[with_witness]}, ROOT)[1] and any(
        "as recorded" in what for what in rule.evidence({with_witness: REAL[with_witness]}, ROOT)[0])
    if on_machine:
        check(bool(evidence_of(with_witness, text=REAL[with_witness]["witness"]["text"] + " and words of another")),
              "the evidence: a witness text that the copy on this machine does not have is not let through")
        check(bool(evidence_of(with_witness, read="2001-01-01", text="words of another")),
              "the evidence: another day given for the witness does not spare it the comparison")
check(rule.evidence({"9:1:1": {"upstream": "A.", "fixed": "B.", "from_texts": {"1:2": 5}, "witness": {"address": None, "text": "x"}}}, ROOT)[1] != [],
      "the evidence: a record that is no text is not let through, without a crash")

print(f"the rule on made-up cases: {passed} passed, {failed} failed")

# ---------------------------------------------------------------- the repair file
stand = rule.standings(FILE, NOTES)
for key, (how, reasons) in stand.items():
    for why in reasons:
        print(f"REFUSED {key}: {why}")
if "--list" in sys.argv:
    for key, (how, _why) in stand.items():
        entry = FILE[key]
        where = ", ".join(entry.get("from", [])) or entry.get("witness", {}).get("what", "")
        print(f"  {key:22} {entry.get('ground', '?'):12} {how:8} {where[:80]}")
count = rule.counts(FILE, NOTES)
print(f"the repair file: {len(stand)} entries: {count['proven']} proven by program; {count['by-copy']} resting on a second "
      f"copy and {count['by-names']} on the names and numbers of the Arabic (words and facts checked by program); "
      f"{count['owner']} kept on the owner's word, {count['waits']} wait for it; {count['refused']} refused")
for key, why in rule.waiting(FILE, NOTES).items():
    print(f"  waits: {key}  {FILE[key]['edition']}: {why}")

# ---------------------------------------------------------------- what the file records, against the sources
compared, wrong = rule.evidence(FILE, ROOT)
print("the recorded texts against the sources on this machine:")
for what, n in sorted(compared.items()):
    print(f"  {n:4} {what}")
for line in wrong:
    print(f"NOT AS RECORDED {line}")
if failed or count["refused"] or wrong:
    print("REPAIR RULE CHECK FAILED")
    sys.exit(1)
print("REPAIR RULE CHECK PASSED")
