"""Command-line interface for quran-ebook."""

import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

import click

from .config.schema import load_config
from .data.cache import cache_clear
from .data.validate import AYAH_COUNTS_HAFS, AYAH_COUNTS_WARSH
from .epub.builder import build_epub

_AYAH_ID_RE = re.compile(r'id="ayah-(\d+)-(\d+)"')
_MIN_COVER_BYTES = 1000  # Cover PNG should be at least 1KB
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class _Tee:
    """Mirror a terminal stream into a logfile (ANSI codes stripped)."""

    def __init__(self, stream, logfile):
        self._stream, self._log = stream, logfile

    def write(self, s):
        self._stream.write(s)
        self._log.write(_ANSI_RE.sub("", s))

    def flush(self):
        self._stream.flush()
        self._log.flush()

    def isatty(self):
        return self._stream.isatty()


@contextmanager
def _auto_log(command: str):
    """Duplicate all command output into output/logs/<command>_<stamp>.log.

    output/ is gitignored — the logs are accessible history, never tracked.
    Delete output/logs/ freely whenever it feels big.
    """
    logs_dir = _REPO_ROOT / "output" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = logs_dir / f"{command}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    f = open(path, "w", encoding="utf-8")
    f.write(f"# quran-ebook {' '.join(sys.argv[1:])}\n"
            f"# started {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _Tee(out, f), _Tee(err, f)
    try:
        yield
    finally:
        sys.stdout, sys.stderr = out, err
        f.close()
        click.echo(f"Log: {path.relative_to(_REPO_ROOT)}")


def _logged(name: str):
    """Decorator: run a click command inside _auto_log(name)."""

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with _auto_log(name):
                return fn(*args, **kwargs)

        return wrapper

    return deco

def _say_version(ctx: click.Context, _param: click.Parameter, value: bool) -> None:
    """--version: the version the books built now carry (version.py), not the
    one the package was installed with."""
    if not value or ctx.resilient_parsing:
        return
    from .version import build_version
    click.echo(f"quran-ebook, version {build_version()}")
    ctx.exit()


@click.group()
@click.option("--version", is_flag=True, expose_value=False, is_eager=True,
              callback=_say_version, help="Show the version and exit.")
def main():
    """Quran Ebook Generator — build beautiful Quran EPUBs."""


def _build_one(config_path: str) -> bool:
    """Build the book of one config; say what happened. True when it was built."""
    click.echo(f"\nBuilding: {config_path}")
    try:
        config = load_config(config_path)
        for warning in config.warnings:
            click.secho(f"  Warning: {warning}", fg="yellow", err=True)
        output_path = build_epub(config)
        click.secho(f"  Done: {output_path}", fg="green")
    except Exception as e:
        click.secho(f"  Failed: {e}", fg="red", err=True)
        return False
    return True


def _build_worker_init(policy: str, text_mode: str = "note") -> None:
    """Start of a worker process of a parallel build: the data rule of the
    run, and what the build does with a text the list does not cover."""
    from . import texts
    from .data.cache import set_stale_policy

    set_stale_policy(policy)
    texts.set_mode(text_mode)


def _build_one_captured(config_path: str) -> tuple[str, bool, str]:
    """`_build_one` in a worker process: the config, whether the book was
    built, and everything the build printed (both streams, in order)."""
    import contextlib
    import io

    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
        ok = _build_one(config_path)
    return config_path, ok, text.getvalue()


@main.command()
@click.argument("config_paths", nargs=-1, type=click.Path(exists=True))
@click.option(
    "--all",
    "build_all",
    type=click.Path(exists=True, file_okay=False),
    default=None,
    help="Build all .yaml configs in the given directory (recursive).",
)
@click.option(
    "--set",
    "set_file",
    type=click.Path(exists=True, dir_okay=False),
    default=None,
    help="Build the configs listed in this file, one path per line "
    "(release_set.txt holds the books that a release publishes).",
)
@click.option(
    "--cached",
    is_flag=True,
    help="Unattended: reuse cached data regardless of age, never prompt.",
)
@click.option(
    "--fresh",
    is_flag=True,
    help="Full data refresh: re-fetch ALL cached data regardless of age, "
    "never prompt (the release-refresh fetch; ~30-60 min for --all).",
)
@click.option(
    "--offline",
    is_flag=True,
    help="Snapshot builds: reuse cache regardless of age; a cache MISS is a "
    "hard error — the build never reaches the network.",
)
@click.option(
    "--jobs",
    "-j",
    type=click.IntRange(min=1),
    default=1,
    show_default=True,
    help="Build this many books at a time, each in a process of its own. "
    "Only with --offline: a build that may fetch must not share the data "
    "cache with others. The books are the same byte for byte.",
)
@click.option(
    "--slice",
    "slice_spec",
    default=None,
    metavar="I/N",
    help="Build only every Nth config of the list, starting at the Ith "
    "(counted from 0): the share of one of N machines that divide the "
    "work. The N slices together are the whole list, each config once.",
)
@click.option(
    "--texts",
    "text_mode",
    type=click.Choice(["off", "note", "set", "release"]),
    default=None,
    help="What to do with a book's translation or tafsir that the list of "
    "texts (data/texts.json) does not cover as it is now. note: say it and "
    "go on (the default for single books). set: stop the book when a text "
    "is unlisted, changed since its check, or out (the default with --set). "
    "release: also stop on a known fault nobody decided about.",
)
@_logged("build")
def build(
    config_paths: tuple[str, ...],
    build_all: str | None,
    set_file: str | None,
    cached: bool,
    fresh: bool,
    offline: bool,
    jobs: int,
    slice_spec: str | None,
    text_mode: str | None,
):
    """Build EPUBs from one or more YAML configuration files.

    Pass one or more config paths, use --all DIR to build every .yaml in DIR,
    or use --set FILE to build the configs listed in FILE.
    """
    if jobs > 1 and not offline:
        click.secho(
            "--jobs needs --offline: books built side by side must not fetch "
            "data or write the data cache.",
            fg="red", err=True,
        )
        raise SystemExit(1)
    if sum((cached, fresh, offline)) > 1:
        click.secho(
            "--cached, --fresh and --offline are mutually exclusive.",
            fg="red", err=True,
        )
        raise SystemExit(1)
    if cached or fresh or offline:
        from .data.cache import set_stale_policy

        set_stale_policy("offline" if offline else "reuse" if cached else "refetch")

    from . import texts

    text_mode = text_mode or ("set" if set_file is not None else "note")
    texts.set_mode(text_mode)

    if set_file is not None:
        if build_all is not None or config_paths:
            click.secho(
                "--set cannot be combined with --all or with config paths.",
                fg="red", err=True,
            )
            raise SystemExit(1)
        from .release_set import load_release_set

        try:
            listed = load_release_set(set_file, _REPO_ROOT)
        except ValueError as e:
            click.secho(str(e), fg="red", err=True)
            raise SystemExit(1) from None
        config_paths = tuple(os.path.relpath(p) for p in listed)
        click.echo(f"{set_file}: {len(config_paths)} configs")

    if build_all is not None:
        search_dir = Path(build_all)
        config_paths = tuple(str(p) for p in sorted(search_dir.rglob("*.yaml")))
        if not config_paths:
            click.secho(f"No .yaml files found in {search_dir}/.", fg="red", err=True)
            raise SystemExit(1)

    if not config_paths:
        click.secho(
            "Provide one or more config paths, or use --all or --set.",
            fg="red", err=True,
        )
        raise SystemExit(1)

    if slice_spec is not None:
        parts = re.fullmatch(r"(\d+)/(\d+)", slice_spec)
        if not parts or not int(parts.group(1)) < int(parts.group(2)):
            click.secho(
                "--slice takes I/N with I from 0 to N-1, for example 3/8.",
                fg="red", err=True,
            )
            raise SystemExit(1)
        index, count = int(parts.group(1)), int(parts.group(2))
        whole = len(config_paths)
        config_paths = config_paths[index::count]
        click.echo(f"slice {index} of {count}: {len(config_paths)} of {whole} configs")
        if not config_paths:
            return

    failed = []
    if jobs > 1 and len(config_paths) > 1:
        # Each book in a process of its own. What a book prints is kept and
        # shown whole, in the order of the list, so the log reads as it does
        # for a build of one book after another. "spawn" on every system: a
        # worker starts clean and takes nothing from this process but the
        # offline rule.
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        click.echo(f"{len(config_paths)} books, {jobs} at a time")
        with ProcessPoolExecutor(
            max_workers=jobs,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_build_worker_init,
            initargs=("offline", text_mode),
        ) as pool:
            for config_path, ok, text in pool.map(_build_one_captured, config_paths):
                click.echo(text, nl=False)
                if not ok:
                    failed.append(config_path)
    else:
        for config_path in config_paths:
            if not _build_one(config_path):
                failed.append(config_path)

    if failed:
        click.secho(f"\n{len(failed)} build(s) failed: {', '.join(failed)}", fg="red", err=True)
        raise SystemExit(1)


# One cell per template family / formatting regime — the fast visual
# regression sweep. Born from the centered ayah-popup catch (owner
# 2026-07-19): every rule here covers a distinct CSS/template surface, so a
# formatting break anywhere in the matrix shows up in ~a dozen books.
EYEBALL_SET = [
    "configs/arabic/hafs_inline.yaml",       # flowing Arabic (.surah-text)
    "configs/arabic/hafs_ayah.yaml",         # standalone ayah blocks (right-aligned)
    "configs/arabic/indopak_ayah.yaml",      # Nastaleeq + ayah_marker branch + PUA armor
    "configs/bilingual/en_sahih.yaml",       # bilingual ayah-by-ayah (.bilin)
    "configs/bilingual/en_sahih_warsh.yaml",  # Warsh script + alignment table
    "configs/bilingual-interactive/en_sahih_mukhtasar.yaml",  # grouped tafsir popups
    "configs/interactive/en_sahih.yaml",     # flowing + popup translation
    "configs/interactive/ar_mukhtasar.yaml",  # tafsir-as-text flow
    "configs/ayah-popup/en_sahih.yaml",      # ayah blocks + popup translation
    "configs/wbw/en_indopak.yaml",           # word-by-word + Nastaleeq + 15-line pagemap
    "configs/wbw/en_glosses_only.yaml",      # glosses-only wbw pilot
]

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@main.command()
@click.option("--fresh", is_flag=True, help="Re-fetch all data instead of reusing.")
@_logged("eyeball")
def eyeball(fresh: bool):
    """Build one cell per base type into output/eyeball/ for visual review.

    The folder is cleared on every run, so it only ever holds the current
    sweep. Open the results in KOReader after template/CSS changes — this is
    the quick catch for formatting regressions across the whole matrix.
    """
    from .data.cache import set_stale_policy

    set_stale_policy("refetch" if fresh else "reuse")

    missing = [p for p in EYEBALL_SET if not (_REPO_ROOT / p).exists()]
    if missing:
        click.secho(
            "EYEBALL_SET is stale — missing configs (update the list in cli.py):",
            fg="red", err=True,
        )
        for p in missing:
            click.echo(f"  {p}", err=True)
        raise SystemExit(1)

    out_dir = _REPO_ROOT / "output" / "eyeball"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)

    failed = []
    for rel in EYEBALL_SET:
        click.echo(f"\nBuilding: {rel}")
        try:
            config = load_config(_REPO_ROOT / rel)
            config.output.directory = str(out_dir)
            for warning in config.warnings:
                click.secho(f"  Warning: {warning}", fg="yellow", err=True)
            output_path = build_epub(config)
            click.secho(f"  Done: {output_path}", fg="green")
        except Exception as e:
            click.secho(f"  Failed: {e}", fg="red", err=True)
            failed.append(rel)

    click.echo()
    if failed:
        click.secho(f"{len(failed)} eyeball build(s) failed: {', '.join(failed)}",
                    fg="red", err=True)
        raise SystemExit(1)
    click.secho(f"Eyeball set ready: {len(EYEBALL_SET)} EPUBs in {out_dir}/", fg="green")


@main.command()
@click.argument("configs_dir", default="configs", type=click.Path(exists=True, file_okay=False))
def preflight(configs_dir: str):
    """Probe every endpoint the build will hit BEFORE the 40-minute build.

    Derives the probe matrix from the configs themselves (~2 dozen cheap
    calls with schema checks); prints a full pass/fail table; exits 1 on
    any failure. Run as a release.yml gate and before local full builds.
    """
    from .preflight import run_preflight

    raise SystemExit(run_preflight(configs_dir))


@main.command()
@click.argument("directory", default="output", type=click.Path(exists=True, file_okay=False))
@click.option("--no-epubcheck", is_flag=True, help="Skip epubcheck, only run content verification.")
@click.option(
    "--record",
    "record_file",
    type=click.Path(dir_okay=False),
    default=None,
    help="Write the checksum and name of every book that passed both passes "
    "in this run to FILE (the format of sha256sum).",
)
@click.option(
    "--passed",
    "passed_files",
    type=click.Path(exists=True, dir_okay=False),
    multiple=True,
    help="A list written by --record on another machine: a book with the "
    "same name and checksum is not run through epubcheck again. Every "
    "other book is. May be given more than once.",
)
@_logged("validate")
def validate(
    directory: str,
    no_epubcheck: bool,
    record_file: str | None,
    passed_files: tuple[str, ...],
):
    """Validate all EPUB files in DIRECTORY (default: output/).

    Runs two passes:
      1. Content verification — 114 surahs, ayah counts per riwayah, cover image.
      2. epubcheck — EPUB3 structural conformance.

    Use --no-epubcheck to skip the second pass (faster, no Java dependency).

    epubcheck is the slow pass. Several machines can share it: each builds
    a slice of the books (build --slice), checks it and keeps a list
    (--record); the machine that builds all books hands those lists over
    (--passed) and runs epubcheck only on a book no list covers. Builds are
    the same byte for byte, so a book with the same checksum is the same
    book. With --record or --passed a missing epubcheck is an error.
    """
    if record_file is not None and no_epubcheck:
        click.secho("--record needs epubcheck: there is nothing to record without it.", fg="red", err=True)
        raise SystemExit(1)
    epub_files = sorted(Path(directory).glob("*.epub"))
    if not epub_files:
        click.secho(f"No .epub files found in {directory}/.", fg="red", err=True)
        raise SystemExit(1)

    total = len(epub_files)
    passed_elsewhere = _read_passed_lists(passed_files)
    checksums: dict[str, str] = {}

    # Pass 1: Content verification
    click.secho("Content verification...", bold=True)
    content_failed = []
    for i, epub_path in enumerate(epub_files, 1):
        errors = _verify_epub_content(epub_path)
        if errors:
            click.secho(f"[{i}/{total}] FAIL: {epub_path.name}", fg="red")
            for err in errors:
                click.echo(f"  {err}")
            content_failed.append(epub_path.name)
        else:
            click.secho(f"[{i}/{total}] OK: {epub_path.name}", fg="green")

    click.echo()
    if content_failed:
        click.secho(
            f"Content: {len(content_failed)}/{total} failed", fg="red", err=True
        )
    else:
        click.secho(f"Content: all {total} EPUBs OK.", fg="green")

    # Pass 2: epubcheck
    if no_epubcheck:
        click.echo("Skipping epubcheck (--no-epubcheck).")
    else:
        epubcheck_bin = shutil.which("epubcheck")
        if epubcheck_bin is None and (record_file is not None or passed_files):
            # Machines that share the check: a list must never say "passed"
            # for a book nothing looked at, and a book no list covers must
            # be looked at here.
            click.secho(
                "epubcheck not found, and --record or --passed needs it.",
                fg="red", err=True,
            )
            raise SystemExit(1)
        if epubcheck_bin is None:
            click.secho(
                "epubcheck not found — skipping. Install with: brew install epubcheck",
                fg="yellow", err=True,
            )
        else:
            click.echo()
            click.secho("Running epubcheck...", bold=True)
            epubcheck_failed = []
            checked_here: list[Path] = []
            covered = 0
            for i, epub_path in enumerate(epub_files, 1):
                if record_file is not None or passed_elsewhere:
                    checksums[epub_path.name] = _sha256_of(epub_path)
                if checksums.get(epub_path.name) in passed_elsewhere.get(epub_path.name, ()):
                    covered += 1
                    click.secho(
                        f"[{i}/{total}] passed on another machine: {epub_path.name}", fg="green"
                    )
                    continue
                result = subprocess.run(
                    [epubcheck_bin, str(epub_path)],
                    capture_output=True, text=True,
                )
                if result.returncode != 0:
                    errs = [l for l in result.stderr.splitlines() if "ERROR" in l or "FATAL" in l]
                    click.secho(f"[{i}/{total}] FAIL ({len(errs)}): {epub_path.name}", fg="red")
                    for err in errs[:5]:
                        click.echo(f"  {err}")
                    if len(errs) > 5:
                        click.echo(f"  ... and {len(errs) - 5} more errors")
                    epubcheck_failed.append(epub_path.name)
                else:
                    click.secho(f"[{i}/{total}] OK: {epub_path.name}", fg="green")
                    checked_here.append(epub_path)

            click.echo()
            if passed_files:
                click.echo(
                    f"epubcheck: {covered} of {total} passed on another machine, "
                    f"{total - covered} checked here."
                )
            if epubcheck_failed:
                click.secho(
                    f"epubcheck: {len(epubcheck_failed)}/{total} failed", fg="red", err=True
                )
                content_failed.extend(epubcheck_failed)
            else:
                click.secho(f"epubcheck: all {total} EPUBs passed.", fg="green")

            if record_file is not None:
                bad = set(content_failed)
                lines = [
                    f"{checksums[p.name]}  {p.name}\n"
                    for p in checked_here
                    if p.name not in bad
                ]
                Path(record_file).write_text("".join(lines), encoding="utf-8")
                click.echo(f"{record_file}: {len(lines)} books recorded as passed.")

    if content_failed:
        click.echo()
        click.secho("FAILED:", fg="red", err=True)
        for name in sorted(set(content_failed)):
            click.echo(f"  {name}", err=True)
        raise SystemExit(1)


def _sha256_of(path: Path) -> str:
    """The sha256 of a file, as hex."""
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_passed_lists(files: tuple[str, ...]) -> dict[str, set[str]]:
    """The lists `validate --record` wrote: {book name: its checksums}.

    A line is a sha256, white space and a file name, as sha256sum writes
    it; any other line is ignored (a list handed over by a job that was
    skipped is empty).
    """
    passed: dict[str, set[str]] = {}
    for file in files:
        for line in Path(file).read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
                passed.setdefault(parts[1].lstrip("*"), set()).add(parts[0])
    return passed


def _verify_epub_content(epub_path: Path) -> list[str]:
    """Verify EPUB content integrity: chapters, ayah counts, cover image."""
    # Detect riwayah from filename — old scheme `quran_warsh_...` and
    # frozen grammar v1 `quran_warsh-uthmani_...` both start the second
    # token with "warsh".
    is_warsh = "_warsh_" in epub_path.name or "_warsh-" in epub_path.name
    ayah_counts = AYAH_COUNTS_WARSH if is_warsh else AYAH_COUNTS_HAFS
    expected_total = sum(ayah_counts.values())

    errors = []
    try:
        with zipfile.ZipFile(epub_path) as zf:
            names = set(zf.namelist())

            # Check 114 chapter files
            chapter_files = sorted(
                n for n in names if n.startswith("OEBPS/chapter-") and n.endswith(".xhtml")
            )
            if len(chapter_files) != 114:
                errors.append(f"Expected 114 chapter files, found {len(chapter_files)}")

            # Check ayah counts per chapter
            total_ayahs = 0
            for chapter_file in chapter_files:
                content = zf.read(chapter_file).decode("utf-8")
                matches = _AYAH_ID_RE.findall(content)
                surah_num = int(chapter_file.split("chapter-")[1].split(".")[0])
                actual = len(matches)
                total_ayahs += actual
                expected = ayah_counts.get(surah_num)
                if expected is not None and actual != expected:
                    errors.append(
                        f"chapter-{surah_num}: expected {expected} ayahs, got {actual}"
                    )

            if total_ayahs != expected_total:
                errors.append(f"Total ayahs: expected {expected_total}, got {total_ayahs}")

            # Cover image
            if "OEBPS/cover.png" not in names:
                errors.append("Missing cover.png")
            else:
                cover_size = zf.getinfo("OEBPS/cover.png").file_size
                if cover_size < _MIN_COVER_BYTES:
                    errors.append(f"cover.png suspiciously small ({cover_size} bytes)")

    except zipfile.BadZipFile:
        errors.append("Not a valid ZIP file")
    return errors


@main.command()
def clear_cache():
    """Clear all cached data and fonts."""
    count = cache_clear()
    click.echo(f"Cleared {count} cached files.")


@main.group()
def texts():
    """The list of texts (data/texts.json) and the gate a build passes."""


@texts.command("gate")
@click.argument("config_paths", nargs=-1, type=click.Path(exists=True))
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="The configs listed in this file (release_set.txt).")
@click.option("--release", is_flag=True,
              help="As for a release: a known fault that nobody decided about stops too.")
@click.option("--fetch", is_flag=True,
              help="Allow fetching what the data cache lacks (default: offline, a miss is an error).")
def texts_gate(config_paths: tuple[str, ...], set_file: str | None, release: bool, fetch: bool):
    """Would the texts of these books pass the gate of a build?

    Loads every distinct translation and tafsir of the given configs the way
    a book gets it, and compares it with the list: is it listed, is it the
    state that was checked, is it out, has it faults nobody decided about.
    Changes nothing. The same check runs inside every build; this command
    gives the answer for the whole set in its first minute.
    """
    from . import texts as T
    from .data.cache import set_stale_policy

    if not fetch:
        set_stale_policy("offline")
    if set_file is not None:
        from .release_set import load_release_set

        try:
            config_paths = tuple(os.path.relpath(p) for p in load_release_set(set_file, _REPO_ROOT))
        except ValueError as e:
            click.secho(str(e), fg="red", err=True)
            raise SystemExit(1) from None
    if not config_paths:
        click.secho("Provide config paths, or use --set.", fg="red", err=True)
        raise SystemExit(1)

    # The repairs first: a build refuses the repair file when an entry rests on nothing a
    # program can check, so nothing could be loaded after that.
    from . import repair_rule as R

    repairs = json.loads((_REPO_ROOT / "data" / "translation_patches.json").read_text(encoding="utf-8"))
    notes = R.notes_on_record()
    repair_count = R.counts(repairs, notes)
    repair_waits = R.waiting(repairs, notes)
    click.echo(f"repairs of ayahs: {sum(repair_count.values())}; {repair_count['proven']} proven by program, "
               f"{repair_count['by-copy']} resting on a second copy, "
               f"{repair_count['by-names']} on the names and numbers of the Arabic "
               f"(for both the words and the facts are checked by program), "
               f"{repair_count['owner']} kept on the owner's word, {repair_count['waits']} wait for the owner's word, "
               f"{repair_count['refused']} refused")
    for key, why in repair_waits.items():
        click.echo(f"  waits: {key} {repairs[key].get('edition', '')}: {why}")
    refused_repairs = R.faults(repairs, notes)
    if refused_repairs:
        for key, reasons in refused_repairs.items():
            click.secho(f"  STOP: the repair {key}: {reasons[0]}", fg="red", err=True)
        click.secho("  A repair rests on the source's own words, a text served twice, a second copy of a text "
                    "that is cut short, or a correction the source announced. What rests on a reading is an "
                    "open fault of the text (data/texts.json), not a repair.", fg="red", err=True)
        raise SystemExit(1)
    # what the entries record, against the sources on this machine: a wrong record is no proof
    compared, not_as_recorded = R.evidence(repairs, _REPO_ROOT)
    click.echo("  the repairs' recorded texts against the sources on this machine: "
               + "; ".join(f"{n} {what}" for what, n in sorted(compared.items())))
    if not_as_recorded:
        for line in not_as_recorded:
            click.secho(f"  STOP: {line}", fg="red", err=True)
        raise SystemExit(1)

    entries = T.load_list()
    wanted = T.texts_of_configs(load_config(p) for p in config_paths)
    # one line per text: its forms (the numberings it is laid on) together
    stops: list[str] = []
    per_text: dict[str, dict] = {}
    for (key, form), item in sorted(wanted.items()):
        try:
            digest = T.digest_of_text(item["slot"], form, item["config"])
        except Exception as e:
            stops.append(f"{key} [{form}]: could not be loaded: {e}")
            continue
        v = T.judge(key, form, digest, entries)
        seen = per_text.setdefault(key, {"books": 0, "forms": [], "stop": None})
        seen["books"] += item["books"]
        seen["forms"].append(form)
        if v.stops_a_set and not seen["stop"]:
            seen["stop"] = v.message
    waiting = []
    put_off = []
    passed = 0
    for key, seen in per_text.items():
        where = f"{seen['books']} book(s); {', '.join(seen['forms'])}"
        if seen["stop"]:
            stops.append(f"{seen['stop']} ({where})")
            continue
        name = entries[key].get("name") or ""
        deferred = T.deferred_faults(entries[key])
        if deferred:
            places = "; ".join(f.get("where", "?") for f in deferred)
            put_off.append(f"{key} {name}: {len(deferred)} fault(s) at {places} ({where})")
        open_ = T.open_faults(entries[key])
        if open_:
            places = "; ".join(f.get("where", "?") for f in open_)
            waiting.append(f"{key} {name}: {len(open_)} fault(s) at {places} ({where})")
        elif not deferred:
            passed += 1
    click.echo(f"texts of {len(config_paths)} books: {len(per_text)} texts; {passed} as checked, "
               f"{len(waiting)} with known faults that nobody decided about, "
               f"{len(put_off)} with faults put off (deferred), {len(stops)} stopped")
    for line in waiting:
        click.echo(f"  known, open: {line}")
    for line in put_off:
        click.echo(f"  known, put off: {line}")
    for line in stops:
        click.secho(f"  STOP: {line}", fg="red", err=True)
    if stops or (release and (waiting or repair_waits)):
        if release and waiting and not stops:
            click.secho("  A release needs a decision on each open fault (data/texts.json): "
                        "repaired, accepted, deferred with a note, or the text out.",
                        fg="red", err=True)
        if release and repair_waits and not stops:
            click.secho("  A release needs the owner's word on each repair that waits "
                        "(data/translation_patches.json): keep, with their words and the day under "
                        "\"owner\", or the repair out and its fault open.", fg="red", err=True)
        raise SystemExit(1)
    click.secho("  the gate is passed", fg="green")


@texts.command("faults")
@click.option("--state", "states", multiple=True, type=click.Choice(["open", "accepted", "deferred", "repaired"]),
              help="Only faults in this state (may be given more than once). Default: open and deferred.")
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="Only the texts of the books listed in this file (release_set.txt).")
@click.option("--origin", default=None, help="Only faults of this origin (source, ours, ...).")
@click.option("--severity", "severities", multiple=True,
              type=click.Choice(["wrong", "missing", "look", "unfiled"]),
              help="Only faults of this severity (may be given more than once).")
def texts_faults(states: tuple[str, ...], set_file: str | None, origin: str | None,
                 severities: tuple[str, ...]):
    """Every known fault, one line each, the heaviest first: the text, the
    place, what is wrong, whose fault it is, which check found it, and what
    was decided.

    Three severities, by what a reader meets: wrong (what stands at an ayah
    is not that ayah's text), missing (something that belongs there is not
    there), look (the right text, damaged or cluttered).

    Reads only the list (data/texts.json): nothing is loaded or fetched.
    """
    from . import texts as T

    entries = T.load_list()
    keys = None
    if set_file is not None:
        from .release_set import load_release_set

        try:
            paths = load_release_set(set_file, _REPO_ROOT)
        except ValueError as e:
            click.secho(str(e), fg="red", err=True)
            raise SystemExit(1) from None
        keys = {key for (key, _form) in T.texts_of_configs(load_config(p) for p in paths)}
    wanted = set(states) if states else {"open", "deferred"}
    order = [*T.SEVERITIES, "unfiled"]
    by_severity: dict[str, list[tuple[str, dict, list[str]]]] = {s: [] for s in order}
    texts_with: set[str] = set()
    for key, e in sorted(entries.items()):
        if keys is not None and key not in keys:
            continue
        open_ids = {id(f) for f in T.open_faults(e)}
        lines: dict[str, list[str]] = {}
        for f in e.get("faults", []):
            # a deferred fault without a note is an open one
            state = "open" if id(f) in open_ids else f.get("state", "open")
            severity = T.severity_of(f)
            if state not in wanted or (origin and f.get("origin") != origin):
                continue
            if severities and severity not in severities:
                continue
            line = (f"    {state:8}  {f.get('where', '?')}: {f.get('what', '')}"
                    f"  [origin: {f.get('origin', '?')}; found by: {f.get('found_by', '?')}]")
            for field, label in (("note", "note"), ("repaired_by", "repaired by"),
                                 ("copies", "other copies"), ("reported", "reported")):
                if f.get(field):
                    line += f"\n              {label}: {f[field]}"
            lines.setdefault(severity, []).append(line)
        for severity, its in lines.items():
            by_severity[severity].append((key, e, its))
            texts_with.add(key)
    shown = 0
    counts = []
    for severity in order:
        rows = by_severity[severity]
        n = sum(len(its) for _key, _e, its in rows)
        if not n:
            continue
        shown += n
        counts.append(f"{n} {severity}")
        click.echo(f"== {severity}: {n} fault(s) in {len(rows)} text(s): {T.SEVERITY_WORDS[severity]}")
        for key, e, its in rows:
            out = "  OUT" if e.get("out") else ""
            click.echo(f"{key}  {e.get('language') or ''}  {e.get('name') or ''}{out}")
            for line in its:
                click.echo(line)
    click.echo(f"{shown} fault(s) in {len(texts_with)} text(s) ({', '.join(sorted(wanted))})"
               + (": " + ", ".join(counts) if counts else ""))


@texts.command("repairs")
@click.option("--day", default=None, help="Only the repairs of this day (YYYY-MM-DD).")
@click.option("--since", default=None, help="Only the repairs of this day and later (YYYY-MM-DD).")
@click.option("--text", "text_key", default=None,
              help="Only the repairs of one text: the start of the key, such as 39, qul:919 or local:asad.")
@click.option("--full", is_flag=True, help="Also print each ayah whole, before and after.")
@click.option("--notes", is_flag=True, help="List the repaired notes (data/footnote_patches.json) instead.")
@click.option("--json", "as_json", is_flag=True,
              help="One JSON document with every field of every repair shown (for a program or an "
                   "assistant): the words taken out and put in, the ayah whole before and after, how we "
                   "know, and where the ayah stands in a book.")
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="With --json: also name, for each repair, the books of this list (release_set.txt) "
                   "that print the repaired text.")
def texts_repairs(day: str | None, since: str | None, text_key: str | None, full: bool, notes: bool,
                  as_json: bool, set_file: str | None):
    """Every repair of an ayah's text, to read through: the text and the
    ayah, the day, what was wrong, the words taken out and the words put in,
    and how we know.

    A repair is an entry of data/translation_patches.json. It holds the
    ayah as the source serves it and as the books print it, so the two can
    be compared at any later day. Reads only that file: nothing is loaded
    or fetched.

    With --json the same comes as one document for a program or an
    assistant that walks a person through the repairs: per repair the
    text's key in the list of texts, its language, the ayah, the book's
    element that holds it (in both numberings), and with --set the books
    to open. It reads the list of texts and the configs of the set too.
    """
    import difflib
    import json

    if set_file is not None and not as_json:
        raise click.UsageError("--set names the books in the JSON document: give --json with it.")

    def words_changed(before: str, after: str) -> tuple[list[str], list[str]]:
        old, new = before.split(), after.split()
        cut, added = [], []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
            if tag in ("replace", "delete"):
                cut.append(" ".join(old[i1:i2]))
            if tag in ("replace", "insert"):
                added.append(" ".join(new[j1:j2]))
        return cut, added

    def as_list(sources) -> list[str]:
        return [s for s in (sources if isinstance(sources, list) else [sources]) if s]

    listed = books_of = warsh_of = None
    if as_json:
        from . import texts as T
        from .data.alignment import load_alignment

        listed = T.load_list()
        warsh_of = load_alignment()
        if set_file is not None:
            from .release_set import load_release_set

            try:
                paths = load_release_set(set_file, _REPO_ROOT)
            except ValueError as e:
                click.secho(str(e), fg="red", err=True)
                raise SystemExit(1) from None
            books_of = {}
            for path in paths:
                config = load_config(path)
                if config.translation is None:
                    continue
                numbering = "warsh" if config.quran.script.endswith("warsh") else "hafs"
                books_of.setdefault(T.translation_key(config.translation), []).append(
                    {"file": Path(config.output_filename).name + ".epub", "numbering": numbering,
                     "layout": config.layout.structure})

    def list_key(repair_key: str) -> str:
        """The key of a repair's text in the list of texts."""
        parts = repair_key.split(":")[:-2]
        return ":".join(parts) if len(parts) == 2 else f"quran_api:{parts[0]}"

    def place(surah: int, ayah: int) -> dict:
        """Where an ayah of the usual (Hafs) count stands in a book: the
        element's id, and the same for a book that counts as Warsh does."""
        where = {"hafs": {"ayah": f"{surah}:{ayah}", "id": f"ayah-{surah}-{ayah}"}}
        ranges = warsh_of.get(surah) or []
        if 1 <= ayah <= len(ranges):
            first, last = ranges[ayah - 1]
            where["warsh"] = {"ayah": f"{surah}:{first}" if first == last else f"{surah}:{first}-{last}",
                              "id": f"ayah-{surah}-{first}"}
        return where

    if notes:
        entries = json.loads((_REPO_ROOT / "data" / "footnote_patches.json").read_text(encoding="utf-8"))
        shown = on_file = 0
        rows = []
        for key, e in entries.items():
            if key.startswith("_"):
                continue
            on_file += 1
            restored = e.get("restored")
            if text_key and str(e.get("resource_id")) != text_key:
                continue
            if day and restored != day:
                continue
            if since and not (restored and restored >= since):
                continue
            shown += 1
            if as_json:
                text = f"quran_api:{e.get('resource_id')}"
                surah, _, ayah = str(e.get("locus", "")).partition(":")
                row = {"note": key, "text": text if text in listed else None,
                       "resource_id": e.get("resource_id"),
                       "edition": (listed.get(text) or {}).get("name"),
                       "language": (listed.get(text) or {}).get("language"),
                       "at": e.get("locus"), "day": restored,
                       "before": e.get("truncated", ""), "after": e.get("full", ""),
                       "how_we_know": as_list(e.get("sources"))}
                if surah.isdigit() and ayah.isdigit():
                    row["in_a_book"] = place(int(surah), int(ayah))
                if books_of is not None:
                    row["books"] = books_of.get(text, [])
                rows.append(row)
                continue
            click.echo(f"note {key}   text {e.get('resource_id')}   at {e.get('locus', '?')}")
            click.echo(f"    as the source serves it: {e.get('truncated', '')}")
            click.echo(f"    as the books print it:   {e.get('full', '')}")
            for source in as_list(e.get("sources")):
                click.echo(f"    how we know: {source}")
        if as_json:
            click.echo(json.dumps({
                "about": "Repaired notes of translations (data/footnote_patches.json): 'before' is the note "
                         "as the source serves it, 'after' as the books print it. 'at' is the ayah the note "
                         "belongs to; 'in_a_book' names the element that holds that ayah (id), in a book of "
                         "the usual count ('hafs') and in one that counts as Warsh does. 'books' (with "
                         "--set) are the books that print the text.",
                "on_file": on_file, "shown": shown, "notes": rows}, ensure_ascii=False, indent=1))
            return
        click.echo(f"{shown} repaired note(s) shown")
        return

    from . import repair_rule as R

    entries = json.loads((_REPO_ROOT / "data" / "translation_patches.json").read_text(encoding="utf-8"))
    standing = R.standings(entries, R.notes_on_record())
    stands = {"proven": "proven by program",
              "by-copy": "the facts checked by program; that the second copy is the right one is the kind's premise",
              "by-names": "the words checked by program; the place told by the names and numbers of the Arabic",
              "owner": "kept on the owner's word",
              "waits": "waits for the owner's word", "refused": "REFUSED by the rule"}

    def rests_on(key: str, e: dict) -> str:
        how = {"moved": "the source's own words, moved", "doubled": "a text served twice, once taken out",
               "second-copy": "a second copy of the same translation",
               "announced": "a correction the source announced"}.get(e.get("ground"), "no ground named")
        if e.get("ground") == "moved" and e.get("placed_by") == "second-copy":
            how += " (placed by a second copy)"
        return f"{how}; {stands[standing[key][0]]}"

    on_file = shown = 0
    rows = []
    for key, e in entries.items():
        if key.startswith("_"):
            continue
        on_file += 1
        patched = e.get("patched")
        if day and patched != day:
            continue
        if since and not (patched and patched >= since):
            continue
        if text_key and not key.startswith(text_key + ":"):
            continue
        shown += 1
        cut, added = words_changed(e["upstream"], e["fixed"])
        if as_json:
            text = list_key(key)
            surah, ayah = (int(n) for n in key.split(":")[-2:])
            row = {"key": key, "text": text if text in listed else None,
                   "edition": e.get("edition") or (listed.get(text) or {}).get("name"),
                   "language": (listed.get(text) or {}).get("language"),
                   "surah": surah, "ayah": ayah, "day": patched,
                   "what_was_wrong": e.get("defect", ""),
                   "taken_out": cut, "put_in": added,
                   "before": e["upstream"], "after": e["fixed"],
                   "how_we_know": as_list(e.get("sources")),
                   "rests_on": e.get("ground"), "standing": standing[key][0],
                   "taken_from": e.get("from"), "placed_by": e.get("placed_by"),
                   "witness": e.get("witness"), "announcement": e.get("announcement"),
                   "owner": e.get("owner"), "waits": e.get("waits"),
                   "in_a_book": place(surah, ayah)}
            if books_of is not None:
                row["books"] = books_of.get(text, [])
            rows.append(row)
            continue
        click.echo(f"{key}   {e.get('edition', '?')}   ayah {e.get('verse_key', '?')}   "
                   f"repaired {patched or '(day not recorded)'}")
        click.echo(f"    what was wrong: {e.get('defect', '')}")
        click.echo(f"    rests on: {rests_on(key, e)}")
        if e.get("waits"):
            click.echo(f"    a program cannot show: {e['waits']}")
        for piece in cut:
            click.echo(f"    taken out: {piece}")
        for piece in added:
            click.echo(f"    put in:    {piece}")
        if full:
            click.echo(f"    before: {e['upstream']}")
            click.echo(f"    after:  {e['fixed']}")
        for source in e.get("sources", []):
            click.echo(f"    how we know: {source}")
    if as_json:
        click.echo(json.dumps({
            "about": "Repairs of ayahs in translations (data/translation_patches.json). 'before' is the "
                     "ayah as the source serves it, 'after' as the books print it; 'taken_out' and "
                     "'put_in' are the stretches of words that differ. 'rests_on' is the repair's ground "
                     "(moved, doubled, second-copy, announced) and 'standing' what the rule's program says "
                     "of it: proven, by-copy (the facts checked; that the second copy is the right one of "
                     "the two is the kind's premise), by-names (the words checked; the place told by the names "
                     "and numbers of the Arabic), owner (kept on the owner's word), waits (for that word); 'taken_from', "
                     "'placed_by', 'witness', 'announcement', 'owner' and 'waits' are its evidence. "
                     "'text' is the text's key in the "
                     "list of texts (data/texts.json), null for a text the list does not hold. 'day' is "
                     "null where no day was recorded. 'in_a_book' names the element that holds the ayah "
                     "(id): 'hafs' in a book of the usual count, 'warsh' in a book that counts as Warsh "
                     "does (there one ayah may hold the text of two, or two the text of one). 'books' "
                     "(with --set) are the books that print the text, each with its numbering and layout.",
            "on_file": on_file, "shown": shown, "repairs": rows}, ensure_ascii=False, indent=1))
        return
    click.echo(f"{shown} repair(s) shown, {on_file} on file (the repaired notes: --notes)")


@texts.command("list")
def texts_list():
    """The list as a table: every text, its state, when it was checked."""
    from . import texts as T

    entries = T.load_list()
    if not entries:
        click.echo("data/texts.json has no entries")
        return
    for key, e in sorted(entries.items()):
        faults = e.get("faults", [])
        by_state = {s: sum(1 for f in faults if f.get("state", "open") == s) for s in T.FAULT_STATES}
        marks = ", ".join(f"{n} {s}" for s, n in by_state.items() if n)
        click.echo(f"{T.state_of(e):9}  {key:38}  {e.get('checked') or '-':10}  "
                   f"{(e.get('language') or ''):4} {e.get('name') or ''}"
                   + (f"  [{marks}]" if marks else ""))


@texts.command("page")
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="The books whose texts the page covers (default: release_set.txt).")
@click.option("-o", "--output", type=click.Path(dir_okay=False), default=None,
              help="Where to write the page (default: KNOWN_ISSUES.md in the repository).")
@click.option("--check", is_flag=True, help="Write nothing: is the page on file the one the data gives?")
def texts_page(set_file: str | None, output: str | None, check: bool):
    """Write the page of known issues in the texts, from the data files.

    What is known to be wrong in the texts of the published books, how heavy
    each issue is and what was done about it: the list of texts, the repairs
    of ayahs with what each rests on, the mended notes. The page is never
    edited by hand; after a change to the data, write it again.
    """
    from . import issues_page

    page = issues_page.render(_REPO_ROOT, Path(set_file) if set_file else _REPO_ROOT / "release_set.txt") + "\n"
    target = Path(output) if output else _REPO_ROOT / issues_page.PAGE
    if check:
        if not target.exists() or target.read_text(encoding="utf-8") != page:
            click.secho(f"{target.name} is not the page the data gives: write it again (quran-ebook texts page)",
                        fg="red", err=True)
            raise SystemExit(1)
        click.secho(f"{target.name} is the page the data gives", fg="green")
        return
    target.write_text(page, encoding="utf-8")
    click.echo(f"written: {target} ({page.count(chr(10))} lines)")


@main.group()
def sources():
    """Where everything comes from: the places, what we hold of each and of
    which day, the points of a report to a source, and a watch on a
    source's own change notes.

    Joined from the files that hold the facts (data/sources.json, the list
    of texts, the snapshot's list, the repair files, the font registry).
    Only `watch` goes to the network.
    """


def _release_keys(set_file: str | None) -> set[str] | None:
    """The keys of the texts in the books a set file lists, or None."""
    if set_file is None:
        return None
    from . import texts as T
    from .release_set import load_release_set

    try:
        paths = load_release_set(set_file, _REPO_ROOT)
    except ValueError as e:
        click.secho(str(e), fg="red", err=True)
        raise SystemExit(1) from None
    return {key for (key, _form) in T.texts_of_configs(load_config(p) for p in paths)}


def _days(first: str, last: str) -> str:
    if not last:
        return "-"
    return last if first == last else f"{first} to {last}"


@sources.command("list")
def sources_list():
    """The places, and what comes from each."""
    from . import sources as S
    from . import texts as T

    data = S.load()
    entries = T.load_list()
    rows = S.text_rows(entries)
    holdings = S.holding_rows()
    fonts = S.font_rows()
    watch = S.load_watch()
    for key, src in data.get("sources", {}).items():
        mine = [r for r in rows if r["source"] == key]
        texts_n = sum(1 for r in mine if not r["key"].startswith("package:"))
        packages_n = sum(1 for r in mine if r["key"].startswith("package:"))
        held = [h for h in holdings if h.get("source") == key]
        made = [h for h in holdings if h.get("maker") == key and h.get("source") != key]
        click.echo(f"{key}: {src.get('name', '')}  [{src.get('role', '')}]")
        click.echo(f"    {src.get('what', '')}")
        if src.get("address"):
            click.echo(f"    address: {src['address']}")
        if src.get("changes"):
            line = f"    it says what it changed: {src['changes']}"
            notes = watch.get(src.get("watch") or "", {}).get("notes", [])
            if notes:
                waiting = S.undecided(watch, src["watch"])
                line += (f" (read on {watch[src['watch']].get('read', '?')}: {len(notes)} notes, "
                         f"{len(waiting)} wait for work)")
            click.echo(line)
        else:
            click.echo("    it says what it changed: nowhere that we know of")
        if src.get("sign_in"):
            click.echo(f"    sign-in: {src['sign_in']}")
        parts = []
        if texts_n:
            with_open = sum(1 for r in mine if r["open"] and not r["key"].startswith("package:"))
            parts.append(f"{texts_n} texts of the books ({with_open} with faults nobody decided about)")
        if packages_n:
            parts.append(f"{packages_n} packages of the plugin")
        if held:
            parts.append(f"{len(held)} other things: " + ", ".join(h["id"] for h in held))
        if made:
            parts.append("made here, held through another place: " + ", ".join(h["id"] for h in made))
        font_n = [f for f in fonts if f["source"] == key]
        if font_n:
            parts.append(f"{len(font_n)} fonts: " + ", ".join(f["key"] for f in font_n))
        font_made = [f for f in fonts if f["maker"] == key and f["source"] != key]
        if font_made:
            parts.append("fonts made here, held through another place: " + ", ".join(f["key"] for f in font_made))
        click.echo("    from here: " + ("; ".join(parts) if parts else "nothing a build reads (a witness)"))
        if src.get("note"):
            click.echo(f"    note: {src['note']}")
    unplaced = [r["key"] for r in rows if not r["source"]]
    if unplaced:
        click.echo(f"texts and packages with no place named: {', '.join(unplaced)}")


@sources.command("texts")
@click.option("--source", "source", default=None, help="Only the texts from this place (a key of `sources list`).")
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="Only the texts of the books listed in this file (release_set.txt).")
def sources_texts(source: str | None, set_file: str | None):
    """Every text and package: where it is from, of which day our copy is,
    when it was checked, its faults nobody decided about (by severity), and
    what was repaired or restored here."""
    from . import sources as S
    from . import texts as T

    rows = S.text_rows(T.load_list(), _release_keys(set_file))
    if source:
        rows = [r for r in rows if r["source"] == source]
    click.echo("text | language | name | from | our copy of | checked | state | wrong/missing/look | "
               "ayahs repaired | notes mended")
    for r in rows:
        sev = r["by_severity"]
        if r["key"].startswith("package:"):
            copy = "inputs not in the snapshot's list" if not str(r["package"].get("pinned", "")).startswith("in part") \
                else "inputs in part in the snapshot's list"
        else:
            copy = _days(r["first"], r["last"])
            if copy == "-" and r["key"].startswith("local:"):
                copy = "in the repository"
        click.echo(" | ".join([
            r["key"], r["language"] or "-", r["name"], r["source"] or "?", copy, r["checked"] or "-", r["state"],
            f"{sev['wrong']}/{sev['missing']}/{sev['look']}" + (f" (+{sev['unfiled']} unfiled)" if sev["unfiled"] else ""),
            str(r["repaired"] or "-"), str(r["restored"] or "-"),
        ]))
    with_open = sum(1 for r in rows if r["open"])
    click.echo(f"{len(rows)} texts and packages; {with_open} with faults nobody decided about; "
               f"{sum(r['repaired'] for r in rows)} ayahs repaired, {sum(r['restored'] for r in rows)} notes mended "
               "(restored where the source cut them short, or put back in order)")


@sources.command("holdings")
def sources_holdings():
    """What the builds hold beside the texts: the Quran text of each
    script, tables, layouts, word data, and the fonts."""
    from . import sources as S

    for h in S.holding_rows():
        click.echo(f"{h['id']}: {h['name']}  [{h['kind']}]")
        click.echo(f"    from {h.get('source') or '?'}" + (f", made by {h['maker']}" if h.get("maker") and h["maker"] != h.get("source") else "")
                   + f"; held as {h['where']}" + (f"; our copy of {_days(h['first'], h['last'])}" if h["last"] else ""))
        for field, label in (("version", "version"), ("feeds", "goes into"), ("ours", "changed or made here"),
                             ("newer", "newer at the source")):
            if h.get(field):
                click.echo(f"    {label}: {h[field]}")
    click.echo("the fonts a build puts into a book:")
    for f in S.font_rows():
        click.echo(f"{f['key']}: {f['credit']}" + ("  [a changed copy]" if f["changed"] else ""))
        click.echo(f"    from {f['source'] or '?'}" + (f", made by {f['maker']}" if f["maker"] and f["maker"] != f["source"] else "")
                   + f"; pinned by {f['pinned']}")
        click.echo(f"    address: {f['address']}")
        if f["note"]:
            click.echo(f"    note: {f['note']}")
        if f["newer"]:
            click.echo(f"    newer at the source: {f['newer']}")


@sources.command("report")
@click.argument("source")
def sources_report(source: str):
    """The points of a report to one place (a key of `sources list`): every
    fault that is the source's, in a text that comes from it, not yet
    marked as reported. The heaviest first.

    These are the points, not the letter: a report is written when it is
    sent, and a point is checked a second time before that.
    """
    from . import sources as S
    from . import texts as T

    data = S.load()
    if source not in data.get("sources", {}):
        click.secho(f"no such place: {source} (see `quran-ebook sources list`)", fg="red", err=True)
        raise SystemExit(1)
    points = S.report_points(source, T.load_list())
    click.echo(f"Points for {data['sources'][source].get('name', source)}: "
               f"{len(points)} in {len({p['key'] for p in points})} texts")
    last = None
    for p in points:
        if p["severity"] != last:
            last = p["severity"]
            click.echo(f"== {last}: {T.SEVERITY_WORDS[last]}")
        f = p["fault"]
        state = f.get("state", "open")
        ours = {"repaired": "repaired here" + (f" ({f['repaired_by']})" if f.get("repaired_by") else ""),
                "accepted": "ships as it is", "deferred": "put off"}.get(state, "not repaired here")
        click.echo(f"{p['key']}  {p['language']}  {p['name']}")
        click.echo(f"    {f.get('where', '?')}: {f.get('what', '')}")
        click.echo(f"        here: {ours}; found by: {f.get('found_by', '?')}; on record since {f.get('since', '?')}")
        if f.get("copies"):
            click.echo(f"        other copies: {f['copies']}")


@sources.command("watch")
@click.option("--record", is_flag=True, help="Write the new notes into data/source_watch.json (with nothing decided).")
@click.option("--page", "pages", multiple=True, type=click.Path(exists=True, dir_okay=False),
              help="Read saved pages of the change notes instead of the network (may be given more than once).")
def sources_watch(record: bool, pages: tuple[str, ...]):
    """QUL's own change notes that are newer than the ones on record, and
    the recorded ones that still wait for work.

    Reads the public page qul.tarteel.ai/change_logs (no sign-in; nothing
    of ours is sent). Ends with exit code 1 when a note is new or still
    waits: a release should not go out over an unread note.
    """
    from . import sources as S

    watch = S.load_watch()
    known = {n["n"] for n in watch.get("qul", {}).get("notes", [])}
    if pages:
        found = [n for path in pages for n in S.parse_qul_change_logs(Path(path).read_text(encoding="utf-8"))]
    else:
        try:
            found = S.fetch_qul_notes(known)
        except Exception as e:  # the network, or a page that changed its form
            click.secho(f"the change notes could not be read: {type(e).__name__}: {e}", fg="red", err=True)
            raise SystemExit(2) from None
    if not found:
        click.secho("no note could be read from the page: has its form changed?", fg="red", err=True)
        raise SystemExit(2)
    fresh = S.new_notes(found, watch)
    click.echo(f"QUL's change notes: {len(found)} read, the newest of {max(n['date'] for n in found)}; "
               f"{len(known)} on record; {len(fresh)} new")
    for n in fresh:
        click.echo(f"  NEW  {n['n']}  {n['date']}  {n['kind']}  {n['resource']}: {n['title']}")
        if n["words"]:
            click.echo(f"         {n['words'][:300]}")
    if record and fresh:
        block = watch.setdefault("qul", {"address": S.QUL_CHANGE_LOGS, "notes": []})
        for n in fresh:
            block["notes"].append({**{k: n[k] for k in ("n", "date", "kind", "resource", "page", "title")},
                                   "ours": "", "done": ""})
        block["notes"].sort(key=lambda n: -n["n"])
        block["read"] = time.strftime("%Y-%m-%d")
        S.write_watch(watch)
        click.echo(f"  recorded {len(fresh)} new note(s) in data/source_watch.json: say for each what it means for us")
    elif not fresh and not pages:
        block = watch.get("qul")
        if block is not None and block.get("read") != time.strftime("%Y-%m-%d") and record:
            block["read"] = time.strftime("%Y-%m-%d")
            S.write_watch(watch)
    waiting = S.undecided(watch)
    if waiting:
        click.echo(f"{len(waiting)} recorded note(s) wait for work:")
        for n in waiting:
            click.echo(f"  {n['n']}  {n['date']}  {n['resource']}: {n['title']}")
            click.echo(f"         ours: {n.get('ours') or '?'}; {n.get('done') or 'nothing decided yet'}")
    if fresh or waiting:
        raise SystemExit(1)
    click.secho("  nothing new, nothing waiting", fg="green")


def _configs_for(config_paths: tuple[str, ...], set_file: str | None) -> tuple[str, ...]:
    """The configs a command covers: the given ones, or those of a set file."""
    if set_file is not None:
        from .release_set import load_release_set

        try:
            config_paths = tuple(os.path.relpath(p) for p in load_release_set(set_file, _REPO_ROOT))
        except ValueError as e:
            click.secho(str(e), fg="red", err=True)
            raise SystemExit(1) from None
    if not config_paths:
        click.secho("Provide config paths, or use --set.", fg="red", err=True)
        raise SystemExit(1)
    return config_paths


@main.group()
def books():
    """What each book is made of, and which books a publish is expected to change.

    A record tells beforehand which books change; a build only checks it.
    `made-of` prints one book's list, `record` writes the lists of a set,
    `expect` names the books expected to change against what is published,
    `check` sets built books beside that expectation.
    """


@books.command("made-of")
@click.argument("config_paths", nargs=-1, type=click.Path(exists=True))
def books_made_of(config_paths: tuple[str, ...]):
    """Print what the book of each config is made of. Nothing is built."""
    from . import made_of as M

    if not config_paths:
        click.secho("Provide config paths.", fg="red", err=True)
        raise SystemExit(1)
    for name, entry in M.lists_of_configs(config_paths).items():
        click.echo(name)
        for ingredient, digest in entry["made_of"].items():
            click.echo(f"  {digest[:12]}  {ingredient:<52} {M.describe(ingredient)}")


@books.command("record")
@click.argument("config_paths", nargs=-1, type=click.Path(exists=True))
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="The configs listed in this file (the release set).")
@click.option("--built", "built_dir", type=click.Path(exists=True, file_okay=False), default=None,
              help="Take the record from the books of this folder instead: the lists their "
                   "build kept beside them, and each book's parts and version.")
@click.option("-o", "--out", "out_path", required=True, type=click.Path(dir_okay=False),
              help="Where the record is written.")
@click.option("--jobs", default=4, show_default=True, help="Books loaded side by side.")
def books_record(config_paths: tuple[str, ...], set_file: str | None, built_dir: str | None,
                 out_path: str, jobs: int):
    """Write the record of a set of books: what each is made of, the
    builder's own files, the lines the tree has. Nothing is built."""
    from . import made_of as M

    if built_dir:
        found, without = M.of_built(built_dir)
        if without:
            click.secho(f"{len(without)} book(s) in {built_dir} have no list beside them "
                        f"(built by an older builder): {', '.join(without[:3])}", fg="red", err=True)
            raise SystemExit(1)
    else:
        found = M.lists_of_configs(_configs_for(config_paths, set_file), jobs)
    record = M.record(found)
    Path(out_path).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    click.echo(f"the record of {len(found)} books -> {out_path}")


def _then_or_stop(against: str) -> dict:
    from . import made_of as M

    try:
        then = M.read_record(against)
    except Exception as e:
        click.secho(f"The record at {M.record_address(against)} could not be read: {e}", fg="red", err=True)
        raise SystemExit(1) from None
    if then is not None and M.record_is_older(then):
        click.secho(f"The record at {M.record_address(against)} is of an older form than this builder "
                    "writes: nothing can be expected or checked against it; the next publish writes "
                    "the new form.", fg="yellow", err=True)
        raise SystemExit(2)
    fault = M.record_fault(then) if then is not None else None
    if fault:
        click.secho(f"The record at {M.record_address(against)} cannot be used: {fault}", fg="red", err=True)
        raise SystemExit(1)
    if then is None:
        click.secho(f"There is no record at {M.record_address(against)}: these books were published "
                    "before books had a record. Nothing can be expected or checked against them; "
                    "the first publish from this builder writes the first record.", fg="yellow", err=True)
        raise SystemExit(2)
    return then


@books.command("expect")
@click.argument("config_paths", nargs=-1, type=click.Path(exists=True))
@click.option("--set", "set_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="The configs listed in this file (the release set).")
@click.option("--against", required=True,
              help="What is published: test (the test channel), release (the latest release), "
                   "or a record file or its address.")
@click.option("--names", is_flag=True, help="Name every book under its reason.")
@click.option("--json", "json_out", type=click.Path(dir_okay=False), default=None,
              help="Also write the expectation as JSON here.")
@click.option("--jobs", default=4, show_default=True, help="Books loaded side by side.")
def books_expect(config_paths: tuple[str, ...], set_file: str | None, against: str, names: bool,
                 json_out: str | None, jobs: int):
    """Which books is a publish expected to change, and why? Nothing is built.

    The lists of the tree as it is now are set beside the published record.
    A book whose data, fonts or config differ is expected to change; so is
    a book that a new line of data/book_changes.json names (a change to the
    builder itself). Every other book is expected to stay as it is.
    """
    from . import made_of as M

    then = _then_or_stop(against)
    try:
        now = M.record(M.lists_of_configs(_configs_for(config_paths, set_file), jobs))
        expected = M.expect(then, now)
    except M.NotesError as e:
        click.secho(f"The lines about changes to the builder (data/book_changes.json) cannot be read: {e}",
                    fg="red", err=True)
        raise SystemExit(1) from None
    click.echo(f"What the record expects of a publish ({len(now['books'])} books, nothing built):")
    for line in M.say_expected(expected, then, now):
        click.echo(line)
    if names:
        for words, named in M.by_reason(expected):
            click.echo(f"\n{words}:")
            for name in named:
                click.echo(f"  {name}")
    if json_out:
        Path(json_out).write_text(json.dumps(expected, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


@books.command("check")
@click.option("--built", "built_dir", required=True, type=click.Path(exists=True, file_okay=False),
              help="The folder of newly built books (with the lists their build kept).")
@click.option("--against", required=True,
              help="What is published: test, release, or a record file or its address.")
@click.option("--local", is_flag=True,
              help="Leave the cover picture out of the comparison. Only for a comparison with "
                   "books from before 2026-12: the build machine's own libraries drew their "
                   "cover, another on each kind of machine. Since then a book is the same "
                   "on every machine.")
def books_check(built_dir: str, against: str, local: bool):
    """Did the built books come out as the record expected? Both ways:
    a book that changed without a reason, and a book that had a reason and
    did not change, each stop (exit code 1). Changes nothing."""
    from . import made_of as M

    then = _then_or_stop(against)
    built, without = M.of_built(built_dir)
    if without:
        click.secho(f"{len(without)} book(s) in {built_dir} have no list beside them "
                    f"(built by an older builder): {', '.join(without[:3])}", fg="red", err=True)
        raise SystemExit(1)
    try:
        now = M.record(built)
        expected = M.expect(then, now)
    except M.NotesError as e:
        click.secho(f"The lines about changes to the builder (data/book_changes.json) cannot be read: {e}",
                    fg="red", err=True)
        raise SystemExit(1) from None
    click.echo(f"What the record expects ({len(built)} built books):")
    for line in M.say_expected(expected, then, now):
        click.echo(line)
    verdict = M.check(expected, then, built, ignore_parts=("cover",) if local else ())
    click.echo("What was built:")
    for line in M.say_gaps(verdict):
        click.echo(line)
    if verdict["ok"]:
        changed = sum(1 for name in built if name in expected["change"])
        same = sum(1 for name in built if name in then.get("books", {})
                   and name not in expected["change"] and name not in verdict["unknown"])
        click.secho(f"- as expected: {changed} changed, {same} the same"
                    + (" (the cover picture left out)" if local else ""), fg="green")
        return
    for line in M.say_verdict(verdict):
        click.echo(line)
    click.secho("NOT as expected.", fg="red", err=True)
    raise SystemExit(1)


@main.group()
def snapshot():
    """Pin, verify and pack the upstream data a release builds from.

    Flow: `build --fresh` (or targeted builds) refreshes .cache → `snapshot
    diff` reviews what changed upstream → `snapshot make` commits the pin →
    `snapshot pack` + scripts/upload_data_snapshot.py publish the tarball.
    CI unpacks the tarball, runs `snapshot verify`, then builds --offline.
    """


@snapshot.command("make")
def snapshot_make():
    """Write data/snapshot_manifest.json from the current .cache contents."""
    from .data.snapshot import scan_cache, write_manifest

    entries, corrupt = scan_cache()
    if corrupt:
        click.secho(f"{len(corrupt)} corrupt cache entries — refusing to pin:",
                    fg="red", err=True)
        for k in corrupt[:20]:
            click.echo(f"  {k}", err=True)
        raise SystemExit(1)
    if not entries:
        click.secho("Cache is empty — nothing to pin.", fg="red", err=True)
        raise SystemExit(1)
    path = write_manifest(entries)
    click.secho(f"Pinned {len(entries)} cache entries → {path}", fg="green")


@snapshot.command("verify")
def snapshot_verify():
    """Check local .cache against the committed manifest (CI gate)."""
    from .data.snapshot import by_category, compare, load_manifest, scan_cache

    manifest = load_manifest()
    entries, corrupt = scan_cache()
    d = compare(entries, manifest)
    ok = not (d["changed"] or d["missing"] or corrupt)
    for label, keys in (("changed", d["changed"]), ("missing", d["missing"]),
                        ("corrupt", corrupt)):
        if keys:
            click.secho(f"{label}: {len(keys)} entries", fg="red")
            for cat, n in sorted(by_category(keys).items()):
                click.echo(f"  {cat} ×{n}")
    if d["extra"]:
        click.secho(f"extra (unpinned, ignored): {len(d['extra'])} entries",
                    fg="yellow")
    if not ok:
        click.secho("Snapshot verify FAILED — cache does not match the "
                    "committed manifest.", fg="red", err=True)
        raise SystemExit(1)
    click.secho(f"Snapshot verified: {len(manifest)} pinned entries match.",
                fg="green")


@snapshot.command("diff")
@click.option("--only-cached", is_flag=True,
              help="Compare only keys present locally (canary drift checks).")
@click.option("--fail-on-change", is_flag=True,
              help="Exit 3 when any pinned entry changed (drift-check gate).")
def snapshot_diff(only_cached: bool, fail_on_change: bool):
    """Report upstream drift: current .cache vs the committed manifest."""
    from .data.snapshot import by_category, compare, load_manifest, scan_cache

    manifest = load_manifest()
    entries, _ = scan_cache()
    d = compare(entries, manifest, only_cached=only_cached)
    if not (d["changed"] or d["missing"] or d["extra"]):
        click.secho("No drift — cache matches the committed manifest.", fg="green")
        return
    for label, keys in d.items():
        if keys:
            click.secho(f"{label}: {len(keys)} entries", bold=True)
            for cat, n in sorted(by_category(keys).items()):
                click.echo(f"  {cat} ×{n}")
    if fail_on_change and (d["changed"] or d["missing"]):
        raise SystemExit(3)


@snapshot.command("content-diff")
@click.option("--old", "old_path", default="output/quran-data-snapshot.tar.gz",
              show_default=True,
              help="Previous snapshot tarball to diff against (download from "
                   "the data-snapshot release if you re-packed already).")
@click.option("--out", "out_path", default="output/snapshot_content_diff.md",
              show_default=True)
@click.option("--max-lines", default=200, show_default=True,
              help="Per-entry diff cap in the report (truncation is marked).")
def snapshot_content_diff(old_path: str, out_path: str, max_lines: int):
    """What actually CHANGED inside the data: current .cache vs the old tarball.

    The release-refresh review tool: after `build --fresh`, run this to read
    the real text differences (upstream fixes, edits, removals) before
    re-pinning. Writes a markdown report; prints the category summary.
    """
    import difflib

    from .data.snapshot import (
        _cache_category, get_cache_dir, iter_tarball_entries,
        load_cache_value, render_value,
    )

    old = Path(old_path)
    if not old.exists():
        click.secho(
            f"No old tarball at {old} — download it first:\n"
            f"  gh release download data-snapshot -p quran-data-snapshot.tar.gz "
            f"--dir output", fg="red", err=True)
        raise SystemExit(1)

    cache_dir = get_cache_dir()
    local_keys = {f.stem for f in cache_dir.glob("*.json")}

    changed: dict[str, list[str]] = {}
    removed: list[str] = []
    seen_keys: set[str] = set()
    for key, old_value in iter_tarball_entries(old):
        seen_keys.add(key)
        if key not in local_keys:
            removed.append(key)
            continue
        new_value = load_cache_value(key, cache_dir)
        if new_value == old_value:
            continue
        diff = list(difflib.unified_diff(
            render_value(old_value), render_value(new_value),
            fromfile=f"{key} (old snapshot)", tofile=f"{key} (current cache)",
            lineterm="", n=2,
        ))
        changed[key] = diff
    added = sorted(local_keys - seen_keys)

    def cat_counts(keys) -> str:
        counts: dict[str, int] = {}
        for k in keys:
            c = _cache_category(k)
            counts[c] = counts.get(c, 0) + 1
        return ", ".join(f"{c} ×{n}" for c, n in sorted(counts.items()))

    lines = ["# Snapshot content diff", "",
             f"old: `{old}`  ·  current: `{cache_dir}`", "",
             f"- changed: {len(changed)} entries"
             + (f" ({cat_counts(changed)})" if changed else ""),
             f"- added (not in old snapshot): {len(added)}"
             + (f" ({cat_counts(added)})" if added else ""),
             f"- removed (gone locally): {len(removed)}"
             + (f" ({cat_counts(removed)})" if removed else ""), ""]
    for key in sorted(changed):
        diff = changed[key]
        lines += [f"## {key}", "", "```diff"]
        lines += diff[:max_lines]
        if len(diff) > max_lines:
            lines.append(f"… truncated: {len(diff) - max_lines} more diff lines")
        lines += ["```", ""]
    if added:
        lines += ["## Added entries", ""] + [f"- {k}" for k in added] + [""]
    if removed:
        lines += ["## Removed entries", ""] + [f"- {k}" for k in removed] + [""]

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if not (changed or added or removed):
        click.secho("No content differences — cache matches the old snapshot.",
                    fg="green")
        return
    click.secho(f"changed: {len(changed)}  added: {len(added)}  "
                f"removed: {len(removed)}", bold=True)
    if changed:
        click.echo(f"  changed by category: {cat_counts(changed)}")
    click.secho(f"Report: {out}", fg="green")


@snapshot.command("pack")
@click.option("--output", "out",
              default="output/quran-data-snapshot.tar.gz", show_default=True)
def snapshot_pack(out: str):
    """Tar .cache into the snapshot tarball (refuses on manifest mismatch)."""
    from .data.snapshot import compare, load_manifest, pack, scan_cache

    manifest = load_manifest()
    entries, corrupt = scan_cache()
    d = compare(entries, manifest)
    if d["changed"] or d["missing"] or corrupt:
        click.secho(
            "Cache does not match the committed manifest — run `snapshot "
            "verify` for details, and `snapshot make` if the change is "
            "intended. A packed snapshot must always match the pin.",
            fg="red", err=True,
        )
        raise SystemExit(1)
    dest = pack(Path(out))
    size_mb = dest.stat().st_size / 1024 / 1024
    click.secho(f"Packed {len(entries)} entries → {dest} ({size_mb:.0f} MB)",
                fg="green")


if __name__ == "__main__":
    main()
