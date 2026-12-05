"""EPUB3 builder — assembles a valid EPUB from Quran data and templates.

An EPUB is a ZIP file containing:
  mimetype          — "application/epub+zip" (uncompressed, first entry, byte offset 0)
  META-INF/
    container.xml   — points to the OPF file
    com.apple.ibooks.display-options.xml  — tells iBooks to use embedded fonts
  OEBPS/
    package.opf     — manifest, spine, metadata
    toc.xhtml       — EPUB3 navigation document
    cover.xhtml     — cover page
    chapter-N.xhtml — one per surah (by_surah mode, 114 files)
    chapters.xhtml  — all surahs continuous (inline mode)
    styles/
      base.css      — RTL + font styles
    fonts/
      *.ttf         — embedded Arabic fonts
"""

import json
import logging
import os
import re
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape as xml_escape
from io import BytesIO
from pathlib import Path

import click
import jinja2
from fontTools.subset import Options, Subsetter
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from fontTools.ttLib import TTFont

# Suppress fonttools "TSIS NOT subset; don't know how to subset; dropped"
# warnings — harmless noise about unknown font tables.
logging.getLogger("fontTools.subset").setLevel(logging.ERROR)

from ..config.registry import (
    ENGLISH_LANGUAGE_NAMES,
    FONTS,
    LAYOUT_LABELS,
    NATIVE_LANGUAGE_NAMES,
    RIWAYAH_ARABIC,
    SCRIPT_LABELS,
    get_riwayah,
    get_mark_look,
    get_translation_sizes,
    is_bumped_language,
    script_uses_glyph_fonts,
)
from ..config.schema import BuildConfig
from ..models import Mushaf, Surah
from .. import made_of
from .. import texts as text_gate
from ..data.quran_api import (
    decode_char_refs,
    get_language_direction,
    load_quran as load_quran_api,
    load_quran_qcf,
)
from ..data.qul_api import fetch_qul_tafsir, fetch_qul_translation
from ..data.juz import apply_juz_division, hizb_names, juz_names
from ..data.kfgqpc import load_quran_kfgqpc
from ..data.tanzil import load_quran as load_quran_tanzil
from ..data.validate import validate_and_report
from ..fonts.manager import get_font_bytes, get_font_path, get_qcf_font_paths, QCF_TOTAL_PAGES


# Symbol font used for hizb markers (۞) and plain Arabic-Indic digits.
# Scheherazade New renders ۞ as an ornamental 8-petaled flower/lotus
# that matches the aesthetic of traditional Quran printing, and digits
# as plain numbers (unlike KFGQPC which renders all digits as ornate markers).
SYMBOL_FONT_KEY = "scheherazade_new"

# Basmala font — used for the U+FDFD (﷽) ornamental bismillah ligature.
# quran-common renders U+FDFD as a compact traditional mushaf-style basmala.
# Also provides juz labels, markers, and icons for future use.
BASMALA_FONT_KEY = "quran_common"

# Header label font — used for Arabic labels "ترتيبها" / "آياتها" in surah
# header side columns.  Me Quran is a naskh-style Quran font with beautiful
# Arabic letter forms.  Subsetted to only the letters needed (no digits —
# Me Quran renders digits as ornate markers like KFGQPC).
HEADER_LABEL_FONT_KEY = "me_quran"

# Surah name font — ligature-based icon font from QUL/Tarteel.
# ASCII triggers like "surah001" render as calligraphic mushaf-style
# surah name glyphs via OpenType liga substitution.
# Bundled as package data (modified: RSB fix for 3 glyphs).
SURAH_NAME_FONT_KEY = "surah_name_v4"

# Cover font for Arabic riwayah line (PNG only) — full Scheherazade, not subsetted.
COVER_RIWAYAH_FONT_KEY = "scheherazade_new"

# Cover fonts for translator line (PNG only).
# Maps language code → (filename in fonts/cover/, CSS family name).
# Arabic-script non-Urdu langs use Scheherazade (same as riwayah, already loaded).
# Latin/Cyrillic langs use NotoSans as default.
_COVER_FONTS: dict[str, tuple[str, str]] = {
    "ur": ("NotoNastaliqUrdu-Regular.ttf", "Noto Nastaliq Urdu"),
    "bn": ("NotoSansBengali-Regular.ttf", "Noto Sans Bengali"),
    "hi": ("NotoSansDevanagari-Regular.ttf", "Noto Sans Devanagari"),
    "ta": ("NotoSansTamil-Regular.ttf", "Noto Sans Tamil"),
    "ml": ("NotoSansMalayalam-Regular.ttf", "Noto Sans Malayalam"),
    "th": ("NotoSansThai-Regular.ttf", "Noto Sans Thai"),
    "am": ("NotoSansEthiopic-Regular.ttf", "Noto Sans Ethiopic"),
    "ti": ("NotoSansEthiopic-Regular.ttf", "Noto Sans Ethiopic"),
    "zh": ("NotoSansCJKsc-Regular.otf", "Noto Sans CJK SC"),
    "ja": ("NotoSansCJKsc-Regular.otf", "Noto Sans CJK SC"),
    "ko": ("NotoSansCJKsc-Regular.otf", "Noto Sans CJK SC"),
}
# Arabic-script languages (non-Urdu) that should use Scheherazade for translator line
_ARABIC_SCRIPT_LANGS = {"fa", "ps", "ku", "ug", "sd"}
# Default cover font for Latin/Cyrillic scripts
_COVER_FONT_DEFAULT = ("NotoSans-Regular.ttf", "Noto Sans")
# Base size for translator line; bumped langs get ~17% increase
_COVER_TR_BASE_SIZE = 72
_COVER_TR_BUMPED_SIZE = 84

# Project namespace UUID for deterministic EPUB identifiers.
# Same config rebuilt produces the same UUID, so e-readers recognise updates.
_NAMESPACE = uuid.UUID("d4f76c9a-3b1e-4f2d-9a5c-8b7e6d1c2f3a")

# The identity tag: every book carries a second identifier,
# "urn:quran-ebook:<variant id>". It says in plain text that the book was
# built here and which variant it is (riwayah, script, font, layout,
# translation: see BuildConfig.variant_id). A reading app gets it with the
# book's other identifiers and needs no guess from the title or subject.
# PERMANENT: books in readers' hands keep this line, so never change its
# form. It is the same for every release of a variant.
IDENTITY_PREFIX = "urn:quran-ebook:"

# The credit line: every book says in its metadata (dc:rights) where its
# own content comes from, and nothing else: the Quran text, the second
# text, a popup tafsir, the word meanings, page numbers taken from another
# place than the text, and the fonts it carries. Keyed by the `source`
# values of the config (quran.source; translation.source and tafsir.source).
PROJECT_URL = "https://github.com/zeeyado/quran-ebook"
_QURAN_TEXT_CREDIT = {
    "quran_api": "the Quran.com API (Quran Foundation)",
    # Warsh only: the other riwayat of that loader come from a mirror of
    # older files and have no credit text yet (source_credits stops there).
    "kfgqpc": ("the digital text of the King Fahd Glorious Quran Printing "
               "Complex, its Warsh data version 2.1"),
    "tanzil": "Tanzil (tanzil.net)",
}
_SECOND_TEXT_CREDIT = {
    "quran_api": "the Quran.com API",
    "qul": "QUL, the Quranic Universal Library (Tarteel)",
    "qul_tafsir": "QUL, the Quranic Universal Library (Tarteel)",
    "fawazahmed0": "the quran-api collection (fawazahmed0)",
    "local": "the published edition",
}


def source_credits(config: BuildConfig, font_filenames: list[str]) -> str:
    """The credit line of one book: its sources, then the fonts it carries."""
    def origin(table: dict[str, str], key: str) -> str:
        if key not in table:
            raise ValueError(
                f"no credit text for source '{key}': add it to the credit "
                "tables in src/quran_ebook/epub/builder.py")
        return table[key]

    if config.quran.source == "kfgqpc" and config.quran.script != "qpc_uthmani_warsh":
        raise ValueError(
            f"no credit text for the King Fahd text of '{config.quran.script}': "
            "add it to the credit tables in src/quran_ebook/epub/builder.py")
    text_credit = origin(_QURAN_TEXT_CREDIT, config.quran.source)
    if config.quran.source == "quran_api" and config.quran.script == "qpc_uthmani_hafs":
        # Who makes this text, and which version the book carries: the
        # loader checks it against the publisher's own file at every build
        # (data/hafs_v2.py).
        text_credit = ("the Hafs text of the King Fahd Glorious Quran Printing "
                       f"Complex, its data version 2.0, from {text_credit}")
    parts = [f"Quran text: {text_credit}"]
    if config.quran.script.startswith("text_indopak"):
        parts.append("Page numbers: the 15-line IndoPak layout from QUL")
    translation = config.translation
    if translation:
        kind = "Tafsir" if translation.is_tafsir_style else "Translation"
        parts.append(f"{kind} ({translation.name}): "
                     f"{origin(_SECOND_TEXT_CREDIT, translation.source)}")
    if config.tafsir:
        parts.append(f"Tafsir in the popups ({config.tafsir.name}): "
                     f"{origin(_SECOND_TEXT_CREDIT, config.tafsir.source)}")
    if config.layout.structure.startswith("wbw"):
        parts.append("Word meanings: the Quran.com API")
    by_file = {info.filename: info for info in FONTS.values()}
    fonts = []
    for filename in font_filenames:
        info = by_file.get(filename)
        name = (info.credit or info.family) if info else filename
        if name not in fonts:
            fonts.append(name)
    if fonts:
        parts.append("Fonts: " + "; ".join(fonts))
    parts.append(f"Made with quran-ebook, a free non-commercial project: {PROJECT_URL}")
    return ". ".join(parts)

# Unicode codepoints to keep when subsetting auxiliary fonts.
# Scheherazade New: core Arabic letters, tashkeel, digits, hizb marker.
# Used for in-book cover (riwayah, layout descriptor), TOC (surah names,
# juz labels), hizb markers, and plain-numeral display.
_SYMBOL_FONT_CODEPOINTS = {
    0x0020,                   # space
    *range(0x0621, 0x064B),   # all Arabic letters (hamza through yaa)
    *range(0x064B, 0x0656),   # tashkeel (fathatan through maddah, hamza above/below)
    0x0670,                   # superscript alef
    *range(0x0660, 0x066A),   # Arabic-Indic digits ٠١٢٣٤٥٦٧٨٩
    0x06DE,                   # rub al-hizb ۞
}

# Me Quran: Arabic letters for header labels ترتيبها آياتها (no digits).
_HEADER_LABEL_CODEPOINTS = {
    0x0020,                   # space
    0x0622, 0x0627, 0x0628, 0x062A, 0x0631, 0x0647, 0x064A,
}

# quran-common: bismillah ligature (U+FDFD) + cover title ligature.
# The "quran" ASCII trigger fires a liga rule → U+E076 (ornamental القرآن الكريم).
# Both the ASCII codepoints and the PUA target must be in the subset to
# prevent the subsetter from pruning the GSUB rule.
_BASMALA_FONT_CODEPOINTS = {
    0xFDFD,                       # ﷽  bismillah ligature
    0xE076,                       # PUA: ornamental quran title glyph
    *[ord(c) for c in "quran"],   # ASCII trigger for liga → U+E076
}


def _subset_font(font_bytes: bytes, codepoints: set[int]) -> bytes:
    """Subset a TTF font to only include the specified Unicode codepoints.

    Preserves OpenType layout features (GSUB/GPOS) needed for proper
    Arabic shaping of the retained glyphs.
    """
    # recalcTimestamp=False: keep the source font's head.modified date —
    # subsetting isn't a design change, and a wall-clock stamp here breaks
    # byte-reproducible builds.
    font = TTFont(BytesIO(font_bytes), recalcTimestamp=False)
    # The font tool writes the layout tables (GSUB, GPOS) with HarfBuzz's
    # repacker when the optional package uharfbuzz happens to be installed,
    # and with its own writer when it is not: two valid fonts, not the same
    # bytes. Always its own writer, so that a book's fonts are the same on a
    # machine that has that package and on one that does not (the machines
    # that build the published books do not have it).
    font.cfg[USE_HARFBUZZ_REPACKER] = False
    options = Options()
    options.layout_features = ["*"]
    subsetter = Subsetter(options=options)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    out = BytesIO()
    font.save(out)
    return out.getvalue()


# 1980-01-01 UTC — the zip format's timestamp floor.
_ZIP_EPOCH_MIN = 315532800


def _reproducible_epoch() -> int | None:
    """Build-timestamp pin for byte-reproducible EPUBs (2026-07-19).

    SOURCE_DATE_EPOCH wins (the standard reproducible-builds convention);
    --offline builds pin to the snapshot manifest's generated_at, so local
    --offline and CI produce byte-identical output with no setup; online
    builds keep wall-clock (None). Stamps dcterms:modified and zip entry
    times — the only wall-clock leaks besides font head.modified (pinned
    at the subsetter).
    """
    sde = os.environ.get("SOURCE_DATE_EPOCH")
    if sde:
        return max(int(sde), _ZIP_EPOCH_MIN)
    from ..data.cache import get_stale_policy

    if get_stale_policy() == "offline":
        from ..data.snapshot import MANIFEST_PATH

        if MANIFEST_PATH.exists():
            generated = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))[
                "generated_at"]
            return max(int(generated), _ZIP_EPOCH_MIN)
    return None


def _get_version() -> str:
    """Get the package version for EPUB metadata."""
    from importlib.metadata import version as pkg_version
    try:
        return pkg_version("quran-ebook")
    except Exception:
        return "dev"


def _arabic_numerals(n: int) -> str:
    """Convert an integer to Eastern Arabic-Indic numerals (٠١٢٣٤٥٦٧٨٩)."""
    eastern = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
    return str(n).translate(eastern)


def _compute_page_markers(mushaf: Mushaf) -> None:
    """Set page_marker on each ayah that starts a new mushaf page
    (Madinah 604 grid; IndoPak books carry the 15-line 610 grid instead).

    Mutates ayah objects in-place. Only has effect when page_number data
    is available (Quran.com API source).
    """
    prev_page = None
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.page_number is not None and ayah.page_number != prev_page:
                ayah.page_marker = ayah.page_number
                prev_page = ayah.page_number


def _collect_footnotes(mushaf: Mushaf) -> list:
    """Collect unique footnotes from all ayahs across all surahs.

    Returns deduplicated footnotes in order of first appearance.
    Used by bilingual and WBW builders to populate endnotes.xhtml.
    """
    all_footnotes = []
    seen_ids: set[int] = set()
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            for fn in ayah.footnotes:
                if fn.id not in seen_ids:
                    all_footnotes.append(fn)
                    seen_ids.add(fn.id)
    return all_footnotes


def _sanitize_tafsir_text(text: str) -> str:
    """Strip HTML tags and escape XML entities in tafsir text.

    QUL API sometimes returns text wrapped in <p> tags or with bare & characters.
    Block-level boundaries become paragraph breaks ("\\n\\n") so long entries
    (Ibn Kathir runs to tens of thousands of characters) keep their paragraph
    structure — the endnotes template renders one <p> per break. Short
    single-block entries (Mukhtasar) come through unchanged.
    """
    # Block-level boundaries -> paragraph breaks (before the tag strip eats them)
    text = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n\n", text)
    text = re.sub(r"(?i)</\s*(?:p|div|h[1-6]|li|blockquote|tr)\s*>", "\n\n", text)
    # Strip HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    # Character references in the upstream text (&amp;, &nbsp;) become
    # their characters before the escape, or they show raw
    text = decode_char_refs(text)
    # Escape XML entities
    text = text.replace("&", "&amp;")
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")
    # Normalize paragraph breaks: strip each block, drop empties
    paras = [p.strip() for p in text.split("\n\n")]
    return "\n\n".join(p for p in paras if p)


def _collect_tafsir_notes(mushaf: Mushaf) -> list[dict]:
    """Collect tafsir endnotes, one entry per tafsir GROUP.

    Grouped entries (QUL 'verses' arrays — one passage covering several
    ayahs) are emitted once, anchored at the group's first ayah; every
    member ayah's noteref targets that anchor's aside id. ayah_end carries
    the range end for the S:A–E endnote label (None when single-ayah).
    """
    notes = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if not ayah.tafsir:
                continue
            start = ayah.tafsir_group_start or ayah.ayah_number
            if start != ayah.ayah_number:
                continue  # grouped entry: the anchor ayah carries the shared note
            end = ayah.tafsir_group_end or ayah.ayah_number
            notes.append({
                "surah": surah.number,
                "ayah": ayah.ayah_number,
                "ayah_end": end if end != ayah.ayah_number else None,
                "text": ayah.tafsir,
                "footnotes": list(ayah.tafsir_footnotes),
            })
    return notes


def _load_tafsir_into_mushaf(mushaf: Mushaf, tafsir_config) -> None:
    """Fetch tafsir data and populate ayah.tafsir for each ayah.

    Used by bilingual+interactive layout where translation is inline
    and tafsir appears in popup endnotes.
    """
    import httpx

    source = tafsir_config.source
    resource_id = tafsir_config.resource_id
    cached_count = 0
    fetched_count = 0

    with httpx.Client(timeout=30) as client:
        click.echo(f"Loading tafsir: {tafsir_config.name} (resource {resource_id})")
        for surah in mushaf.surahs:
            if source == "qul_tafsir":
                tafsir_data, from_cache = fetch_qul_tafsir(
                    client, surah.number, resource_id, surah.ayah_count
                )
            else:
                tafsir_data, from_cache = fetch_qul_translation(
                    client, surah.number, resource_id, surah.ayah_count
                )

            if from_cache:
                cached_count += 1
            else:
                fetched_count += 1
                click.echo(f"  Fetched tafsir surah {surah.number}/114: {surah.name_transliteration}")

            for i, ayah in enumerate(surah.ayahs):
                if i < len(tafsir_data):
                    text = tafsir_data[i].get("text", "")
                    if text:
                        ayah.tafsir = _sanitize_tafsir_text(text)
                        ayah.tafsir_group_start = tafsir_data[i].get("group_start")
                        ayah.tafsir_group_end = tafsir_data[i].get("group_end")

    click.echo(f"  Tafsir: {cached_count} cached, {fetched_count} fetched from API")


def _load_tafsir_into_mushaf_warsh(mushaf: Mushaf, tafsir_config) -> None:
    """Fetch Hafs-keyed tafsir and attach it to a Warsh mushaf via alignment.

    Mirrors attach_translations_via_alignment's semantics on the tafsir slot:
    each Warsh ayah collects the tafsir GROUPS of every Hafs ayah covering it
    (a group = one QUL entry, possibly spanning several Hafs ayahs). Adjacent
    Warsh ayahs with the identical group set coalesce into one book-axis
    group → one endnote, anchored at its first Warsh ayah. Merge ayahs
    (several distinct Hafs entries under one Warsh ayah) concatenate the
    texts, each prefixed with its Hafs key "(H a[–b])" — the only place the
    prefix appears, same rule as the translation path.
    """
    import httpx

    from ..data.alignment import load_alignment

    alignment = load_alignment()
    source = tafsir_config.source
    resource_id = tafsir_config.resource_id

    with httpx.Client(timeout=30) as client:
        click.echo(
            f"Loading tafsir via Hafs→Warsh alignment: {tafsir_config.name} "
            f"(resource {resource_id})"
        )
        for surah in mushaf.surahs:
            s = surah.number
            h2w = alignment[s]
            if source == "qul_tafsir":
                tafsir_data, _ = fetch_qul_tafsir(client, s, resource_id, len(h2w))
            else:
                tafsir_data, _ = fetch_qul_translation(client, s, resource_id, len(h2w))
            if len(tafsir_data) != len(h2w):
                raise ValueError(
                    f"surah {s}: tafsir has {len(tafsir_data)} ayahs, "
                    f"alignment expects {len(h2w)} (Hafs count)"
                )

            # Invert: warsh ayah -> ordered Hafs ayah numbers covering it
            covering: dict[int, list[int]] = {}
            for h_idx, (w_first, w_last) in enumerate(h2w):
                for w in range(w_first, w_last + 1):
                    covering.setdefault(w, []).append(h_idx + 1)

            # Per book ayah: the ordered set of Hafs GROUP anchors with text
            per_ayah: dict[int, tuple[int, ...]] = {}
            for ayah in surah.ayahs:
                anchors: list[int] = []
                for h in covering.get(ayah.ayah_number, []):
                    entry = tafsir_data[h - 1]
                    if not entry.get("text"):
                        continue
                    anchor = entry.get("group_start") or h
                    if anchor not in anchors:
                        anchors.append(anchor)
                if anchors:
                    per_ayah[ayah.ayah_number] = tuple(anchors)

            # Coalesce adjacent book ayahs sharing the identical group set
            runs: list[tuple[tuple[int, ...], list[int]]] = []
            for ayah in surah.ayahs:
                key = per_ayah.get(ayah.ayah_number)
                if not key:
                    continue
                if runs and runs[-1][0] == key and runs[-1][1][-1] == ayah.ayah_number - 1:
                    runs[-1][1].append(ayah.ayah_number)
                else:
                    runs.append((key, [ayah.ayah_number]))

            by_number = {a.ayah_number: a for a in surah.ayahs}
            for key, numbers in runs:
                parts = []
                for anchor in key:
                    entry = tafsir_data[anchor - 1]
                    text = _sanitize_tafsir_text(entry["text"])
                    if len(key) > 1:
                        end_h = entry.get("group_end") or anchor
                        label = f"(H {anchor}–{end_h})" if end_h != anchor else f"(H {anchor})"
                        parts.append(f"{label} {text}")
                    else:
                        parts.append(text)
                note_text = "\n\n".join(parts)
                for n in numbers:
                    ayah = by_number[n]
                    ayah.tafsir = note_text
                    ayah.tafsir_group_start = numbers[0]
                    ayah.tafsir_group_end = numbers[-1]

    click.echo("  Tafsir aligned to Warsh numbering (book-axis groups)")


def _compute_page_list(mushaf: Mushaf, page_href_fn) -> list[dict]:
    """Build page-list entries for EPUB3 navigation.

    Returns a list of dicts with keys: page, href, label.
    Only works when ayah data includes page_number (Quran.com API source).

    Args:
        page_href_fn: callable(surah_number, page_number) -> href string
            pointing to the pagebreak span's ID.
    """
    entries = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.page_marker is not None:
                entries.append({
                    "page": ayah.page_marker,
                    "href": page_href_fn(surah.number, ayah.page_marker),
                    "label": str(ayah.page_marker),
                })
    return entries


def _compute_juz_entries(mushaf: Mushaf, href_fn) -> list[dict]:
    """Extract juz boundary information for TOC navigation.

    Returns a list of dicts with keys: juz, href, label_text, label_num,
    name. Only works when ayah data includes juz_number. The division and
    the names: data/juz.py (a name is the first words of the part in the
    book's own text; empty for a script the names are not taken from).
    Always uses Arabic labels and numerals (Arabic-first design).

    Args:
        href_fn: callable(surah_number, ayah_number) -> href string
    """
    names = juz_names(mushaf)
    entries = []
    prev_juz = None
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.juz_number is not None and ayah.juz_number != prev_juz:
                entries.append({
                    "juz": ayah.juz_number,
                    "href": href_fn(surah.number, ayah.ayah_number),
                    "label_text": "جزء",
                    "label_num": _arabic_numerals(ayah.juz_number),
                    "name": names.get(ayah.juz_number, ""),
                })
                prev_juz = ayah.juz_number
    return entries


def _compute_hizb_entries(mushaf: Mushaf, href_fn) -> list[dict]:
    """The sixty ahzab for the contents page of a Warsh book; empty for any other.

    Returns a list of dicts with keys: hizb, href, label_num, name. The
    starts and the names: data/juz.py (hizb_names). The same href function
    as the juz links, so a hizb link goes where a juz link to the same ayah
    goes (in a flowing book the mark of the ayah before).
    """
    return [
        {
            "hizb": hizb,
            "href": href_fn(surah, ayah),
            "label_num": _arabic_numerals(hizb),
            "name": name,
        }
        for hizb, (surah, ayah, name) in sorted(hizb_names(mushaf).items())
    ]


def _render_cover_image(
    cover_html: str,
    cover_fonts: dict[str, bytes],
    cover_lines: list[str] | None = None,
    cover_style: str = "bilingual",
    arabic_font_family: str = "Scheherazade New",
    tr_font_family: str = "",
    tr_font_size: int = _COVER_TR_BASE_SIZE,
    cover_font_faces: dict[str, str] | None = None,
) -> bytes:
    """Render the cover XHTML to a PNG image via WeasyPrint (PDF) + PyMuPDF.

    WeasyPrint v68+ only outputs PDF.  We render to an in-memory PDF, then
    rasterise the single page to 1200×1600 PNG with PyMuPDF (fitz).

    Args:
        cover_html: Rendered cover XHTML string.
        cover_fonts: Mapping of font filenames to font bytes used by the cover.
        cover_lines: Optional lines of text shown below the glyph.
        arabic_font_family: CSS font-family for Arabic riwayah label.
        tr_font_family: CSS font-family for translator line (empty = sans-serif).
        tr_font_size: Font size in px for translator line (default 72, bumped 78).
        cover_font_faces: Mapping of CSS family name → filename for @font-face injection.
        cover_style: "arabic" (black/gold, centered glyph),
                     "interactive" (black/gold, glyph up),
                     "bilingual" (cream, glyph up).
    """
    import tempfile

    import fitz  # PyMuPDF — lazy import
    from weasyprint import HTML

    # Style presets: (background, glyph_color, text_color, glyph_top)
    # glyph_top: flex centering offset — higher padding = glyph pushed up
    if cover_style == "arabic":
        bg, glyph_color, text_color = "#1A1A1A", "#C5A55A", "#C5A55A"
        glyph_top = True  # centered (no extra top push)
    elif cover_style == "interactive":
        bg, glyph_color, text_color = "#1A1A1A", "#C5A55A", "#C5A55A"
        glyph_top = False  # pushed up for text room
    elif cover_style == "wbw":
        bg, glyph_color, text_color = "#F5F0E8", "#333", "#444"
        glyph_top = False  # pushed up for text room
    else:  # bilingual
        bg, glyph_color, text_color = "#B0B0B0", "#1A1A1A", "#222"
        glyph_top = False  # pushed up for text room

    # Glyph vertical position: centered uses align-items:center,
    # pushed-up uses padding-top to shift glyph into upper portion
    if glyph_top:
        body_align = "align-items: center;"
    else:
        body_align = "align-items: flex-start; padding-top: 200px;"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for filename, data in cover_fonts.items():
            (tmp_path / filename).write_bytes(data)

        # Rewrite relative font URLs to absolute paths for WeasyPrint.
        html_for_image = cover_html.replace(
            "url('fonts/", f"url('file://{tmp_path}/"
        )
        # Build label HTML (injected as a positioned div)
        label_block = ""
        if cover_lines:
            from xml.sax.saxutils import escape as xml_esc

            label_block = '<div class="cover-label">'
            label_block += (
                '<div class="cover-label-ar">'
                + xml_esc(cover_lines[0])
                + "</div>"
            )
            if len(cover_lines) > 1:
                label_block += (
                    '<div class="cover-label-tr">'
                    + xml_esc(cover_lines[1])
                    + "</div>"
                )
            label_block += "</div>"

        # Use a wrapper div for reliable absolute positioning within the page
        wrapper_html = (
            f'<div class="img-cover">'
            f'<div class="img-glyph">&#xE076;</div>'
            f'{label_block}'
            f'</div>'
        )

        # Build @font-face rules for cover-specific fonts (riwayah + translator).
        # cover_font_faces maps CSS family name → filename in cover_fonts dict.
        extra_faces = ""
        for family, filename in (cover_font_faces or {}).items():
            extra_faces += (
                f"\n        @font-face {{"
                f" font-family: '{family}';"
                f" src: url('file://{tmp_path}/{filename}') format('truetype');"
                f" }}"
            )

        image_css = (
            f"{extra_faces}\n" if extra_faces else ""
        ) + (
            "@page { size: 1200px 1600px; margin: 0; }\n"
            "        .cover-wrap { display: none; }\n"
            f"        body {{ margin: 0; padding: 0; background: {bg};"
            f" direction: ltr; }}\n"
            "        body::before { content: none; }\n"
            f"        .img-cover {{ width: 1200px; height: 1600px;"
            f" position: relative; }}\n"
            f"        .img-glyph {{ position: absolute;"
            f" top: 0; left: 0; right: 0;"
            f" {'height: 1200px;' if not glyph_top else 'height: 1600px;'}"
            f" display: flex; align-items: center; justify-content: center;"
            f" font-family: 'quran-common', serif;"
            f" font-size: 600px; color: {glyph_color}; }}\n"
            f"        .cover-label {{ position: absolute;"
            f" {'bottom: 140px;' if glyph_top else 'top: 980px;'}"
            f" left: 60px; right: 60px; text-align: center;"
            f" color: {text_color}; }}\n"
            f"        .cover-label-ar {{ font-family: '{arabic_font_family}', sans-serif;"
            f" font-size: 120px; margin-bottom: 20px; }}\n"
            f"        .cover-label-tr {{ font-family:"
            f" {chr(39) + tr_font_family + chr(39) + ', ' if tr_font_family else ''}"
            f"sans-serif; font-size: {tr_font_size}px; line-height: 1.35;"
            f" overflow-wrap: break-word; word-wrap: break-word; }}"
        )
        # Inject wrapper before </body>
        html_for_image = html_for_image.replace(
            "</body>", f"{wrapper_html}\n</body>"
        )
        html_for_image = html_for_image.replace(
            "</style>", f"  {image_css}\n    </style>"
        )

        pdf_bytes = HTML(string=html_for_image).write_pdf()

    # Rasterise the single-page PDF to PNG.
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    # Scale so the longer dimension is 1600px.
    scale = 1600 / max(page.rect.width, page.rect.height)
    mat = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes


def _build_cover_subtitle(config: BuildConfig) -> str | None:
    """Build the Arabic riwayah subtitle for the cover page."""
    script_info = SCRIPT_LABELS.get(
        "text_uthmani" if config.quran.source == "tanzil" else config.quran.script
    )
    return script_info[1] if script_info else None


def word_meanings_note(config: BuildConfig, mushaf) -> str:
    """What a word-by-word book says about the gaps of its source.

    The source of the word meanings fills the gaps of a language's own list
    with the English meaning and tags each such word; the loader keeps the
    tag and the page sets those meanings in italics. Returns the part for
    the book's description (the text a reading app shows as the book's
    information); an empty string for a book whose meanings are all in the
    language asked for. The pages themselves say it through the italics
    alone: this is the limit of the source's data, and a line on the title
    page made more of it than it is.
    """
    other = (mushaf.metadata or {}).get("word_meanings_other") or {}
    if not other:
        return ""

    def name(code: str) -> str:
        return ENGLISH_LANGUAGE_NAMES.get(code) or code.upper()

    asked = name(config.layout.wbw_gloss_language
                 or (config.translation.language if config.translation else "en"))
    total = (mushaf.metadata or {}).get("word_count") or 0
    count = sum(other.values())
    stand_ins = " and ".join(name(code) for code in sorted(other))
    share = f"{count:,} of {total:,} words"
    return (
        f"{asked} word meanings, in {stand_ins} (set in italics) where the "
        f"source has none ({share})"
    )


def _build_descriptive_title(config: BuildConfig) -> str:
    """Build a descriptive title for OPF metadata.

    Arabic-only:    "القرآن الكريم برواية حفص عن عاصم"
    Bilingual:      "القرآن الكريم برواية حفص عن عاصم · آية بآية · English"
    WBW:            "القرآن الكريم برواية حفص عن عاصم · كلمة بكلمة · Türkçe"
    WBW cross-lang: "القرآن الكريم برواية حفص عن عاصم · كلمة بكلمة · Français · English WBW"
    """
    full_riwayah = _build_cover_subtitle(config) or RIWAYAH_ARABIC.get(
        get_riwayah(config.quran.script), get_riwayah(config.quran.script)
    )
    # "برواية …"/"بالرسم …" labels are prepositional phrases that read as one
    # phrase with the title (canonical mushaf-cover form — the King Fahd
    # Complex covers print "بالرسم العثماني"; owner decision 2026-07-19: the
    # whole SCRIPT_LABELS family is prepositional now). A future bare-noun
    # label would still need the dot separator or the apposition is
    # ungrammatical.
    if full_riwayah.startswith(("برواية", "بالرسم")):
        base = f"{config.book.title} {full_riwayah}"
    else:
        base = f"{config.book.title} · {full_riwayah}"
    if not config.translation:
        # Translation-less layouts still get their layout label — without it
        # the flowing, ayah-per-block, and glosses-only wbw books carry
        # IDENTICAL titles, and there is no creator field to tell them apart
        # in library views.
        if config.layout.structure == "by_surah":
            return f"{base} · آية بآية"
        if config.layout.structure == "wbw":
            gloss = config.layout.wbw_gloss_language or ""
            gloss_name = NATIVE_LANGUAGE_NAMES.get(gloss) or gloss.upper()
            return f"{base} · كلمة بكلمة · {gloss_name} WBW"
        return base
    parts = [base]
    layout_info = LAYOUT_LABELS.get(config.layout.structure)
    if layout_info:
        parts.append(layout_info[1])
    lang_name = (
        config.translation.language_name
        or NATIVE_LANGUAGE_NAMES.get(config.translation.language)
        or config.translation.language.upper()
    )
    # Tafsir-style translation slot: mark the KIND in the title — "English"
    # alone would misrepresent an interpretive tafsir as a translation.
    # Arabic gets the Arabic word (the title is already Arabic; the old
    # fallback produced "AR Tafsir" — fixed with the language-name pass).
    if config.translation.is_tafsir_style:
        lang_name = ("تفسير" if config.translation.language == "ar"
                     else f"{lang_name} Tafsir")
    parts.append(lang_name)
    # Translator deliberately NOT in the title (owner decision 2026-07-06):
    # it lives in dc:creator only ("Translator & Tafsir" ampersand form) —
    # author is visible in most views and the cover carries it prominently;
    # duplicating it in the title is noise.
    # Cross-language WBW indicator
    if config.layout.structure in ("wbw", "wbw_popup") and config.layout.wbw_gloss_language:
        gloss = config.layout.wbw_gloss_language
        if gloss != config.translation.language:
            gloss_name = (
                NATIVE_LANGUAGE_NAMES.get(gloss)
                or gloss.upper()
            )
            parts.append(f"{gloss_name} WBW")
    return " · ".join(parts)


# An ayah's text that ends in a box of its own: the overlined words of
# prostration in the IndoPak text (the span the loader writes; inside it
# only text and the spans that hold private-use glyphs).
_FINAL_BOX_RE = re.compile(
    r'<span class="sajdah">(?:[^<]|<span dir="rtl">[^<]*</span>)*</span>$'
)


def _final_box(text: str) -> tuple[str, str]:
    """Split an ayah's text into what comes before a final box, and the box.

    The templates wrap such a box together with the ayah's mark, so that a
    reading app cannot break the line between the two. No box: (text, "").
    """
    m = _FINAL_BOX_RE.search(text)
    if not m:
        return text, ""
    return text[: m.start()], m.group(0)


def _create_jinja_env() -> jinja2.Environment:
    """Create a Jinja2 environment with the templates directory."""
    templates_dir = Path(__file__).parent.parent / "templates"
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(templates_dir)),
        autoescape=False,  # XHTML templates handle their own escaping
    )
    env.filters["arabic_numerals"] = _arabic_numerals
    env.filters["final_box"] = _final_box
    return env


def _render_stylesheet(values: dict[str, str]) -> str:
    """Render the book's stylesheet from its template.

    A value the template names and the builder does not pass is an error,
    not an empty string in the book.
    """
    templates_dir = Path(__file__).parent.parent / "templates"
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(templates_dir)),
        autoescape=False,
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
    )
    return env.get_template("styles/base.css.j2").render(**values)


_COVER_FONT_DIR = Path(__file__).parent.parent.parent.parent / "fonts" / "cover"


def cover_font_files(config: BuildConfig) -> dict[str, bytes]:
    """The font files the cover picture is drawn with, beside the book's
    own fonts: the full font of the riwayah line, and the font of the
    translator line for the book's language. {file name: bytes}, from
    fonts/cover/, which the repository carries (the same files on every
    machine). A missing file stops the book here, with the reason."""
    riwayah_font_info = FONTS[COVER_RIWAYAH_FONT_KEY]
    found = {riwayah_font_info.filename:
             (_COVER_FONT_DIR / riwayah_font_info.filename).read_bytes()}
    tr_lang = config.translation.language if config.translation else ""
    if tr_lang in _COVER_FONTS:
        tr_filename, _family = _COVER_FONTS[tr_lang]
        tr_font_path = _COVER_FONT_DIR / tr_filename
        if not tr_font_path.exists():
            raise click.ClickException(
                f"Cover font missing: {tr_font_path} — "
                f"cover text for '{tr_lang}' would render as tofu in CI"
            )
        found[tr_filename] = tr_font_path.read_bytes()
    elif tr_lang not in _ARABIC_SCRIPT_LANGS:
        default_filename, _family = _COVER_FONT_DEFAULT
        default_path = _COVER_FONT_DIR / default_filename
        if not default_path.exists():
            raise click.ClickException(
                f"Default cover font missing: {default_path}"
            )
        found[default_filename] = default_path.read_bytes()
    return found


def render_cover_png(
    config: BuildConfig,
    font_bytes: bytes,
    basmala_font_bytes: bytes,
    cover_html: str,
    version: str | None = None,
    cover_files: dict[str, bytes] | None = None,
) -> bytes:
    """Render the PNG cover image for a given config.

    Args:
        config: Build configuration.
        font_bytes: Primary Arabic font bytes (already loaded).
        basmala_font_bytes: quran-common font bytes (**already subsetted**).
        cover_html: Rendered cover.xhtml.j2 HTML string.
        version: Optional version string (unused in PNG, kept for parity).
        cover_files: The cover's own font files as gathered for the book
            (`cover_font_files`); read here when not given.

    Returns:
        PNG image bytes.
    """
    _font_info = FONTS.get(config.font.arabic) or FONTS[SYMBOL_FONT_KEY]
    layout = config.layout.structure
    is_bilingual = config.translation is not None

    cover_fonts: dict[str, bytes] = {_font_info.filename: font_bytes}
    cover_fonts[FONTS[BASMALA_FONT_KEY].filename] = basmala_font_bytes
    # The cover's own font files, as gathered (a file that is missing
    # stopped the book there, with the reason).
    if cover_files is None:
        cover_files = cover_font_files(config)

    # Full Scheherazade for the riwayah line, from fonts/cover/ (not the
    # subsetted symbol version bundled in the EPUB).
    riwayah_font_info = FONTS[COVER_RIWAYAH_FONT_KEY]
    riwayah_font_path = _COVER_FONT_DIR / riwayah_font_info.filename
    riwayah_font_bytes = cover_files[riwayah_font_info.filename]
    cover_fonts[riwayah_font_info.filename] = riwayah_font_bytes
    cover_font_faces: dict[str, str] = {
        riwayah_font_info.family: riwayah_font_info.filename,
    }

    # The per-language cover font for the translator line
    tr_lang = config.translation.language if config.translation else ""
    tr_font_family = ""
    tr_font_size = _COVER_TR_BASE_SIZE
    if tr_lang in _COVER_FONTS:
        tr_filename, tr_font_family = _COVER_FONTS[tr_lang]
        tr_font_path = _COVER_FONT_DIR / tr_filename
        cover_fonts[tr_filename] = cover_files[tr_filename]
        cover_font_faces[tr_font_family] = tr_filename
        click.echo(f"  Cover font: {tr_font_path} ({tr_font_family})")
    elif tr_lang in _ARABIC_SCRIPT_LANGS:
        # Use Scheherazade (already loaded for riwayah)
        tr_font_family = riwayah_font_info.family
        click.echo(f"  Cover font: {riwayah_font_path} ({tr_font_family}, Arabic-script)")
    else:
        # Latin/Cyrillic: Noto Sans as the default
        default_filename, tr_font_family = _COVER_FONT_DEFAULT
        default_path = _COVER_FONT_DIR / default_filename
        cover_fonts[default_filename] = cover_files[default_filename]
        cover_font_faces[tr_font_family] = default_filename
        click.echo(f"  Cover font: {default_path} ({tr_font_family}, default)")

    # Apply font size bump for languages with smaller apparent size
    if tr_lang and is_bumped_language(tr_lang):
        tr_font_size = _COVER_TR_BUMPED_SIZE

    # Build cover lines and style for PNG
    subtitle = _build_cover_subtitle(config)
    riwayah = get_riwayah(config.quran.script)
    riwayah_ar = RIWAYAH_ARABIC.get(riwayah, riwayah)
    full_riwayah = subtitle or riwayah_ar
    if is_bilingual:
        lang_name = (
            config.translation.language_name
            or NATIVE_LANGUAGE_NAMES.get(config.translation.language)
            or config.translation.language.upper()
        )
        trans_label = config.translation.display_name
        if config.translation.is_tafsir_style:
            trans_label += " (tafsir)"
        label_parts = [lang_name, trans_label]
        if config.tafsir:
            label_parts.append(config.tafsir.display_name)
        translator_line = " · ".join(label_parts)
        cover_lines: list[str] = [full_riwayah, translator_line]
        if layout in ("wbw", "wbw_popup"):
            cover_style = "wbw"
        elif layout in ("interactive_inline", "ayah_popup"):
            cover_style = "interactive"
        else:
            cover_style = "bilingual"
    else:
        cover_lines = [full_riwayah]
        cover_style = "arabic"
        # Arabic-only ayah-per-block: label the layout on the cover — the
        # black Arabic cover otherwise shows the riwayah only and the flowing
        # and ayah-by-ayah books become indistinguishable. The second label
        # line renders in tr_font_family (Noto Sans here — no Arabic glyphs),
        # so point it at the Scheherazade already loaded for the riwayah line.
        # Two label lines crowd the centered glyph, so the glyph is pushed up
        # like every translated edition ("interactive" = the same black/gold
        # preset, raised glyph); the centered glyph stays the flowing
        # Arabic-only signature (owner call 2026-07-19).
        if layout == "by_surah":
            cover_lines.append("آية بآية")
            tr_font_family = riwayah_font_info.family
            cover_style = "interactive"
        elif layout == "wbw":
            # Glosses-only wbw stays in the cream wbw cover family; the
            # gloss language is disclosed on the label line (title parity).
            gloss = config.layout.wbw_gloss_language or ""
            gloss_name = NATIVE_LANGUAGE_NAMES.get(gloss) or gloss.upper()
            cover_lines.append(f"كلمة بكلمة · {gloss_name} WBW")
            tr_font_family = riwayah_font_info.family
            cover_style = "wbw"

    return _render_cover_image(
        cover_html, cover_fonts, cover_lines=cover_lines, cover_style=cover_style,
        arabic_font_family=riwayah_font_info.family,
        tr_font_family=tr_font_family,
        tr_font_size=tr_font_size,
        cover_font_faces=cover_font_faces,
    )


def _render_package_opf(
    config: BuildConfig,
    chapter_items: list[tuple[str, str]],
    font_filenames: list[str],
    descriptive_title: str,
    meanings_note: str = "",
) -> str:
    """Render the OPF package document.

    Args:
        chapter_items: list of (id, href) pairs for chapter manifest/spine entries.
        font_filenames: list of font filenames to include in manifest.
    """
    # Stable UUID — same config always produces same identifier
    book_id = str(uuid.uuid5(_NAMESPACE, config.output_filename))
    epoch = _reproducible_epoch()
    modified_dt = (
        datetime.fromtimestamp(epoch, timezone.utc)
        if epoch is not None else datetime.now(timezone.utc)
    )
    modified = modified_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    version = _get_version()

    manifest_items = []
    spine_items = []

    # Navigation document
    manifest_items.append(
        '<item id="toc" href="toc.xhtml" '
        'media-type="application/xhtml+xml" properties="nav"/>'
    )

    # Cover image (for library/cover browsers)
    manifest_items.append(
        '<item id="cover-image" href="cover.png" '
        'media-type="image/png" properties="cover-image"/>'
    )

    # Cover page (reading order)
    manifest_items.append(
        '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>'
    )
    spine_items.append('<itemref idref="cover"/>')

    # TOC in spine (visible as readable page, not just nav menu)
    spine_items.append('<itemref idref="toc"/>')

    # Chapters (+ endnotes as non-linear). The mark linear="no" on the notes
    # file is read from outside: the KOReader plugin looks for an entry of
    # the reading order with that mark to know that a book has notes (it
    # then keeps them out of the page count of a new book). Keep its form.
    for item_id, href in chapter_items:
        manifest_items.append(
            f'<item id="{item_id}" href="{href}" '
            f'media-type="application/xhtml+xml"/>'
        )
        if item_id == "endnotes":
            spine_items.append(f'<itemref idref="{item_id}" linear="no"/>')
        else:
            spine_items.append(f'<itemref idref="{item_id}"/>')

    # Stylesheet
    manifest_items.append(
        '<item id="css" href="styles/base.css" media-type="text/css"/>'
    )

    # Fonts
    for i, filename in enumerate(font_filenames):
        font_id = "font-arabic" if i == 0 else f"font-symbol-{i}"
        manifest_items.append(
            f'<item id="{font_id}" href="fonts/{filename}" '
            f'media-type="font/ttf"/>'
        )

    # Add translation language if bilingual
    extra_lang = ""
    if config.translation:
        extra_lang = f"\n    <dc:language>{config.translation.language}</dc:language>"

    # Translator as dc:creator (only for translated variants)
    creator_line = ""
    if config.translation:
        creator_name = config.translation.display_name
        if config.tafsir:
            creator_name += f" & {config.tafsir.display_name}"
        creator_line = f"\n    <dc:creator>{xml_escape(creator_name)}</dc:creator>"

    # Build description — includes layout type for disambiguation
    riwayah = get_riwayah(config.quran.script)
    layout_info = LAYOUT_LABELS.get(config.layout.structure)
    layout_en = layout_info[0] if layout_info else config.layout.structure
    # Each riwayah has a specific teacher (qari) in the chain of transmission.
    _RIWAYAH_TEACHER = {
        "hafs": "'Asim", "shubah": "'Asim",
        "warsh": "Nafi'", "qalun": "Nafi'",
        "doori": "Abu 'Amr", "soosi": "Abu 'Amr",
        "bazzi": "Ibn Kathir", "qunbul": "Ibn Kathir",
    }
    teacher = _RIWAYAH_TEACHER.get(riwayah, "'Asim")
    desc_parts = [f"Riwayat {riwayah.title()} 'an {teacher}"]
    desc_parts.append(layout_en)
    is_kfgqpc = config.quran.source == "kfgqpc"
    if is_kfgqpc:
        desc_parts.append("KFGQPC digital page layout (604 pages)")
    elif config.quran.script.startswith("text_indopak"):
        # Real subcontinent grid via QUL mushaf layout #12 (indopak_pages).
        desc_parts.append(
            "Indopak 15-line Mushaf (Qudratullah) page references (610 pages)"
        )
    else:
        desc_parts.append("Madinah Mushaf (1405 AH) page references (604 pages)")
    if config.translation:
        if config.translation.is_tafsir_style:
            desc_parts.append(
                f"{config.translation.display_name} ayah-by-ayah tafsir "
                f"({config.translation.language.upper()}) — interpretive "
                "paraphrase with embedded commentary, not a literal translation"
            )
        else:
            desc_parts.append(
                f"{config.translation.display_name} translation ({config.translation.language.upper()})"
            )
    if config.tafsir:
        desc_parts.append(
            f"{config.tafsir.display_name} tafsir popup ({config.tafsir.language.upper()})"
        )
    if meanings_note:
        # a word-by-word book whose source has gaps says so here as well
        desc_parts.append(meanings_note)
    description = ", ".join(desc_parts)

    return f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"
         unique-identifier="bookid" xml:lang="{config.book.language}" dir="rtl"
         prefix="quran: https://github.com/zeeyado/quran-ebook#">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:{book_id}</dc:identifier>
    <dc:identifier>{IDENTITY_PREFIX}{config.variant_id}</dc:identifier>
    <dc:title>{xml_escape(descriptive_title)}</dc:title>
    <dc:language>{config.book.language}</dc:language>{extra_lang}
    <dc:description>{xml_escape(description)}</dc:description>{creator_line}
    <dc:publisher>quran-ebook</dc:publisher>
    <dc:subject>Quran</dc:subject>
    <meta property="quran:variant">{config.variant_id}</meta>
    <meta property="quran:status">{config.output.status}</meta>
    <dc:rights>{xml_escape(source_credits(config, font_filenames))}</dc:rights>
    <meta property="dcterms:modified">{modified}</meta>
    <meta name="generator" content="quran-ebook {version}"/>
    <meta name="primary-writing-mode" content="horizontal-rl"/>
    <meta name="cover" content="cover-image"/>
  </metadata>
  <manifest>
    {"".join(f"    {item}" + chr(10) for item in manifest_items)}  </manifest>
  <spine page-progression-direction="rtl">
    {"".join(f"    {item}" + chr(10) for item in spine_items)}  </spine>
</package>
"""


def _render_container_xml() -> str:
    return """<?xml version="1.0" encoding="utf-8"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles>
    <rootfile full-path="OEBPS/package.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""


def _render_ibooks_options() -> str:
    return """<?xml version="1.0" encoding="utf-8"?>
<display_options>
  <platform name="*">
    <option name="specified-fonts">true</option>
  </platform>
</display_options>
"""


def _assemble_epub(files: dict[str, bytes]) -> bytes:
    """Assemble an EPUB zip archive.

    The EPUB spec requires:
    - mimetype must be the first entry
    - mimetype must be stored uncompressed (ZIP_STORED)
    - mimetype must have no extra field (byte offset 0 for the content after the local header)
    """
    epoch = _reproducible_epoch()
    pinned_dt = (
        datetime.fromtimestamp(epoch, timezone.utc).timetuple()[:6]
        if epoch is not None else None
    )

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # mimetype MUST be first, uncompressed, no extra field
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        info.extra = b""
        zf.writestr(info, "application/epub+zip")

        # Everything else, deflated. Pinned entry times when reproducible
        # (external_attr matches writestr's 0o600 default for str names).
        for path, content in files.items():
            if pinned_dt is not None:
                info = zipfile.ZipInfo(path, date_time=pinned_dt)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                zf.writestr(info, content)
            else:
                zf.writestr(path, content)

    return buf.getvalue()



_MARKUP_RE = re.compile(r"<[^>]*>|&[#\w]+;")


def _script_direction(samples, fallback: str) -> str:
    """Return "rtl" or "ltr" for some text, judged by its own letters.

    Counts strong right-to-left letters (Arabic, Hebrew, Thaana, N'Ko)
    against strong left-to-right ones, markup stripped, and returns the
    majority. ``fallback`` answers for text that has no letters at all.
    """
    rtl = ltr = 0
    for text in samples:
        if not text:
            continue
        for ch in _MARKUP_RE.sub(" ", text):
            bidi = unicodedata.bidirectional(ch)
            if bidi in ("R", "AL"):
                rtl += 1
            elif bidi == "L":
                ltr += 1
        if rtl + ltr >= 5000:
            break
    if rtl + ltr == 0:
        return fallback
    return "rtl" if rtl > ltr else "ltr"


def _secondary_samples(mushaf: Mushaf, kind: str):
    """Yield the book's own secondary text of one kind, in reading order."""
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if kind == "translation":
                yield ayah.translation
            elif kind == "tafsir":
                yield ayah.tafsir
            elif kind == "gloss":
                for word in ayah.words:
                    yield word.translation


def _secondary_direction(mushaf: Mushaf, kind: str, lang: str | None) -> str | None:
    """Direction of this book's translation, tafsir or gloss blocks.

    The text decides, not the language code. The Quran.com language list
    has no entry for Arabic, so an Arabic tafsir used to come out
    left-to-right with every full stop at the wrong end of its line; it is
    also wrong for Sindhi, Dhivehi and Kashmiri, and no list can know that
    an edition of a right-to-left language is written in Latin letters.
    The list (get_language_direction) remains the fallback for a block
    without letters. ``kind`` is "translation", "tafsir" or "gloss".
    """
    if not lang:
        return None
    listed = get_language_direction(lang)
    found = _script_direction(_secondary_samples(mushaf, kind), listed)
    if found != listed:
        click.echo(
            f"  Direction: the {kind} text ({lang}) is written {found}; "
            f"the language list says {listed}. Using {found}."
        )
    return found


@dataclass
class Gathered:
    """What a book takes from outside the builder's own code and templates:
    its data, loaded and repaired the way the book gets it, and its font
    files as the builder gets them.

    `build_epub` makes the book from this and from the config (the pages
    of a QCF book's per-page fonts are named here and read where they are
    embedded; the cover picture is drawn with the machine's own text
    libraries). The record of what a book is made of (quran_ebook.made_of)
    is taken from the very same object, so it cannot name another state
    than the one the book was made from, and it can be taken without
    making the book.
    """
    mushaf: Mushaf
    # role -> the whole font file: primary, symbol, basmala, header_label,
    # and surah_name where the book carries the calligraphic names
    fonts: dict[str, bytes] = field(default_factory=dict)
    # role -> the file name the book carries it under
    font_names: dict[str, str] = field(default_factory=dict)
    # QCF only: the per-page fonts (page -> path)
    qcf_font_paths: dict[int, Path] = field(default_factory=dict)
    # the cover picture's own font files (file name -> bytes)
    cover_fonts: dict[str, bytes] = field(default_factory=dict)
    # the direction of the book's second texts, each decided from the text
    # itself with the source's list of languages as the fallback:
    # "translation", "tafsir", "gloss" -> "ltr" or "rtl"
    directions: dict[str, str | None] = field(default_factory=dict)


def _uses_glyph_fonts(config: BuildConfig) -> bool:
    """Whether the ornament fonts go with this book's Quran text: the drawn
    basmala and the calligraphic surah names. Not for the scripts without
    Naskh glyph font compatibility (KFGQPC non-Hafs, IndoPak Nastaleeq),
    which write both in the Quran font."""
    return script_uses_glyph_fonts(config.quran.script) and config.quran.source != "kfgqpc"


def gather_book(config: BuildConfig) -> Gathered:
    """Everything a book takes from outside the builder: steps 1 to 4 of a
    build (the data loaded, checked and gated; the font files read; the
    direction of the second texts decided). Makes no book. In a build that
    may fetch, a text that is not in the cache is fetched and kept there,
    as before; an offline build writes nothing here."""
    # Fail fast: an unmapped script/font/structure must die HERE with a clear
    # message, not with a KeyError after the full 114-surah fetch (the OPF
    # stamp at the end evaluates variant_id unconditionally).
    _ = config.variant_id
    # 1. Load Quran data
    source = config.quran.source
    script = config.quran.script
    translation_id = config.translation.resource_id if config.translation else None
    translation_language = config.translation.language if config.translation else None
    translation_source = config.translation.source if config.translation else "quran_api"
    translation_edition = config.translation.edition if config.translation else ""
    layout = config.layout.structure
    # WBW layout needs word-level data; use explicit gloss language, translation language, or English
    wbw_language = None
    if layout in ("wbw", "wbw_popup"):
        wbw_language = (
            config.layout.wbw_gloss_language
            or (config.translation.language if config.translation else "en")
        )
    if source == "quran_api":
        mushaf = load_quran_api(
            script,
            translation_id=translation_id,
            translation_language=translation_language,
            translation_source=translation_source,
            translation_edition=translation_edition,
            wbw_language=wbw_language,
        )
    elif source == "kfgqpc":
        riwayah = config.quran.script.removeprefix("qpc_uthmani_")
        mushaf = load_quran_kfgqpc(riwayah)
        if config.translation:
            if riwayah == "warsh":
                # Translations are Hafs-keyed (whatever their source);
                # remap through the verified alignment table
                # (data/hafs_warsh_alignment.json)
                from ..data.alignment import attach_translations_via_alignment
                attach_translations_via_alignment(
                    mushaf, translation_id,
                    source=translation_source, edition=translation_edition,
                    language=translation_language,
                )
            else:
                raise ValueError(
                    "kfgqpc source with translation is only wired for warsh "
                    "(Hafs translated builds use the quran_api source)"
                )
    elif source == "qcf":
        mushaf = load_quran_qcf(
            script,
            translation_id=translation_id,
            translation_language=translation_language,
            translation_source=translation_source,
            translation_edition=translation_edition,
        )
    elif source == "qul_tajweed":
        from ..data.qul_tajweed import load_quran_qul_tajweed
        mushaf = load_quran_qul_tajweed()
    elif source == "tanzil":
        if translation_id:
            raise ValueError("Translation support requires quran_api source, not tanzil")
        quran_type = "uthmani" if "uthmani" in script else "simple"
        mushaf = load_quran_tanzil(quran_type)
    else:
        raise ValueError(f"Unknown data source: {source}")

    # 2. Validate loaded data
    validate_and_report(mushaf)
    # 2a. The division of the thirty parts that this book's script takes
    apply_juz_division(mushaf)

    # 2b. Load tafsir data if configured (bilingual+interactive / wbw popups)
    if config.tafsir:
        if source == "kfgqpc" and config.quran.script.endswith("warsh"):
            # Tafsir is Hafs-keyed like every translation — remap through
            # the same alignment table (data/hafs_warsh_alignment.json)
            _load_tafsir_into_mushaf_warsh(mushaf, config.tafsir)
        else:
            _load_tafsir_into_mushaf(mushaf, config.tafsir)

    # 2c. The texts this book has just been given, against the list of
    # checked texts (reads only; a text that may not ship stops the book)
    text_gate.check_book(config, mushaf, echo=click.echo)

    # 3. Compute page markers (before rendering templates)
    _compute_page_markers(mushaf)

    # 4. The font files (primary + symbol + basmala + the header's labels,
    # and the calligraphic surah names where the book carries them), each
    # whole, as the builder gets it
    assets_fonts = Path(__file__).parent.parent / "assets" / "fonts"
    fonts: dict[str, bytes] = {}
    font_names: dict[str, str] = {}
    qcf_font_paths: dict[int, Path] = {}
    if config.font.arabic.startswith("qcf_"):
        qcf_font_paths = get_qcf_font_paths(config.font.arabic)
        # Scheherazade as a stand-in "primary font" for non-glyph text (headers, etc.)
        font_names["primary"] = FONTS[SYMBOL_FONT_KEY].filename
        fonts["primary"] = get_font_path(SYMBOL_FONT_KEY).read_bytes()
    else:
        font_names["primary"] = FONTS[config.font.arabic].filename
        # the file from its source, with the changes the font registry declares
        fonts["primary"] = get_font_bytes(config.font.arabic)
    font_names["symbol"] = FONTS[SYMBOL_FONT_KEY].filename
    fonts["symbol"] = get_font_path(SYMBOL_FONT_KEY).read_bytes()
    font_names["basmala"] = FONTS[BASMALA_FONT_KEY].filename
    fonts["basmala"] = (assets_fonts / font_names["basmala"]).read_bytes()
    font_names["header_label"] = FONTS[HEADER_LABEL_FONT_KEY].filename
    fonts["header_label"] = get_font_path(HEADER_LABEL_FONT_KEY).read_bytes()
    if _uses_glyph_fonts(config):
        font_names["surah_name"] = FONTS[SURAH_NAME_FONT_KEY].filename
        fonts["surah_name"] = (assets_fonts / font_names["surah_name"]).read_bytes()

    # 4b. The direction of the translation, the tafsir and the word
    # meanings (it asks the source's list of languages: a read of data, so
    # it is done here and not while the pages are rendered)
    directions: dict[str, str | None] = {}
    if config.translation:
        directions["translation"] = _secondary_direction(
            mushaf, "translation", config.translation.language)
    if config.tafsir:
        directions["tafsir"] = _secondary_direction(mushaf, "tafsir", config.tafsir.language)
    if layout in ("wbw", "wbw_popup"):
        gloss_language = config.layout.wbw_gloss_language or (
            config.translation.language if config.translation else None)
        if gloss_language:
            directions["gloss"] = _secondary_direction(mushaf, "gloss", gloss_language)

    return Gathered(
        mushaf=mushaf, fonts=fonts, font_names=font_names,
        qcf_font_paths=qcf_font_paths, cover_fonts=cover_font_files(config),
        directions=directions,
    )


def build_epub(config: BuildConfig) -> Path:
    """Build a complete EPUB from the given configuration.

    Returns the path to the generated EPUB file.
    """
    gathered = gather_book(config)
    mushaf = gathered.mushaf

    # 4. The fonts, as gathered; the three that carry a fixed set of
    # characters are cut down to it
    is_qcf = config.font.arabic.startswith("qcf_")
    qcf_font_paths = gathered.qcf_font_paths
    font_info = FONTS[SYMBOL_FONT_KEY] if is_qcf else FONTS[config.font.arabic]
    font_bytes = gathered.fonts["primary"]

    symbol_font_info = FONTS[SYMBOL_FONT_KEY]
    symbol_font_bytes = gathered.fonts["symbol"]
    symbol_full_size = len(symbol_font_bytes)
    symbol_font_bytes = _subset_font(symbol_font_bytes, _SYMBOL_FONT_CODEPOINTS)
    click.echo(
        f"  Font subset: {symbol_font_info.family} "
        f"{symbol_full_size:,} → {len(symbol_font_bytes):,} bytes"
    )

    basmala_font_info = FONTS[BASMALA_FONT_KEY]
    basmala_font_bytes = gathered.fonts["basmala"]
    basmala_full_size = len(basmala_font_bytes)
    basmala_font_bytes = _subset_font(basmala_font_bytes, _BASMALA_FONT_CODEPOINTS)
    click.echo(
        f"  Font subset: {basmala_font_info.family} "
        f"{basmala_full_size:,} → {len(basmala_font_bytes):,} bytes"
    )

    header_label_font_info = FONTS[HEADER_LABEL_FONT_KEY]
    header_label_font_bytes = gathered.fonts["header_label"]
    header_label_full_size = len(header_label_font_bytes)
    header_label_font_bytes = _subset_font(
        header_label_font_bytes, _HEADER_LABEL_CODEPOINTS
    )
    click.echo(
        f"  Font subset: {header_label_font_info.family} "
        f"{header_label_full_size:,} → {len(header_label_font_bytes):,} bytes"
    )

    surah_name_font_info = FONTS[SURAH_NAME_FONT_KEY]
    # only where the book carries the calligraphic names (see below)
    surah_name_font_bytes = gathered.fonts.get("surah_name", b"")

    # 5. Render the stylesheet: one template, the values that differ between
    # scripts, fonts and languages passed in.
    # For scripts without Naskh glyph font compatibility (KFGQPC non-Hafs,
    # IndoPak Nastaleeq), render basmala with primary font (no U+FDFD ligature).
    _use_glyphs = _uses_glyph_fonts(config)
    translation_sizes = get_translation_sizes(
        config.translation.language if config.translation else None
    )
    mark_look = get_mark_look(config.font.arabic, ornament_fonts=_use_glyphs)
    # A book carries the fonts it uses, and its stylesheet names no other.
    # The calligraphic surah names: only where they go with the Quran text.
    # The font of the two labels beside the name: in every book, as every
    # book's surahs have the framed header.
    uses_name_font = _use_glyphs
    css_values = {
        "font_family": font_info.family,
        "font_filename": font_info.filename,
        "symbol_font_family": symbol_font_info.family,
        "symbol_font_filename": symbol_font_info.filename,
        "basmala_font_family": basmala_font_info.family,
        "basmala_font_filename": basmala_font_info.filename,
        "header_label_font_family": header_label_font_info.family,
        "header_label_font_filename": header_label_font_info.filename,
        "surah_name_font_family": surah_name_font_info.family,
        "surah_name_font_filename": surah_name_font_info.filename,
        # The basmala and the surah name: the ornament and the calligraphic
        # name where those fonts go with the Quran text, else the Quran font.
        "basmala_css_family": basmala_font_info.family if _use_glyphs else font_info.family,
        "surah_name_css_family": surah_name_font_info.family if _use_glyphs else font_info.family,
        # The name's size and line: a drawn name is 2.52 of the reader's
        # text size, a written one 2.34.
        "surah_name_size": "2.52em" if _use_glyphs else "2.34em",
        "surah_name_line_height": "1" if _use_glyphs else "1.2",
        # The ayah number and the hizb sign: sized per Quran font (the table
        # FONT_MARKS in config/registry.py, with the measured heights).
        "ayah_number_size": mark_look.number_size,
        "hizb_font_family": (
            symbol_font_info.family if mark_look.hizb_font == "symbol" else font_info.family
        ),
        "hizb_font_size": mark_look.hizb_size,
        "wbw_mark_room": mark_look.wbw_mark_room,
        "translation_size": translation_sizes.block,
        "note_size": translation_sizes.in_note,
        "wbw_gloss_font_size": translation_sizes.word_meaning,
        # whether this book holds word meanings in another language than
        # its own (the stylesheet then carries the rule that marks them)
        "wbw_other_meanings": bool((mushaf.metadata or {}).get("word_meanings_other")),
        # Ayah-block alignment (layout.ayah_align): center is the historical
        # default; justify adds text-align-last so the final line sits right.
        "uses_basmala_font": _use_glyphs,
        "uses_name_font": uses_name_font,
        "ayah_text_align_css": {
            "center": "text-align: center;",
            "right": "text-align: right;",
            "justify": "text-align: justify;\n    text-align-last: right;",
        }[config.layout.ayah_align],
    }
    css_text = _render_stylesheet(css_values)

    # 5b. QCF per-page font CSS (604 @font-face rules + per-page classes)
    if is_qcf:
        qcf_css = _generate_qcf_css(config.font.arabic)
        css_text += "\n" + qcf_css

    # 6. Render XHTML files
    env = _create_jinja_env()
    # Scripts without Naskh glyph font compatibility (KFGQPC non-Hafs,
    # IndoPak Nastaleeq) fall back to plain Arabic text in the primary font.
    env.globals["use_glyph_fonts"] = _use_glyphs
    # IndoPak text has built-in ayah markers (PUA glyphs from the font).
    # Don't render our own ayah number digits on top of them. (WBW included:
    # its marker stack renders ayah.ayah_marker — the real medallion cluster
    # from the verse text — via the template's elif branch.)
    env.globals["render_ayah_numbers"] = not config.quran.script.startswith("text_indopak")
    layout = config.layout.structure

    cover_template = env.get_template("cover.xhtml.j2")
    toc_template = env.get_template("toc.xhtml.j2")

    files: dict[str, bytes] = {}

    # META-INF
    files["META-INF/container.xml"] = _render_container_xml().encode("utf-8")
    files["META-INF/com.apple.ibooks.display-options.xml"] = (
        _render_ibooks_options().encode("utf-8")
    )

    # Cover
    is_bilingual = config.translation is not None
    subtitle = _build_cover_subtitle(config)
    translation_label = None
    if is_bilingual:
        lang_name = (
            config.translation.language_name
            or NATIVE_LANGUAGE_NAMES.get(config.translation.language)
            or config.translation.language.upper()
        )
        trans_label = config.translation.display_name
        if config.translation.is_tafsir_style:
            trans_label += " (tafsir)"
        label_parts = [lang_name, trans_label]
        if config.tafsir:
            label_parts.append(config.tafsir.display_name)
        translation_label = xml_escape(" · ".join(label_parts))
    # Layout descriptor for cover — only when translation exists
    # (distinguishes bilingual آية بآية from interactive نص مستمر)
    layout_descriptor = None
    if config.translation:
        layout_info = LAYOUT_LABELS.get(layout)
        if layout_info:
            layout_descriptor = layout_info[1]
    elif layout in ("by_surah", "wbw"):
        # Translation-less by_surah/wbw: same disambiguation as title/PNG —
        # the flowing book's inside cover otherwise looks identical.
        layout_descriptor = LAYOUT_LABELS[layout][1]

    cover_html = cover_template.render(
        title=config.book.title,
        subtitle=subtitle,
        font_family=font_info.family,
        font_filename=font_info.filename,
        cover_font_family=basmala_font_info.family,
        cover_font_filename=basmala_font_info.filename,
        symbol_font_family=symbol_font_info.family,
        symbol_font_filename=symbol_font_info.filename,
        translation_label=translation_label,
        layout_descriptor=layout_descriptor,
        version=_get_version(),
    )
    files["OEBPS/cover.xhtml"] = cover_html.encode("utf-8")

    # Cover image for library/cover browsers
    click.echo("Rendering cover image...")
    cover_png = render_cover_png(config, font_bytes, basmala_font_bytes, cover_html,
                                 cover_files=gathered.cover_fonts)
    files["OEBPS/cover.png"] = cover_png
    click.echo(f"  Cover image: {len(cover_png):,} bytes")

    # Chapters + TOC (layout-dependent)
    # Glyph-font-compatible scripts: use U+FDFD ornamental basmala from quran-common.
    # Others (KFGQPC non-Hafs, IndoPak Nastaleeq): use actual basmala text from
    # Al-Fatiha 1:1 (quran_api) or S27:30 (kfgqpc), rendered in primary font.
    if _use_glyphs:
        bismillah = "\uFDFD"
    else:
        bismillah = mushaf.bismillah_text
    if layout == "qcf_interactive":
        if not config.translation:
            raise ValueError("qcf_interactive layout requires a translation config")
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_qcf_interactive(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "qcf_by_surah":
        if not config.translation:
            raise ValueError("qcf_by_surah layout requires a translation config")
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_qcf_bilingual(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "qcf_fixed":
        chapter_items, href_fn, page_href_fn, chapter_href = _build_qcf_fixed(
            env, mushaf, files, bismillah
        )
    elif layout == "qcf_fixed_interactive":
        if not config.translation:
            raise ValueError("qcf_fixed_interactive layout requires a translation config")
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_qcf_fixed_interactive(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "qcf_inline":
        chapter_items, href_fn, page_href_fn, chapter_href = _build_qcf(
            env, mushaf, files, bismillah
        )
    elif layout in ("wbw", "wbw_popup"):
        # Glosses-only wbw (no translation paragraph) is allowed when the
        # gloss language is explicit — word data needs a language to fetch.
        if layout == "wbw_popup" and not config.translation:
            raise ValueError(
                "wbw_popup layout requires a translation config — the "
                "translation IS the popup content (use wbw for glosses-only)"
            )
        if not config.translation and not config.layout.wbw_gloss_language:
            raise ValueError(
                "wbw layout requires a translation config or an explicit "
                "wbw_gloss_language (glosses-only wbw)"
            )
        wbw_gloss_lang = config.layout.wbw_gloss_language or config.translation.language
        wbw_gloss_dir = gathered.directions.get("gloss")
        translation_lang = config.translation.language if config.translation else None
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_wbw(
            env, mushaf, files, bismillah, config,
            wbw_gloss_lang, wbw_gloss_dir,
            translation_lang, translation_dir,
            translation_popup=(layout == "wbw_popup"),
            tafsir_dir=gathered.directions.get("tafsir"),
        )
    elif layout == "ayah_popup":
        if not config.translation:
            raise ValueError("ayah_popup layout requires a translation config")
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_ayah_interactive(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "interactive_inline":
        if not config.translation:
            raise ValueError("interactive_inline layout requires a translation config")
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_interactive(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "bilingual_interactive":
        if not config.translation:
            raise ValueError("bilingual_interactive layout requires a translation config")
        if not config.tafsir:
            raise ValueError("bilingual_interactive layout requires a tafsir config")
        translation_dir = gathered.directions.get("translation")
        tafsir_dir = gathered.directions.get("tafsir")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_bilingual_interactive(
            env, mushaf, files, bismillah,
            config.translation.language, translation_dir,
            config.tafsir.language, tafsir_dir,
        )
    elif config.translation:
        translation_dir = gathered.directions.get("translation")
        chapter_items, href_fn, page_href_fn, chapter_href = _build_bilingual(
            env, mushaf, files, bismillah, config.translation.language, translation_dir
        )
    elif layout == "inline":
        chapter_items, href_fn, page_href_fn, chapter_href = _build_continuous(
            env, mushaf, files, bismillah
        )
    else:
        chapter_items, href_fn, page_href_fn, chapter_href = _build_by_surah(
            env, mushaf, files, bismillah
        )

    # TOC
    juz_entries = _compute_juz_entries(mushaf, href_fn=href_fn)
    hizb_entries = _compute_hizb_entries(mushaf, href_fn=href_fn)
    page_list = _compute_page_list(mushaf, page_href_fn=page_href_fn)
    # Endnotes get their own TOC entry so the non-linear pages self-identify
    # (KOReader headers inherit the preceding entry's title otherwise).
    has_endnotes = any(item_id == "endnotes" for item_id, _ in chapter_items)
    endnotes_label = None
    if has_endnotes:
        if config.translation and config.translation.language != "ar":
            endnotes_label = "Notes — الحواشي"
        else:
            endnotes_label = "الحواشي"
    toc_html = toc_template.render(
        surahs=mushaf.surahs,
        juz_entries=juz_entries,
        juz_named=bool(juz_entries) and all(juz["name"] for juz in juz_entries),
        quran_font_family=font_info.family,
        juz_name_size=mark_look.juz_name_size,
        surah_list_in_text_font=mark_look.surah_list_in_text_font,
        hizb_entries=hizb_entries,
        page_list=page_list,
        chapter_href=chapter_href,
        is_bilingual=is_bilingual,
        symbol_font_family=symbol_font_info.family,
        endnotes_label=endnotes_label,
    )
    files["OEBPS/toc.xhtml"] = toc_html.encode("utf-8")

    # CSS
    files["OEBPS/styles/base.css"] = css_text.encode("utf-8")

    # Fonts
    files[f"OEBPS/fonts/{font_info.filename}"] = font_bytes
    font_filenames = [font_info.filename]
    if symbol_font_info.filename != font_info.filename:
        files[f"OEBPS/fonts/{symbol_font_info.filename}"] = symbol_font_bytes
        font_filenames.append(symbol_font_info.filename)
    if basmala_font_info.filename not in font_filenames:
        files[f"OEBPS/fonts/{basmala_font_info.filename}"] = basmala_font_bytes
        font_filenames.append(basmala_font_info.filename)
    if header_label_font_info.filename not in font_filenames:
        files[f"OEBPS/fonts/{header_label_font_info.filename}"] = header_label_font_bytes
        font_filenames.append(header_label_font_info.filename)
    if uses_name_font and surah_name_font_info.filename not in font_filenames:
        files[f"OEBPS/fonts/{surah_name_font_info.filename}"] = surah_name_font_bytes
        font_filenames.append(surah_name_font_info.filename)

    # QCF per-page fonts (604 files)
    if is_qcf:
        click.echo(f"  Embedding {QCF_TOTAL_PAGES} QCF page fonts...")
        for page_num, page_font_path in sorted(qcf_font_paths.items()):
            fname = f"p{page_num}.ttf"
            files[f"OEBPS/fonts/{fname}"] = page_font_path.read_bytes()
            font_filenames.append(fname)

    # OPF
    descriptive_title = _build_descriptive_title(config)
    opf = _render_package_opf(config, chapter_items, font_filenames, descriptive_title,
                              meanings_note=word_meanings_note(config, mushaf))
    files["OEBPS/package.opf"] = opf.encode("utf-8")

    # 7. Assemble EPUB
    epub_bytes = _assemble_epub(files)

    # 8. Write to output
    output_dir = Path(config.output.directory)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{config.output_filename}.epub"
    output_path.write_bytes(epub_bytes)

    # 9. What this book was made of, beside it (a small file per book; the
    # book itself does not carry it)
    made_of.write_beside(output_path, made_of.of_book(config, gathered))

    click.echo(f"EPUB created: {output_path} ({len(epub_bytes):,} bytes)")
    return output_path


def _generate_qcf_css(font_key: str) -> str:
    """Generate CSS @font-face rules and per-page classes for 604 QCF fonts.

    Font-size scaling matches QCF glyph visual size to KFGQPC at the
    same KOReader font-size setting.  Tuned visually on device:
      QCF V4: 1.0 (no scaling — natural size matches KFGQPC well)
      QCF V1: 1.34 (compact glyphs, UPM 2048, needs scale-up)
    """
    is_v4 = "v4" in font_key
    prefix = "QCF4" if is_v4 else "QCF1"

    # Scale factor relative to KFGQPC at 1em.
    # QCF V4: no scaling needed — visual match confirmed on device.
    # QCF V1: compact glyphs need significant upscaling.
    scale = 1.0 if is_v4 else 1.34

    # Line-height: QCF fonts have tall stacked diacritical composites
    # (V4 content area = 2.584 em, V1 = 1.914 em at 1em).  Don't force
    # KFGQPC's 1.7 — let the font breathe to avoid glyph overlap.
    # Value is per-em: at scale 1.34 (V1), absolute = 2.0 × 1.34 = 2.68.
    line_height = 2.0 if is_v4 else 2.0

    # Inter-word gap: QCF glyph advance widths include intentional overlaps
    # (RSB often negative).  Space characters between spans provide line-break
    # opportunities; word-spacing: 0 prevents CREngine from stretching them.

    # Hizb marker: base.css sets 0.8em (relative to body).
    # Inside .qcf-text at `scale` em, need 0.8/scale to stay at 0.8em absolute.
    hizb_size = 0.8 / scale

    lines = ["\n/* === QCF per-page glyph fonts === */\n"]

    for page in range(1, QCF_TOTAL_PAGES + 1):
        family = f"{prefix}_P{page:03d}"
        lines.append(
            f"@font-face {{ font-family: '{family}';"
            f" src: url('../fonts/p{page}.ttf') format('truetype'); }}"
        )

    lines.append("")
    for page in range(1, QCF_TOTAL_PAGES + 1):
        family = f"{prefix}_P{page:03d}"
        lines.append(f".qcf-p{page} {{ font-family: '{family}'; }}")

    lines.append("")
    lines.append(
        f".qcf-text {{ font-size: {scale}em;"
        f" line-height: {line_height:.4g};"
        f" word-spacing: 0; }}"
    )
    lines.append(".qcf-word { display: inline; }")
    lines.append(".qcf-end { display: inline; }")
    lines.append(f".qcf-text .hizb-marker {{ font-size: {hizb_size:.3g}em; }}")

    # Fixed line layout: each mushaf line is a separate block, individually justified
    lines.append("")
    lines.append(
        f".qcf-line {{ text-align: right; word-spacing: 0;"
        f" font-size: {scale}em;"
        f" line-height: {line_height:.4g};"
        f" margin: 0; padding: 0; }}"
    )
    lines.append(f".qcf-line .hizb-marker {{ font-size: {hizb_size:.3g}em; }}")

    return "\n".join(lines)


def _build_qcf(env, mushaf, files, bismillah):
    """Build QCF glyph layout — per-surah files with per-word glyph spans."""
    click.echo("Rendering 114 surahs (QCF glyph inline)...")

    template = env.get_template("chapter_qcf.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_qcf_bilingual(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build QCF bilingual layout — per-surah QCF glyphs with translation per ayah."""
    click.echo("Rendering 114 surahs (QCF bilingual ayah-by-ayah)...")

    template = env.get_template("chapter_qcf_bilingual.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []
    all_footnotes = _collect_footnotes(mushaf)

    for surah in mushaf.surahs:
        chapter_html = template.render(
            surah=surah,
            bismillah_text=bismillah,
            translation_lang=translation_lang,
            translation_dir=translation_dir,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    if all_footnotes:
        endnotes_html = endnotes_template.render(
            footnotes=all_footnotes,
            endnotes_lang=translation_lang,
            endnotes_dir=translation_dir,
        )
        files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
        chapter_items.append(("endnotes", "endnotes.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_qcf_interactive(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build QCF interactive layout — per-surah QCF glyph flow with noteref popups."""
    click.echo("Rendering 114 surahs (QCF interactive inline flow)...")

    template = env.get_template("chapter_qcf_interactive.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    translation_notes = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.translation:
                translation_notes.append({
                    "surah": surah.number,
                    "ayah": ayah.ayah_number,
                    "text": _strip_noteref_links(ayah.translation),
                    "footnotes": list(ayah.footnotes),
                })

    endnotes_html = endnotes_template.render(
        translation_notes=translation_notes,
        footnotes=[],
        endnotes_lang=translation_lang,
        endnotes_dir=translation_dir,
    )
    files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
    chapter_items.append(("endnotes", "endnotes.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _group_words_by_line(surah):
    """Group all words in a surah into mushaf lines.

    Returns a list of line dicts ordered by (page_number, line_number), each with:
      - page_number: int
      - line_number: int
      - words: list of dicts with word data + ayah context
      - is_first_on_page: bool (for pagebreak markers)
      - hizb_marker: bool (if any word on this line starts a hizb)
    """
    from collections import OrderedDict
    lines = OrderedDict()  # key: (page, line)
    hizb_positions = set()  # (surah, ayah) pairs that start a hizb

    for ayah in surah.ayahs:
        if ayah.hizb_marker:
            hizb_positions.add((surah.number, ayah.ayah_number))
        for word in ayah.words:
            key = (word.page_number or 1, word.line_number or 1)
            if key not in lines:
                lines[key] = {
                    "page_number": key[0],
                    "line_number": key[1],
                    "words": [],
                    "hizb_marker": False,
                }
            lines[key]["words"].append({
                "code_v2": word.code_v2,
                "text": word.text,
                "page_number": word.page_number or 1,
                "char_type": word.char_type,
                "surah_number": surah.number,
                "ayah_number": ayah.ayah_number,
            })
            # Mark line if this word is position 1 of a hizb-boundary ayah
            if word.position == 1 and (surah.number, ayah.ayah_number) in hizb_positions:
                lines[key]["hizb_marker"] = True

    # Flag first line on each page for pagebreak markers
    result = list(lines.values())
    seen_pages = set()
    for line in result:
        if line["page_number"] not in seen_pages:
            line["is_first_on_page"] = True
            seen_pages.add(line["page_number"])
        else:
            line["is_first_on_page"] = False

    return result


def _build_qcf_fixed(env, mushaf, files, bismillah):
    """Build QCF fixed layout — per-line justified, matching mushaf page layout."""
    click.echo("Rendering 114 surahs (QCF fixed line layout)...")

    template = env.get_template("chapter_qcf_fixed.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        lines = _group_words_by_line(surah)
        chapter_html = template.render(
            surah=surah, bismillah_text=bismillah, lines=lines,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_qcf_fixed_interactive(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build QCF fixed interactive layout — per-line justified with noteref popups."""
    click.echo("Rendering 114 surahs (QCF fixed interactive)...")

    template = env.get_template("chapter_qcf_fixed_interactive.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        lines = _group_words_by_line(surah)
        chapter_html = template.render(
            surah=surah, bismillah_text=bismillah, lines=lines,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    translation_notes = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.translation:
                translation_notes.append({
                    "surah": surah.number,
                    "ayah": ayah.ayah_number,
                    "text": _strip_noteref_links(ayah.translation),
                    "footnotes": list(ayah.footnotes),
                })

    endnotes_html = endnotes_template.render(
        translation_notes=translation_notes,
        footnotes=[],
        endnotes_lang=translation_lang,
        endnotes_dir=translation_dir,
    )
    files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
    chapter_items.append(("endnotes", "endnotes.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_by_surah(env, mushaf, files, bismillah):
    """Build per-surah chapter files (one XHTML per surah)."""
    click.echo("Rendering 114 surahs...")
    chapter_template = env.get_template("chapter.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = chapter_template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _flow_ayah_href(s, a):
    """Where an ayah STARTS in a flowing book (for the links of the juz page).

    In flowing text an ayah's id sits on the mark that ENDS it. So the place
    where ayah `a` starts is the mark of the ayah before it, and for a
    surah's first ayah the top of the surah.
    """
    if a > 1:
        return f"chapter-{s}.xhtml#ayah-{s}-{a - 1}"
    return f"chapter-{s}.xhtml"


def _build_continuous(env, mushaf, files, bismillah):
    """Build inline layout — one XHTML per surah with continuous text flow.

    Each surah starts on a new page (file boundary = guaranteed page break).
    """
    click.echo("Rendering 114 surahs (inline flow, per-surah files)...")

    template = env.get_template("chapter_inline.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, _flow_ayah_href, page_href_fn, chapter_href


def _strip_noteref_links(text: str) -> str:
    """Replace <a> noteref links with plain <sup> for popup display.

    KOReader's footnote popup doesn't support interactive links or superscript
    styling within popups. Converting noterefs to plain <sup> ensures footnote
    numbers display as superscripts in the popup.
    """
    return re.sub(r'<a\s[^>]*class="noteref"[^>]*>(.*?)</a>', r'<sup>\1</sup>', text)


def _build_ayah_interactive(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build ayah-popup layout — ayah-per-block Arabic with clickable markers.

    The interactive class's endnote machinery (trans-S-A asides, footnotes
    inlined) on the by_surah block template: the reading body is Arabic-only
    ayah blocks, the translation lives behind each ayah marker. Markers link
    only where a translation entry exists (tafsir-as-text twins can have
    coverage gaps).
    """
    click.echo("Rendering 114 surahs (ayah-by-ayah + popup translation)...")

    template = env.get_template("chapter_ayah_interactive.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    translation_notes = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.translation:
                translation_notes.append({
                    "surah": surah.number,
                    "ayah": ayah.ayah_number,
                    "text": _strip_noteref_links(ayah.translation),
                    "footnotes": list(ayah.footnotes),
                })

    endnotes_html = endnotes_template.render(
        translation_notes=translation_notes,
        footnotes=[],
        endnotes_lang=translation_lang,
        endnotes_dir=translation_dir,
    )
    files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
    chapter_items.append(("endnotes", "endnotes.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_interactive(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build interactive layout — per-surah inline flow with clickable ayah markers.

    Each ayah marker is an EPUB3 noteref linking to a translation endnote.
    KOReader shows the translation as a popup on tap. Translator footnotes
    are inlined directly into each translation note (since KOReader popups
    don't support nested links).
    """
    click.echo("Rendering 114 surahs (interactive inline flow, per-surah files)...")

    template = env.get_template("chapter_interactive.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []

    for surah in mushaf.surahs:
        chapter_html = template.render(surah=surah, bismillah_text=bismillah)
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    # Collect translation notes with inlined footnotes for endnotes.
    # Noteref links in translation text are replaced with plain <sup> tags,
    # and the footnote text is appended inline so everything shows in one popup.
    translation_notes = []

    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.translation:
                translation_notes.append({
                    "surah": surah.number,
                    "ayah": ayah.ayah_number,
                    "text": _strip_noteref_links(ayah.translation),
                    "footnotes": list(ayah.footnotes),
                })

    # Render endnotes (translation notes with inlined footnotes, no separate footnote asides)
    endnotes_html = endnotes_template.render(
        translation_notes=translation_notes,
        footnotes=[],
        endnotes_lang=translation_lang,
        endnotes_dir=translation_dir,
    )
    files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
    chapter_items.append(("endnotes", "endnotes.xhtml"))

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, _flow_ayah_href, page_href_fn, chapter_href


def _build_bilingual(env, mushaf, files, bismillah, translation_lang, translation_dir):
    """Build bilingual ayah-by-ayah chapter files (one XHTML per surah).

    Each ayah shows Arabic text followed by translation. Footnotes are
    collected into a separate endnotes.xhtml file so EPUB3 readers can
    show them as popups when noteref links are tapped.
    """
    click.echo("Rendering 114 surahs (bilingual ayah-by-ayah)...")
    template = env.get_template("chapter_bilingual.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []
    all_footnotes = _collect_footnotes(mushaf)

    for surah in mushaf.surahs:
        chapter_html = template.render(
            surah=surah,
            bismillah_text=bismillah,
            translation_lang=translation_lang,
            translation_dir=translation_dir,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    # Render endnotes file (all footnotes across all surahs)
    if all_footnotes:
        endnotes_html = endnotes_template.render(
            footnotes=all_footnotes,
            endnotes_lang=translation_lang,
            endnotes_dir=translation_dir,
        )
        files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
        chapter_items.append(("endnotes", "endnotes.xhtml"))

    def _bilin_href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def _bilin_page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def _bilin_chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, _bilin_href_fn, _bilin_page_href_fn, _bilin_chapter_href


def _build_bilingual_interactive(
    env, mushaf, files, bismillah,
    translation_lang, translation_dir,
    tafsir_lang, tafsir_dir,
):
    """Build bilingual+interactive layout — translation inline, tafsir in popup.

    Combines bilingual ayah-by-ayah with clickable ayah numbers that link
    to tafsir endnotes. Translation footnotes are also collected into endnotes.
    """
    click.echo("Rendering 114 surahs (bilingual + interactive)...")
    template = env.get_template("chapter_bilingual_interactive.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []
    all_footnotes = _collect_footnotes(mushaf)

    for surah in mushaf.surahs:
        chapter_html = template.render(
            surah=surah,
            bismillah_text=bismillah,
            translation_lang=translation_lang,
            translation_dir=translation_dir,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    # Collect tafsir endnotes (one aside per group, anchored at the first ayah)
    tafsir_notes = _collect_tafsir_notes(mushaf)

    # Render endnotes (tafsir notes + translation footnotes)
    endnotes_html = endnotes_template.render(
        tafsir_notes=tafsir_notes,
        footnotes=all_footnotes,
        endnotes_lang=translation_lang,
        endnotes_dir=translation_dir,
        tafsir_dir=tafsir_dir,
    )
    files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
    chapter_items.append(("endnotes", "endnotes.xhtml"))

    def href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, href_fn, page_href_fn, chapter_href


def _build_wbw(
    env, mushaf, files, bismillah, config,
    wbw_gloss_lang, wbw_gloss_dir,
    translation_lang, translation_dir,
    translation_popup=False,
    tafsir_dir=None,
):
    """Build word-by-word interlinear chapter files (one XHTML per surah).

    Each ayah shows Arabic words as inline-table stacks (Arabic on top,
    gloss below, optional transliteration). When a full translation is
    configured, it appears as a paragraph below the word stacks. When a
    tafsir is configured, ayah markers become noterefs to tafsir endnotes
    (same popup mechanism as bilingual_interactive).

    translation_popup (the `wbw_popup` layout) moves the translation OFF the
    page and into the ayah-marker popup instead — read the glosses, assemble
    the meaning, then tap to check. The glosses stay inline either way; they
    are intrinsic to word-by-word.
    """
    has_translation = translation_lang is not None
    has_tafsir = config.tafsir is not None
    # An ayah marker carries exactly one noteref, so the translation and a
    # tafsir cannot both own the popup. Fail loudly rather than silently
    # dropping one of them.
    if translation_popup and has_tafsir:
        raise ValueError(
            "wbw_popup puts the translation in the ayah-marker popup, which "
            "leaves no marker for a tafsir popup. Use `wbw` (translation "
            "inline) with a tafsir, or drop the tafsir."
        )
    show_translation = has_translation and not translation_popup
    show_translit = config.layout.wbw_transliteration
    click.echo(
        f"Rendering 114 surahs (word-by-word, "
        f"gloss={wbw_gloss_lang}, translit={'on' if show_translit else 'off'}, "
        f"translation={'popup' if translation_popup else 'on' if has_translation else 'off'}, "
        f"tafsir={'on' if has_tafsir else 'off'})..."
    )
    template = env.get_template("chapter_wbw.xhtml.j2")
    endnotes_template = env.get_template("endnotes.xhtml.j2")
    chapter_items = []
    # In popup mode the footnotes ride inside each translation note (same as
    # ayah_popup), so they must not also be emitted as standalone endnotes.
    all_footnotes = _collect_footnotes(mushaf) if show_translation else []
    tafsir_notes = _collect_tafsir_notes(mushaf) if has_tafsir else []
    translation_notes = []
    if translation_popup:
        for surah in mushaf.surahs:
            for ayah in surah.ayahs:
                if ayah.translation:
                    translation_notes.append({
                        "surah": surah.number,
                        "ayah": ayah.ayah_number,
                        "text": _strip_noteref_links(ayah.translation),
                        "footnotes": list(ayah.footnotes),
                    })

    for surah in mushaf.surahs:
        chapter_html = template.render(
            surah=surah,
            bismillah_text=bismillah,
            show_transliteration=show_translit,
            show_translation=show_translation,
            translation_popup=translation_popup,
            translation_lang=translation_lang or "",
            translation_dir=translation_dir or "ltr",
            wbw_gloss_lang=wbw_gloss_lang,
            wbw_gloss_dir=wbw_gloss_dir,
        )
        files[f"OEBPS/chapter-{surah.number}.xhtml"] = chapter_html.encode("utf-8")
        chapter_items.append((f"chapter-{surah.number}", f"chapter-{surah.number}.xhtml"))

    # Render endnotes file if we have footnotes, tafsir notes, or popup translations
    if all_footnotes or tafsir_notes or translation_notes:
        endnotes_html = endnotes_template.render(
            footnotes=all_footnotes,
            tafsir_notes=tafsir_notes,
            translation_notes=translation_notes,
            endnotes_lang=translation_lang,
            endnotes_dir=translation_dir,
            tafsir_dir=tafsir_dir if has_tafsir else None,
        )
        files["OEBPS/endnotes.xhtml"] = endnotes_html.encode("utf-8")
        chapter_items.append(("endnotes", "endnotes.xhtml"))

    def _wbw_href_fn(s, a):
        return f"chapter-{s}.xhtml#ayah-{s}-{a}"

    def _wbw_page_href_fn(s, p):
        return f"chapter-{s}.xhtml#page{p}"

    def _wbw_chapter_href(n):
        return f"chapter-{n}.xhtml"

    return chapter_items, _wbw_href_fn, _wbw_page_href_fn, _wbw_chapter_href
