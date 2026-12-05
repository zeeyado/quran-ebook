#!/usr/bin/env python3
"""A book keeps its version until it changes.

    python scripts/keep_unchanged.py --base <download address of the channel as published>
                                     [--dir output] [--report output/kept.json] [--dry-run]

Run after a build and before the catalog is written. Every newly built book
is compared with the book of the same name that the channel has now, by the
digest of its content: the book without the version text and the build's
date (src/quran_ebook/book_version.py; the channel's catalog names it for
every book).

  the same content      the published file is fetched, checked against the
                        catalog (size, checksum, and its content digest
                        taken again), and put in the place of the built
                        one. The book keeps its bytes and so its version:
                        a reader's device sees no update for it.
  another content, or   the built file stays. It goes out with the version
  a book the channel    of this build.
  does not have

Nothing is kept when the channel has no catalog (a first publish), or a
catalog without content digests (a publish from before this rule): every
book then goes out with this build's version, once.

A published book that cannot be fetched stops the run: to go on would give
an unchanged book a new version, which is what this step is there to
prevent. The channel is not touched by this script.

**Before that, the record says which books are EXPECTED to change, and the
built books are checked against it, both ways** (src/quran_ebook/made_of.py).
The channel carries a record of what each of its books is made of
(books-record.json: every ingredient with its fingerprint, the builder's
own files, the lines about changes to the builder that the books already
carry). The lists of this build are set beside it: a book whose data,
fonts or config differ is expected to change, and so is a book that a new
line of data/book_changes.json names. A built book that changed without
such a reason, or that has one and did not change, or that changed in a
part none of its reasons reaches, stops the run here: nothing is kept,
nothing is published, and the run names the books with the parts that
differ or the reasons that did not take. A channel whose catalog names no
record (published before books had one) cannot be checked that way, once.
A catalog that names a record which does not answer, or is another file,
or gives a book another content digest or version than the catalog does,
stops the run: that is never taken for "no record". Nor is a catalog that
does not answer at once taken for "no channel": it is asked again for as
long as --wait says. This step writes the record of the books it leaves in
the folder, and the publish carries it to the channel.

In a practice run (the environment says PUBLISH=practice) the few sample
books are compared with the test channel and published to scratch pages:
the channel's other books are counted in one line, and none of them leaves.

--base none: there is no channel to compare with (a version tag before the
first release that has a catalog, or a pre-release); the script says so and
keeps nothing.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from check_channel import Asker, in_parallel, say  # noqa: E402
from quran_ebook import made_of  # noqa: E402
from quran_ebook.book_version import content_digest, digests_of, shown_version, version_of  # noqa: E402


def there_for_sure(ask: Asker, url: str, wait: int) -> bool:
    """Does the address answer? A "no" is believed only when it is still a
    "no" after `wait` seconds of asking: a channel's page is gone for a
    moment while another publish puts the new page in its place, and a
    catalog that seems absent then would send every book out unchecked."""
    import time

    until = time.monotonic() + max(wait, 0)
    while True:
        if ask.there(url):
            return True
        if time.monotonic() >= until:
            return False
        time.sleep(min(5, max(until - time.monotonic(), 0.1)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True,
                    help="where the channel's files are downloaded from, or 'none'")
    ap.add_argument("--dir", default="output", help="the folder of built books")
    ap.add_argument("--report", default=None, help="write what was kept as JSON here")
    ap.add_argument("--wait", type=int, default=120,
                    help="how long an address that fails is asked again (seconds)")
    ap.add_argument("--dry-run", action="store_true", help="say what would be kept, replace nothing")
    args = ap.parse_args()

    out_dir = (ROOT / args.dir) if not os.path.isabs(args.dir) else Path(args.dir)
    built = sorted(out_dir.glob("*.epub"))
    say(f"### Which books changed since the channel's last publish? ({len(built)} built)")
    if not built:
        say("- no built book in " + str(out_dir))
        return 1
    this_version = sorted({version_of(p) or "?" for p in built})
    report = {"base": args.base, "built": len(built), "kept": [], "new": [], "changed": []}

    # What each built book is made of: the list its build kept beside it.
    lists = {p.name: made_of.read_beside(p) for p in built}
    without = sorted(name for name, made in lists.items() if made is None)
    if without:
        say(f"- STOPPED: {len(without)} built book(s) have no list of what they are made of beside "
            f"them (the folder {made_of.SIDE_FOLDER}/): they were built by an older builder. Build again.")
        for name in without[:10]:
            say(f"  - {name}")
        return 1
    # the lines about changes to the builder, read once (a file that cannot
    # be read stops the run here, in plain words)
    try:
        notes = made_of.load_notes()
    except made_of.NotesError as e:
        say(f"- STOPPED: the lines about changes to the builder (data/book_changes.json) cannot be read: {e}")
        return 1
    # one reading of every built book: its content digest and its parts
    info = {}
    for p in built:
        content, parts = digests_of(p)
        info[p.name] = {"content": content, "parts": parts}

    def write_report() -> None:
        if args.report:
            Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")

    expected = None       # what the record expected, once a channel's record was read
    told: list[str] = []  # what this publish changed, as a release's text says it

    def finish() -> int:
        # What changed, for the text of the page this is published to
        if told and not args.dry_run:
            (out_dir / "books-changes.md").write_text("\n".join(told) + "\n", encoding="utf-8")
        # The record of the books as this step leaves them (a kept book is
        # the published file): the publish carries it to the channel, and
        # the next publish compares with it.
        # (a kept file has the content, and so the parts, of the built one:
        # that is what it was kept for, and what its fetch checked)
        if not args.dry_run:
            books = {p.name: {"made_of": lists[p.name], "content": info[p.name]["content"],
                              "parts": info[p.name]["parts"], "version": version_of(p)} for p in built}
            (out_dir / made_of.RECORD_NAME).write_text(
                json.dumps(made_of.record(books, notes=notes), ensure_ascii=False,
                           separators=(",", ":")) + "\n", encoding="utf-8")
            say(f"- the record of what these {len(books)} books are made of is written "
                f"({made_of.RECORD_NAME}); the next publish compares with it")
        write_report()
        return 0

    if args.base == "none":
        say(f"- no channel to compare with: all {len(built)} books go out with the version "
            f"of this build ({', '.join(this_version)})")
        report["new"] = [p.name for p in built]
        return finish()

    base = args.base.rstrip("/")
    ask = Asker(args.wait)
    try:
        if not there_for_sure(ask, f"{base}/catalog.json", args.wait):
            say(f"- the channel has no catalog yet ({base}): all {len(built)} books go out "
                f"with the version of this build ({', '.join(this_version)})")
            report["new"] = [p.name for p in built]
            return finish()
        catalog = json.loads(ask.get(f"{base}/catalog.json"))
    except (RuntimeError, urllib.error.URLError, ValueError) as e:
        say(f"- STOPPED: the channel's catalog could not be read ({e})")
        return 1
    published = {v["filename"]: v for v in catalog.get("variants", [])}
    with_digest = sum(1 for v in published.values() if v.get("content"))
    if not with_digest:
        say(f"- the channel's catalog names no content digests (it was published before books "
            f"kept their versions): all {len(built)} books go out with the version of this "
            f"build ({', '.join(this_version)})")
        report["new"] = [p.name for p in built]
        return finish()

    # What the record expects of this publish, and whether the built books
    # are that: before any published file is fetched. The catalog names its
    # record; only a catalog that names none is "a channel without one".
    named = catalog.get("record")
    if named is not None and not (isinstance(named, dict) and isinstance(named.get("sha256"), str)):
        say("- STOPPED: the channel's catalog names its record in a form that cannot be read. "
            "Nothing is checked, nothing is published.")
        return 1
    then = None
    if named is None:
        say("- the channel has no record yet of what its books are made of (its catalog names "
            "none: it was published before books had one). Nothing is expected or checked by "
            "the record this once")
    else:
        try:
            raw = ask.get(f"{base}/{made_of.RECORD_NAME}")
        except (RuntimeError, urllib.error.URLError) as e:
            say("- STOPPED: the channel's catalog names a record of what its books are made of, "
                f"and that record does not answer ({e}). Nothing is checked, nothing is "
                "published. Run again.")
            return 1
        if hashlib.sha256(raw).hexdigest() != named["sha256"]:
            say("- STOPPED: the channel's record of what its books are made of is not the file "
                "its catalog names (another publish may be under way). Nothing is checked, "
                "nothing is published. Run again.")
            return 1
        try:
            then = json.loads(raw)
        except ValueError as e:
            say(f"- STOPPED: the channel's record of what its books are made of cannot be read ({e})")
            return 1
        if made_of.record_is_older(then):
            say(f"- the channel's record of what its books are made of is of an older form "
                f"(schema {then['schema']}; this builder writes {made_of.SCHEMA}). Nothing is "
                "expected or checked by the record this once; this publish writes the new form")
            then = None
    if then is not None:
        fault = made_of.record_fault(then)
        if fault:
            say(f"- STOPPED: the channel's record of what its books are made of cannot be used: {fault}")
            return 1
        apart = sorted(name for name, v in published.items() if v.get("content")
                       and (then["books"].get(name, {}).get("content") != v["content"]
                            or then["books"].get(name, {}).get("version") != v.get("version")))
        if apart:
            say(f"- STOPPED: the channel's record and its catalog say different things about "
                f"{len(apart)} book(s) (the first: {apart[0]}). Nothing is checked, nothing is published.")
            return 1
        now = made_of.record({name: {"made_of": made} for name, made in lists.items()}, notes=notes)
        expected = made_of.expect(then, now, notes=notes)
        for line in made_of.say_expected(expected, then, now):
            say(line)
        verdict = made_of.check(expected, then, info)
        report["expected"] = {"change": expected["change"], "lines": expected["lines"],
                              "builder": expected["builder"]}
        for line in made_of.say_gaps(verdict):
            say(line)
        if not verdict["ok"]:
            report["stopped"] = {k: verdict[k] for k in ("unexpected", "unchanged", "further")}
            say("- STOPPED: the built books are not what the record expects. No built book was "
                "replaced, nothing is published.")
            for line in made_of.say_verdict(verdict):
                say(line)
            write_report()
            return 1
        say("- the built books are what the record expects")

    same, changed, new = [], [], []
    for p in built:
        entry = published.get(p.name)
        if entry is None or not entry.get("content"):
            new.append(p)
        elif entry["content"] == info[p.name]["content"]:
            same.append((p, entry))
        else:
            changed.append((p, entry))

    def fetch(item):
        """The published file of one book, checked, beside the built one."""
        p, entry = item
        data = ask.get(f"{base}/{p.name}")
        if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise RuntimeError("the published file is not the one the catalog names")
        with tempfile.NamedTemporaryFile(dir=p.parent, suffix=".published", delete=False) as tmp:
            tmp.write(data)
        tmp_path = Path(tmp.name)
        if content_digest(tmp_path) != entry["content"]:
            tmp_path.unlink()
            raise RuntimeError("the published file's content is not the one the catalog names")
        return tmp_path

    # every published file is fetched and checked first; a built file is
    # replaced only when all of them are in hand
    fetched = in_parallel(fetch, same)
    failed = [f"{p.name}: {err}" for (p, _entry), _tmp, err in fetched if err]
    if failed:
        for _item, tmp_path, _err in fetched:
            if tmp_path:
                tmp_path.unlink(missing_ok=True)
        say(f"- STOPPED: {len(failed)} published book(s) could not be fetched or are not what "
            "the catalog names. No built book was replaced, nothing was published. Run again.")
        for line in failed[:10]:
            say(f"  - {line}")
        return 1
    for (p, _entry), tmp_path, _err in fetched:
        report["kept"].append({"filename": p.name, "version": version_of(tmp_path)})
        if args.dry_run:
            tmp_path.unlink()
        else:
            tmp_path.replace(p)

    report["changed"] = [{"filename": p.name, "was": e.get("version"),
                          "now": version_of(p)} for p, e in changed]
    report["new"] = [p.name for p in new]
    kept_versions: dict[str, int] = {}
    for k in report["kept"]:
        kept_versions[shown_version(k["version"])] = kept_versions.get(shown_version(k["version"]), 0) + 1
    verb = "would keep" if args.dry_run else "keep"
    say(f"- {len(same)} of {len(built)} books have the same content as on the channel: they "
        f"{verb} their published file and their version"
        + (" (" + ", ".join(f"{v}: {n}" for v, n in sorted(kept_versions.items())) + ")"
           if kept_versions else ""))
    say(f"- {len(changed)} changed: they go out with the version of this build "
        f"({', '.join(shown_version(v) for v in this_version)})")
    for p, e in changed[:40]:
        say(f"  - {p.name} (was {shown_version(e.get('version')) or 'without a version'})")
    if len(changed) > 40:
        say(f"  - and {len(changed) - 40} more")
    if new:
        say(f"- {len(new)} are new on the channel")
        for p in new[:20]:
            say(f"  - {p.name}")
    told.extend(made_of.for_readers(expected, len(built), len(changed), len(new)))
    gone = sorted(set(published) - {p.name for p in built})
    if gone and os.environ.get("PUBLISH") == "practice":
        # a practice run builds its few sample books and publishes them to
        # scratch pages: the channel it compares with is not touched
        say(f"- the channel's other {len(gone)} books are not part of a practice run: "
            "nothing leaves the channel")
    elif gone:
        say(f"- {len(gone)} book(s) of the channel are not in this build and leave it")
        for name in gone[:20]:
            say(f"  - {name}")
    return finish()


if __name__ == "__main__":
    sys.exit(main())
