"""QUL (Quranic Universal Library) API data loader.

Fetches translations and tafsirs from qul.tarteel.ai. The QUL API
provides 193 translations and 114 tafsirs — a superset of Quran.com's
catalog, including Al-Mukhtasar (31 languages) and 94 QUL-exclusive
tafsirs.

No authentication required. Response format is similar to Quran.com v4.
"""

import hashlib

import click
import httpx

from .cache import cache_get, cache_set

QUL_BASE_URL = "https://qul.tarteel.ai/api/v1"

MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds


# ---------------------------------------------------------------------
# One passage, cut anew
# ---------------------------------------------------------------------
# The source's copy of the abridged Tafsir Ibn Kathir in English (tafsir
# 169) cuts the commentary on surah 1 at the wrong places. A hadith at the
# start of that commentary quotes the seven ayahs one after another, and
# the copy starts a new entry at every quote: ayahs 2 to 5 hold one
# sentence of the hadith each, and the commentary on all of them lies
# under ayahs 6-7 (a reader found it, 2026-12-01). No text is missing. The
# entries are joined again and cut where the work's own sections start: a
# section opens with the ayah in Arabic and its numbered translation,
# "(N. ...)"; the section on ayah 6 has no such line and opens with its
# heading. Quran.com's copy of the same work is cut at these six places.
# Measured over all 114 surahs, these four ayahs are the only ones where
# this copy holds a fragment and the other copy holds a commentary.
#
# The digest is of the joined text as the source served it. When it no
# longer matches, the source has changed its text or its cut: the build
# stops, so that someone looks again.
_FATIHA_169_DIGEST = "9f556c89a21b19d9cd36b5917ed5f803633845902f7c06284f20f199198970dd"
_FATIHA_169_AYAH_6 = '<p lang="en" class="en ">The Meaning of Guidance mentioned in the Surah</p>'


def _recut_ibn_kathir_fatiha(verses: list[dict]) -> list[dict]:
    """The seven ayahs of surah 1, each with the section of the work that
    is about it. The text is the source's own, letter for letter."""
    texts: list[str] = []
    for verse in verses:
        if not texts or verse["text"] != texts[-1]:   # 6 and 7 share one entry
            texts.append(verse["text"])
    joined = "".join(texts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
    if len(verses) != 7 or digest != _FATIHA_169_DIGEST:
        raise RuntimeError(
            "Tafsir 169, surah 1: the source's text is not the one this repair "
            f"was written for (digest {digest[:16]}, {len(verses)} ayahs). Look "
            "at how the source cuts the passage now, then update or remove "
            "_recut_ibn_kathir_fatiha in data/qul_api.py.")
    cuts: list[int] = []
    for ayah in (2, 3, 4, 5, 6, 7):
        if ayah == 6:
            at = joined.find(_FATIHA_169_AYAH_6)
        else:
            numbered = joined.find(f"({ayah}. ")
            # the section starts with the ayah in Arabic, one paragraph before
            at = joined.rfind('<p class="ar ', 0, numbered) if numbered >= 0 else -1
        if at < 0 or (cuts and at <= cuts[-1]):
            raise RuntimeError(
                f"Tafsir 169, surah 1: the start of the section on ayah {ayah} "
                "was not found where it should be.")
        cuts.append(at)
    bounds = [0, *cuts, len(joined)]
    return [
        {"text": joined[bounds[i]:bounds[i + 1]], "foot_notes": {},
         "group_start": i + 1, "group_end": i + 1}
        for i in range(7)
    ]


# (tafsir id, surah) -> the function that mends that passage. Applied to
# what the cache or the source gives, so the cache (and the pinned snapshot)
# keep the source's own answer.
_RECUT = {(169, 1): _recut_ibn_kathir_fatiha}


def _mended(resource_id: int, chapter_number: int, verses: list[dict]) -> list[dict]:
    recut = _RECUT.get((resource_id, chapter_number))
    return recut(verses) if recut else verses


def _api_get(client: httpx.Client, url: str, **kwargs) -> httpx.Response:
    """HTTP GET with retry on transient failures."""
    import time

    for attempt in range(MAX_RETRIES):
        try:
            resp = client.get(url, **kwargs)
            resp.raise_for_status()
            return resp
        except httpx.TransportError:
            # TimeoutException subclasses TransportError; this also covers
            # connection resets, DNS failures, TLS hiccups (Wave 2 gap).
            if attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)
                click.echo(f"  Retry {attempt + 1}/{MAX_RETRIES} after network error, waiting {wait}s...")
                time.sleep(wait)
            else:
                raise
        except httpx.HTTPStatusError as e:
            if e.response.status_code >= 500 and attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)
                click.echo(f"  Retry {attempt + 1}/{MAX_RETRIES} after HTTP {e.response.status_code}, waiting {wait}s...")
                time.sleep(wait)
            else:
                raise


def fetch_qul_translation(
    client: httpx.Client,
    chapter_number: int,
    resource_id: int,
    total_verses: int,
) -> tuple[list[dict], bool]:
    """Fetch translation from QUL API for a chapter.

    Uses /translations/{id}/by_range endpoint.
    Returns (verses, from_cache) matching the quran_api convention:
    each verse is {"text": "...", "foot_notes": {}}.
    """
    cache_key = f"qul_trans{resource_id}_ch{chapter_number}"
    cached = cache_get(cache_key)
    if cached:
        return cached, True

    resp = _api_get(
        client,
        f"{QUL_BASE_URL}/translations/{resource_id}/by_range",
        params={"from": f"{chapter_number}:1", "to": f"{chapter_number}:{total_verses}"},
    )
    data = resp.json()

    result = _parse_qul_response(data, total_verses)
    cache_set(cache_key, result)
    return result, False


def fetch_qul_tafsir(
    client: httpx.Client,
    chapter_number: int,
    resource_id: int,
    total_verses: int,
) -> tuple[list[dict], bool]:
    """Fetch tafsir from QUL API for a chapter.

    Uses /tafsirs/{id}/by_range endpoint. Handles grouped ayahs
    (some tafsir entries span multiple verses).
    Returns (verses, from_cache) matching the quran_api convention:
    each verse is {"text": "...", "foot_notes": {}, "group_start": int|None,
    "group_end": int|None} — group span present on every covered ayah so
    builders can emit one endnote per grouped entry.
    """
    # _g2: cache-key generation bump — older cached entries predate the
    # group_start/group_end fields and would silently rebuild ungrouped.
    cache_key = f"qul_tafsir{resource_id}_ch{chapter_number}_g2"
    cached = cache_get(cache_key)
    if cached:
        return _mended(resource_id, chapter_number, cached), True

    resp = _api_get(
        client,
        f"{QUL_BASE_URL}/tafsirs/{resource_id}/by_range",
        params={"from": f"{chapter_number}:1", "to": f"{chapter_number}:{total_verses}"},
    )
    data = resp.json()

    result = _parse_qul_response(data, total_verses)
    cache_set(cache_key, result)
    return _mended(resource_id, chapter_number, result), False


def _parse_qul_response(data: dict, total_verses: int) -> list[dict]:
    """Parse QUL API response into per-ayah list.

    QUL returns translations/tafsirs keyed by verse. Some entries
    (especially tafsirs) may span multiple ayahs via a 'verses' array.
    We expand grouped entries so every ayah has content, and keep the
    group span (group_start/group_end) on each covered ayah so builders
    can emit ONE endnote per grouped entry instead of duplicating it.

    Returns list of {"text": str, "foot_notes": dict, "group_start":
    int|None, "group_end": int|None} in ayah order.
    """
    # Build a dict mapping ayah_number -> entry
    ayah_entries: dict[int, dict] = {}

    # QUL response varies: may have "translations", "tafsirs", or top-level array
    items = (
        data.get("translations")
        or data.get("tafsirs")
        or data.get("results")
        or (data if isinstance(data, list) else [])
    )

    for item in items:
        text = item.get("text", "")

        # Determine which ayahs this entry covers
        verse_key = item.get("verse_key", "")  # e.g. "2:255"
        verses = item.get("verses", [])  # grouped ayahs

        if verses:
            covered = [a for a in (_ayah_from_key(vk) for vk in verses) if a]
        elif verse_key:
            a = _ayah_from_key(verse_key)
            covered = [a] if a else []
        else:
            covered = []
        if not covered:
            continue
        start, end = min(covered), max(covered)
        for ayah_num in covered:
            ayah_entries[ayah_num] = {
                "text": text,
                "foot_notes": {},
                "group_start": start,
                "group_end": end,
            }

    # Build ordered result list (one entry per ayah)
    result = []
    for i in range(1, total_verses + 1):
        result.append(ayah_entries.get(i) or {
            "text": "",
            "foot_notes": {},
            "group_start": None,
            "group_end": None,
        })

    return result


def _ayah_from_key(verse_key: str) -> int | None:
    """Extract ayah number from a verse key like '2:255'."""
    parts = verse_key.split(":")
    if len(parts) == 2:
        try:
            return int(parts[1])
        except ValueError:
            pass
    return None
