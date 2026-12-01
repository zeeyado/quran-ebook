"""Draw a seeded sample of flagged rows and print each with its context, for
reading by a person.

    python sample_rows.py F2 20 --out <results folder> [--seed 7] [--unit TEXT] [--klass TEXT] [--exclude TEXT]

Rows are drawn from the check's table in the results folder (refrains left out), the units they
come from are rebuilt once each (show_places.build_unit), and each place is
printed with the start and the end of its entry and the start of the next.
"""

from __future__ import annotations

import argparse
import collections
import csv
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True   # write nothing next to the modules it imports
sys.path.insert(0, str(HERE))
import audit_lib as L  # noqa: E402
from show_places import FILES, build_unit  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("check")
    ap.add_argument("n", type=int)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--unit", default="")
    ap.add_argument("--klass", default="")
    ap.add_argument("--exclude", default="raw source|mended source")
    ap.add_argument("--chars", type=int, default=200)
    ap.add_argument("--no-context", action="store_true")
    ap.add_argument("--out", required=True, help="the results folder run_audit.py wrote")
    a = ap.parse_args()
    L.block_network()
    ex = [x for x in a.exclude.split("|") if x]
    with open(Path(a.out) / FILES[a.check], encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t")
                if a.unit in r["unit"] and a.klass in r["class"] and "refrain" not in r["class"]
                and not any(x in r["unit"] for x in ex)]
    print(f"{len(rows)} rows; drawing {min(a.n, len(rows))} with seed {a.seed}")
    pick = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    by = collections.defaultdict(list)
    for r in pick:
        by[r["unit"]].append(r)
    for uid, rs in by.items():
        u = None if a.no_context or uid.split("|")[0].strip() not in (
            "book popup", "book second text", "dictionary", "overview") else build_unit(uid)
        places = {e.place: i for i, e in enumerate(u.entries)} if u else {}
        seqs = u.surah_entries() if u else {}
        for r in rs:
            print("=" * 110)
            print(f"{uid} | {r['place']} | {r['class']} | {r['measure']}")
            p = r["place"].split(" = ")[0]
            if not u or p not in places:
                print("   TEXT:", r["text"][:400])
                continue
            i = places[p]
            e = u.entries[i]
            t = L.norm_ws(e.text)
            print("   START:", t[:a.chars])
            if len(t) > a.chars:
                print("   END  :", t[-a.chars:])
            seq = seqs[e.surah]
            k = seq.index(i)
            if k > 0:
                b = u.entries[seq[k - 1]]
                print(f"   PREV {b.place} END:", L.norm_ws(b.text)[-120:])
            if k + 1 < len(seq):
                n = u.entries[seq[k + 1]]
                print(f"   NEXT {n.place}:", L.norm_ws(n.text)[:140])


if __name__ == "__main__":
    main()
