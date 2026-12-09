#!/usr/bin/env python3
"""Package release ZIPs for plugin and dictionaries.

Usage:
    python scripts/package_release.py plugin
    python scripts/package_release.py dict quran_tafsir_muyassar
    python scripts/package_release.py dict quran_surah_overview_en quran_surah_overview_ur
    python scripts/package_release.py translations   # ALL built translation packages (ND-28)
    python scripts/package_release.py manifest   # regenerate release/dicts.json only

    # Preview without changing anything (--dry-run comes first):
    python scripts/package_release.py --dry-run plugin
    python scripts/package_release.py --dry-run dict quran_tafsir_muyassar

    # The plugin's checkout: --plugin-dir, else the environment variable
    # QURAN_PLUGIN_DIR, else the folder quran.koplugin beside this repository:
    python scripts/package_release.py plugin --plugin-dir <the plugin's checkout>

Rules:
    - ZIP filename is versioned: quran_koplugin_v1.5.zip
    - Folder inside ZIP is NOT versioned: quran.koplugin/
    - Internal filenames never change
    - Plugin: version bumped in _meta.lua
    - Plugin: packed only from its checkout on the branch main with nothing
      uncommitted in its tracked files; the list names the commit
    - Dicts: no internal version field (StarDict version= is format, not ours)
    - README links and version text updated automatically
    - Always specify exactly what to package — no batch/all modes
    - Every packaging run regenerates release/dicts.json — the manifest the
      plugin's asset manager fetches (upload it with the release assets)
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_DIR = ROOT / "release"
README = ROOT / "README.md"

# --- Plugin config ---
# Post-split (Phase S, 2026-07-25) the plugin lives in its own repo as a
# sister checkout; packaging from here is transitional and moves to that
# repo at the first packaged plugin release.
PLUGIN_ZIP_PREFIX = "quran_koplugin"
PLUGIN_FOLDER_IN_ZIP = "quran.koplugin"
# The plugin's checkout that a package is made from: the flag --plugin-dir,
# else this environment variable, else the folder beside this repository.
PLUGIN_DIR_ENV = "QURAN_PLUGIN_DIR"
# A package holds what this branch of the plugin holds.
PLUGIN_BRANCH = "main"


def plugin_source(flag: str | None = None) -> Path:
    """The plugin's checkout: the flag, else QURAN_PLUGIN_DIR, else the
    folder quran.koplugin beside this repository."""
    raw = (flag or os.environ.get(PLUGIN_DIR_ENV, "")).strip()
    return Path(raw).expanduser().resolve() if raw else ROOT.parent / "quran.koplugin"


def plugin_runtime_files(source: Path) -> tuple[list[Path], list[str], str]:
    """(the files a plugin package holds, what lies in the folder beside
    them, the commit they come from).

    The files are the ones git tracks in the plugin's checkout, without
    dotfiles and without dev/: the same set as the repository's own archive.
    They are read from git, never from a walk of the folder. A checkout also
    holds files that are no part of the plugin (a person's notes, local
    tools), and a walk of the folder once put such a file into a published
    package (2026-12-01). A new module must be known to git (`git add`)
    before a package holds it; the second list names what was left out, so
    that a forgotten module shows.

    Their content is read from the folder, so the folder must show the
    plugin's main branch with nothing uncommitted in a tracked file: a
    folder can show another branch (work that is being tried there before
    it lands) or changes not committed, and a package made then would send
    them to every device of the channel. Anything else stops the run here,
    before anything is made; both packagers ask this function.
    """
    def git(*args: str) -> subprocess.CompletedProcess:
        # --no-optional-locks: a look only; git writes nothing into the folder
        return subprocess.run(["git", "--no-optional-locks", "-C", str(source), *args],
                              capture_output=True)

    proc = git("ls-files", "-z")
    if proc.returncode != 0:
        sys.exit(f"ERROR: {source} is no git checkout of the plugin: the "
                 f"list of its files comes from git. Name the plugin's checkout "
                 f"with --plugin-dir or {PLUGIN_DIR_ENV}.\n"
                 + proc.stderr.decode("utf-8", "replace").strip())
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD").stdout.decode("utf-8").strip()
    if branch != PLUGIN_BRANCH:
        shows = f"the branch {branch}" if branch else "no branch (a detached HEAD)"
        sys.exit(f"ERROR: the plugin's folder {source} shows {shows}, not "
                 f"{PLUGIN_BRANCH}. A package holds what {PLUGIN_BRANCH} holds, and "
                 f"nothing was made.\n  Put the folder back on {PLUGIN_BRANCH} (work "
                 f"that is being tried there: end the trial), then run this again.")
    status = git("status", "--porcelain", "--untracked-files=no")
    if status.returncode != 0:
        sys.exit(f"ERROR: git cannot say whether the plugin's folder {source} has "
                 f"changes that are not committed:\n"
                 + status.stderr.decode("utf-8", "replace").strip())
    changed = status.stdout.decode("utf-8", "replace").splitlines()
    if changed:
        sys.exit(f"ERROR: the plugin's folder {source} has changes that are not "
                 f"committed. A package holds what {PLUGIN_BRANCH} holds, and nothing "
                 f"was made:\n"
                 + "\n".join(f"  {line}" for line in changed[:20])
                 + ("\n  ..." if len(changed) > 20 else "")
                 + "\n  Commit them or undo them, then run this again.")
    commit = git("rev-parse", "--verify", "HEAD").stdout.decode("utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", commit):
        sys.exit(f"ERROR: the plugin's folder {source} names no commit (git rev-parse HEAD)")
    files = []
    for rel in proc.stdout.decode("utf-8").split("\0"):
        parts = Path(rel).parts
        if not parts or parts[0] == "dev" or any(p.startswith(".") for p in parts):
            continue
        f = source / rel
        if f.is_file():
            files.append(f)
    if not any(f.name == "_meta.lua" for f in files):
        sys.exit(f"ERROR: git lists no _meta.lua in {source}: this is not "
                 f"the plugin's checkout")
    packaged = {f.relative_to(source).parts[0] for f in files}
    left_out = sorted(
        p.name + ("/" if p.is_dir() else "") for p in source.iterdir()
        if p.name not in packaged and not p.name.startswith(".") and p.name != "dev")
    return sorted(files), left_out, commit

# --- Dict source locations ---
# The .ifo basename (minus extension) becomes both the folder name
# inside the ZIP and the ZIP filename prefix.
DICT_OUTPUT_DIRS = [
    ROOT / "output" / "stardict",
    ROOT / "output" / "surah_overview",
    ROOT / "output" / "tafseer_dictionary",
    ROOT / "output" / "grammar_dictionary",
    # Add new dict output dirs here as needed.
]

# --- Data assets (non-StarDict payloads shipped via the plugin's asset
# manager). name -> source files; ZIP = <name>_vX.Y.zip with a <name>/
# root folder, listed under "data" in dicts.json. The plugin installs
# them into <koreader>/data/quran/.
DATA_ASSETS = {
    # Lane root-explorer extract. Built outside this repo, from the
    # knowledge base; the built file is copied into data/.
    "quran_lane": [ROOT / "data" / "lane-v1.sqlite"],
    # QUL connections (themes/topics/similar/mutashabihat):
    #   python tools/build_qul_data.py
    "quran_qul": [ROOT / "output" / "qul_data" / "qul-v1.sqlite"],
    # Quran text + translation (in-browser display, unified ayah page, FTS
    # search). Built outside this repo and copied into data/. The same
    # build writes the plugin repo's dev/norm_fixture.lua: refresh that
    # file too.
    "quran_text": [ROOT / "data" / "text-v1.sqlite"],
    # Morphology spine (B2 occurrences, per-word senses, honest totals).
    # Built outside this repo, PAIRED with lane (same knowledge-base
    # build: meta.created must match; the plugin gates on it). Copy BOTH
    # into data/.
    "quran_morphology": [ROOT / "data" / "morphology-v1.sqlite"],
    # DA-7 connections (figures, stories, QurSim semantic similar).
    # Spine-stable keys, NOT paired with any other package. Built outside
    # this repo; rebuild whenever the figures/narratives/QurSim layers
    # change, then copy into data/.
    "quran_connections": [ROOT / "data" / "connections-v1.sqlite"],
    # MASAQ word-by-word i'rab. LICENSE: CC BY-NC 3.0 (attribution in
    # the package meta) — ships ONLY as this isolated package, never
    # merged into the dicts or other artifacts; the release README must
    # carry the NC note for this zip. Spine-stable keys, no pairing.
    # Built outside this repo and copied into data/.
    "quran_masaq": [ROOT / "data" / "masaq-v1.sqlite"],
}


DRY_RUN = False
# The plugin's commit, when this run made its package (package_plugin):
# write_manifest names it in the plugin's entry of the list.
PLUGIN_COMMIT = None

# --- Translation packages (ND-28) ---
# Built by tools/build_text_translations.py --packages: one sqlite per
# QUL edition + index.json (trans_id/lang/bookname/rows enrichment).
# The `translations` subcommand packages ALL of them in one run — the
# deliberate exception to "no batch modes": the set is ~200 strong and
# versioned per-asset by CONTENT (an unchanged sqlite keeps its zip and
# version; only changed/new ones bump), so a batch run never mass-bumps.
TRANSLATIONS_DIR = ROOT / "output" / "text_data" / "translations"
TRANSLATIONS_INDEX = TRANSLATIONS_DIR / "index.json"

# --- dicts.json manifest ---
# Fetched by the plugin's asset manager (v1.12 Library & assets) from the
# floating release URL, alongside catalog.json for the EPUBs.
MANIFEST_PATH = RELEASE_DIR / "dicts.json"
RELEASE_URL_BASE = "https://github.com/zeeyado/quran-ebook/releases/latest/download"


def find_current_zip(prefix: str) -> tuple[Path | None, str | None]:
    """Find existing ZIP in release/ matching prefix, return (path, version)."""
    pattern = re.compile(rf"^{re.escape(prefix)}_v(\d+\.\d+)\.zip$")
    for f in sorted(RELEASE_DIR.iterdir()):
        m = pattern.match(f.name)
        if m:
            return f, m.group(1)
    return None, None


def bump_version(version: str) -> str:
    """Bump minor version: 1.4 -> 1.5."""
    major, minor = version.split(".")
    return f"{major}.{int(minor) + 1}"


def update_readme(old_filename: str, new_filename: str, old_version: str, new_version: str):
    """Replace old ZIP filename and version references in README."""
    text = README.read_text("utf-8")
    new_text = text.replace(old_filename, new_filename)
    # Also update standalone version refs like "v1.4" → "v1.5" that appear
    # in link text (e.g. "[v1.1]" or "Plugin v1.4").
    # Only replace in lines that also reference this specific artifact.
    old_v = f"v{old_version}"
    new_v = f"v{new_version}"
    base = old_filename.rsplit("_v", 1)[0]
    lines = new_text.split("\n")
    for i, line in enumerate(lines):
        if base in line:
            lines[i] = line.replace(old_v, new_v)
    new_text = "\n".join(lines)
    if new_text != text:
        if DRY_RUN:
            print(f"  README: would update {old_filename} → {new_filename}")
        else:
            README.write_text(new_text, "utf-8")
            print(f"  README: {old_filename} → {new_filename}")
    else:
        print(f"  README: no references found for {old_filename}")


def package_plugin(source: Path):
    """Package the plugin ZIP and bump version."""
    global PLUGIN_COMMIT
    # The files, and the guard on the folder, BEFORE the version is written
    # into its _meta.lua: that write is a change not committed, and the
    # guard refuses a folder that has one.
    source_files, left_out, commit = plugin_runtime_files(source)
    print(f"  the plugin's checkout: {source}, commit {commit}")
    old_zip, old_version = find_current_zip(PLUGIN_ZIP_PREFIX)
    if not old_zip:
        print(f"ERROR: No existing ZIP matching {PLUGIN_ZIP_PREFIX}_v*.zip in release/")
        sys.exit(1)

    new_version = bump_version(old_version)
    new_filename = f"{PLUGIN_ZIP_PREFIX}_v{new_version}.zip"
    new_zip = RELEASE_DIR / new_filename

    # Bump version in _meta.lua
    plugin_meta = source / "_meta.lua"
    meta_text = plugin_meta.read_text("utf-8")
    version_line = f'    version = "{new_version}",'
    if "version =" in meta_text:
        meta_text = re.sub(r'    version = ".*",', version_line, meta_text)
    else:
        # Insert version after the name line
        meta_text = meta_text.replace(
            '    name = "quran",',
            f'    name = "quran",\n{version_line}',
        )

    if DRY_RUN:
        print(f"  _meta.lua: would set version = \"{new_version}\"")
        print(f"  ZIP: would create {new_filename}, remove {old_zip.name}")
        update_readme(old_zip.name, new_filename, old_version, new_version)
        print(f"  Plugin: v{old_version} → v{new_version} (dry run)")
        return

    plugin_meta.write_text(meta_text, "utf-8")
    print(f"  _meta.lua: version = \"{new_version}\"")

    # Build ZIP: the files git tracks, without dev/ and dotfiles (the same
    # set as the repository's own archive); never a walk of the folder.
    if left_out:
        print(f"  not packaged (git does not track them): {', '.join(left_out)}")
    with zipfile.ZipFile(new_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.mkdir(PLUGIN_FOLDER_IN_ZIP)
        for f in source_files:
            arcname = f"{PLUGIN_FOLDER_IN_ZIP}/{f.relative_to(source)}"
            zf.write(f, arcname)
    PLUGIN_COMMIT = commit

    old_zip.unlink()
    size_kb = new_zip.stat().st_size / 1024
    print(f"  ZIP: {old_zip.name} → {new_filename} ({size_kb:.0f} KB)")

    update_readme(old_zip.name, new_filename, old_version, new_version)
    print(f"  Plugin packaged: v{old_version} → v{new_version}")


def find_dict_source(dict_name: str) -> Path | None:
    """Find the output folder containing the .ifo file for a dict name."""
    target_ifo = f"{dict_name}.ifo"
    for base_dir in DICT_OUTPUT_DIRS:
        if not base_dir.exists():
            continue
        for ifo in base_dir.rglob(target_ifo):
            return ifo.parent
    return None


def package_dict(dict_name: str):
    """Package a single dictionary ZIP."""
    source_dir = find_dict_source(dict_name)
    if not source_dir:
        print(f"  ERROR: no .ifo found for {dict_name} in output dirs")
        print(f"  Have you built it? Check output/ subfolders.")
        sys.exit(1)

    # For dicts like quran_qpc_en_stardict, the ZIP prefix includes _stardict.
    # Try exact match first, then with _stardict suffix.
    old_zip, old_version = find_current_zip(dict_name)
    zip_prefix = dict_name
    if not old_zip:
        old_zip, old_version = find_current_zip(f"{dict_name}_stardict")
        if old_zip:
            zip_prefix = f"{dict_name}_stardict"

    # First-time packaging (new dict): start at v1.0, nothing to remove.
    new_version = bump_version(old_version) if old_zip else "1.0"
    new_filename = f"{zip_prefix}_v{new_version}.zip"
    new_zip = RELEASE_DIR / new_filename

    # Collect dict files (.dict, .idx, .ifo, .dict.dz)
    dict_files = sorted(
        f for f in source_dir.iterdir()
        if f.is_file() and f.name.startswith(dict_name)
    )
    if not dict_files:
        print(f"  ERROR: no files matching {dict_name}* in {source_dir}")
        sys.exit(1)

    if DRY_RUN:
        print(f"  Source: {source_dir}")
        print(f"  Files: {', '.join(f.name for f in dict_files)}")
        if old_zip:
            print(f"  ZIP: would create {new_filename}, remove {old_zip.name}")
        else:
            print(f"  ZIP: would create {new_filename} (first release)")
        print(f"  Folder in ZIP: {dict_name}/")
        if old_zip:
            update_readme(old_zip.name, new_filename, old_version, new_version)
        return

    # Build ZIP with folder structure
    with zipfile.ZipFile(new_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.mkdir(dict_name)
        for f in dict_files:
            zf.write(f, f"{dict_name}/{f.name}")

    size_kb = new_zip.stat().st_size / 1024
    if old_zip:
        old_zip.unlink()
        print(f"  ZIP: {old_zip.name} → {new_filename} ({size_kb:.0f} KB)")
        update_readme(old_zip.name, new_filename, old_version, new_version)
    else:
        print(f"  ZIP: {new_filename} ({size_kb:.0f} KB, first release)")
        print(f"  README: add a link for {new_filename} manually (new dict)")


def package_data(name: str):
    """Package a data-asset ZIP (DATA_ASSETS registry)."""
    sources = DATA_ASSETS.get(name)
    if not sources:
        print(f"  ERROR: unknown data asset {name} (registry: {sorted(DATA_ASSETS)})")
        sys.exit(1)
    missing = [f for f in sources if not f.exists()]
    if missing:
        print(f"  ERROR: source files missing: {[str(f) for f in missing]}")
        sys.exit(1)

    old_zip, old_version = find_current_zip(name)
    new_version = bump_version(old_version) if old_zip else "1.0"
    new_filename = f"{name}_v{new_version}.zip"
    new_zip = RELEASE_DIR / new_filename

    if DRY_RUN:
        print(f"  Files: {', '.join(f.name for f in sources)}")
        if old_zip:
            print(f"  ZIP: would create {new_filename}, remove {old_zip.name}")
        else:
            print(f"  ZIP: would create {new_filename} (first release)")
        print(f"  Folder in ZIP: {name}/")
        return

    with zipfile.ZipFile(new_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.mkdir(name)
        for f in sources:
            zf.write(f, f"{name}/{f.name}")

    size_mb = new_zip.stat().st_size / (1024 * 1024)
    if old_zip:
        old_zip.unlink()
        print(f"  ZIP: {old_zip.name} → {new_filename} ({size_mb:.1f} MB)")
    else:
        print(f"  ZIP: {new_filename} ({size_mb:.1f} MB, first release)")


def _zip_member_sha256(zip_path: Path, member_suffix: str) -> str | None:
    """sha256 of the first ZIP member whose name ends with member_suffix."""
    with zipfile.ZipFile(zip_path) as zf:
        for n in zf.namelist():
            if n.endswith(member_suffix):
                return hashlib.sha256(zf.read(n)).hexdigest()
    return None


def package_translations():
    """Package every built translation sqlite (content-versioned batch).

    Compares the INNER sqlite bytes against the existing zip's member
    (zip bytes themselves differ on mtime alone), so unchanged packages
    keep their published version across runs.
    """
    if not TRANSLATIONS_INDEX.exists():
        print(f"  ERROR: {TRANSLATIONS_INDEX.relative_to(ROOT)} missing — run\n"
              "  python tools/build_text_translations.py --packages first")
        sys.exit(1)
    index = json.loads(TRANSLATIONS_INDEX.read_text("utf-8"))
    created = kept = 0
    for entry in index:
        name = entry["name"]
        src = TRANSLATIONS_DIR / entry["filename"]
        if not src.exists():
            print(f"  ERROR: {entry['filename']} listed in index but not built")
            sys.exit(1)
        src_sha = hashlib.sha256(src.read_bytes()).hexdigest()
        old_zip, old_version = find_current_zip(name)
        if old_zip and _zip_member_sha256(old_zip, entry["filename"]) == src_sha:
            kept += 1
            continue
        new_version = bump_version(old_version) if old_zip else "1.0"
        new_filename = f"{name}_v{new_version}.zip"
        if DRY_RUN:
            print(f"  {name}: would create {new_filename}"
                  + (f", remove {old_zip.name}" if old_zip else " (first release)"))
            created += 1
            continue
        new_zip = RELEASE_DIR / new_filename
        with zipfile.ZipFile(new_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.mkdir(name)
            zf.write(src, f"{name}/{entry['filename']}")
        if old_zip:
            old_zip.unlink()
        created += 1
    print(f"  Translations: {created} zipped, {kept} unchanged"
          f" (of {len(index)} in the index)")


def _zip_root_and_bookname(zip_path: Path) -> tuple[str | None, str | None]:
    """Return (root folder inside ZIP, StarDict bookname from the .ifo)."""
    with zipfile.ZipFile(zip_path) as zf:
        roots = {n.split("/", 1)[0] for n in zf.namelist() if "/" in n}
        root = roots.pop() if len(roots) == 1 else None
        bookname = None
        for n in zf.namelist():
            if n.endswith(".ifo"):
                text = zf.read(n).decode("utf-8", "replace")
                m = re.search(r"^bookname=(.+)$", text, re.MULTILINE)
                if m:
                    bookname = m.group(1).strip()
                break
        return root, bookname


def inner_files(zip_path: Path) -> list[dict]:
    """The files inside a package, without its root folder: the name, the
    size and the sha256 of each, in name order.

    The file list (dicts.json) carries this for every dictionary, data
    package and translation package. The plugin installs a package by
    unpacking it, so these are the files that then lie on a device. A
    reader who unpacked a package by hand has those same files and no
    record of an install: the plugin compares what lies there with this
    list, and can then say which version it is.
    """
    out = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if info.is_dir():
                continue
            name = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
            out.append({"name": name, "size": info.file_size,
                        "sha256": hashlib.sha256(zf.read(info)).hexdigest()})
    return out


def _translation_enrichment() -> dict[str, dict]:
    """name -> {trans_id, lang, lang_name, bookname, rows} for translation
    zips: the builder index when present, else carried over from the
    existing dicts.json (so `manifest` regens without output/ built)."""
    fields = ("trans_id", "lang", "lang_name", "bookname", "rows")
    enrich = {}
    if MANIFEST_PATH.exists():
        old = json.loads(MANIFEST_PATH.read_text("utf-8"))
        for e in old.get("translations", []):
            enrich[e["name"]] = {k: e[k] for k in fields if k in e}
    if TRANSLATIONS_INDEX.exists():
        for e in json.loads(TRANSLATIONS_INDEX.read_text("utf-8")):
            enrich[e["name"]] = {k: e[k] for k in fields if k in e}
    return enrich


def write_manifest():
    """Regenerate release/dicts.json from the ZIPs actually in release/."""
    zip_pattern = re.compile(r"^(.+)_v(\d+\.\d+)\.zip$")
    plugin = None
    dicts = []
    data_assets = []
    translations = []
    trans_enrich = _translation_enrichment()
    old_plugin = {}
    if MANIFEST_PATH.exists():
        old_plugin = json.loads(MANIFEST_PATH.read_text("utf-8")).get("plugin") or {}
    for f in sorted(RELEASE_DIR.glob("*.zip")):
        m = zip_pattern.match(f.name)
        if not m:
            print(f"  manifest: skipping unrecognized ZIP name {f.name}")
            continue
        prefix, version = m.group(1), m.group(2)
        data = f.read_bytes()
        entry = {
            "version": version,
            "filename": f.name,
            "url": f"{RELEASE_URL_BASE}/{f.name}",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
        if prefix == PLUGIN_ZIP_PREFIX:
            plugin = {"name": PLUGIN_FOLDER_IN_ZIP, **entry}
            # the commit the package was made from: this run's, or the one
            # the list named for this same zip
            commit = PLUGIN_COMMIT or (old_plugin.get("commit")
                                       if old_plugin.get("sha256") == entry["sha256"] else None)
            if commit:
                plugin["commit"] = commit
            continue
        # every other kind is unpacked onto the device: name its files
        entry["files"] = inner_files(f)
        if prefix in DATA_ASSETS:
            data_assets.append({"name": prefix, **entry})
        elif prefix.startswith("text_"):
            # ND-28 per-translation packages, enriched for the plugin's
            # by-language navigation
            meta = trans_enrich.get(prefix)
            if not meta:
                sys.exit(f"ERROR: no enrichment for {f.name} — build the "
                         "translations index or keep its dicts.json entry")
            translations.append({"name": prefix, **meta, **entry})
        else:
            # Dict name = the folder inside the ZIP (differs from the ZIP
            # prefix for e.g. quran_qpc_en_stardict → quran_qpc_en).
            root, bookname = _zip_root_and_bookname(f)
            if not root:
                sys.exit(f"ERROR: {f.name} has no single root folder")
            dicts.append({"name": root, "bookname": bookname, **entry})

    translations.sort(key=lambda e: (e.get("lang_name", ""), e.get("bookname", "")))
    manifest = {"schema": 1, "plugin": plugin, "dicts": dicts,
                "data": data_assets, "translations": translations}
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"  dicts.json: plugin v{plugin['version'] if plugin else '?'}, "
          f"{len(dicts)} dicts, {len(data_assets)} data assets, "
          f"{len(translations)} translations"
          f" -> {MANIFEST_PATH.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(
        description="Package release ZIPs for plugin and dictionaries.",
        epilog="Always specify exactly what to package. No batch modes.",
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview changes without modifying anything")
    sub = parser.add_subparsers(dest="command")

    plugin_parser = sub.add_parser("plugin", help="Package quran.koplugin")
    plugin_parser.add_argument(
        "--plugin-dir", metavar="DIR",
        help=f"the plugin's checkout (default: ${PLUGIN_DIR_ENV}, else the "
             f"folder quran.koplugin beside this repository)")

    dict_parser = sub.add_parser("dict", help="Package dictionary ZIPs")
    dict_parser.add_argument("names", nargs="+",
                             help="Dict names (e.g. quran_tafsir_muyassar)")

    data_parser = sub.add_parser("data", help="Package data-asset ZIPs")
    data_parser.add_argument("names", nargs="+",
                             help=f"Data asset names ({', '.join(sorted(DATA_ASSETS))})")

    sub.add_parser("translations",
                   help="Package ALL built translation sqlites "
                        "(content-versioned; unchanged ones keep their zip)")

    sub.add_parser("manifest", help="Regenerate release/dicts.json only")

    args = parser.parse_args()

    global DRY_RUN
    DRY_RUN = args.dry_run

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if DRY_RUN:
        print("=== DRY RUN — no files will be modified ===\n")

    if args.command == "plugin":
        print("Packaging plugin...")
        package_plugin(plugin_source(args.plugin_dir))

    elif args.command == "dict":
        for name in args.names:
            print(f"Packaging {name}...")
            package_dict(name)

    elif args.command == "data":
        for name in args.names:
            print(f"Packaging {name}...")
            package_data(name)

    elif args.command == "translations":
        print("Packaging translation packages...")
        package_translations()

    if not DRY_RUN:
        write_manifest()

    print("\nDone." if not DRY_RUN else "\nDry run complete.")


if __name__ == "__main__":
    main()
