"""Where everything comes from: one overview, and a watch on a source's own
change notes.

The facts lie in the files that already hold them, and this module joins
them:

    data/sources.json              the places (sources), which place a text
                                   comes from, what the builds hold beside
                                   the texts
    data/texts.json                every text: its checked state, its known
                                   faults and what was decided
    data/snapshot_manifest.json    the day each answer of a source was fetched
    data/translation_patches.json  what was repaired, with the witnesses
    data/footnote_patches.json     notes that a source cut short, restored
    the font registry              each font's address and checksum
    data/source_watch.json         a source's own change notes, and what was
                                   done about each

Nothing here fetches anything, but the watch (`fetch_qul_notes`), which
reads a public page of the source.
"""

from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path

_DATA = Path(__file__).resolve().parent.parent.parent / "data"
LIST_PATH = _DATA / "sources.json"
WATCH_PATH = _DATA / "source_watch.json"
SNAPSHOT_PATH = _DATA / "snapshot_manifest.json"
TRANSLATION_PATCHES = _DATA / "translation_patches.json"
FOOTNOTE_PATCHES = _DATA / "footnote_patches.json"

QUL_CHANGE_LOGS = "https://qul.tarteel.ai/changelog"   # /change_logs until QUL's rebuild; that address redirects


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def load() -> dict:
    """data/sources.json."""
    return _read(LIST_PATH)


# ---------------------------------------------------------------------------
# A text's source, and the day it was fetched
# ---------------------------------------------------------------------------

def source_of_text(key: str, data: dict | None = None) -> tuple[str, str, str]:
    """(source key, the text's own number or name, the start of its entries
    in the snapshot's list) for a key of data/texts.json."""
    data = data or load()
    if key.startswith("package:"):
        name = key.split(":", 1)[1]
        for rule in data.get("packages", []):
            if name.startswith(rule["match"]):
                return rule.get("source", ""), name, ""
        return "", name, ""
    for rule in data.get("texts", []):
        if key.startswith(rule["prefix"]):
            ident = key[len(rule["prefix"]):]
            return rule.get("source", ""), ident, rule.get("snapshot", "").replace("{id}", ident)
    return "", key, ""


def package_rule(name: str, data: dict | None = None) -> dict:
    for rule in (data or load()).get("packages", []):
        if name.startswith(rule["match"]):
            return rule
    return {}


def _day(stamp: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(stamp))


def fetched(prefix: str, manifest: dict | None = None) -> tuple[str, str, int]:
    """(first day, last day, how many answers) of the snapshot's entries
    that start with `prefix`; ("", "", 0) when it lists none. An entry
    without a day (a file put there, not fetched) does not count for the
    days."""
    if not prefix:
        return "", "", 0
    entries = (manifest if manifest is not None else _read(SNAPSHOT_PATH)).get("entries", {})
    stamps = [v.get("cached_at", 0) for k, v in entries.items() if k.startswith(prefix)]
    if not stamps:
        return "", "", 0
    real = [s for s in stamps if s and s > 86400 * 365]
    if not real:
        return "", "", len(stamps)
    return _day(min(real)), _day(max(real)), len(stamps)


def repairs_by_text() -> dict[str, dict[str, int]]:
    """{text key: {"repaired": ayahs repaired, "restored": notes restored}}
    from the two repair files."""
    out: dict[str, dict[str, int]] = {}
    for key in _read(TRANSLATION_PATCHES):
        if key.startswith("_"):
            continue
        ident = key.rsplit(":", 2)[0]
        text = ident if ":" in ident else f"quran_api:{ident}"
        out.setdefault(text, {"repaired": 0, "restored": 0})["repaired"] += 1
    for key, entry in _read(FOOTNOTE_PATCHES).items():
        if key.startswith("_") or not isinstance(entry, dict):
            continue
        text = f"quran_api:{entry.get('resource_id')}"
        out.setdefault(text, {"repaired": 0, "restored": 0})["restored"] += 1
    return out


def text_rows(entries: dict, only: set[str] | None = None) -> list[dict]:
    """One row per text of the list: where it is from, of which day, its
    state, its faults by state and what was repaired."""
    from . import texts as T

    data = load()
    manifest = _read(SNAPSHOT_PATH)
    repairs = repairs_by_text()
    rows = []
    for key, e in sorted(entries.items()):
        if only is not None and key not in only:
            continue
        source, ident, prefix = source_of_text(key, data)
        first, last, n = fetched(prefix, manifest)
        faults = e.get("faults", [])
        open_ids = {id(f) for f in T.open_faults(e)}
        by_severity = {s: 0 for s in (*T.SEVERITIES, "unfiled")}
        for f in faults:
            if id(f) in open_ids:
                by_severity[T.severity_of(f)] += 1
        rows.append({
            "key": key, "name": e.get("name") or "", "language": e.get("language") or "",
            "kind": e.get("kind") or "", "source": source, "ident": ident,
            "first": first, "last": last, "answers": n,
            "checked": e.get("checked") or "", "state": T.state_of(e),
            "open": len(open_ids),
            "repaired_faults": sum(1 for f in faults if f.get("state") == "repaired"),
            "by_severity": by_severity,
            "repaired": repairs.get(key, {}).get("repaired", 0),
            "restored": repairs.get(key, {}).get("restored", 0),
            "package": package_rule(ident, data) if key.startswith("package:") else {},
        })
    return rows


def holding_rows() -> list[dict]:
    """What the builds hold beside the texts, each with the day of its
    answers where the snapshot lists them."""
    data = load()
    manifest = _read(SNAPSHOT_PATH)
    rows = []
    for h in data.get("holdings", []):
        held = h.get("held", {})
        first = last = ""
        n = 0
        where = ""
        if "snapshot" in held:
            prefix = held["snapshot"].split("{", 1)[0]
            suffix = held["snapshot"].split("}", 1)[1] if "}" in held["snapshot"] else ""
            entries = manifest.get("entries", {})
            stamps = [v.get("cached_at", 0) for k, v in entries.items()
                      if k.startswith(prefix) and k.endswith(suffix)]
            real = [s for s in stamps if s and s > 86400 * 365]
            n = len(stamps)
            if real:
                first, last = _day(min(real)), _day(max(real))
            where = f"{n} answers in the snapshot's list"
        elif "file" in held:
            where = held["file"]
        rows.append({**h, "first": first, "last": last, "answers": n, "where": where})
    return rows


def font_rows() -> list[dict]:
    """The fonts a build puts into a book: the entries of the font registry
    whose file lies in the repository's font folder. Where each is from
    and who makes it: data/sources.json ("fonts")."""
    import hashlib

    from .config.registry import FONTS

    folder = Path(__file__).resolve().parent / "assets" / "fonts"
    said = load().get("fonts", {})
    rows = []
    for key, f in FONTS.items():
        path = folder / f.filename
        if not path.exists():
            continue
        rows.append({
            "key": key, "family": f.family, "file": f.filename, "address": f.source_url,
            "credit": f.credit or f.family,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "pinned": "a checksum in the font registry" if f.sha256 else "the file in the repository",
            "changed": bool(f.made_from_sha256 or f.gpos_lookup_flags),
            "source": said.get(key, {}).get("source", ""),
            "maker": said.get(key, {}).get("maker", ""),
            "note": said.get(key, {}).get("note", ""),
            "newer": said.get(key, {}).get("newer", ""),
        })
    return rows


def report_points(source: str, entries: dict) -> list[dict]:
    """The points of a report to one source: every fault whose origin is
    the source (alone or with us), in a text that comes from it, that is
    not marked as reported. A fault we repaired is a point too: the source
    still serves the damaged text."""
    from . import texts as T

    data = load()
    points = []
    for key, e in sorted(entries.items()):
        src, ident, _prefix = source_of_text(key, data)
        if src != source:
            continue
        for f in e.get("faults", []):
            if not str(f.get("origin", "")).startswith("source") or f.get("reported"):
                continue
            points.append({"key": key, "ident": ident, "name": e.get("name") or "",
                           "language": e.get("language") or "", "fault": f,
                           "severity": T.severity_of(f)})
    order = {s: i for i, s in enumerate((*T.SEVERITIES, "unfiled"))}
    points.sort(key=lambda p: (order[p["severity"]], p["key"]))
    return points


# ---------------------------------------------------------------------------
# The watch: a source's own change notes
# ---------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"), 1)}


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _kind_of(resource_page: str) -> str:
    """The kind of resource a note is about, from the resource's address
    ("/resources/mushaf-layout/..." gives "Mushaf layout")."""
    parts = resource_page.strip("/").split("/")
    return parts[1].replace("-", " ").capitalize() if len(parts) > 1 and parts[0] == "resources" else ""


def _parse_qul_changelog_list(page: str) -> list[dict]:
    """The notes of one page in the form QUL serves since its rebuild: a
    list, each item with the day ("16 November 2026"), a link
    "/changelog/<number>" around the title, the words, and "Resource:" with
    the resource's link. The kind is read from the resource's address."""
    notes = []
    listing = re.search(r'<ol\b[^>]*aria-label="Changelog"[^>]*>(.*?)</ol>', page, re.S)
    for item in re.findall(r"<li\b.*?</li>", listing.group(1) if listing else "", re.S):
        link = re.search(r'<a\b[^>]*href="/changelog/(\d+)"[^>]*>(.*?)</a>', item, re.S)
        when = re.search(r"<span\b[^>]*>\s*(\d{1,2}) ([A-Z][a-z]+) (\d{4})\s*</span>", item)
        resource = re.search(r'Resource:\s*<a\b[^>]*href="(/resources/[^"]+)"[^>]*>(.*?)</a>', item, re.S)
        if not (link and when and when.group(2) in _MONTHS):
            continue
        words = [w for w in re.findall(r"<p\b[^>]*>(.*?)</p>", item, re.S) if "Resource:" not in w]
        notes.append({
            "n": int(link.group(1)),
            "date": f"{when.group(3)}-{_MONTHS[when.group(2)]:02d}-{int(when.group(1)):02d}",
            "kind": _kind_of(resource.group(1)) if resource else "",
            "resource": _plain(resource.group(2)) if resource else "",
            "page": resource.group(1) if resource else "",
            "title": _plain(link.group(2)),
            "words": _plain(words[0]) if words else "",
        })
    return notes


def parse_qul_change_logs(page: str) -> list[dict]:
    """The notes of one page of QUL's change notes: number, day, kind of
    resource, the resource's name and page, the title and the words. Reads
    the form QUL serves since its rebuild (a list) and the form before it
    (one article per note)."""
    notes = _parse_qul_changelog_list(page)
    if notes:
        return notes
    for block in re.findall(r"<article\b.*?</article>", page, re.S):
        number = re.search(r'href="/change_logs/(\d+)"', block)
        title = re.search(r"<h2\b[^>]*>(.*?)</h2>", block, re.S)
        when = re.search(r"<span>\s*([A-Z][a-z]+) (\d{1,2}), (\d{4})\b", block)
        kind = re.search(r'<span class="badge[^"]*">(.*?)</span>', block, re.S)
        resource = re.search(r'href="(/resources/[^"]+)"[^>]*>(.*?)</a>', block, re.S)
        words = re.search(r'<div class="trix-content[^"]*">(.*?)</div>', block, re.S)
        if not (number and title and when and when.group(1) in _MONTHS):
            continue
        notes.append({
            "n": int(number.group(1)),
            "date": f"{when.group(3)}-{_MONTHS[when.group(1)]:02d}-{int(when.group(2)):02d}",
            "kind": _plain(kind.group(1)) if kind else "",
            "resource": _plain(resource.group(2)) if resource else "",
            "page": resource.group(1) if resource else "",
            "title": _plain(title.group(1)),
            "words": _plain(words.group(1)) if words else "",
        })
    return notes


def fetch_qul_notes(known: set[int], max_pages: int = 30, pause: float = 1.0) -> list[dict]:
    """Read QUL's change notes from its public page, newest first, until a
    page holds only notes that are known already (or no note at all). The
    only request this module makes: a public page, no sign-in, nothing of
    ours in the request."""
    import httpx

    notes: list[dict] = []
    seen: set[int] = set()
    with httpx.Client(timeout=30, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0 (change notes reader)"}) as client:
        for page in range(1, max_pages + 1):
            answer = client.get(QUL_CHANGE_LOGS, params={"page": page} if page > 1 else None)
            answer.raise_for_status()
            found = [n for n in parse_qul_change_logs(answer.text) if n["n"] not in seen]
            if not found:
                break
            notes.extend(found)
            seen.update(n["n"] for n in found)
            if all(n["n"] in known for n in found):
                break
            time.sleep(pause)
    return notes


def load_watch() -> dict:
    return _read(WATCH_PATH)


def write_watch(data: dict) -> None:
    WATCH_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def new_notes(found: list[dict], watch: dict, source: str = "qul") -> list[dict]:
    """The notes of `found` that the watch file does not have yet."""
    known = {n["n"] for n in watch.get(source, {}).get("notes", [])}
    return sorted((n for n in found if n["n"] not in known), key=lambda n: n["n"])


def undecided(watch: dict, source: str = "qul") -> list[dict]:
    """The recorded notes nobody has said anything about ("done" is empty),
    and those that wait for work ("done" starts with "open")."""
    return [n for n in watch.get(source, {}).get("notes", [])
            if not str(n.get("done", "")).strip() or str(n.get("done", "")).startswith("open")]
