#!/usr/bin/env python3
"""Check a published channel from the outside, as a reader's device sees it.

A publish can say "done" while a reader gets nothing: a link that leads
nowhere, a file that is not the one that was built, a feed of yesterday.
This check asks the public addresses, with no login, and compares what
comes back with what the catalog says:

    catalog     catalog.json is there, and (with --catalog) is the built one
    books       every book of the catalog answers, with the size the
                catalog gives; a few are fetched whole and their checksum
                is compared, and the version on their title page must
                be the one their catalog entry names (a book keeps its
                version until it changes)
    lists       renamed-files.csv is there (a channel carries it)
    feeds       the OPDS feeds answer, as XML and as OPDS 2.0; every feed
                is read, and every book link in it must be a book of the
                catalog at the channel's own address; with --feeds-dir the
                site must show exactly the feeds that were built
    plugin      (--plugin-files) the list of the plugin's files is there,
                and every file it names answers with its size; the small
                ones are fetched whole, their checksum is compared, and
                each must hold only files of its own kind (a plugin
                package: modules, LICENSE, README.md; nothing else that
                lay in a folder). --plugin-files-if-any does the same
                when the channel has such a list, and says so when it has
                none.

A page that was published a moment ago can take a minute to show: an
address that fails is asked again for a while before it counts as a fault.

Usage:
    check_channel.py --channel test|practice [--catalog FILE]
                     [--feeds-dir DIR] [--no-feeds]
                     [--plugin-files | --plugin-files-if-any]
                     [--version VERSION] [--sample N] [--wait SECONDS]
    check_channel.py --books-base URL [--feeds-base URL] ...

Exit code 1 when a reader would meet a fault. Stdlib only, no login.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

AGENT = "quran-ebook-channel-check"
SMALL = 6 * 1024 * 1024   # a plugin file up to this size is fetched whole


def say(line: str = "") -> None:
    print(line, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(line + "\n")


class Asker:
    """Asks public addresses; an address that fails is asked again until
    `wait` seconds have passed since the first question."""

    def __init__(self, wait: int):
        self.deadline = time.monotonic() + wait

    def _open(self, url: str, headers: dict | None = None):
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
        return urllib.request.urlopen(req, timeout=60)

    def _again(self, attempt: int) -> bool:
        if time.monotonic() >= self.deadline:
            return False
        time.sleep(min(5 + attempt * 2, 15))
        return True

    def get(self, url: str) -> bytes:
        attempt = 0
        while True:
            try:
                with self._open(url) as r:
                    return r.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                attempt += 1
                if not self._again(attempt):
                    raise RuntimeError(f"{url}: {e}") from None

    def there(self, url: str) -> bool:
        """Asked once: does the address answer at all? (404 = no.)"""
        try:
            with self._open(url, {"Range": "bytes=0-0"}):
                return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            raise RuntimeError(f"{url}: {e}") from None

    def size(self, url: str) -> int:
        """The size of what is behind an address, without fetching it."""
        attempt = 0
        while True:
            try:
                with self._open(url, {"Range": "bytes=0-0"}) as r:
                    content_range = r.headers.get("Content-Range", "")
                    if "/" in content_range:
                        return int(content_range.rsplit("/", 1)[1])
                    return int(r.headers.get("Content-Length", "-1"))
            except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
                attempt += 1
                if not self._again(attempt):
                    raise RuntimeError(f"{url}: {e}") from None


# What a package of the plugin's files may hold, by kind. A file of another
# kind is a fault: a package once went out with a file that lay in the
# plugin's folder and was no part of the plugin (2026-12-01). A new kind of
# file in a package is a decision: it gets its line here first.
#   the plugin        quran.koplugin/<module>.lua, fonts/<face>.ttf, LICENSE, README.md
#   a dictionary      <name>/<name>.ifo .idx .dict .dict.dz .syn
#   a data package    <name>/<file>.sqlite
# The plugin's fonts/ holds the faces it draws its own pages in (since
# 2026-12-11: King Fahd's Hafs face), a TrueType file each, no folder in it.
_PLUGIN_ENTRY = re.compile(r"quran\.koplugin/(?:[a-z_0-9]+\.lua|fonts/[A-Za-z0-9_-]+\.ttf|LICENSE|README\.md)")


def package_faults(kind: str, name: str, data: bytes | Path) -> list[str]:
    """The entries of a package that are not of its kind, as sentences.

    kind: "plugin", "dict" or "data"; name: the package's own name (the
    folder inside it); data: the zip, as bytes or as a file.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data) if isinstance(data, bytes) else data) as zf:
            entries = [n for n in zf.namelist() if not n.endswith("/")]
    except (zipfile.BadZipFile, OSError) as e:
        return [f"the package {name} cannot be read as a zip: {e}"]
    if kind == "plugin":
        ok = _PLUGIN_ENTRY.fullmatch
        what = "a plugin file (a module, a face in fonts/, LICENSE, README.md)"
        if "quran.koplugin/_meta.lua" not in entries:
            return ["the plugin package holds no quran.koplugin/_meta.lua"]
    elif kind == "dict":
        ok = re.compile(re.escape(name) + "/" + re.escape(name) + r"\.(?:ifo|idx|dict|dict\.dz|syn)").fullmatch
        what = "a file of this dictionary"
    else:
        ok = re.compile(re.escape(name) + r"/[A-Za-z0-9_.-]+\.sqlite").fullmatch
        what = "a data file"
    if not entries:
        return [f"the package {name} is empty"]
    return [f"the package {name} holds {entry}, which is not {what}" for entry in entries if not ok(entry)]


def inner_list_faults(entry: dict, data: bytes | Path) -> list[str]:
    """Where the file list's own account of what is inside a package (its
    "files": name, size and sha256 of each) is not what the package holds,
    as sentences. An entry without that account has no fault.

    The plugin trusts this account: it compares files that lie on a device
    without a record of their install with it, to say which version they are.
    """
    listed = entry.get("files")
    if listed is None:
        return []
    name = entry.get("name", "?")
    try:
        with zipfile.ZipFile(io.BytesIO(data) if isinstance(data, bytes) else data) as zf:
            real = {}
            for info in zf.infolist():
                if info.is_dir():
                    continue
                inner = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
                real[inner] = (info.file_size, hashlib.sha256(zf.read(info)).hexdigest())
    except (zipfile.BadZipFile, OSError) as e:
        return [f"the package {name} cannot be read as a zip: {e}"]
    said = {f.get("name"): (f.get("size"), f.get("sha256")) for f in listed}
    if said == real:
        return []
    other = sorted(str(n) for n in set(said) ^ set(real)) \
        or sorted(str(n) for n in said if said[n] != real.get(n))
    return [f"the file list names other files inside {name} than the package holds "
            f"({', '.join(other[:4])})"]


def in_parallel(fn, items, workers: int = 8):
    """[(item, result or None, error or None)] in the order of items."""
    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [(item, pool.submit(fn, item)) for item in items]
        for item, future in futures:
            try:
                out.append((item, future.result(), None))
            except Exception as e:  # noqa: BLE001  (every fault is reported)
                out.append((item, None, str(e)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--channel", help="test or practice: the addresses are the channel's own")
    ap.add_argument("--books-base", help="where the books are served from")
    ap.add_argument("--feeds-base", help="where the feeds are served from")
    ap.add_argument("--catalog", help="the built catalog.json: the published one must be the same")
    ap.add_argument("--feeds-dir", help="the built feeds: the site must show exactly these")
    ap.add_argument("--no-feeds", action="store_true")
    ap.add_argument("--plugin-files", action="store_true", help="also check dicts.json and the files it names")
    ap.add_argument("--plugin-files-if-any", action="store_true",
                    help="the same, when the channel has a dicts.json; no fault when it has none")
    ap.add_argument("--version", help="the version of the run: a book whose catalog entry names "
                                     "no version must show this one on its title page")
    ap.add_argument("--sample", type=int, default=3, help="books fetched whole (default 3)")
    ap.add_argument("--wait", type=int, default=240, help="seconds a failing address is asked again (default 240)")
    args = ap.parse_args()

    if args.channel:
        from publish import CHANNELS, DOWNLOAD, SITE
        ch = CHANNELS[args.channel]
        books_base = f"{DOWNLOAD}/{ch['tag']}"
        feeds_base = f"{SITE}/{ch['site']}/opds"
    elif args.books_base:
        books_base, feeds_base = args.books_base.rstrip("/"), (args.feeds_base or "").rstrip("/")
    else:
        ap.error("give --channel or --books-base")
    if args.no_feeds:
        feeds_base = ""

    ask = Asker(args.wait)
    faults: list[str] = []
    say(f"### The channel from the outside: {books_base}")

    # --- the catalog -----------------------------------------------------
    try:
        raw = ask.get(f"{books_base}/catalog.json")
        catalog = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        say(f"- **fault:** the catalog does not answer: {e}")
        sys.exit(1)
    variants = catalog["variants"]
    if args.catalog:
        if hashlib.sha256(raw).hexdigest() != hashlib.sha256(Path(args.catalog).read_bytes()).hexdigest():
            faults.append("catalog.json on the channel is not the built one")
    say(f"- catalog.json answers: {len(variants)} books"
        + (", the same file as the built one" if args.catalog and not faults else ""))

    # --- the books -------------------------------------------------------
    results = in_parallel(lambda v: ask.size(f"{books_base}/{v['filename']}"), variants)
    wrong = 0
    for v, size, err in results:
        if err:
            faults.append(f"book does not answer: {v['filename']} ({err})"); wrong += 1
        elif size != v["size"]:
            faults.append(f"book has {size} bytes, the catalog says {v['size']}: {v['filename']}"); wrong += 1
    say(f"- {len(variants) - wrong} of {len(variants)} books answer with the size the catalog gives")

    picks = sorted({0, len(variants) // 2, len(variants) - 1})[:max(args.sample, 0)] if variants else []
    whole, shown = 0, set()
    for i in picks:
        v = variants[i]
        try:
            data = ask.get(f"{books_base}/{v['filename']}")
            if hashlib.sha256(data).hexdigest() == v["sha256"]:
                whole += 1
            else:
                faults.append(f"book fetched whole has another checksum than the catalog: {v['filename']}")
            # The version a reader sees on the title page. A book keeps its
            # version until it changes, so the books of one channel can say
            # different versions: each must say the one its catalog entry
            # names (a catalog from before that rule names none: then the
            # version of the run, when it was given).
            page = zipfile.ZipFile(io.BytesIO(data)).read("OEBPS/cover.xhtml").decode("utf-8")
            m = re.search(r'class="cover-version"[^>]*>([^<]+)<', page)
            says = m.group(1).strip() if m else "(none)"
            shown.add(says)
            wanted = v.get("version") or args.version
            if wanted and says != wanted:
                faults.append(f"{v['filename']} says version {says} on its title page; "
                              f"it must say {wanted}")
        except Exception as e:  # noqa: BLE001
            faults.append(f"book could not be fetched whole or opened: {v['filename']} ({e})")
    if picks:
        say(f"- {whole} of {len(picks)} books fetched whole have the catalog's checksum; "
            f"their title page says version {', '.join(sorted(shown)) or '?'}")
    versions = sorted({v["version"] for v in variants if v.get("version")})
    if versions:
        say(f"- the catalog names a version for {sum(1 for v in variants if v.get('version'))} of "
            f"{len(variants)} books: {', '.join(versions)}")
        if args.version and args.version not in versions:
            say(f"  (no book has this run's version, {args.version}: none changed)")

    # --- the list of renamed files ----------------------------------------
    try:
        rows = ask.get(f"{books_base}/renamed-files.csv").decode("utf-8").count("\n")
        say(f"- renamed-files.csv answers ({max(rows - 1, 0)} rows)")
    except Exception as e:  # noqa: BLE001
        faults.append(f"renamed-files.csv does not answer ({e})")

    # --- the record of what the books are made of ---------------------------
    # The next publish compares with it (scripts/keep_unchanged.py). A
    # channel published before books had a record has none: that is said,
    # and it is a fault only where this run built one.
    # The catalog names its record (file and sha256): then the record must
    # answer (asked again on a failure, like every file here), be that
    # file, and say of every book what the catalog says.
    built_record = Path(args.catalog).parent / "books-record.json" if args.catalog else None
    built_record = built_record if built_record and built_record.is_file() else None
    named = catalog.get("record") or {}
    try:
        if named.get("sha256"):
            raw_record = ask.get(f"{books_base}/books-record.json")
            record = json.loads(raw_record)
            found = hashlib.sha256(raw_record).hexdigest()
            if found != named["sha256"]:
                faults.append("books-record.json on the channel is not the file the catalog names")
            same = built_record is not None and found == hashlib.sha256(built_record.read_bytes()).hexdigest()
            if built_record is not None and not same:
                faults.append("books-record.json on the channel is not the built one")
            books_on_record = record.get("books", {}) if isinstance(record, dict) else {}
            apart = [v["filename"] for v in variants
                     if books_on_record.get(v["filename"], {}).get("content") != v.get("content")
                     or books_on_record.get(v["filename"], {}).get("version") != v.get("version")]
            if apart:
                faults.append(f"books-record.json and the catalog say different things about "
                              f"{len(apart)} book(s): {apart[0]}")
            say(f"- books-record.json answers: what {len(books_on_record)} books are made of"
                + (", the same file as the built one" if same else "")
                + ("" if apart else "; it says of every book what the catalog says"))
        elif built_record is not None:
            faults.append("the catalog on the channel names no record of what the books are made "
                          "of (this run built one)")
        else:
            say("- no record yet of what the books are made of (the next publish of the books writes the first)")
    except Exception as e:  # noqa: BLE001
        faults.append(f"books-record.json could not be read ({e})")

    # --- the feeds ---------------------------------------------------------
    if feeds_base:
        names = {v["filename"] for v in variants}
        if args.feeds_dir:
            local = sorted(p.name for p in Path(args.feeds_dir).iterdir() if p.suffix in (".xml", ".json"))
        else:
            local = None
        try:
            root_xml = ask.get(f"{feeds_base}/root.xml")
            if args.feeds_dir:
                # The site rebuilds after a publish: wait until it shows this build.
                want = (Path(args.feeds_dir) / "root.xml").read_bytes()
                while root_xml != want and time.monotonic() < ask.deadline:
                    time.sleep(10)
                    root_xml = ask.get(f"{feeds_base}/root.xml")
                if root_xml != want:
                    faults.append("the site's root.xml is not the built one (the site still shows an older build)")
            ET.fromstring(root_xml)
            json.loads(ask.get(f"{feeds_base}/root.json"))
        except Exception as e:  # noqa: BLE001
            faults.append(f"the feed root does not answer or cannot be read: {e}")
            local = []
        if local is None:
            # No built feeds at hand: walk the XML feeds from the root.
            seen, todo = set(), ["root.xml"]
            while todo:
                name = todo.pop()
                if name in seen:
                    continue
                seen.add(name)
                try:
                    tree = ET.fromstring(ask.get(f"{feeds_base}/{name}"))
                except Exception as e:  # noqa: BLE001
                    faults.append(f"feed does not answer or cannot be read: {name} ({e})")
                    continue
                for link in tree.iter("{http://www.w3.org/2005/Atom}link"):
                    href = link.get("href", "")
                    if href.startswith(feeds_base + "/") and href.endswith(".xml"):
                        todo.append(href[len(feeds_base) + 1:])
            local = sorted(seen) + sorted(n[:-4] + ".json" for n in seen)

        def read_feed(name: str) -> int:
            data = ask.get(f"{feeds_base}/{name}")
            if args.feeds_dir and data != (Path(args.feeds_dir) / name).read_bytes():
                raise RuntimeError("not the built file")
            links = []
            if name.endswith(".xml"):
                for link in ET.fromstring(data).iter("{http://www.w3.org/2005/Atom}link"):
                    if link.get("href", "").endswith(".epub"):
                        links.append(link.get("href"))
            else:
                def walk(node):
                    if isinstance(node, dict):
                        href = node.get("href")
                        if isinstance(href, str) and href.endswith(".epub"):
                            links.append(href)
                        for value in node.values():
                            walk(value)
                    elif isinstance(node, list):
                        for value in node:
                            walk(value)
                walk(json.loads(data))
            for href in links:
                base, _, file = href.rpartition("/")
                if base != books_base or file not in names:
                    raise RuntimeError(f"a book link that is not a book of this channel: {href}")
            return len(links)

        read = in_parallel(read_feed, local)
        bad = [(n, e) for n, _r, e in read if e]
        for n, e in bad[:10]:
            faults.append(f"feed {n}: {e}")
        if len(bad) > 10:
            faults.append(f"... and {len(bad) - 10} more feeds with a fault")
        links = sum(r for _n, r, e in read if not e)
        say(f"- {len(local) - len(bad)} of {len(local)} feeds answer and can be read"
            + (" and are the built files" if args.feeds_dir else "")
            + f"; {links} book links, each a book of this channel")

    # --- the plugin's files ------------------------------------------------
    if args.plugin_files_if_any and not args.plugin_files:
        if ask.there(f"{books_base}/dicts.json"):
            args.plugin_files = True
        else:
            say("- no list of the plugin's files on this channel (dicts.json): nothing to check there")
    if args.plugin_files:
        try:
            manifest = json.loads(ask.get(f"{books_base}/dicts.json"))
        except Exception as e:  # noqa: BLE001
            manifest = None
            faults.append(f"the list of the plugin's files (dicts.json) does not answer: {e}")
        if manifest:
            entries = ([manifest["plugin"]] if manifest.get("plugin") else []) \
                + (manifest.get("dicts") or []) + (manifest.get("data") or [])
            sized = in_parallel(lambda e: ask.size(f"{books_base}/{e['filename']}"), entries)
            wrong = 0
            for e, size, err in sized:
                if err:
                    faults.append(f"plugin file does not answer: {e['filename']} ({err})"); wrong += 1
                elif size != e["size"]:
                    faults.append(f"plugin file has {size} bytes, its list says {e['size']}: {e['filename']}"); wrong += 1
            kinds = {id(e): "dict" for e in manifest.get("dicts") or []}
            kinds.update({id(e): "data" for e in manifest.get("data") or []})
            small = [e for e in entries if e["size"] <= SMALL]

            def whole(e):
                data = ask.get(f"{books_base}/{e['filename']}")
                return (hashlib.sha256(data).hexdigest(),
                        package_faults(kinds.get(id(e), "plugin"), e["name"], data),
                        inner_list_faults(e, data))

            hashed = in_parallel(whole, small, workers=4)
            off = strange = misnamed = 0
            for e, result, err in hashed:
                if err or result[0] != e["sha256"]:
                    faults.append(f"plugin file fetched whole has another checksum than its list: {e['filename']}"); off += 1
                    continue
                if result[1]:
                    faults.extend(result[1])
                    strange += 1
                if result[2]:
                    faults.extend(result[2])
                    misnamed += 1
            say(f"- the plugin's file list answers: {len(entries) - wrong} of {len(entries)} files answer with "
                f"their size; {len(small) - off} of {len(small)} small ones fetched whole have their checksum; "
                f"{len(small) - off - strange} of them hold only files of their own kind")
            # what the list says is inside each package (the plugin compares
            # files a reader unpacked by hand with it)
            listed = [e for e in entries if e.get("files") is not None]
            if listed:
                seen = [e for e in small if e.get("files") is not None]
                say(f"- the list names the files inside {len(listed)} packages; for {len(seen) - misnamed} of "
                    f"the {len(seen)} fetched whole that is what the package holds")
            else:
                say("- the list does not name the files inside the packages (an older list): the "
                    "plugin cannot say which version a package unpacked by hand is")

    if faults:
        say(f"- **{len(faults)} fault(s):**")
        for fault in faults[:40]:
            say(f"  - {fault}")
        sys.exit(1)
    say("- **all as it should be**")


if __name__ == "__main__":
    main()
