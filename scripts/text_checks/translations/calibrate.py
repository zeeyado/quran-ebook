"""Calibration: do the checks find the faults we already know? And a
self-test: does each check fire when a fault of its kind is put into a
clean text on purpose?

usage: python calibrate.py --work <work folder> --out <results folder>
Reads the result tables of run_checks.py; writes calibration.tsv and
selftest.tsv into the results folder.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import TSV, read_json, repo_root  # noqa: E402

ROOT = repo_root()
sys.path.insert(0, str(ROOT / "src"))

import checks as C  # noqa: E402
import run_checks as R  # noqa: E402

csv.field_size_limit(10**8)


def load_tsv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


class Results:
    def __init__(self, out: Path):
        self.t = {}
        for name in ("t1_coverage", "t2_repeats", "t3_witness_shift", "t3b_length_profile_shift",
                     "t4_length", "t5_characters", "t6_footnotes", "t7_edges", "t8_witness_diff"):
            self.t[name] = load_tsv(out / f"{name}.tsv")
        self.idx = defaultdict(list)
        for name, rows in self.t.items():
            for r in rows:
                if "set" in r:
                    ayah = r.get("ayah") or r.get("from_ayah")
                    self.idx[(name, r["set"], r["edition"], ayah)].append(r)
                else:
                    for side in ("first", "second"):
                        st, ed = r[side].split(":", 1)
                        self.idx[(name, r["pair"] + "/" + side, st + ":" + ed, r["ayah"])].append(r)

    def find(self, table: str, set_: str, edition: str, ayah: str, kinds: tuple) -> list[str]:
        rows = self.idx.get((table, set_, edition, ayah), [])
        out = []
        for r in rows:
            kind = r.get("kind") or r.get("class") or ""
            if table == "t4_length":
                kind = "far" if r["far_on_both"] == "yes" else "one_measure"
            if not kinds or any(kind.startswith(k) for k in kinds):
                out.append(f"{kind}" + (f" ({r.get('measure') or r.get('detail') or r.get('z_vs_arabic', '')})"
                                        if (r.get('measure') or r.get('detail') or r.get('z_vs_arabic')) else ""))
        return out

    def count(self, table: str, set_: str, edition: str, kinds: tuple) -> int:
        n = 0
        for r in self.t[table]:
            if r.get("set") == set_ and r.get("edition") == edition and any(
                    (r.get("kind") or "").startswith(k) for k in kinds):
                n += 1
        return n


# (id, fault, [(table, set, edition, ayah, kinds, expect)]) ; expect: "find" or "clean"
CASES = [
    ("C01", "Asad 18:12: a passage of a note spliced into the ayah (QUL 919, raw); repaired by the patch file", [
        ("t4_length", "S1raw", "en-asad", "18:12", ("far",), "find"),
        ("t3_witness_shift", "raw_vs_book/first", "S1raw:en-asad", "18:12", ("longer_in_raw",), "find"),
        ("t3_witness_shift", "book_vs_book/second", "S1:en-asad", "18:12", (), "clean"),
        ("t4_length", "S1", "en-asad", "18:12", (), "clean"),
        ("t4_length", "S3", "en-asad", "18:12", ("far",), "find"),
        ("t3_witness_shift", "book_vs_package/first", "S1:en-asad", "18:12", ("longer_in_package",), "find"),
        ("t4_length", "S2", "en-asad", "18:12", ("far",), "find"),
        ("t3_witness_shift", "base_vs_book/first", "S2:en-asad", "18:12", ("longer_in_base",), "find"),
    ]),
    ("C02", "French 42:3: the ayah's sentence twice (all copies); repaired in the book", [
        ("t2_repeats", "S1raw", "fr-hamidullah", "42:3", ("sentence_twice",), "find"),
        ("t2_repeats", "S1", "fr-hamidullah", "42:3", ("sentence_twice",), "clean"),
        ("t2_repeats", "S3", "fr-qul31", "42:3", ("sentence_twice",), "find"),
        ("t3_witness_shift", "book_vs_package/first", "S1:fr-hamidullah", "42:3", (), "find"),
    ]),
    ("C03", "French 42:4: the sentence of 42:3 appended (Quran.com raw; QUL's 42:4 is whole); repaired in the book", [
        ("t2_repeats", "S1raw", "fr-hamidullah", "42:3", ("sentence_inside_neighbour",), "find"),
        ("t4_length", "S1raw", "fr-hamidullah", "42:4", ("far",), "find"),
        ("t3_witness_shift", "raw_vs_package/first", "S1raw:fr-hamidullah", "42:4", (), "find"),
        ("t2_repeats", "S3", "fr-qul31", "42:3", ("sentence_inside_neighbour",), "clean"),
    ]),
    ("C04", "Hilali-Khan 27:1 cut off (Quran.com raw; QUL whole); repaired in the book", [
        ("t3_witness_shift", "raw_vs_package/first", "S1raw:en-hilali-khan", "27:1", ("longer_in_package",), "find"),
        ("t3_witness_shift", "raw_vs_book/first", "S1raw:en-hilali-khan", "27:1", ("longer_in_book",), "find"),
        ("t4_length", "S1raw", "en-hilali-khan", "27:1", ("far",), "find"),
        ("t3_witness_shift", "base_vs_book/first", "S2:en-hilali-khan", "27:1", ("longer_in_book",), "find"),
    ]),
    ("C05", "German 26:63 cut after its first sentence (Quran.com raw); repaired in the book", [
        ("t3_witness_shift", "raw_vs_package/first", "S1raw:de-bubenheim", "26:63", (), "find"),
        ("t4_length", "S1raw", "de-bubenheim", "26:63", ("far",), "find"),
    ]),
    ("C06", "German Bubenheim: basmala glued to 26:1", [
        ("t7_edges", "S1", "de-bubenheim", "26:1", ("basmala_at_start",), "find"),
        ("t7_edges", "S3", "de-qul27", "26:1", ("basmala_at_start",), "find"),
    ]),
    ("C07", "German Bubenheim typo 38:14 'Al]e'", [
        ("t5_characters", "S1", "de-bubenheim", "38:14", ("bracket_inside_word",), "find"),
    ]),
    ("C08", "German Bubenheim typo 12:6 'lshaq'", [
        ("t5_characters", "S1", "de-bubenheim", "12:6", ("ocr_like_word",), "find"),
    ]),
    ("C09", "Japanese Sato: note numbers in the text, no notes (e.g. 1:5 superscript 1); QUL's copy has no superscripts", [
        ("t5_characters", "S1", "ja-sato", "1:5", ("superscript_digits",), "find"),
        ("t5_characters", "S1", "ja-sato", "*", ("superscript_digits",), "count"),
        ("t5_characters", "S3", "ja-qul218", "1:5", ("superscript_digits",), "clean"),
    ]),
    ("C10a", "Polish Bielawski 3:140: dash decoded twice", [
        ("t5_characters", "S1", "pl-bielawski", "3:140", ("mojibake", "control_char"), "find")]),
    ("C10b", "Polish Bielawski 7:156: quote decoded twice", [
        ("t5_characters", "S1", "pl-bielawski", "7:156", ("mojibake", "control_char"), "find")]),
    ("C10c", "Polish Bielawski 18:94: apostrophe decoded twice", [
        ("t5_characters", "S1", "pl-bielawski", "18:94", ("mojibake", "control_char"), "find")]),
    ("C10d", "Polish Bielawski 56:60: dash decoded twice", [
        ("t5_characters", "S1", "pl-bielawski", "56:60", ("mojibake", "control_char"), "find")]),
    ("C11", "Korean Choi 49:10: control character U+0098", [
        ("t5_characters", "S1", "ko-choi", "49:10", ("control_char",), "find")]),
    ("C12", "Hausa Gumi 59:23: unassigned code point U+0B9B", [
        ("t5_characters", "S1", "ha-gumi", "59:23", ("unassigned", "foreign_script"), "find")]),
    ("C13", "Dari 39:47: private-use character U+F02E", [
        ("t5_characters", "S1", "fa-dari", "39:47", ("private_use",), "find")]),
    ("C14", "Urdu Maududi 28:53 (one of 17): private-use characters, in the notes", [
        ("t6_footnotes", "S1", "ur-maududi", "28:53", ("note_private_use",), "find"),
        ("t6_footnotes", "S1", "ur-maududi", "*", ("note_private_use",), "count")]),
    ("C15a", "Hindi Umari 37:178: stray Arabic fatha", [
        ("t5_characters", "S1", "hi-umari", "37:178", ("foreign_script", "mixed_script_word"), "find")]),
    ("C15b", "Hindi Umari 56:18: stray Arabic fatha", [
        ("t5_characters", "S1", "hi-umari", "56:18", ("foreign_script", "mixed_script_word"), "find")]),
    ("C16", "Maududi (English): U+FFFD in the source (the book shows an em dash, a guess)", [
        ("t5_characters", "S3", "en-maududi", "*", ("replacement_char",), "count"),
        ("t5_characters", "S1raw", "en-maududi", "*", ("replacement_char",), "count"),
        ("t5_characters", "S1", "en-maududi", "*", ("replacement_char",), "count"),
    ]),
    ("C17", "Al-Hilali notes cut (1:6, 2:3, 2:219, 17:1), before the footnote repairs", [
        ("t6_footnotes", "S1raw", "en-hilali-khan", "1:6", ("note_ends_open",), "find"),
        ("t6_footnotes", "S1raw", "en-hilali-khan", "2:3", ("note_ends_open",), "find"),
        ("t6_footnotes", "S1raw", "en-hilali-khan", "2:219", ("note_ends_open",), "find"),
        ("t6_footnotes", "S1raw", "en-hilali-khan", "17:1", ("note_ends_open",), "find"),
    ]),
    ("C18", "Maududi (English): 9 pairs of consecutive notes with the same text", [
        ("t6_footnotes", "S1", "en-maududi", "*", ("same_note_text_as_previous_note",), "count")]),
    ("C19", "Maududi (English) 3:189: a stray fragment ('... All-Powerful. indeed been successful.')", [
        ("t5_characters", "S1", "en-maududi", "3:189", ("lowercase_after_full_stop",), "find")]),
    ("C20", "Saheeh 17:1: an editor's working note in a note ('After Seeing add ftnt:')", [
        ("t6_footnotes", "S1", "en-sahih", "17:1", ("note_ends", "note_tag", "note_entity", "note_mojibake"), "find")]),
    ("C21", "Japanese Sato: typos (e.g. 2:28 doubled kana)", [
        ("t5_characters", "S1", "ja-sato", "2:28", ("ocr_like", "bracket_inside", "mojibake"), "find"),
        ("t7_edges", "S1", "ja-sato", "2:28", (), "find")]),
    ("C22", "Al-Mukhtasar (English, base package) 79:40-41 start with a label remnant '& 41.'", [
        ("t7_edges", "S2", "en-mukhtasar", "79:40", ("label_at_start",), "find")]),
]


def selftests(work: Path) -> list[tuple]:
    """Put one fault of each kind into a copy of a clean text, run the
    check, and see whether it fires at that place."""
    ctx = R.load_ctx(work)
    base = read_json(work / "s1" / "en-sahih.json")["ayahs"]
    orig = {a: v["plain"] for a, v in base.items()}
    cons = read_json(work / "consensus.json")
    res = []

    def run_single(texts, fn):
        ts = C.TextSet("TEST", "en-sahih-test", "en", texts)
        return fn(ts, ctx)

    def has(rows, ayah, kind):
        return any(r[0] == ayah and r[1].startswith(kind) for r in rows)

    # T1
    t = dict(orig); t["2:10"] = ""; del t["2:11"]
    rows = run_single(t, C.t1_coverage)
    res.append(("T1", "empty ayah", "2:10", has(rows, "2:10", "empty")))
    res.append(("T1", "missing ayah", "2:11", has(rows, "2:11", "missing")))
    # T2
    t = dict(orig)
    t["2:12"] = t["2:11"]
    t["5:30"] = t["3:20"]
    t["4:10"] = t["4:10"] + " " + t["4:10"]
    t["6:20"] = t["6:19"] + " " + t["6:20"]
    t["7:31"] = t["7:31"] + " " + t["7:30"].split(".")[0] + "."
    rows = run_single(t, C.t2_repeats)
    res.append(("T2", "same text on the next ayah", "2:11", has(rows, "2:11", "same_text_next_ayah")))
    res.append(("T2", "same text far away, Arabic differs", "3:20", has(rows, "3:20", "same_text_arabic_differs")))
    res.append(("T2", "sentence twice in one ayah", "4:10", has(rows, "4:10", "sentence_twice_in_ayah")))
    res.append(("T2", "an ayah's whole text inside the next", "6:19", has(rows, "6:19", "text_inside_neighbour")))
    res.append(("T2", "a long sentence of 7:30 inside 7:31", "7:30", has(rows, "7:30", "sentence_inside_neighbour")))
    # T3 and T8 against a witness
    wit = C.TextSet("W", "w", "en", dict(orig))
    t = dict(orig)
    for i in range(20, 9, -1):
        t[f"7:{i}"] = orig[f"7:{i - 1}"]
    t["8:5"] = orig["8:5"] + " " + orig["8:6"]
    t["8:6"] = ""
    w = orig["9:30"].split()
    t["9:30"] = " ".join(w[: max(3, len(w) * 2 // 5)])
    t["15:1"] = orig["15:1"].replace("a", "o", 3)
    t["15:2"] = orig["15:2"].replace(",", ";").replace(".", "!")
    book = C.TextSet("B", "b", "en", t)
    t3, t8, classes, _ = C.t3_t8_pair(book, wit, ctx)
    shifted = [r for r in t3 if r[1].startswith("shift") and r[0].startswith("7:")]
    res.append(("T3", "stretch 7:10-7:20 shifted by one", "7:10..7:20", len(shifted) >= 9))
    res.append(("T3", "8:5 holds 8:5 and 8:6", "8:5", has(t3, "8:5", "merge_in_book")))
    res.append(("T3", "9:30 cut to two fifths", "9:30", has(t3, "9:30", "longer_in_witness")))
    res.append(("T8", "letters changed", "15:1", has(t8, "15:1", "letters")))
    res.append(("T8", "punctuation changed only (not a letters row)", "15:2", not has(t8, "15:2", "letters")))
    # T3b: a stretch of 25 ayahs shifted, no witness
    t = dict(orig)
    for i in range(125, 99, -1):
        t[f"2:{i}"] = orig[f"2:{i - 1}"]
    L = C.lengths(C.TextSet("X", "x", "en", t), ctx)
    z = C.centred_log_len(L, ctx)
    rows = C.t3b_profile_shift(z, cons, ctx)
    hits = [r for r in rows if r[0].startswith("2:") and 95 <= int(r[0].split(":")[1]) <= 125]
    res.append(("T3b", "2:100-2:125 shifted by one, no witness", "2:100..2:125", len(hits) > 0))
    strong = [s for s in C.t3b_stretches(hits) if s[3] >= 2]
    res.append(("T3b", "... and it shows as a stretch of two or more windows", "2:100..2:125", len(strong) > 0))
    L0 = C.lengths(C.TextSet("X", "x", "en", dict(orig)), ctx)
    rows0 = C.t3b_profile_shift(C.centred_log_len(L0, ctx), cons, ctx)
    res.append(("T3b", "the same text unshifted gives no window there", "2:100..2:125",
                not any(r[0].startswith("2:") and 95 <= int(r[0].split(":")[1]) <= 125 for r in rows0)))
    # T4
    t = dict(orig)
    t["10:10"] = orig["10:10"] + " " + orig["10:11"] + " " + orig["10:12"] + " " + orig["10:13"]
    t["11:50"] = orig["11:50"].split()[0]
    L = C.lengths(C.TextSet("X", "x", "en", t), ctx)
    zar = C.length_z(L, ctx)
    res.append(("T4", "four ayahs' text in 10:10", "10:10", zar["10:10"] >= C.T4_Z))
    res.append(("T4", "11:50 cut to one word", "11:50", zar["11:50"] <= -C.T4_Z))
    # T5
    t = dict(orig)
    inj = {"12:1": ("replacement_char", "�"), "12:2": ("control_char", "\u0098"),
           "12:3": ("private_use", ""), "12:4": ("unassigned", "஛"),
           "12:5": ("mojibake", "â€”"), "12:6": ("entity", "&quot;"),
           "12:7": ("tag", "<i>"), "12:8": ("superscript_digits", "word¹"),
           "12:9": ("digits_glued_to_word", " Allah1 "), "12:10": ("mixed_script_word", " Alаh "),
           "12:11": ("foreign_script", " َ"), "12:12": ("bracket_inside_word", " Al]e ")}
    for a, (kind, s) in inj.items():
        t[a] = orig[a] + " " + s + " end."
    t["12:13"] = orig["12:13"] + " lsrael"
    rows, _ = run_single(t, C.t5_characters)
    for a, (kind, s) in inj.items():
        res.append(("T5", kind, a, has(rows, a, kind)))
    res.append(("T5", "ocr_like_word (lsrael for Israel)", "12:13", has(rows, "12:13", "ocr_like_word")))
    # T6
    notes = {a: [list(n) for n in v["notes"]] for a, v in base.items()}
    refs = {a: v["refs"] for a, v in base.items()}
    rawn = {a: {str(n[0]): n[2] for n in v["notes"]} for a, v in base.items()}
    a1 = next(a for a in ctx.order if notes.get(a))
    notes[a1][0][2] = ""
    a2 = next(a for a in ctx.order if notes.get(a) and a != a1)
    rawn[a2]["999999999"] = "an orphan note"
    a3 = next(a for a in ctx.order if notes.get(a) and a not in (a1, a2))
    notes[a3][0][2] = notes[a3][0][2] + " �"
    a4 = next(a for a in ctx.order if notes.get(a) and a not in (a1, a2, a3))
    notes[a4][0][2] = notes[a4][0][2].rstrip(".") + ". Guidance is of two kinds:"
    a5 = next(a for a in ctx.order if notes.get(a) and a not in (a1, a2, a3, a4))
    notes[a5][0][2] = notes[a5][0][2].rstrip(".") + " and the"
    a6 = next(a for a in ctx.order if len(notes.get(a) or []) >= 2 and a not in (a1, a2, a3, a4, a5))
    notes[a6][1][2] = notes[a6][0][2]
    ts = C.TextSet("S1", "t", "en", dict(orig), notes=notes, refs=refs)
    raw = C.TextSet("S1raw", "t", "en", dict(orig), notes=rawn)
    rows = C.t6_footnotes(ts, raw, ctx)
    res.append(("T6", "empty note", a1, has(rows, a1, "empty_note")))
    res.append(("T6", "note without a mark", a2, has(rows, a2, "note_without_mark")))
    res.append(("T6", "U+FFFD in a note", a3, has(rows, a3, "note_replacement_char")))
    res.append(("T6", "note cut after a colon", a4, has(rows, a4, "note_ends_open")))
    res.append(("T6", "note cut after a word (info kind)", a5, has(rows, a5, "note_ends_without_punctuation")))
    res.append(("T6", "a note equal to the note before it", a6, has(rows, a6, "same_note_text_as_previous_note")))
    # T7
    t = dict(orig)
    t["13:5"] = "5. " + orig["13:5"]
    t["13:6"] = orig["13:6"] + " (6)"
    t["14:1"] = orig["1:1"] + " " + orig["14:1"]
    t["13:8"] = "& 8. " + orig["13:8"]
    t["13:7"] = orig["13:7"] + " ("
    t["13:43"] = orig["13:43"] + " " + orig["1:1"]
    rows = run_single(t, C.t7_edges)
    res.append(("T7", "own number at the start", "13:5", has(rows, "13:5", "number_at_start")))
    res.append(("T7", "own number at the end", "13:6", has(rows, "13:6", "number_at_end")))
    res.append(("T7", "basmala glued to a first ayah", "14:1", has(rows, "14:1", "basmala_at_start")))
    res.append(("T7", "basmala glued to a last ayah", "13:43", has(rows, "13:43", "basmala_at_end")))
    res.append(("T7", "label at the start", "13:8", has(rows, "13:8", "label_at_start")))
    res.append(("T7", "unbalanced bracket", "13:7", has(rows, "13:7", "unbalanced_brackets")))
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work, out = Path(args.work).resolve(), Path(args.out).resolve()
    res = Results(out)
    cal = TSV(out / "calibration.tsv", ["case", "fault", "table", "set_or_pair", "edition", "ayah",
                                        "expected", "found", "verdict"])
    for cid, fault, probes in CASES:
        for table, st, ed, ayah, kinds, expect in probes:
            if expect == "count":
                n = res.count(table, st, ed, kinds)
                cal.add(cid, fault, table, st, ed, "all", "count", f"{n} ayahs", "count")
                continue
            found = res.find(table, st, ed, ayah, kinds)
            if expect == "find":
                verdict = "caught" if found else "NOT caught"
            else:
                verdict = "clean, as expected" if not found else "flagged (unexpected)"
            cal.add(cid, fault, table, st, ed, ayah, expect, "; ".join(found)[:300], verdict)
    cal.write()
    st = TSV(out / "selftest.tsv", ["check", "fault put in", "where", "fired"])
    n_ok = 0
    rows = selftests(work)
    for check, what, where, ok in rows:
        st.add(check, what, where, "yes" if ok else "NO")
        n_ok += bool(ok)
    st.write()
    print(f"calibration rows: {len(cal.rows)}; self-test: {n_ok} of {len(rows)} fired")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
