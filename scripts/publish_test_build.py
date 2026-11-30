#!/usr/bin/env python3
"""Refresh the rolling `test-build` pre-release with the current output/.

Run by CI on a workflow_dispatch with publish_test=true (or locally by the
owner). Since 2026-07-26 this RECONCILES the release in place through
release_upload.py (paced under GitHub's ~500/hour content-call limit,
resumable, sha256-compared) instead of delete-and-recreating it:

- only missing/changed assets upload; byte-identical ones are skipped
  (offline builds are byte-reproducible, so a re-run resumes a failure);
- stale assets from removed/renamed variants are still deleted, but the
  scope is *.epub / *.xml / catalog.json only — the component assets from
  publish_test_components.py (zips + dicts.json) survive a refresh now;
- EPUBs upload first, the catalog last, so the advertised links flip
  only once the files behind them are up;
- renamed-files.csv (the old and the new file name of every book of
  v0.10.0) is written and uploaded too, as a release does, so that the
  pages that link it can be tried on the test channel;
- the OPDS feeds are NOT release assets any more (since 2026-11-30): the
  whole tree, facets and OPDS 2.0 twins included, is written to
  output/opds-test/ and the workflow publishes that folder on gh-pages
  under test/opds/. As release assets the whole tree of the release set
  (646 files) would not fit beside the books under GitHub's cap of 1000
  assets, and the stable catalog lives on gh-pages too, so the test
  channel now tries the same hosting. Feeds left on the release by an
  older run are deleted as stale;
- the git tag stays where it was first created; the release body carries
  the true source sha. A full refresh from a new commit re-uploads
  everything (the generator stamp changes every EPUB) and paces across
  ~3 hourly windows — expect a long but unattended step.

Requires: gh CLI authenticated (GITHUB_TOKEN in CI), EPUBs + catalog.json
in output/.

Usage:
    python scripts/publish_test_build.py <git-sha-or-ref> [--dry-run]
"""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from release_upload import get_release, reconcile  # noqa: E402

TAG = "test-build"
# Explicit-tag download base: these URLs exist as soon as the assets are
# uploaded, so the test OPDS feed is fully browsable AND downloadable in
# KOReader before any release exists.
TEST_URL_BASE = f"https://github.com/zeeyado/quran-ebook/releases/download/{TAG}"
# Where the test channel's feeds are served: gh-pages, under test/. The
# stable catalog is the root of the same site (opds/); a test run never
# writes there.
TEST_SITE_BASE = "https://zeeyado.github.io/quran-ebook/test"
TEST_OPDS_DIR = "output/opds-test"


def run(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(args[:6])}{' …' if len(args) > 6 else ''}")
    return subprocess.run(args, check=check, text=True)


def main() -> None:
    argv = [a for a in sys.argv[1:] if a != "--dry-run"]
    dry_run = "--dry-run" in sys.argv[1:]
    if len(argv) != 1:
        sys.exit("usage: publish_test_build.py <git-sha-or-ref> [--dry-run]")
    ref = argv[0]

    assets = sorted((ROOT / "output").glob("*.epub"))
    catalog = ROOT / "output" / "catalog.json"
    if not assets:
        sys.exit("no EPUBs in output/ — build first")
    if not catalog.exists():
        sys.exit("no output/catalog.json — run gen_catalog.py first")

    # Test OPDS feeds: the same generator and the same tree as the stable
    # catalog (facets, OPDS 2.0 twins). The feeds name their own place on
    # gh-pages (test/opds/); every book link points at THIS pre-release's
    # explicit-tag URLs. The folder is published by the workflow's next
    # step, after the books are up.
    run([sys.executable, "scripts/gen_opds.py",
         "--out-dir", TEST_OPDS_DIR,
         "--base-url", f"{TEST_SITE_BASE}/opds", "--asset-base", TEST_URL_BASE])
    feeds = sorted((ROOT / TEST_OPDS_DIR).glob("*.xml"))

    # The list of old and new file names, as a release attaches it.
    run([sys.executable, "scripts/gen_renamed_files.py"])
    renamed = ROOT / "output" / "renamed-files.csv"

    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    epubcheck_note = (
        "SKIPPED this run (unvalidated test assets)"
        if os.environ.get("EPUBCHECK_SKIPPED") == "true" else "passed"
    )
    body = (
        f"**Unofficial test build** — full asset set from an untagged CI run, "
        f"for testing only.\n\n- built: {stamp}\n- source: `{ref}`\n"
        f"- EPUBs: {len(assets)}\n"
        f"- epubcheck: {epubcheck_note}\n"
        f"- KOReader OPDS (test): `{TEST_SITE_BASE}/opds/root.xml`\n\n"
        f"Assets are reconciled in place (the tag may point at an older "
        f"commit; `source` above is authoritative).\n"
        f"Official releases: see [latest release](../../releases/latest)."
    )
    title = f"Test build ({stamp})"

    # EPUBs first, the catalog last (links go live only once the files
    # behind them are up). The feeds are not uploaded here.
    files = assets + [renamed, catalog]

    if get_release(TAG) is None:
        if dry_run:
            print(f"dry run: would create pre-release '{TAG}' and upload "
                  f"{len(files)} assets")
            return
        run(["gh", "release", "create", TAG, "--prerelease",
             "--target", ref, "--title", title, "--notes", body])
    elif not dry_run:
        run(["gh", "release", "edit", TAG, "--title", title, "--notes", body])

    reconcile(TAG, files, delete_stale=True, dry_run=dry_run)
    print(f"\nTest channel '{TAG}' reconciled: {len(assets)} EPUBs + "
          f"renamed-files.csv + catalog.json.\n"
          f"{len(feeds)} OPDS feeds (and their OPDS 2.0 twins) are in "
          f"{TEST_OPDS_DIR}/: the workflow publishes them on gh-pages.\n"
          f"KOReader OPDS URL: {TEST_SITE_BASE}/opds/root.xml")


if __name__ == "__main__":
    main()
