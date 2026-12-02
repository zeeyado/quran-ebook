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
from quran_ebook.book_version import content_digest, shown_version, version_of  # noqa: E402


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

    def finish() -> int:
        if args.report:
            Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")
        return 0

    if args.base == "none":
        say(f"- no channel to compare with: all {len(built)} books go out with the version "
            f"of this build ({', '.join(this_version)})")
        report["new"] = [p.name for p in built]
        return finish()

    base = args.base.rstrip("/")
    ask = Asker(args.wait)
    try:
        if not ask.there(f"{base}/catalog.json"):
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

    same, changed, new = [], [], []
    for p in built:
        entry = published.get(p.name)
        if entry is None or not entry.get("content"):
            new.append(p)
        elif entry["content"] == content_digest(p):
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
