"""The checks of the translation intake check (T1 to T8, T3b).

Every check is mechanical: it reads letters, lengths and positions, never
meaning. Each returns rows (one per flagged place) and is applied the same
way to every set of text. Thresholds are constants at the top so that a
change is visible in the diff.
"""
from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import regex

from common import (
    arabic_skeleton, char_name, contain, count_letters, cut, grams, jaccard,
    letters_key, log_ratio, mad_scale, median, nfc, script_of, squash, u_plus,
)

# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------
T2_ARABIC_DIFFERENT = 0.6      # 3-gram Jaccard of the Arabic below this: "Arabic differs"
T2_INSIDE_MIN_LEN = 20         # an ayah's text must have this many letters to be looked for in a neighbour
T2_INSIDE_SHARE = 0.9          # share of its 3-grams found inside the neighbour
T2_INSIDE_LONGER = 1.3         # the neighbour is at least this much longer
T2_NEAR_SAME = 0.85            # consecutive texts this similar, Arabic different
T2_SENTENCE_MIN = 25           # a sentence said twice inside one ayah: at least this many letters
T2_SENTENCE_NEIGHBOUR_MIN = 40 # a sentence of an ayah found inside its neighbour: at least this long
T2_ARABIC_SHARED_PHRASE = 10   # ... unless the two Arabic ayahs share a run of this many letters (info then)
T3_LOW = 0.35                  # book and witness at the same ayah below this: look at neighbours
T3_SHIFT_MIN = 0.5             # ... a neighbour of the witness at least this similar
T3_SHIFT_MARGIN = 0.25         # ... and this much better than the same ayah
T3_CONTAIN = 0.85              # containment for merge / extra / cut
T3_LEN_FACTOR = 1.5            # extra or cut: one side this much longer
T3_LEN_MIN = 30                # ... and by at least this many letters
T4_Z = 5.0                     # robust z of log(len translation / len Arabic)
T3B_WIN = 10                   # window of the length-profile shift test
T3B_STEP = 5
T3B_SHIFT_CORR = 0.75          # shifted correlation at least this
T3B_MARGIN = 0.45              # ... and this much above the unshifted one
RARE_SCRIPT_AYAH_SHARE = 0.05  # a script in fewer than 5% of an edition's ayahs is "foreign" there


@dataclass
class Ctx:
    """The Hafs ayah order and the Arabic text, shared by all checks."""
    order: list[str]
    counts: list[int]
    arabic: dict[str, str]
    skel: dict[str, str] = field(default_factory=dict)
    agrams: dict[str, set] = field(default_factory=dict)
    alen: dict[str, int] = field(default_factory=dict)
    nxt: dict[str, str] = field(default_factory=dict)
    prv: dict[str, str] = field(default_factory=dict)
    arabic_internal_repeat: set = field(default_factory=set)

    def __post_init__(self):
        for key in self.order:
            sk = arabic_skeleton(self.arabic[key])
            self.skel[key] = sk
            self.agrams[key] = grams(sk)
            self.alen[key] = len(sk.replace(" ", ""))
            words = sk.split()
            tri = [" ".join(words[i:i + 3]) for i in range(len(words) - 2)]
            if len(tri) != len(set(tri)):
                self.arabic_internal_repeat.add(key)
        s_prev = None
        for key in self.order:
            s = key.split(":")[0]
            if s_prev is not None and s_prev.split(":")[0] == s:
                self.nxt[s_prev] = key
                self.prv[key] = s_prev
            s_prev = key


@dataclass
class TextSet:
    set: str                      # S1, S1raw, S2, S3, S3raw
    edition: str                  # label
    lang: str
    texts: dict[str, str]         # "s:a" -> visible text
    notes: dict | None = None     # S1: {"s:a": [[id, num, text], ...]}; S1raw: {"s:a": {id: text}}
    refs: dict | None = None      # S1: {"s:a": [[id, num], ...]}
    raw: dict | None = None       # raw html per ayah (raw sets)
    _keys: dict | None = None
    _grams: dict | None = None

    def keys(self) -> dict[str, str]:
        if self._keys is None:
            self._keys = {a: letters_key(t) for a, t in self.texts.items() if t and t.strip()}
        return self._keys

    def grams(self) -> dict[str, set]:
        if self._grams is None:
            self._grams = {a: grams(kk) for a, kk in self.keys().items()}
        return self._grams


# ---------------------------------------------------------------------------
# T1 coverage
# ---------------------------------------------------------------------------

def t1_coverage(ts: TextSet, ctx: Ctx) -> list[tuple]:
    rows = []
    for a in ctx.order:
        t = ts.texts.get(a)
        if t is None:
            rows.append((a, "missing", ""))
        elif not t.strip():
            rows.append((a, "empty", ""))
        elif count_letters(t) == 0:
            rows.append((a, "no_letters", cut(t)))
    return rows


# ---------------------------------------------------------------------------
# T2 repeats
# ---------------------------------------------------------------------------

_SENT_SPLIT = re.compile(r"(?<=[.!?;։።۔।。！？؟])\s+")


def t2_repeats(ts: TextSet, ctx: Ctx) -> list[tuple]:
    """(ayah, kind, other ayah, measure, text)."""
    keys = ts.keys()
    gr = ts.grams()
    rows = []
    groups: dict[str, list[str]] = defaultdict(list)
    for a in ctx.order:
        kk = keys.get(a)
        if kk:
            groups[kk].append(a)
    for kk, members in groups.items():
        if len(members) < 2:
            continue
        if len({ctx.skel[m] for m in members}) == 1:
            continue  # a refrain: the Arabic repeats too
        if len(members) > 20:
            rows.append((members[0], "same_text_many", f"{len(members)} ayahs", "",
                         cut(ts.texts[members[0]])))
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                if ctx.skel[a] == ctx.skel[b]:
                    continue
                sim = jaccard(ctx.agrams[a], ctx.agrams[b])
                if ctx.nxt.get(a) == b:
                    kind = ("same_text_next_ayah" if sim < T2_ARABIC_DIFFERENT
                            else "same_text_next_ayah_arabic_close")
                elif sim < T2_ARABIC_DIFFERENT:
                    kind = "same_text_arabic_differs"
                else:
                    kind = "same_text_arabic_close"
                rows.append((a, kind, b, f"arabic_sim={sim:.2f}", cut(ts.texts[a])))
    # one ayah's text inside its neighbour, or two neighbours nearly the same
    for a in ctx.order:
        b = ctx.nxt.get(a)
        if not b or a not in keys or b not in keys or keys[a] == keys[b]:
            continue
        ga, gb = gr[a], gr[b]
        asim = jaccard(ctx.agrams[a], ctx.agrams[b])
        for x, y, gx, gy in ((a, b, ga, gb), (b, a, gb, ga)):
            lx, ly = len(keys[x]), len(keys[y])
            if lx >= T2_INSIDE_MIN_LEN and ly >= lx * T2_INSIDE_LONGER:
                c = contain(gy, gx)
                if c >= T2_INSIDE_SHARE and contain(ctx.agrams[y], ctx.agrams[x]) < T2_ARABIC_DIFFERENT:
                    rows.append((x, "text_inside_neighbour", y, f"share={c:.2f}",
                                 cut(ts.texts[y], 220)))
        js = jaccard(ga, gb)
        if js >= T2_NEAR_SAME and asim < T2_ARABIC_DIFFERENT:
            rows.append((a, "near_same_text_next_ayah", b,
                         f"sim={js:.2f} arabic_sim={asim:.2f}", cut(ts.texts[a])))
    # a sentence said twice inside one ayah
    sentences: dict[str, list[str]] = {}
    for a in ctx.order:
        t = ts.texts.get(a)
        if not t:
            continue
        sents = [letters_key(s) for s in _SENT_SPLIT.split(t)]
        sentences[a] = [s for s in sents if len(s) >= T2_SENTENCE_MIN]
        if a in ctx.arabic_internal_repeat:
            continue
        seen = Counter(sentences[a])
        twice = [s for s, n in seen.items() if n > 1]
        if twice:
            rows.append((a, "sentence_twice_in_ayah", "", f"{len(twice)} sentence(s)", cut(t, 220)))
    # a long sentence of one ayah found word for word inside its neighbour
    for a in ctx.order:
        b = ctx.nxt.get(a)
        if not b or a not in keys or b not in keys or keys[a] == keys[b]:
            continue
        if jaccard(ctx.agrams[a], ctx.agrams[b]) >= T2_ARABIC_DIFFERENT:
            continue
        shared = None
        for x, y in ((a, b), (b, a)):
            long_s = [s for s in sentences.get(x, []) if len(s) >= T2_SENTENCE_NEIGHBOUR_MIN]
            hit = next((s for s in long_s if s in keys[y]), None)
            if hit:
                if shared is None:
                    # does the Arabic of the two ayahs repeat a phrase too?
                    sa, sb = ctx.skel[a].replace(" ", ""), ctx.skel[b].replace(" ", "")
                    shared = difflib.SequenceMatcher(None, sa, sb, autojunk=False).find_longest_match(
                        0, len(sa), 0, len(sb)).size
                kind = ("sentence_inside_neighbour" if shared < T2_ARABIC_SHARED_PHRASE
                        else "sentence_inside_neighbour_arabic_repeats_too")
                rows.append((x, kind, y, f"{len(hit)} letters; arabic shares {shared} letters",
                             cut(ts.texts[y], 220)))
    return rows


# ---------------------------------------------------------------------------
# T5 characters
# ---------------------------------------------------------------------------

_MOJI_2ND = ("[\u0080-¿€‚ƒ„…†‡ˆ‰"
             "Š‹ŒŽ‘’“”•–—"
             "˜™š›œžŸ]")
_MOJIBAKE = regex.compile(
    "(?:[ÂÃÄÅÆÇÐÑØÙÚÛ]" + _MOJI_2ND +
    "|â€|â[\u0080-\u009F]|[à-ï][\u0080-\u009F]"
    "|à[¤¥¦§®¯¸¹]|ï»¿)")
_TAG = regex.compile(r"<\s*/?\s*[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_ENTITY = regex.compile(r"&(?:#[0-9]{1,7};?|#[xX][0-9a-fA-F]{1,6};?|(?:quot|amp|lt|gt|nbsp|apos|rsquo|lsquo|rdquo|ldquo|mdash|ndash|hellip)\b;?|[A-Za-z][A-Za-z0-9]{1,31};)")
_ESCAPE = regex.compile(r"\\(?:x[0-9A-Fa-f]|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8})")
_SUPDIGITS = "¹²³⁰⁴⁵⁶⁷⁸⁹"
_SUPERSCRIPT = regex.compile("[" + _SUPDIGITS + "]+")
_GLUED_NUM = regex.compile(r"(?<=[\p{L}\p{M}][\p{L}\p{M}])\p{Nd}{1,3}(?![\p{L}\p{M}\p{Nd}])")
_BRACKET_NUM = regex.compile(r"[\(\[\{]\s*\p{Nd}{1,3}\s*[\)\]\}]")
_LETTER_BRACKET_LETTER = regex.compile(r"\p{L}[\[\]]\p{L}")
_LOWER_AFTER_STOP = regex.compile(r"(?<![A-Za-z]\.[A-Za-z])(?<!\b(?:i\.e|e\.g|etc|cf|vs|viz|ibid|lit|pl|sing|ch|vol|no|op|cit|al|p|pp|v|vv|ff|ca|vers|cap))(?<!\.)\.(?!\.)\s+[a-z]{2,}")
_TOKENS = regex.compile(r"[\p{L}\p{M}\p{N}]+")
_BIDI = set("‪‫‬‭‮⁦⁧⁨⁩")
_OK_FORMAT = set("‌‍")           # ZWNJ, ZWJ: part of normal spelling in many scripts
_INFO_FORMAT = set("‎‏­")    # LRM, RLM, soft hyphen: counted as info
_ARABIC_SIGNS_OK = set("ﷺﷻﷲ﷽")  # sallallahu..., jalla jalaluhu, Allah, basmala ligatures

OCR_SWAPS = [("l", "I"), ("I", "l"), ("0", "O"), ("O", "0"), ("rn", "m"), ("m", "rn"), ("1", "l"), ("l", "1")]


def char_class(ch: str) -> str | None:
    """None for an ordinary character, else the kind of damage."""
    if ch == "�":
        return "replacement_char"
    cat = unicodedata.category(ch)
    if cat == "Cc" and ch not in "\t\n\r":
        return "control_char"
    if cat == "Co":
        return "private_use"
    if cat == "Cn":
        return "unassigned"
    if cat == "Cs":
        return "surrogate"
    if cat == "Cf":
        if ch in _OK_FORMAT:
            return None
        if ch in _BIDI:
            return "bidi_control"
        if ch in _INFO_FORMAT:
            return "format_info"
        return "format_char"
    cp = ord(ch)
    if 0xFDD0 <= cp <= 0xFDEF or (cp & 0xFFFE) == 0xFFFE:
        return "noncharacter"
    if (0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFC) and ch not in _ARABIC_SIGNS_OK:
        return "arabic_presentation_form"
    if 0xFB00 <= cp <= 0xFB06:
        return "latin_ligature"
    return None


def script_profile(ts: TextSet) -> tuple[Counter, dict[str, str | None]]:
    """(script -> number of ayahs holding a letter of it, char -> script).
    The honorific ligatures (sallallahu alayhi wa sallam and the like) are
    symbols here, not Arabic letters."""
    allchars = Counter()
    for t in ts.texts.values():
        if t:
            allchars.update(t)
    cmap = {ch: (None if ch in _ARABIC_SIGNS_OK else script_of(ch)) for ch in allchars}
    per = Counter()
    for t in ts.texts.values():
        if t:
            per.update({cmap[ch] for ch in set(t)} - {None})
    return per, cmap


def t5_characters(ts: TextSet, ctx: Ctx) -> tuple[list[tuple], dict]:
    """(ayah, kind, chars, context); and an edition summary."""
    rows = []
    per, cmap = script_profile(ts)
    n_ayahs = max(1, sum(1 for t in ts.texts.values() if t and t.strip()))
    main = {s for s, n in per.items() if n / n_ayahs >= RARE_SCRIPT_AYAH_SHARE}
    if not main and per:
        main = {per.most_common(1)[0][0]}
    rare = {s for s in per if s not in main}
    bad = {ch: char_class(ch) for ch in cmap}
    bad = {ch: c for ch, c in bad.items() if c}
    latin_main = main == {"Latin"}
    token_counts = Counter()
    if latin_main:
        for t in ts.texts.values():
            if t:
                token_counts.update(_TOKENS.findall(t))
    summary = {"main_scripts": ",".join(sorted(main)),
               "foreign_scripts": ",".join(f"{s}:{per[s]}" for s in sorted(rare))}
    for a in ctx.order:
        t = ts.texts.get(a)
        if not t:
            continue
        chars = set(t)
        # damaged characters
        found = defaultdict(list)
        for ch in chars:
            c = bad.get(ch)
            if c:
                found[c].append(ch)
        for c, chs in sorted(found.items()):
            first = min(t.find(ch) for ch in chs)
            rows.append((a, c, " ".join(f"{u_plus(ch)} {char_name(ch)}" for ch in sorted(chs)),
                         cut(t[max(0, first - 40): first + 40], 100)))
        # letters of a script that is foreign to this edition
        scripts_here = {cmap[ch] for ch in chars} - {None}
        foreign = scripts_here & rare
        if foreign:
            chs = sorted({ch for ch in chars if cmap[ch] in foreign})
            first = min(t.find(ch) for ch in chs)
            rows.append((a, "foreign_script", ",".join(sorted(foreign)) + ": " +
                         " ".join(f"{u_plus(ch)}" for ch in chs[:8]),
                         cut(t[max(0, first - 40): first + 40], 100)))
        if len(scripts_here) > 1:
            for tok in _TOKENS.findall(t):
                ss = {cmap.get(ch) or script_of(ch) for ch in tok} - {None}
                if len(ss) > 1:
                    rows.append((a, "mixed_script_word", ",".join(sorted(ss)) + ": " + tok,
                                 cut(t[max(0, t.find(tok) - 40): t.find(tok) + len(tok) + 40], 100)))
        # tags, entities, mojibake, escape sequences left in the visible text
        for kind, rx in (("tag", _TAG), ("entity", _ENTITY), ("mojibake", _MOJIBAKE),
                         ("escape_sequence", _ESCAPE)):
            m = rx.search(t)
            if m:
                n = len(rx.findall(t))
                rows.append((a, kind, f"{n}x {m.group(0)!r}",
                             cut(t[max(0, m.start() - 40): m.end() + 40], 100)))
        # note numbers left in the text
        m = _SUPERSCRIPT.search(t)
        if m:
            rows.append((a, "superscript_digits", f"{len(_SUPERSCRIPT.findall(t))}x",
                         cut(t[max(0, m.start() - 40): m.end() + 30], 90)))
        m = _GLUED_NUM.search(t)
        if m:
            rows.append((a, "digits_glued_to_word", f"{len(_GLUED_NUM.findall(t))}x {m.group(0)}",
                         cut(t[max(0, m.start() - 40): m.end() + 30], 90)))
        m = _BRACKET_NUM.search(t)
        if m:
            rows.append((a, "bracketed_number", f"{len(_BRACKET_NUM.findall(t))}x {m.group(0)}",
                         cut(t[max(0, m.start() - 40): m.end() + 30], 90)))
        m = _LETTER_BRACKET_LETTER.search(t)
        if m:
            rows.append((a, "bracket_inside_word", m.group(0),
                         cut(t[max(0, m.start() - 40): m.end() + 30], 90)))
        if latin_main:
            m = _LOWER_AFTER_STOP.search(t)
            if m:
                rows.append((a, "lowercase_after_full_stop", m.group(0),
                             cut(t[max(0, m.start() - 50): m.end() + 30], 100)))
            for tok in sorted(set(_TOKENS.findall(t))):
                if len(tok) < 4:
                    continue
                for x, y in OCR_SWAPS:
                    i = tok.find(x)
                    while i >= 0:
                        alt = tok[:i] + y + tok[i + len(x):]
                        if token_counts.get(alt, 0) >= 5 and 2 * token_counts[tok] <= token_counts[alt]:
                            rows.append((a, "ocr_like_word", f"{tok} (the edition has {alt} {token_counts[alt]}x)",
                                         cut(t[max(0, t.find(tok) - 40): t.find(tok) + len(tok) + 30], 90)))
                            break
                        i = tok.find(x, i + 1)
    return rows, summary


def raw_entity_count(ts: TextSet) -> int:
    """Character references in the raw source text (before any decoding)."""
    if not ts.raw:
        return 0
    rx = regex.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
    return sum(len(rx.findall(t)) for t in ts.raw.values() if t)


# ---------------------------------------------------------------------------
# T6 footnotes (book side only)
# ---------------------------------------------------------------------------

# a note that stops on a colon, comma, semicolon, dash or an opening bracket
# has visibly lost its end; one that stops on a letter may have (info only)
_END_OPEN = regex.compile(r"[,:;\-–—(\[،؛]\s*$")
_END_LETTER = regex.compile(r"[\p{L}\p{M}]\s*$")


def t6_footnotes(ts: TextSet, raw: TextSet | None, ctx: Ctx) -> list[tuple]:
    """(ayah, kind, note id, measure, text). ts: the book's set (notes as
    [[id, num, text]]); raw: the same edition before repairs (foot_notes
    dicts), for 'a note without a mark'."""
    rows = []
    if ts.notes is None:
        return rows
    seen_text = {}
    prev_key, prev_where = None, None
    for a in ctx.order:
        notes = ts.notes.get(a) or []
        refs = (ts.refs.get(a) or []) if ts.refs else []
        raw_fn = (raw.notes.get(a) or {}) if raw and raw.notes else {}
        nums = [n for _, n in refs]
        if len(nums) != len(set(nums)):
            rows.append((a, "same_note_number_twice", "", ",".join(map(str, nums)), ""))
        for nid, num, text in notes:
            vis = squash(text)
            if not vis:
                kind = "empty_note" if str(nid) in raw_fn else "mark_without_note"
                rows.append((a, kind, nid, f"mark {num}", ""))
                continue
            for ch in sorted(set(vis)):
                c = char_class(ch)
                if c and c not in ("format_info",):
                    i = vis.find(ch)
                    rows.append((a, "note_" + c, nid, f"{u_plus(ch)} {char_name(ch)}",
                                 cut(vis[max(0, i - 40): i + 40], 100)))
            for kind, rx in (("note_tag", _TAG), ("note_entity", _ENTITY), ("note_mojibake", _MOJIBAKE)):
                m = rx.search(vis)
                if m:
                    rows.append((a, kind, nid, repr(m.group(0)),
                                 cut(vis[max(0, m.start() - 40): m.end() + 40], 100)))
            if _END_OPEN.search(vis):
                rows.append((a, "note_ends_open", nid, repr(vis[-12:]), cut(vis, 160)))
            elif _END_LETTER.search(vis):
                rows.append((a, "note_ends_without_punctuation", nid, repr(vis[-12:]), cut(vis, 160)))
            key = letters_key(vis)
            if len(key) >= 30 and key == prev_key and prev_where[1] != nid:
                rows.append((a, "same_note_text_as_previous_note", nid,
                             f"same as note {prev_where[1]} at {prev_where[0]}", cut(vis, 120)))
            elif len(key) >= 30 and key in seen_text and seen_text[key][1] != nid:
                rows.append((a, "same_note_text_elsewhere", nid,
                             f"same as note {seen_text[key][1]} at {seen_text[key][0]}", cut(vis, 120)))
            seen_text.setdefault(key, (a, nid))
            prev_key, prev_where = key, (a, nid)
        referenced = {str(i) for i, _ in refs}
        for nid in raw_fn:
            if str(nid) not in referenced:
                rows.append((a, "note_without_mark", nid, "", cut(squash(str(raw_fn[nid])), 120)))
    return rows


def t6_raw_notes(raw: TextSet, ctx: Ctx) -> list[tuple]:
    """The note checks on the notes as the source serves them (before the
    footnote repairs): for the calibration of 'cut notes'."""
    rows = []
    if not raw or not raw.notes:
        return rows
    from load_sets import raw_plain
    for a in ctx.order:
        for nid, text in (raw.notes.get(a) or {}).items():
            vis = squash(raw_plain(str(text)))
            if vis and _END_OPEN.search(vis):
                rows.append((a, "note_ends_open", nid, repr(vis[-12:]), cut(vis, 160)))
            elif vis and _END_LETTER.search(vis):
                rows.append((a, "note_ends_without_punctuation", nid, repr(vis[-12:]), cut(vis, 160)))
            if "�" in vis:
                rows.append((a, "note_replacement_char", nid, "", cut(vis, 120)))
    return rows


# ---------------------------------------------------------------------------
# T7 edges
# ---------------------------------------------------------------------------

_NUM_START = regex.compile(r"^[\s\p{P}\p{S}]{0,3}?(\p{Nd}{1,3})(?:\s*[:.]\s*(\p{Nd}{1,3}))?(?=[\s\p{P}\p{S}])")
_NUM_END = regex.compile(r"(?<=[\s\(\[\{\-–—])[\(\[\{]?\s*(\p{Nd}{1,3})\s*[\)\]\}]?[\s\p{P}]{0,3}$")
_LABEL_START = regex.compile(
    r"^[\s\p{P}]{0,3}(?:&\s*\p{Nd}|(?:verse|ayah|aya|ayat|ayet|āyah|ayeti|stih|vers|vs\.|آیت|آية|آيت|آیه)\s*\p{Nd})",
    regex.IGNORECASE)
_ENDS_COLON = regex.compile(r"[:：]\s*[\"'“”‘’«»„]?\s*$")
# a word of saying in the folded Arabic skeleton: qala, qalu, qalat, qila,
# yaqulu, taqulu, naqulu, aqulu, qul, qulu (with wa- or fa- in front)
_SAYING_WORD = regex.compile(
    "^[وف]?(?:قال|قالوا|قالت|قالا"
    "|قيل|[يتنا]قول(?:ون|وا)?"
    "|قل|قولوا|قولي)$")

# openers and closers counted together (ASCII and full-width forms are one class)
_BRACKETS = [("(（", ")）"), ("[［", "]］"), ("{｛", "}｝"),
             ("˹", "˺"), ("【", "】")]


def _quote_open(t: str) -> bool:
    """A quotation opened in this ayah and not closed: the speech goes on
    in the next ayah, so a final colon there is the translator's style."""
    if t.count('"') % 2:
        return True
    if t.count("«") > t.count("»"):
        return True
    if "„" in t:                       # German style: low-9 opens, left double closes
        if t.count("„") > t.count("“"):
            return True
    elif t.count("“") > t.count("”"):
        return True
    if t.count("‘") > t.count("’"):
        return True
    return t.count("「") > t.count("」") or t.count("『") > t.count("』")


def _num(s: str) -> int:
    return int("".join(str(unicodedata.digit(c)) for c in s))


def t7_edges(ts: TextSet, ctx: Ctx) -> list[tuple]:
    rows = []
    keys = ts.keys()
    bas = keys.get("1:1", "")
    gbas = grams(bas)
    # 1:1 serves as this edition's basmala only if 27:30 (which quotes the
    # basmala) holds it; else the edition numbers al-Fatiha otherwise.
    if not bas or contain(grams(keys.get("27:30", "")), gbas) < 0.7:
        rows.append(("1:1", "basmala_reference_not_found", "basmala test skipped",
                     cut(ts.texts.get("1:1") or "", 120)))
        bas = ""
    for a in ctx.order:
        t = ts.texts.get(a)
        if not t or not t.strip():
            continue
        s, n = (int(x) for x in a.split(":"))
        t0 = t.strip()
        m = _NUM_START.match(t0)
        if m:
            v = _num(m.group(1))
            rel = "own number" if v == n else ("next number" if v == n + 1 else (
                "previous number" if v == n - 1 else "other number"))
            if m.group(2):
                rel = "surah:ayah label"
            rows.append((a, "number_at_start", f"{m.group(0).strip()} ({rel})", cut(t0, 120)))
        m = _LABEL_START.match(t0)
        if m:
            rows.append((a, "label_at_start", m.group(0).strip(), cut(t0, 120)))
        m = _NUM_END.search(t0)
        if m:
            v = _num(m.group(1))
            if v in (n, n + 1):
                rows.append((a, "number_at_end", f"{m.group(0).strip()} ({'own' if v == n else 'next'} number)",
                             cut(t0[-120:], 120)))
        for o, c in _BRACKETS:
            no = sum(t0.count(x) for x in o)
            nc = sum(t0.count(x) for x in c)
            if no != nc:
                rows.append((a, "unbalanced_brackets", f"{o[0]}{no} {c[0]}{nc}", cut(t0, 160)))
        # ends on a colon, while the Arabic of this same ayah has a verb of
        # saying followed by the words said (four or more): the words the
        # colon announces are missing from the translation
        if _ENDS_COLON.search(t0) and not _quote_open(t0):
            words = ctx.skel[a].split()
            said = [i for i, w in enumerate(words) if _SAYING_WORD.match(w)]
            if said and len(words) - said[-1] - 1 >= 4:
                rows.append((a, "ends_with_colon", f"arabic: '{words[said[-1]]}' + {len(words) - said[-1] - 1} words",
                             cut(t0[-140:], 140)))
        # the basmala glued to the start of a surah's first ayah, or to the end of its last
        if bas and len(bas) >= 15 and a in keys:
            kk = keys[a]
            if n == 1 and s not in (1, 9):
                head = grams(kk[: len(bas) + 10])
                c = contain(head, gbas)
                if c >= 0.8:
                    rows.append((a, "basmala_at_start", f"share={c:.2f}", cut(t0, 140)))
            if a not in ctx.nxt and s not in (114,):
                tail = grams(kk[-(len(bas) + 10):])
                c = contain(tail, gbas)
                if c >= 0.8:
                    rows.append((a, "basmala_at_end", f"share={c:.2f}", cut(t0[-140:], 140)))
    return rows


# ---------------------------------------------------------------------------
# T4 length (needs every set's lengths first: see run_audit.py)
# ---------------------------------------------------------------------------

_BRACKETED = [regex.compile(p) for p in (
    r"\[[^\[\]]*\]", r"\([^()]*\)", "˹[^˹˺]*˺", r"\{[^{}]*\}", "【[^【】]*】")]


def core_text(t: str) -> str:
    """The text with its bracketed parts taken out (inline commentary and
    clarifications), for length measures. Full-width brackets count as
    ASCII ones; nested brackets are taken out from the inside."""
    t = t.replace("（", "(").replace("）", ")").replace("［", "[").replace("］", "]")
    for _ in range(4):
        before = t
        for rx in _BRACKETED:
            t = rx.sub(" ", t)
        if t == before:
            break
    return t


def lengths(ts: TextSet, ctx: Ctx) -> dict[str, int]:
    """Letters per ayah, bracketed parts not counted (0 when the whole
    text stands in brackets)."""
    return {a: count_letters(core_text(t)) for a, t in ts.texts.items() if t and t.strip()}


def length_z(lens: dict[str, int], ctx: Ctx) -> dict[str, float]:
    """Robust z of log(len translation / len Arabic) within the edition."""
    xs = {a: log_ratio(lens[a], ctx.alen[a]) for a in ctx.order if a in lens}
    vals = list(xs.values())
    med = median(vals)
    sc = mad_scale(vals, med) or 1e-9
    return {a: (x - med) / sc for a, x in xs.items()}


def centred_log_len(lens: dict[str, int], ctx: Ctx) -> dict[str, float]:
    xs = {a: math.log(lens[a] + 1) for a in ctx.order if a in lens}
    vals = list(xs.values())
    med = median(vals)
    sc = mad_scale(vals, med) or 1e-9
    return {a: (x - med) / sc for a, x in xs.items()}


# ---------------------------------------------------------------------------
# T3 shift against a witness, T8 differences
# ---------------------------------------------------------------------------

def diff_class(a: str, b: str) -> str:
    if a == b:
        return "identical"
    A, B = nfc(a), nfc(b)
    if A == B:
        return "unicode_form"
    if re.sub(r"\s+", "", A) == re.sub(r"\s+", "", B):
        return "spacing"
    A2 = "".join(ch for ch in A if unicodedata.category(ch)[0] in "LMN")
    B2 = "".join(ch for ch in B if unicodedata.category(ch)[0] in "LMN")
    if A2 == B2:
        return "punctuation_or_format"
    A2, B2 = A2.casefold(), B2.casefold()
    if A2 == B2:
        return "case"
    A3 = "".join(ch for ch in A2 if unicodedata.category(ch)[0] != "M")
    B3 = "".join(ch for ch in B2 if unicodedata.category(ch)[0] != "M")
    if A3 == B3:
        return "marks"
    A4 = "".join(ch for ch in A3 if unicodedata.category(ch)[0] != "N")
    B4 = "".join(ch for ch in B3 if unicodedata.category(ch)[0] != "N")
    if A4 == B4:
        return "digits"
    # the same once the bracketed parts are taken out (a revision that adds
    # or drops clarifications, or notes folded in brackets)
    A5 = letters_key(core_text(A)).replace(" ", "")
    B5 = letters_key(core_text(B)).replace(" ", "")
    A5 = "".join(ch for ch in A5 if unicodedata.category(ch)[0] not in "MN")
    B5 = "".join(ch for ch in B5 if unicodedata.category(ch)[0] not in "MN")
    if A5 == B5:
        return "inside_brackets_only"
    return "letters"


def seq_ratio(a: str, b: str) -> float:
    if len(a) * len(b) > 4_000_000:
        return jaccard(grams(a), grams(b))
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def t3_t8_pair(book: TextSet, wit: TextSet, ctx: Ctx):
    """Compare two copies of one edition ayah by ayah.

    Returns (t3 rows, t8 rows, t8 class counts, token replacement counter).
    t3 row: (ayah, kind, measure, book text, witness text)
    t8 row: (ayah, class, similarity, book text, witness text)
    """
    bk, wk = book.keys(), wit.keys()
    bg, wg = book.grams(), wit.grams()
    t3, t8 = [], []
    classes = Counter()
    repl = Counter()
    for a in ctx.order:
        bt, wt = book.texts.get(a), wit.texts.get(a)
        if bt is None and wt is None:
            classes["both_missing"] += 1
            continue
        if not (bt and bt.strip()) or not (wt and wt.strip()):
            cls = "book_empty" if not (bt and bt.strip()) else "witness_empty"
            if not (bt and bt.strip()) and not (wt and wt.strip()):
                cls = "both_empty"
            classes[cls] += 1
            if cls != "both_empty":
                t8.append((a, cls, "", cut(bt or ""), cut(wt or "")))
            continue
        cls = diff_class(bt, wt)
        classes[cls] += 1
        if cls == "letters":
            r = seq_ratio(bk[a], wk[a])
            t8.append((a, cls, f"{r:.3f}", cut(bt, 200), cut(wt, 200)))
            ta, tb = bk[a].split(), wk[a].split()
            if len(ta) * len(tb) < 250_000:
                sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
                for op, i1, i2, j1, j2 in sm.get_opcodes():
                    if op != "equal":
                        repl[(" ".join(ta[i1:i2])[:40], " ".join(tb[j1:j2])[:40])] += 1
        # T3: only where the two copies differ in letters
        if cls == "letters":
            j0 = jaccard(bg[a], wg[a])
            p, n = ctx.prv.get(a), ctx.nxt.get(a)
            # 1. merge: one side holds this ayah's text and a neighbour's
            hit = None
            for side, sg, og, sk, ok in (("book", bg, wg, bk, wk), ("witness", wg, bg, wk, bk)):
                for other in (p, n):
                    if not other or other not in og or len(ok.get(other, "")) < 15:
                        continue
                    if (len(sk[a]) >= 1.4 * len(ok[a])
                            and contain(sg[a], og[a]) >= T3_CONTAIN
                            and contain(sg[a], og[other]) >= T3_CONTAIN
                            and jaccard(og[a], og[other]) < 0.6):
                        hit = (a, f"merge_in_{side}", f"holds {other} too; same_ayah={j0:.2f}",
                               cut(bt, 160), cut(wt, 160))
                        break
                if hit:
                    break
            if hit:
                t3.append(hit)
                continue
            # 2. shift: the text stands one ayah off
            if j0 < T3_LOW:
                cands = []
                for lab, other in (("book_holds_witness_prev", p), ("book_holds_witness_next", n)):
                    if other and other in wg:
                        cands.append((jaccard(bg[a], wg[other]), lab, other))
                for lab, other in (("witness_holds_book_prev", p), ("witness_holds_book_next", n)):
                    if other and other in bg:
                        cands.append((jaccard(bg[other], wg[a]), lab, other))
                best = max(cands) if cands else (0.0, "", "")
                if best[0] >= T3_SHIFT_MIN and best[0] >= j0 + T3_SHIFT_MARGIN:
                    t3.append((a, "shift:" + best[1], f"same_ayah={j0:.2f} {best[2]}={best[0]:.2f}",
                               cut(bt, 160), cut(wt, 160)))
                    continue
            # 3. one copy holds the other's whole text and more
            if _extra_cut(a, book, wit, bg, wg, bk, wk, t3):
                continue
            if j0 < T3_LOW:
                t3.append((a, "differs_no_neighbour_match", f"same_ayah={j0:.2f}",
                           cut(bt, 160), cut(wt, 160)))
    return t3, t8, classes, repl


def _note_grams(ts: TextSet, a: str) -> set:
    """3-grams of the notes a set carries for one ayah (book sets only)."""
    if not ts.notes or not ts.notes.get(a):
        return set()
    n = ts.notes[a]
    texts = [str(v) for v in n.values()] if isinstance(n, dict) else [str(x[2]) for x in n]
    from load_sets import raw_plain
    return grams(letters_key(" ".join(raw_plain(t) for t in texts)))


def _extra_cut(a, book, wit, bg, wg, bk, wk, t3) -> bool:
    """One copy holds the other's whole text and much more. The extra part
    is named when it is the text of a note (of either copy)."""
    lb, lw = len(bk[a]), len(wk[a])
    for kind, longer, shorter, gl, gs in (
            ("longer_in_book", lb, lw, bg[a], wg[a]), ("longer_in_witness", lw, lb, wg[a], bg[a])):
        if longer >= shorter * T3_LEN_FACTOR and longer - shorter >= T3_LEN_MIN and contain(gl, gs) >= T3_CONTAIN:
            extra = gl - gs
            notes = _note_grams(book, a) | _note_grams(wit, a)
            if extra and notes and contain(notes, extra) >= 0.6:
                kind += "_note_text"
            t3.append((a, kind, f"letters {lb} vs {lw}", cut(book.texts[a], 160), cut(wit.texts[a], 160)))
            return True
    return False


# ---------------------------------------------------------------------------
# T3b: shift by the length profile, no witness needed
# ---------------------------------------------------------------------------

def _corr(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 3:
        return float("nan")
    mx, my = sum(xs) / n, sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 1e-12 or vy <= 1e-12:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy)


def t3b_stretches(rows: list[tuple]) -> list[tuple]:
    """Overlapping windows of one kind in one surah, merged. A stretch of
    two or more windows is the strong signal; one window alone is weak.
    Returns (first ayah, last ayah, kind, number of windows)."""
    by: dict[tuple, list] = defaultdict(list)
    for a0, kind, _measure, a1 in rows:
        s, x0 = a0.split(":")
        by[(int(s), kind)].append((int(x0), int(a1.split(":")[1])))
    out = []
    for (s, kind), ws in sorted(by.items()):
        ws.sort()
        cur, n = list(ws[0]), 1
        for x0, x1 in ws[1:]:
            if x0 <= cur[1]:
                cur[1], n = max(cur[1], x1), n + 1
            else:
                out.append((f"{s}:{cur[0]}", f"{s}:{cur[1]}", kind, n))
                cur, n = [x0, x1], 1
        out.append((f"{s}:{cur[0]}", f"{s}:{cur[1]}", kind, n))
    return out


def t3b_profile_shift(z: dict[str, float], cons: dict[str, float], ctx: Ctx) -> list[tuple]:
    """Windows where the edition's ayah lengths follow the other editions'
    lengths of the ayah before (or after) better than of the same ayah.

    Row: (first ayah, kind, measure, last ayah)."""
    rows = []
    start = 0
    for s, cnt in enumerate(ctx.counts, 1):
        keys = [f"{s}:{i}" for i in range(1, cnt + 1)]
        if cnt < T3B_WIN + 1:
            continue
        flagged = []
        for w0 in range(1, cnt - T3B_WIN + 1, T3B_STEP):   # w0 >= 1 so that i-1 exists
            idx = list(range(w0, min(cnt - 1, w0 + T3B_WIN)))
            if len(idx) < T3B_WIN - 1:
                continue
            if any(keys[i] not in z for i in idx):
                continue
            ed = [z[keys[i]] for i in idx]
            c0 = _corr(ed, [cons[keys[i]] for i in idx])
            cp = _corr(ed, [cons[keys[i - 1]] for i in idx])
            cn = _corr(ed, [cons[keys[i + 1]] for i in idx])
            if math.isnan(c0):
                continue
            for c, lab in ((cp, "holds_previous_ayah_text"), (cn, "holds_next_ayah_text")):
                if not math.isnan(c) and c >= T3B_SHIFT_CORR and c >= c0 + T3B_MARGIN:
                    flagged.append((keys[idx[0]], lab, f"corr_same={c0:.2f} corr_shifted={c:.2f}",
                                    keys[idx[-1]]))
        rows.extend(flagged)
        start += cnt
    return rows
