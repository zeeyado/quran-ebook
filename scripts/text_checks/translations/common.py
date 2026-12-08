"""Shared helpers of the translation intake check.

Read-only: nothing here writes outside the work folder and the result
folder that the caller names. No network: `offline_guard()` refuses every
request (httpx and raw sockets) and sets the builder's cache policy to
"offline", so a cache miss stops the run instead of fetching.
"""
from __future__ import annotations

import bisect
import json
import math
import re
import socket
import unicodedata
from pathlib import Path

import regex


def repo_root() -> Path:
    """The repository this folder lives in (found by walking up)."""
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "release_set.txt").exists() and (p / "src" / "quran_ebook").is_dir():
            return p
    raise SystemExit("repository root not found above " + str(here))


# The package of THIS tree comes first, also when a script runs isolated (-I) or in a copy
# of the repository beside an installed one: a check must read the loaders and the repair
# file of the tree it stands in, not those of the installed package.
import sys  # noqa: E402

if str(repo_root() / "src") not in sys.path:
    sys.path.insert(0, str(repo_root() / "src"))

TRIED_REQUESTS: list[str] = []


def offline_guard() -> None:
    """Refuse every network request; make the builder's cache offline."""
    import httpx

    def refuse(self, request, *a, **k):
        TRIED_REQUESTS.append(str(request.url))
        raise httpx.ConnectError("refused by the intake check (no network)")

    httpx.Client.send = refuse

    def no_connect(self, *a, **k):
        TRIED_REQUESTS.append("socket " + repr(a)[:80])
        raise OSError("refused by the intake check (no network)")

    socket.socket.connect = no_connect
    socket.socket.connect_ex = no_connect
    from quran_ebook.data.cache import set_stale_policy
    set_stale_policy("offline")


# ---------------------------------------------------------------------------
# Ayah keys
# ---------------------------------------------------------------------------

def ayah_list(counts: list[int]) -> list[tuple[int, int]]:
    return [(s, a) for s, n in enumerate(counts, 1) for a in range(1, n + 1)]


def k(s: int, a: int) -> str:
    return f"{s}:{a}"


def parse_k(key: str) -> tuple[int, int]:
    s, a = key.split(":")
    return int(s), int(a)


# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------

_WS = re.compile(r"\s+")


def squash(t: str) -> str:
    return _WS.sub(" ", t).strip()


def nfc(t: str) -> str:
    return unicodedata.normalize("NFC", t)


_NOT_LMN = regex.compile(r"[^\p{L}\p{M}\p{N}]+")
_LM = regex.compile(r"[\p{L}\p{M}]")


def letters_key(t: str) -> str:
    """NFC, case-folded; letters, marks and digits kept, all else a space."""
    return _NOT_LMN.sub(" ", nfc(t).casefold()).strip()


def grams(t: str, n: int = 3) -> set[str]:
    if len(t) < n:
        return {t} if t else set()
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def contain(big: set, small: set) -> float:
    """How much of `small` is inside `big` (share of small's grams)."""
    if not small:
        return 0.0
    return len(big & small) / len(small)


def count_letters(t: str) -> int:
    """Letters and marks (digits, punctuation, spaces not counted)."""
    return len(_LM.findall(nfc(t)))


_AR_FOLD = {
    "ٱ": "ا", "آ": "ا", "أ": "ا", "إ": "ا",
    "ى": "ي", "ی": "ي", "ئ": "ي",
    "ؤ": "و", "ة": "ه", "ک": "ك",
}


def arabic_skeleton(t: str) -> str:
    """Base letters only (category Lo), variants of alif/ya/ta folded; words
    kept apart by single spaces. For telling refrains from repeats and for
    the Arabic length."""
    out = []
    for ch in t:
        if ch.isspace():
            out.append(" ")
        elif unicodedata.category(ch) == "Lo":
            out.append(_AR_FOLD.get(ch, ch))
    return squash("".join(out))


# ---------------------------------------------------------------------------
# Scripts by Unicode block (marks belong to their block's script, so an
# Arabic fatha in a Hindi text counts as Arabic; combining marks of the
# general blocks are neutral)
# ---------------------------------------------------------------------------

_BLOCKS = [
    (0x0041, 0x024F, "Latin"), (0x0250, 0x02AF, "Latin"), (0x02B0, 0x02FF, "Latin"),
    (0x0300, 0x036F, None), (0x0370, 0x03FF, "Greek"), (0x0400, 0x052F, "Cyrillic"),
    (0x0530, 0x058F, "Armenian"), (0x0590, 0x05FF, "Hebrew"), (0x0600, 0x06FF, "Arabic"),
    (0x0700, 0x074F, "Syriac"), (0x0750, 0x077F, "Arabic"), (0x0780, 0x07BF, "Thaana"),
    (0x07C0, 0x07FF, "NKo"), (0x0860, 0x086F, "Syriac"), (0x0870, 0x08FF, "Arabic"),
    (0x0900, 0x097F, "Devanagari"), (0x0980, 0x09FF, "Bengali"), (0x0A00, 0x0A7F, "Gurmukhi"),
    (0x0A80, 0x0AFF, "Gujarati"), (0x0B00, 0x0B7F, "Oriya"), (0x0B80, 0x0BFF, "Tamil"),
    (0x0C00, 0x0C7F, "Telugu"), (0x0C80, 0x0CFF, "Kannada"), (0x0D00, 0x0D7F, "Malayalam"),
    (0x0D80, 0x0DFF, "Sinhala"), (0x0E00, 0x0E7F, "Thai"), (0x0E80, 0x0EFF, "Lao"),
    (0x0F00, 0x0FFF, "Tibetan"), (0x1000, 0x109F, "Myanmar"), (0x10A0, 0x10FF, "Georgian"),
    (0x1100, 0x11FF, "Hangul"), (0x1200, 0x139F, "Ethiopic"), (0x13A0, 0x13FF, "Cherokee"),
    (0x1400, 0x167F, "CanadianSyllabics"), (0x1780, 0x17FF, "Khmer"), (0x1800, 0x18AF, "Mongolian"),
    (0x1AB0, 0x1AFF, None), (0x1C80, 0x1C8F, "Cyrillic"), (0x1D00, 0x1DBF, "Latin"),
    (0x1DC0, 0x1DFF, None), (0x1E00, 0x1EFF, "Latin"), (0x1F00, 0x1FFF, "Greek"),
    (0x2C60, 0x2C7F, "Latin"), (0x2D30, 0x2D7F, "Tifinagh"), (0x2DE0, 0x2DFF, "Cyrillic"),
    (0x2E80, 0x2FDF, "CJK"), (0x3000, 0x303F, "CJK"), (0x3040, 0x30FF, "CJK"),
    (0x3100, 0x312F, "CJK"), (0x3130, 0x318F, "Hangul"), (0x31F0, 0x31FF, "CJK"),
    (0x3400, 0x4DBF, "CJK"), (0x4E00, 0x9FFF, "CJK"), (0xA000, 0xA4CF, "Yi"),
    (0xA4D0, 0xA4FF, "Lisu"), (0xA500, 0xA63F, "Vai"), (0xA640, 0xA69F, "Cyrillic"),
    (0xA720, 0xA7FF, "Latin"), (0xA8E0, 0xA8FF, "Devanagari"), (0xAB30, 0xAB6F, "Latin"),
    (0xAC00, 0xD7AF, "Hangul"), (0xF900, 0xFAFF, "CJK"), (0xFB00, 0xFB06, "Latin"),
    (0xFB13, 0xFB17, "Armenian"), (0xFB1D, 0xFB4F, "Hebrew"), (0xFB50, 0xFDFF, "Arabic"),
    (0xFE20, 0xFE2F, None), (0xFE70, 0xFEFE, "Arabic"), (0xFF00, 0xFFEF, "CJK"),
    (0x1E900, 0x1E95F, "Adlam"), (0x20000, 0x3134F, "CJK"),
]
_BLOCK_STARTS = [b[0] for b in _BLOCKS]


def script_of(ch: str) -> str | None:
    """Script of a letter or mark by its block; None for anything else
    (digits, punctuation, spaces, neutral combining marks)."""
    cat = unicodedata.category(ch)
    if cat[0] not in "LM":
        return None
    cp = ord(ch)
    i = bisect.bisect_right(_BLOCK_STARTS, cp) - 1
    if i >= 0 and _BLOCKS[i][0] <= cp <= _BLOCKS[i][1]:
        return _BLOCKS[i][2]
    return f"Other-{cp >> 8:03X}xx"


def char_name(ch: str) -> str:
    try:
        return unicodedata.name(ch)
    except ValueError:
        return "(no name)"


def u_plus(ch: str) -> str:
    return f"U+{ord(ch):04X}"


# ---------------------------------------------------------------------------
# Robust statistics
# ---------------------------------------------------------------------------

def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if not n:
        return float("nan")
    m = n // 2
    return s[m] if n % 2 else (s[m - 1] + s[m]) / 2


def mad_scale(xs: list[float], med: float | None = None) -> float:
    if med is None:
        med = median(xs)
    return 1.4826 * median([abs(x - med) for x in xs])


def log_ratio(num: int, den: int) -> float:
    return math.log((num + 1) / (den + 1))


# ---------------------------------------------------------------------------
# IO
# ---------------------------------------------------------------------------

def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.rename(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def cut(t: str, n: int = 160) -> str:
    t = t.replace("\t", " ").replace("\n", " ").replace("\r", " ")
    return t if len(t) <= n else t[: n - 1] + "…"


class TSV:
    """A tab-separated table, written once at the end."""

    def __init__(self, path: Path, header: list[str]):
        self.path = path
        self.header = header
        self.rows: list[list] = []

    def add(self, *row) -> None:
        assert len(row) == len(self.header), (self.path.name, row)
        self.rows.append([("" if v is None else str(v)).replace("\t", " ").replace("\n", " ")
                          for v in row])

    def write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as f:
            f.write("\t".join(self.header) + "\n")
            for r in self.rows:
                f.write("\t".join(r) + "\n")
