"""A book's version, and whether a book has changed.

Every book says which build made it: on its title page, and in its package
file (the "generator" line). A new build writes a new version into every
book, changed or not, so the version alone told a reader nothing.

The rule since 2026-12: **a book keeps its version until it changes.** A
publish compares each newly built book with the one already published. A
book whose content is the same keeps the published file, byte for byte,
and so its version; only a book that changed goes out with the version of
the new build. A reader's device then sees an update exactly where there
is one, and can name both versions.

"The same content" is the book without the two things every build writes
anew: the version text (title page and package file) and the build's date
(package file). Everything else counts: the Quran text, the translation,
the notes, the styles, the fonts, the cover, the metadata.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path

PACKAGE = "OEBPS/package.opf"
TITLE_PAGE = "OEBPS/cover.xhtml"

_GENERATOR = re.compile(rb'(<meta name="generator" content="quran-ebook )([^"]*)(")')
_MODIFIED = re.compile(rb'(<meta property="dcterms:modified">)([^<]*)(<)')
_TITLE_VERSION = re.compile(rb'(<p class="cover-version"[^>]*>)([^<]*)(<)')


def _blank(match: re.Match) -> bytes:
    return match.group(1) + b"@" + match.group(3)


def version_of(epub_path: Path | str) -> str | None:
    """The version a book carries (its package file's generator line), or
    None for a file that is not a book of this project."""
    try:
        with zipfile.ZipFile(epub_path) as z:
            found = _GENERATOR.search(z.read(PACKAGE))
    except (KeyError, OSError, zipfile.BadZipFile):
        return None
    return found.group(2).decode("utf-8").strip() if found else None


def shown_version(version: str | None) -> str:
    """A version as a reader is shown it: without the part after "+" (the
    commit and the day of a build between releases)."""
    return (version or "").split("+", 1)[0]


def _files(epub_path: Path | str):
    """(name, data) of every file inside a book, in the order of the
    names, with the version text and the build's date blanked."""
    with zipfile.ZipFile(epub_path) as z:
        for name in sorted(z.namelist()):
            data = z.read(name)
            if name == PACKAGE:
                data, n_version = _GENERATOR.subn(_blank, data)
                data, n_date = _MODIFIED.subn(_blank, data)
                if n_version != 1 or n_date != 1:
                    raise ValueError(
                        f"{epub_path}: the package file has {n_version} generator lines and "
                        f"{n_date} dates (one of each is expected)")
            elif name == TITLE_PAGE:
                data, n_title = _TITLE_VERSION.subn(_blank, data)
                if n_title > 1:
                    raise ValueError(f"{epub_path}: the title page has {n_title} version lines")
            yield name, data


def content_digest(epub_path: Path | str) -> str:
    """A digest of a book's content: every file inside it, with the
    version text and the build's date blanked. Two builds of an unchanged
    book have the same digest, whatever their versions and dates."""
    h = hashlib.sha256()
    for name, data in _files(epub_path):
        h.update(name.encode("utf-8") + b"\x00" + str(len(data)).encode() + b"\x00")
        h.update(data)
    return h.hexdigest()


# The parts of a book, for saying WHERE two builds of it differ. Every file
# inside belongs to exactly one of the first ten; the last two are the
# chapters and the notes once more, as their words alone.
PARTS = ("package", "title-page", "cover", "contents", "stylesheet", "fonts",
         "chapters", "notes", "container", "other", "chapters-text", "notes-text")
PART_WORDS = {
    "package": "the package file (the metadata and the list of files)",
    "title-page": "the title page",
    "cover": "the cover picture",
    "contents": "the contents page",
    "stylesheet": "the stylesheet",
    "fonts": "the fonts",
    "chapters": "the chapters",
    "notes": "the notes",
    "container": "the container's own files",
    "other": "files of no known kind",
    "chapters-text": "the chapters' words",
    "notes-text": "the notes' words",
}
_TAG = re.compile(rb"<[^>]*>")
_SPACE = re.compile(rb"\s+")


def part_of(name: str) -> str:
    """The part of a book a file inside it belongs to."""
    if name == PACKAGE:
        return "package"
    if name == TITLE_PAGE:
        return "title-page"
    if name == "OEBPS/cover.png":
        return "cover"
    if name == "OEBPS/toc.xhtml":
        return "contents"
    if name.startswith("OEBPS/styles/"):
        return "stylesheet"
    if name.startswith("OEBPS/fonts/"):
        return "fonts"
    if name == "OEBPS/endnotes.xhtml":
        return "notes"
    if name.startswith("OEBPS/") and name.endswith(".xhtml") and "/" not in name[6:]:
        return "chapters"
    if name == "mimetype" or name.startswith("META-INF/"):
        return "container"
    return "other"


def _words(data: bytes) -> bytes:
    """A page's words alone: the tags taken out, every run of white space
    one space. The same for two pages that differ in markup only."""
    return _SPACE.sub(b" ", _TAG.sub(b"", data)).strip()


def parts_of(epub_path: Path | str) -> dict[str, str]:
    """{part: digest} of a book, the version text and the build's date
    blanked as in `content_digest`. A part the book has no file of is left
    out. Two builds of a book differ in exactly the parts whose digests
    differ; "chapters-text" and "notes-text" say whether the words did."""
    return digests_of(epub_path)[1]


def digests_of(epub_path: Path | str) -> tuple[str, dict[str, str]]:
    """`content_digest` and `parts_of` from one reading of the book."""
    whole = hashlib.sha256()
    hashers: dict[str, "hashlib._Hash"] = {}
    for name, data in _files(epub_path):
        head = name.encode("utf-8") + b"\x00" + str(len(data)).encode() + b"\x00"
        whole.update(head)
        whole.update(data)
        part = part_of(name)
        h = hashers.setdefault(part, hashlib.sha256())
        h.update(head)
        h.update(data)
        if part in ("chapters", "notes"):
            words = _words(data)
            t = hashers.setdefault(part + "-text", hashlib.sha256())
            t.update(name.encode("utf-8") + b"\x00" + str(len(words)).encode() + b"\x00")
            t.update(words)
    return whole.hexdigest(), {part: hashers[part].hexdigest() for part in PARTS if part in hashers}
