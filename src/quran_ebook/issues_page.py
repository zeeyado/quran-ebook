"""The page of known issues in the texts, written from the data files.

One page for a reader of the repository: what is known to be wrong in the
translations and commentaries the published books carry, how heavy each issue
is, and what was done about it. Nothing on it is written by hand, so it cannot
say another thing than the data: the list of texts (data/texts.json), the
repairs of ayahs (data/translation_patches.json, with what the rule for
repairs says of each), the mended notes (data/footnote_patches.json).

    quran-ebook texts page                  write KNOWN_ISSUES.md
    quran-ebook texts page --check          is the page on file the one the data gives?
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

from . import repair_rule as R
from . import texts as T
from .config.registry import ENGLISH_LANGUAGE_NAMES
from .config.schema import load_config
from .release_set import load_release_set

PAGE = "KNOWN_ISSUES.md"
_HEAVY = {"wrong": "wrong text at an ayah", "missing": "something is missing", "look": "damaged or cluttered"}
_ORDER = {"wrong": 0, "missing": 1, "look": 2}
_STATE = {"open": "open", "repaired": "fixed here", "deferred": "put off, with a note",
          "accepted": "accepted as it is"}
# What a change of an ayah rests on, by the standing the rule for repairs gives it.
_RESTS_ON = {"proven": "shown by program",
             "by-copy": "resting on a second copy",
             "by-names": "resting on the names and numbers of the Arabic",
             "owner": "kept on the maintainer's word",
             "waits": "waiting for the maintainer's word"}


def _cell(text: str | None) -> str:
    return " ".join((text or "").replace("|", "\\|").split())


def _rests_on(counts: collections.Counter) -> str:
    """'5 shown by program, 67 resting on a second copy, ...': only the standings that occur."""
    return ", ".join(f"{counts[s]} {words}" for s, words in _RESTS_ON.items() if counts[s])


def render(root: Path, set_file: Path) -> str:
    """The page, from the data files of the repository at `root`."""
    data = root / "data"
    entries = T.load_list(data / "texts.json")
    repairs = json.loads((data / "translation_patches.json").read_text(encoding="utf-8"))
    mended = json.loads((data / "footnote_patches.json").read_text(encoding="utf-8"))
    paths = [p if Path(p).is_absolute() else root / p for p in load_release_set(set_file, root)]
    books: collections.Counter = collections.Counter()
    for (key, _form), item in T.texts_of_configs(load_config(p) for p in paths).items():
        books[key] += item["books"]

    changed: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for key, (standing, why) in R.standings(repairs, R.notes_on_record(data / "source_watch.json")).items():
        if standing not in _RESTS_ON:   # a refused entry: the repair file is not in order, and no page is written
            raise R.RepairRuleError(f"{key}: {standing}: {'; '.join(why)}")
        changed[R.text_id(key)][standing] += 1
    notes: collections.Counter = collections.Counter(
        f"quran_api:{e.get('resource_id')}" for k, e in mended.items() if not k.startswith("_") and isinstance(e, dict))

    published = {k: e for k, e in entries.items() if k in books}
    lines = [(k, f) for k, e in published.items() for f in e.get("faults", [])]
    state = collections.Counter(f.get("state", "open") for _k, f in lines)
    left = [(k, f) for k, f in lines if f.get("state", "open") != "repaired"]
    heavy = collections.Counter(T.severity_of(f) for _k, f in left)

    out: list[str] = []
    w = out.append
    w("# Known issues in the texts")
    w("")
    w("This page is written by a command (`quran-ebook texts page`) from the data files of this repository. "
      "Do not edit it by hand: change the data, then write the page again.")
    w("")
    w("It lists what is known to be wrong in the translations and commentaries that the published books carry, "
      "how heavy each issue is, and what was done about it.")
    w("")
    w("## How an issue is handled")
    w("")
    w("- **A book prints a text as its source serves it.** Most of what is listed here is the source's own "
      "(a publisher's digital text, or a site's copy of it), and many places serve the same copy.")
    w("- **An ayah is changed here on facts a program can check,** without anybody reading the language. "
      "There are four kinds: the source's own words stand at the wrong ayah and are moved to theirs; a text is "
      "served twice; a second public copy of the same translation has the ayah whole, and the source's text is the "
      "start of it; the source has announced the correction. In each kind a program checks that nothing in the "
      "changed ayah is written here: every stretch of it is the source's own text or the second copy's. A reading, "
      "a person's or a model's, is no ground for a change.")
    w("- **A program cannot show which of two texts that differ is the right one.** So every change is counted on "
      "this page with what it rests on: shown by program (the source itself or the text itself shows it), a second "
      "copy, the names and numbers of the Arabic (for two runs of ayahs whose texts are one ayah off), or the "
      "maintainer's word.")
    w("- **A few changes fit none of the four kinds and are kept on the maintainer's word.** They were made before "
      "this rule. Each mends a fault that a count shows (a passage of a translator's note inside an ayah, a stray "
      "piece of another ayah after an ayah's end, one ayah's text served at another), but which of two copies is "
      "right there is not a thing a program shows. No new change of this sort is made: such a find is listed here "
      "as open.")
    w("- **Everything else stays as the source has it, is listed here, and is a point for a report to the source,** "
      "who can check it against the print.")
    w("- **A text with a fault too heavy to print is held back** until it is mended.")
    w("")
    w("If you read one of these languages and can check a place against a printed edition, please open an issue: "
      "that is the help this page asks for.")
    w("")
    w("## In short")
    w("")
    w(f"The {len(paths)} published books carry {len(published)} texts. {len(lines)} issues are known in "
      f"{len({k for k, _f in lines})} of them: {state['repaired']} fixed here, {state['open']} open, "
      f"{state['deferred']} put off with a note, {state['accepted']} accepted as they are.")
    w("")
    w(f"Of the {len(left)} that are not fixed: {heavy['wrong']} are wrong text at an ayah, {heavy['missing']} are "
      f"something missing, {heavy['look']} are text that is right but damaged or cluttered.")
    w("")
    total: collections.Counter = collections.Counter()
    for key, c in changed.items():
        if key in published:
            total.update(c)
    w(f"Ayahs changed here, in these texts: {sum(total.values())} ({_rests_on(total)}). "
      f"Notes mended here: {sum(n for key, n in notes.items() if key in published)}.")
    w("")
    w("## By text")
    w("")

    def language(key: str) -> str:
        code = published[key].get("language") or ""
        return ENGLISH_LANGUAGE_NAMES.get(code, code or "?")

    for key in sorted(published, key=lambda k: (language(k), published[k].get("name") or "", k)):
        e = published[key]
        faults = e.get("faults", [])
        c, n = changed.get(key, collections.Counter()), notes.get(key, 0)
        if not faults and not c and not n:
            continue
        w(f"### {language(key)}: {e.get('name')}")
        w("")
        about = [f"{books[key]} book{'s' if books[key] != 1 else ''}"]
        if c:
            about.append(f"{sum(c.values())} ayah{'s' if sum(c.values()) != 1 else ''} changed here ({_rests_on(c)})")
        if n:
            about.append(f"{n} note{'s' if n != 1 else ''} mended here")
        w("In " + "; ".join(about) + ".")
        w("")
        if faults:
            w("| Where | What | How heavy | State | How it was found, other copies, notes |")
            w("|---|---|---|---|---|")
            for f in sorted(faults, key=lambda f: (f.get("state", "open") == "repaired",
                                                   _ORDER.get(T.severity_of(f), 3), f.get("where", ""))):
                found = f.get("found_by") or ""
                if found:   # T1 to T7 are the kept checks of scripts/text_checks
                    found = ("Found by " + ("the kept check " if found[:1] == "T" and found[1:2].isdigit() else "")
                             + found.rstrip(".") + ".")
                more = " ".join(p for p in (found, f.get("copies"), f.get("note")) if p)
                w(f"| {_cell(f.get('where'))} | {_cell(f.get('what'))} | {_HEAVY.get(T.severity_of(f), '?')} | "
                  f"{_STATE.get(f.get('state', 'open'), f.get('state'))} | {_cell(more)} |")
            w("")

    held = sorted({(ENGLISH_LANGUAGE_NAMES.get(e.get("language") or "", e.get("language") or "?"), e.get("name") or k)
                   for k, e in entries.items() if e.get("out") and e.get("kind") != "package"})
    if held:
        w("## Held back")
        w("")
        w("Texts that no published book carries at the moment, because of a fault too heavy to print:")
        w("")
        for lang, name in held:
            w(f"- {lang}: {name}")
        w("")
    return "\n".join(out)
