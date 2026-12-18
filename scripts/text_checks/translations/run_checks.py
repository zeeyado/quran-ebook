"""Run every check on every set and write the result tables.

usage: python run_checks.py --work <folder written by load_sets.py> --out <results folder>

Sets: S1 (book, repairs applied), S1raw (book's source before repairs),
S2 (base text package as published), S3 (203 translation packages),
S3raw (their raw inputs: T1 and raw counts only; the package is the same
text with markup taken out).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import TSV, cut, median, mad_scale, read_json, repo_root  # noqa: E402

ROOT = repo_root()
sys.path.insert(0, str(ROOT / "src"))

import checks as C  # noqa: E402
from load_sets import raw_plain  # noqa: E402

PKG_DIR = ROOT / "output" / "text_data" / "translations"
CACHE = ROOT / ".cache"
# The usual length of every ayah across some two hundred editions (the
# median of each edition's centred log length). T3b and T4 measure an
# edition against it. Kept as a file, so that the checks give the same
# answer on a machine that has none of those editions; made again with
# --write-profile where they are all there.
PROFILE = ROOT / "data" / "ayah_length_profile.json"


def packages() -> list[dict]:
    """The translation packages built here, when there are any."""
    index = PKG_DIR / "index.json"
    return read_json(index) if index.exists() else []

T2_STRONG = {"same_text_next_ayah", "same_text_arabic_differs", "same_text_many",
             "text_inside_neighbour", "near_same_text_next_ayah", "sentence_twice_in_ayah",
             "sentence_inside_neighbour"}
T5_GROUPS = {
    "bad_chars": {"replacement_char", "control_char", "private_use", "unassigned", "surrogate",
                  "noncharacter", "bidi_control", "format_char"},
    "markup": {"tag", "entity", "mojibake", "escape_sequence"},
    "script": {"foreign_script", "mixed_script_word"},
    "note_numbers": {"superscript_digits", "digits_glued_to_word"},
    "typo_like": {"bracket_inside_word", "ocr_like_word", "lowercase_after_full_stop"},
    "info": {"format_info", "arabic_presentation_form", "latin_ligature", "bracketed_number"},
}
T7_STRONG = {"number_at_start", "number_at_end", "label_at_start", "basmala_at_start",
             "basmala_at_end", "unbalanced_brackets", "ends_with_colon"}
T6_INFO = {"note_ends_without_punctuation", "same_note_text_elsewhere", "note_format_info",
           "note_arabic_presentation_form"}
T3_MISPLACED = ("shift", "merge")


def t3_group(kind: str) -> str:
    if kind.startswith(T3_MISPLACED):
        return "misplaced"
    if kind.startswith("longer_in"):
        return "note_text" if kind.endswith("_note_text") else "longer"
    return "differs"


def edition_id_s1(meta: dict) -> str:
    if meta["source"] in ("quran_api", "qul"):
        return f"id{meta['resource_id']}"
    if meta["source"] == "qul_tafsir":
        return f"tafsir{meta['resource_id']}"
    return meta["label"]


S2_TO_ID = {"en-sahih": "id20", "en-haleem": "id85", "en-hilali-khan": "id203",
            "en-maududi": "id95", "en-asad": "id919", "en-khattab": "en-khattab",
            "en-mukhtasar": "tafsir171"}


def write_json_lens(work: Path, lens: dict, zc: dict, cons: dict) -> None:
    """Keep the consensus length profile for the self-test (calibrate.py)."""
    from common import write_json
    write_json(work / "consensus.json", cons)


def load_ctx(work: Path) -> C.Ctx:
    ar = read_json(work / "arabic.json")
    counts = ar["counts"]
    order = [f"{s}:{a}" for s, n in enumerate(counts, 1) for a in range(1, n + 1)]
    return C.Ctx(order=order, counts=counts, arabic=ar["text"])


def iter_sets(work: Path, with_s3raw: bool = True):
    """Yield (TextSet, meta) for S1, S1raw, S2, S3, S3raw."""
    for p in sorted((work / "s1").glob("*.json")):
        d = read_json(p)
        m = d["meta"]
        ay = d["ayahs"]
        yield C.TextSet("S1", m["label"], m["lang"], {a: v["plain"] for a, v in ay.items()},
                        notes={a: v["notes"] for a, v in ay.items()},
                        refs={a: v["refs"] for a, v in ay.items()}), m
    for p in sorted((work / "s1raw").glob("*.json")):
        d = read_json(p)
        m = d["meta"]
        ay = d["ayahs"]
        yield C.TextSet("S1raw", m["label"], m["lang"], {a: v["plain"] for a, v in ay.items()},
                        notes={a: v["foot_notes"] for a, v in ay.items()},
                        raw={a: v["raw"] for a, v in ay.items()}), m
    for p in sorted((work / "s2").glob("*.json")):
        d = read_json(p)
        m = d["meta"]
        yield C.TextSet("S2", m["trans_id"], m["lang"], {a: v["plain"] for a, v in d["ayahs"].items()}), m
    for e in packages():
        db = PKG_DIR / e["filename"]
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        texts = {f"{s}:{a}": t for s, a, t in con.execute("select surah, ayah, text from translation")}
        con.close()
        yield C.TextSet("S3", e["trans_id"], e["lang"], texts), e
        if not with_s3raw:
            continue
        raw = read_json(CACHE / f"qul_trans_full_{e['qul_id']}.json")["value"]["rows"]
        rtexts = {f"{s}:{a}": raw_plain(t) for s, a, t in raw}
        yield C.TextSet("S3raw", e["trans_id"], e["lang"], rtexts,
                        raw={f"{s}:{a}": t for s, a, t in raw}), e


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--write-profile", action="store_true",
                    help="make the kept length profile again from the editions on this machine "
                         "(needs the translation packages), and use it")
    args = ap.parse_args()
    work, out = Path(args.work).resolve(), Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    t_start = time.time()
    ctx = load_ctx(work)
    s1_eds = read_json(work / "s1_editions.json")

    tsv = {
        "t1": TSV(out / "t1_coverage.tsv", ["set", "edition", "ayah", "kind", "text"]),
        "t2": TSV(out / "t2_repeats.tsv", ["set", "edition", "ayah", "kind", "other_ayah", "measure", "text"]),
        "t4": TSV(out / "t4_length.tsv", ["set", "edition", "ayah", "z_vs_arabic", "z_vs_other_editions",
                                           "letters", "arabic_letters", "far_on_both", "text"]),
        "t5": TSV(out / "t5_characters.tsv", ["set", "edition", "ayah", "kind", "detail", "context"]),
        "t6": TSV(out / "t6_footnotes.tsv", ["set", "edition", "ayah", "kind", "note_id", "measure", "text"]),
        "t7": TSV(out / "t7_edges.tsv", ["set", "edition", "ayah", "kind", "measure", "text"]),
        "t3b": TSV(out / "t3b_length_profile_shift.tsv", ["set", "edition", "from_ayah", "to_ayah", "kind", "measure"]),
        "t3bs": TSV(out / "t3b_stretches.tsv", ["set", "edition", "from_ayah", "to_ayah", "kind", "windows",
                                                "signal"]),
        "t3": TSV(out / "t3_witness_shift.tsv", ["pair", "first", "second", "ayah", "kind", "measure",
                                                  "first_text", "second_text"]),
        "t8": TSV(out / "t8_witness_diff.tsv", ["pair", "first", "second", "ayah", "class", "similarity",
                                                 "first_text", "second_text"]),
        "t8s": TSV(out / "t8_summary.tsv", ["pair", "first", "second", "identical", "unicode_form", "spacing",
                                             "punctuation_or_format", "case", "marks", "digits",
                                             "inside_brackets_only", "letters",
                                             "first_empty", "second_empty", "median_similarity_letters",
                                             "t3_misplaced", "t3_longer", "t3_note_text", "t3_differs",
                                             "top_replacements"]),
        "prof": TSV(out / "script_profile.tsv", ["set", "edition", "main_scripts", "foreign_scripts_ayahs",
                                                 "raw_char_references"]),
    }
    counts: dict[tuple[str, str], Counter] = defaultdict(Counter)   # (set, edition) -> check counts
    lens: dict[tuple[str, str], dict] = {}
    texts_keep: dict[tuple[str, str], C.TextSet] = {}
    s1raw_by_label: dict[str, C.TextSet] = {}
    meta_by: dict[tuple[str, str], dict] = {}
    needed_for_pairs = set()

    # which texts are compared later (kept in memory)
    pkg_by_qul = {e["qul_id"]: e["trans_id"] for e in packages()}
    if not pkg_by_qul:
        print(f"  no translation packages in {PKG_DIR.relative_to(ROOT)}: the sets S3 and the "
              "comparisons of a book with its package are left out", flush=True)
    pairs = []
    for lab, m in s1_eds.items():
        if m["source"] in ("quran_api", "qul") and m["resource_id"] in pkg_by_qul:
            pairs.append(("book_vs_package", ("S1", lab), ("S3", pkg_by_qul[m["resource_id"]])))
            pairs.append(("raw_vs_package", ("S1raw", lab), ("S3", pkg_by_qul[m["resource_id"]])))
    pairs += [
        ("book_vs_book", ("S1", "en-asad-fn"), ("S1", "en-asad")),
        ("book_vs_book", ("S1", "en-khattab-fn"), ("S1", "en-khattab")),
        ("book_vs_other_copy", ("S1", "ms-basmeih"), ("S3", "ms-qul784")),
        ("book_vs_other_copy", ("S1", "ff-ruwwad"), ("S3", "ff-qul800")),
        # the books' Spanish from the publishers' own site, against QUL's copy of the same work
        ("book_vs_other_copy", ("S1", "es-garcia"), ("S3", "es-qul83")),
    ]
    for tid in ("en-sahih", "en-haleem", "en-hilali-khan", "en-maududi", "en-asad", "en-khattab"):
        pairs.append(("base_vs_book", ("S2", tid), ("S1", tid)))
    for lab in s1_eds:
        pairs.append(("raw_vs_book", ("S1raw", lab), ("S1", lab)))
    for _, x, y in pairs:
        needed_for_pairs.update([x, y])

    # pass 1: lengths of every set, for the consensus of T4 and T3b
    for ts, meta in iter_sets(work, with_s3raw=False):
        lens[(ts.set, ts.edition)] = C.lengths(ts, ctx)
    ref_keys = [k for k in lens if k[0] == "S3" and len(lens[k]) >= 6000]
    ref_keys += [("S1", lab) for lab, m in s1_eds.items()
                 if not m["tafsir_style"] and not (m["source"] in ("quran_api", "qul")
                                                   and m["resource_id"] in pkg_by_qul)]
    zc = {k: C.centred_log_len(lens[k], ctx) for k in lens}
    if args.write_profile:
        if len(ref_keys) < 150:
            raise SystemExit(f"--write-profile needs the translation packages: only {len(ref_keys)} "
                             "editions to take the usual lengths from")
        cons = {a: median([zc[k][a] for k in ref_keys if a in zc[k]]) for a in ctx.order}
        PROFILE.write_text(json.dumps({
            "_about": "The usual length of every ayah in translation: per ayah, the median over "
                      f"{len(ref_keys)} editions of the edition's centred log length (letters; "
                      "median and MAD within the edition). Made by scripts/text_checks/"
                      "translations/run_checks.py --write-profile; the checks T3b and T4 "
                      "measure an edition against it.",
            "editions": len(ref_keys),
            "profile": cons}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        profile_from = f"{len(ref_keys)} editions, written to {PROFILE.relative_to(ROOT)}"
    elif PROFILE.exists():
        kept = read_json(PROFILE)
        cons = kept["profile"]
        profile_from = f"the kept profile ({kept['editions']} editions)"
    else:
        raise SystemExit(f"no {PROFILE.relative_to(ROOT)}: make it with --write-profile "
                         "on a machine that has the translation packages")
    print(f"  pass 1: lengths of {len(lens)} sets; usual lengths from {profile_from}, "
          f"{time.time() - t_start:.0f}s", flush=True)

    n_sets = 0
    for ts, meta in iter_sets(work):
        n_sets += 1
        key = (ts.set, ts.edition)
        meta_by[key] = meta
        if ts.set == "S3raw":
            # raw inputs: coverage, and what the package's cleaning removes
            for a, kind, text in C.t1_coverage(ts, ctx):
                tsv["t1"].add(ts.set, ts.edition, a, kind, text)
                counts[key]["T1"] += 1
            counts[key]["raw_char_refs"] = C.raw_entity_count(ts)
            counts[key]["raw_note_markers"] = sum(t.count("<sup") for t in ts.raw.values() if t)
            tsv["prof"].add(ts.set, ts.edition, "", "", counts[key]["raw_char_refs"])
            continue
        for a, kind, text in C.t1_coverage(ts, ctx):
            tsv["t1"].add(ts.set, ts.edition, a, kind, text)
            counts[key]["T1"] += 1
        for a, kind, other, measure, text in C.t2_repeats(ts, ctx):
            tsv["t2"].add(ts.set, ts.edition, a, kind, other, measure, text)
            counts[key]["T2" if kind in T2_STRONG else "T2_info"] += 1
        rows5, summ = C.t5_characters(ts, ctx)
        for a, kind, detail, context in rows5:
            tsv["t5"].add(ts.set, ts.edition, a, kind, detail, context)
            grp = next((g for g, ks in T5_GROUPS.items() if kind in ks), "other")
            counts[key]["T5_" + grp] += 1
        tsv["prof"].add(ts.set, ts.edition, summ["main_scripts"], summ["foreign_scripts"],
                        C.raw_entity_count(ts) if ts.raw else "")
        if ts.set == "S1raw":
            counts[key]["raw_char_refs"] = C.raw_entity_count(ts)
            s1raw_by_label[ts.edition] = ts
            for a, kind, nid, measure, text in C.t6_raw_notes(ts, ctx):
                tsv["t6"].add(ts.set, ts.edition, a, kind, nid, measure, text)
                counts[key]["T6_info" if kind in T6_INFO else "T6"] += 1
        for a, kind, measure, text in C.t7_edges(ts, ctx):
            tsv["t7"].add(ts.set, ts.edition, a, kind, measure, text)
            counts[key]["T7" if kind in T7_STRONG else "T7_info"] += 1
        # T4 and T3b: lengths against the Arabic and against the other editions
        L = lens[key]
        zar = C.length_z(L, ctx)
        z = zc[key]
        resid = {a: z[a] - cons[a] for a in z}
        vals = list(resid.values())
        med = median(vals)
        scale = mad_scale(vals, med) or 1e-9
        zcon = {a: (r - med) / scale for a, r in resid.items()}
        for a in ctx.order:
            if a not in zar:
                continue
            x, y = zar[a], zcon.get(a, 0.0)
            if abs(x) >= C.T4_Z or abs(y) >= C.T4_Z:
                far = "yes" if (abs(x) >= C.T4_Z and abs(y) >= C.T4_Z and x * y > 0) else "no"
                tsv["t4"].add(ts.set, ts.edition, a, f"{x:+.1f}", f"{y:+.1f}", L.get(a, 0),
                              ctx.alen[a], far, cut(ts.texts.get(a, ""), 200))
                counts[key]["T4_far" if far == "yes" else "T4_one_measure"] += 1
        wins = C.t3b_profile_shift(z, cons, ctx)
        for a0, kind, measure, a1 in wins:
            tsv["t3b"].add(ts.set, ts.edition, a0, a1, kind, measure)
            counts[key]["T3b_windows"] += 1
        for a0, a1, kind, n in C.t3b_stretches(wins):
            tsv["t3bs"].add(ts.set, ts.edition, a0, a1, kind, n, "strong" if n >= 2 else "weak")
            if n >= 2:
                counts[key]["T3b"] += 1
        ts._grams = None
        ts._keys = None
        if key in needed_for_pairs or ts.set == "S1":
            texts_keep[key] = ts
        if n_sets % 50 == 0:
            print(f"  {n_sets} sets, {time.time() - t_start:.0f}s", flush=True)

    # T6 needs the book and its raw source together
    for (st, lab), ts in texts_keep.items():
        if st != "S1":
            continue
        for a, kind, nid, measure, text in C.t6_footnotes(ts, s1raw_by_label.get(lab), ctx):
            tsv["t6"].add("S1", lab, a, kind, nid, measure, text)
            counts[("S1", lab)]["T6_info" if kind in T6_INFO else "T6"] += 1
        ts._keys = None

    # T3 and T8: two copies of one edition
    for pair, x, y in pairs:
        if x not in texts_keep or y not in texts_keep:
            print(f"  pair skipped (missing): {pair} {x} {y}")
            continue
        names = {"book_vs_package": ("book", "package"), "book_vs_book": ("book", "otherbook"),
                 "book_vs_other_copy": ("book", "othercopy"), "base_vs_book": ("base", "book"),
                 "raw_vs_book": ("raw", "book"), "raw_vs_package": ("raw", "package")}[pair]
        t3, t8, classes, repl = C.t3_t8_pair(texts_keep[x], texts_keep[y], ctx)

        def rn(s: str) -> str:
            return s.replace("book", "\x00").replace("witness", names[1]).replace("\x00", names[0])
        fx, fy = f"{x[0]}:{x[1]}", f"{y[0]}:{y[1]}"
        for a, kind, measure, bt, wt in t3:
            tsv["t3"].add(pair, fx, fy, a, rn(kind), measure, bt, wt)
        for a, cls, sim, bt, wt in t8:
            tsv["t8"].add(pair, fx, fy, a, rn(cls), sim, bt, wt)
        sims = [float(r[2]) for r in t8 if r[1] == "letters"]
        top = "; ".join(f"{o!r}->{n!r} x{c}" for (o, n), c in repl.most_common(6))
        g3 = Counter(t3_group(r[1]) for r in t3)
        tsv["t8s"].add(pair, fx, fy, *[classes.get(c, 0) for c in (
            "identical", "unicode_form", "spacing", "punctuation_or_format", "case", "marks", "digits",
            "inside_brackets_only", "letters", "book_empty", "witness_empty")],
            f"{median(sims):.3f}" if sims else "",
            g3.get("misplaced", 0), g3.get("longer", 0), g3.get("note_text", 0), g3.get("differs", 0), top)
        counts[x][f"T3_{pair}"] += g3.get("misplaced", 0) + g3.get("longer", 0)
        counts[x][f"T8_letters_{pair}"] += classes.get("letters", 0)
        counts[x][f"T8_minor_{pair}"] += sum(classes.get(c, 0) for c in (
            "unicode_form", "spacing", "punctuation_or_format", "case", "marks", "digits",
            "inside_brackets_only"))
        for kk in (x, y):
            texts_keep[kk]._grams = None
            texts_keep[kk]._keys = None

    for t in tsv.values():
        t.write()

    # scorecard: one row per edition
    eds: dict[str, dict] = {}
    for lab, m in s1_eds.items():
        eid = edition_id_s1(m)
        eds.setdefault(eid, {"lang": m["lang"], "name": m["name"]})
        eds[eid]["S1"] = lab
        eds[eid]["books"] = len(m["books"])
    for (st, ed), m in meta_by.items():
        if st == "S2":
            eid = S2_TO_ID[ed]
            eds.setdefault(eid, {"lang": m["lang"], "name": m["name"]})
            eds[eid]["S2"] = ed
        elif st == "S3":
            eid = f"id{m['qul_id']}"
            eds.setdefault(eid, {"lang": m["lang"], "name": m["bookname"]})
            eds[eid]["S3"] = ed
            eds[eid]["S3_rows"] = m["rows"]
    cols = ["T1", "T2", "T3b", "T4_far", "T5_bad_chars", "T5_markup", "T5_script", "T5_note_numbers",
            "T5_typo_like", "T6", "T7"]
    header = ["edition_id", "lang", "name", "S1_label", "books", "S2_trans_id", "S3_trans_id", "S3_rows"]
    header += [f"S1_{c}" for c in cols]
    header += ["S1raw_T5_bad_chars", "S1raw_T2", "S1raw_T4_far", "S1raw_T7"]
    header += [f"S2_{c}" for c in cols if c != "T6"]
    header += [f"S3_{c}" for c in cols if c != "T6"] + ["S3raw_T1", "S3raw_char_refs", "S3raw_note_markers"]
    header += ["T3_book_vs_package", "T8_letters_book_vs_package", "T8_minor_book_vs_package",
               "T3_other_pair", "T8_letters_other_pair", "T3_base_vs_book", "T8_letters_base_vs_book"]
    sc = TSV(out / "scorecard.tsv", header)

    def g(st, ed, c):
        return counts.get((st, ed), Counter()).get(c, 0) if ed else ""
    for eid in sorted(eds, key=lambda e: (eds[e]["lang"], e)):
        d = eds[eid]
        s1, s2, s3 = d.get("S1"), d.get("S2"), d.get("S3")
        row = [eid, d["lang"], d["name"], s1 or "", d.get("books", 0), s2 or "", s3 or "", d.get("S3_rows", "")]
        row += [g("S1", s1, c) for c in cols]
        row += [g("S1raw", s1, "T5_bad_chars"), g("S1raw", s1, "T2"), g("S1raw", s1, "T4_far"), g("S1raw", s1, "T7")]
        row += [g("S2", s2, c) for c in cols if c != "T6"]
        row += [g("S3", s3, c) for c in cols if c != "T6"]
        row += [g("S3raw", s3, "T1"), g("S3raw", s3, "raw_char_refs"), g("S3raw", s3, "raw_note_markers")]
        other_t3 = sum(g("S1", s1, f"T3_{p}") or 0 for p in ("book_vs_book", "book_vs_other_copy")) if s1 else ""
        other_t8 = sum(g("S1", s1, f"T8_letters_{p}") or 0 for p in ("book_vs_book", "book_vs_other_copy")) if s1 else ""
        row += [g("S1", s1, "T3_book_vs_package"), g("S1", s1, "T8_letters_book_vs_package"),
                g("S1", s1, "T8_minor_book_vs_package"), other_t3, other_t8,
                g("S2", s2, "T3_base_vs_book"), g("S2", s2, "T8_letters_base_vs_book")]
        sc.add(*row)
    sc.write()
    (out / "run_info.json").write_text(json.dumps({
        "seconds": round(time.time() - t_start), "sets": n_sets, "usual_lengths_from": profile_from,
        "pairs": len(pairs)}, indent=1) + "\n", encoding="utf-8")
    # what exactly was checked: the list of texts records a text as checked
    # only in the state named here
    checked = []
    for p in sorted((work / "s1").glob("*.json")):
        m = read_json(p)["meta"]
        if m.get("checked"):
            checked.append({**m["checked"], "unit": m["label"], "name": m["name"], "language": m["lang"]})
    (out / "checked.json").write_text(json.dumps(checked, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8")
    write_json_lens(work, lens, zc, cons)
    print(f"done: {n_sets} sets in {time.time() - t_start:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
