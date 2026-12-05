#!/usr/bin/env python3
"""The record of what a book is made of, checked on itself.

    python scripts/check_book_record.py [--built DIR] [--set FILE]

The record tells which books a publish is expected to change, and the
publish stops when the built books say otherwise (src/quran_ebook/made_of.py,
scripts/keep_unchanged.py). A fault in the record's own rules would stop
publishes that are right or let through ones that are not, so its rules are
checked here on every run of the workflow, in its first job:

1. the rules on made-up cases (nothing is loaded): what two records
   expect, the lines about changes to the builder, a line that takes
   another back, the parts of a book a reason can reach, a record of
   another form;
2. no field of the data model is without an ingredient;
3. a config's fingerprint does not depend on where its book is written;
4. with --built and --set: for every config of the set, the list its build
   kept beside the book in DIR is the list taken without building.

Exit code 1 when a check fails; each is one line.
"""

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quran_ebook import made_of as M  # noqa: E402
from quran_ebook.config.schema import load_config  # noqa: E402
from quran_ebook.release_set import load_release_set  # noqa: E402

failed: list[str] = []
passed = 0


def check(name: str, condition) -> None:
    global passed
    if condition:
        passed += 1
    else:
        failed.append(name)
        print(f"FAIL  {name}")


def notes_file(notes) -> Path:
    path = Path(tempfile.mkdtemp()) / "lines.json"
    path.write_text(json.dumps({"notes": notes}), encoding="utf-8")
    return path


def refused(notes) -> bool:
    try:
        M.load_notes(notes_file(notes))
    except M.NotesError:
        return True
    return False


def made_up_cases() -> None:
    line = {"id": "L1", "date": "d", "books": ["w-*"], "parts": ["contents"], "line": "one"}
    back = {"id": "U", "date": "d", "books": ["w-*"], "undoes": ["L1"], "line": "takes L1 back"}

    # the file of lines
    check("lines: a line with parts is read", len(M.load_notes(notes_file([line]))) == 1)
    check("lines: a line that takes another back is read", len(M.load_notes(notes_file([line, back]))) == 2)
    check("lines: 'same' as one string is refused",
          refused([{"id": "S", "date": "d", "books": "all", "same": "x*", "line": "x"}]))
    check("lines: 'same' together with 'parts' is refused", refused([{**line, "same": ["a"]}]))
    check("lines: an unknown part is refused", refused([{**line, "parts": ["nonsense"]}]))
    check("lines: 'undoes' of a line that is not there is refused", refused([{**back, "undoes": ["nope"]}]))
    check("lines: two lines with one id are refused", refused([line, line]))
    check("lines: a line without its sentence is refused", refused([{**line, "line": " "}]))
    again = {"id": "U2", "date": "d", "books": ["w-*"], "undoes": ["U"], "line": "takes the taking back, back"}
    check("lines: a line that takes back a line which itself takes one back is refused", refused([line, back, again]))
    check("lines: a line that takes back a 'same' line is refused",
          refused([{"id": "S", "date": "d", "books": "all", "same": ["a*"], "line": "x"},
                   {"id": "V", "date": "d", "books": "all", "undoes": ["S"], "line": "y"}]))

    made = {"translation:quran_api:20:hafs": "t1", "font:a.ttf": "f1", "config": "c"}
    parts = {"chapters": "x", "chapters-text": "x", "stylesheet": "s", "fonts": "f", "contents": "c"}
    books = {f"{name}.epub": {"made_of": dict(made), "content": "c0", "parts": dict(parts)}
             for name in ("w-1", "w-2", "h-1")}
    then = {"schema": M.SCHEMA, "books": copy.deepcopy(books), "builder": {"b.py": "1"}, "notes": []}
    same_now = {"schema": M.SCHEMA, "books": copy.deepcopy(books), "builder": {"b.py": "1"}, "notes": []}
    builder_now = dict(same_now, builder={"b.py": "2"})

    def built(book="h-1.epub", content="c1", **changed_parts):
        out = {name: {"content": entry["content"], "parts": dict(entry["parts"])}
               for name, entry in books.items()}
        if book:
            out[book]["content"] = content
            out[book]["parts"].update(changed_parts)
        return out

    # nothing changed
    e = M.expect(then, same_now, notes=[])
    check("expect: the same record expects nothing", not e["change"] and not e["builder"] and not e["unsaid"])
    check("check: nothing expected, nothing changed: as expected", M.check(e, then, built(book=None))["ok"])
    v = M.check(e, then, built(chapters="y"))
    check("check: a book that changed with no reason stops, with its part",
          not v["ok"] and v["unexpected"] == [{"book": "h-1.epub", "parts": ["chapters"]}])

    # an ingredient changed
    text_now = copy.deepcopy(same_now)
    text_now["books"]["h-1.epub"]["made_of"]["translation:quran_api:20:hafs"] = "t2"
    e = M.expect(then, text_now, notes=[])
    check("expect: a changed ingredient names exactly its book", list(e["change"]) == ["h-1.epub"])
    check("check: that book changed in its chapters: as expected",
          M.check(e, then, built(chapters="y", **{"chapters-text": "y"}))["ok"])
    v = M.check(e, then, built(book=None))
    check("check: that book did not change: stops", not v["ok"] and v["unchanged"][0]["book"] == "h-1.epub")
    v = M.check(e, then, built(chapters="y", stylesheet="t"))
    check("check: a text changed and the stylesheet too: stops as changed further",
          not v["ok"] and v["further"] and v["further"][0]["parts"] == ["stylesheet"])
    first_note = built(chapters="y", contents="d", package="q", notes="n", **{"chapters-text": "y", "notes-text": "n"})
    first_note["h-1.epub"]["parts"]["package"] = "q"
    check("check: a translation that gains its first note may reach the contents page and the package file",
          M.check(e, then, first_note)["ok"])
    config_now = copy.deepcopy(text_now)
    config_now["books"]["h-1.epub"]["made_of"]["config"] = "c2"
    check("check: with the config among the reasons any part may change",
          M.check(M.expect(then, config_now, notes=[]), then, built(chapters="y", stylesheet="t"))["ok"])
    e = M.expect(then, text_now, notes=[{"id": "S", "date": "d", "books": ["h-*"],
                                         "same": ["translation:*"], "line": "why not"}])
    check("expect: a 'same' line takes the ingredient's reason away", not e["change"])

    # the builder changed
    e = M.expect(then, builder_now, notes=[])
    check("expect: the builder changed and no line says so: nothing expected, and said",
          not e["change"] and e["unsaid"] and list(e["builder"]) == ["b.py"])
    e = M.expect(then, builder_now, notes=[line])
    check("expect: a new line names its books", sorted(e["change"]) == ["w-1.epub", "w-2.epub"] and not e["unsaid"])
    check("expect: a line the published books already carry is not new",
          not M.expect(dict(then, notes=["L1"]), builder_now, notes=[line])["change"])
    two = built(book="w-1.epub", contents="d")
    two["w-2.epub"] = {"content": "c1", "parts": dict(parts, contents="d")}
    check("check: the line's books changed in the line's part: as expected", M.check(e, then, two)["ok"])
    two["w-2.epub"]["parts"]["stylesheet"] = "t"
    v = M.check(e, then, two)
    check("check: a book changed beyond its line's parts: stops",
          not v["ok"] and v["further"][0]["book"] == "w-2.epub")
    e = M.expect(then, builder_now, notes=[line, back])
    check("expect: two new lines of which one takes the other back expect nothing",
          not e["change"] and e["unsaid"] and all(item["undone"] for item in e["lines"]))
    e = M.expect(dict(then, notes=["L1"]), builder_now, notes=[line, back])
    check("expect: a line that takes back a PUBLISHED line stands",
          sorted(e["change"]) == ["w-1.epub", "w-2.epub"] and not e["unsaid"])
    said_lines = M.say_expected(M.expect(then, builder_now, notes=[line, back]), then, builder_now)
    check("say: of two new lines that cancel, each is said in its own words",
          any("takes back only lines that were never published" in said for said in said_lines)
          and any("taken back by another new line" in said for said in said_lines))
    other = {"id": "L3", "date": "d", "books": ["h-*"], "parts": ["stylesheet"], "line": "another, never published"}
    both = {"id": "U", "date": "d", "books": ["w-*", "h-*"], "undoes": ["L1", "L3"], "line": "takes both back"}
    e = M.expect(dict(then, notes=["L1"]), builder_now, notes=[line, other, both])
    check("expect: a line that takes back a published and a new line stands for the published line's books only",
          sorted(e["change"]) == ["w-1.epub", "w-2.epub"])
    check("expect: and for the published line's parts when it names none itself",
          e["change"]["w-1.epub"][0]["parts"] == ["contents"])
    e = M.expect(then, builder_now, notes=[{"id": "Z", "date": "d", "books": ["zzz-*"],
                                            "parts": ["contents"], "line": "names nobody"}])
    check("say: a line that names no book is said to", any("names none" in said for said in M.say_expected(e, then, builder_now)))
    e = M.expect(then, same_now, notes=[{"id": "T", "date": "d", "books": ["h-*"],
                                         "parts": ["chapters-text"], "line": "words"}])
    check("check: a line that names the words alone also allows their page",
          M.check(e, then, built(chapters="y", **{"chapters-text": "y"}))["ok"])

    # what cannot be judged, and what cannot be used
    bare = copy.deepcopy(then)
    for entry in bare["books"].values():
        entry.pop("parts")
    v = M.check(M.expect(bare, text_now, notes=[]), bare, built(chapters="y"))
    check("check: a record without parts: the changed book is named as not checked for parts",
          v["ok"] and v["no_parts"] == ["h-1.epub"] and M.say_gaps(v))
    check("record: one of another form is refused, a right one is not",
          M.record_fault({"schema": 9, "books": {}}) and M.record_fault([]) and M.record_fault(then) is None)
    check("record: an older form is told apart from a newer one",
          M.record_is_older({"schema": M.SCHEMA - 1, "books": {}}) and not M.record_is_older({"schema": M.SCHEMA + 1, "books": {}})
          and not M.record_is_older(then))
    check("record: two records of the same books by the same builder are the same bytes",
          json.dumps(M.record(copy.deepcopy(books), notes=[]), sort_keys=True)
          == json.dumps(M.record(copy.deepcopy(books), notes=[]), sort_keys=True)
          and "commit" not in M.record(books, notes=[]))
    check("local: with the cover left out, a book that differs only there counts as the same",
          M.check(M.expect(then, same_now, notes=[]), then, built(cover="k"), ignore_parts=("cover",))["ok"])
    check("readers: only new books", M.for_readers(None, 5, 0, 2)[2].startswith("2 of 5 books are new"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--built", default=None, help="a folder of built books with the lists their build kept")
    ap.add_argument("--set", dest="set_file", default="canary_set.txt",
                    help="the configs to load (default: the sample books)")
    args = ap.parse_args()

    made_up_cases()
    check("the data model: no field without an ingredient: " + "; ".join(M.unnamed_fields()),
          not M.unnamed_fields())

    paths = load_release_set(ROOT / args.set_file, ROOT)
    for path in paths:
        here, elsewhere = load_config(path), load_config(path)
        elsewhere.output.directory = "/another/folder"
        check(f"a config's fingerprint is the same wherever the book is written: {path.name}",
              M.config_digest(here) == M.config_digest(elsewhere))

    compared = 0
    if args.built:
        lists = M.lists_of_configs(paths)
        for name, entry in sorted(lists.items()):
            kept = M.read_beside(Path(args.built) / name)
            if kept is None:
                check(f"the build kept a list beside {name}", False)
                continue
            differ = sorted(k for k in set(kept) | set(entry["made_of"]) if kept.get(k) != entry["made_of"].get(k))
            check(f"{name}: the list the build kept is the list taken without building"
                  + (f" (differs in: {', '.join(differ)})" if differ else ""), not differ)
            compared += 1

    print(f"the record of what a book is made of: {passed} checks passed, {len(failed)} failed"
          + (f"; {compared} built books compared with their lists taken without building" if args.built else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
