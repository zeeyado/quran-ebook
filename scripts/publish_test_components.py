#!/usr/bin/env python
"""Publish the NON-EPUB components to the rolling `test-build` pre-release.

The test channel (plugin "Asset source" = test build) mirrors a real release
from the plugin's perspective: catalog.json + EPUBs come from a workflow
run with publish=test (scripts/publish.py); THIS script supplies the rest:
dicts.json, dictionary ZIPs, data-package ZIPs, and the plugin ZIP — built
from the plugin's checkout as its branch main holds it, so the owner (and
testers) can exercise the full asset pipeline (install / update / plugin
self-update) before anything is officially released.

The plugin's checkout: --plugin-dir, else the environment variable
QURAN_PLUGIN_DIR, else the folder quran.koplugin beside this repository. A
checkout that shows another branch than main, or has changes not committed
in a tracked file, stops the run before anything is made: a package made
then would send that work to every device of the channel. The list names
the commit the plugin's package was made from.

ONE COMMAND, run it whenever you want the plugin to see your latest work:

    python scripts/publish_test_components.py

It stages every component, compares each one against what is CURRENTLY
PUBLISHED, and only bumps the ones whose content actually changed.

Change detection (owner 2026-07-26 — "just upload the changed content"):
- Versions are per-ASSET, not per-run. Each staged ZIP is sha256'd against
  the live dicts.json on the release: identical bytes KEEP their published
  version (the plugin leaves them alone), changed/new ones get the new
  stamp (the plugin flags exactly those as updates). Before this, one
  stamp covered the whole run, forcing a choice between "changed content
  ships but reads as current" and "all ~38 packages show a bogus update".
- ZIPs are byte-reproducible: every entry is written at a FIXED timestamp
  (ZIP_EPOCH) so identical content hashes identically no matter when it
  was built or copied. Without this the plugin ZIP could never match —
  its _meta.lua is rewritten on every run — and any rebuilt dict would
  look changed on mtime alone.
- The stamp is auto-picked: `9.YYMMDDNN`, the date of the run and NN the
  next free run of that day in two digits, read off the live manifest.
  `--run` / `--version` override it. (Until 2026-12 the stamp was
  `9.MMDDN`, with no year; a published component keeps such a stamp until
  it changes, and every stamp of the new form sorts above it.) A changed
  component whose new stamp would not sort above its published version, as
  the plugin compares two versions, stops the run: no device would be
  offered it.
- Nothing here is BUILT. Dictionaries and data packages must already be
  built/copied; the freshness section warns about the ways that silently
  goes stale (an uncopied knowledge-base export, a builder newer than
  its output, a dict falling back to its release/ ZIP).

Test-channel rules (packaging policy stays intact):
- Nothing here touches release/ or bumps any repo version. Zips are
  throwaway, staged under output/test_components/, named `<name>_test.zip`
  (constant names — reconcile replaces in place, nothing lingers).
- Test stamps `9.x` outrank every real version (1.x) so update states
  trigger on the test channel. CAVEAT at release time: installs recorded
  from the test channel will read as "current" against official 1.x
  versions — reinstall those items once from the official channel (or
  clear settings/quran_assets.lua records).
- Dicts without a fresh build under output/ fall back to their release/
  ZIPs (uploaded under the release filename, release version — honest
  "current" state for unchanged content).
- Uploads go through release_upload.py (paced, sha256-reconciled).
  A publish of the books (scripts/publish.py) puts a new page in the
  place of the old one and carries these files over to it, so the two
  publishers are independent.

Usage:
  python scripts/publish_test_components.py             # stage, diff, upload
  python scripts/publish_test_components.py --dry-run   # full plan, no upload
  python scripts/publish_test_components.py --run 3     # force the run of the day (03)
  python scripts/publish_test_components.py --plugin-dir DIR   # the plugin's checkout
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
from check_channel import package_faults  # noqa: E402
from quran_ebook import texts as text_list  # noqa: E402
from package_release import (  # noqa: E402
    DATA_ASSETS,
    DICT_OUTPUT_DIRS,
    inner_files,
    plugin_runtime_files,
    plugin_source,
)
from release_upload import reconcile  # noqa: E402

RELEASE_MANIFEST = ROOT / "release" / "dicts.json"
STAGING = ROOT / "output" / "test_components"
REPO = "zeeyado/quran-ebook"
TAG = "test-build"
URL_BASE = "https://github.com/zeeyado/quran-ebook/releases/latest/download"
# official-shaped URLs on purpose: the plugin's resolveUrl re-bases them
# onto test-build in test mode — the exact path a real release exercises.

# First-time dicts that release/dicts.json does not carry yet.
EXTRA_DICTS = ["quran_asbab_wahidi"]

# Fixed timestamp for every ZIP entry, so a ZIP is a pure function of its
# contents (the DOS epoch ZIP uses for "no meaningful date").
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)

# --- Freshness advisories (the ways a component silently ships stale) ---
# The five knowledge-base sqlite packages are BUILT outside this repo and
# copied into data/; a rebuild there that never gets copied here would
# publish the old bytes without a word. Set this environment variable to
# that build's output folder and each data/ file is compared with it.
KB_BUILD_ENV = "QURAN_KB_BUILD_DIR"
# quran_text is deliberately NOT a straight copy: build_text_translations.py
# adds the extra English editions on top of the export, so it always
# differs from it. Comparing it would cry wolf every run.
LOCALLY_ENRICHED = {"quran_text"}
# Data packages built in THIS repo: source builder -> its output.
LOCAL_BUILDERS = {
    "quran_qul": (ROOT / "tools" / "build_qul_data.py",
                  ROOT / "output" / "qul_data" / "qul-v1.sqlite"),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _add(zf: zipfile.ZipFile, src: Path, arcname: str):
    """Add one file at a fixed timestamp/mode — see ZIP_EPOCH."""
    info = zipfile.ZipInfo(arcname, date_time=ZIP_EPOCH)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    with open(src, "rb") as fsrc, zf.open(info, "w") as fdst:
        shutil.copyfileobj(fsrc, fdst, 1 << 20)


def zip_dir(src: Path, dest: Path, root_name: str):
    files = sorted(p for p in src.rglob("*")
                   if p.is_file() and not p.name.startswith(".")
                   and not p.name.endswith(".idx.oft"))
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            _add(zf, f, f"{root_name}/{f.relative_to(src)}")


def zip_files(files, dest: Path, root_name: str):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            _add(zf, f, f"{root_name}/{f.name}")


def find_dict_dir(name: str):
    for base in DICT_OUTPUT_DIRS:
        if base.exists():
            for ifo in base.rglob(f"{name}.ifo"):
                return ifo.parent
    return None


def ifo_bookname(ifo: Path) -> str:
    m = re.search(r"^bookname=(.+)$", ifo.read_text("utf-8"), re.M)
    return m.group(1).strip() if m else ifo.stem


def entry_for(name, bookname, filename, version, path, unpacked=True):
    """One entry of the file list. unpacked: the package's files end up on
    the device as they are (a dictionary, a data package), so the entry
    names them (inner_files); the plugin's own package does not."""
    e = {"name": name, "version": version, "filename": filename,
         "url": f"{URL_BASE}/{filename}",
         "sha256": sha256(path), "size": path.stat().st_size}
    if bookname:
        e = {"name": name, "bookname": bookname, **{k: v for k, v in e.items() if k != "name"}}
    if unpacked:
        e["files"] = inner_files(path)
    return e


# ---------------------------------------------------------------------
# What is live right now
# ---------------------------------------------------------------------

def fetch_live_manifest():
    """The dicts.json currently on the release, or None (first publish)."""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "dicts.json"
        proc = subprocess.run(
            ["gh", "release", "download", TAG, "--repo", REPO,
             "--pattern", "dicts.json", "--output", str(p), "--clobber"],
            capture_output=True, text=True)
        if proc.returncode != 0 or not p.exists():
            return None
        try:
            return json.loads(p.read_text("utf-8"))
        except json.JSONDecodeError:
            return None


def flatten(manifest):
    """{'plugin:x'|'dict:x'|'data:x' -> entry} for sha/version lookup."""
    out = {}
    if not manifest:
        return out
    if manifest.get("plugin"):
        out["plugin:" + manifest["plugin"]["name"]] = manifest["plugin"]
    for e in manifest.get("dicts") or []:
        out["dict:" + e["name"]] = e
    for e in manifest.get("data") or []:
        out["data:" + e["name"]] = e
    return out


# A test stamp: `9.YYMMDDNN`, the date of the run (two digits each for the
# year, the month and the day) and NN, the run of that day, in two digits.
# The plugin compares two versions by their first two numbers (9, and the
# eight digits after the point), so a later day, or a later run of the same
# day, sorts above. The form before it, `9.MMDDN`, had no year (from
# 2027-01-01 a stamp sorted below December's) and one digit for the run (a
# tenth run of a day, 9.120310, sorted above every later day); with five or
# six digits after the point, every stamp of that form sorts below every
# stamp of this one.
STAMP = re.compile(r"9\.([0-9]{6})([0-9]{2})")


def next_stamp(live_flat, run_override=None, today=None) -> str:
    """`9.YYMMDDNN`, NN = the next free run of the day across the live list
    (stamps of the form before this one are never of today)."""
    day = (today or datetime.date.today()).strftime("%y%m%d")
    run = run_override
    if run is None:
        used = [int(m.group(2)) for m in
                (STAMP.fullmatch(str(e.get("version", ""))) for e in live_flat.values())
                if m and m.group(1) == day]
        run = max(used) + 1 if used else 0
    if not 0 <= run <= 99:
        sys.exit(f"ERROR: the run of the day would be {run}: a stamp has two "
                 f"digits for it (0 to 99). Give the whole stamp with --version.")
    return f"9.{day}{run:02d}"


def plugin_finds_newer(candidate, current) -> bool:
    """Whether the plugin offers `candidate` to a device that has `current`.

    The plugin's compare (versionNewer in its quran_assets.lua) reads the
    first two numbers of each: a candidate without them is never newer, and
    any candidate is newer than a current version without them. A test
    stamp has exactly two numbers, so a compare that reads more numbers
    orders stamps the same way."""
    c = re.match(r"([0-9]+)\.([0-9]+)", str(candidate or ""))
    u = re.match(r"([0-9]+)\.([0-9]+)", str(current or ""))
    if not c:
        return False
    if not u:
        return True
    return (int(c.group(1)), int(c.group(2))) > (int(u.group(1)), int(u.group(2)))


def decide(key, path, new_ver, live_flat):
    """(version, changed) — identical bytes keep their published version."""
    prev = live_flat.get(key)
    if prev and prev.get("sha256") == sha256(path):
        return prev["version"], False
    return new_ver, True


# ---------------------------------------------------------------------
# Freshness: the ways a component silently ships stale
# ---------------------------------------------------------------------

def kb_build_dir():
    """The knowledge-base build folder named by KB_BUILD_ENV, or None."""
    raw = os.environ.get(KB_BUILD_ENV, "").strip()
    return Path(raw).expanduser() if raw else None


def kb_export_notes(exports):
    """Compare each data/ package with the same-named file in `exports`."""
    notes = []
    for name, files in DATA_ASSETS.items():
        for f in files:
            up = exports / f.name
            if not f.exists() or not up.exists():
                continue
            same = sha256(f) == sha256(up)
            if name in LOCALLY_ENRICHED:
                # Inverted test: this one is SUPPOSED to differ. Matching the
                # raw export means a re-copy clobbered the enrichment.
                if same:
                    notes.append(
                        f"{name}: data/{f.name} is byte-identical to the raw "
                        f"export: the extra translations are GONE. "
                        f"Re-run tools/build_text_translations.py before publishing")
            elif not same:
                notes.append(
                    f"{name}: data/{f.name} differs from the fresh export "
                    f"({up}) — copy the new export in if that is the fresher one")
    return notes


def freshness_notes():
    notes = []
    exports = kb_build_dir()
    if exports is None:
        notes.append(
            f"data/ packages were NOT compared with a fresh knowledge-base "
            f"build: {KB_BUILD_ENV} is not set")
    elif not exports.is_dir():
        notes.append(
            f"data/ packages were NOT compared with a fresh knowledge-base "
            f"build: {KB_BUILD_ENV} names a folder that does not exist "
            f"({exports})")
    else:
        notes.extend(kb_export_notes(exports))
    for name, (builder, out) in LOCAL_BUILDERS.items():
        if builder.exists() and out.exists() \
                and builder.stat().st_mtime > out.stat().st_mtime:
            notes.append(
                f"{name}: {builder.relative_to(ROOT)} is newer than "
                f"{out.relative_to(ROOT)} — re-run the builder?")
    return notes


def main():
    ap = argparse.ArgumentParser(
        description="Publish changed non-EPUB components to the test build.")
    ap.add_argument("--run", type=int,
                    help="force the run of the day, 0 to 99 (the stamp's last two digits)")
    ap.add_argument("--version", help="override the full test version stamp")
    ap.add_argument("--dry-run", action="store_true",
                    help="stage, diff and show the upload plan; upload nothing")
    ap.add_argument("--versions-from", metavar="FILE",
                    help="a kept dicts.json: used as what is live when the "
                         "page itself has no list (a page that was made "
                         "anew), so that unchanged components keep their "
                         "version")
    ap.add_argument("--plugin-dir", metavar="DIR",
                    help="the plugin's checkout (default: $QURAN_PLUGIN_DIR, "
                         "else the folder quran.koplugin beside this repository)")
    args = ap.parse_args()

    # The plugin's files, and the guard on its folder, first: a folder that
    # shows other work than main stops the run before anything is fetched,
    # staged or deleted.
    plugin_dir = plugin_source(args.plugin_dir)
    plugin_files, plugin_left_out, plugin_commit = plugin_runtime_files(plugin_dir)

    live = fetch_live_manifest()
    if live is None and args.versions_from:
        live = json.loads(Path(args.versions_from).read_text("utf-8"))
        print(f"{TAG} has no list of its own: the versions are taken from "
              f"{args.versions_from}")
    live_flat = flatten(live)
    print(f"live on {TAG}: {len(live_flat)} components"
          if live_flat else f"live on {TAG}: nothing yet (first publish)")
    if not live_flat:
        print("  NOTE: with no list to compare with, EVERY component gets a "
              "new version and shows as an update in the plugin. If the page "
              "was made anew and a list was kept, give it with "
              "--versions-from FILE.")
    ver = args.version or next_stamp(live_flat, args.run)
    print(f"stamp for changed components: {ver}\n")

    if STAGING.exists():
        shutil.rmtree(STAGING)
    STAGING.mkdir(parents=True)
    manifest = json.loads(RELEASE_MANIFEST.read_text("utf-8"))
    uploads, changed, unchanged = [], [], []
    stamped = []   # (label, key): the changed components that take the stamp

    def note(label, entry_version, is_changed, path):
        (changed if is_changed else unchanged).append(
            (label, entry_version, path.stat().st_size))

    # --- plugin ---------------------------------------------------------
    # The version lives IN the zipped _meta.lua, so the bytes depend on it:
    # build at the published version first and keep it when nothing moved,
    # restamp only on a real change. (installPlugin verifies the extracted
    # _meta version against the manifest, so the two must agree.)
    pzip = STAGING / "quran_koplugin_test.zip"
    # The plugin's files are the ones git tracks (without dev/ and
    # dotfiles), with their content as it is in the folder, which shows main
    # with nothing uncommitted (the guard, at the start). Never a walk of
    # the folder: it also holds files that are no part of the plugin.
    print(f"the plugin package: {len(plugin_files)} files that git tracks, "
          f"from {plugin_dir} at commit {plugin_commit} of main"
          + (f"; NOT packaged, because git does not track them: "
             f"{', '.join(plugin_left_out)} (a new module needs `git add` first)"
             if plugin_left_out else ""))

    def build_plugin(v):
        stage = STAGING / "quran.koplugin"
        if stage.exists():
            shutil.rmtree(stage)
        for f in plugin_files:
            dest = stage / f.relative_to(plugin_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
        meta = stage / "_meta.lua"
        meta.write_text(re.sub(r'(    version = ")[^"]*(",)', rf"\g<1>{v}\g<2>",
                               meta.read_text("utf-8")), "utf-8")
        zip_dir(stage, pzip, "quran.koplugin")
        shutil.rmtree(stage)

    prev_plugin = live_flat.get("plugin:quran.koplugin")
    pver, pchanged = ver, True
    if prev_plugin:
        build_plugin(prev_plugin["version"])
        if sha256(pzip) == prev_plugin["sha256"]:
            pver, pchanged = prev_plugin["version"], False
    if pchanged:
        build_plugin(ver)
        stamped.append(("plugin", "plugin:quran.koplugin"))
    manifest["plugin"] = entry_for("quran.koplugin", None, pzip.name, pver, pzip,
                                   unpacked=False)
    # The commit the package was made from. A package that did not change
    # keeps the commit the list named for it (its files are the same).
    manifest["plugin"]["commit"] = ((prev_plugin or {}).get("commit") if not pchanged
                                    else None) or plugin_commit
    uploads.append(pzip)
    packages = [("plugin", "quran.koplugin", pzip)]   # (kind, name, zip)
    note("plugin", pver, pchanged, pzip)

    # --- dicts: fresh output builds preferred, release/ zip fallback -----
    dicts_out, fell_back = [], []
    names = [d["name"] for d in manifest["dicts"]] + EXTRA_DICTS
    booknames = {d["name"]: d.get("bookname") for d in manifest["dicts"]}
    old_versions = {d["name"]: d["version"] for d in manifest["dicts"]}
    for name in names:
        src = find_dict_dir(name)
        key = "dict:" + name
        if src:
            z = STAGING / f"{name}_test.zip"
            zip_dir(src, z, name)
            dver, dchanged = decide(key, z, ver, live_flat)
            if dchanged:
                stamped.append((f"dict {name}", key))
            bn = booknames.get(name) or ifo_bookname(src / f"{name}.ifo")
            dicts_out.append(entry_for(name, bn, z.name, dver, z))
        else:
            fallback = sorted((ROOT / "release").glob(f"{name}_v*.zip"))
            if not fallback:
                print(f"  WARN: no output and no release zip for {name} — skipped")
                continue
            z = fallback[-1]
            # A release ZIP carries its version in its own filename; it never
            # takes a test stamp.
            dver = old_versions.get(name, "1.0")
            prev = live_flat.get(key)
            dchanged = not (prev and prev.get("sha256") == sha256(z))
            dicts_out.append(entry_for(name, booknames.get(name), z.name, dver, z))
            fell_back.append(name)
        uploads.append(z)
        packages.append(("dict", name, z))
        note(f"dict {name}", dver, dchanged, z)
    manifest["dicts"] = dicts_out

    # --- data packages (all registry entries, current data/ files) -------
    data_out = []
    for name, files in DATA_ASSETS.items():
        missing = [f for f in files if not f.exists()]
        if missing:
            print(f"  WARN: {name} missing {missing} — skipped")
            continue
        z = STAGING / f"{name}_test.zip"
        zip_files(files, z, name)
        dver, dchanged = decide("data:" + name, z, ver, live_flat)
        if dchanged:
            stamped.append((f"data {name}", "data:" + name))
        data_out.append(entry_for(name, None, z.name, dver, z))
        uploads.append(z)
        packages.append(("data", name, z))
        note(f"data {name}", dver, dchanged, z)
    manifest["data"] = data_out

    # --- the list of texts (data/texts.json) -----------------------------
    # A dictionary or a data package goes up only in a state the list
    # knows: listed, with the files it has now. One the list marks "out"
    # is left out of the file list and taken off the page.
    left_out, refused = [], []
    for part in ("dicts", "data"):
        kept = []
        for e in manifest[part]:
            verdict = text_list.check_package(e["name"], e.get("files") or [])
            if verdict.level == "out":
                left_out.append((e, verdict.message))
                continue
            if verdict.stops_a_set:
                refused.append(verdict.message)
            kept.append(e)
        manifest[part] = kept
    gone = {e["filename"] for e, _why in left_out}
    gone_labels = {f"{kind} {e['name']}" for e, _why in left_out for kind in ("dict", "data")}
    uploads = [u for u in uploads if u.name not in gone]
    packages = [pkg for pkg in packages if pkg[2].name not in gone]
    changed = [c for c in changed if c[0] not in gone_labels]
    unchanged = [c for c in unchanged if c[0] not in gone_labels]
    stamped = [s for s in stamped if s[0] not in gone_labels]

    # A device is offered a changed component only when its new version is
    # newer, by the plugin's compare, than the published one it has: a stamp
    # that does not sort above it (a wrong date on this computer, a --run or
    # --version given too low) would reach no device.
    unseen = [f"{label}: v{ver} is not newer than its published v{prev}"
              for label, key in stamped
              if (prev := (live_flat.get(key) or {}).get("version")) is not None
              and not plugin_finds_newer(ver, prev)]

    mpath = STAGING / "dicts.json"
    mpath.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n",
                     "utf-8")
    uploads.append(mpath)

    # --- report ---------------------------------------------------------
    if changed:
        mb = sum(s for _l, _v, s in changed) / (1 << 20)
        print(f"CHANGED ({len(changed)}, {mb:.0f} MB) — these get v{ver} and "
              f"show as updates in the plugin:")
        for label, v, size in changed:
            print(f"  {label:<34} v{v}  {size / (1 << 20):6.1f} MB")
    else:
        print("CHANGED (0) — every component is byte-identical to what is live.")
    print(f"UNCHANGED ({len(unchanged)}) — keep their published version, "
          f"no re-download for testers.")
    print(f"the list names the plugin's commit: {manifest['plugin']['commit']}"
          + (" (the one it was published with: the package did not change)"
             if manifest["plugin"]["commit"] != plugin_commit else ""))
    if fell_back:
        print(f"\nNOT BUILT LOCALLY ({len(fell_back)}) — shipping the release/ "
              f"ZIP, so any newer content you have is NOT going up:")
        for name in fell_back:
            print(f"  {name}")
    notes = freshness_notes()
    if notes:
        print("\nFRESHNESS WARNINGS:")
        for n in notes:
            print(f"  ! {n}")

    if left_out:
        print(f"\nLEFT OUT ({len(left_out)}): the list of texts (data/texts.json) "
              f"says these are out. They leave the file list and the page:")
        for _e, why in left_out:
            print(f"  {why}")
    if refused:
        print("\nSTOPPED, nothing was uploaded: the list of texts (data/texts.json) "
              "does not know these packages as they are now:")
        for why in refused:
            print(f"  ! {why}")
        print("  A package that was built anew is recorded first (a commentary "
              "dictionary after its checks):\n"
              "    python scripts/text_checks/record.py --packages output/test_components/dicts.json")
        sys.exit(1)
    if unseen:
        print(f"\nSTOPPED, nothing was uploaded: the plugin would offer these "
              f"changes to no device, because v{ver} does not sort above what "
              f"a device has (the plugin compares the two numbers of a version):")
        for why in unseen:
            print(f"  ! {why}")
        print(f"  The stamp is made from this computer's date "
              f"({datetime.date.today().isoformat()}) and the run of the day: check "
              f"the date, or give a stamp above the published one with --version.")
        sys.exit(1)

    total_mb = sum(u.stat().st_size for u in uploads) / (1 << 20)
    print(f"\nstaged {len(uploads)} assets, {total_mb:.0f} MB -> {STAGING}")

    # No package goes up with a file that is not of its kind (a module, a
    # dictionary file, a data file). The same rule is applied to the
    # published files by the look from outside (check_channel.py).
    strange = [fault for kind, name, path in packages
               for fault in package_faults(kind, name, path)]
    if strange:
        print("\nSTOPPED, nothing was uploaded: a package holds a file that "
              "does not belong in it:")
        for fault in strange:
            print(f"  ! {fault}")
        sys.exit(1)
    print(f"every one of the {len(packages)} packages holds only files of its "
          f"own kind")

    # stale experiment asset from the first update-flow proof, if present
    if not args.dry_run:
        subprocess.run(["gh", "release", "delete-asset", TAG,
                        "quran_koplugin_v99.0-test.zip", "-y", "--repo", REPO],
                       capture_output=True)
    reconcile(TAG, uploads, repo=REPO, delete_stale=False, dry_run=args.dry_run)
    # a package that is out: its file comes off the page (only these, by name)
    for e, _why in left_out:
        if args.dry_run:
            print(f"  would take {e['filename']} off {TAG}")
            continue
        done = subprocess.run(["gh", "release", "delete-asset", TAG, e["filename"],
                               "-y", "--repo", REPO], capture_output=True, text=True)
        print(f"  {e['filename']}: " + ("taken off the page" if done.returncode == 0
                                        else "was not on the page"))
    if not args.dry_run:
        print(f"components reconciled onto {TAG}. In the plugin: Library & "
              f"assets -> Check for updates.")
        # The look from outside, as the plugin on a reader's device asks:
        # the list answers, and every file it names is there with its size
        # (the small ones are fetched whole and their checksum compared).
        print("\nChecking the plugin's files from the outside ...", flush=True)
        check = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_channel.py"),
             "--books-base", f"https://github.com/{REPO}/releases/download/{TAG}",
             "--no-feeds", "--plugin-files", "--sample", "0", "--wait", "120"])
        if check.returncode != 0:
            sys.exit("The files went up, but the look from outside found a "
                     "fault (the lines above say which). Run this script "
                     "again; if the fault stays, the plugin cannot install "
                     "from the test channel.")


if __name__ == "__main__":
    main()
