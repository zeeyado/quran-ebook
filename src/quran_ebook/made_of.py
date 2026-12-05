"""What a book is made of, and which books are expected to change.

The rule (2026-12): **a record tells beforehand which books change; a
build only checks it.**

* Every book has a list of what it is made of: each ingredient by name,
  with a fingerprint of the ingredient *as the book gets it* (a text with
  its repairs applied, a font file as the builder reads it). The list is
  taken from the very object a build makes the book from
  (``epub.builder.Gathered``), so it cannot name another state, and it can
  be taken without making the book.
* A publish keeps these lists with the books (``books-record.json``).
* Before a publish, the lists of the tree as it is now are set beside the
  published ones. A book whose list differs is EXPECTED to change, and the
  ingredient that differs is the reason. Nothing is built for that.
* The builder's own code and templates are no ingredient of single books:
  the record cannot know which books a change there reaches. Whoever makes
  such a change says it in one line (``data/book_changes.json``): which
  books, which part, what for.
* Then the books are built and compared with the published ones. A book
  that changed without being expected to, or was expected to and did not,
  stops the publish before anything goes out (``check``).

How it runs: a build keeps each book's list beside the book (the folder
``made-of/``). ``quran-ebook books expect`` prints the expectation against
what is published, with nothing built. The keep step of a publish
(scripts/keep_unchanged.py) takes the expectation, checks the built books
against it, stops on a disagreement, and writes the record that the publish
carries to the channel. A channel that was published before books had a
record has none: that one publish cannot be checked by it, and writes the
first record.

Ingredients of a book, by the first word of their name:

  quran            the Quran text of the book's script (ayah text, the
                   marks that are split from it, the basmala)
  pages            the printed mushaf's page of every ayah
  parts            the division into parts and ahzab
  names            the surahs' names and their meanings
  translation      the text in the translation place (the same digest as
                   the list of texts, data/texts.json)
  tafsir           the text in the tafsir place (likewise)
  words            the Quran text cut into words (word-by-word books)
  meanings         the meaning under each word
  transliteration  the transliteration under each word
  directions       the direction (left to right, right to left) of the
                   book's translation, tafsir and word meanings, as decided
                   from the text with the source's list of languages
  font             a font file the book carries
  cover-font       a font file only the cover picture is drawn with
  loader           what the loader notes about the data it gave (the
                   source's name, counts of words and of word meanings in
                   another language)
  config           the book's own config
  other            anything else in the loaded data that the lines above
                   do not name (a new field of the data model lands here
                   until it is given a name, so nothing is ever left out)
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path

from . import texts
from .book_version import PART_WORDS, PARTS
from .models import Ayah, Mushaf, Surah, Word

ROOT = Path(__file__).resolve().parent.parent.parent
NOTES_PATH = ROOT / "data" / "book_changes.json"
RECORD_NAME = "books-record.json"
SIDE_FOLDER = "made-of"
SCHEMA = 1

# ---------------------------------------------------------------------------
# Which field of the loaded data belongs to which ingredient
# ---------------------------------------------------------------------------

_KEY = "(key)"        # names the place; goes into every stream
_WALK = "(walk)"      # a list that is walked, not digested as one value

MUSHAF_FIELDS = {
    "surahs": _WALK,
    "script": "quran",
    "bismillah_text": "quran",
    "metadata": "loader",
}
SURAH_FIELDS = {
    "number": _KEY,
    "ayahs": _WALK,
    "name_arabic": "names",
    "name_transliteration": "names",
    "name_translation": "names",
    "revelation_type": "names",
    "ayah_count": "names",
    "basmala_is_first_ayah": "quran",
}
AYAH_FIELDS = {
    "surah_number": _KEY,
    "ayah_number": _KEY,
    "words": _WALK,
    "text": "quran",
    "ayah_marker": "quran",
    "sajdah": "quran",
    "page_number": "pages",
    "page_marker": "pages",
    "juz_number": "parts",
    "hizb_quarter": "parts",
    "hizb_marker": "parts",
    "hizb_marker_added": "parts",
    "translation": "translation",
    "footnotes": "translation",
    "tafsir": "tafsir",
    "tafsir_footnotes": "tafsir",
    "tafsir_group_start": "tafsir",
    "tafsir_group_end": "tafsir",
}
WORD_FIELDS = {
    "position": _KEY,
    "text": "words",
    "code_v2": "words",
    "char_type": "words",
    "page_number": "words",
    "line_number": "words",
    "translation": "meanings",
    "translation_lang": "meanings",
    "translation_dir": "meanings",
    "transliteration": "transliteration",
}
_TABLES = ((Mushaf, MUSHAF_FIELDS), (Surah, SURAH_FIELDS), (Ayah, AYAH_FIELDS), (Word, WORD_FIELDS))


def unnamed_fields() -> list[str]:
    """Fields of the data model that no ingredient names yet (they are
    digested as "other"), and names in the tables that the model no longer
    has. Both lists should be empty: a kept check reads this."""
    found = []
    for model, table in _TABLES:
        have = set(model.model_fields)
        found += [f"{model.__name__}.{name}: in no ingredient" for name in sorted(have - set(table))]
        found += [f"{model.__name__}.{name}: named here, not in the model" for name in sorted(set(table) - have)]
    return found


def _enc(value) -> bytes:
    """One value as bytes, each kind told apart."""
    if value is None:
        return b"\x00"
    if isinstance(value, str):
        return b"s" + value.encode("utf-8")
    if isinstance(value, bool):
        return b"T" if value else b"F"
    if isinstance(value, int):
        return b"i" + str(value).encode()
    if isinstance(value, list) and value and hasattr(value[0], "model_dump"):
        value = [item.model_dump(mode="json") for item in value]
    elif hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    return b"j" + json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {} or value is False


class _Streams:
    """One running digest per ingredient; a stream that only ever got
    empty values is no ingredient of the book."""

    def __init__(self):
        self._lines: dict[str, list[bytes]] = {}
        self._fed: set[str] = set()

    def feed(self, stream: str, place: str, field_name: str, value) -> None:
        self._lines.setdefault(stream, []).append(
            place.encode() + b"\x1f" + field_name.encode() + b"\x1f" + _enc(value) + b"\n")
        if not _empty(value):
            self._fed.add(stream)

    def digests(self) -> dict[str, str]:
        return {stream: hashlib.sha256(b"".join(lines)).hexdigest()
                for stream, lines in self._lines.items() if stream in self._fed}


def _walk(mushaf: Mushaf) -> dict[str, str]:
    """A digest per kind of data of the loaded book: every field of every
    surah, ayah and word goes into the stream its table names, and into
    "other" when no table names it."""
    s = _Streams()
    surah_fields = [(n, SURAH_FIELDS.get(n, "other")) for n in Surah.model_fields]
    ayah_fields = [(n, AYAH_FIELDS.get(n, "other")) for n in Ayah.model_fields]
    word_fields = [(n, WORD_FIELDS.get(n, "other")) for n in Word.model_fields]
    for name in Mushaf.model_fields:
        stream = MUSHAF_FIELDS.get(name, "other")
        if stream not in (_WALK, _KEY):
            s.feed(stream, "", name, getattr(mushaf, name))
    for surah in mushaf.surahs:
        place = str(surah.number)
        for name, stream in surah_fields:
            if stream not in (_WALK, _KEY):
                s.feed(stream, place, name, getattr(surah, name))
        for ayah in surah.ayahs:
            place = f"{surah.number}:{ayah.ayah_number}"
            for name, stream in ayah_fields:
                if stream not in (_WALK, _KEY):
                    s.feed(stream, place, name, getattr(ayah, name))
            for word in ayah.words:
                word_place = f"{place}:{word.position}"
                for name, stream in word_fields:
                    if stream not in (_WALK, _KEY):
                        s.feed(stream, word_place, name, getattr(word, name))
    return s.digests()


# ---------------------------------------------------------------------------
# The list of one book
# ---------------------------------------------------------------------------

def config_digest(config) -> str:
    """A digest of what a book's config sets: every value that is not the
    schema's default, but the folder the book is written to (no part of
    the book; the digest is the same wherever a book is written). A field
    the schema gains, or a default it changes, is a change to the builder
    and not to the configs: it gets its line."""
    values = config.model_dump(mode="json", exclude_defaults=True)
    output = values.get("output")
    if output is not None:
        output.pop("directory", None)
        if not output:
            del values["output"]
    return hashlib.sha256(
        json.dumps(values, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def of_book(config, gathered) -> dict[str, str]:
    """{ingredient name: digest} of one book, from what was gathered for it."""
    mushaf = gathered.mushaf
    text = f"{config.quran.source}:{config.quran.script}"
    form = texts.form_of(mushaf)
    streams = _walk(mushaf)
    made: dict[str, str] = {}

    for kind in ("quran", "pages", "parts", "words", "transliteration", "loader"):
        if kind in streams:
            made[f"{kind}:{text}"] = streams[kind]
    if "names" in streams:
        language = config.translation.language if config.translation else "-"
        made[f"names:{text}:{language}"] = streams["names"]
    if "meanings" in streams:
        language = config.layout.wbw_gloss_language or (
            config.translation.language if config.translation else "en")
        made[f"meanings:{text}:{language}"] = streams["meanings"]
    # the two listed kinds of text carry the digest of the list of texts,
    # so that the list and this record say the same about one text
    if config.translation:
        made[f"translation:{texts.translation_key(config.translation)}:{form}"] = \
            texts.translation_digest(mushaf)
    elif "translation" in streams:
        made[f"translation:(none configured):{form}"] = streams["translation"]
    if config.tafsir:
        made[f"{texts.tafsir_key(config.tafsir)}:{form}"] = texts.tafsir_digest(mushaf)
    elif "tafsir" in streams:
        made[f"tafsir:(none configured):{form}"] = streams["tafsir"]
    if "other" in streams:
        made[f"other:{text}"] = streams["other"]

    for role, data in gathered.fonts.items():
        digest = hashlib.sha256(data).hexdigest()
        name = f"font:{gathered.font_names[role]}"
        if made.get(name, digest) != digest:
            # one file name, two states (a role that takes the file with
            # the registry's declared changes, another that takes it raw)
            name = f"{name}:{role}"
        made[name] = digest
    if gathered.qcf_font_paths:
        h = hashlib.sha256()
        for page, path in sorted(gathered.qcf_font_paths.items()):
            h.update(f"{page}\x1f".encode() + hashlib.sha256(path.read_bytes()).digest())
        made[f"font:pages:{config.font.arabic}"] = h.hexdigest()
    for filename, data in sorted(gathered.cover_fonts.items()):
        made[f"cover-font:{filename}"] = hashlib.sha256(data).hexdigest()
    if gathered.directions:
        made["directions"] = hashlib.sha256(json.dumps(
            gathered.directions, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    made["config"] = config_digest(config)
    return dict(sorted(made.items()))


def of_config(config) -> dict[str, str]:
    """The list of one book without making the book: its data is loaded
    and its fonts are read, exactly as a build does, and nothing more."""
    import contextlib
    import io

    from .epub.builder import gather_book

    # what a build prints while it loads (both streams) is not wanted here;
    # a fault comes out as its exception
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        gathered = gather_book(config)
    return of_book(config, gathered)


def write_beside(book_path: Path, made: dict[str, str]) -> Path:
    """Keep a built book's list in the folder made-of/ beside it."""
    folder = Path(book_path).parent / SIDE_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    side = folder / f"{Path(book_path).name}.json"
    side.write_text(json.dumps({"book": Path(book_path).name, "made_of": made},
                               ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return side


def read_beside(book_path: Path) -> dict[str, str] | None:
    """The list a build kept beside this book, or None."""
    side = Path(book_path).parent / SIDE_FOLDER / f"{Path(book_path).name}.json"
    try:
        data = json.loads(side.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    return data.get("made_of") if data.get("book") == Path(book_path).name else None


def _language(code: str) -> str:
    """A language's English name for its code (the code itself when unknown)."""
    from .config.registry import ENGLISH_LANGUAGE_NAMES

    return ENGLISH_LANGUAGE_NAMES.get(code, code)


def describe(name: str) -> str:
    """An ingredient's name in plain words, with its key (for our own
    reading; a release's text names it by `in_short`)."""
    kind, _, rest = name.partition(":")
    if kind in ("translation", "tafsir"):
        key, _, form = rest.rpartition(":")
        list_key = key if kind == "translation" else f"tafsir:{key}"
        entry = texts.load_list().get(list_key, {})
        who = entry.get("name") or key
        language = f"{_language(entry['language'])}, " if entry.get("language") else ""
        numbering = "Warsh numbering" if form == "warsh" else "Hafs numbering"
        return f"the {kind} {language}{who} ({list_key}, {numbering})"
    words = {
        "quran": "the Quran text",
        "pages": "the printed mushaf's page numbers",
        "parts": "the division into parts and ahzab",
        "names": "the surahs' names",
        "words": "the Quran text cut into words",
        "meanings": "the word meanings",
        "transliteration": "the words' transliteration",
        "font": "the font file",
        "cover-font": "the cover picture's font file",
        "loader": "the loader's own notes on the data of",
        "other": "other loaded data",
    }
    if kind == "config":
        return "the book's own config"
    if kind == "directions":
        return "the direction of the book's second texts"
    return f"{words.get(kind, kind)} {rest}".strip()


# ---------------------------------------------------------------------------
# The builder itself, and the lines that say what a change to it does
# ---------------------------------------------------------------------------

_BUILDER_FOLDERS = ("src/quran_ebook",)
_BUILDER_FILES = ("requirements.lock", "pyproject.toml")
_NOT_BUILDER = ("__pycache__", "/assets/fonts/")


def builder_files(root: Path | None = None) -> dict[str, str]:
    """{path: digest} of the builder's own code, templates and pinned
    packages. Font files are ingredients of the books that carry them and
    are not listed here."""
    root = root or ROOT
    found = {}
    for folder in _BUILDER_FOLDERS:
        for path in sorted((root / folder).rglob("*")):
            rel = path.relative_to(root).as_posix()
            if path.is_file() and not any(part in rel for part in _NOT_BUILDER) \
                    and not rel.endswith(".pyc") \
                    and not any(piece.startswith(".") for piece in rel.split("/")):
                found[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    for name in _BUILDER_FILES:
        path = root / name
        if path.is_file():
            found[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


class NotesError(ValueError):
    """The file of lines is not in the form this module reads."""


def load_notes(path: Path | None = None) -> list[dict]:
    """The lines that say what a change to the builder does to the books.

    Each: "id" (its own, never reused), "date", "books" ("all", or a list
    of patterns over the books' file names without ".epub"), "line" (what
    a reader of the release notes is told), and optionally one of:

      "parts"   the parts of a book the change reaches; the book may then
                change nowhere else (a part named with "-text" also means
                the part itself: the words cannot change without the page)
      "same"    patterns over ingredient names: these ingredients changed,
                and the books stay the same; "line" then says why
      "undoes"  ids of earlier lines that this one takes back. Where the
                lines it takes back were never published, they and this
                line expect nothing. Where some were published, this line
                stands for THEIR books (among the ones its own "books"
                names): those change back, in the parts this line names,
                or else in the parts those lines named. A line that takes
                another back cannot be taken back itself: the change it
                took away comes again as a line of its own
    """
    try:
        data = json.loads((path or NOTES_PATH).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError as e:
        raise NotesError(f"the file of lines is not JSON: {e}") from None
    notes = data.get("notes", []) if isinstance(data, dict) else None
    if not isinstance(notes, list) or not all(isinstance(note, dict) for note in notes):
        raise NotesError('the file of lines holds no list "notes" of lines')
    seen = set()
    for note in notes:
        ident = note.get("id")
        if not ident or not isinstance(ident, str) or ident in seen:
            raise NotesError(f"a line without an id of its own: {ident!r}")
        seen.add(ident)
        if not str(note.get("line") or "").strip():
            raise NotesError(f"{ident}: no line (what does the change do?)")
        books = note.get("books")
        if books != "all" and not (isinstance(books, list) and books
                                   and all(isinstance(b, str) for b in books)):
            raise NotesError(f'{ident}: "books" is "all" or a list of patterns')
        for key in ("parts", "same", "undoes"):
            value = note.get(key)
            if value is not None and not (isinstance(value, list) and value
                                          and all(isinstance(v, str) for v in value)):
                raise NotesError(f'{ident}: "{key}" is a list of names, not {value!r}')
        for part in note.get("parts", []):
            if part not in PARTS:
                raise NotesError(f"{ident}: unknown part '{part}' (one of {', '.join(PARTS)})")
        if sum(key in note for key in ("parts", "same", "undoes")) > 1 and "same" in note:
            raise NotesError(f'{ident}: a line with "same" has neither "parts" nor "undoes"')
    by_id = {note["id"]: note for note in notes}
    for note in notes:
        for other in note.get("undoes", []):
            if other not in seen or other == note["id"]:
                raise NotesError(f'{note["id"]}: "undoes" names no other line of the file: {other}')
            if "undoes" in by_id[other]:
                raise NotesError(f'{note["id"]}: "undoes" names {other}, which itself takes a line back. '
                                 "Write the change that comes again as a line of its own")
            if "same" in by_id[other]:
                raise NotesError(f'{note["id"]}: "undoes" names {other}, a line with "same" (it changed no book)')
    return notes


def books_of_note(note: dict, books) -> list[str]:
    """The books (file names) a line names, among the given ones."""
    if note["books"] == "all":
        return sorted(books)
    return sorted(b for b in books
                  if any(fnmatch.fnmatchcase(b.removesuffix(".epub"), pattern)
                         for pattern in note["books"]))


# ---------------------------------------------------------------------------
# The record of a set of books, and what it expects of the next publish
# ---------------------------------------------------------------------------

def record(books: dict[str, dict], root: Path | None = None,
           notes: list[dict] | None = None) -> dict:
    """The record of a set of books: {file name: {"made_of": ..., and
    whatever else is known of the built file}}, the builder's files, and
    the ids of the lines that were in the tree. Nothing in it names the
    commit or the day: two publishes of the same books by the same builder
    write the same file, so a publish that changes nothing is seen as that."""
    if notes is None:
        notes = load_notes()
    return {
        "schema": SCHEMA,
        "about": "What each book is made of (an ingredient's name and its fingerprint as the "
                 "book gets it), the builder's own files, and the lines about changes to the "
                 "builder that these books already carry. The next publish compares with this.",
        "books": dict(sorted(books.items())),
        "builder": builder_files(root),
        "notes": sorted(note["id"] for note in notes),
    }


def record_fault(record) -> str | None:
    """Why something that was read as a record cannot be used, or None.
    (An OLDER form is no fault: see `record_is_older`.)"""
    if not isinstance(record, dict) or not isinstance(record.get("books"), dict):
        return "it is not a record of books"
    if record.get("schema") != SCHEMA:
        return f"it is of another form (schema {record.get('schema')!r}; this builder reads {SCHEMA})"
    return None


def record_is_older(record) -> bool:
    """A record of an older form than this builder writes. Whoever raises
    SCHEMA keeps this true for the forms before it: a publish then treats
    the channel as one without a record, once, and writes the new form.
    (Without that, the first publish after a change of form could never
    pass: the channel would carry a record nobody can read.)"""
    return (isinstance(record, dict) and isinstance(record.get("books"), dict)
            and isinstance(record.get("schema"), int) and record["schema"] < SCHEMA)


def expect(then: dict, now: dict, notes: list[dict] | None = None) -> dict:
    """What the record expects of a publish, before anything is built.

    ``then`` is the record the channel carries, ``now`` the record of the
    tree as it is. Returns:

      "change"   {book: [reason, ...]} for every book expected to change
      "new"      books the channel does not have
      "gone"     books of the channel that are not in this set
      "builder"  the builder's files that differ (path: changed/added/removed)
      "lines"    the new lines, each with the books it names among these,
                 and "undone" for a line that another new line takes back
      "unsaid"   True when the builder's files differ and no new line says
                 what that does to the books: no book is then expected to
                 change BECAUSE OF THE BUILDER (a book whose ingredients
                 differ still is)

    A reason is {"why": "ingredient", "name", "how"} or {"why": "line",
    "id", "line", "parts"}.
    """
    if notes is None:
        notes = load_notes()
    then_books = then.get("books", {})
    now_books = now.get("books", {})
    change: dict[str, list[dict]] = {}

    carried = set(then.get("notes", []))
    new_notes = [n for n in notes if n["id"] not in carried]
    new_ids = {n["id"] for n in new_notes}
    # A new line that takes back lines which are new as well: none of them
    # was ever published, so they expect nothing; and the line that takes
    # them back expects nothing either, unless it also takes back a line
    # the published books do carry.
    undone = set()
    for note in new_notes:
        back = note.get("undoes", [])
        never_out = [i for i in back if i in new_ids]
        undone.update(never_out)
        if back and len(never_out) == len(back):
            undone.add(note["id"])
    active = [n for n in new_notes if n["id"] not in undone]
    same_notes = [n for n in active if "same" in n]
    by_id = {n["id"]: n for n in notes}

    def reach(note: dict, books) -> tuple[list[str], list[str]]:
        """The books (among the given) and the parts a line stands for. A
        line that takes back published lines stands for THEIR books, among
        the ones its own patterns name, and for their parts when it names
        none itself."""
        named = books_of_note(note, books)
        parts = note.get("parts", [])
        back = [by_id[i] for i in note.get("undoes", []) if i in carried and i in by_id]
        if back:
            theirs = {b for line in back for b in books_of_note(line, books)}
            named = [b for b in named if b in theirs]
            if not parts and all(line.get("parts") for line in back):
                parts = sorted({p for line in back for p in line["parts"]})
        return named, parts

    lines = []
    for note in new_notes:
        named, parts = reach(note, now_books)
        lines.append({"id": note["id"], "line": note["line"], "books": named,
                      "parts": parts, "same": note.get("same"),
                      "undoes": note.get("undoes"), "undone": note["id"] in undone})

    for book, entry in now_books.items():
        before = then_books.get(book)
        if before is None:
            continue
        reasons = []
        old, new = before.get("made_of", {}), entry.get("made_of", {})
        for name in sorted(set(old) | set(new)):
            if old.get(name) == new.get(name):
                continue
            how = "changed" if name in old and name in new else ("added" if name in new else "removed")
            excused = next((n["id"] for n in same_notes
                            if book in books_of_note(n, [book])
                            and any(fnmatch.fnmatchcase(name, p) for p in n["same"])), None)
            if excused is None:
                reasons.append({"why": "ingredient", "name": name, "how": how})
        for note in active:
            if "same" in note:
                continue
            named, parts = reach(note, [book])
            if named:
                reasons.append({"why": "line", "id": note["id"], "line": note["line"], "parts": parts})
        if reasons:
            change[book] = reasons

    old_builder, new_builder = then.get("builder", {}), now.get("builder", {})
    builder = {}
    for path in sorted(set(old_builder) | set(new_builder)):
        if old_builder.get(path) != new_builder.get(path):
            builder[path] = ("changed" if path in old_builder and path in new_builder
                             else "added" if path in new_builder else "removed")
    return {
        "change": dict(sorted(change.items())),
        "new": sorted(set(now_books) - set(then_books)),
        "gone": sorted(set(then_books) - set(now_books)),
        "builder": builder,
        "lines": lines,
        "unsaid": bool(builder) and not any("same" not in n for n in active),
    }


def by_reason(expected: dict, short: bool = False) -> list[tuple[str, list[str]]]:
    """The expected changes grouped for a reader: (reason in plain words,
    the books), the reason with the most books first. ``short``: as a
    release's text says it (a line as it is written; a text once, whatever
    the numbering it is laid on)."""
    groups: dict[str, list[str]] = {}
    for book, reasons in expected["change"].items():
        for reason in reasons:
            if reason["why"] == "line":
                words = reason["line"] if short else f"line {reason['id']}: {reason['line']}"
            elif short:
                words = f"{in_short(reason['name'])} {reason['how']}"
            else:
                words = f"{describe(reason['name'])} {reason['how']}"
            if book not in groups.setdefault(words, []):
                groups[words].append(book)
    return sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))


def in_short(name: str) -> str:
    """An ingredient as a release's text names it: no key, no numbering."""
    from .config.registry import ENGLISH_LANGUAGE_NAMES

    def language(code: str) -> str:
        return ENGLISH_LANGUAGE_NAMES.get(code, code)

    def whose(rest: str) -> str:
        return ("the Warsh books" if "warsh" in rest else
                "the IndoPak books" if "indopak" in rest else "the Hafs books")

    kind, _, rest = name.partition(":")
    if kind in ("translation", "tafsir"):
        key = rest.rpartition(":")[0]
        entry = texts.load_list().get(key if kind == "translation" else f"tafsir:{key}", {})
        who = entry.get("name") or key
        return f"the {kind} {language(entry['language'])}, {who}" if entry.get("language") else f"the {kind} {who}"
    if kind in ("quran", "pages", "parts", "words", "transliteration"):
        what = {"quran": "the Quran text", "pages": "the printed mushaf's page numbers",
                "parts": "the division into parts and ahzab", "words": "the Quran text cut into words",
                "transliteration": "the words' transliteration"}[kind]
        return f"{what} of {whose(rest)}"
    if kind == "names":
        code = rest.rpartition(":")[2]
        return f"the surahs' names of {whose(rest)}" + ("" if code == "-" else f" ({language(code)})")
    if kind == "meanings":
        return f"the word meanings ({language(rest.rpartition(':')[2])})"
    if kind == "font":
        return f"the font file {rest.partition(':')[0]}"
    if kind == "cover-font":
        return f"the cover picture's font file {rest}"
    if kind == "config":
        return "the book's own settings"
    if kind == "directions":
        return "the direction of the book's second texts"
    return "other data of the book"


def for_readers(expected: dict | None, total: int, changed: int, new: int) -> list[str]:
    """What a publish changed, as the lines of a release's text: how many
    books changed, each reason with its number of books, and that the other
    books are the very files that were published before. ``total`` counts
    every book of the publish, the new ones too."""
    kept = total - changed - new
    lines = ["### What changed in the books", ""]
    if not changed and not new:
        lines.append(f"No book changed: all {total} are the same files as were published before, "
                     "and keep their version.")
        return lines
    said = []
    if changed:
        said.append(f"{changed} of {total} books changed")
    if new:
        said.append(f"{new} of {total} books are new" if not changed else f"{new} are new")
    lines.append(", ".join(said) + (f". The other {kept} are the same files as were published "
                                    "before, and keep their version." if kept else "."))
    if expected and expected["change"]:
        lines.append("")
        for words, books in by_reason(expected, short=True):
            lines.append(f"- {len(books)} book(s): {words}")
    return lines


# The parts of a book that a change of an ingredient is known to reach.
# Only for the kinds where a trial has shown it (one ingredient changed,
# every book built, the parts that differ read off), with what follows from
# the builder's code beside it (a translation that gains its first note
# gives the book a notes page, an entry on the contents page and a line in
# the package file); every other kind may reach any part. A book that
# changes in a part none of its reasons is known to reach either changed
# for another cause as well, which has no line, or shows that a kind
# reaches further than this table knows: then a line that names the books
# and the parts says so.
MAY_REACH = {
    "translation": ("chapters", "chapters-text", "notes", "notes-text", "contents", "package"),
    "quran": ("chapters", "chapters-text", "contents", "notes", "notes-text"),
    "pages": ("chapters", "chapters-text", "contents"),
    "names": ("chapters", "chapters-text", "contents", "notes", "notes-text", "package"),
    "meanings": ("chapters", "chapters-text", "stylesheet", "package"),
    "font": ("fonts", "cover"),
    "cover-font": ("cover",),
}


def _may_reach(reasons: list[dict]) -> set[str] | None:
    """The parts a book with these reasons may change in; None = any."""
    allowed: set[str] = set()
    for reason in reasons:
        if reason["why"] == "line":
            parts = reason["parts"] or None
        else:
            parts = MAY_REACH.get(reason["name"].partition(":")[0])
        if parts is None:
            return None
        allowed.update(parts)
        # the words of a page cannot change without the page
        allowed.update(part[:-len("-text")] for part in parts if part.endswith("-text"))
    return allowed


def check(expected: dict, then: dict, built: dict[str, dict],
          ignore_parts: tuple[str, ...] = ()) -> dict:
    """Set what was built beside what was expected (the second half of the
    rule). ``built`` is {book: {"content": digest, "parts": {...}}} of the
    newly built books; ``then`` the channel's record.

    ``ignore_parts``: parts left out of the comparison (the cover picture
    of books from before 2026-12: the build machine's own libraries drew
    it, another on each kind of machine; since then the builder draws it
    itself, the same everywhere). A book then counts as changed when a part
    outside those differs, and its content digest is not asked.

    Returns "ok", three lists that must be empty for it:

      "unexpected"   books that changed and were not expected to, each
                     with the parts that differ
      "unchanged"    books that were expected to change and did not, each
                     with its reasons
      "further"      books that changed in a part that none of their
                     reasons is known to reach (a line's "parts";
                     `MAY_REACH`)

    and two lists of what could not be judged:

      "unknown"      books the record has no content digest for
      "no_parts"     changed books whose parts could not be compared (the
                     record names none for them)
    """
    then_books = then.get("books", {})
    unexpected, unchanged, further, unknown, no_parts = [], [], [], [], []
    for book, now in sorted(built.items()):
        before = then_books.get(book)
        if before is None:
            continue
        if not before.get("content"):
            unknown.append(book)
            continue
        reasons = expected["change"].get(book, [])
        old_parts, new_parts = before.get("parts") or {}, now.get("parts") or {}
        differ = [p for p in PARTS if old_parts.get(p) != new_parts.get(p)
                  and p not in ignore_parts] if old_parts else []
        if ignore_parts:
            if not old_parts:
                unknown.append(book)
                continue
            changed = bool(differ)
        else:
            changed = before["content"] != now["content"]
        if changed and not reasons:
            unexpected.append({"book": book, "parts": differ})
        elif not changed and reasons:
            unchanged.append({"book": book, "reasons": reasons})
        elif changed:
            allowed = _may_reach(reasons)
            if allowed is not None and not old_parts:
                no_parts.append(book)
            elif allowed is not None:
                beyond = [p for p in differ if p not in allowed]
                if beyond:
                    further.append({"book": book, "parts": beyond, "allowed": sorted(allowed)})
    return {"ok": not (unexpected or unchanged or further),
            "unexpected": unexpected, "unchanged": unchanged, "further": further,
            "unknown": unknown, "no_parts": no_parts}


# ---------------------------------------------------------------------------
# For the commands and the publish step: records from the tree, from a
# build, from a channel; and the answers in a reader's words
# ---------------------------------------------------------------------------

def _offline() -> None:
    from .data.cache import set_stale_policy

    set_stale_policy("offline")


def _list_of_path(config_path: str) -> tuple[str, dict[str, str]]:
    from .config.schema import load_config

    config = load_config(config_path)
    return f"{config.output_filename}.epub", of_config(config)


def lists_of_configs(config_paths, jobs: int = 1) -> dict[str, dict]:
    """{book file name: {"made_of": ...}} for these configs, without making
    a book: only the data is loaded and the fonts are read. Offline (a
    text that is not in the cache is an error, as in a build of the set)."""
    paths = [str(p) for p in config_paths]
    if jobs > 1 and len(paths) > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=jobs, initializer=_offline,
                                 mp_context=multiprocessing.get_context("spawn")) as pool:
            pairs = list(pool.map(_list_of_path, paths, chunksize=4))
    else:
        _offline()
        pairs = [_list_of_path(path) for path in paths]
    return {name: {"made_of": made} for name, made in pairs}


def of_built(directory: Path | str) -> tuple[dict[str, dict], list[str]]:
    """What is known of the built books in a folder: for each its list (as
    the build kept it beside the book), the digest of its content, its
    parts and the version it carries. Also the books without a list."""
    from .book_version import content_digest, parts_of, version_of

    books, without = {}, []
    for path in sorted(Path(directory).glob("*.epub")):
        made = read_beside(path)
        if made is None:
            without.append(path.name)
            continue
        books[path.name] = {"made_of": made, "content": content_digest(path),
                            "parts": parts_of(path), "version": version_of(path)}
    return books, without


def record_address(where: str) -> str:
    """Where a record is read from: "test" (the test channel), "release"
    (the latest release), or an address or a file as given."""
    from .epub.builder import PROJECT_URL

    if where == "test":
        return f"{PROJECT_URL}/releases/download/test-build/{RECORD_NAME}"
    if where == "release":
        return f"{PROJECT_URL}/releases/latest/download/{RECORD_NAME}"
    return where


def read_record(where: str, timeout: int = 60) -> dict | None:
    """The record at a place (see `record_address`), or None when the
    place has none (a channel from before books had a record)."""
    import urllib.error
    import urllib.request

    address = record_address(where)
    if not address.startswith(("http://", "https://")):
        path = Path(address)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    try:
        with urllib.request.urlopen(address, timeout=timeout) as answer:
            return json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def parts_in_words(parts) -> str:
    """Parts of a book as a reader is told them."""
    parts = list(parts)
    said = []
    for part in parts:
        if part.endswith("-text"):
            continue
        words = PART_WORDS.get(part, part)
        if part in ("chapters", "notes"):
            words += (" (the words too)" if f"{part}-text" in parts
                      else " (the markup only: the words are the same)")
        said.append(words)
    return ", ".join(said) or "no part that is told apart"


def say_expected(expected: dict, then: dict, now: dict) -> list[str]:
    """The expectation in plain lines."""
    lines = []
    lines.append("- compared with the record of the published books")
    total = len(now.get("books", {}))
    count = len(expected["change"])
    lines.append(f"- expected to change: {count} of {total} books" if count
                 else f"- expected to change: none of {total} books")
    for words, books in by_reason(expected):
        lines.append(f"  - {len(books)} book(s): {words}")
    for line in expected["lines"]:
        if line["undone"] and line["undoes"]:
            lines.append(f"  - line {line['id']}: takes back only lines that were never published "
                         f"({', '.join(line['undoes'])}); it expects nothing")
        elif line["undone"]:
            lines.append(f"  - line {line['id']}: taken back by another new line before it was "
                         "ever published; it expects nothing")
        elif line["same"]:
            lines.append(f"  - line {line['id']}: says that {', '.join(line['same'])} changed and "
                         f"the books stay the same ({len(line['books'])} book(s) named)")
        elif not line["books"]:
            lines.append(f"  - line {line['id']}: names none of these books")
    if expected["new"]:
        lines.append(f"- new (not published yet): {len(expected['new'])}")
    builder = expected["builder"]
    if builder:
        names = ", ".join(sorted(builder)[:5]) + (f" and {len(builder) - 5} more" if len(builder) > 5 else "")
        if expected["unsaid"]:
            lines.append(f"- the builder's own files: {len(builder)} differ from the published state "
                         f"({names}). No new line says what that does to the books, so no book is "
                         "expected to change because of the builder")
        else:
            lines.append(f"- the builder's own files: {len(builder)} differ from the published state "
                         f"({names}); the new lines say what that does to the books")
    return lines


def say_verdict(verdict: dict) -> list[str]:
    """The three lists of `check` that stop a publish, in plain lines;
    empty when all is as expected."""
    lines = []
    if verdict["unexpected"]:
        lines.append(f"- {len(verdict['unexpected'])} book(s) changed and nothing in the record says why:")
        for item in verdict["unexpected"][:30]:
            where = f": differs in {parts_in_words(item['parts'])}" if item["parts"] else ""
            lines.append(f"  - {item['book']}{where}")
        if len(verdict["unexpected"]) > 30:
            lines.append(f"  - and {len(verdict['unexpected']) - 30} more")
        lines.append("  - what to do: find the cause. A change that is meant gets its line in "
                     "data/book_changes.json (which books, which parts, what for); then run again")
    if verdict["unchanged"]:
        lines.append(f"- {len(verdict['unchanged'])} book(s) were expected to change and came out the same:")
        for item in verdict["unchanged"][:30]:
            why = "; ".join(sorted({describe(r["name"]) + " " + r["how"] if r["why"] == "ingredient"
                                    else "line " + r["id"] for r in item["reasons"]}))
            lines.append(f"  - {item['book']}: expected because {why}")
        if len(verdict["unchanged"]) > 30:
            lines.append(f"  - and {len(verdict['unchanged']) - 30} more")
        lines.append("  - what to do: find out why the change does not reach the book. Where that is "
                     'right, a line in data/book_changes.json says so ("same" for an ingredient, '
                     '"undoes" for a line that was taken back); then run again')
    if verdict["further"]:
        lines.append(f"- {len(verdict['further'])} book(s) changed in a part that none of their "
                     "reasons is known to reach:")
        for item in verdict["further"][:30]:
            lines.append(f"  - {item['book']}: also {parts_in_words(item['parts'])} "
                         f"(its reasons are known to reach: {', '.join(item['allowed'])})")
        if len(verdict["further"]) > 30:
            lines.append(f"  - and {len(verdict['further']) - 30} more")
        lines.append("  - what to do: look at what changed there. Either something else changed these "
                     "books as well (find it; a change that is meant gets its line), or the change "
                     "that is known reaches further than this builder knows: then a line that names "
                     "these books and the parts says so")
    return lines


def say_gaps(verdict: dict) -> list[str]:
    """What `check` could not judge, in plain lines (said in every case)."""
    lines = []
    if verdict["unknown"]:
        lines.append(f"- {len(verdict['unknown'])} book(s) could not be compared: the published "
                     "record has no digest for them")
    if verdict["no_parts"]:
        lines.append(f"- {len(verdict['no_parts'])} changed book(s): the published record names no "
                     "parts for them, so which parts changed could not be checked")
    return lines
