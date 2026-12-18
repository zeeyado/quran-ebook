"""Load the translation texts into the work folder (read-only everywhere else).

S1     every distinct translation of the release set, through the builder's
       own loader (`quran_api.load_quran`, the function `build_epub` calls),
       offline, with the repair files applied, footnotes included.
S1raw  the same editions as the cache (or the bundled files) hold them,
       before any repair: for the calibration.
S2     the base text package as published (quran_text zip, text-v1.sqlite).
S3     the translation packages and their raw inputs are read at check
       time straight from output/text_data/translations and
       .cache/qul_trans_full_<id>.json (see run_checks.py), when they are
       there.

usage: python load_sets.py --work <empty folder outside the repository>
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    TRIED_REQUESTS, offline_guard, read_json, repo_root, write_json,
)

ROOT = repo_root()
sys.path.insert(0, str(ROOT / "src"))

_NOTEREF = re.compile(
    r'<a epub:type="noteref" href="endnotes\.xhtml#fn-(\d+)" class="noteref">(\d+)</a>')
_SUP_ANY = re.compile(r"<sup\b[^>]*>.*?</sup>", re.S)
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")


def unescape_xhtml(t: str) -> str:
    """Undo exactly the escape of the builder (& < > only)."""
    return t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def release_editions() -> dict[str, dict]:
    """{label: meta} for every distinct translation of release_set.txt."""
    from quran_ebook.config.schema import load_config
    lines = (ROOT / "release_set.txt").read_text(encoding="utf-8").splitlines()
    paths = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    eds: dict[str, dict] = {}
    for p in paths:
        cfg = load_config(ROOT / p)
        t = cfg.translation
        if not t:
            continue
        label = f"{t.language}-{t.abbreviation}"
        sig = (t.source, t.resource_id, t.edition)
        if label in eds:
            assert eds[label]["sig"] == list(sig), (label, sig)
            eds[label]["books"].append(p)
            eds[label]["scripts"].append(cfg.quran.script)
            continue
        eds[label] = {
            "label": label, "lang": t.language, "abbreviation": t.abbreviation,
            "name": t.name, "source": t.source, "resource_id": t.resource_id,
            "edition": t.edition, "tafsir_style": t.is_tafsir_style,
            "sig": list(sig), "books": [p], "scripts": [cfg.quran.script],
        }
    return eds


def raw_chapter(meta: dict, n: int) -> list[dict]:
    """The cached (or bundled) answer for one chapter, before repairs. The
    keys are the loader's own cache keys."""
    from quran_ebook.data.cache import cache_get
    src, rid, ed = meta["source"], meta["resource_id"], meta["edition"]
    if src == "local":
        return read_json(ROOT / "data" / ed / f"{n}.json")
    if src == "quranenc":
        # the site's answer as it was served, in the form a repair pins
        from quran_ebook.data.quranenc import cache_key, verses_of
        answer = cache_get(cache_key(ed, n))
        return None if answer is None else verses_of(answer, n)
    key = {
        "quran_api": f"quran_api_trans{rid}_ch{n}",
        "qul": f"qul_trans{rid}_ch{n}",
        "fawazahmed0": f"fawazahmed0_{ed}_ch{n}",
        "qul_tafsir": f"qul_tafsir{rid}_ch{n}_g2",
    }[src]
    return cache_get(key)


def raw_plain(raw: str) -> str:
    """Raw text with note markers (and their digits) and tags taken out,
    references decoded with the builder's decode_char_refs. No repair, no
    U+FFFD guess."""
    from quran_ebook.data.quran_api import decode_char_refs
    t = _SUP_ANY.sub("", raw)
    t = _TAG.sub("", t)
    return decode_char_refs(t).strip()


def load_s1(work: Path, eds: dict[str, dict], log) -> None:
    from quran_ebook import texts
    from quran_ebook.data.quran_api import load_quran
    from quran_ebook.data.cache import OfflineCacheMiss
    arabic_done = (work / "arabic.json").exists()
    for label, meta in sorted(eds.items()):
        out = work / "s1" / f"{label}.json"
        if out.exists():
            continue
        t0 = time.time()
        buf = io.StringIO()
        n_req = len(TRIED_REQUESTS)
        try:
            with contextlib.redirect_stdout(buf):
                mushaf = load_quran(
                    "qpc_uthmani_hafs",
                    translation_id=meta["resource_id"],
                    translation_language=meta["lang"],
                    translation_source=meta["source"],
                    translation_edition=meta["edition"],
                )
        except OfflineCacheMiss as e:
            log(f"S1 {label}: OFFLINE MISS {e}")
            raise
        printed = buf.getvalue()
        notes_printed = [ln.strip() for ln in printed.splitlines() if "NOTE" in ln]
        ayahs = {}
        counts = []
        for s in mushaf.surahs:
            counts.append(len(s.ayahs))
            for a in s.ayahs:
                markup = a.translation or ""
                notes = [[f.id, f.number, unescape_xhtml(f.text)] for f in a.footnotes]
                refs = [[int(i), int(n)] for i, n in _NOTEREF.findall(markup)]
                plain = unescape_xhtml(_NOTEREF.sub("", markup)).strip()
                ayahs[f"{s.number}:{a.ayah_number}"] = {
                    "markup": markup, "plain": plain, "notes": notes, "refs": refs}
        if not arabic_done:
            write_json(work / "arabic.json", {
                "counts": counts,
                "text": {f"{s.number}:{a.ayah_number}": a.text
                         for s in mushaf.surahs for a in s.ayahs}})
            arabic_done = True
        # which text this is in the list of texts, and the exact state of it
        # that was loaded here (what a book gets: the gate compares with it)
        checked = {"key": texts.key_of_translation(meta["source"], meta["resource_id"], meta["edition"]),
                   "form": "hafs", "digest": texts.translation_digest(mushaf)}
        write_json(out, {"meta": {**meta, "patch_notes": notes_printed, "checked": checked},
                         "ayahs": ayahs})
        log(f"S1 {label}: {len(ayahs)} ayahs, {time.time() - t0:.1f}s, "
            f"requests tried {len(TRIED_REQUESTS) - n_req}, notes printed {len(notes_printed)}")
        for ln in notes_printed:
            log(f"    {ln}")


def load_s1raw(work: Path, eds: dict[str, dict], log) -> None:
    counts = read_json(work / "arabic.json")["counts"]
    for label, meta in sorted(eds.items()):
        out = work / "s1raw" / f"{label}.json"
        if out.exists():
            continue
        ayahs = {}
        for n, cnt in enumerate(counts, 1):
            chap = raw_chapter(meta, n) or []
            for i in range(cnt):
                if i < len(chap):
                    v = chap[i]
                    raw = v.get("text", "") or ""
                    ayahs[f"{n}:{i + 1}"] = {
                        "raw": raw, "plain": raw_plain(raw),
                        "foot_notes": v.get("foot_notes", {}) or {}}
        write_json(out, {"meta": meta, "ayahs": ayahs})
        log(f"S1raw {label}: {len(ayahs)} ayahs")


S2_ZIP = "output/test_components/quran_text_test.zip"
S2_MEMBER = "quran_text/text-v1.sqlite"


def load_s2(work: Path, log) -> None:
    import sqlite3
    if not (ROOT / S2_ZIP).exists():
        log(f"S2 left out: no {S2_ZIP} (the staged package of the plugin's base text)")
        return
    out_dir = work / "s2"
    out_dir.mkdir(parents=True, exist_ok=True)
    db = out_dir / "text-v1.sqlite"
    with zipfile.ZipFile(ROOT / S2_ZIP) as z:
        data = z.read(S2_MEMBER)
    db.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    log(f"S2 {S2_ZIP} member {S2_MEMBER}: sha256 {sha}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    metas = {r[0]: {"trans_id": r[0], "name": r[1], "lang": r[2], "source": r[3]}
             for r in con.execute("select trans_id, name, lang, source from trans_meta")}
    pmeta = dict(con.execute("select key, value from meta"))
    for tid, meta in sorted(metas.items()):
        ayahs = {f"{s}:{a}": {"plain": t} for s, a, t in con.execute(
            "select surah, ayah, text from translation where trans_id=? order by surah, ayah",
            (tid,))}
        write_json(out_dir / f"{tid}.json",
                   {"meta": {**meta, "package_meta": pmeta, "sha256": sha}, "ayahs": ayahs})
        log(f"S2 {tid}: {len(ayahs)} rows ({meta['source']})")
    con.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    logf = (work / "load_log.txt").open("a", encoding="utf-8")

    def log(msg: str) -> None:
        print(msg)
        logf.write(msg + "\n")
        logf.flush()

    offline_guard()
    eds = release_editions()
    write_json(work / "s1_editions.json", eds)
    log(f"release set: {len(eds)} distinct translations, "
        f"{sum(len(m['books']) for m in eds.values())} books with one")
    load_s1(work, eds, log)
    load_s1raw(work, eds, log)
    load_s2(work, log)
    log(f"network requests tried: {len(TRIED_REQUESTS)} {TRIED_REQUESTS[:5]}")
    return 1 if TRIED_REQUESTS else 0


if __name__ == "__main__":
    raise SystemExit(main())
