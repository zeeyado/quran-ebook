#!/usr/bin/env python3
"""The cover picture is the same on every machine: the kept check.

A book's cover picture is drawn by the builder itself, with the pinned
packages alone (src/quran_ebook/epub/cover_picture.py). This script holds
that to its word, in three parts:

1. Made-up cases for the drawing's own rules: what it refuses (a letter no
   cover font has, a piece too wide to break, too many rows, digits beside
   right-to-left text, an outline off the grid), the order of text of two
   directions, where a long line breaks, how outlines are filled, a first
   line in a book's own font on the common font's row and at its height;
   and the rule of the covers themselves: the colour says the layout, no
   line names it.
2. The covers of a fixed set of books are drawn and compared with the
   pictures on record (data/cover_pictures.json: a checksum per book). The
   set holds every kind: each style, each cover font, a line of two
   directions, lines of two and three rows, a letter from the chain of
   fonts, a text broken by a hint, a first line in the book's own font.
3. None of the libraries the old drawing went through is loaded.

A difference in part 2 means one of two things. The drawing was changed on
purpose (the code, a cover font, a book's line): then record the new
pictures in the same commit, with the change's line in
data/book_changes.json:

    python scripts/check_cover_picture.py --record

Or nothing was changed and this machine draws another picture: then a
package differs from the lock file, and the run must stop here, in its
first job, before a publish finds every book changed.

    python scripts/check_cover_picture.py                 the check
    python scripts/check_cover_picture.py --record        write the record anew
    python scripts/check_cover_picture.py --all FILE --out DIR
                                                          draw every book of a list of
                                                          configs into DIR and print one
                                                          checksum over all (to compare
                                                          two machines)
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

RECORD = ROOT / "data" / "cover_pictures.json"

# One book of every kind of cover (see the docstring).
BOOKS = [
    "configs/arabic/hafs_inline.yaml",                 # the glyph centred, one line
    "configs/arabic/warsh_inline.yaml",                # ... its line in the book's own font
    "configs/arabic/warsh_ayah.yaml",                  # grey, the glyph centred, one line
    "configs/bilingual/en_sahih_warsh.yaml",           # the book's own font, then a Latin line
    "configs/arabic/indopak_ayah.yaml",
    "configs/bilingual/en_sahih.yaml",                 # grey; a short Latin line
    "configs/bilingual/en_asad_fn.yaml",               # a line of three rows
    "configs/bilingual/sw_barwani.yaml",               # a line a few dots too wide
    "configs/wbw/en_sahih.yaml",                       # the cream style
    "configs/interactive/en_sahih.yaml",               # black and gold with a second line
    "configs/ayah-popup/en_sahih.yaml",                # grey: one ayah per block, the second text in a popup
    "configs/bilingual/ar_mukhtasar.yaml",             # right to left, then left to right
    "configs/bilingual/fa_dari.yaml",                  # Arabic script in the first line's font
    "configs/bilingual/ur_maududi.yaml",               # nastaliq, two rows
    "configs/bilingual/bn_taisirul.yaml",              # the dot from the chain of fonts
    "configs/bilingual/hi_umari.yaml",
    "configs/bilingual/ta_baqavi.yaml",
    "configs/bilingual/ml_hameed.yaml",                # two signs from the chain
    "configs/bilingual/am_sadiq.yaml",
    "configs/bilingual/th_fahad.yaml",                 # broken by a hint
    "configs/bilingual/zh_majian.yaml",                # outlines of the other kind (cubic)
    "configs/bilingual/ja_sato.yaml",
    "configs/bilingual/ko_choi.yaml",                  # the Korean form of the dot
    "configs/bilingual/ru_kuliev.yaml",                # Cyrillic
]


def _title_font() -> bytes:
    from quran_ebook.epub import builder
    from quran_ebook.fonts.manager import get_font_bytes

    return builder._subset_font(get_font_bytes(builder.BASMALA_FONT_KEY),
                                builder._BASMALA_FONT_CODEPOINTS)


def draw(config_path: str, title: bytes) -> tuple[str, bytes]:
    """A book's file name (without ".epub") and its cover picture."""
    from quran_ebook.config.schema import load_config
    from quran_ebook.epub import builder

    config = load_config(ROOT / config_path)
    with contextlib.redirect_stdout(io.StringIO()):
        png = builder.render_cover_png(config, title)
    return Path(config.output_filename).name.removesuffix(".epub"), png


def _font_with_scaled_part(font: bytes, letter: str) -> bytes:
    """A copy of the font in which the letter's glyph is put together from
    a scaled part, so that its outline has points off the half-unit grid."""
    from fontTools.ttLib import TTFont

    tt = TTFont(io.BytesIO(font))
    glyph = tt["glyf"][tt.getBestCmap()[ord(letter)]]
    if not glyph.isComposite():
        raise SystemExit(f"the made-up case needs a letter whose glyph is put "
                         f"together from parts; {letter!r} is not one in this font")
    glyph.components[-1].transform = [[0.7, 0.0], [0.0, 0.7]]
    out = io.BytesIO()
    tt.save(out)
    return out.getvalue()


def made_up_cases() -> list[tuple[bool, str]]:
    """The drawing's own rules on cases made up here."""
    from quran_ebook.epub import cover_picture as cp

    results: list[tuple[bool, str]] = []

    def check(ok: bool, what: str) -> None:
        results.append((bool(ok), what))

    cover_dir = ROOT / "fonts" / "cover"
    sans = (cover_dir / "NotoSans-Regular.ttf").read_bytes()
    arabic = (cover_dir / "ScheherazadeNew-Regular.ttf").read_bytes()
    bengali = (cover_dir / "NotoSansBengali-Regular.ttf").read_bytes()
    fonts = {"sans": sans, "arabic": arabic, "bengali": bengali}
    chain = ("sans", "arabic")

    first = cp.TextLine("ابت", "arabic", cp.FIRST_LINE_SIZE)

    def refused(text: str, font: str = "sans", chain_=chain, fonts_=fonts) -> str:
        """Why a cover with this second line is refused ("" when it is not)."""
        try:
            cp.fonts_used("bilingual", [first, cp.TextLine(text, font, 72)], chain_, fonts_)
        except cp.CoverError as exc:
            return str(exc)
        return ""

    # What is refused.
    check("no cover font has the letter" in refused("中文 · 马坚"),
          "a letter that no cover font has is refused")
    check("no cover font has the letter" in refused("বাংলা", "sans", (), {"sans": sans, "arabic": arabic}),
          "... and so is a letter only a font outside the chain has")
    check("wider than the picture" in refused("x" * 80),
          "a piece wider than the picture with no place to break is refused")
    check("do not cover it" in refused("سورة 12"),
          "digits beside right-to-left text are refused (their rules are not written here)")
    check(refused("Tafsir 2010 (vol. 2)") == "" and cp._levels("Tafsir 2010") == [0] * 11,
          "digits on a line without a right-to-left letter are drawn, left to right")
    check(refused("a\tb") != "", "a tab in a line is refused")
    check("another kind" in refused("عربي （abc） عربي"),
          "brackets of another kind beside right-to-left text are refused")
    check("closes no open bracket" in refused("عربي ([abc) عربي"),
          "brackets that do not close in their turn are refused there")
    check("not closed" in refused("عربي (abc عربي"),
          "a bracket left open is refused there")
    check(refused("می\u200cخواهم · فارسی", "arabic") == ""
          and cp._levels("می\u200cخواهم") == [1] * 8,
          "a joiner inside a Persian word is drawn with its word")
    check("more than the picture holds" in refused(" ".join(["word"] * 60)),
          "more rows than the picture holds are refused")
    check("brackets around right-to-left text" in refused("English (عربي)"),
          "brackets around right-to-left text are refused")
    check(refused("English · Saheeh International (tafsir)") == "",
          "brackets around left-to-right text are drawn")
    # An outline the whole-number drawing does not cover. The refusal is
    # raised while HarfBuzz hands the outline over, and must come out of
    # that call: once it was printed and dropped there, and the glyph drawn
    # without that piece.
    scaled = {"sans": _font_with_scaled_part(sans, "é"), "arabic": arabic}
    check(refused("é") == "" and "half-unit grid" in refused("é", fonts_=scaled),
          "a glyph put together from scaled parts is refused when a book's fonts are gathered")
    scaled_faces = {n: cp._face(d) for n, d in scaled.items()}
    glyphs, _width = cp._shape_line(
        "é", [0], cp._fonts_of("é", "sans", chain, scaled_faces),
        cp._scripts_of("é"), scaled_faces, 72, 0, 1)
    try:
        cp._draw_glyphs(cp._Raster(), glyphs, 0, 100 * cp._ONE)
        stopped = False
    except cp.CoverError:
        stopped = True
    check(stopped, "... and by the drawing itself")

    # Text of two directions.
    check(cp._levels("abc · def") == [0] * 9, "a Latin line runs left to right")
    check(cp._levels("ابت · ثجح") == [1] * 9,
          "the dot between two Arabic words runs with them")
    check(cp._levels("ابت · abc") == [1, 1, 1, 0, 0, 0, 0, 0, 0],
          "the dot between an Arabic and a Latin word runs left to right")
    check(cp._levels("ابت (abc)") == [1, 1, 1, 0, 0, 0, 0, 0, 0],
          "a bracket before a Latin word runs left to right")
    faces = {n: cp._face(d) for n, d in fonts.items()}
    text = "ابت · abc"
    glyphs, _width = cp._shape_line(
        text, cp._levels(text), cp._fonts_of(text, "arabic", chain, faces),
        cp._scripts_of(text), faces, 72, 0, len(text))
    by_run = [g.run_x for g in glyphs]
    check(by_run == sorted(by_run) and glyphs[0].face is faces["arabic"],
          "the Arabic word stands first (left) on a left-to-right line")
    # Two Arabic words whose dot comes from another font are three stretches
    # of right-to-left text: the last word is seen first (leftmost).
    text = "اا · ببببب"
    glyphs, _width = cp._shape_line(
        text, cp._levels(text), cp._fonts_of(text, "sans", chain, faces),
        cp._scripts_of(text), faces, 72, 0, len(text))
    check(sum(1 for g in glyphs if g.run_x == 0) == 5
          and [g.face is faces["arabic"] for g in glyphs[:5]] == [True] * 5,
          "stretches of right-to-left text follow each other from the right")

    # Fonts.
    used = cp.fonts_used("bilingual", [cp.TextLine("বাংলা · abc", "bengali", 72)], chain, fonts)
    check(used == {"bengali", "sans"},
          "a Bengali line takes its dot and its Latin letters from the chain's first font")
    used = cp.fonts_used("bilingual", [cp.TextLine("বাংলা", "bengali", 72)], chain, fonts)
    check(used == {"bengali"}, "a font of the chain that no letter needs is not named")
    used = cp.fonts_used("bilingual", [cp.TextLine("abc · ابت", "sans", 72)], chain, fonts)
    check(used == {"sans", "arabic"}, "an Arabic word on a Latin line comes from the chain")

    # A first line in another font, on the common font's row.
    own = cp.TextLine("ابت", "bengali", 90, row=("arabic", cp.FIRST_LINE_SIZE))
    second = cp.TextLine("abc", "sans", 72)
    plain_rows = cp._arrange("bilingual", [first, second], chain, faces)
    own_rows = cp._arrange("bilingual", [own, second], chain, faces)
    check([row[2] for row in own_rows] == [row[2] for row in plain_rows],
          "a line that names another font's row stands on that row, and the line under it keeps its place")
    used = cp.fonts_used("bilingual", [cp.TextLine("বাংলা", "bengali", 90, row=("arabic", 120))], chain, fonts)
    check(used == {"bengali", "arabic"}, "the font a line takes its row from counts as used")
    try:
        cp.fonts_used("bilingual", [cp.TextLine("abc", "sans", 72, row=("no such font", 120))], chain, fonts)
        why = ""
    except cp.CoverError as exc:
        why = str(exc)
    check("not among the cover's fonts" in why, "a row from a font the cover does not have is refused")

    # The riwayah line in a book's own font: as high as the common font's.
    from quran_ebook.config.registry import FONT_MARKS
    from quran_ebook.fonts.manager import get_font_bytes

    def alef(face) -> tuple[int, int]:
        extents = face.font.get_glyph_extents(face.font.get_nominal_glyph(0x0627))
        return abs(extents.height), face.upem

    common_height, common_upem = alef(faces["arabic"])
    for key, look in FONT_MARKS.items():
        if look.riwayah_line is None:
            continue
        height, upem = alef(cp._face(get_font_bytes(key)))
        by_rule = round(cp.FIRST_LINE_SIZE * common_height * upem / (common_upem * height))
        check(look.riwayah_line.cover_size == by_rule,
              f"the riwayah line of {key} is as high as the common font's ({by_rule} dots by the rule)")

    # A cover's colour says how the book's text is laid out (it flows, one
    # ayah per block, word by word), whatever a tap opens: on EVERY config
    # that can be built. And no line of a cover names the layout: on the
    # books of the release set and of the record.
    from quran_ebook.config.schema import _VARIANT_STRUCT, load_config
    from quran_ebook.epub import builder

    black, grey, cream = "#1A1A1A", "#B0B0B0", "#F5F0E8"
    colour_of = {"flow": black, "ayah": grey, "word": cream}
    layout_names = ("آية بآية", "كلمة بكلمة", "تفاعلي")
    published = {line.strip() for line in (ROOT / "release_set.txt").read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.startswith("#")} | set(BOOKS)
    every = sorted(str(path.relative_to(ROOT)) for path in (ROOT / "configs").rglob("*.yaml"))
    off_colour, off_glyph, named = [], [], []
    for path in every:
        config = load_config(ROOT / path)
        style, plan = builder.cover_plan(config)
        background, _glyph, _text, centred = cp.STYLES[style]
        if background != colour_of[_VARIANT_STRUCT[config.layout.structure][0]]:
            off_colour.append(path)
        if centred != (len(plan) == 1):
            off_glyph.append(path)
        if path in published and any(word in line.text for line in plan for word in layout_names):
            named.append(path)
    check(len(every) > 600 and published <= set(every), "every config is read for the cover's rules")
    check(not off_colour, f"a cover's colour says the layout on all {len(every)} configs (black: the text "
                          "flows, grey: one ayah per block, cream: word by word)"
                          + (f"; not so: {', '.join(off_colour[:8])}" if off_colour else ""))
    check(not off_glyph, "the glyph is centred on a cover with one line and raised on every other"
                         + (f"; not so: {', '.join(off_glyph[:8])}" if off_glyph else ""))
    check(not named, f"no line of a cover names the layout ({len(published)} books: the release set and the record)"
                     + (f"; one does: {', '.join(named[:8])}" if named else ""))

    # Breaking.
    def rows(text_: str, font: str = "sans", size: int = 72) -> int:
        return len(cp._lay_out(cp.TextLine(text_, font, size), chain, faces))

    check(rows("English · Saheeh International") == 1, "a short line is one row")
    one_space = cp._lay_out(cp.TextLine("English · Saheeh", "sans", 72), chain, faces)
    more_spaces = cp._lay_out(cp.TextLine("  English  ·   Saheeh ", "sans", 72), chain, faces)
    check(len(one_space) == 1 and one_space[0][1] == more_spaces[0][1],
          "several spaces are drawn as one, and none at a line's ends")
    check(rows("English · Muhammad Asad (The Message of the Quran, Annotated)") == 3,
          "a long line is broken at spaces, as many rows as it needs")
    check(cp._break_places("ab cd") == [3], "a line may end after a space")
    check(cp._break_places("Tafhim ul-Quran") == [7, 10],
          "... and after a hyphen inside a word")
    check(cp._break_places("a - b") == [2, 4], "... not after a hyphen that stands alone")
    plain = next(iter(cp.BREAK_HINTS))
    check(len(cp._break_places(plain)) == cp.BREAK_HINTS[plain].count("|"),
          "a text without spaces may end where its hint says")
    check(all(cut.replace("|", "") == plain_ for plain_, cut in cp.BREAK_HINTS.items()),
          "every hint is its text with the places marked, nothing else")

    # The dots.
    def filled(points: list[tuple[int, int]]) -> dict[tuple[int, int], int]:
        raster = cp._Raster()
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
            raster.line(x1, y1, x2, y2)
        return {(y, x): v for y, a, b, v in raster.spans() for x in range(a, b)}

    one = cp._ONE
    square = filled([(2 * one, 2 * one), (5 * one, 2 * one), (5 * one, 4 * one), (2 * one, 4 * one)])
    check(square == {(y, x): 255 for y in (2, 3) for x in (2, 3, 4)},
          "a square on whole dots fills exactly its dots")
    half = filled([(2 * one + 128, 2 * one), (4 * one + 128, 2 * one),
                   (4 * one + 128, 3 * one), (2 * one + 128, 3 * one)])
    check(half == {(2, 2): 128, (2, 3): 255, (2, 4): 128},
          "a square that starts half a dot in covers half of its first and last dot")
    both = filled([(0, 0), (3 * one, 0), (3 * one, one), (0, one)][::-1])
    check(both == {(0, 0): 255, (0, 1): 255, (0, 2): 255},
          "an outline drawn the other way round fills the same")
    tilted = [(one + 40, one + 10), (4 * one + 90, one + 70), (3 * one + 20, 4 * one + 200), (one + 5, 3 * one + 30)]
    check(filled(tilted) == filled(tilted[::-1]),
          "... dot for dot, also for a shape that lies askew")

    def pieces(points: list[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
        return [(x1, y1, x2, y2) for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1])]

    left = [(0, 0), (3 * one, 0), (3 * one, 2 * one), (0, 2 * one)]
    right = [(2 * one, 0), (5 * one, 0), (5 * one, 2 * one), (2 * one, 2 * one)]
    raster = cp._Raster()
    cp._feed(raster, pieces(left))
    cp._feed(raster, pieces(right[::-1]))
    union = {(y, x): v for y, a, b, v in raster.spans() for x in range(a, b)}
    check(union == {(y, x): 255 for y in (0, 1) for x in range(5)},
          "two glyphs that overlap, drawn opposite ways round, cut no hole into each other")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--record", action="store_true",
                        help="write the pictures' checksums anew (after a change made on purpose)")
    parser.add_argument("--all", metavar="FILE",
                        help="draw every book of this list of config paths")
    parser.add_argument("--out", metavar="DIR", help="with --all: keep the pictures here")
    args = parser.parse_args()

    import os
    os.chdir(ROOT)
    title = _title_font()

    if args.all:
        paths = [line.strip() for line in Path(args.all).read_text().splitlines()
                 if line.strip() and not line.startswith("#")]
        out = Path(args.out) if args.out else None
        if out:
            out.mkdir(parents=True, exist_ok=True)
        over_all = hashlib.sha256()
        rows = []
        for path in paths:
            name, png = draw(path, title)
            digest = hashlib.sha256(png).hexdigest()
            rows.append(f"{digest}  {name}")
            if out:
                (out / f"{name}.png").write_bytes(png)
        rows.sort(key=lambda row: row.split("  ")[1])
        for row in rows:
            over_all.update(row.encode() + b"\n")
        if out:
            (out / "covers.sha256").write_text("\n".join(rows) + "\n")
        print(f"{len(rows)} covers drawn; one checksum over all: {over_all.hexdigest()}")
        return 0

    failed = 0
    cases = made_up_cases()
    for ok, what in cases:
        if not ok:
            failed += 1
            print(f"FAILED  {what}")
    print(f"{len(cases) - sum(1 for ok, _ in cases if not ok)} of {len(cases)} "
          f"made-up cases as they should be")

    drawn = {}
    for path in BOOKS:
        name, png = draw(path, title)
        drawn[name] = hashlib.sha256(png).hexdigest()
    if args.record:
        RECORD.write_text(json.dumps(
            {"_about": "The cover pictures of a fixed set of books, by checksum: "
                       "scripts/check_cover_picture.py draws them anew on every "
                       "machine and compares. Written by its --record.",
             "covers": dict(sorted(drawn.items()))},
            ensure_ascii=False, indent=2) + "\n")
        print(f"recorded the pictures of {len(drawn)} covers in {RECORD.relative_to(ROOT)}")
    else:
        if not RECORD.exists():
            print(f"FAILED  no record of cover pictures ({RECORD.relative_to(ROOT)})")
            return 1
        on_record = json.loads(RECORD.read_text())["covers"]
        differ = sorted(name for name in drawn if on_record.get(name) != drawn[name])
        gone = sorted(set(on_record) - set(drawn))
        if differ or gone:
            failed += 1
            for name in differ:
                print(f"FAILED  the cover of {name} is not the picture on record")
            for name in gone:
                print(f"FAILED  on record, not drawn: {name}")
            print("        Either the drawing was changed on purpose (then: --record, in the\n"
                  "        same commit as the change and its line in data/book_changes.json),\n"
                  "        or this machine draws another picture (a package that is not the\n"
                  "        lock file's).")
        else:
            print(f"{len(drawn)} of {len(drawn)} covers are the pictures on record")

    old = sorted(m for m in ("weasyprint", "PIL", "cairocffi", "gi", "pydyf") if m in sys.modules)
    if old:
        failed += 1
        print(f"FAILED  drawing a cover loaded {', '.join(old)}")
    else:
        print("no library of the old drawing was loaded")

    if failed:
        print("COVER CHECK FAILED")
        return 1
    print("COVER CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
