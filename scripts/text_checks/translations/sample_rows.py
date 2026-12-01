"""Print a reproducible sample of flagged rows of one result table, for
reading by hand.

usage: python sample_rows.py <table.tsv> [--where col=value ...] [--n 20] [--seed 1]
"""
from __future__ import annotations

import argparse
import csv
import random
import sys

csv.field_size_limit(10**8)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("table")
    ap.add_argument("--where", nargs="*", default=[])
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--cols", default="")
    args = ap.parse_args()
    with open(args.table, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    for cond in args.where:
        col, _, val = cond.partition("=")
        if val.startswith("~"):
            rows = [r for r in rows if val[1:] in r[col]]
        elif val.startswith("!"):
            rows = [r for r in rows if r[col] != val[1:]]
        else:
            rows = [r for r in rows if r[col] == val]
    print(f"{len(rows)} rows match", file=sys.stderr)
    random.Random(args.seed).shuffle(rows)
    cols = args.cols.split(",") if args.cols else None
    for r in rows[: args.n]:
        print(" | ".join(r[c] for c in cols) if cols else " | ".join(r.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
