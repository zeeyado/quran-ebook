"""QuranEnc, the publishers' own site of many translations (quranenc.com).

A translation is served surah by surah, with its notes, and needs no sign-in:

    https://quranenc.com/api/v1/translation/sura/<edition>/<surah>
    -> {"result": [{"id", "sura", "aya", "arabic_text", "translation", "footnotes"}, ...]}

(every value a string; the editions and their versions:
https://quranenc.com/api/v1/translations/list). The cache keeps each
surah's answer as the site served it, so that the data snapshot is a record
of the source; it is read into a book's form on the way out. The version
and the day of last change of every edition the books hold are pinned in
data/sources.json (the place "quranenc", "editions"); the preflight, which
the weekly drift check runs, compares them with the site's list
(`version_against`).

What the site writes, and what a book gets:

* ``translation`` starts with the ayah's number and a full stop ("4. Ante
  Él ..."; one ayah of the Spanish edition has a comma there). The number is
  the site's, not the text's: it is taken off, and it must be the ayah's.
* A note mark is "[1]", "[2]" ... in the text. ``footnotes`` holds the
  ayah's notes as one block in which each note starts a line with its mark
  and a space ("[1] En el Día ..."); a line that starts otherwise goes on
  the note above it (a note of two paragraphs).
* Every mark must have its note and every note its mark, numbered 1 to n in
  order: anything else stops the reader. A book never gets an empty note,
  and a note never goes missing without a word.
* The text and the notes are plain text. An ayah with no words stops the
  reader, and so does a "<", ">" or "&" in a text or a note, which the
  loader would read as markup and cut or decode without a word (none is in
  the Spanish edition; an edition that has one needs a decision first).

The marks become the form in which Quran.com serves its notes
(``<sup foot_note=ID>N</sup>`` in the text, the note under ID), so that the
repairs, the notes page, the note popups and the checks take them as every
other source's. ID is surah * 1,000,000 + ayah * 1,000 + N: unique in a
book, the same for one ayah of the site under every Warsh ayah it covers,
and no number of Quran.com's notes (the mended notes of
data/footnote_patches.json are keyed by those).
"""

from __future__ import annotations

import re
import time

import httpx

from .cache import cache_get, cache_set
from .qul_api import _api_get

BASE_URL = "https://quranenc.com/api/v1"
LIST_URL = f"{BASE_URL}/translations/list"

_MARK = re.compile(r"\[(\d+)\]")
_HEAD = re.compile(r"^\[(\d+)\] ", re.M)
_MARKUP = re.compile(r"[<>&]")


class QuranEncFormError(ValueError):
    """An answer of the site is not in the form this reader knows."""


def cache_key(edition: str, surah: int) -> str:
    """The data cache's key of one surah's answer."""
    return f"quranenc_{edition}_ch{surah}"


def note_id(surah: int, ayah: int, number: int) -> int:
    """The book's id of note `number` of an ayah (see the module's head)."""
    if not 1 <= number <= 999:
        raise QuranEncFormError(f"{surah}:{ayah}: a note numbered {number}")
    return surah * 1_000_000 + ayah * 1_000 + number


def verses_of(answer, surah: int, total_verses: int | None = None) -> list[dict]:
    """One surah's answer as a book's loader takes a translation: a list of
    {"text": the ayah with its note marks, "foot_notes": {id: note}}, one per
    ayah in order. Raises QuranEncFormError where the answer is not in the
    form above."""
    rows = answer.get("result") if isinstance(answer, dict) else None
    if not isinstance(rows, list) or not rows:
        raise QuranEncFormError(f"surah {surah}: the answer holds no list of ayahs ('result')")
    if total_verses is not None and len(rows) != total_verses:
        raise QuranEncFormError(
            f"surah {surah}: the answer has {len(rows)} ayahs, the surah has {total_verses}")
    verses = []
    for ayah, row in enumerate(rows, 1):
        where = f"{surah}:{ayah}"
        if not isinstance(row, dict) or (str(row.get("sura")), str(row.get("aya"))) != (str(surah), str(ayah)):
            named = f"{row.get('sura')}:{row.get('aya')}" if isinstance(row, dict) else type(row).__name__
            raise QuranEncFormError(f"{where}: the answer's ayah number {ayah} of the surah names {named}")
        text, block = row.get("translation"), row.get("footnotes")
        if not isinstance(text, str) or not isinstance(block, (str, type(None))):
            raise QuranEncFormError(f"{where}: the text or the notes are not text")
        block = block or ""
        number = re.match(rf"{ayah}[.,](?: |$)", text)
        if number is None:
            raise QuranEncFormError(f"{where}: the text does not start with the ayah's number: {text[:40]!r}")
        body = text[number.end():]
        if not body.strip():
            raise QuranEncFormError(f"{where}: the ayah's text is empty")
        markup = _MARKUP.search(body) or _MARKUP.search(block)
        if markup:
            raise QuranEncFormError(
                f"{where}: the plain text holds {markup.group(0)!r}, which the loader reads as markup")
        marks = [int(n) for n in _MARK.findall(body)]
        if marks != list(range(1, len(marks) + 1)):
            raise QuranEncFormError(f"{where}: the note marks of the text are {marks}, not 1 to {len(marks)} in order")
        heads = list(_HEAD.finditer(block))
        if block[:heads[0].start() if heads else len(block)].strip():
            raise QuranEncFormError(f"{where}: the notes do not start with a mark ('[1] '): {block[:40]!r}")
        numbers = [int(h.group(1)) for h in heads]
        if numbers != marks:
            raise QuranEncFormError(
                f"{where}: the text has the note marks {marks} and the notes the marks {numbers}: "
                "a mark without its note, or a note without its mark")
        notes = {}
        for k, head in enumerate(heads):
            end = heads[k + 1].start() if k + 1 < len(heads) else len(block)
            note = block[head.end():end].strip()
            if not note:
                raise QuranEncFormError(f"{where}: note {numbers[k]} is empty")
            notes[str(note_id(surah, ayah, numbers[k]))] = note
        marked = _MARK.sub(
            lambda m: f"<sup foot_note={note_id(surah, ayah, int(m.group(1)))}>{int(m.group(1))}</sup>", body)
        verses.append({"text": marked, "foot_notes": notes})
    return verses


def _day(stamp) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(stamp)) if isinstance(stamp, int) else "?"


def version_against(listing, edition: str, held: dict | None) -> str | None:
    """None when the site's list of editions (the answer of LIST_URL) names
    `edition` with the version and the day of last change that the books
    hold (`held`: {"version", "last_update"} from data/sources.json); else
    what differs, in words."""
    rows = listing.get("translations") if isinstance(listing, dict) else None
    if not isinstance(rows, list):
        return "the site's list of editions holds no list ('translations')"
    now = next((r for r in rows if isinstance(r, dict) and r.get("key") == edition), None)
    if now is None:
        return f"the site's list of editions does not name {edition}"
    if not held:
        return f"no version of {edition} is pinned (data/sources.json, the place quranenc, editions)"
    if (str(now.get("version")), now.get("last_update")) != (str(held.get("version")), held.get("last_update")):
        return (f"the books hold version {held.get('version')} (last change {_day(held.get('last_update'))}), "
                f"the site has {now.get('version')} (last change {_day(now.get('last_update'))}): "
                "fetch it anew, check it and pin it")
    return None


def fetch_quranenc_translation(
    client: httpx.Client, chapter_number: int, edition: str, total_verses: int,
) -> tuple[list[dict], bool]:
    """One surah of a translation from the site, as a book's loader takes it:
    (verses, from_cache). An answer is kept in the cache only after it was
    read whole without a fault."""
    if not edition:
        raise QuranEncFormError(
            "a translation from QuranEnc needs its edition key (translation.edition, e.g. spanish_garcia)")
    key = cache_key(edition, chapter_number)
    cached = cache_get(key)
    if cached is not None:
        return verses_of(cached, chapter_number, total_verses), True
    answer = _api_get(client, f"{BASE_URL}/translation/sura/{edition}/{chapter_number}").json()
    verses = verses_of(answer, chapter_number, total_verses)
    cache_set(key, answer)
    return verses, False
