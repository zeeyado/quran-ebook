"""Every repair of data/translation_patches.json, read against its neighbours.

A repair changes one ayah, and its witness speaks about that ayah. Two
things can go wrong that the witness does not show. This check asks both
of every repair on file, and of proposed repairs before they are written:

TWICE  Text that a repair ADDS may stand in the ayah beside it already.
       An ayah that stops early can have its end at the start of the next
       ayah of the same copy: an end taken from another copy would then
       stand twice.
GONE   Text that a repair CUTS may stand nowhere else. A cut is safe when
       the words are a copy of words that stay (an ayah's text twice, the
       next ayah's words after its own). Words that stand nowhere else
       leave the book, and they may be the only witness of what another
       ayah lacks. The cut is laid beside the place of the surah that
       holds the longest stretch of it; what is left over counts as found
       only as a passage (three words in a row) of some other place.

The answer is two ranked lists for a reader, not a verdict: the places at
the top are read. Texts are compared as letters, marks and digits, case
and punctuation aside (two hands type the same words with other marks).
A word is what stands between spaces (Thai writes spaces between
phrases: there a "word" is a phrase, and the lists are coarser); in a text
with no spaces at all every character counts as one.

usage: python repairs_check.py [--proposed FILE ...] [--day YYYY-MM-DD]
                               [--top N] [--out FILE.tsv]

--proposed  a file of entries in the form of the repair file, not written
            yet: they are checked as if they were in it (this is how a
            batch is checked before its second reading)
--day       list only the repairs of that day (all repairs are applied)
--top       how many places of each list are printed (default 12)
--out       every place of both lists, as a table

Run it after any change to the repair file. It reads the cache and the
bundled texts only (offline).
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

import regex

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import nfc, offline_guard, read_json, repo_root  # noqa: E402
from load_sets import raw_chapter, raw_plain  # noqa: E402

ROOT = repo_root()
_LMN = regex.compile(r"[\p{L}\p{M}\p{N}]")


def text_of(key: str) -> tuple[dict, int, int]:
    """A repair's key as (the text it belongs to, surah, ayah)."""
    parts = key.split(":")
    surah, ayah = int(parts[-2]), int(parts[-1])
    head = parts[:-2]
    if len(head) == 1:
        meta = {"source": "quran_api", "resource_id": int(head[0]), "edition": ""}
    elif head[0] == "qul":
        meta = {"source": "qul", "resource_id": int(head[1]), "edition": ""}
    elif head[0] in ("local", "fawazahmed0", "quranenc"):
        meta = {"source": head[0], "resource_id": None, "edition": head[1]}
    else:
        raise SystemExit(f"a repair key of a form this check does not know: {key}")
    return meta, surah, ayah


def letters(word: str) -> str:
    return "".join(c for ch in nfc(word) if _LMN.match(ch) for c in ch.casefold())


def words(text: str) -> list[tuple[str, str]]:
    """A text as [(the word as written, its letters)], note marks and tags
    taken out. Without spaces: one character a word."""
    plain = raw_plain(text)
    pieces = plain.split()
    if len(pieces) <= 2 and len(plain) > 40:
        pieces = [ch for ch in plain if not ch.isspace()]
    return [(w, letters(w)) for w in pieces if letters(w)]


def runs(old: list[tuple[str, str]], new: list[tuple[str, str]]):
    """What a repair takes out and what it puts in: runs of words, each with
    its place ('start', 'end', 'inside', 'all') in its own text."""
    match = difflib.SequenceMatcher(None, [w[1] for w in old], [w[1] for w in new], autojunk=False)
    cut, added = [], []
    for tag, i1, i2, j1, j2 in match.get_opcodes():
        if tag in ("replace", "delete"):
            cut.append((old[i1:i2], _place(i1, i2, len(old))))
        if tag in ("replace", "insert"):
            added.append((new[j1:j2], _place(j1, j2, len(new))))
    return cut, added


def _place(a: int, b: int, n: int) -> str:
    if a == 0 and b == n:
        return "all"
    return "start" if a == 0 else "end" if b == n else "inside"


def shared_run(a: str, b: str) -> int:
    """The longest run of letters two texts share."""
    if not a or not b:
        return 0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b)).size


def in_order(run: list[str], other: list[str]) -> int:
    """How many words of a run stand in another stretch of words, in the
    same order."""
    if not run or not other:
        return 0
    blocks = difflib.SequenceMatcher(None, run, other, autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks)


PASSAGE = 3   # words in a row that count as a copied passage


def longest(run: list[str], other: list[str]) -> tuple[int, int, int]:
    """The longest stretch of words two lists share: (where in the first,
    where in the second, how many words)."""
    if not run or not other:
        return 0, 0, 0
    m = difflib.SequenceMatcher(None, run, other, autojunk=False).find_longest_match(0, len(run), 0, len(other))
    return m.a, m.b, m.size


def stretches(indexes: list[int]) -> list[tuple[int, int]]:
    """Runs of neighbouring numbers, each as (first, one past the last)."""
    out: list[tuple[int, int]] = []
    for i in indexes:
        if out and out[-1][1] == i:
            out[-1] = (out[-1][0], i + 1)
        else:
            out.append((i, i + 1))
    return out


def show(run: list[tuple[str, str]], limit: int = 110) -> str:
    text = " ".join(w[0] for w in run)
    return text if len(text) <= limit else text[: limit - 30] + " ... " + text[-25:]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--proposed", action="append", default=[], type=Path)
    ap.add_argument("--day")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    offline_guard()

    repairs = {k: v for k, v in read_json(ROOT / "data" / "translation_patches.json").items()
               if not k.startswith("_")}
    on_file = len(repairs)
    proposed: set[str] = set()
    for path in args.proposed:
        for k, v in read_json(path).items():
            if not k.startswith("_"):
                repairs[k] = v
                proposed.add(k)

    # Every surah that has a repair: as the source serves it, and with all repairs in.
    chapters: dict[tuple, tuple[list[dict], list[str]]] = {}
    stale: list[str] = []
    for key, entry in repairs.items():
        meta, surah, ayah = text_of(key)
        ident = (meta["source"], meta["resource_id"], meta["edition"], surah)
        if ident not in chapters:
            raw = raw_chapter(meta, surah)
            if raw is None:
                raise SystemExit(f"{key}: the text is not in the cache; fetch it first")
            chapters[ident] = (raw, [v.get("text", "") for v in raw])
        raw, repaired = chapters[ident]
        if " ".join(raw[ayah - 1].get("text", "").split()) != " ".join(entry["upstream"].split()):
            stale.append(key)
            continue
        repaired[ayah - 1] = entry["fixed"]

    twice, gone = [], []
    for key, entry in repairs.items():
        if key in stale or (args.day and entry.get("patched") != args.day and key not in proposed):
            continue
        meta, surah, ayah = text_of(key)
        raw, repaired = chapters[(meta["source"], meta["resource_id"], meta["edition"], surah)]
        cut, added = runs(words(entry["upstream"]), words(entry["fixed"]))
        before = [w[1] for w in words(repaired[ayah - 2])] if ayah > 1 else []
        after = [w[1] for w in words(repaired[ayah])] if ayah < len(repaired) else []
        for run, place in added:
            run_words = [w[1] for w in run]
            # Where two ayahs meet: an end that was added, against the start of
            # the next ayah (twice as many words as were added); a start that
            # was added, against the end of the ayah before.
            seam = 0
            if place in ("end", "all"):
                seam = in_order(run_words, after[: 2 * len(run_words)])
            if place in ("start", "all"):
                seam = max(seam, in_order(run_words, before[-2 * len(run_words):]))
            run_letters = "".join(run_words)
            anywhere = max(shared_run(run_letters, "".join(before)), shared_run(run_letters, "".join(after)))
            twice.append((seam, anywhere, len(run_words), len(run_letters), key, place, show(run)))
        if cut:
            # Where else the surah holds these words, all repairs in: every ayah's
            # text (this ayah's own kept text too) and every note.
            elsewhere: list[tuple[str, list[str]]] = []
            for n, text in enumerate(repaired, 1):
                elsewhere.append((f"{surah}:{n}", [w[1] for w in words(text)]))
                for note_id, note in (raw[n - 1].get("foot_notes") or {}).items():
                    elsewhere.append((f"note {note_id}", [w[1] for w in words(str(note))]))
        for run, place in cut:
            run_words = [w[1] for w in run]
            places, found = [], set()
            # The place that holds the longest stretch of these words, and
            # what of the cut stands there in the same order.
            where, held = max(elsewhere, key=lambda item: longest(run_words, item[1])[2])
            if longest(run_words, held)[2]:
                blocks = difflib.SequenceMatcher(None, run_words, held, autojunk=False).get_matching_blocks()
                found = {i for block in blocks for i in range(block.a, block.a + block.size)}
                places.append(where)
            # What is left may be a copy of another place (an ayah's own text,
            # then the end of the ayah before). Only a passage counts there:
            # PASSAGE words in a row. One or two words stand in many ayahs.
            again = True
            while again:
                again = False
                for start, end in stretches([i for i in range(len(run)) if i not in found]):
                    if end - start < PASSAGE:
                        continue
                    piece = run_words[start:end]
                    where, held = max(elsewhere, key=lambda item: longest(piece, item[1])[2])
                    at, _, size = longest(piece, held)
                    if size >= PASSAGE:
                        found.update(range(start + at, start + at + size))
                        if where not in places:
                            places.append(where)
                        again = True
            missing = [run[i][0] for i in range(len(run)) if i not in found]
            gone.append((sum(len(letters(w)) for w in missing), len(run), key, ", ".join(places) or "nowhere",
                         " ".join(missing), show(run)))

    # Ranked by how much of an added run stands where the two ayahs meet: many
    # words, and a large share of the run (five of seven before five of thirty).
    twice.sort(key=lambda r: (-(r[0] * r[0] / r[2]), -r[1], r[4]))
    gone.sort(key=lambda r: (-r[0], r[2]))
    scope = f"the repairs of {args.day}" if args.day else "every repair"
    print(f"{on_file} repairs on file, {len(proposed)} proposed; listed: {scope}")
    for key in stale:
        print(f"  NOT READ: {key}: the text in the cache is not the entry's damaged text")
    print(f"\nTWICE: text a repair adds, against the ayah before and the ayah after it "
          f"({len(twice)} added runs; first the most words that stand where the two ayahs meet)")
    for seam, anywhere, n_words, n_letters, key, place, text in twice[: args.top]:
        mark = "  (proposed)" if key in proposed else ""
        print(f"  {key}{mark}: {n_words} words added ({place}); {seam} of them stand where the neighbour meets it; "
              f"longest stretch shared with a neighbour: {anywhere} of {n_letters} letters")
        print(f"      added: {text}")
    print(f"\nGONE: text a repair cuts, and the words of it that stand nowhere else in the surah "
          f"({len(gone)} cut runs; the most letters not found first)")
    for score, size, key, where, missing, text in gone[: args.top]:
        mark = "  (proposed)" if key in proposed else ""
        print(f"  {key}{mark}: {size} words cut; they stand in: {where}; found nowhere: {missing or 'none'}")
        print(f"      cut: {text}")
    if args.out:
        rows = ["list\tkey\tscore\tsize\tdetail\ttext"]
        rows += [f"twice\t{k}\t{m}\t{n}\tat the {p}; longest shared stretch {a} of {c} letters\t{t}"
                 for m, a, n, c, k, p, t in twice]
        rows += [f"gone\t{k}\t{s}\t{n}\tthey stand in {w}; found nowhere: {x}\t{t}" for s, n, k, w, x, t in gone]
        args.out.write_text("\n".join(rows) + "\n", encoding="utf-8")
        print(f"\nevery place: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
