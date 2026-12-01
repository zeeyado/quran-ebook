"""Print flagged places with their context, for reading by a person.

    python show_places.py F3 "book popup | QUL 169 | hafs" --out <results folder> [--sample N] [--seed S] [--klass TEXT]

Reads the check's table in the results folder, picks the rows of one unit (all, or a seeded
sample of N), rebuilds that unit the way run_audit.py does and prints, for
each place: the end of its entry, the start of the next entry, and the
start of the entry itself. Read only, offline.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True   # write nothing next to the modules it imports
sys.path.insert(0, str(HERE))
import audit_lib as L  # noqa: E402

FILES = {"F1": "f1_coverage.tsv", "F2": "f2_fragments.tsv", "F3": "f3_cuts.tsv", "F4": "f4_repeats.tsv",
         "F5": "f5_two_copies.tsv", "F6": "f6_characters.tsv", "F7": "f7_self_reference.tsv",
         "F8": "f8_labels.tsv"}


def build_unit(uid: str) -> L.Unit:
    hc, ht = L.hafs_counts(), L.hafs_skeletons()
    kind, work, *rest = [x.strip() for x in uid.split("|")]
    with contextlib.redirect_stdout(io.StringIO()):
        if kind in ("book popup", "book second text"):
            rid = int(work.split()[1])
            uses, meta = L.config_uses()
            cfgs = uses[(rid, kind, rest[0])]
            store = L.MushafStore()
            f = L.popup_unit if kind == "book popup" else L.second_text_unit
            return f(rid, rest[0], cfgs, *meta[rid], store, ht)
        if kind in ("raw source", "mended source"):
            rid = int(work.split()[1])
            return L.raw_unit(rid, work, "en" if rid == 169 else "ar", hc, ht, mended=(kind == "mended source"))
        if kind == "dictionary":
            tool = L.load_tool("build_tafseer_dictionary")
            cfg = next(c for c in tool.TAFSIR_REGISTRY.values() if c["dict_name"] == work)
            src = cfg.get("source", "quran_com")
            fam = f"qul{cfg['id']}" if src == "qul" else f"qc{cfg['id']}"
            return L.dict_unit(work, fam, cfg["name"], cfg["language"], hc, ht, fam)
        if kind == "overview":
            return L.overview_unit(work.rsplit("_", 1)[1])
    raise SystemExit(f"unknown unit {uid}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("check")
    ap.add_argument("unit")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--klass", default="")
    ap.add_argument("--chars", type=int, default=260)
    ap.add_argument("--out", required=True, help="the results folder run_audit.py wrote")
    a = ap.parse_args()
    L.block_network()
    with open(Path(a.out) / FILES[a.check], encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["unit"] == a.unit and a.klass in r["class"]]
    print(f"{len(rows)} rows for {a.unit} {a.check} {a.klass!r}")
    if a.sample and len(rows) > a.sample:
        rows = random.Random(a.seed).sample(rows, a.sample)
    u = build_unit(a.unit)
    by_place = {e.place: i for i, e in enumerate(u.entries)}
    by = u.surah_entries()
    for r in rows:
        place = r["place"].split(" = ")[0]
        print("=" * 100)
        print(r["place"], "|", r["class"], "|", r["measure"])
        i = by_place.get(place)
        if i is None:
            print("   (no entry with that place)", r["text"][:300])
            continue
        e = u.entries[i]
        seq = by[e.surah]
        k = seq.index(i)
        print("   START:", L.norm_ws(e.text)[:a.chars])
        print("   END  :", L.norm_ws(e.text)[-a.chars:])
        if k + 1 < len(seq):
            n = u.entries[seq[k + 1]]
            print(f"   NEXT {n.place}:", L.norm_ws(n.text)[:a.chars])


if __name__ == "__main__":
    main()
