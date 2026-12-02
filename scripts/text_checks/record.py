"""Record what the checks have checked in the list of texts.

    python scripts/text_checks/record.py \
        [--translations <results folder of translations/run_checks.py>] \
        [--tafsir <results folder of tafsir/run_audit.py>] \
        [--packages <dicts.json the publisher staged>] \
        [--set release_set.txt] [--date YYYY-MM-DD] [--reviewed] [--dry-run]

The list (data/texts.json) says of every text which state of it was checked
(a digest), on which day, and what the checks counted. A build, and the
publisher of the plugin's packages, refuse a text that is not in the list
in the state it has now.

This tool writes only what a results folder proves:
  * a text is recorded as checked in the state named in the folder's
    checked.json, and only when it still has that state now (else: run the
    checks again);
  * a translation's Warsh form (the same ayahs laid on the Warsh numbering)
    is recorded with its Hafs form, for the books of --set that use it;
  * a package is recorded by the files inside it, as the staged dicts.json
    names them: checked when a results folder covers it in that state,
    listed without a check otherwise (the kinds no check reads: a word
    dictionary, a database).

It never touches a fault or a decision (those are a person's lines), and
it refuses to record when a count of a reliable check has risen since the
last record, until someone has looked: --reviewed.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents
            if (p / "release_set.txt").is_file() and (p / "src" / "quran_ebook").is_dir())
sys.path.insert(0, str(ROOT / "src"))
sys.dont_write_bytecode = True

from quran_ebook import texts  # noqa: E402

csv.field_size_limit(10**8)

# The counts kept per text, and which of them come from checks that are
# nearly always right when they fire (a rise there needs a look).
T_COUNTS = {
    "T1": "S1_T1", "T2": "S1_T2", "T3b": "S1_T3b", "T4": "S1_T4_far",
    "T5_damage": "S1_T5_bad_chars", "T5_markup": "S1_T5_markup", "T5_script": "S1_T5_script",
    "T5_note_numbers": "S1_T5_note_numbers", "T5_typo_like": "S1_T5_typo_like",
    "T6": "S1_T6", "T7": "S1_T7",
}
T_WITNESS = ("T3_book_vs_package", "T3_other_pair")
F_COUNTS = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8")
RELIABLE = {"T1", "T3", "T3b", "T5_damage", "T5_markup", "F1", "F6", "F7", "F8"}


def number(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def read_tsv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def kind_of(key: str) -> str:
    if key.startswith("package:"):
        return "package"
    if key.startswith("tafsir:"):
        return "tafsir in popups"
    if key.startswith("qul_tafsir:"):
        return "tafsir as the second text"
    return "translation"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--translations", help="results folder of the translation checks")
    ap.add_argument("--tafsir", help="results folder of the tafsir checks")
    ap.add_argument("--packages", help="the staged dicts.json (output/test_components/dicts.json)")
    ap.add_argument("--set", dest="set_file", default=str(ROOT / "release_set.txt"))
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--reviewed", action="store_true",
                    help="someone has looked at the counts that rose")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    from quran_ebook.config.schema import load_config
    from quran_ebook.data.cache import set_stale_policy
    from quran_ebook.release_set import load_release_set
    set_stale_policy("offline")

    data = texts.read_file()
    data.setdefault("_about", (
        "Every text the books carry and every package the reader's plugin downloads: the state "
        "it was last checked in, what the checks counted, what is known to be wrong with it and "
        "what was decided. Digests, dates and counts are written by scripts/text_checks/record.py; "
        "the faults, their states (open, repaired, accepted, deferred) and 'out' are a person's lines. "
        "The gate that reads this file: src/quran_ebook/texts.py."))
    entries = data.setdefault("texts", {})
    said: list[str] = []
    rose: list[str] = []

    def entry_for(key: str, name: str = "", language: str = "") -> dict:
        e = entries.get(key)
        if e is None:
            e = entries[key] = {"kind": kind_of(key), "name": name, "language": language}
            said.append(f"new in the list: {key} ({name})")
        return e

    def set_counts(e: dict, form: str, counts: dict, key: str) -> None:
        found = e.setdefault("found", {})
        before = found.get(form) if form else found
        before = before or {}
        for c, n in counts.items():
            old = before.get(c)
            if c in RELIABLE and isinstance(n, int) and isinstance(old, int) and n > old:
                rose.append(f"{key}{' [' + form + ']' if form else ''}: {c} {old} -> {n}")
        if form:
            found[form] = counts
        else:
            e["found"] = counts

    # ---- the texts of the books in the set, as they are now
    configs = [load_config(p) for p in load_release_set(args.set_file, ROOT)]
    wanted = texts.texts_of_configs(configs)
    now: dict[tuple[str, str], str] = {}

    def digest_now(key: str, form: str) -> str | None:
        if (key, form) not in now:
            item = wanted.get((key, form))
            now[(key, form)] = texts.digest_of_text(item["slot"], form, item["config"]) if item else None
        return now[(key, form)]

    # ---- translations
    if args.translations:
        res = Path(args.translations)
        score = {r["S1_label"]: r for r in read_tsv(res / "scorecard.tsv") if r.get("S1_label")}
        for c in json.loads((res / "checked.json").read_text(encoding="utf-8")):
            key, form, digest = c["key"], c["form"], c["digest"]
            current = digest_now(key, form)
            if current is not None and current != digest:
                said.append(f"NOT recorded: {key} has another state now than the one the checks read: "
                            "run the checks again")
                continue
            e = entry_for(key, c.get("name", ""), c.get("language", ""))
            row = score.get(c["unit"], {})
            counts = {name: number(row.get(col)) for name, col in T_COUNTS.items()}
            counts["T3"] = sum(number(row.get(col)) or 0 for col in T_WITNESS)
            set_counts(e, form, {k: v for k, v in counts.items() if v is not None}, key)
            if e.get("digests", {}).get(form) != digest:
                said.append(f"state recorded: {key} [{form}]")
            e.setdefault("digests", {})[form] = digest
            e["checked"] = args.date
            # the same ayahs on the Warsh numbering, for the books that use them
            if (key, "warsh") in wanted and current is not None:
                w = digest_now(key, "warsh")
                if e["digests"].get("warsh") != w:
                    said.append(f"state recorded: {key} [warsh] (with its Hafs form)")
                e["digests"]["warsh"] = w

    # ---- tafsir and commentary: the books' units and the packages
    package_checked: dict[str, tuple[str, dict, dict]] = {}
    if args.tafsir:
        res = Path(args.tafsir)
        score = {r["unit"]: r for r in read_tsv(res / "scorecard.tsv")}
        for c in json.loads((res / "checked.json").read_text(encoding="utf-8")):
            key, form, digest = c["key"], c["form"], c["digest"]
            row = score.get(c["unit"], {})
            counts = {k: number(row.get(k)) for k in F_COUNTS}
            counts = {k: v for k, v in counts.items() if v is not None}
            if key.startswith("package:"):
                package_checked[key] = (digest, counts, c)
                continue
            current = digest_now(key, form) if (key, form) in wanted else digest
            if current != digest:
                said.append(f"NOT recorded: {key} [{form}] has another state now than the one the "
                            "checks read: run the checks again")
                continue
            e = entry_for(key, c.get("name", ""), c.get("language", ""))
            set_counts(e, form, counts, key)
            if e.get("digests", {}).get(form) != digest:
                said.append(f"state recorded: {key} [{form}]")
            e.setdefault("digests", {})[form] = digest
            e["checked"] = args.date

    # ---- the plugin's packages, by the files inside
    if args.packages:
        manifest = json.loads(Path(args.packages).read_text(encoding="utf-8"))
        for part in ("dicts", "data"):
            for p in manifest.get(part) or []:
                if not p.get("files"):
                    said.append(f"NOT recorded: package {p['name']} has no list of its files")
                    continue
                key = texts.package_key(p["name"])
                digest = texts.package_digest(p["files"])
                e = entry_for(key, p.get("bookname") or p["name"], p.get("lang") or "")
                if e.get("digest") != digest:
                    said.append(f"state recorded: {key}")
                e["digest"] = digest
                if key in package_checked and package_checked[key][0] == digest:
                    set_counts(e, "", package_checked[key][1], key)
                    e["checked"] = args.date
                elif key in package_checked:
                    said.append(f"{key}: the checks read another build of it than the staged one; "
                                "listed, its check date left as it was")

    for line in said:
        print(" ", line)
    if rose:
        print("  counts of reliable checks that rose since the last record:")
        for line in rose:
            print("    " + line)
        if not args.reviewed:
            print("  NOT written. Look at these places first (the suites' result tables), write a "
                  "fault line where one is due, then run this again with --reviewed.")
            return 1
    if args.dry_run:
        print("  dry run: nothing written")
        return 0
    texts.write_file(data)
    print(f"  written: {texts.LIST_PATH.relative_to(ROOT)} ({len(entries)} texts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
