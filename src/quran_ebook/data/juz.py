"""The thirty parts (juz, para): where each starts in a book, and its name.

Three divisions are in the books:

- Hafs books keep the division of the Quran.com API's `juz_number` field,
  which is the Madinah mushaf's (King Fahd Complex).
- Warsh books keep the publisher's own field (`jozz` in the King Fahd
  Complex's Warsh data). Mapped to Hafs numbering with the alignment table,
  it starts at the same places as the Madinah division in 29 parts; part 4
  starts one ayah earlier, at "lan tanalu" (Hafs 3:92, where the Warsh text
  has its hizb sign).
- Books in the IndoPak script take the subcontinent division of the table
  below, not the API's field (the API gives the Madinah division whatever
  the script). It differs from the Madinah division in seven parts.

`juz_division` is the one place that decides which division a book takes,
by its script.

Each part's name is the first words of its first ayah in the book's own
text. Who names the parts, and how, differs by tradition:

- The Indian subcontinent names all thirty by their opening words, and the
  IndoPak books show those names; every one stands at its part's start.
- With the Madinah mushaf the parts are mostly numbered. Arabic lists that
  do name all thirty take the opening words at the Madinah start, so six
  parts of the Hafs books in the Madinah script are named otherwise than
  in the subcontinent, where the part starts an ayah or more away.
- The Maghreb names no part. Its unit is the hizb (sixty of them), each
  known by its opening words, and a part starts with an odd hizb. So a
  Warsh book's names are the opening words at the Warsh starts, with no
  exception: they are the names of the hizb that starts there, as the
  index of the ahzab in the Moroccan Ministry of Awqaf's mushaf lists them
  (compared by their first words, 2026-11-21: all thirty).

In the Hafs books two parts that start with a surah are named after that
surah's second ayah, as they are in use in the subcontinent: part 1 after
2:1 ("alif lam mim", not the Fatiha), and in the Madinah script part 14
after 15:2 ("rubama") where it starts at 15:1 (IndoPak starts it at 15:2).
The link still goes to the part's start. The number of words is in the
tables below, with the name's plain letters as a check: the build stops
when the words it takes do not spell them. The letters are a check only; a
book shows the words as its own text writes them.

The Warsh books also list the sixty ahzab (hizb), after the thirty parts:
where each starts and its name, the first words there (`hizb_names`, and
the tables at the end of this module).
"""

import re
import unicodedata

from ..models import Mushaf

# The IndoPak division: the first ayah of each part, Hafs numbering.
# Sources: the 15-line IndoPak mushaf (Qudratullah, 610 pages; the page
# layout the IndoPak books use, from QUL's mushaf layout 12) and the
# 16-line IndoPak mushaf (548 pages, Quran.com mushaf 7) open every part on
# a new page at these ayahs; Quran.com's division for its two IndoPak
# mushafs (api.qurancdn.com, juzs?mushaf=6 and 7) gives the same 30 starts,
# and so does Dawat-e-Islami's online Quran (dawateislami.net, para 1 to
# 30). The seven that differ from the Madinah division: 3:92, 5:83, 9:94,
# 15:2, 27:60, 29:45, 36:22 (Madinah: 3:93, 5:82, 9:93, 15:1, 27:56,
# 29:46, 36:28). Checked 2026-11-20.
INDOPAK_JUZ_STARTS = (
    (1, 1), (2, 142), (2, 253), (3, 92), (4, 24), (4, 148), (5, 83), (6, 111),
    (7, 88), (8, 41), (9, 94), (11, 6), (12, 53), (15, 2), (17, 1), (18, 75),
    (21, 1), (23, 1), (25, 21), (27, 60), (29, 45), (33, 31), (36, 22), (39, 32),
    (41, 47), (46, 1), (51, 31), (58, 1), (67, 1), (78, 1),
)

# The names: {part: (how many words, their plain letters)}, taken from the
# part's first ayah; or {part: (words, letters, (surah, ayah))}, taken from
# that ayah (in the book's own numbering). The usual names of the
# subcontinent (as Dawat-e-Islami's online Quran lists them), where each
# part starts in the IndoPak division.
_NAMES_INDOPAK = {
    1: (1, "الم", (2, 1)), 2: (1, "سيقول"), 3: (2, "تلك الرسل"), 4: (2, "لن تنالوا"),
    5: (1, "والمحصنت"), 6: (3, "لا يحب الله"), 7: (2, "واذا سمعوا"),
    8: (2, "ولو اننا"), 9: (2, "قال الملا"), 10: (1, "واعلموا"),
    11: (1, "يعتذرون"), 12: (3, "وما من دابة"), 13: (2, "وما ابري"),
    14: (1, "ربما"), 15: (2, "سبحن الذي"), 16: (2, "قال الم"),
    17: (2, "اقترب للناس"), 18: (2, "قد افلح"), 19: (2, "وقال الذين"),
    20: (2, "امن خلق"), 21: (3, "اتل ما اوحي"), 22: (2, "ومن يقنت"),
    23: (2, "وما لي"), 24: (2, "فمن اظلم"), 25: (2, "اليه يرد"), 26: (1, "حم"),
    27: (3, "قال فما خطبكم"), 28: (3, "قد سمع الله"), 29: (2, "تبرك الذي"),
    30: (1, "عم"),
}
# The Madinah division: of the seven parts that start elsewhere, six take
# the first words of their own start (as Arabic Wikipedia's list of the
# parts names them, shortened to one to three words: part 7 is its first
# word alone, "latajidanna", so the name does not cut a phrase in two);
# part 14 starts at 15:1 and is named after 15:2.
_NAMES_MADINAH = {
    **_NAMES_INDOPAK,
    4: (2, "كل الطعام"), 7: (1, "لتجدن"), 11: (2, "انما السبيل"),
    14: (1, "ربما", (15, 2)), 20: (3, "فما كان جواب"), 21: (2, "ولا تجدلوا"),
    23: (2, "وما انزلنا"),
}
# Warsh: the Madinah starts, but part 4 at "lan tanalu" (see above). Every
# name is the opening of the part's own first ayah: part 1 "al-hamdu
# lillah" (the Warsh count has no basmala ayah) and part 14 "alif lam ra",
# the names of hizb 1 and hizb 27 in the Maghreb.
_NAMES_WARSH = {
    **_NAMES_MADINAH,
    1: (2, "الحمد لله"), 4: _NAMES_INDOPAK[4], 14: (1, "الر"),
}

_NAMES = {"indopak": _NAMES_INDOPAK, "madinah": _NAMES_MADINAH, "warsh": _NAMES_WARSH}

# Scripts whose text the names are taken from. A book in another script
# (the per-page glyph codes of the QCF fonts, the tajweed text) shows the
# numbers alone.
_NAMED_SCRIPTS = {"qpc_uthmani_hafs", "qpc_uthmani_warsh", "text_indopak", "text_indopak_nastaleeq"}


def juz_division(script: str) -> str:
    """Which division of the thirty parts a book in this script takes."""
    if script.startswith("text_indopak"):
        return "indopak"
    if script == "qpc_uthmani_warsh":
        return "warsh"
    return "madinah"


def apply_juz_division(mushaf: Mushaf) -> None:
    """Give every ayah the part it has in the book's division (in place).

    Books in the IndoPak script take the table above; every other book keeps
    the field its source gave. Either way the parts must run 1 to 30 in
    order, each starting once.
    """
    if juz_division(mushaf.script) == "indopak":
        starts = {key: n for n, key in enumerate(INDOPAK_JUZ_STARTS, 1)}
        juz = 0
        for surah in mushaf.surahs:
            for ayah in surah.ayahs:
                juz = starts.get((surah.number, ayah.ayah_number), juz)
                ayah.juz_number = juz
    seen = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.juz_number is None:
                return  # a source without the field: the book has no juz page
            if not seen or ayah.juz_number != seen[-1]:
                seen.append(ayah.juz_number)
    if seen != list(range(1, 31)):
        raise ValueError(f"the parts of this book do not run 1 to 30 in order: {seen}")


# The pause signs of the Hafs and Warsh texts, written on the last letter
# of a word (U+06D6 to U+06DB). In the IndoPak text a pause sign is a token
# of its own, glued to its word by a no-break space (the loader).
_PAUSE_SIGNS_RE = re.compile("[\u06D6-\u06DB]")
_LETTER_RE = re.compile("[\u0621-\u064A\u066E-\u066F\u0671-\u06D3]")
_PRIVATE_USE_RE = re.compile("[\uE000-\uF8FF]")


def juz_name(ayah_text: str, words: int) -> str:
    """The first `words` words of an ayah as the book's text writes them.

    Markup is left out, and so is a pause sign: a sign glued on by a
    no-break space (IndoPak), a sign token of its own, or a sign written on
    the word's last letter (Hafs, Warsh).
    """
    found = []
    for token in re.sub(r"<[^>]*>", "", ayah_text).split(" "):
        token = _PAUSE_SIGNS_RE.sub("", token.split(" ")[0])
        if _LETTER_RE.search(token):
            found.append(token)
        if len(found) == words:
            break
    name = " ".join(found)
    if _PRIVATE_USE_RE.search(name):
        raise ValueError(f"a juz name holds a character of the font's own: {name!r}")
    return name


# Letter forms that one text writes one way and another text another way
_FOLD = str.maketrans({
    "ٱ": "ا", "أ": "ا", "إ": "ا", "آ": "ا",
    "ی": "ي", "ى": "ي", "ے": "ي", "ۓ": "ي",
    "ئ": "ي", "ؤ": "و", "ک": "ك", "ہ": "ه",
})


def plain_letters(text: str) -> str:
    """The letters of a text, for the check: no marks, one form per letter."""
    out = []
    for ch in unicodedata.normalize("NFC", text).translate(_FOLD):
        if ch == " ":
            out.append(" ")
        elif _LETTER_RE.match(ch):
            out.append(ch)
    return " ".join("".join(out).split())


def juz_names(mushaf: Mushaf) -> dict[int, str]:
    """{part: its name in this book}, or {} for a script the names are not taken from.

    Stops the build when a name does not spell the letters the table expects.
    """
    if mushaf.script not in _NAMED_SCRIPTS:
        return {}
    table = _NAMES[juz_division(mushaf.script)]
    first: dict[int, tuple[int, int, str]] = {}
    texts: dict[tuple[int, int], str] = {}
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            if ayah.juz_number is None:
                return {}
            texts[(surah.number, ayah.ayah_number)] = ayah.text
            if ayah.juz_number not in first:
                first[ayah.juz_number] = (surah.number, ayah.ayah_number, ayah.text)
    names = {}
    for juz, (surah, ayah, text) in sorted(first.items()):
        words, letters, *other = table[juz]
        if other:
            # named after another ayah than its start (part 1, part 14)
            surah, ayah = other[0]
            text = texts[(surah, ayah)]
        name = juz_name(text, words)
        if plain_letters(name) != letters:
            raise ValueError(
                f"juz {juz} (starts {surah}:{ayah}): its name from the text is "
                f"{name!r}, letters {plain_letters(name)!r}, expected {letters!r}"
            )
        names[juz] = name
    return names


# The sixty ahzab of the Warsh books: the first ayah of each hizb, in the
# Warsh text's own numbering. Worked out from the publisher's own file (the
# King Fahd Complex's Warsh data, version 2.1): its part field gives where
# each part starts, and a part is two ahzab of eight eighths each. The file
# writes the sign U+06DE where an eighth starts, except where an eighth
# starts with a surah (there the print has the surah's header), so the
# second hizb of a part starts at its ninth eighth: at a sign, or at the
# first ayah of a surah (which surah starts are eighths was chosen by the
# eighths' lengths). Every hizb starts at the start of an ayah; hizb 2n-1
# starts where part n starts. Their opening words are the names in the
# index of the ahzab of the Moroccan Ministry of Awqaf's mushaf (compared 60
# of 60, 2026-11-21), which bears out every start.
WARSH_HIZB_STARTS = (
    (1, 1), (2, 75), (2, 141), (2, 201), (2, 251), (3, 15), (3, 91), (3, 171),
    (4, 24), (4, 86), (4, 147), (5, 25), (5, 84), (6, 37), (6, 112), (7, 4),
    (7, 87), (7, 171), (8, 41), (9, 34), (9, 94), (10, 26), (11, 6), (11, 83),
    (12, 53), (13, 21), (15, 1), (16, 51), (17, 1), (17, 99), (18, 74), (20, 1),
    (21, 1), (22, 1), (23, 1), (24, 21), (25, 21), (26, 111), (27, 58), (28, 51),
    (29, 46), (31, 21), (33, 31), (34, 24), (36, 27), (37, 145), (39, 31), (40, 41),
    (41, 46), (43, 23), (46, 1), (48, 18), (51, 31), (55, 1), (58, 1), (62, 1),
    (67, 1), (72, 1), (78, 1), (87, 1),
)

# The names: {hizb: (how many words, their plain letters)}, taken from the
# hizb's first ayah. The words are those of the index of the ahzab in the
# Moroccan Ministry of Awqaf's mushaf; the letters are those of the Warsh
# text, which spells some words otherwise than the index does. Where the
# index writes "ya ayyuha" and "ya qawmi" as two words, the text writes one
# (hizb 20, 34, 36, 48), so the number of words there is one less than in
# the index.
_HIZB_NAMES_WARSH = {
    1: (4, "الحمد لله رب العلمين"), 2: (2, "واذا لقوا"), 3: (1, "سيقول"),
    4: (2, "واذكروا الله"), 5: (2, "تلك الرسل"), 6: (2, "قل اونبيكم"),
    7: (2, "لن تنالوا"), 8: (1, "يستبشرون"), 9: (1, "والمحصنت"),
    10: (5, "الله لا اله الا هو"), 11: (5, "لا يحب الله الجهر بالسوء"),
    12: (2, "قال رجلن"), 13: (1, "لتجدن"), 14: (2, "انما يستجيب"),
    15: (2, "ولو اننا"), 16: (3, "فما كان دعويهم"), 17: (2, "قال الملا"),
    18: (2, "واذ نتقنا"), 19: (1, "واعلموا"), 20: (5, "يايها الذين ءامنوا ان كثيرا"),
    21: (2, "انما السبيل"), 22: (3, "للذين احسنوا الحسني"), 23: (3, "وما من دابة"),
    24: (2, "والي مدين"), 25: (3, "وما ابري نفسي"), 26: (2, "افمن يعلم"),
    27: (1, "الر"), 28: (4, "وقال الله لا تتخذوا"), 29: (1, "سبحن"),
    30: (2, "اولم يروا"), 31: (3, "قال الم اقل"), 32: (1, "طه"), 33: (1, "اقترب"),
    34: (4, "يايها الناس اتقوا ربكم"), 35: (3, "قد افلح المومنون"),
    36: (7, "يايها الذين ءامنوا لا تتبعوا خطوت الشيطن"), 37: (4, "وقال الذين لا يرجون"),
    38: (2, "قالوا انومن"), 39: (3, "فما كان جواب"), 40: (2, "ولقد وصلنا"),
    41: (2, "ولا تجدلوا"), 42: (2, "ومن يسلم"), 43: (2, "ومن يقنت"),
    44: (3, "قل من يرزقكم"), 45: (2, "وما انزلنا"), 46: (1, "فنبذنه"),
    47: (2, "فمن اظلم"), 48: (1, "ويقوم"), 49: (4, "اليه يرد علم الساعة"),
    50: (3, "قل اولو جيتكم"), 51: (1, "حم"), 52: (5, "لقد رضي الله عن المومنين"),
    53: (3, "قال فما خطبكم"), 54: (1, "الرحمن"), 55: (3, "قد سمع الله"),
    56: (2, "يسبح لله"), 57: (1, "تبرك"), 58: (3, "قل اوحي الي"),
    59: (2, "عم يتساءلون"), 60: (3, "سبح اسم ربك"),
}


def hizb_names(mushaf: Mushaf) -> dict[int, tuple[int, int, str]]:
    """{hizb: (surah, ayah, its name)}: the sixty ahzab of a Warsh book, or {} for another script.

    Stops the build when a start is not an ayah of the book or the starts
    are not in reading order, when a start that does not open a surah has
    no hizb sign in the publisher's text, when an odd hizb does not start
    where its part starts, or when a name does not spell the letters the
    table expects.
    """
    if mushaf.script != "qpc_uthmani_warsh":
        return {}
    order: dict[tuple[int, int], int] = {}
    ayahs = {}
    part_starts = []
    for surah in mushaf.surahs:
        for ayah in surah.ayahs:
            key = (surah.number, ayah.ayah_number)
            order[key] = len(order)
            ayahs[key] = ayah
            if ayah.juz_number is None:
                raise ValueError(f"{key[0]}:{key[1]} has no part: the ahzab cannot be checked against the parts")
            if not part_starts or ayah.juz_number != ayahs[part_starts[-1]].juz_number:
                part_starts.append(key)
    if len(part_starts) != 30 or len(WARSH_HIZB_STARTS) != 60:
        raise ValueError(f"{len(part_starts)} parts and {len(WARSH_HIZB_STARTS)} ahzab: expected 30 and 60")
    names = {}
    before = -1
    for hizb, key in enumerate(WARSH_HIZB_STARTS, 1):
        surah, ayah_number = key
        ayah = ayahs.get(key)
        if ayah is None:
            raise ValueError(f"hizb {hizb}: {surah}:{ayah_number} is no ayah of this book")
        if order[key] <= before:
            raise ValueError(f"hizb {hizb}: {surah}:{ayah_number} does not come after the hizb before it")
        before = order[key]
        if ayah_number != 1 and not ayah.hizb_marker:
            raise ValueError(f"hizb {hizb}: {surah}:{ayah_number} has no hizb sign in the text")
        if hizb % 2 and part_starts[hizb // 2] != key:
            part = hizb // 2 + 1
            raise ValueError(
                f"hizb {hizb} starts at {surah}:{ayah_number}, part {part} at "
                f"{part_starts[hizb // 2][0]}:{part_starts[hizb // 2][1]}: they must start together"
            )
        words, letters = _HIZB_NAMES_WARSH[hizb]
        name = juz_name(ayah.text, words)
        if plain_letters(name) != letters:
            raise ValueError(
                f"hizb {hizb} (starts {surah}:{ayah_number}): its name from the text is "
                f"{name!r}, letters {plain_letters(name)!r}, expected {letters!r}"
            )
        names[hizb] = (surah, ayah_number, name)
    return names
