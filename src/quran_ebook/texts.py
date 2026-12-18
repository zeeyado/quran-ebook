"""The list of texts, and the gate every build passes.

Every text a book carries (a translation, a tafsir) and every package the
reader's plugin downloads has an entry in ``data/texts.json``:

* where it comes from,
* the exact state it was last checked in (a digest of the text as a book
  gets it, repairs applied),
* what the checks found then (``scripts/text_checks``),
* what is known to be wrong with it, and what was decided about each fault.

A build compares the texts it has just loaded with that list:

* a text that is not in the list was never checked;
* a text whose digest differs has changed since its check (its source
  changed, or a repair, or the loader): it is checked again before it ships;
* a text the list marks "out" does not ship;
* for a release, a known fault that nobody decided about stops the run.

The list holds decisions; this module never makes one. A fault is "open"
until a person writes one of four things:

* "repaired": a repair is in place and the check no longer finds it;
* "accepted": it ships as it is, for good, with the fault on record;
* "deferred": it ships as it is FOR NOW. The decision is put off, and the
  fault's "note" says why and what it waits for. A deferred fault without a
  note counts as open: putting off is a decision only when it is written
  down. Deferred faults stay on every list of work, and a release names them;
* or the text goes out.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

LIST_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "texts.json"

# What a build does with what it finds:
#   off      nothing
#   note     says it in one line and goes on (a build of single books)
#   set      stops on a text that is unlisted, changed or out (a build of
#            the release set; the default with `build --set`)
#   release  as "set", and stops on a known fault nobody decided about
MODES = ("off", "note", "set", "release")
_mode = "note"

FAULT_STATES = ("open", "accepted", "deferred", "repaired")

# How heavy a fault is for a reader (a fault's line: "severity"). Filed by
# reading the fault, so that the list can be worked through from the top:
#   wrong    what stands at an ayah is not that ayah's text: the text of
#            another ayah, a word that changes the meaning, a commentary
#            under the wrong ayah
#   missing  something that belongs there is not there: an ayah cut short,
#            an empty entry, notes that do not reach the reader
#   look     the right text is there, but damaged or cluttered: characters
#            no font draws, leftover labels, page marks, a group's text
#            under each of its ayahs
SEVERITIES = ("wrong", "missing", "look")
SEVERITY_WORDS = {
    "wrong": "what stands at an ayah is not that ayah's text",
    "missing": "something that belongs there is not there",
    "look": "the right text is there, damaged or cluttered",
    "unfiled": "nobody has filed these yet",
}


class TextGateError(Exception):
    """A text may not ship in this build. The message says which and why."""


def set_mode(mode: str) -> None:
    global _mode
    if mode not in MODES:
        raise ValueError(f"text gate: unknown mode '{mode}' (one of {', '.join(MODES)})")
    _mode = mode


def get_mode() -> str:
    return _mode


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------

def load_list(path: Path | None = None) -> dict:
    """The list's entries: {key: entry}. Empty when the file is not there."""
    try:
        data = json.loads((path or LIST_PATH).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return data.get("texts", {})


def read_file(path: Path | None = None) -> dict:
    """The whole file (its head and its entries), for a tool that writes it."""
    try:
        return json.loads((path or LIST_PATH).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"texts": {}}


# The order of an entry's lines in the file: who it is, the state that was
# checked, what the checks counted, then a person's lines.
_ENTRY_ORDER = ("kind", "name", "language", "digests", "digest", "checked", "found",
                "faults", "out", "note")


def write_file(data: dict, path: Path | None = None) -> None:
    """Write the list in one fixed form (entries by key, an entry's lines
    in one order), so that a change shows as itself in a diff."""
    entries = {}
    for key, entry in sorted(data.get("texts", {}).items()):
        entries[key] = {k: entry[k] for k in _ENTRY_ORDER if k in entry}
        entries[key].update({k: v for k, v in entry.items() if k not in _ENTRY_ORDER})
    out = {k: v for k, v in data.items() if k not in ("texts",)}
    out = {"_about": out.pop("_about", ""), **out, "texts": entries}
    (path or LIST_PATH).write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _is_deferred(fault: dict) -> bool:
    """Put off by a person, with the reason written down."""
    return fault.get("state") == "deferred" and bool(str(fault.get("note") or "").strip())


def open_faults(entry: dict) -> list[dict]:
    """The faults nobody decided about: "open", a state this module does
    not know, and "deferred" without a note."""
    return [f for f in entry.get("faults", [])
            if f.get("state", "open") not in ("accepted", "repaired") and not _is_deferred(f)]


def deferred_faults(entry: dict) -> list[dict]:
    """The faults a person put off, each with its note."""
    return [f for f in entry.get("faults", []) if _is_deferred(f)]


def severity_of(fault: dict) -> str:
    """A fault's severity as the list files it, or "unfiled"."""
    severity = fault.get("severity")
    return severity if severity in SEVERITIES else "unfiled"


def state_of(entry: dict) -> str:
    """One word for a table: out, unchecked, faults (some not repaired), ok."""
    if entry.get("out"):
        return "out"
    if not entry.get("checked"):
        return "unchecked"
    if any(f.get("state", "open") != "repaired" for f in entry.get("faults", [])):
        return "faults"
    return "ok"


# ---------------------------------------------------------------------------
# Keys and digests
# ---------------------------------------------------------------------------

def key_of_translation(source: str, resource_id, edition: str) -> str:
    if source in ("local", "fawazahmed0", "quranenc"):
        return f"{source}:{edition}"
    return f"{source}:{resource_id}"


def translation_key(translation) -> str:
    """The list's key of the text in a book's translation slot."""
    return key_of_translation(translation.source, translation.resource_id, translation.edition)


def tafsir_key(tafsir) -> str:
    """The list's key of the text in a book's tafsir slot (the popups)."""
    return f"tafsir:{tafsir.source}:{tafsir.resource_id}"


def package_key(name: str) -> str:
    return f"package:{name}"


def form_of(mushaf) -> str:
    """The numbering a text is laid on: the same edition is another run of
    text in a Warsh book (ayahs merged and split through the alignment)."""
    return "warsh" if str(mushaf.script).endswith("warsh") else "hafs"


def translation_digest(mushaf) -> str:
    """A digest of the translation as the book gets it: every ayah's text
    with its note marks, and every note."""
    h = hashlib.sha256()
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            h.update(f"{surah.number}:{ayah.ayah_number}\x1f".encode())
            h.update((ayah.translation or "").encode("utf-8"))
            for note in ayah.footnotes:
                h.update(f"\x1e{note.id}\x1f{note.number}\x1f".encode())
                h.update(note.text.encode("utf-8"))
            h.update(b"\n")
    return h.hexdigest()


def tafsir_digest(mushaf) -> str:
    """A digest of the tafsir as the book gets it: every ayah's passage,
    the ayahs it is given to, and its notes."""
    h = hashlib.sha256()
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            h.update(f"{surah.number}:{ayah.ayah_number}\x1f".encode())
            h.update(f"{ayah.tafsir_group_start or ''}-{ayah.tafsir_group_end or ''}\x1f".encode())
            h.update((ayah.tafsir or "").encode("utf-8"))
            for note in ayah.tafsir_footnotes:
                h.update(f"\x1e{note.id}\x1f{note.number}\x1f".encode())
                h.update(note.text.encode("utf-8"))
            h.update(b"\n")
    return h.hexdigest()


def package_digest(files: list[dict]) -> str:
    """A digest of a package by the files inside it ({name, sha256}, as the
    plugin's file list names them): the same whatever the zip's dates."""
    h = hashlib.sha256()
    for f in sorted(files, key=lambda f: f["name"]):
        h.update(f"{f['name']}\x1f{f['sha256']}\n".encode())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------

@dataclass
class Verdict:
    key: str
    form: str            # "hafs", "warsh", or "" for a package
    level: str           # ok | open | unlisted | changed | out
    message: str = ""

    @property
    def stops_a_set(self) -> bool:
        return self.level in ("unlisted", "changed", "out")


_HOW = "Check it and record it: scripts/text_checks/README.md."


def judge(key: str, form: str, digest: str, entries: dict) -> Verdict:
    """What the list says about a text in the state it has now."""
    entry = entries.get(key)
    if entry is None:
        return Verdict(key, form, "unlisted",
                       f"{key} is not in the list of texts (data/texts.json): nobody checked it. {_HOW}")
    name = entry.get("name") or key
    if entry.get("out"):
        out = entry["out"]
        return Verdict(key, form, "out",
                       f"{key} ({name}) is out since {out.get('since', '?')}: {out.get('why', 'no reason given')}")
    recorded = entry.get("digests", {}).get(form) if form else entry.get("digest")
    if recorded is None:
        what = f"in the form this book uses ({form})" if form else "as a package"
        return Verdict(key, form, "unlisted",
                       f"{key} ({name}) is in the list, but was never checked {what}. {_HOW}")
    if recorded != digest:
        return Verdict(key, form, "changed",
                       f"{key} ({name}) has changed since its check of {entry.get('checked', '?')}: "
                       f"its source, a repair or the loader. {_HOW}")
    waiting = open_faults(entry)
    if waiting:
        first = waiting[0]
        more = f" (and {len(waiting) - 1} more)" if len(waiting) > 1 else ""
        return Verdict(key, form, "open",
                       f"{key} ({name}): {len(waiting)} known fault(s) wait for a decision: "
                       f"{first.get('where', '')} {first.get('what', '')}{more}")
    return Verdict(key, form, "ok")


def observe(config, mushaf) -> list[tuple[str, str, str]]:
    """(key, form, digest) of every listed kind of text a loaded book has."""
    seen = []
    form = form_of(mushaf)
    if config.translation:
        seen.append((translation_key(config.translation), form, translation_digest(mushaf)))
    if config.tafsir:
        seen.append((tafsir_key(config.tafsir), form, tafsir_digest(mushaf)))
    return seen


def check_book(config, mushaf, echo=print) -> list[Verdict]:
    """The gate of one build: judge the book's texts, by the mode in force.

    Changes nothing in the book. Raises TextGateError where the mode says
    a text may not ship; in the mode "note" it says so in a line and goes on.
    """
    if _mode == "off":
        return []
    entries = load_list()
    verdicts = [judge(key, form, digest, entries) for key, form, digest in observe(config, mushaf)]
    stops = [v for v in verdicts
             if v.stops_a_set or (_mode == "release" and v.level == "open")]
    if not stops:
        return verdicts
    if _mode == "note":
        for v in stops:
            echo(f"  NOTE (texts): {v.message}")
        return verdicts
    raise TextGateError("; ".join(v.message for v in stops))


def check_package(name: str, files: list[dict], release: bool = False) -> Verdict:
    """The gate of the plugin's packages: one package, by the files inside."""
    v = judge(package_key(name), "", package_digest(files), load_list())
    if v.level == "open" and not release:
        return Verdict(v.key, "", "ok", v.message)
    return v


# ---------------------------------------------------------------------------
# For the tools around the gate: the texts of a set of books, loaded the way
# a book gets them
# ---------------------------------------------------------------------------

def texts_of_configs(configs) -> dict:
    """{(key, form): {"slot", "config", "books"}} for the translation and
    the tafsir of every given (loaded) config: each distinct text once per
    numbering."""
    wanted: dict = {}
    for config in configs:
        form = "warsh" if config.quran.script.endswith("warsh") else "hafs"
        for slot, part, key_of in (("translation", config.translation, translation_key),
                                   ("tafsir", config.tafsir, tafsir_key)):
            if not part:
                continue
            item = wanted.setdefault((key_of(part), form), {"slot": slot, "config": config, "books": 0})
            item["books"] += 1
    return wanted


def digest_of_text(slot: str, form: str, config) -> str:
    """Load one text through the builder's own loaders, as a book of this
    numbering gets it, and digest it. Prints nothing."""
    import contextlib
    import io

    from .data.alignment import attach_translations_via_alignment
    from .data.kfgqpc import load_quran_kfgqpc
    from .data.quran_api import load_quran
    from .epub.builder import _load_tafsir_into_mushaf, _load_tafsir_into_mushaf_warsh

    with contextlib.redirect_stdout(io.StringIO()):
        if slot == "translation":
            t = config.translation
            if form == "warsh":
                mushaf = load_quran_kfgqpc("warsh")
                attach_translations_via_alignment(
                    mushaf, t.resource_id, source=t.source, edition=t.edition)
            else:
                mushaf = load_quran(
                    "qpc_uthmani_hafs", translation_id=t.resource_id,
                    translation_source=t.source, translation_edition=t.edition)
            return translation_digest(mushaf)
        if form == "warsh":
            mushaf = load_quran_kfgqpc("warsh")
            _load_tafsir_into_mushaf_warsh(mushaf, config.tafsir)
        else:
            mushaf = load_quran("qpc_uthmani_hafs")
            _load_tafsir_into_mushaf(mushaf, config.tafsir)
        return tafsir_digest(mushaf)
