#!/usr/bin/env python3
"""Publish built books to GitHub so that a publish cannot end half done.

Two kinds of place take books:

    a channel   a page that is replaced with every publish: the test
                channel (the pre-release "test-build") and the practice
                channel ("practice-build", a scratch page for trying the
                publishing itself, removed again)
    a version   the release of a version tag (v1.2.3, v1.2.3-beta1)

Every publish goes the same way:

    ready     The page that will take the files is made, or found, and
              shown to take files: a small file goes up, is seen there and
              comes off again. A workflow run does this in its first
              minute, before it builds a single book.
    fill      The files go to a page that nobody sees yet (a draft).
    check     Every file on that page is compared with the built one:
              name, size, checksum.
    go live   Only then the page becomes public. A channel's old page is
              removed and the new one takes its name; a version's draft is
              made public.

A channel page also holds files that this script does not make (the
plugin's dictionaries and data packages and their list). They are carried
over from the old page to the new one.

A step that fails leaves the public page as it was. The same command, run
again, goes on where it stopped, and says "already published" when there
is nothing left to do.

Why it is built this way: on 2026-12-01 a publish built and checked 263
books for twelve minutes and then stopped in the first second of its
upload, over a page it had created one moment before; and replacing the
books of a channel in place costs two calls a book, more than GitHub
allows in an hour.

Usage (GH_TOKEN or a logged-in gh; run from the repository's root):
    publish.py ready    --channel test|practice
    publish.py ready    --tag v1.2.3 [--target SHA]
    publish.py feeds    --channel test|practice [--out DIR]
    publish.py channel  --channel test|practice --sha SHA
                        [--epubcheck passed|skipped] [--books DIR]
    publish.py version  --tag v1.2.3 --notes FILE [--prerelease] [--latest]
                        [--target SHA] [--generate-notes]
                        [--previous-tag v1.2.2] FILE...
    publish.py remove   --channel practice | --tag practice-release
    publish.py where    --channel test|practice

Stdlib and the gh command only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from release_upload import (  # noqa: E402
    REPO,
    get_release,
    list_assets,
    reconcile,
    sha256_file,
)

SITE = "https://zeeyado.github.io/quran-ebook"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"

# name -> the tag of its public page, a title, its folder on the site.
# No digits in a tag that is not a version.
CHANNELS = {
    "test": {
        "tag": "test-build",
        "title": "Test build",
        "site": "test",
        "what": "Unofficial test build, for testing only. Every test "
                "publish replaces it.",
    },
    "practice": {
        "tag": "practice-build",
        "title": "Practice build (scratch)",
        "site": "practice",
        "what": "A scratch page: a few books, published to try the "
                "publishing itself. It is removed again.",
    },
}
WAITING = "-next"            # a channel's page while it is being filled
PROBE = "publish-probe.txt"  # the small file of `ready`

# What this script puts on a channel page. Everything else there belongs
# to someone else and is carried over.
OUR_SUFFIXES = (".epub", ".xml")
OUR_NAMES = ("catalog.json", "renamed-files.csv", "books-record.json", PROBE)


def say(line: str = "") -> None:
    """To the log, and to the run's summary page when there is one."""
    print(line, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def stop(message: str) -> None:
    say(f"**Stopped:** {message}")
    sys.exit(1)


def api(method: str, path: str, fields: dict | None = None,
        accept: str | None = None, out: Path | None = None,
        ok_404: bool = False):
    """One call to GitHub's API through gh. Returns the parsed answer."""
    args = ["gh", "api", "--method", method, path]
    if accept:
        args += ["-H", f"Accept: {accept}"]
    for key, value in (fields or {}).items():
        if isinstance(value, bool):
            args += ["-F", f"{key}={'true' if value else 'false'}"]
        else:
            args += ["-f", f"{key}={value}"]
    if out is not None:
        with open(out, "wb") as f:
            proc = subprocess.run(args, stdout=f, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            sys.exit(f"gh api {method} {path} failed:\n"
                     f"{proc.stderr.decode(errors='replace').strip()}")
        return None
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        # "Not there" comes as 404, and for a tag that is asked to be
        # removed as 422 "Reference does not exist".
        if ok_404 and ("HTTP 404" in proc.stderr
                       or "Reference does not exist" in proc.stderr):
            return None
        sys.exit(f"gh api {method} {path} failed:\n{proc.stderr.strip()}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def release_by_id(release_id: int) -> dict | None:
    return api("GET", f"repos/{REPO}/releases/{release_id}", ok_404=True)


def public_release(tag: str) -> dict | None:
    """The public release of a tag, asked for directly (no list)."""
    return api("GET", f"repos/{REPO}/releases/tags/{tag}", ok_404=True)


def delete_release(release: dict, tag: str) -> None:
    api("DELETE", f"repos/{REPO}/releases/{release['id']}", ok_404=True)
    api("DELETE", f"repos/{REPO}/git/refs/tags/{tag}", ok_404=True)


def make_draft(tag: str, target: str | None, title: str, body: str,
               prerelease: bool, generate_notes: bool = False) -> dict:
    """A draft: nobody sees it, and it makes no tag until it goes public.
    The answer of the call is the release itself, so nothing is looked up
    in GitHub's list, which lags behind a create call."""
    fields = {"tag_name": tag, "name": title, "body": body,
              "draft": True, "prerelease": prerelease}
    if target:
        fields["target_commitish"] = target
    if generate_notes:
        fields["generate_release_notes"] = True
    return api("POST", f"repos/{REPO}/releases", fields)


def change(release: dict, tag: str, target: str | None, fields: dict) -> dict:
    """Change a release, and say its tag again in the same call.

    GitHub forgets the tag of a draft that is changed without it: the
    draft then goes public as "untagged-..." and is found under no name
    (seen on a practice page, 2026-12-01). So no change without the tag.
    """
    fields = {"tag_name": tag, **fields}
    if target:
        fields["target_commitish"] = target
    now = api("PATCH", f"repos/{REPO}/releases/{release['id']}", fields)
    if not now or now.get("tag_name") != tag:
        stop(f"GitHub answered with the tag `{(now or {}).get('tag_name')}` "
             f"where `{tag}` was asked for")
    return now


def went_public(release_id: int, tag: str) -> dict:
    """The release, once it is public under its tag: asked by its number
    first (that answer is at once), then by its tag, as a reader finds it."""
    now = release_by_id(release_id)
    if not now or now.get("draft") or now.get("tag_name") != tag:
        stop(f"the page is not public as `{tag}`: GitHub says tag "
             f"`{(now or {}).get('tag_name')}`, draft {(now or {}).get('draft')}")
    for _ in range(40):
        found = public_release(tag)
        if found is not None and found["id"] == release_id:
            return found
        time.sleep(3)
    stop(f"the page is public, but GitHub does not find it under `{tag}` "
         f"after two minutes. Run the same command again: it goes on from here.")


def find_or_make_draft(tag: str, target: str | None, title: str, body: str,
                       prerelease: bool, generate_notes: bool = False) -> dict:
    found = get_release(tag)
    if found is not None and found.get("draft"):
        say(f"- the waiting page `{tag}` is there already (a draft); going on with it")
        return found
    if found is not None:
        stop(f"`{tag}` is a public release already. This script only fills "
             f"a draft. Remove that release first if it is a leftover.")
    draft = make_draft(tag, target, title, body, prerelease, generate_notes)
    say(f"- made the waiting page `{tag}` (a draft: nobody sees it)")
    return draft


def checked(release: dict, files: list[Path]) -> list[str]:
    """What differs between the page and the local files: one line each."""
    remote = {a["name"]: a for a in list_assets(release["id"])}
    wrong = []
    for path in files:
        asset = remote.get(path.name)
        if asset is None:
            wrong.append(f"{path.name}: not on the page")
        elif asset.get("state") != "uploaded":
            wrong.append(f"{path.name}: not fully uploaded")
        elif asset.get("size") != path.stat().st_size:
            wrong.append(f"{path.name}: {asset.get('size')} bytes on the "
                         f"page, {path.stat().st_size} here")
        elif (asset.get("digest") or "") != f"sha256:{sha256_file(path)}":
            wrong.append(f"{path.name}: another checksum on the page")
    return wrong


def is_ours(name: str) -> bool:
    return name.endswith(OUR_SUFFIXES) or name in OUR_NAMES


# ---------------------------------------------------------------------
# ready: the page that will take the files, shown to take files
# ---------------------------------------------------------------------

def probe(release: dict) -> None:
    """A small file up, seen with its checksum, and off again."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / PROBE
        path.write_text(f"publish probe {time.time()}\n", encoding="utf-8")
        reconcile(release["tag_name"], [path], release=release)
        wrong = checked(release, [path])
        if wrong:
            stop("the page did not take a small test file: " + "; ".join(wrong))
    for asset in list_assets(release["id"]):
        if asset["name"] == PROBE:
            api("DELETE", f"repos/{REPO}/releases/assets/{asset['id']}", ok_404=True)
    say("- a small test file went up, was seen there with its checksum, and came off again")


def cmd_ready(args) -> None:
    if args.channel:
        ch = CHANNELS[args.channel]
        say(f"### Ready to publish to the {args.channel} channel?")
        draft = find_or_make_draft(
            ch["tag"] + WAITING, args.target, f"{ch['title']} (being filled)",
            "Being filled. Not public.", prerelease=True)
    else:
        say(f"### Ready to publish the version {args.tag}?")
        if not args.target and api(
                "GET", f"repos/{REPO}/git/ref/tags/{args.tag}", ok_404=True) is None:
            stop(f"the tag `{args.tag}` is not on GitHub. Push the tag first.")
        draft = find_or_make_draft(
            args.tag, args.target, args.tag, "Being filled. Not public.",
            prerelease="-" in args.tag)
    probe(draft)
    say("- **ready**")


# ---------------------------------------------------------------------
# feeds: the OPDS feeds of a channel, with the channel's own addresses
# ---------------------------------------------------------------------

def cmd_feeds(args) -> None:
    ch = CHANNELS[args.channel]
    out = args.out or f"output/opds-{args.channel}"
    subprocess.run(
        [sys.executable, "scripts/gen_opds.py", "--out-dir", out,
         "--base-url", f"{SITE}/{ch['site']}/opds",
         "--asset-base", f"{DOWNLOAD}/{ch['tag']}"],
        check=True, cwd=ROOT)


# ---------------------------------------------------------------------
# channel: fill a waiting page, check it, swap it in
# ---------------------------------------------------------------------

def channel_body(ch: dict, sha: str, books: int, epubcheck: str, changes: str = "") -> str:
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    check = {"passed": "passed, every book",
             "skipped": "not run in this build (the books are not validated)"
             }.get(epubcheck, epubcheck)
    return (
        f"**{ch['what']}**\n\n"
        f"- built: {stamp}\n- source: `{sha}`\n- books: {books}\n"
        f"- epubcheck: {check}\n"
        f"- OPDS for KOReader: `{SITE}/{ch['site']}/opds/root.xml`\n\n"
        + (changes.rstrip("\n") + "\n\n" if changes else "")
        + "Official releases: see the [latest release](../../releases/latest)."
    )


def changes_in(body: str) -> str:
    """The lines about what changed, as they stand in a channel page's text."""
    start = body.find("### What changed in the books")
    if start < 0:
        return ""
    end = body.find("Official releases:", start)
    return body[start:end if end >= 0 else len(body)].strip()


def cmd_channel(args) -> None:
    ch = CHANNELS[args.channel]
    live_tag, waiting_tag = ch["tag"], ch["tag"] + WAITING
    out = Path(args.books)
    books = sorted(out.glob("*.epub"))
    catalog, renamed = out / "catalog.json", out / "renamed-files.csv"
    # what each book is made of (scripts/keep_unchanged.py writes it): the
    # next publish compares with it
    record = out / "books-record.json"
    # what this publish changed, for the page's text (the same step writes it)
    told = out / "books-changes.md"
    changes = told.read_text(encoding="utf-8") if told.is_file() else ""
    if not books:
        stop(f"no books in {out}/. Build first.")
    if not catalog.exists():
        stop(f"no {catalog}. Run gen_catalog.py first.")
    ours = (books + ([renamed] if renamed.exists() else [])
            + ([record] if record.exists() else []) + [catalog])

    say(f"### Publishing {len(books)} books to the {args.channel} channel")
    live = public_release(live_tag)
    if live is not None and not checked(live, ours):
        say(f"- already published: the page `{live_tag}` holds exactly these files. Nothing to do.")
        # The same files, built again and this time run through epubcheck:
        # the page's text should say so.
        if args.epubcheck == "passed" and "epubcheck: passed" not in (live.get("body") or ""):
            change(live, live_tag, None, {
                # (what changed stays as the publish that put these files
                # there said it: this run kept every one of them)
                "body": channel_body(ch, args.sha, len(books), "passed",
                                     changes_in(live.get("body") or "")),
                "draft": False, "prerelease": True, "make_latest": "false"})
            say("- its text now says that epubcheck passed: these very files went through it in this run")
        return

    draft = find_or_make_draft(
        waiting_tag, args.sha, f"{ch['title']} (being filled)",
        "Being filled. Not public.", prerelease=True)

    # A waiting page left by a run that stopped can hold the books of
    # another build. Replacing a file is two calls, and every book of a new
    # build differs: it is cheaper, and under GitHub's hourly limit, to
    # start the page anew. (The same build, begun and stopped, is the same
    # files: those are kept and the fill goes on.)
    on_page = {a["name"]: a for a in list_assets(draft["id"])}
    other_build = [p.name for p in ours
                   if p.name in on_page
                   and (on_page[p.name].get("digest") or "") != f"sha256:{sha256_file(p)}"]
    leftover = [n for n in on_page if n.endswith(".epub") and n not in {p.name for p in ours}]
    if other_build or leftover:
        say(f"- the waiting page held {len(other_build) + len(leftover)} files of another build: started anew")
        api("DELETE", f"repos/{REPO}/releases/{draft['id']}", ok_404=True)
        draft = make_draft(waiting_tag, args.sha, f"{ch['title']} (being filled)",
                           "Being filled. Not public.", prerelease=True)

    # The files of others on the public page: carried over. A file that is
    # on the waiting page already, with the same checksum, is not fetched.
    carried: list[Path] = []
    with tempfile.TemporaryDirectory() as td:
        if live is not None:
            waiting_now = {a["name"]: a for a in list_assets(draft["id"])}
            for asset in list_assets(live["id"]):
                name = asset["name"]
                if is_ours(name) or asset.get("state") != "uploaded":
                    continue
                there = waiting_now.get(name)
                if there and there.get("digest") and there.get("digest") == asset.get("digest"):
                    continue
                path = Path(td) / name
                api("GET", f"repos/{REPO}/releases/assets/{asset['id']}",
                    accept="application/octet-stream", out=path)
                carried.append(path)
            others = [a["name"] for a in list_assets(live["id"]) if not is_ours(a["name"])]
            say(f"- {len(others)} files of others on the public page (the plugin's): "
                f"{len(carried)} fetched to carry over, {len(others) - len(carried)} already on the waiting page")

        # Fill: others' files, the books, the lists; the catalog last.
        files = carried + ours
        reconcile(waiting_tag, files, delete_stale=True, release=draft)

        wrong = checked(draft, files)
        if wrong:
            stop("the waiting page does not hold what was built; the public "
                 "page is untouched. " + "; ".join(wrong[:8]))
    say(f"- filled and checked: {len(ours)} of ours ({len(books)} books), by name, size and checksum")

    # Go live: the old page off, the new page under its name.
    if live is not None:
        delete_release(live, live_tag)
    change(draft, live_tag, args.sha, {
        "name": f"{ch['title']} ({time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())})",
        "body": channel_body(ch, args.sha, len(books), args.epubcheck, changes),
        "draft": False, "prerelease": True, "make_latest": "false"})
    now = went_public(draft["id"], live_tag)
    wrong = checked(now, ours)
    if wrong:
        stop("the public page does not hold what was built: " + "; ".join(wrong[:8]))
    say(f"- **live:** {now['html_url']}")
    say(f"- {len(now.get('assets', []))} files on the page; a pre-release, so never \"Latest\"")


# ---------------------------------------------------------------------
# version: the release of a version tag (draft, fill, check, public)
# ---------------------------------------------------------------------

def cmd_version(args) -> None:
    files = [Path(f) for f in args.files]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        stop(f"missing local files: {missing[:5]}")
    say(f"### Publishing {len(files)} files as {args.tag}")
    public = public_release(args.tag)
    if public is not None:
        wrong = checked(public, files)
        if not wrong:
            say(f"- already published: `{args.tag}` is public and holds exactly these files. Nothing to do.")
            return
        stop(f"`{args.tag}` is public already and does not hold these files "
             f"({len(wrong)} differ). A public release is not changed here.")
    if not args.target and api(
            "GET", f"repos/{REPO}/git/ref/tags/{args.tag}", ok_404=True) is None:
        stop(f"the tag `{args.tag}` is not on GitHub. Push the tag first.")
    draft = get_release(args.tag)
    notes = Path(args.notes).read_text(encoding="utf-8")
    if args.generate_notes:
        # GitHub's own list of what changed since the last release, after
        # our text. Asked for here, so that it is the same whether the
        # draft is new or was made by `ready`.
        fields = {"tag_name": args.tag}
        if args.target:
            fields["target_commitish"] = args.target
        if args.previous_tag:
            # Without it GitHub compares with the newest release of any
            # kind, which can be a test page.
            fields["previous_tag_name"] = args.previous_tag
        made = api("POST", f"repos/{REPO}/releases/generate-notes", fields)
        notes = notes.rstrip() + "\n\n" + (made or {}).get("body", "")
    if draft is None:
        draft = make_draft(args.tag, args.target, args.tag, notes,
                           args.prerelease)
        say(f"- made the draft of `{args.tag}` (nobody sees it yet)")
    else:
        # The draft of `ready`, or of a run that stopped: now with its text.
        draft = change(draft, args.tag, args.target, {
            "body": notes, "name": args.tag, "prerelease": args.prerelease})
        say(f"- the draft of `{args.tag}` is there already; going on with it")
    reconcile(args.tag, files, release=draft)
    wrong = checked(draft, files)
    if wrong:
        stop("the draft does not hold what was built; nothing is public. "
             + "; ".join(wrong[:8]))
    say(f"- filled and checked: {len(files)} files, by name, size and checksum")
    change(draft, args.tag, args.target, {
        "draft": False, "prerelease": args.prerelease,
        "make_latest": "true" if args.latest else "false"})
    now = went_public(draft["id"], args.tag)
    kind = "a pre-release, never \"Latest\"" if args.prerelease else (
        "the latest release" if args.latest else "a release")
    say(f"- **public:** {now['html_url']} ({kind})")


# ---------------------------------------------------------------------
# remove, where
# ---------------------------------------------------------------------

def cmd_remove(args) -> None:
    if args.channel:
        if args.channel != "practice":
            stop("only the practice channel is removed by this command")
        tags = [CHANNELS["practice"]["tag"], CHANNELS["practice"]["tag"] + WAITING]
    else:
        if not args.tag.startswith("practice-"):
            stop("only a tag that starts with practice- is removed by this command")
        tags = [args.tag]
    for tag in tags:
        release = get_release(tag)
        if release is not None:
            delete_release(release, tag)
            say(f"- removed `{tag}`")
        else:
            api("DELETE", f"repos/{REPO}/git/refs/tags/{tag}", ok_404=True)
    # What a practice that went wrong may have left: a page that lost its
    # tag ("untagged-...") and still carries a practice name.
    names = tuple(tags) + (CHANNELS["practice"]["title"],)
    for release in api("GET", f"repos/{REPO}/releases?per_page=30") or []:
        if (release["tag_name"].startswith("untagged-")
                and (release.get("name") or "").startswith(names)):
            delete_release(release, release["tag_name"])
            say(f"- removed a leftover: `{release['name']}` ({release['tag_name']})")


def cmd_where(args) -> None:
    ch = CHANNELS[args.channel]
    print(f"books={DOWNLOAD}/{ch['tag']}")
    print(f"feeds={SITE}/{ch['site']}/opds")
    print(f"page=https://github.com/{REPO}/releases/tag/{ch['tag']}")
    print(f"site_dir={ch['site']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ready")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--channel", choices=sorted(CHANNELS))
    g.add_argument("--tag")
    p.add_argument("--target", help="the commit a page that is new is made on")
    p.set_defaults(run=cmd_ready)

    p = sub.add_parser("feeds")
    p.add_argument("--channel", choices=sorted(CHANNELS), required=True)
    p.add_argument("--out")
    p.set_defaults(run=cmd_feeds)

    p = sub.add_parser("channel")
    p.add_argument("--channel", choices=sorted(CHANNELS), required=True)
    p.add_argument("--sha", required=True, help="the commit the books were built from")
    p.add_argument("--epubcheck", default="passed", choices=["passed", "skipped"])
    p.add_argument("--books", default="output", help="the folder of the built books")
    p.set_defaults(run=cmd_channel)

    p = sub.add_parser("version")
    p.add_argument("--tag", required=True)
    p.add_argument("--notes", required=True)
    p.add_argument("--prerelease", action="store_true")
    p.add_argument("--latest", action="store_true")
    p.add_argument("--target", help="for a practice tag that is not on GitHub: its commit")
    p.add_argument("--generate-notes", action="store_true")
    p.add_argument("--previous-tag", help="the version tag before this one, for GitHub's list of changes")
    p.add_argument("files", nargs="+")
    p.set_defaults(run=cmd_version)

    p = sub.add_parser("remove")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--channel", choices=sorted(CHANNELS))
    g.add_argument("--tag")
    p.set_defaults(run=cmd_remove)

    p = sub.add_parser("where")
    p.add_argument("--channel", choices=sorted(CHANNELS), required=True)
    p.set_defaults(run=cmd_where)

    args = ap.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
