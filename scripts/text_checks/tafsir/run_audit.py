"""Run the whole intake check on every tafsir and commentary text.

    python scripts/text_checks/tafsir/run_audit.py --out <results folder>

Read only, offline. Writes f1_coverage.tsv to f8_labels.tsv, scorecard.tsv,
f5_stats.json and load_log.txt into the results folder (a folder outside
the repository, or under output/). About three minutes.
"""

from __future__ import annotations

import collections
import contextlib
import csv
import io
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True   # write nothing next to the modules it imports
sys.path.insert(0, str(HERE))

import audit_lib as L  # noqa: E402
import checks as C     # noqa: E402

OUT = Path()   # the results folder, set in main() from --out
LOG = []


def log(*a):
    line = " ".join(str(x) for x in a)
    LOG.append(line)
    print(line, flush=True)


@contextlib.contextmanager
def quiet():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield
    for line in buf.getvalue().splitlines():
        if line.strip():
            LOG.append("    | " + line)


def write_tsv(name: str, rows: list[dict], keys: list[str]) -> None:
    with open(OUT / name, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
        w.writerow(keys)
        for r in rows:
            w.writerow([L.tsv_safe(r.get(k, "")) for k in keys])


MUKHTASAR = [171, 172, 173, 174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 776, 791,
             1271, 1272, 1273, 1274, 1276, 1279, 1281, 1282, 1283]


def main() -> None:
    global OUT
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="the folder the result tables go to")
    OUT = Path(ap.parse_args().out).resolve()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    L.block_network()
    from quran_ebook.data import cache
    log("cache policy:", cache.get_stale_policy(), "| sockets refused in this process")

    hafs_c = L.hafs_counts()
    hafs_t = L.hafs_skeletons()
    uses, meta = L.config_uses()
    store = L.MushafStore()

    rows = collections.defaultdict(list)
    score = []
    f5_copies = {}      # name -> (spans, texts) for the witness comparisons

    checked = []        # what exactly was checked, for the list of texts

    def run_checks(u: L.Unit, source_has_text=None, f5_note=""):
        if u.key:
            checked.append({"key": u.key, "form": u.form, "digest": u.digest, "unit": u.uid,
                            "name": u.name, "language": u.lang})
        r1, s1 = C.f1(u, source_has_text)
        r2, s2 = C.f2(u)
        r3 = C.f3(u)
        r4 = C.f4(u)
        r6 = C.f6(u)
        r7, w7 = C.f7(u)
        r8, w8 = C.f8(u)
        for k, r in (("F1", r1), ("F2", r2), ("F3", r3), ("F4", r4), ("F6", r6), ("F7", r7), ("F8", r8)):
            rows[k].extend(r)
        refr = sum(1 for r in r4 if "refrain" in r["class"])
        score.append({
            "unit": u.uid, "work": u.work, "name": u.name, "lang": u.lang, "use": u.use,
            "numbering": u.numbering, "release_books": u.release_books if u.use.startswith("book") else "",
            "configs": u.configs if u.use.startswith("book") else "",
            "entries": len(u.entries), "ayahs": s1["ayahs"], "ayahs_with_entry": s1["covered"],
            "multi_ayah_spans": s1["multi_spans"], "median_letters": s2["median"],
            "inferred_ayahs": s1.get("inferred_ayahs", ""),
            "F1": len(r1), "F2": len(r2), "F3": len(r3),
            "F3_lead_in": sum(1 for r in r3 if "lead-in" in r["class"]),
            "F4": len(r4) - refr, "F4_refrains": refr, "F5": "",
            "F6": len(r6), "F7": len(r7) if not w7.startswith("n/a") else "n/a", "F8": len(r8),
            "F7_what": w7, "F8_what": w8,
        })
        log(f"  {u.uid}: entries {len(u.entries)}, F1 {len(r1)} F2 {len(r2)} F3 {len(r3)} "
            f"F4 {len(r4) - refr}(+{refr} refrains) F6 {len(r6)} F7 {score[-1]['F7']} F8 {len(r8)}")

    def spans_texts(u: L.Unit):
        spans, texts = {}, {}
        for (s, a), i in u.per_ayah.items():
            e = u.entries[i]
            spans[(s, a)] = (e.start, e.end)
            texts[(s, e.start)] = e.text
        return spans, texts

    # ------------------------------------------------------------------ S1
    log("S1: the books, through the builder's loading code")
    for (rid, use, numbering), cfgs in sorted(uses.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2])):
        name, lang = meta[rid]
        with quiet():
            if use == "book popup":
                u = L.popup_unit(rid, numbering, cfgs, name, lang, store, hafs_t)
            else:
                u = L.second_text_unit(rid, numbering, cfgs, name, lang, store, hafs_t)
        log(f" {u.uid}  ({name}, {lang}; {u.used_in}; scripts {sorted({c[2] for c in cfgs})})")
        run_checks(u)
        if (rid, use, numbering) == (169, "book popup", "hafs"):
            f5_copies["QUL 169 (book popup, mended)"] = spans_texts(u)
        del u

    # The IndoPak books share the Hafs units: their tafsir path reads no
    # Quran text. Proved once for one popup work and one second-text work.
    with quiet():
        from quran_ebook.data.quran_api import load_quran
        a = L.second_text_unit(905, "hafs", [], "Al-Mukhtasar", "ar", store, hafs_t)
        m = load_quran("text_indopak_nastaleeq", translation_id=905, translation_language="ar",
                       translation_source="qul_tafsir")
        same2 = all(L.plain_from_second_text(ay.translation or "") ==
                    (a.entries[a.per_ayah[(s.number, ay.ayah_number)]].text if (s.number, ay.ayah_number) in a.per_ayah else "")
                    for s in m.surahs for ay in s.ayahs)
        from quran_ebook.epub import builder as B
        from quran_ebook.config.schema import TafsirConfig
        tc = TafsirConfig(resource_id=171, source="qul_tafsir", name="x", abbreviation="x", language="en")
        mh, mi = store.get("qpc_uthmani_hafs"), load_quran("text_indopak_nastaleeq")
        L._reset_tafsir(mh)
        L._reset_tafsir(mi)
        B._load_tafsir_into_mushaf(mh, tc)
        B._load_tafsir_into_mushaf(mi, tc)
        same1 = B._collect_tafsir_notes(mh) == B._collect_tafsir_notes(mi)
    log(f" IndoPak = Hafs for the tafsir path: second text 905 {same2}; popup 171 {same1}")

    # ------------------------------------------------- calibration sources
    log("Calibration sources: QUL 169 before and after the mend")
    with quiet():
        raw169 = L.raw_unit(169, "Tafsir Ibn Kathir (abridged)", "en", hafs_c, hafs_t, mended=False)
        men169 = L.raw_unit(169, "Tafsir Ibn Kathir (abridged)", "en", hafs_c, hafs_t, mended=True)
    for u in (raw169, men169):
        run_checks(u)
    f5_copies["QUL 169 (as cached, before the mend)"] = spans_texts(raw169)
    del raw169, men169

    # ------------------------------------------------------------------ S2
    log("S2: the plugin's packages, read from the staged zips")
    tool = L.load_tool("build_tafseer_dictionary")
    for key, cfg in tool.TAFSIR_REGISTRY.items():
        src = cfg.get("source", "quran_com")
        work = f"QUL {cfg['id']}" if src == "qul" else f"Quran.com {cfg['id']}"
        fam = f"qul{cfg['id']}" if src == "qul" else f"qc{cfg['id']}"
        u = L.dict_unit(cfg["dict_name"], work, cfg["name"], cfg["language"], hafs_c, hafs_t, fam)
        # what the source itself says: which ayahs carry their own text
        has = {}
        if src == "qul":
            for s in range(1, 115):
                for e in json.load(open(L.REPO / ".cache/tafseer" / cfg["slug"] / f"ch{s}.json", encoding="utf-8")):
                    if e.get("text"):
                        for a in e.get("ayahs") or []:
                            has[(s, a)] = True
        else:
            has = {k: bool(v) for k, v in L.qc_copy(cfg["slug"]).items()}
        # the zip against the builder's functions on the cache: is the input exact?
        with quiet():
            chapters = {}
            fetch = tool.fetch_chapter_tafsir_qul if src == "qul" else tool.fetch_chapter_tafsir
            for ch in range(1, 115):
                rws = fetch(None, cfg["id"], ch, cfg["slug"])
                if rws:
                    chapters[ch] = rws
            style = "explicit" if src == "qul" else tool.classify_style(chapters)
            rebuilt = set()
            for ch, rws in chapters.items():
                groups = tool.explicit_groups(rws) if style == "explicit" else tool.detect_groups(rws, tool.SURAH_AYAH_COUNTS[ch], style)
                for g in groups:
                    h = tool.build_entry_html(ch, g, cfg["direction"])
                    for a in range(g["start"], g["end"] + 1):
                        rebuilt.add((f"{tool.SURAH_NAMES[ch]} {a}", h))
        ifo, idx_rows, data = L.read_stardict_zip(L.STAGE / f"{cfg['dict_name']}_test.zip")
        zipped = {(k, data[o:o + n].decode("utf-8")) for k, o, n in idx_rows}
        log(f" {u.uid}  ({cfg['name']}, {cfg['language']}; style {style}; zip equals the builder on the cache: {zipped == rebuilt})")
        u.configs = 0
        run_checks(u, has)
        score[-1]["style"] = style
        if cfg["id"] in (169, 14, 16) and src != "qul":
            f5_copies[f"Quran.com {cfg['id']} (plugin dictionary)"] = spans_texts(u)
        del u
    for lang in ("en", "id", "it", "ml", "ta", "ur"):
        u = L.overview_unit(lang)
        log(f" {u.uid}")
        run_checks(u)
        del u

    # ------------------------------------------------------------------ S3
    log("S3: two copies of one work")
    with quiet():
        q14 = L.raw_unit(14, "Tafsir Ibn Kathir", "ar", hafs_c, hafs_t, mended=True)
        q16 = L.raw_unit(16, "Tafsir Muyassar", "ar", hafs_c, hafs_t, mended=True)
    f5_copies["QUL 14 (books' source)"] = spans_texts(q14)
    f5_copies["QUL 16 (books' source)"] = spans_texts(q16)
    del q14, q16
    pairs = [
        ("QUL 169 (book popup, mended)", "Quran.com 169 (plugin dictionary)", "QUL", "Quran.com",
         "book popup QUL 169 against plugin dictionary quran_tafsir_ibn_kathir_en"),
        ("QUL 169 (as cached, before the mend)", "Quran.com 169 (plugin dictionary)", "QUL raw", "Quran.com",
         "calibration: QUL 169 before the mend against the plugin dictionary"),
        ("QUL 14 (books' source)", "Quran.com 14 (plugin dictionary)", "QUL", "Quran.com",
         "second text QUL 14 (configs only) against plugin dictionary quran_tafsir_ibn_kathir_ar"),
        ("QUL 16 (books' source)", "Quran.com 16 (plugin dictionary)", "QUL", "Quran.com",
         "second text QUL 16 (configs only) against plugin dictionary quran_tafsir_muyassar"),
    ]
    f5_stats = {}
    for a, b, la, lb, used in pairs:
        (sa, ta), (sb, tb) = f5_copies[a], f5_copies[b]
        rws, st = C.f5(f"{a} vs {b}", used, sa, sb, ta, tb, hafs_c, la, lb)
        rows["F5"].extend(rws)
        f5_stats[f"{a} vs {b}"] = st
        log(f" F5 {a} vs {b}: {len(rws)} rows; " + "; ".join(f"{k} {v}" for k, v in st.items()))

    # al-Mukhtasar against the publisher's channel (QuranEnc), labels kept
    with quiet():
        src171 = L.mended_source(171)
        src905 = L.mended_source(905)
    for rid, src, lang in ((171, src171, "en"), (905, src905, "ar")):
        if not L.quranenc_there():
            log(f" F5 QUL {rid} vs QuranEnc ({lang}): LEFT OUT, no copy of the publisher's channel "
                "(name its folder in QURAN_QURANENC_DIR)")
            continue
        qe = L.quranenc_copy(lang)
        rws = mukhtasar_labels(rid, src, qe, hafs_c)
        rows["F5"].extend(rws)
        f5_stats[f"QUL {rid} vs QuranEnc {lang}"] = collections.Counter(r["class"] for r in rws)
        log(f" F5 QUL {rid} vs QuranEnc ({lang}): {len(rws)} rows; " + "; ".join(f"{k} {v}" for k, v in f5_stats[f'QUL {rid} vs QuranEnc {lang}'].items()))

    # two fetches of one copy: QUL 171 in March and in July
    with quiet():
        old = L.qul_old_copy(171)
    n_diff = 0
    for (s, a), e in src171.items():
        o = old.get((s, a), "")
        if L.norm_ws(o) != L.norm_ws(e["text"]):
            n_diff += 1
            rows["F5"].append(C.row("F5", _P("QUL 171 fetched 2026-03-23 vs 2026-07-19",
                                             "two fetches of the cached English al-Mukhtasar"),
                                    f"{s}:{a}", "the two fetches differ", f"{len(L.norm_ws(o))} / {len(L.norm_ws(e['text']))} letters",
                                    f"March: {L.cut(o, 70)} | July: {L.cut(e['text'], 70)}"))
    log(f" F5 QUL 171 March vs July fetch: {n_diff} ayahs differ")
    f5_stats["QUL 171 March vs July"] = {"ayahs that differ": n_diff}

    # al-Mukhtasar: every language edition against the Arabic original (905)
    with quiet():
        srcs = {rid: L.mended_source(rid) for rid in MUKHTASAR}
    for rid in MUKHTASAR:
        rws = mukhtasar_ratio(rid, srcs[rid], src905, hafs_c, meta.get(rid, ("", ""))[1])
        rows["F5"].extend(rws)
        f5_stats[f"QUL {rid} vs QUL 905 (ratio)"] = collections.Counter(r["class"] for r in rws)
    log(" F5b al-Mukhtasar editions against the Arabic: " + "; ".join(
        f"{rid} {sum(f5_stats[f'QUL {rid} vs QUL 905 (ratio)'].values())}" for rid in MUKHTASAR))

    # F5 counts onto the scorecard
    f5_by_unit = {
        "book popup | QUL 169 | hafs": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 169 (book popup")),
        "dictionary | quran_tafsir_ibn_kathir_en": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 169 (book popup")),
        "raw source | QUL 169 | hafs": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 169 (as cached")),
        "dictionary | quran_tafsir_ibn_kathir_ar": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 14 ")),
        "book second text | QUL 14 | hafs": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 14 ")),
        "dictionary | quran_tafsir_muyassar": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 16 ")),
        "book second text | QUL 16 | hafs": sum(1 for r in rows["F5"] if r["unit"].startswith("QUL 16 ")),
    }
    for rid in MUKHTASAR + [905]:
        n = sum(1 for r in rows["F5"] if r["unit"].startswith(f"QUL {rid} vs "))
        for srow in score:
            if srow["work"] == f"QUL {rid}" and srow["use"].startswith("book"):
                srow["F5"] = n
    for srow in score:
        if srow["unit"] in f5_by_unit:
            srow["F5"] = f5_by_unit[srow["unit"]]

    # ------------------------------------------------------------- write
    keys = C.ROW_KEYS
    for k, fname in (("F1", "f1_coverage.tsv"), ("F2", "f2_fragments.tsv"), ("F3", "f3_cuts.tsv"),
                     ("F4", "f4_repeats.tsv"), ("F5", "f5_two_copies.tsv"), ("F6", "f6_characters.tsv"),
                     ("F7", "f7_self_reference.tsv"), ("F8", "f8_labels.tsv")):
        write_tsv(fname, rows[k], keys)
    skeys = ["unit", "work", "name", "lang", "use", "numbering", "release_books", "configs", "style",
             "entries", "ayahs", "ayahs_with_entry", "multi_ayah_spans", "inferred_ayahs", "median_letters",
             "F1", "F2", "F3", "F3_lead_in", "F4", "F4_refrains", "F5", "F6", "F7", "F8", "F7_what", "F8_what"]
    write_tsv("scorecard.tsv", score, skeys)
    with open(OUT / "f5_stats.json", "w", encoding="utf-8") as f:
        json.dump({k: dict(v) for k, v in f5_stats.items()}, f, ensure_ascii=False, indent=1)
    with open(OUT / "checked.json", "w", encoding="utf-8") as f:
        json.dump(checked, f, ensure_ascii=False, indent=1)
        f.write("\n")
    log(f"done in {time.time() - t0:.0f} s")
    (OUT / "load_log.txt").write_text("\n".join(LOG) + "\n", encoding="utf-8")


class _P:
    def __init__(self, uid, used_in):
        self.uid = uid
        self.work = uid
        self.use = "two copies"
        self.used_in = used_in


def mukhtasar_labels(rid, src, qe, counts):
    """Per QUL passage: does the publisher's channel number it for the same
    ayahs, and is its text the same?"""
    rows = []
    p = _P(f"QUL {rid} vs QuranEnc ({'en' if rid == 171 else 'ar'})",
           "the books' al-Mukhtasar against the publisher's channel")
    for s in range(1, 115):
        a = 1
        while a <= counts[s]:
            e = src[(s, a)]
            gs, ge = e.get("group_start") or a, e.get("group_end") or a
            labels = set()
            for x in range(gs, ge + 1):
                lo, hi, _ = qe.get((s, x), (None, None, ""))
                labels.add((lo, hi) if lo is not None else (x, x) if rid == 905 else None)
            lab = sorted(l for l in labels if l)
            qtext = L.norm_ws(L.plain_from_html(e.get("text", "")))
            wtext = L.norm_ws(qe.get((s, gs), (None, None, ""))[2])
            if rid == 171 and None in labels:
                rows.append(C.row("F5", p, f"{s}:{gs}" + (f"-{ge}" if ge != gs else ""), "the witness carries no number label here", "", L.cut(wtext, 80)))
            elif lab and lab != [(gs, ge)] and not (rid == 905 and lab == [(x, x) for x in range(gs, ge + 1)] and gs == ge):
                labtxt = ", ".join(f"{l[0]}" + (f"-{l[1]}" if l[1] != l[0] else "") for l in lab)
                inside = all(gs <= l[0] and l[1] <= ge for l in lab)
                cls = ("the witness numbers the passage for fewer ayahs than QUL's span" if inside and len(lab) == 1
                       else "the witness numbers it differently")
                rows.append(C.row("F5", p, f"{s}:{gs}" + (f"-{ge}" if ge != gs else ""), cls,
                                  f"QUL span {gs}-{ge}; witness label(s) {labtxt}", L.cut(qtext, 100)))
            if qtext and wtext and L.norm_for_compare(qtext) != L.norm_for_compare(wtext):
                c = L.containment(L.shingles(L.norm_for_compare(qtext), 3), L.shingles(L.norm_for_compare(wtext), 3))
                if c < 0.9:
                    rows.append(C.row("F5", p, f"{s}:{gs}" + (f"-{ge}" if ge != gs else ""), "the texts differ",
                                      f"shared word triples {c:.2f}; QUL {len(qtext)}, witness {len(wtext)} letters",
                                      f"QUL: {L.cut(qtext, 60)} | witness: {L.cut(wtext, 60)}"))
            a = ge + 1
    return rows


def mukhtasar_ratio(rid, src, ar, counts, lang):
    """Each edition of al-Mukhtasar against the Arabic original: blocks of
    ayahs where the spans of both agree; length ratio per block; a block
    under 0.4 of the edition's median ratio is flagged."""
    p = _P(f"QUL {rid} vs QUL 905 (length against the Arabic)", f"al-Mukhtasar ({lang}) against its Arabic original")
    blocks = []
    for s in range(1, 115):
        a = 1
        while a <= counts[s]:
            lo, hi = a, a
            changed = True
            while changed:
                changed = False
                for x in range(lo, hi + 1):
                    for d in (src[(s, x)], ar[(s, x)]):
                        gs, ge = d.get("group_start") or x, d.get("group_end") or x
                        if gs < lo or ge > hi:
                            lo, hi = min(lo, gs), max(hi, ge)
                            changed = True
            def total(d):
                seen, n = set(), 0
                for x in range(lo, hi + 1):
                    t = d[(s, x)].get("text", "")
                    if t and t not in seen:
                        seen.add(t)
                        n += len(L.norm_ws(L.plain_from_html(t)))
                return n
            blocks.append((s, lo, hi, total(src), total(ar)))
            a = hi + 1
    ratios = [e / r for _, _, _, e, r in blocks if r >= 100 and e]
    med = statistics.median(ratios) if ratios else 0
    rows = []
    for s, lo, hi, e, r in blocks:
        if r >= 100 and e / r < 0.4 * med:
            rows.append(C.row("F5", p, f"{s}:{lo}" + (f"-{hi}" if hi != lo else ""),
                              "short against the Arabic original (under 0.4 of the edition's median ratio)",
                              f"ratio {e / r:.2f}; median {med:.2f}; {e} against {r} letters",
                              L.cut(L.plain_from_html(src[(s, lo)].get('text', '')), 100)))
        if not e and r:
            rows.append(C.row("F5", p, f"{s}:{lo}" + (f"-{hi}" if hi != lo else ""),
                              "no text where the Arabic original has one", f"{r} letters in the Arabic", ""))
    return rows


if __name__ == "__main__":
    main()
