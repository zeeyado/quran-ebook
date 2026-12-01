"""Show one place of one edition for reading by hand: the Arabic, the
book's text (S1) with its neighbours, and the package's text (S3) when the
edition has one.

usage: python show_place.py --work <work folder> <S1 label> <surah:ayah> [--around 1] [--width 220]
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_json, repo_root  # noqa: E402

ROOT = repo_root()
PKG = ROOT / "output" / "text_data" / "translations"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("label")
    ap.add_argument("ayah")
    ap.add_argument("--around", type=int, default=1)
    ap.add_argument("--width", type=int, default=220)
    args = ap.parse_args()
    work = Path(args.work)
    ar = read_json(work / "arabic.json")
    book = read_json(work / "s1" / f"{args.label}.json")
    meta, ay = book["meta"], book["ayahs"]
    pkg = {}
    if meta["source"] in ("quran_api", "qul") and (PKG / "index.json").exists():
        for e in read_json(PKG / "index.json"):
            if e["qul_id"] == meta["resource_id"]:
                con = sqlite3.connect(f"file:{PKG / e['filename']}?mode=ro", uri=True)
                pkg = {f"{s}:{a}": t for s, a, t in con.execute("select surah, ayah, text from translation")}
    s, a = (int(x) for x in args.ayah.split(":"))
    n = ar["counts"][s - 1]
    w = args.width
    for i in range(max(1, a - args.around), min(n, a + args.around) + 1):
        key = f"{s}:{i}"
        mark = ">>" if i == a else "  "
        print(f"{mark}{key} AR  : {ar['text'][key][:w]}")
        print(f"  {' ' * len(key)} BOOK: {ay[key]['plain'][:w]}")
        if pkg:
            same = " (same)" if pkg.get(key) == ay[key]["plain"] else ""
            print(f"  {' ' * len(key)} PKG : {pkg.get(key, '(none)')[:w]}{same}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
