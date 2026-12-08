"""Intake check for tafsir and commentary texts: the shared part.

Read only. Loads every tafsir text three ways and runs eight mechanical
checks (F1 to F8) on it:

  S1  the books: through the builder's own loading code (fetch_qul_tafsir,
      _load_tafsir_into_mushaf, _load_tafsir_into_mushaf_warsh,
      _collect_tafsir_notes, load_quran, attach_translations_via_alignment),
      offline, with the repair of 5a301c2 applied;
  S2  the plugin's packages: the StarDict files inside the staged zips in
      output/test_components/ (read in memory, nothing unpacked);
  S3  second witnesses: two copies of one work, side by side.

No network: the cache policy is "offline" (a missing entry stops the run),
and every socket call in this process is refused.
"""

from __future__ import annotations

import collections
import copy
import glob
import html
import importlib.util
import json
import os
import re
import socket
import struct
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

def _repo_root() -> Path:
    """The repository this file lives in (found by walking up)."""
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "release_set.txt").is_file() and (p / "src" / "quran_ebook").is_dir():
            return p
    raise SystemExit("repository root not found above " + str(here))


REPO = _repo_root()

# The package of THIS tree comes first, also when a script runs isolated (-I) or in a copy
# of the repository beside an installed one: a check must read the loaders and the repair
# file of the tree it stands in, not those of the installed package.
import sys  # noqa: E402

if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))


# ---------------------------------------------------------------------------
# No network, in any form
# ---------------------------------------------------------------------------

def _refuse(*_a, **_k):
    raise RuntimeError("network refused: this audit reads only local files")


def block_network() -> None:
    socket.socket.connect = _refuse            # type: ignore[assignment]
    socket.socket.connect_ex = _refuse         # type: ignore[assignment]
    socket.create_connection = _refuse         # type: ignore[assignment]
    socket.getaddrinfo = _refuse               # type: ignore[assignment]
    from quran_ebook.data import cache
    cache.set_stale_policy("offline")


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_BLOCK_END = re.compile(r"(?i)</\s*(?:p|div|h[1-6]|li|blockquote|tr)\s*>|<\s*br\s*/?\s*>")
_WS = re.compile(r"\s+")


def norm_ws(t: str) -> str:
    return _WS.sub(" ", t).strip()


def plain_from_book_note(note_text: str) -> str:
    """A popup note as the reader sees it: the builder escaped the text once
    (_sanitize_tafsir_text), paragraphs are separated by a blank line."""
    return html.unescape(note_text)


def plain_from_second_text(translation: str) -> str:
    """A second-text entry (ayah.translation) as the reader sees it."""
    t = re.sub(r"<a\s[^>]*>|</a>", "", translation)
    return html.unescape(t)


def plain_from_html(markup: str) -> str:
    """Markup a reader's engine renders (a dictionary entry): one pass of
    entity decoding, block ends as line breaks."""
    t = _COMMENT.sub("", markup)
    t = _BLOCK_END.sub("\n", t)
    t = _TAG.sub("", t)
    t = html.unescape(t)
    lines = [norm_ws(x) for x in t.split("\n")]
    return "\n".join(x for x in lines if x)


def cut(text: str, n: int = 160, where: str = "start") -> str:
    t = norm_ws(text)
    if len(t) <= n:
        return t
    return (t[:n] + " ...") if where == "start" else ("... " + t[-n:])


def tsv_safe(x) -> str:
    return str(x).replace("\t", " ").replace("\r", " ").replace("\n", " / ")


_AR_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭ࣓-ࣿـ]")


def arabic_skeleton(t: str) -> str:
    """Letters only (no vowels, signs, digits, spaces): to tell whether two
    ayahs are the same words."""
    t = _AR_MARKS.sub("", t)
    return "".join(ch for ch in t if unicodedata.category(ch) == "Lo")


_PUNCT = re.compile(r"[^\w\s]", re.U)


def norm_for_compare(t: str) -> str:
    """For comparing two copies of one work: no marks, no punctuation, no
    digits, lower case, one space between words."""
    t = _AR_MARKS.sub("", t)
    t = t.replace("‌", " ").replace("‏", "").replace("‎", "")
    t = _PUNCT.sub(" ", t)
    t = re.sub(r"[\d٠-٩۰-۹০-৯_]", " ", t)
    return norm_ws(t.lower())


def shingles(t: str, k: int = 4) -> set[int]:
    w = t.split()
    if len(w) < k:
        return {hash(" ".join(w))} if w else set()
    return {hash(" ".join(w[i:i + k])) for i in range(len(w) - k + 1)}


def containment(a: set[int], b: set[int]) -> float:
    """Share of the smaller set found in the larger one."""
    if not a or not b:
        return 0.0
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return len(small & big) / len(small)


# Digits of several scripts -> int
_DIGITS = {**{chr(0x30 + i): str(i) for i in range(10)},
           **{chr(0x660 + i): str(i) for i in range(10)},
           **{chr(0x6F0 + i): str(i) for i in range(10)},
           **{chr(0x9E6 + i): str(i) for i in range(10)},
           **{chr(0x966 + i): str(i) for i in range(10)}}
DIG = "0-9٠-٩۰-۹০-৯०-९"


def to_int(s: str) -> int:
    return int("".join(_DIGITS.get(c, "") for c in s))


# ---------------------------------------------------------------------------
# Scripts and sentence ends
# ---------------------------------------------------------------------------

ARABIC_SCRIPT_LANGS = {"ar", "ur", "fa", "ps", "ku", "ug"}
FINAL = {
    "default": set(".!?…"),
    "arabic": set(".!?؟۔…"),
    "indic": set("।॥.!?…"),
    "cjk": set("。！？.!?…"),
}
LANG_FINAL = {**{l: "arabic" for l in ARABIC_SCRIPT_LANGS},
              "bn": "indic", "hi": "indic", "zh": "cjk", "ja": "cjk"}
NO_SENTENCE_PUNCT = {"th"}          # Thai writes no full stop
LEAD_IN = set(":,;،؛-–—") | {chr(0xFF0C), chr(0x3001), chr(0xFF1B), chr(0xFF1A), chr(0x30FB)}  # CJK , 、 ; : ・
# a print page mark at the very end ("صفحہ نمبر96"): F8 reports it, F3 looks before it
_END_PAGE = re.compile(r"\s*صفحہ\s*نمبر\s*[" + DIG + r"]+\s*$")
# a bracketed citation at the very end, after a full stop: "... رয়েছে। [আদ্ওয়াউল বায়ান]"
_END_CITE = re.compile(r"\s*(?:\[[^\[\]]{1,80}\]|\([^()]{1,80}\))\s*$")
CLOSERS = set("\"'”’»)]}›」』）】〕〉》｝﴾﴿")
OPEN_CLOSE_START = set(".,;:!?)]}»”’،؛۔")
_END_NUMBER = re.compile(r"\s*[\(\[﴾﴿]\s*[" + DIG + r"]{1,3}\s*[\)\]﴾﴿]\s*$")
_END_NUMBER2 = re.compile(r"\s*۝\s*[" + DIG + r"]*\s*$")
# a reference to an ayah at the very end: "(40:11)", "[20:58-60]", "[البقرة: 255]"
_END_REF = re.compile(r"\s*[\(\[][^\(\)\[\]]{0,30}[" + DIG + r"]{1,3}\s*[:：]\s*[" + DIG + r"]{1,3}"
                      r"(?:\s*[-–]\s*[" + DIG + r"]{1,3})?\s*[\)\]]\s*$"
                      r"|\s*[\(\[][^\(\)\[\]]{1,30}[:：]\s*[" + DIG + r"]{1,3}(?:\s*[-–]\s*[" + DIG + r"]{1,3})?\s*[\)\]]\s*$")


def is_arabic_letter(ch: str) -> bool:
    return "؀" <= ch <= "ۿ" or "ݐ" <= ch <= "ݿ" or "ࢠ" <= ch <= "ࣿ" or "ﭐ" <= ch <= "﷿" or "ﹰ" <= ch <= "﻿"


def end_class(text: str, lang: str) -> tuple[str, str] | None:
    """Why an entry's end looks cut, or None. Returns (class, last chars)."""
    t = norm_ws(text)
    if not t:
        return None
    if t[-1] in LEAD_IN:
        return ("ends with a lead-in or open clause (" + t[-1] + ")", t[-60:])
    closers = CLOSERS | (set("“‘") if lang in ARABIC_SCRIPT_LANGS else set())  # Urdu closes with “
    finals = FINAL[LANG_FINAL.get(lang, "default")]
    t2 = t
    while True:   # peel trailing closers, ayah numbers, references, page marks
        before = t2
        t2 = _END_NUMBER.sub("", t2)
        t2 = _END_NUMBER2.sub("", t2)
        t2 = _END_REF.sub("", t2)
        t2 = _END_PAGE.sub("", t2)
        m = _END_CITE.search(t2)
        if m and t2[:m.start()].rstrip()[-1:] in finals:
            t2 = t2[:m.start()]
        while t2 and (t2[-1] in closers or t2[-1].isspace() or t2[-1] == "*"
                      or unicodedata.category(t2[-1]) == "Cf"):
            t2 = t2[:-1]
        if t2 == before or not t2:
            break
    if not t2:
        return None
    last = t2[-1]
    if last in LEAD_IN:
        return ("ends with a lead-in or open clause (" + last + ")", t[-60:])
    if lang in NO_SENTENCE_PUNCT:
        return None
    if last in finals:
        return None
    m = re.search(r"(.)\s*[" + DIG + r"]{1,4}(?:\s*[-–]\s*[" + DIG + r"]{1,4})?$", t2)
    if m and m.group(1) in finals:
        return ("a bare number after the last full stop", t[-60:])
    if lang not in ARABIC_SCRIPT_LANGS and is_arabic_letter(last):
        return ("ends inside a quote in Arabic script", t[-60:])
    if last.isalnum() or unicodedata.category(last).startswith("M"):
        return ("ends without a full stop", t[-60:])
    return ("ends with another sign (" + last + ")", t[-60:])


def start_class(text: str) -> tuple[str, str] | None:
    t = norm_ws(text)
    if not t:
        return None
    ch = t[0]
    if unicodedata.category(ch) == "Ll":
        return ("starts with a small letter", t[:60])
    if ch in OPEN_CLOSE_START:
        return ("starts with closing punctuation (" + ch + ")", t[:60])
    return None


# ---------------------------------------------------------------------------
# The data model
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    surah: int
    start: int                 # first ayah of the span the reader is shown
    end: int                   # last ayah of that span
    text: str                  # plain text as the reader sees it
    ayahs: tuple = ()          # the ayahs whose lookup or mark shows this entry
    src_html: str = ""         # the source's markup, where the check needs it

    @property
    def place(self) -> str:
        return f"{self.surah}:{self.start}" + (f"-{self.end}" if self.end != self.start else "")

    @property
    def length(self) -> int:
        return len(norm_ws(self.text))


@dataclass
class Unit:
    uid: str                   # e.g. "book popup | QUL 169 | hafs"
    work: str                  # e.g. "QUL 169"
    name: str
    lang: str
    use: str                   # book popup / book second text / dictionary / overview / raw source
    numbering: str             # hafs / warsh / surah
    used_in: str               # who shows it, in short
    release_books: int = 0
    configs: int = 0
    ayah_counts: dict = field(default_factory=dict)
    entries: list = field(default_factory=list)
    per_ayah: dict = field(default_factory=dict)   # (s, a) -> index into entries
    issues: list = field(default_factory=list)     # problems met while loading (F1 rows)
    family: str = ""           # which label parser applies (F7)
    quran_text: dict = field(default_factory=dict)  # (s, a) -> letter skeleton
    # which text this is in the list of texts (data/texts.json), and the
    # exact state of it that was loaded here: the list records a text as
    # checked only in that state
    key: str = ""
    form: str = ""
    digest: str = ""

    def surah_entries(self) -> dict[int, list[int]]:
        by = collections.defaultdict(list)
        for i, e in enumerate(self.entries):
            by[e.surah].append(i)
        for s in by:
            by[s].sort(key=lambda i: (self.entries[i].start, self.entries[i].end))
        return by


# ---------------------------------------------------------------------------
# Reference data: ayah counts, the Quran's letters
# ---------------------------------------------------------------------------

def hafs_counts() -> dict[int, int]:
    from quran_ebook.data.cache import cache_get
    out = {}
    for s in range(1, 115):
        out[s] = len(cache_get(f"quran_api_ch{s}_qpc_uthmani_hafs"))
    return out


_CONS_MAP = str.maketrans({"ٱ": "ا", "أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي",
                           "ی": "ي", "ے": "ي", "ۓ": "ي", "ک": "ك", "ہ": "ه", "ۃ": "ه", "ھ": "ه"})
_AR_WORD = re.compile(r"[ء-يٱ-ۓ]+")


def consonant_words(t: str) -> list[str]:
    """Arabic words reduced to their consonants (no vowels, no long-vowel
    letters, one form of each letter), so that the Uthmani and the common
    spelling of a word meet."""
    t = _AR_MARKS.sub("", t).translate(_CONS_MAP)
    out = []
    for w in _AR_WORD.findall(t):
        c = re.sub("[اويء]", "", w)
        if len(c) >= 2:
            out.append(c)
    return out


_HAFS_WORDS: dict | None = None


def hafs_words() -> dict:
    global _HAFS_WORDS
    if _HAFS_WORDS is None:
        from quran_ebook.data.cache import cache_get
        _HAFS_WORDS = {}
        for s in range(1, 115):
            for v in cache_get(f"quran_api_ch{s}_qpc_uthmani_hafs"):
                _HAFS_WORDS[(s, v["verse_number"])] = consonant_words(v["qpc_uthmani_hafs"])
    return _HAFS_WORDS


def hafs_skeletons() -> dict:
    from quran_ebook.data.cache import cache_get
    out = {}
    for s in range(1, 115):
        for v in cache_get(f"quran_api_ch{s}_qpc_uthmani_hafs"):
            t = re.sub(r"[ \s]*[٠-٩]+\s*$", "", v["qpc_uthmani_hafs"])
            out[(s, v["verse_number"])] = arabic_skeleton(t)
    return out


# ---------------------------------------------------------------------------
# S1: the books, through the builder's own loading code
# ---------------------------------------------------------------------------

def config_uses() -> dict:
    """(resource id, use, numbering) -> [(config path, in release set), ...]"""
    from quran_ebook.config.schema import load_config
    from quran_ebook.release_set import read_release_set
    release = set(read_release_set(REPO / "release_set.txt"))
    uses = collections.defaultdict(list)
    meta = {}
    paths = sorted(glob.glob(str(REPO / "configs" / "**" / "*.yaml"), recursive=True))
    for p in paths:
        rel = os.path.relpath(p, REPO)
        c = load_config(p)
        numbering = "warsh" if c.quran.script.endswith("warsh") else "hafs"
        if c.tafsir:
            k = (c.tafsir.resource_id, "book popup", numbering)
            uses[k].append((rel, rel in release, c.quran.script, c.tafsir.source))
            meta[c.tafsir.resource_id] = (c.tafsir.name, c.tafsir.language)
        if c.translation and c.translation.source == "qul_tafsir":
            k = (c.translation.resource_id, "book second text", numbering)
            uses[k].append((rel, rel in release, c.quran.script, "qul_tafsir"))
            meta[c.translation.resource_id] = (c.translation.name, c.translation.language)
    return uses, meta


class MushafStore:
    """The Quran text of each script, loaded once by the builder's loaders."""

    def __init__(self):
        self._m = {}

    def get(self, script: str):
        if script not in self._m:
            if script == "qpc_uthmani_warsh":
                from quran_ebook.data.kfgqpc import load_quran_kfgqpc
                self._m[script] = load_quran_kfgqpc("warsh")
            else:
                from quran_ebook.data.quran_api import load_quran
                self._m[script] = load_quran(script)
        return copy.deepcopy(self._m[script])


def _reset_tafsir(mushaf) -> None:
    for s in mushaf.surahs:
        for a in s.ayahs:
            a.tafsir = None
            a.tafsir_group_start = None
            a.tafsir_group_end = None
            a.tafsir_footnotes = []


def mended_source(rid: int) -> dict:
    """What fetch_qul_tafsir hands the builder: {(s, a): entry} (mend applied)."""
    from quran_ebook.data.qul_api import fetch_qul_tafsir
    from quran_ebook.data.cache import cache_get
    out = {}
    for s in range(1, 115):
        n = len(cache_get(f"quran_api_ch{s}_qpc_uthmani_hafs"))
        data, _ = fetch_qul_tafsir(None, s, rid, n)
        for a, e in enumerate(data, 1):
            out[(s, a)] = e
    return out


def raw_source(rid: int) -> dict:
    """The cached answer of the source, before any mend."""
    from quran_ebook.data.cache import cache_get
    out = {}
    for s in range(1, 115):
        for a, e in enumerate(cache_get(f"qul_tafsir{rid}_ch{s}_g2"), 1):
            out[(s, a)] = e
    return out


def popup_unit(rid, numbering, cfgs, name, lang, store, hafs_text) -> Unit:
    from quran_ebook.epub import builder as B
    from quran_ebook.config.schema import TafsirConfig
    script = "qpc_uthmani_warsh" if numbering == "warsh" else "qpc_uthmani_hafs"
    mushaf = store.get(script)
    _reset_tafsir(mushaf)
    tc = TafsirConfig(resource_id=rid, source="qul_tafsir", name=name, abbreviation="x", language=lang)
    if numbering == "warsh":
        B._load_tafsir_into_mushaf_warsh(mushaf, tc)
    else:
        B._load_tafsir_into_mushaf(mushaf, tc)
    notes = B._collect_tafsir_notes(mushaf)
    src = mended_source(rid) if numbering == "hafs" else {}
    u = _unit_header("book popup", rid, numbering, cfgs, name, lang)
    from quran_ebook import texts
    u.key, u.form, u.digest = texts.tafsir_key(tc), numbering, texts.tafsir_digest(mushaf)
    u.ayah_counts = {s.number: s.ayah_count for s in mushaf.surahs}
    u.quran_text = ({(s.number, a.ayah_number): arabic_skeleton(a.text) for s in mushaf.surahs for a in s.ayahs}
                    if numbering == "warsh" else hafs_text)
    note_at = {}
    for n in notes:
        e = Entry(n["surah"], n["ayah"], n["ayah_end"] or n["ayah"], plain_from_book_note(n["text"]))
        if src:
            e.src_html = src[(n["surah"], n["ayah"])]["text"]
        note_at[(n["surah"], n["ayah"])] = len(u.entries)
        u.entries.append(e)
    members = collections.defaultdict(list)
    for s in mushaf.surahs:
        for a in s.ayahs:
            if not a.tafsir:
                continue
            anchor = a.tafsir_group_start or a.ayah_number
            idx = note_at.get((s.number, anchor))
            if idx is None:
                u.issues.append(((s.number, a.ayah_number), "the ayah's mark links to a note that is not written",
                                 f"anchor {s.number}:{anchor}"))
                continue
            u.per_ayah[(s.number, a.ayah_number)] = idx
            members[idx].append(a.ayah_number)
    for idx, m in members.items():
        u.entries[idx].ayahs = tuple(sorted(m))
    return u


def second_text_unit(rid, numbering, cfgs, name, lang, store, hafs_text) -> Unit:
    if numbering == "warsh":
        from quran_ebook.data.alignment import attach_translations_via_alignment
        mushaf = store.get("qpc_uthmani_warsh")
        for s in mushaf.surahs:
            for a in s.ayahs:
                a.translation = None
                a.footnotes = []
        attach_translations_via_alignment(mushaf, rid, source="qul_tafsir")
    else:
        from quran_ebook.data.quran_api import load_quran
        script = "qpc_uthmani_hafs"
        mushaf = load_quran(script, translation_id=rid, translation_language=lang,
                            translation_source="qul_tafsir")
    u = _unit_header("book second text", rid, numbering, cfgs, name, lang)
    from quran_ebook import texts
    u.key = texts.key_of_translation("qul_tafsir", rid, "")
    u.form, u.digest = numbering, texts.translation_digest(mushaf)
    u.ayah_counts = {s.number: s.ayah_count for s in mushaf.surahs}
    u.quran_text = ({(s.number, a.ayah_number): arabic_skeleton(a.text) for s in mushaf.surahs for a in s.ayahs}
                    if numbering == "warsh" else hafs_text)
    src = mended_source(rid) if numbering == "hafs" else {}
    for s in mushaf.surahs:
        for a in s.ayahs:
            if a.translation:
                e = Entry(s.number, a.ayah_number, a.ayah_number, plain_from_second_text(a.translation),
                          ayahs=(a.ayah_number,))
                if src:
                    e.src_html = src[(s.number, a.ayah_number)]["text"]
                u.per_ayah[(s.number, a.ayah_number)] = len(u.entries)
                u.entries.append(e)
    return u


def raw_unit(rid, name, lang, hafs_counts_, hafs_text, mended: bool) -> Unit:
    """A QUL work as the source serves it (mended=False) or as fetch_qul_tafsir
    hands it on (mended=True), grouped by its own spans, each text cleaned
    the way the popup books clean it. For the calibration."""
    from quran_ebook.epub.builder import _sanitize_tafsir_text
    src = mended_source(rid) if mended else raw_source(rid)
    u = Unit(uid=f"{'mended' if mended else 'raw'} source | QUL {rid} | hafs", work=f"QUL {rid}",
             name=name, lang=lang, use="source as cached" if not mended else "source after the mend",
             numbering="hafs", used_in="calibration only", family=f"qul{rid}")
    u.ayah_counts = dict(hafs_counts_)
    u.quran_text = hafs_text
    seen = {}
    for s in range(1, 115):
        for a in range(1, hafs_counts_[s] + 1):
            e = src[(s, a)]
            if not e.get("text"):
                continue
            gs, ge = e.get("group_start") or a, e.get("group_end") or a
            key = (s, gs, ge, e["text"])
            if key not in seen:
                seen[key] = len(u.entries)
                u.entries.append(Entry(s, gs, ge, plain_from_book_note(_sanitize_tafsir_text(e["text"])),
                                       src_html=e["text"]))
            u.per_ayah[(s, a)] = seen[key]
    for i, e in enumerate(u.entries):
        e.ayahs = tuple(sorted(a for (s, a), j in u.per_ayah.items() if j == i))
    return u


def _unit_header(use, rid, numbering, cfgs, name, lang) -> Unit:
    rel = sum(1 for c in cfgs if c[1])
    used = f"{use}: {rel} release book{'s' if rel != 1 else ''}, {len(cfgs)} config{'s' if len(cfgs) != 1 else ''}"
    return Unit(uid=f"{use} | QUL {rid} | {numbering}", work=f"QUL {rid}", name=name, lang=lang,
                use=use, numbering=numbering, used_in=used, release_books=rel, configs=len(cfgs),
                family=f"qul{rid}")


# ---------------------------------------------------------------------------
# S2: the plugin's published packages (StarDict inside the staged zips)
# ---------------------------------------------------------------------------

STAGE = REPO / "output" / "test_components"


def package_state(path: Path) -> tuple[str, str]:
    """(key, digest) of a staged package for the list of texts: the digest
    is of the files inside, named without the root folder, as the plugin's
    file list names them."""
    import hashlib
    from quran_ebook import texts
    files = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
            files.append({"name": name, "sha256": hashlib.sha256(z.read(info)).hexdigest()})
    name = path.name.removesuffix("_test.zip")
    return texts.package_key(name), texts.package_digest(files)


def read_stardict_zip(path: Path) -> tuple[str, list[tuple[str, int, int]], bytes]:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        ifo = next(n for n in names if n.endswith(".ifo"))
        idx = next(n for n in names if n.endswith(".idx"))
        dic = next(n for n in names if n.endswith(".dict"))
        ifo_t = z.read(ifo).decode("utf-8")
        idx_b = z.read(idx)
        dict_b = z.read(dic)
    rows, i = [], 0
    while i < len(idx_b):
        j = idx_b.index(b"\x00", i)
        key = idx_b[i:j].decode("utf-8")
        off, size = struct.unpack(">II", idx_b[j + 1:j + 9])
        rows.append((key, off, size))
        i = j + 9
    return ifo_t, rows, dict_b


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_RANGE = re.compile(r"<!-- range:(\d+):(\d+)-(\d+) -->")
_DICT_HEADER = re.compile(r'<p style="text-align:center;font-size:110%"><b>.*?</b></p>', re.S)
_OVW_HEADER = re.compile(r'<p style="text-align:center;font-size:130%"><b>.*?</b></p>', re.S)
_OVW_SOURCE = re.compile(r'<p style="color:#888;font-size:80%">— .*?</p>\s*$', re.S)


def dict_unit(dict_name: str, work: str, name: str, lang: str, hafs_counts_, hafs_text, family: str) -> Unit:
    tool = load_tool("build_tafseer_dictionary")
    surah_of = {v: k for k, v in tool.SURAH_NAMES.items()}
    ifo, rows, data = read_stardict_zip(STAGE / f"{dict_name}_test.zip")
    u = Unit(uid=f"dictionary | {dict_name}", work=work, name=name, lang=lang, use="dictionary",
             numbering="hafs", used_in=f"plugin package {dict_name}", family=family)
    u.key, u.digest = package_state(STAGE / f"{dict_name}_test.zip")
    u.ayah_counts = dict(hafs_counts_)
    u.quran_text = hafs_text
    by_off = {}
    for key, off, size in rows:
        sname, _, num = key.rpartition(" ")
        s, a = surah_of.get(sname), int(num)
        if s is None:
            u.issues.append(((0, 0), "a key that names no surah", key))
            continue
        markup = data[off:off + size].decode("utf-8")
        if off not in by_off:
            m = _RANGE.search(markup)
            if not m:
                u.issues.append(((s, a), "an entry without its range comment", key))
                rs, ra, rb = s, a, a
            else:
                rs, ra, rb = int(m.group(1)), int(m.group(2)), int(m.group(3))
            body = _DICT_HEADER.sub("", _RANGE.sub("", markup), count=1)
            by_off[off] = len(u.entries)
            u.entries.append(Entry(rs, ra, rb, plain_from_html(body), src_html=body))
        idx = by_off[off]
        if (s, a) in u.per_ayah:
            u.issues.append(((s, a), "two entries under one key", key))
        u.per_ayah[(s, a)] = idx
    for i, e in enumerate(u.entries):
        e.ayahs = tuple(sorted(a for (s, a), j in u.per_ayah.items() if j == i))
    return u


def overview_unit(lang: str) -> Unit:
    tool = load_tool("build_surah_overview")
    surah_of = {v: k for k, v in tool.SURAH_NAMES.items()}
    dict_name = f"quran_surah_overview_{lang}"
    ifo, rows, data = read_stardict_zip(STAGE / f"{dict_name}_test.zip")
    u = Unit(uid=f"overview | {dict_name}", work=f"Quran.com surah info ({lang})",
             name=f"Surah overview ({lang})", lang=lang, use="overview", numbering="surah",
             used_in=f"plugin package {dict_name}", family="overview")
    u.key, u.digest = package_state(STAGE / f"{dict_name}_test.zip")
    u.ayah_counts = {s: 1 for s in range(1, 115)}
    for key, off, size in rows:
        s = surah_of.get(key)
        markup = data[off:off + size].decode("utf-8")
        body = _OVW_SOURCE.sub("", _OVW_HEADER.sub("", markup, count=1))
        if s is None:
            u.issues.append(((0, 0), "a key that names no surah", key))
            continue
        u.per_ayah[(s, 1)] = len(u.entries)
        u.entries.append(Entry(s, 1, 1, plain_from_html(body), ayahs=(1,), src_html=body))
    return u


# ---------------------------------------------------------------------------
# S3: second witnesses
# ---------------------------------------------------------------------------

# A copy of al-Mukhtasar from its publisher's own channel (QuranEnc), one
# file per surah as that channel's API answers: <key>_<surah>.json, with the
# key english_mokhtasar or arabic_mokhtasar. It is not part of the
# repository: name its folder in QURAN_QURANENC_DIR. Without it the
# comparison with that copy is left out, and the run says so.
QURANENC_DIR = os.environ.get("QURAN_QURANENC_DIR", "")


def quranenc_there() -> bool:
    return bool(QURANENC_DIR) and (Path(QURANENC_DIR) / "english_mokhtasar_1.json").is_file()


def qc_copy(slug: str) -> dict:
    """Quran.com's copy as cached for the dictionary builder: (s, a) -> text."""
    out = {}
    for s in range(1, 115):
        for e in json.load(open(REPO / ".cache" / "tafseer" / slug / f"ch{s}.json", encoding="utf-8")):
            vk = e.get("verse_key", "")
            if ":" in vk:
                out[(int(vk.split(":")[0]), int(vk.split(":")[1]))] = e.get("text", "")
    return out


_QE_EN_LABEL = re.compile(r"^\s*(\d+)(?:\s*(?:&|and|-|–)\s*(\d+))?(?:\s*(?:&|and|-|–)\s*(\d+))?\s*\.\s*")
_QE_AR_LABEL = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*-(?:\s*(\d+)\s*-)?\s*")


def quranenc_copy(lang: str) -> dict:
    """QuranEnc's copy (the publisher's channel), from QURAN_QURANENC_DIR:
    (s, a) -> (label start, label end, text without label)."""
    out = {}
    key = "english_mokhtasar" if lang == "en" else "arabic_mokhtasar"
    for s in range(1, 115):
        for x in json.load(open(Path(QURANENC_DIR) / f"{key}_{s}.json", encoding="utf-8"))["result"]:
            a, t = int(x["aya"]), x["translation"] or ""
            m = (_QE_EN_LABEL if lang == "en" else _QE_AR_LABEL).match(t)
            if m:
                nums = [int(g) for g in m.groups() if g]
                out[(s, a)] = (min(nums), max(nums), t[m.end():])
            else:
                out[(s, a)] = (None, None, t)
    return out


def qul_old_copy(rid: int) -> dict:
    """An older fetch of a QUL work kept in the cache (no group fields)."""
    from quran_ebook.data.cache import cache_get
    out = {}
    for s in range(1, 115):
        for a, e in enumerate(cache_get(f"qul_tafsir{rid}_ch{s}"), 1):
            out[(s, a)] = e.get("text", "")
    return out
