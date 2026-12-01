"""Calibration: does each check find the faults we already know, and stay
quiet where the fault was mended? Reads the tables that run_audit.py wrote
(the result tables) and a few caches. Writes calibration.tsv beside them.

    python scripts/text_checks/tafsir/calibrate.py --out <results folder>

Also runs every check once on planted faults (a made-up unit with one
fault of each kind), so that a check that cannot fire is seen.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True   # write nothing next to the modules it imports
sys.path.insert(0, str(HERE))
import audit_lib as L  # noqa: E402
import checks as C     # noqa: E402

_ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
_ap.add_argument("--out", required=True, help="the results folder run_audit.py wrote")
R = Path(_ap.parse_args().out).resolve()

# The long entries of the abridged English Ibn Kathir (QUL 169) that end in
# the middle of a sentence, as a comparison of QUL's copy with Quran.com's
# copy of the same work listed them on 2026-12-01 (surah 1 apart: mended).
IBN_KATHIR_OPEN_ENDS = (
    '2:7', '2:38-39', '2:87', '2:130-132', '2:163', '6:159',
    '7:85', '7:100', '7:109-110', '7:111-112', '7:113-114', '7:185',
    '8:50-51', '9:1-2', '9:67-68', '10:83', '10:94-97', '11:103-105',
    '12:39-40', '12:54-55', '14:42-43', '16:120-123', '17:60', '17:96',
    '18:92-96', '20:131-132', '26:23-28', '26:160-164', '30:8', '30:9',
    '38:65-70',
)


def load(name):
    with open(R / name, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


T = {k: load(f) for k, f in (("F1", "f1_coverage.tsv"), ("F2", "f2_fragments.tsv"), ("F3", "f3_cuts.tsv"),
                             ("F4", "f4_repeats.tsv"), ("F5", "f5_two_copies.tsv"), ("F6", "f6_characters.tsv"),
                             ("F7", "f7_self_reference.tsv"), ("F8", "f8_labels.tsv"))}


def hits(check, unit, places=None, klass="", prefix=False):
    out = []
    for r in T[check]:
        if not r["unit"].startswith(unit) or klass not in r["class"]:
            continue
        p = r["place"].split(" = ")[0]
        if places is None:
            out.append(r)
        elif prefix and any(p == x or p.startswith(x + "-") for x in places):
            out.append(r)
        elif not prefix and p in places:
            out.append(r)
    return out


def found(check, unit, places, klass="", prefix=True):
    got = {r["place"].split(" = ")[0] for r in hits(check, unit, places, klass, prefix)}
    ok = [x for x in places if x in got or any(g.startswith(x + "-") for g in got)]
    return ok


ROWS = []


def add(fid, fault, text, must, check, result, note=""):
    ROWS.append({"id": fid, "known fault": fault, "text checked": text, "must": must,
                 "check": check, "result": result, "note": note})
    print(f"{fid:5} {check:4} {result:30} {fault[:70]}")


def main():
    L.block_network()
    s1 = ["1:2", "1:3", "1:4", "1:5"]
    # 1. Ibn Kathir 169, surah 1, before the mend: must be found
    for chk, kl in (("F2", ""), ("F3", "lead-in"), ("F7", "")):
        places = s1 if chk != "F7" else ["1:6"]
        ok = found(chk, "raw source | QUL 169", places, kl)
        add("C1", "English Ibn Kathir (QUL 169) surah 1: 2-5 hold one sentence each (source before the mend)",
            "QUL 169 as cached", "find 1:2-1:5", chk, f"{len(ok)} of {len(places)}: {' '.join(ok) or '-'}",
            "F7 sees it from the other side: the entry 1:6-7 holds the numbered lines of ayahs 1-5" if chk == "F7" else "")
    ok = found("F5", "QUL 169 (as cached", s1, "fragment")
    add("C1", "the same, against Quran.com's copy", "QUL 169 as cached vs the plugin's copy", "find 1:2-1:5",
        "F5", f"{len(ok)} of 4: {' '.join(ok) or '-'}")
    # 1b. after the mend: must stay quiet at 1:2-1:5
    for unit in ("book popup | QUL 169 | hafs", "mended source | QUL 169"):
        for chk in ("F2", "F3", "F7"):
            h = [r["place"] + " " + r["class"][:40] for r in T[chk] if r["unit"].startswith(unit) and r["place"].startswith("1:")]
            add("C1b", "the same after the mend (5a301c2)", unit, "nothing at 1:2-1:5", chk,
                "quiet" if not h else "; ".join(h),
                "1:1 now holds the hadith that quotes ayahs 1-7 with their numbered lines (the mend put it in the surah's introduction); F7 cannot tell a quote from a misplaced section"
                if h and chk == "F7" else "")
    ok = [r["place"] for r in T["F5"] if r["unit"].startswith("QUL 169 (book popup") and r["place"].split(":")[0] == "1"]
    add("C1b", "the same after the mend, against Quran.com's copy", "QUL 169 mended vs the plugin's copy",
        "nothing at 1:2-1:5", "F5", "quiet" if not ok else " ".join(ok))

    # 2. al-Muyassar (Quran.com 16) in the plugin: passages on the wrong ayah
    six = ["96:14", "80:42", "83:6", "87:12", "92:11", "94:4"]
    ok = found("F4", "dictionary | quran_tafsir_muyassar", six, "not the same words")
    add("C2", "al-Muyassar in the plugin: passages on the wrong ayah", "dictionary quran_tafsir_muyassar",
        "find 6", "F4", f"{len(ok)} of 6: {' '.join(ok) or '-'}",
        "each of the six carries the text of an ayah 2 to 4 before it")
    ok5 = []
    for p in six:
        s, a = p.split(":")
        for r in T["F5"]:
            if r["unit"].startswith("QUL 16 ") and (r["place"] == p or r["place"].startswith(p + "-")):
                ok5.append(p + " (" + r["class"][:30] + ")")
    add("C2", "the same, against QUL's copy", "QUL 16 vs the plugin's copy", "find 6", "F5",
        f"{len({x.split()[0] for x in ok5})} of 6: {'; '.join(ok5) or '-'}")

    # 3. Bayan ul Quran: surah-opening ayahs that the source leaves empty
    lead = {}
    for s in range(1, 115):
        rows = json.load(open(L.REPO / ".cache/tafseer/tafsir-bayan-ul-quran" / f"ch{s}.json", encoding="utf-8"))
        has = {int(e["verse_key"].split(":")[1]): bool(e.get("text")) for e in rows}
        k = 0
        while has.get(k + 1) is False:
            k += 1
        if k:
            lead[s] = k
    n_ayahs = sum(lead.values())
    places = [f"{s}:1" for s in lead]
    ok = found("F7", "dictionary | quran_tafsir_bayan_ul_quran", places, "wider")
    add("C3", f"Bayan ul Quran in the plugin: {n_ayahs} surah-opening ayahs in {len(lead)} surahs are empty in the source; the dictionary gives them the next entry's text",
        "dictionary quran_tafsir_bayan_ul_quran", f"find {len(lead)} surahs", "F7",
        f"{len(ok)} of {len(lead)}", "the entry's own label ('آیت 3') is narrower than the span the builder made (95:1-3). "
        "The register's wording ('the commentary of the surah before') describes QUL's copy, which is not in the cache")
    miss = [p for p in places if p not in ok]
    if miss:
        ROWS[-1]["note"] += f"; not flagged: {' '.join(miss)}"

    # 4. English Ibn Kathir in the plugin (Quran.com 169)
    ok = found("F1", "dictionary | quran_tafsir_ibn_kathir_en", ["105"], "whole surah", prefix=False)
    add("C4", "English Ibn Kathir in the plugin: nothing for surah 105", "dictionary quran_tafsir_ibn_kathir_en",
        "find 105", "F1", "found" if ok else "missed")
    ok = found("F4", "dictionary | quran_tafsir_ibn_kathir_en", ["43:81", "60:13"], "holds most")
    add("C4", "English Ibn Kathir in the plugin: 43:81 holds all of surah 43; 60:13 the same",
        "dictionary quran_tafsir_ibn_kathir_en", "find 43:81, 60:13", "F4", f"{len(ok)} of 2: {' '.join(ok) or '-'}",
        "first rule (two contained entries, 20 word 4-grams each) missed 60:13; changed to one entry of 10")
    vol = [r for r in T["F5"] if r["unit"].startswith("QUL 169 (book popup") and "volume" in r["class"]]
    # the whole distribution, for the note
    ratios = per_surah_ratio()
    below = {t: sum(1 for x in ratios.values() if x < t) for t in (0.75, 0.8, 0.9)}
    add("C4", "English Ibn Kathir in the plugin: up to a quarter less text than QUL's copy",
        "QUL 169 vs the plugin's copy, letters per surah", "find the short surahs", "F5",
        f"{len(vol)} surahs flagged (ratio under 0.75 or over 1.33)",
        f"surahs with the plugin's copy under 0.75 / 0.8 / 0.9 of QUL's: {below[0.75]} / {below[0.8]} / {below[0.9]}; "
        f"surah 12: {ratios.get(12, 0):.2f}")

    # 5. English al-Mukhtasar: the six groups and the label remnant
    six_m = ["2:3", "4:98", "11:54", "14:49", "37:165", "42:49"]
    ok = found("F5", "QUL 171 vs QuranEnc (en)", six_m, "fewer ayahs")
    add("C5", "English al-Mukhtasar: six two-ayah passages explain only the second ayah",
        "QUL 171 vs QuranEnc's English (fetched 2026-11-19)", "find 6", "F5", f"{len(ok)} of 6: {' '.join(ok) or '-'}",
        "found through the publisher's own number labels, which QUL's copy drops")
    ok = found("F5", "QUL 171 vs QUL 905", six_m, "short against")
    add("C5", "the same, by length against the Arabic original", "QUL 171 vs QUL 905", "find 6", "F5b",
        f"{len(ok)} of 6: {' '.join(ok) or '-'}")
    for chk in ("F1", "F2", "F3", "F4", "F7", "F8"):
        h = found(chk, "book popup | QUL 171 | hafs", six_m)
        add("C5", "the same six, by the checks that read one copy only", "book popup QUL 171", "(cannot see it)", chk,
            f"{len(h)} of 6", "a loss with the right label and a normal length is invisible to one copy")
    ok = found("F8", "book popup | QUL 171 | hafs", ["79:40"], "number label")
    add("C5b", "English al-Mukhtasar 79:40-41 starts with '& 41.'", "book popup QUL 171", "find 79:40-41", "F8",
        "found" if ok else "missed")
    groups = 0
    for s in range(1, 115):
        seen = set()
        from quran_ebook.data.cache import cache_get
        for a, e in enumerate(cache_get(f"qul_tafsir171_ch{s}_g2"), 1):
            if e.get("group_start") and e["group_end"] != e["group_start"]:
                seen.add((e["group_start"], e["group_end"]))
        groups += len(seen)
    n = len(hits("F4", "book second text | QUL 171 | hafs", None, "under each ayah"))
    add("C5c", "English al-Mukhtasar as the second text: a passage for several ayahs printed under each with a one-ayah label (R03b)",
        "book second text QUL 171", f"find {groups} groups", "F4", f"{n} of {groups}")
    n = len(hits("F4", "book second text | QUL 905 | hafs", None, "under each ayah"))
    g905 = sum(1 for r in T["F1"] if False)
    add("C5c", "the same in the release book with the Arabic al-Mukhtasar as the second text",
        "book second text QUL 905", "(new: not on record)", "F4", f"{n} groups printed under each ayah",
        "the release book ar_mukhtasar.yaml: see the F4 table")

    # 6. asbab stops at surah 29
    ok = [r for r in T["F1"] if r["unit"] == "dictionary | quran_asbab_wahidi" and "run of whole surahs" in r["class"]]
    add("C6", "Asbab al-Wahidi in the plugin stops at surah 29", "dictionary quran_asbab_wahidi", "find 30-114", "F1",
        ok[0]["place"] if ok else "missed")

    # 7. Ibn Kathir 9:85 and the 31 lead-ins
    ok = found("F8", "book popup | QUL 169 | hafs", ["9:85"], "translation line")
    add("C7", "English Ibn Kathir 9:85 holds only the work's translation line", "book popup QUL 169", "find 9:85", "F8",
        "found" if ok else "missed")
    places = list(IBN_KATHIR_OPEN_ENDS)
    ok = found("F3", "book popup | QUL 169 | hafs", places, prefix=False)
    add("C7", f"English Ibn Kathir: {len(places)} long entries end in mid sentence (the list of 2026-12-01)",
        "book popup QUL 169", f"find {len(places)}", "F3", f"{len(ok)} of {len(places)}",
        "not flagged: " + " ".join(p for p in places if p not in ok) if len(ok) < len(places) else "")
    extra = sorted({r["place"] for r in T["F3"] if r["unit"] == "book popup | QUL 169 | hafs"} - set(places))
    ROWS[-1]["note"] += f"; F3 flags {len(extra)} more places in this work"

    planted()
    keys = ["id", "known fault", "text checked", "must", "check", "result", "note"]
    with open(R / "calibration.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(keys)
        for r in ROWS:
            w.writerow([L.tsv_safe(r[k]) for k in keys])


def per_surah_ratio():
    src = L.mended_source(169)
    qc = L.qc_copy("en-tafisr-ibn-kathir")
    out = {}
    for s in range(1, 115):
        seen, a_len = set(), 0
        for (ss, a), e in src.items():
            if ss == s and e.get("text") and e["text"] not in seen:
                seen.add(e["text"])
                a_len += len(L.norm_ws(L.plain_from_html(e["text"])))
        b_len = sum(len(L.norm_ws(L.plain_from_html(t))) for (ss, a), t in qc.items() if ss == s and t)
        out[s] = b_len / a_len if a_len else 0
    return out


def planted():
    """One made-up unit with one fault of each kind, and a clean one."""
    def unit(entries, lang="en"):
        u = L.Unit(uid="planted", work="planted", name="planted", lang=lang, use="planted", numbering="hafs",
                   used_in="calibration", family="")
        u.ayah_counts = {1: 10, 2: 10, 3: 10}
        for e in entries:
            u.per_ayah.update({(e.surah, a): len(u.entries) for a in e.ayahs})
            u.entries.append(e)
        return u

    def letters(n):   # 0 -> "a", 27 -> "bb": made-up words of letters only
        s = ""
        while True:
            s = chr(97 + n % 26) + s
            n //= 26
            if not n:
                return s

    def words(seed, n):
        return " ".join(f"{letters(seed)}q{letters(i)}" for i in range(n))

    long1 = "Commentary " + words(1, 1500) + "."
    E = L.Entry

    def clean_entries():
        return [E(3, a, a, f"A clean passage {words(100 + a, 300)} ends here.", (a,)) for a in range(1, 11)]

    bad = unit([
        E(1, 1, 1, long1, (1,)),
        E(1, 2, 2, "A fragment that ends,", (2,)),                                   # F2, F3 lead-in
        E(1, 3, 4, f"Text for three and four {words(3, 300)}.", (3,)),                # F1: 4 shows another
        E(1, 4, 4, f"Another text for four {words(4, 300)}.", (4,)),                  # F1: two spans claim 4
        E(1, 5, 5, f"same words here {words(5, 300)}.", (5,)),                        # F3 small letter
        E(1, 6, 6, f"same words here {words(5, 300)}.", (6,)),                        # F4 neighbours
        E(1, 7, 7, f"& 41. A label left over {words(7, 300)}, a bad char �, &amp;quot;, â€™, \x07, "
                   f", ͸, &lt;b&gt; shown, [[a note]].", (7,)),               # F8, F6
        E(1, 8, 8, "Part " + " ".join(long1.split()[200:500]) + ".", (8,)),           # F4: 1:1 holds 1:8
        E(1, 9, 10, f"Closing {words(9, 300)}.", (9, 10)),
        E(2, 1, 1, long1, (1,)),                                                     # F4: 2:1 = 1:1, surah before
        E(2, 2, 2, "See 2:5", (2,)),                                                 # F8 pointer
    ] + clean_entries())
    bad.entries[6].text = L.html.unescape(bad.entries[6].text)   # as the reader would see it
    clean = unit(clean_entries())
    results = {}
    for name, f in (("F1", C.f1), ("F2", C.f2), ("F3", C.f3), ("F4", C.f4), ("F6", C.f6), ("F8", C.f8)):
        r = f(bad)
        r = r[0] if isinstance(r, tuple) else r
        rc = f(clean)
        rc = rc[0] if isinstance(rc, tuple) else rc
        rc = [x for x in rc if not (name == "F1" and "no entry" in x["class"])]
        results[name] = (sorted({x["class"] for x in r}), len(rc))
    for name, (classes, clean_n) in results.items():
        add("P", "planted faults in a made-up unit (and a clean one)", "made-up text", "fire on the planted, quiet on the clean",
            name, f"fired: {len(classes)} kinds; clean: {clean_n} rows", "; ".join(classes))


if __name__ == "__main__":
    main()
