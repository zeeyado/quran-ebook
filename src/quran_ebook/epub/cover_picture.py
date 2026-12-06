"""The cover picture, drawn by the builder itself.

A cover is one large glyph (the title, a drawing in the common Quran font)
and one or two lines of text under it. Nothing of the machine takes part
in drawing it:

- HarfBuzz, from the pinned package uharfbuzz, says which glyphs a line
  is made of and where each stands, and gives their outlines from the font
  file;
- this module decides the direction of each stretch of text, the font of
  each letter, and where a line that is too long is broken;
- this module fills the outlines, in whole numbers only (no floating
  point), so the same input gives the same dots on every kind of machine;
- the pinned PDF library packs the dots as a PNG file with the copy of
  zlib it carries.

So a book has the same cover picture, byte for byte, wherever it is built
with the pinned packages.

Until 2026-12 an HTML engine drew the picture through the text libraries
of the machine. A letter the line's font lacked came from whichever font
the machine had, a Thai line was broken by the machine's dictionary, and
another version of those libraries could move every picture by a dot and
so make every book look changed. The sizes, places and colours here are
the ones that engine was given.

What this module does NOT know, it refuses (CoverError), so that a cover
is never drawn wrong without a word: a letter that no cover font has, a
piece of a line that is wider than the picture and has no place to break,
more rows than the picture holds, a glyph whose outline has a point off
its font's half-unit grid (a glyph put together from scaled parts: the
whole-number drawing does not cover it), and, on a line with right-to-left
letters, digits and brackets around right-to-left text (their rules are
not written here).
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass

import uharfbuzz as hb
from fontTools import unicodedata as ft_unicodedata


class CoverError(Exception):
    """The cover cannot be drawn as asked; the message says why."""


# The picture, in dots.
WIDTH, HEIGHT = 1200, 1600

# A dot is cut into 256 parts for all places and outlines.
_BITS = 8
_ONE = 1 << _BITS
_MASK = _ONE - 1

# Styles: background, colour of the title glyph, colour of the lines, and
# whether the glyph is centred on the whole picture (a cover with one line:
# the two kinds of Arabic-only book) or in its upper 1200 dots (every cover
# with a second line). The background says the book's layout: black a book
# whose text flows, grey a book with one ayah per block, cream word by word.
STYLES: dict[str, tuple[str, str, str, bool]] = {
    "arabic": ("#1A1A1A", "#C5A55A", "#C5A55A", True),
    "interactive": ("#1A1A1A", "#C5A55A", "#C5A55A", False),
    "wbw": ("#F5F0E8", "#333333", "#444444", False),
    "bilingual": ("#B0B0B0", "#1A1A1A", "#222222", False),
    "ayah_arabic": ("#B0B0B0", "#1A1A1A", "#222222", True),
}

TITLE_CHAR = "\uE076"     # the drawn title in the common Quran font
TITLE_SIZE = 600
# The title glyph stands on a line this far below the middle of its box, in
# parts of a dot (186.8 dots). It is where the covers published until
# 2026-12 have it: the engine before this one set the glyph by the measures
# of a font of the machine (the font it took a space from, since the title
# font has none), so the number is read from those covers, not worked out.
TITLE_BASELINE = 47824
TITLE_BOX = 1200          # the glyph's box on a cover with a second line
LABEL_LEFT = 60           # the lines' box: 60 dots from either side
LABEL_WIDTH = WIDTH - 2 * LABEL_LEFT
LABEL_TOP = 980           # a cover with the glyph in its upper part
LABEL_BOTTOM = 140        # a cover with the glyph centred: from the bottom
FIRST_LINE_SIZE = 120
FIRST_LINE_GAP = 20       # under the first line
# The second line's lines are 1.35 times its size apart.
SECOND_LINE_HEIGHT = (27, 20)

# Where a stretch of text without spaces may be broken. Thai writes no
# spaces between words; the engine before this one asked the machine's
# Thai dictionary. A text that needs it gets its line here.
BREAK_HINTS: dict[str, str] = {
    "ศูนย์กษัตริย์ฟะฮัดเพื่อการจัดพิมพ์อัลกุรอาน":
        "ศูนย์|กษัตริย์|ฟะฮัด|เพื่อ|การ|จัดพิมพ์|อัลกุรอาน",
}


for _plain, _cut in BREAK_HINTS.items():
    if _cut.replace("|", "") != _plain or " " in _plain:
        raise CoverError(
            f"the break hint for {_plain!r} must be that text with its places "
            f"marked by |, and a hinted text holds no space"
        )


# A font may draw a letter or a sign in more than one way (a Korean and a
# Chinese middle dot in one font of both): the language of a stretch of
# text chooses. It is the language a script is written for, where there is
# one; the engine before this one chose the same way, so the covers keep
# their look. Chinese characters take the font's own forms, also on a
# Japanese cover (as before).
_SCRIPT_LANGUAGE = {"Arab": "ar", "Hang": "ko", "Hira": "ja", "Kana": "ja"}


@dataclass(frozen=True)
class TextLine:
    """One line of the cover's label as asked for: its text, the name of
    its font among the cover's fonts, and its size in dots.

    row: a font among the cover's fonts and a size whose rise and fall the
    line's row takes in place of its own font's. For a first line in
    another font than the covers' common one: it then stands on the line
    the common font's would stand on, and nothing under it moves. That
    font's measures are part of the picture, so it counts as used."""
    text: str
    font: str
    size: int
    row: tuple[str, int] | None = None


class _Face:
    """A font file ready for shaping and for outlines."""

    def __init__(self, data: bytes):
        self.digest = hashlib.sha256(data).hexdigest()
        self._blob = hb.Blob(data)
        self.face = hb.Face(self._blob)
        self.upem = self.face.upem
        self.font = hb.Font(self.face)
        self.font.scale = (self.upem, self.upem)
        self.unicodes = frozenset(self.face.unicodes)
        extents = self.font.get_font_extents("ltr")
        self.ascender = extents.ascender
        self.descender = -extents.descender
        self.line_gap = extents.line_gap


_faces: dict[str, _Face] = {}


def _face(data: bytes) -> _Face:
    key = hashlib.sha256(data).hexdigest()
    if key not in _faces:
        if len(_faces) > 32:
            _faces.clear()
        _faces[key] = _Face(data)
    return _faces[key]


# ---------------------------------------------------------------------------
# Direction, font and script of each letter
# ---------------------------------------------------------------------------

_KNOWN_CLASSES = {"L", "R", "AL", "WS", "ON", "NSM", "BN", "CS", "ES"}
# The classes that can make a stretch of a line run right to left: the
# letters of right-to-left scripts, and the invisible marks that ask for it.
_RIGHT_TO_LEFT = {"R", "AL", "RLE", "RLO", "RLI", "FSI"}
_BRACKETS = {"(": ")", "[": "]", "{": "}"}


def _levels(text: str) -> list[int]:
    """0 for a letter that runs left to right, 1 for right to left.

    The Unicode rules for text of two directions, for a line whose own
    direction is left to right, as far as a cover needs them. A line with
    no right-to-left letter runs left to right throughout, whatever else
    it holds. A line WITH right-to-left letters may hold letters, spaces,
    marks, joiners and plain punctuation, and the brackets ( ) [ ] { } in
    pairs around text that has no right-to-left letter. Digits, brackets
    around right-to-left text, brackets of other kinds and the invisible
    direction marks follow rules that are not written here: a line with
    them is refused.
    """
    classes = [unicodedata.bidirectional(ch) for ch in text]
    if not any(cls in _RIGHT_TO_LEFT for cls in classes):
        # Nothing here can run right to left, so by the Unicode rules the
        # whole line runs left to right, digits and signs included. Only a
        # line break, a tab or a character Unicode does not know is refused.
        for ch, cls in zip(text, classes):
            if cls in ("", "B", "S"):
                raise CoverError(
                    f"the cover's text {text!r} holds U+{ord(ch):04X}, which "
                    f"is no letter, digit or sign of a line"
                )
        return [0] * len(text)
    for ch, cls in zip(text, classes):
        if cls not in _KNOWN_CLASSES:
            raise CoverError(
                f"the cover's text {text!r} has right-to-left letters and "
                f"holds U+{ord(ch):04X} (direction class {cls or 'none'}): "
                f"the cover's rules for text of two directions do not cover it"
            )
    # A mark or a joiner takes the class of the letter it stands on.
    previous = "L"
    for i, cls in enumerate(classes):
        if cls in ("NSM", "BN"):
            classes[i] = previous
        else:
            previous = cls
    strong = ["R" if c in ("R", "AL") else ("L" if c == "L" else "N")
              for c in classes]
    # A pair of brackets has a rule of its own, which is written here only
    # for the plain case: ( ) [ ] { }, each closed in its turn, around text
    # with no right-to-left letter (they then run as plain punctuation
    # does). Every other bracket on such a line is refused.
    stack: list[tuple[str, int]] = []
    for i, ch in enumerate(text):
        if ch in _BRACKETS:
            stack.append((_BRACKETS[ch], i))
        elif unicodedata.category(ch) in ("Ps", "Pe"):
            if not stack or ch != stack[-1][0]:
                raise CoverError(
                    f"the cover's text {text!r} has right-to-left letters "
                    f"and a bracket (U+{ord(ch):04X}) that is of another kind "
                    f"than ( ) [ ] {{ }} or closes no open bracket: the "
                    f"cover's rules do not cover it"
                )
            _closing, start = stack.pop()
            if "R" in strong[start:i]:
                raise CoverError(
                    f"the cover's text {text!r} has brackets around "
                    f"right-to-left text: the cover's rules do not cover it"
                )
    if stack:
        raise CoverError(
            f"the cover's text {text!r} has right-to-left letters and a "
            f"bracket that is not closed: the cover's rules do not cover it"
        )
    # A stretch of spaces and punctuation takes the direction of its two
    # neighbours when they agree, and the line's own (left to right) when
    # they do not; the line's two ends count as left to right.
    levels = [0] * len(text)
    i = 0
    while i < len(text):
        if strong[i] != "N":
            levels[i] = 1 if strong[i] == "R" else 0
            i += 1
            continue
        j = i
        while j < len(text) and strong[j] == "N":
            j += 1
        before = strong[i - 1] if i > 0 else "L"
        after = strong[j] if j < len(text) else "L"
        level = 1 if before == "R" and after == "R" else 0
        for k in range(i, j):
            levels[k] = level
        i = j
    return levels


# The two joiners (they say whether two letters join) draw nothing.
_JOINERS = "\u200c\u200d"


def _is_mark(ch: str) -> bool:
    return unicodedata.category(ch) in ("Mn", "Mc", "Me")


def _fonts_of(text: str, primary: str, chain: tuple[str, ...],
              faces: dict[str, _Face]) -> list[str]:
    """The font each letter is drawn with: the line's own font where it has
    the letter, else the first font of the chain that has it. A mark stays
    with the letter it stands on where that font has the mark, and a
    joiner (which draws nothing) with the letter before it."""
    order = (primary,) + tuple(name for name in chain if name != primary)
    names: list[str] = []
    for i, ch in enumerate(text):
        code = ord(ch)
        if i and ch in _JOINERS:
            names.append(names[-1])
            continue
        if i and _is_mark(ch) and code in faces[names[-1]].unicodes:
            names.append(names[-1])
            continue
        for name in order:
            if name in faces and code in faces[name].unicodes:
                names.append(name)
                break
        else:
            raise CoverError(
                f"no cover font has the letter U+{code:04X} "
                f"({unicodedata.name(ch, 'no name')}) of the cover's text "
                f"{text!r}; fonts asked: {', '.join(order)}"
            )
    return names


def _scripts_of(text: str) -> list[str]:
    """The script of each letter; a space or a sign that belongs to no one
    script takes the script of the letter before it (after it, at the
    start)."""
    raw = [ft_unicodedata.script(ch) for ch in text]
    scripts = list(raw)
    last = None
    for i, s in enumerate(raw):
        if s in ("Zyyy", "Zinh", "Zzzz"):
            scripts[i] = last
        else:
            last = s
    nxt = None
    for i in range(len(text) - 1, -1, -1):
        if scripts[i] is None:
            scripts[i] = nxt
        else:
            nxt = scripts[i]
    return [s or "Latn" for s in scripts]


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------

@dataclass
class _Glyph:
    face: _Face
    size: int
    gid: int
    x: int          # in font units from the start of its run
    y: int
    run_x: int      # the run's start on the line, in parts of a dot


def _to_parts(units: int, size: int, upem: int) -> int:
    """Font units to parts of a dot, rounded half up."""
    return (2 * units * size * _ONE + upem) // (2 * upem)


def _shape_line(text: str, levels: list[int], fonts: list[str],
                scripts: list[str], faces: dict[str, _Face], size: int,
                start: int, end: int) -> tuple[list[_Glyph], int]:
    """The glyphs of text[start:end] as one line, left to right as they
    are seen, and the line's width in parts of a dot."""
    runs: list[tuple[int, int]] = []
    i = start
    while i < end:
        j = i + 1
        while (j < end and levels[j] == levels[i] and fonts[j] == fonts[i]
               and scripts[j] == scripts[i]):
            j += 1
        runs.append((i, j))
        i = j
    # Stretches of right-to-left runs are seen in reverse order.
    ordered: list[tuple[int, int]] = []
    i = 0
    while i < len(runs):
        if levels[runs[i][0]] == 0:
            ordered.append(runs[i])
            i += 1
            continue
        j = i
        while j < len(runs) and levels[runs[j][0]] == 1:
            j += 1
        ordered.extend(reversed(runs[i:j]))
        i = j
    glyphs: list[_Glyph] = []
    pen = 0
    for a, b in ordered:
        face = faces[fonts[a]]
        buf = hb.Buffer()
        buf.add_str(text, a, b - a)
        buf.direction = "rtl" if levels[a] else "ltr"
        buf.script = scripts[a]
        # Nothing is guessed from the machine: the language is said, too.
        buf.language = _SCRIPT_LANGUAGE.get(scripts[a], "und")
        hb.shape(face.font, buf, None, shapers=["ot"])
        x = 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            if info.codepoint == 0:
                raise CoverError(
                    f"the font {fonts[a]} has no glyph for a letter of the "
                    f"cover's text {text[a:b]!r}"
                )
            glyphs.append(_Glyph(face, size, info.codepoint,
                                 x + pos.x_offset, pos.y_offset, pen))
            x += pos.x_advance
        pen += _to_parts(x, size, face.upem)
    return glyphs, pen


def _break_places(text: str) -> list[int]:
    """Where a line may end: after a space, after a hyphen inside a word,
    and where the table of hints says so for a text without spaces."""
    places = set()
    for i in range(1, len(text)):
        if text[i - 1] == " " and text[i] != " ":
            places.add(i)
        elif (text[i - 1] == "-" and i >= 2 and text[i - 2].isalpha()
              and text[i].isalpha()):
            places.add(i)
    for plain, cut in BREAK_HINTS.items():
        at = text.find(plain)
        while at != -1:
            offset = 0
            for piece in cut.split("|")[:-1]:
                offset += len(piece)
                places.add(at + offset)
            at = text.find(plain, at + 1)
    return sorted(places)


def _clean(text: str) -> str:
    """A line's text as it is drawn: one space where several stand, and none
    at either end (as the engine before this one drew it)."""
    return re.sub(" +", " ", text).strip(" ")


def _lay_out(line: TextLine, chain: tuple[str, ...],
             faces: dict[str, _Face]) -> list[tuple[list[_Glyph], int]]:
    """The line as it is seen: one or more rows of glyphs, each with its
    width, none wider than the box."""
    text = _clean(line.text)
    if not text:
        return []
    levels = _levels(text)
    fonts = _fonts_of(text, line.font, chain, faces)
    scripts = _scripts_of(text)
    limit = LABEL_WIDTH * _ONE
    places = _break_places(text) + [len(text)]
    out: list[tuple[list[_Glyph], int]] = []
    start = 0
    while start < len(text):
        best = None
        for place in places:
            if place <= start:
                continue
            end = place
            while end > start and text[end - 1] == " ":
                end -= 1
            shaped = _shape_line(text, levels, fonts, scripts, faces,
                                 line.size, start, end)
            if shaped[1] > limit:
                break
            best = (place, shaped)
        if best is None:
            raise CoverError(
                f"a piece of the cover's line {line.text!r} is wider than "
                f"the picture and has no place to break (a text without "
                f"spaces gets its places in BREAK_HINTS)"
            )
        start = best[0]
        while start < len(text) and text[start] == " ":
            start += 1
        out.append(best[1])
    return out


def _metrics(face: _Face, size: int) -> tuple[int, int]:
    """A font's rise above and fall below the line it stands on, at a size,
    in parts of a dot."""
    return (_to_parts(face.ascender, size, face.upem),
            _to_parts(face.descender, size, face.upem))


def _arrange(style: str, lines: list[TextLine], chain: tuple[str, ...],
             faces: dict[str, _Face]) -> list[tuple[list[_Glyph], int, int]]:
    """Where every row of the lines stands: (its glyphs, its start from the
    left, the line it stands on from the top), in parts of a dot. Everything
    about the lines that can be refused is refused here."""
    if style not in STYLES:
        raise CoverError(f"no cover style {style!r}")
    if not lines:
        raise CoverError("a cover without a line")
    centred = STYLES[style][3]
    for line in lines:
        for name in (line.font, *((line.row[0],) if line.row else ())):
            if name not in faces:
                raise CoverError(f"the cover's line names the font {name!r}, "
                                 f"which is not among the cover's fonts")
    laid: list[tuple[int, int, int, list[tuple[list[_Glyph], int]]]] = []
    height = 0
    for n, line in enumerate(lines):
        # A row's height and the line it stands on come from the line's own
        # font alone, also where a sign comes from a font of the chain; or
        # from the font and size the line names for its row.
        row_font, row_size = line.row or (line.font, line.size)
        rise, fall = _metrics(faces[row_font], row_size)
        visual = _lay_out(line, chain, faces)
        if n == 0:
            step = rise + fall
            lead = 0
            after = FIRST_LINE_GAP * _ONE
        else:
            step = line.size * _ONE * SECOND_LINE_HEIGHT[0] // SECOND_LINE_HEIGHT[1]
            lead = (step - (rise + fall)) // 2
            after = 0
        laid.append((step, lead + rise, after, visual))
        height += step * len(visual) + after
    top = (HEIGHT - LABEL_BOTTOM) * _ONE - height if centred else LABEL_TOP * _ONE
    if top < 0 or top + height > HEIGHT * _ONE:
        count = sum(len(visual) for _s, _b, _a, visual in laid)
        raise CoverError(
            f"the cover's lines make {count} rows, {height // _ONE} dots high "
            f"from row {top // _ONE}: more than the picture holds "
            f"({' / '.join(line.text for line in lines)})"
        )
    rows: list[tuple[list[_Glyph], int, int]] = []
    y = top
    for step, to_baseline, after, visual in laid:
        for glyphs, width in visual:
            x = LABEL_LEFT * _ONE + (LABEL_WIDTH * _ONE - width) // 2
            rows.append((glyphs, x, y + to_baseline))
            y += step
        y += after
    return rows


def fonts_used(style: str, lines: list[TextLine], chain: tuple[str, ...],
               fonts: dict[str, bytes]) -> set[str]:
    """The names of the fonts the lines are drawn with (the line's own font,
    and a font of the chain only where a letter needs it). The lines are
    laid out as for the picture and every glyph's outline is taken, so that
    whatever the drawing would refuse is refused here already."""
    faces = {name: _face(data) for name, data in fonts.items()}
    for glyphs, x, baseline in _arrange(style, lines, chain, faces):
        for glyph in glyphs:
            _outline(glyph, x, baseline)
    used: set[str] = set()
    for line in lines:
        used.update(_fonts_of(_clean(line.text), line.font, chain, faces))
        if line.row:
            used.add(line.row[0])
    return used


# ---------------------------------------------------------------------------
# Outlines to dots
# ---------------------------------------------------------------------------

class _Raster:
    """Fills outlines: for every dot, how much of it lies inside.

    The method is the one FreeType's smooth rasteriser uses (every dot an
    outline's edge passes through keeps two sums: how far the edge climbs
    in it, and the area to the edge's left), in whole numbers throughout.
    """

    def __init__(self) -> None:
        self.rows: dict[int, dict[int, list[int]]] = {}

    def _cell(self, ex: int, ey: int) -> list[int]:
        row = self.rows.get(ey)
        if row is None:
            row = self.rows[ey] = {}
        cell = row.get(ex)
        if cell is None:
            cell = row[ex] = [0, 0]
        return cell

    def _scanline(self, ey: int, x1: int, fy1: int, x2: int, fy2: int) -> None:
        if fy1 == fy2:
            return
        ex1, ex2 = x1 >> _BITS, x2 >> _BITS
        fx1, fx2 = x1 & _MASK, x2 & _MASK
        if ex1 == ex2:
            delta = fy2 - fy1
            cell = self._cell(ex1, ey)
            cell[0] += delta
            cell[1] += (fx1 + fx2) * delta
            return
        dx = x2 - x1
        dy = fy2 - fy1
        if dx > 0:
            p = (_ONE - fx1) * dy
            first, incr = _ONE, 1
        else:
            p = fx1 * dy
            first, incr = 0, -1
            dx = -dx
        delta, mod = divmod(p, dx)
        cell = self._cell(ex1, ey)
        cell[0] += delta
        cell[1] += (fx1 + first) * delta
        ex1 += incr
        y = fy1 + delta
        if ex1 != ex2:
            p = _ONE * (fy2 - y + delta)
            lift, rem = divmod(p, dx)
            mod -= dx
            while ex1 != ex2:
                delta = lift
                mod += rem
                if mod >= 0:
                    mod -= dx
                    delta += 1
                cell = self._cell(ex1, ey)
                cell[0] += delta
                cell[1] += _ONE * delta
                y += delta
                ex1 += incr
        delta = fy2 - y
        cell = self._cell(ex2, ey)
        cell[0] += delta
        cell[1] += (fx2 + _ONE - first) * delta

    def line(self, x1: int, y1: int, x2: int, y2: int) -> None:
        ey1, ey2 = y1 >> _BITS, y2 >> _BITS
        fy1, fy2 = y1 & _MASK, y2 & _MASK
        if ey1 == ey2:
            self._scanline(ey1, x1, fy1, x2, fy2)
            return
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0:
            ex = x1 >> _BITS
            two_fx = (x1 & _MASK) << 1
            if dy > 0:
                first, incr = _ONE, 1
            else:
                first, incr = 0, -1
            delta = first - fy1
            cell = self._cell(ex, ey1)
            cell[0] += delta
            cell[1] += two_fx * delta
            ey1 += incr
            delta = first + first - _ONE
            area = two_fx * delta
            while ey1 != ey2:
                cell = self._cell(ex, ey1)
                cell[0] += delta
                cell[1] += area
                ey1 += incr
            delta = fy2 - _ONE + first
            cell = self._cell(ex, ey2)
            cell[0] += delta
            cell[1] += two_fx * delta
            return
        if dy > 0:
            p = (_ONE - fy1) * dx
            first, incr = _ONE, 1
        else:
            p = fy1 * dx
            first, incr = 0, -1
            dy = -dy
        delta, mod = divmod(p, dy)
        x = x1 + delta
        self._scanline(ey1, x1, fy1, x, first)
        ey1 += incr
        if ey1 != ey2:
            p = _ONE * dx
            lift, rem = divmod(p, dy)
            mod -= dy
            while ey1 != ey2:
                delta = lift
                mod += rem
                if mod >= 0:
                    mod -= dy
                    delta += 1
                x2b = x + delta
                self._scanline(ey1, x, _ONE - first, x2b, first)
                x = x2b
                ey1 += incr
        self._scanline(ey1, x, _ONE - first, x2, fy2)

    def spans(self):
        """(row, first dot, dot after the last, cover from 1 to 255), row by
        row. Outlines that run the same way round and lie in each other, or
        cross, count once (the fonts' own rule); an outline that runs the
        other way round inside one cuts a hole. Every glyph is handed over
        running the same way round (`_feed`), so glyphs that touch or cross
        never cut holes into each other."""
        shift = _BITS * 2 + 1 - 8
        full = _ONE * 2
        for ey in sorted(self.rows):
            if not 0 <= ey < HEIGHT:
                continue
            row = self.rows[ey]
            cover = 0
            previous = None
            for ex in sorted(row):
                if cover and previous is not None and ex > previous + 1:
                    value = abs(cover * full) >> shift
                    a, b = max(previous + 1, 0), min(ex, WIDTH)
                    if value and a < b:
                        yield ey, a, b, min(value, 255)
                cell = row[ex]
                cover += cell[0]
                value = abs(cover * full - cell[1]) >> shift
                if value and 0 <= ex < WIDTH:
                    yield ey, ex, ex + 1, min(value, 255)
                previous = ex


def _keeps_fault(method):
    """HarfBuzz calls a pen's methods from C, and an exception cannot travel
    back through C: it would be printed and dropped, and the glyph drawn
    without that piece of its outline. So a method of the pen keeps the
    first fault, and `_outline` raises it once HarfBuzz has returned."""
    def kept(self, *args):
        if self.fault is None:
            try:
                method(self, *args)
            except Exception as exc:  # whatever it is, the cover must stop
                self.fault = exc
    return kept


class _Pen:
    """Takes a glyph's outline in font units and keeps it as straight
    pieces in parts of a dot. Curves are cut into pieces short enough that
    none leaves its curve by more than a sixteenth of a dot along either
    axis (so by less than a tenth of a dot)."""

    def __init__(self, size: int, upem: int,
                 x_units2: int, x_parts: int, baseline: int) -> None:
        self.fault: Exception | None = None
        self.pieces: list[tuple[int, int, int, int]] = []
        self.size, self.upem = size, upem
        self.x_units2 = x_units2      # the glyph's place in its run, doubled
        self.x_parts = x_parts        # the run's place on the picture
        self.baseline = baseline
        self.start: tuple[int, int] | None = None
        self.at: tuple[int, int] | None = None
        self.y_units2 = 0

    def _point(self, point) -> tuple[int, int]:
        # An outline point is a whole number of font units, or lies halfway
        # between two (a curve's implied point): doubled, it is whole.
        x2, y2 = point[0] * 2, point[1] * 2
        ix, iy = int(x2), int(y2)
        if ix != x2 or iy != y2:
            raise CoverError(
                "a glyph's outline has a point that is not on the half-unit "
                "grid of its font (a glyph put together from scaled parts): "
                "the cover's whole-number drawing does not cover it"
            )
        den = 4 * self.upem
        x = (2 * (ix + self.x_units2) * self.size * _ONE + den // 2) // den
        y = (2 * (iy + self.y_units2) * self.size * _ONE + den // 2) // den
        return self.x_parts + x, self.baseline - y

    @_keeps_fault
    def moveTo(self, p) -> None:
        self.closePath()
        self.start = self.at = self._point(p)

    @_keeps_fault
    def lineTo(self, p) -> None:
        q = self._point(p)
        self.pieces.append((self.at[0], self.at[1], q[0], q[1]))
        self.at = q

    @_keeps_fault
    def qCurveTo(self, *points) -> None:
        # HarfBuzz hands every quadratic piece over with one control point.
        if len(points) != 2:
            raise CoverError("a quadratic curve with more than one control point")
        p0, p1, p2 = self.at, self._point(points[0]), self._point(points[1])
        dev = max(abs(p0[0] - 2 * p1[0] + p2[0]), abs(p0[1] - 2 * p1[1] + p2[1]))
        # The curve leaves a chord of n equal steps by dev / (4 n n) at most.
        n = max(1, math.isqrt(dev // (4 * (_ONE // 16))) + 1)
        last = p0
        for i in range(1, n):
            j = n - i
            x = (j * j * p0[0] + 2 * i * j * p1[0] + i * i * p2[0] + n * n // 2) // (n * n)
            y = (j * j * p0[1] + 2 * i * j * p1[1] + i * i * p2[1] + n * n // 2) // (n * n)
            self.pieces.append((last[0], last[1], x, y))
            last = (x, y)
        self.pieces.append((last[0], last[1], p2[0], p2[1]))
        self.at = p2

    @_keeps_fault
    def curveTo(self, *points) -> None:
        if len(points) != 3:
            raise CoverError("a cubic curve with other than two control points")
        p0 = self.at
        p1, p2, p3 = (self._point(p) for p in points)
        dev = max(abs(p0[0] - 2 * p1[0] + p2[0]), abs(p0[1] - 2 * p1[1] + p2[1]),
                  abs(p1[0] - 2 * p2[0] + p3[0]), abs(p1[1] - 2 * p2[1] + p3[1]))
        # For a cubic the bound is 3 dev / (4 n n).
        n = max(1, math.isqrt((3 * dev) // (4 * (_ONE // 16))) + 1)
        last = p0
        n3 = n * n * n
        for i in range(1, n):
            j = n - i
            a, b, c, d = j * j * j, 3 * i * j * j, 3 * i * i * j, i * i * i
            x = (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0] + n3 // 2) // n3
            y = (a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1] + n3 // 2) // n3
            self.pieces.append((last[0], last[1], x, y))
            last = (x, y)
        self.pieces.append((last[0], last[1], p3[0], p3[1]))
        self.at = p3

    @_keeps_fault
    def closePath(self) -> None:
        if self.start is not None and self.at != self.start:
            self.pieces.append((self.at[0], self.at[1], self.start[0], self.start[1]))
        self.start = self.at = None

    @_keeps_fault
    def endPath(self) -> None:
        self.closePath()


def _feed(raster: _Raster, pieces: list[tuple[int, int, int, int]]) -> None:
    """Hand one glyph's outline to the raster, always running the same way
    round. Fonts of one kind draw their outlines clockwise, fonts of the
    other kind the other way; handed over as they come, two glyphs of the
    two kinds that touch would cut a hole into each other. Which way a
    glyph runs is read from the area its outline encloses."""
    if sum(x1 * y2 - x2 * y1 for x1, y1, x2, y2 in pieces) < 0:
        for x1, y1, x2, y2 in pieces:
            raster.line(x2, y2, x1, y1)
    else:
        for x1, y1, x2, y2 in pieces:
            raster.line(x1, y1, x2, y2)


def _outline(g: _Glyph, x_parts: int, baseline: int) -> list[tuple[int, int, int, int]]:
    """One glyph's outline as straight pieces, at its place on the picture.
    Refused (CoverError) when the pen cannot take it."""
    pen = _Pen(g.size, g.face.upem, 2 * g.x, x_parts + g.run_x, baseline)
    pen.y_units2 = 2 * g.y
    g.face.font.draw_glyph_with_pen(g.gid, pen)
    pen.closePath()
    if pen.fault is not None:
        raise pen.fault
    return pen.pieces


def _draw_glyphs(raster: _Raster, glyphs: list[_Glyph], x_parts: int,
                 baseline: int) -> None:
    for g in glyphs:
        _feed(raster, _outline(g, x_parts, baseline))


# ---------------------------------------------------------------------------
# The picture
# ---------------------------------------------------------------------------

def _rgb(colour: str) -> tuple[int, int, int]:
    c = colour.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _paint(rows: list[bytearray], raster: _Raster, colour: tuple[int, int, int],
           background: tuple[int, int, int]) -> None:
    """Lay one colour over the picture where the raster says so."""
    solid = bytes(colour)
    plain = bytes(background)
    mixed = [bytes((b * (255 - a) + c * a + 127) // 255
                   for b, c in zip(background, colour)) for a in range(256)]
    for ey, a, b, value in raster.spans():
        row = rows[ey]
        if value == 255:
            row[3 * a:3 * b] = solid * (b - a)
            continue
        for ex in range(a, b):
            under = bytes(row[3 * ex:3 * ex + 3])
            if under == plain:
                row[3 * ex:3 * ex + 3] = mixed[value]
            else:
                row[3 * ex:3 * ex + 3] = bytes(
                    (u * (255 - value) + c * value + 127) // 255
                    for u, c in zip(under, colour))


def draw_cover(style: str, title_font: bytes, lines: list[TextLine],
               fonts: dict[str, bytes], chain: tuple[str, ...]) -> bytes:
    """The cover picture as a PNG file.

    style: a key of STYLES. title_font: the common Quran font (the book's
    own subset of it is enough). lines: the first line (the riwayah) and,
    where the book has one, the second. fonts: {name: font file} for every
    font the lines name and for the chain. chain: the fonts a letter is
    looked for in when the line's own font lacks it, in order.
    """
    faces = {name: _face(data) for name, data in fonts.items()}
    placed = _arrange(style, lines, chain, faces)
    bg, glyph_colour, text_colour, centred = STYLES[style]
    background = _rgb(bg)
    rows = [bytearray(bytes(background) * WIDTH) for _ in range(HEIGHT)]

    # The title glyph, centred in its box.
    title = _face(title_font)
    gid = title.font.get_nominal_glyph(ord(TITLE_CHAR))
    if not gid:
        raise CoverError("the title font has no glyph for the cover's title")
    advance = _to_parts(title.font.get_glyph_h_advance(gid), TITLE_SIZE, title.upem)
    box = (HEIGHT if centred else TITLE_BOX) * _ONE
    raster = _Raster()
    _draw_glyphs(raster, [_Glyph(title, TITLE_SIZE, gid, 0, 0, 0)],
                 (WIDTH * _ONE - advance) // 2, box // 2 + TITLE_BASELINE)
    _paint(rows, raster, _rgb(glyph_colour), background)

    # The lines.
    raster = _Raster()
    for glyphs, x, baseline in placed:
        _draw_glyphs(raster, glyphs, x, baseline)
    _paint(rows, raster, _rgb(text_colour), background)

    import fitz  # the PDF library: here only to pack the dots as a PNG file

    pix = fitz.Pixmap(fitz.csRGB, WIDTH, HEIGHT, b"".join(rows), False)
    return pix.tobytes("png")
