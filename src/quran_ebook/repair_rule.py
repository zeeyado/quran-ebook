"""What a repair of a translation's ayah may rest on, checked by program.

A repair (an entry of data/translation_patches.json) puts another text in the
place of an ayah's text as its source serves it. The rule (2026-12-08): a
repair rests on facts a program can check, never on a reading of the language.
The program checks two things for every entry: that no character of the new
text is the repairer's own, and that the served text stands to the evidence in
the way the entry's ground says. Every entry names its ground and carries its
evidence:

  moved        the new text is made of the source's own text as it is served
               at the ayahs the entry names ("from"): one whole stretch of
               words of each, in that order. A text one ayah off, two ayahs
               served as one, an ayah's end served at the next ayah. Every
               ayah named has an entry of its own, and the entries of a surah
               together take each served word exactly once: a text is not
               copied (it leaves the ayah it was served at) and not cut. An
               entry whose own served text no entry takes may drop it only
               when it is a bare label without a letter, or the new text with
               a stretch of words doubled. "placed_by" says what shows WHERE a
               text belongs: "second-copy" (the "witness" has it at the new
               ayah) or "names" (the names and numbers of the Arabic).
  doubled      nothing is put in. Either the ayah is served as one text twice
               in a row and the new text is that text once; or the ayah is
               served with the whole text of the ayah before or after it at
               its start or end, and that is taken out (capitals aside).
  second-copy  the new text is that of a second public copy of the same
               translation at this ayah ("witness"), AND the served text
               stands to it in one of two ways:
                 it is its     the served text is the start of the witness's
                 start         ayah; the new text is the witness's ayah, or
                               the served text with the witness's end put in
                 it has no     another entry moves this ayah's whole served
                 text of       text to the ayah it belongs to, placed by the
                 its own       same second copy; the new text is that copy's
                               ayah
  announced    the source announced the correction of this ayah of this text
               (a note on record in data/source_watch.json: "announcement"),
               and the new text is its corrected ayah (the "witness").

What a program can show, and what it cannot. It can show whose words a new
text is, and how the served text stands to another text (it is its start, it
holds it twice, it is the same text one ayah on). It cannot show which of two
texts that differ is the right one. A served text that is the start of a
second copy's ayah may be cut short, or the second copy may have words more:
five ayahs of one text are on record as complete although a later revision
continues each of them. So the standings say how far the program's word goes:

  proven    the source itself or the text itself shows it, and nothing rests
            on a choice between two texts: a correction the source announced,
            a text served twice.
  by-copy   the facts are checked by program (the new text is the second
            copy's or the source's own, each served word once; the served text
            is the start of the witness's ayah, or its texts are one ayah off
            against the witness). That the second copy is the right one of
            the two is the premise of the kind, not a thing a program shows.
  by-names  the words are checked to be the source's own: each entry takes the
            whole text served at the ayah before it (or each the one after
            it), across a run this module lists (PLACED_BY_NAMES). That the
            run is off, and where it starts, is told by the names and numbers
            of the Arabic: no second copy has those texts in order.
  owner     the facts of no kind hold; the owner has ruled to keep the entry.
  waits     the facts of no kind hold; the entry was on file before the rule
            and the owner has not ruled yet.
  refused   the entry may not be in the file.

Which entries of a kind were written was chosen by reading: a kind's facts
hold at more ayahs than are repaired. The kinds are the owner's to accept or
to decline as kinds; an entry outside every kind is theirs one by one. The
entries that stand as "owner" or "waits" are named here with a pin of their
two texts (OWNER_KEPT, WAITING): no other entry can take such a standing, and
a named one loses it when one of its texts changes. A new find that fits no
kind is an open fault of the text (data/texts.json) and a point for a report
to the source. It is no repair.

Two layers. `judge` and its companions read the repair file alone: the text of
another ayah is the pinned "upstream" of that ayah's own entry, or the entry's
"from_texts" where that ayah has none. That layer trusts what the file records.
`evidence` is the second layer: it compares every recorded text (each entry's
"upstream", each "from_texts", each "witness") with what the sources on this
machine serve, so that a wrong record cannot pass as proof. The loader runs
the first layer on every load and refuses the file otherwise; the gate
(`quran-ebook texts gate`) runs both. Limits of the second layer: a text that
is not on the machine is counted and not judged, and that a note of a source
is about THIS text is read from the field our own record gives the note
("ours"); only the ayah is the source's own word. What a repair makes leave a
book or stand twice in it is listed, against the surahs as served, by the kept
check scripts/text_checks/translations/repairs_check.py.

Forms compared: "exact" is a text with its tags and note marks taken out, the
character references that end in a semicolon decoded (the ones a book
decodes), and every run of plain white space as one space; its words are what
stands between plain spaces. "letters" is the exact form's letters, marks and
digits alone.
"""
from __future__ import annotations

import datetime
import difflib
import functools
import hashlib
import html
import itertools
import json
import re
import unicodedata
from pathlib import Path

GROUNDS = ("moved", "doubled", "second-copy", "announced")
STANDINGS = ("proven", "by-copy", "by-names", "owner", "waits", "refused")

#: The entries that fit no kind and wait for the owner's word (keep, or out),
#: each with the pin of its two texts. None waits today: eight were on file
#: when the rule was written, and the owner ruled on them on 2026-12-08 (they
#: stand in OWNER_KEPT). Nothing new is added here: a find that fits no kind is
#: an open fault of the text, not a repair.
WAITING: dict[str, str] = {}

#: The entries that fit no kind and that the owner has ruled to keep, each with
#: the pin of its two texts. A new one is added here on the owner's word alone,
#: with their words and the day in the entry.
OWNER_KEPT = {
    "217:89:29": "1fcfbc62407c19bc",      # the words of 89:30 but for its first word
    "qul:217:89:29": "423ed397013d4102",  # the same, in the other copy
    "87:33:5": "0873fcb59bbf6c9a",        # the later revision's ayah whole
    "32:27:48": "cb4150e0c0b8b564",       # one text held two ayahs: where it is cut in two
    "32:27:49": "66346a531e11bb93",       # the second half of that text
    # the eight that waited until the owner's word of 2026-12-08
    "qul:919:18:12": "5d3dfd3fe71cc0e7",     # a note's passage inside the ayah
    "local:asad:39:38": "29794173ebedf11e",  # a note's passage inside the ayah
    "local:asad:36:1": "d6ed16990f3c59df",   # a reference in brackets after the ayah
    "local:asad:41:1": "feae41cdb393e808",   # one word written otherwise
    "local:asad:46:1": "f7f72d7aa6814dbe",   # one word written otherwise
    "211:25:20": "0600c0c613d7b413",         # the ayah before it, in another wording, in its place
    "39:3:180": "5580a8d13f72ae64",          # a damaged piece of another ayah after its end
    "87:24:11": "8b1f25c59cfb1a03",          # the witness words the word at the cut anew
}

#: The runs of ayahs whose texts are one ayah off and were placed by the names
#: and numbers of the Arabic: {(text, surah): (first ayah, last ayah)}.
PLACED_BY_NAMES = {("42", 17): (32, 81), ("32", 27): (48, 55)}

_TAG = re.compile(r"<sup\b[^>]*>.*?</sup>|</?[a-zA-Z][^>]*>", re.S)
_REF = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_SPACE = re.compile(r"[ \t\r\n]+")
_KEY = re.compile(r"^(?P<text>[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)?):(?P<surah>[1-9][0-9]{0,2}):(?P<ayah>[1-9][0-9]{0,2})$")
_PLACE = re.compile(r"^[1-9][0-9]{0,2}:[1-9][0-9]{0,2}$")
_DATA = Path(__file__).resolve().parent.parent.parent / "data"


class RepairRuleError(RuntimeError):
    """An entry of the repair file does not rest on a ground of the rule."""


# ----------------------------------------------------------------- the forms

def _decoded(text: str) -> str:
    """A text with the character references a book decodes turned into their characters."""
    return _REF.sub(lambda m: html.unescape(m.group(0)), text or "")


def exact(text: str) -> str:
    return _SPACE.sub(" ", _decoded(_TAG.sub("", text or ""))).strip(" \t\r\n")


def words(text: str) -> tuple[str, ...]:
    """The words of the exact form: what stands between plain spaces."""
    form = exact(text)
    return tuple(form.split(" ")) if form else ()


def letters(text: str) -> str:
    return "".join(c for c in exact(text) if unicodedata.category(c)[0] in "LMN")


def _folded(text: str) -> str:
    return letters(text).casefold()


def _tags(text: str) -> list[str]:
    return _TAG.findall(text or "")


def pin(entry: dict) -> str:
    """The pin of an entry's two texts."""
    both = (entry["upstream"] + "\n" + entry["fixed"]).encode("utf-8", "surrogatepass")
    return hashlib.sha256(both).hexdigest()[:16]


def place_of(key: str) -> tuple[str, str]:
    """("<text>", "<surah>:<ayah>") of an entry's key."""
    m = _KEY.match(key) if isinstance(key, str) else None
    if not m:
        raise RepairRuleError(f"{key}: not a key of the form <text>:<surah>:<ayah> (plain numbers, no leading zero)")
    return m.group("text"), f"{m.group('surah')}:{m.group('ayah')}"


def text_id(key: str) -> str:
    """The text's key in the list of texts: "quran_api:<n>" for a bare number."""
    text = place_of(key)[0]
    return text if ":" in text else f"quran_api:{text}"


def _well_formed(entries: dict) -> dict:
    """The entries whose key and two texts are in order (the others are refused by `judge`)."""
    out = {}
    for key, entry in entries.items():
        if (isinstance(key, str) and not key.startswith("_") and _KEY.match(key) and isinstance(entry, dict)
                and isinstance(entry.get("upstream"), str) and isinstance(entry.get("fixed"), str)):
            out[key] = entry
    return out


def _is_a_day(value) -> bool:
    try:
        return isinstance(value, str) and datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


# ------------------------------------------------------------------- moved

def _covers(wanted: tuple[str, ...], sources: tuple[tuple[str, ...], ...], limit: int = 32) -> list[tuple]:
    """Every way `wanted` is one whole stretch of words of each source, in order: a list of
    tuples of (start, length), one per source. At most `limit` ways."""
    seen: dict[tuple[int, int], list[tuple]] = {}

    def ways(at: int, k: int) -> list[tuple]:
        if k == len(sources):
            return [()] if at == len(wanted) else []
        if (at, k) in seen:
            return seen[(at, k)]
        out: list[tuple] = []
        source = sources[k]
        for start in range(len(source)):
            length = 0
            while (len(out) < limit and start + length < len(source) and at + length < len(wanted)
                   and source[start + length] == wanted[at + length]):
                length += 1
                for tail in ways(at + length, k + 1):
                    out.append(((start, length),) + tail)
                    if len(out) >= limit:
                        break
            if len(out) >= limit:
                break
        seen[(at, k)] = out
        return out

    return ways(0, 0)


@functools.lru_cache(maxsize=512)
def _one_way_for_all(served: tuple, takers: tuple):
    """One way for every moved entry of a surah, such that the entries together take each word of
    every served text they take from exactly once. `served`: ((ayah, words), ...); `takers`:
    ((key, words of the new text, the ayahs named), ...). Returns {key: {ayah: (start, length)}},
    or the key of an entry that is not made of the texts it names, or None when there is no way."""
    texts = dict(served)
    options = []
    for key, wanted, named in takers:
        ways = [dict(zip(named, way)) for way in _covers(wanted, tuple(texts[p] for p in named))]
        if not ways:
            return key
        options.append((key, ways))
    options.sort(key=lambda option: len(option[1]))
    for choice in itertools.islice(itertools.product(*(ways for _key, ways in options)), 20000):
        taken: dict[str, list[int]] = {}
        for way in choice:
            for place, (start, length) in way.items():
                taken.setdefault(place, []).extend(range(start, start + length))
        if all(len(got) == len(set(got)) == len(texts[place]) for place, got in taken.items()):
            return {key: way for (key, _ways), way in zip(options, choice)}
    return None


def _surah_moves(text: str, surah: int, entries: dict):
    """What `_one_way_for_all` says for the moved entries of a surah of a text."""
    served, takers = [], []
    for key, entry in sorted(entries.items()):
        t, place = place_of(key)
        if t != text or int(place.split(":")[0]) != surah:
            continue
        served.append((place, words(entry["upstream"])))
        if entry.get("ground") == "moved":
            named = entry.get("from")
            if (isinstance(named, list) and named and len(set(map(str, named))) == len(named)
                    and all(isinstance(p, str) and f"{text}:{p}" in entries and p.split(":")[0] == str(surah)
                            for p in named)):
                takers.append((key, words(entry["fixed"]), tuple(named)))
    return _one_way_for_all(tuple(served), tuple(takers))


def _named(key: str, entry: dict) -> tuple[list[str], list[str]]:
    named = entry.get("from")
    if not isinstance(named, list) or not named or not all(isinstance(p, str) and _PLACE.match(p) for p in named):
        return [], ['"from" must name the ayahs the words are taken from, as ["<surah>:<ayah>", ...]']
    if len(set(named)) != len(named):
        return [], ['"from" names an ayah twice']
    surah = place_of(key)[1].split(":")[0]
    wrong = [p for p in named if p.split(":")[0] != surah]
    return named, [f'"from" names {p}, an ayah of another surah' for p in wrong]


def _is_with_a_doubled_stretch(longer: tuple[str, ...], shorter: tuple[str, ...]) -> bool:
    """Is `longer` the text `shorter` with one stretch of words standing twice in a row?"""
    extra = len(longer) - len(shorter)
    if extra <= 0:
        return False
    for at in range(extra, len(shorter) + 1):
        if longer[:at] + longer[at + extra:] == shorter and longer[at - extra:at] == longer[at:at + extra]:
            return True
    return False


def _same_text(a: str, b: str) -> bool:
    """Do two texts share most of their words, in order? (A copy that types a text a little
    otherwise has it; another text has not.)"""
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return False
    same = sum(block.size for block in difflib.SequenceMatcher(None, wa, wb, autojunk=False).get_matching_blocks())
    return 2 * same > max(len(wa), len(wb))


def _alike(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, letters(a), letters(b), autojunk=False).ratio()


def _copy_of(witness) -> tuple[str, str] | None:
    """What says which copy a witness is: its name, and its address without the ayah."""
    if not isinstance(witness, dict) or not isinstance(witness.get("what"), str) or not isinstance(witness.get("address"), str):
        return None
    return witness["what"], re.sub(r"[0-9]+:[0-9]+", "S:A", witness["address"])


def _moved(key: str, entry: dict, entries: dict) -> tuple[list[str], str, str]:
    named, faults = _named(key, entry)
    if faults:
        return faults, "", ""
    text, place = place_of(key)
    surah, ayah = (int(x) for x in place.split(":"))
    for p in named:
        if f"{text}:{p}" not in entries:
            return [f"the text is taken from {p}, and {p} keeps it: that ayah has no entry of its own. A moved "
                    "text leaves the ayah it is served at; a text that stands at two ayahs is not moved"], "", ""
    if _tags(entry["fixed"]):
        return ["a moved text carries no tag and no note mark (a mark finds its note in its own ayah's list)"], "", ""
    moves = _surah_moves(text, surah, entries)
    if moves == key:
        return ["the new text is not made of the source's own words at " + ", ".join(named)
                + " (one whole stretch of each, in that order)"], "", ""
    if not isinstance(moves, dict):
        return [f"the moved entries of surah {surah} do not take each served word exactly once: words of the "
                "source would be lost or stand twice (a cut or a copy, not a move)"
                + (f"; the entry {moves} is not made of the texts it names" if isinstance(moves, str) else "")], "", ""
    way = moves[key]
    for p, (start, length) in way.items():
        if p == place:
            continue
        stays = entries[f"{text}:{p}"]
        taken = words(stays["upstream"])[start:start + length]
        kept = words(stays["fixed"])
        if stays.get("ground") != "moved" and any(kept[i:i + length] == taken for i in range(len(kept) - length + 1)):
            return [f"the text taken from {p} stays at {p} as well (the new text of {p} still holds it): a text "
                    "that stands at two ayahs is not moved"], "", ""
    # the entry's own served text: another entry takes it, or it may be dropped
    if not any(place in other for other in moves.values()):
        own = words(entry["upstream"])
        if any(unicodedata.category(c)[0] == "L" for c in " ".join(own)) and not _is_with_a_doubled_stretch(
                own, words(entry["fixed"])):
            return ["no entry takes the text served at this ayah, and it is neither a bare label nor the new text "
                    "with a stretch doubled: words of the source would be lost"], "", ""
    # where the text belongs
    how = entry.get("placed_by")
    if how == "names":
        first, last = PLACED_BY_NAMES.get((text, surah), (1, 0))
        if not first <= ayah <= last:
            return ["a text placed by the names and numbers of the Arabic must lie in a run this rule lists "
                    "(PLACED_BY_NAMES): outside them a second copy places a moved text"], "", ""
        if any(not first <= int(p.split(":")[1]) <= last for p in named):
            return [f"the text is taken from outside the run {surah}:{first} to {surah}:{last}"], "", ""
        # in a run every entry takes the WHOLE text served one ayah before it (or every entry the one after)
        def step_of(k: str) -> int | None:
            w = moves.get(k) or {}
            if len(w) != 1:
                return None
            (p, (start, length)), = w.items()
            if (start, length) != (0, len(words(entries[f"{text}:{p}"]["upstream"]))):
                return None
            return int(p.split(":")[1]) - int(place_of(k)[1].split(":")[1])

        in_run = [k for k, e in entries.items()
                  if e.get("ground") == "moved" and e.get("placed_by") == "names" and place_of(k)[0] == text
                  and place_of(k)[1].split(":")[0] == str(surah)
                  and first <= int(place_of(k)[1].split(":")[1]) <= last]
        steps = {k: step_of(k) for k in in_run}
        one_off = {s for s in steps.values() if s in (-1, 1)}
        mine = steps[key]
        turned_round = len(in_run) == last - first + 1 and len(one_off) == 1 and all(
            s in one_off or (s is not None and abs(s) == last - first) for s in steps.values())
        if mine in (-1, 1) and len(one_off) == 1:
            return [], "by-names", ""
        if mine is not None and abs(mine) == last - first and turned_round and ayah in (first, last):
            return [], "by-names", ""   # the run's two ends, where every text of the run is turned round by one
        return [], "", ("in a listed run an entry takes the whole text served one ayah before it (or after it), and "
                        "the run is off the same way throughout; where a text is cut in two, or which way a run is "
                        "turned, rests on no check here")
    if how != "second-copy":
        return ['"placed_by" must say what shows that the text belongs here: "second-copy" (with its "witness") '
                'or "names"'], "", ""
    witness, faults = _witness_text(entry)
    if faults:
        return faults, "", ""
    if letters(entry["fixed"]) == letters(witness):
        return [], "by-copy", ""
    # A second copy that types the text a little otherwise: it has this text (most of its words, in
    # order), it has it HERE and not at the ayahs the source serves it at, and what it has here is
    # nearer to the new text than to the served one.
    if not _same_text(entry["fixed"], witness):
        return ["the second copy does not have this text at this ayah (most of its words, in order)"], "", ""
    here = _alike(entry["fixed"], witness)
    for p in way:
        if p == place:
            continue
        there = entries[f"{text}:{p}"].get("witness")
        there = there.get("text") if isinstance(there, dict) else None
        if not isinstance(there, str):
            return [f"the second copy's text at {p} is not on record (the entry of {p} has no witness), so it "
                    "cannot be shown that the copy has this text here and not there"], "", ""
        if not here > _alike(entry["fixed"], there):
            return [f"the second copy has this text at {p}, where the source serves it, rather than here"], "", ""
    if not here > _alike(entry["upstream"], witness):
        return ["what the second copy has at this ayah is nearer to the served text than to the new one"], "", ""
    return [], "by-copy", ""


# ------------------------------------------------------------------ doubled

def _neighbour_texts(text: str, place: str, there: str, entry: dict, entries: dict) -> list[str]:
    other = entries.get(f"{text}:{there}")
    if other is not None:
        out = [other["upstream"]]
        if place not in (other.get("from") or []):   # never two entries that prove each other
            out.append(other["fixed"])
        return out
    recorded = entry.get("from_texts")
    if isinstance(recorded, dict) and isinstance(recorded.get(there), str):
        return [recorded[there]]
    return []


def _doubled(key: str, entry: dict, entries: dict) -> tuple[list[str], str, str]:
    up, fx = exact(entry["upstream"]), exact(entry["fixed"])
    if fx and up == fx + " " + fx:
        return [], "proven", ""
    named, faults = _named(key, entry)
    if faults:
        return ["the served text is not the new text twice in a row, and: " + f for f in faults], "", ""
    if len(named) != 1:
        return ['a doubled text of a neighbour names that one ayah under "from"'], "", ""
    text, place = place_of(key)
    there = named[0]
    if abs(int(there.split(":")[1]) - int(place.split(":")[1])) != 1:
        return [f'"from" names {there}, which is not the ayah before or after {place}'], "", ""
    if fx and up.startswith(fx + " "):
        cut = up[len(fx) + 1:]
    elif fx and up.endswith(" " + fx):
        cut = up[:-len(fx) - 1]
    else:
        return ["the new text is not the served text with its start or its end taken out"], "", ""
    if not _folded(cut):
        return ["what is taken out holds no letter: that is no text of a neighbour"], "", ""
    texts = _neighbour_texts(text, place, there, entry, entries)
    if not texts:
        return [f"the source's text at {there} is not in the file"], "", ""
    if any(_folded(cut) == _folded(t) for t in texts):
        return [], "proven", ""
    if not any(_folded(cut) in _folded(t) for t in texts):
        return [f"what is taken out does not stand in the text served at {there}"], "", ""
    return [], "", "what is taken out is the neighbour's words but not its whole text"


# -------------------------------------------------------------- second copy

def _witness_text(entry: dict) -> tuple[str | None, list[str]]:
    w = entry.get("witness")
    if not isinstance(w, dict):
        return None, ['"witness" is missing: which second copy, its public address, the day it was read, '
                      'and its text at this ayah']
    faults = []
    for field in ("what", "address", "text"):
        if not isinstance(w.get(field), str) or not w[field].strip():
            faults.append(f'"witness" lacks "{field}"')
    if not _is_a_day(w.get("read")):
        faults.append('"witness" lacks "read", the day the copy was read (YYYY-MM-DD)')
    return (None, faults) if faults else (w["text"], [])


def _second_copy(key: str, entry: dict, entries: dict) -> tuple[list[str], str, str]:
    witness, faults = _witness_text(entry)
    if faults:
        return faults, "", ""
    up, fx, wit = exact(entry["upstream"]), exact(entry["fixed"]), exact(witness)
    # the served text is the start of the witness's ayah
    if fx == wit and len(letters(wit)) > len(letters(up)) and letters(wit).startswith(letters(up)):
        return [], "by-copy", ""
    rest = fx[len(up):] if fx.startswith(up) else ""
    head = wit[:len(wit) - len(rest)] if rest and wit.endswith(rest) else ""
    if rest.strip(" ") and head and not head.endswith(" ") and _same_text(up, head):
        return [], "by-copy", ""   # the served text, with the witness's end put in as the witness writes it
    # no text of its own: another entry moves this ayah's whole served text to where it belongs,
    # placed by the same second copy
    text, place = place_of(key)
    lacking = ("the words are the witness's, but the served text is not the start of the witness's ayah, and no "
               "entry moves it away, so nothing a program checks says which of the two copies is the right one")
    if fx == wit:
        surah = int(place.split(":")[0])
        moves = _surah_moves(text, surah, entries)
        if isinstance(moves, dict):
            whole = (0, len(words(entry["upstream"])))
            for other_key, way in moves.items():
                other = entries[other_key]
                if (way.get(place) == whole and other.get("placed_by") == "second-copy"
                        and _copy_of(other.get("witness")) is not None
                        and _copy_of(other.get("witness")) == _copy_of(entry.get("witness"))):
                    return [], "by-copy", ""
        return [], "", lacking
    if letters(fx) == letters(wit):
        return [], "", lacking
    return ["the new text is neither the witness's ayah, nor the served text with the witness's end put in, "
            "nor a text with the witness's letters"], "", ""


def _announced(key: str, entry: dict, entries: dict, notes: dict) -> tuple[list[str], str, str]:
    a = entry.get("announcement")
    if not isinstance(a, dict) or not isinstance(a.get("place"), str) or not isinstance(a.get("n"), int):
        return ['"announcement" must name the source\'s note: {"place": "<a place of data/source_watch.json>", '
                '"n": <the note\'s number>}'], "", ""
    of_place = notes.get(a["place"]) if isinstance(notes, dict) else None
    note = of_place.get(a["n"]) if isinstance(of_place, dict) else None
    if not isinstance(note, dict):
        return [f'the note {a["n"]} of {a["place"]} is not on record in data/source_watch.json'], "", ""
    place = place_of(key)[1]
    if not re.search(rf"(?<![0-9:]){re.escape(place)}(?![0-9:])", str(note.get("title") or "")):
        return [f'the note {a["n"]} of {a["place"]} does not name the ayah {place}: '
                f'"{str(note.get("title") or "")[:80]}"'], "", ""
    if not re.search(rf"(?<![A-Za-z0-9_:-]){re.escape(text_id(key))}(?![0-9])", str(note.get("ours") or "")):
        return [f'the note {a["n"]} of {a["place"]} is not about this text ({text_id(key)})'], "", ""
    witness, faults = _witness_text(entry)
    if faults:
        return faults, "", ""
    if exact(entry["fixed"]) != exact(witness):
        return ["the new text is not the source's corrected ayah (the witness), character for character"], "", ""
    return [], "proven", ""


def notes_on_record(path: Path | None = None) -> dict:
    """{place: {note number: the note}} of the watch file."""
    data = json.loads((path or _DATA / "source_watch.json").read_text(encoding="utf-8"))
    return {place: {n["n"]: n for n in body.get("notes", []) if isinstance(n, dict) and isinstance(n.get("n"), int)}
            for place, body in data.items() if isinstance(body, dict)}


# ---------------------------------------------------------------- the judge

def _marks_stand_where_they_stood(entry: dict) -> bool:
    """Is every tag and note mark of the new text one of the served text's, in order, after the
    same words?"""
    served = [(exact(entry["upstream"][:m.start()]), m.group(0)) for m in _TAG.finditer(entry["upstream"])]
    at = 0
    for m in _TAG.finditer(entry["fixed"]):
        want = (exact(entry["fixed"][:m.start()]), m.group(0))
        while at < len(served) and served[at] != want:
            at += 1
        if at == len(served):
            return False
        at += 1
    return True


def judge(key: str, entry: dict, entries: dict, notes: dict | None = None) -> tuple[str, list[str]]:
    """(standing, why not): "proven", "by-copy", "by-names", kept on the "owner"'s word, "waits"
    for it, or "refused" with the reasons (the module's head says what each means)."""
    if not isinstance(key, str) or not _KEY.match(key):
        return "refused", ["not a key of the form <text>:<surah>:<ayah> (plain numbers, no leading zero)"]
    if not isinstance(entry, dict) or not isinstance(entry.get("upstream"), str) or not isinstance(entry.get("fixed"), str):
        return "refused", ['an entry needs "upstream" and "fixed"']
    ground = entry.get("ground")
    if ground not in GROUNDS:
        return "refused", [f'"ground" is {ground!r}: it must be one of {", ".join(GROUNDS)}']
    if exact(entry["upstream"]) == exact(entry["fixed"]):
        return "refused", ["the new text is the served text: nothing is repaired"]
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") and c not in "\t\n\r"
           for c in entry["fixed"] + _decoded(entry["fixed"])):
        return "refused", ["the new text holds a control character or a line mark (written out, or as a reference)"]
    entries = _well_formed(entries)
    if notes is None:
        notes = notes_on_record()
    owner, waits = entry.get("owner"), entry.get("waits")
    if owner is not None and waits is not None:
        return "refused", ['an entry carries "owner" or "waits", not both']
    # an entry that fits no kind stands only as the entry that was ruled on, or waits
    if owner is not None or waits is not None:
        named = OWNER_KEPT if owner is not None else WAITING
        if named.get(key) != pin(entry):
            return "refused", [
                ("this entry is not one of those the owner has ruled to keep" if owner is not None else
                 "this entry is not one of those that were on file when the rule was written")
                + " (or one of its texts has changed since): what fits no kind is an open fault of the text, "
                "not a repair"]
        if owner is not None and not (isinstance(owner, dict) and isinstance(owner.get("words"), str)
                                      and owner["words"].strip() and _is_a_day(owner.get("day"))):
            return "refused", ['"owner" must hold the owner\'s own words and the day: {"words": "...", "day": "YYYY-MM-DD"}']
        if waits is not None and not (isinstance(waits, str) and waits.strip()):
            return "refused", ['"waits" must say what a program cannot show']
    if ground == "moved":
        faults, standing, lacking = _moved(key, entry, entries)
    elif ground == "doubled":
        faults, standing, lacking = _doubled(key, entry, entries)
    elif ground == "second-copy":
        faults, standing, lacking = _second_copy(key, entry, entries)
    else:
        faults, standing, lacking = _announced(key, entry, entries, notes)
    if faults:
        return "refused", faults
    if owner is not None or waits is not None:
        if standing:
            return "refused", ['the facts of a kind hold for this entry: it carries neither "owner" nor "waits"']
        return ("owner" if owner is not None else "waits"), []
    if ground != "moved" and not _marks_stand_where_they_stood(entry):
        return "refused", ["the new text carries a tag or a note mark that the served text does not have there"]
    if standing:
        return standing, []
    return "refused", [f"{lacking or 'the facts of no kind hold'}: that takes a reading, and a reading is no ground"]


def standings(entries: dict, notes: dict | None = None) -> dict[str, tuple[str, list[str]]]:
    if notes is None:
        notes = notes_on_record()
    real = {k: v for k, v in entries.items() if not (isinstance(k, str) and k.startswith("_"))}
    out = {}
    for key, entry in real.items():
        try:
            out[key] = judge(key, entry, real, notes)
        except RepairRuleError as err:
            out[key] = ("refused", [str(err)])
        except (TypeError, ValueError, AttributeError, KeyError, IndexError, UnicodeError) as err:
            out[key] = ("refused", [f"the entry cannot be read ({type(err).__name__}: {err})"])
    return out


def faults(entries: dict, notes: dict | None = None) -> dict[str, list[str]]:
    """{key: why it is refused} over every entry of the repair file."""
    return {key: why for key, (standing, why) in standings(entries, notes).items() if standing == "refused"}


def waiting(entries: dict, notes: dict | None = None) -> dict[str, str]:
    """{key: what a program cannot show} of the entries that wait for the owner's word."""
    return {key: entries[key]["waits"] for key, (standing, _why) in standings(entries, notes).items()
            if standing == "waits"}


def counts(entries: dict, notes: dict | None = None) -> dict[str, int]:
    out = dict.fromkeys(STANDINGS, 0)
    for standing, _why in standings(entries, notes).values():
        out[standing] += 1
    return out


def require(entries: dict, notes: dict | None = None) -> None:
    """Stop when an entry is refused."""
    found = faults(entries, notes)
    if found:
        lines = [f"  {key}: {why}" for key, reasons in found.items() for why in reasons]
        raise RepairRuleError(
            f"{len(found)} repair(s) in data/translation_patches.json do not rest on a ground a program can check "
            "(moved, doubled, second-copy, announced). What rests on a reading is an open fault of the text "
            "and a point for its source, not a repair:\n" + "\n".join(lines[:40]))


# ------------------------------------------- the recorded evidence, against the sources at hand

def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _cached(name: str) -> tuple[object, str] | None:
    """(the value, the day it was fetched) of an entry of the data cache, or None."""
    from .data import cache as C

    path = C.DEFAULT_CACHE_DIR / f"{name}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("value"), datetime.date.fromtimestamp(data["_cached_at"]).isoformat()


def _served(text: str, surah: int, root: Path) -> tuple[list[str], str] | None:
    """(a surah's texts as the source serves them, the day of that copy), or None when they
    are not on this machine."""
    kind, _, ident = text.partition(":")
    if kind == "local":
        path = root / "data" / ident / f"{surah}.json"
        if not path.exists():
            return None
        rows, day = json.loads(path.read_text(encoding="utf-8")), ""
    elif kind == "quranenc":
        # the site's answer as it was served, read into the form an entry pins
        from .data.quranenc import cache_key, verses_of

        got = _cached(cache_key(ident, surah))
        if got is None:
            return None
        rows, day = verses_of(got[0], surah), got[1]
    else:
        name = {"quran_api": f"quran_api_trans{ident}_ch{surah}", "qul": f"qul_trans{ident}_ch{surah}",
                "fawazahmed0": f"fawazahmed0_{ident}_ch{surah}"}.get(kind)
        got = _cached(name) if name else None
        if got is None:
            return None
        rows, day = got
    if not isinstance(rows, list):
        return None
    return [r.get("text", "") if isinstance(r, dict) else "" for r in rows], day


def _witness_at_hand(witness: dict, place: str, root: Path) -> tuple[str | None, str, str]:
    """(the witness's ayah as this machine holds that copy, the day of that copy, why not)."""
    surah, ayah = (int(x) for x in place.split(":"))
    address = witness.get("address")
    if not isinstance(address, str):
        return None, "", "WRONG: the witness has no address"
    m = re.fullmatch(r"https://qul\.tarteel\.ai/api/v1/translations/(\d+)/by_range\?from=(\d+:\d+)&to=(\d+:\d+)", address)
    if m:
        if m.group(2) != place or m.group(3) != place:
            return None, "", "WRONG: the witness's address names another ayah"
        whole = _cached(f"qul_trans_full_{m.group(1)}")
        if whole is not None and isinstance(whole[0], dict):
            for row in whole[0].get("rows", []):
                if len(row) == 3 and int(row[0]) == surah and int(row[1]) == ayah:
                    return row[2], whole[1], ""
        got = _served(f"qul:{m.group(1)}", surah, root)
        if got and ayah <= len(got[0]):
            return got[0][ayah - 1], got[1], ""
        return None, "", "that copy is not on this machine"
    m = re.fullmatch(r"data/([A-Za-z0-9_-]+)/(\d+)\.json in this repository", address)
    kind = "local"
    if not m:
        m = re.fullmatch(r"https://cdn\.jsdelivr\.net/gh/fawazahmed0/quran-api@1/editions/([A-Za-z0-9-]+)/(\d+)\.json", address)
        kind = "fawazahmed0"
    if m:
        if int(m.group(2)) != surah:
            return None, "", "WRONG: the witness's address names another surah"
        got = _served(f"{kind}:{m.group(1)}", surah, root)
        if got and ayah <= len(got[0]):
            return got[0][ayah - 1], got[1], ""
        return None, "", "that copy is not on this machine"
    return None, "", "WRONG: an address this check cannot read (a new kind of witness needs its reader here)"


def evidence(entries: dict, root: Path | None = None) -> tuple[dict[str, int], list[str]]:
    """({what was compared: how many}, the entries whose record is not what a source has).

    Every recorded text against the sources on this machine: an entry's "upstream" (the text
    its source serves at the ayah, or already the new text), each "from_texts", each "witness".
    What is not on this machine is counted, not judged."""
    root = root or _DATA.parent
    tally: dict[str, int] = {}
    wrong: list[str] = []

    def count(what: str) -> None:
        tally[what] = tally.get(what, 0) + 1

    for key, entry in _well_formed(entries).items():
        place = place_of(key)[1]
        surah, ayah = (int(x) for x in place.split(":"))
        got = _served(text_id(key), surah, root)
        rows = got[0] if got else None
        if rows is None:
            count("served text: not on this machine")
        elif ayah > len(rows):
            count("served text: DIFFERS")
            wrong.append(f"{key}: the surah has {len(rows)} ayahs")
        elif _squash(rows[ayah - 1]) == _squash(entry["upstream"]):
            count("served text: as pinned")
        elif _squash(rows[ayah - 1]) == _squash(entry["fixed"]):
            count("served text: the source now has the new text")
        else:
            count("served text: DIFFERS")
            wrong.append(f"{key}: the source serves another text than the entry pins")
        recorded = entry.get("from_texts") if isinstance(entry.get("from_texts"), dict) else {}
        for there, text in recorded.items():
            a = int(there.split(":")[1]) if isinstance(there, str) and _PLACE.match(there) else 0
            if rows is None:
                count("text of another ayah: not on this machine")
            elif isinstance(text, str) and 1 <= a <= len(rows) and _squash(rows[a - 1]) == _squash(text):
                count("text of another ayah: as recorded")
            else:
                count("text of another ayah: DIFFERS")
                wrong.append(f"{key}: the source's text at {there} is not what the entry records")
        witness = entry.get("witness")
        if isinstance(witness, dict) and isinstance(witness.get("text"), str):
            text, day, why = _witness_at_hand(witness, place, root)
            if why.startswith("WRONG: "):
                count("witness: DIFFERS")
                wrong.append(f"{key}: {why[7:]}")
            elif text is None:
                count(f"witness: {why}")
            elif _squash(text) == _squash(witness["text"]):
                count("witness: as recorded")
            elif (entry.get("ground") == "announced" and day and _is_a_day(witness.get("read"))
                  and day < witness["read"]):
                count("witness: this machine's copy is older than the announced correction")
            else:
                count("witness: DIFFERS")
                wrong.append(f"{key}: the witness's text on this machine"
                             + (f" (its copy of {day})" if day else "") + " is not what the entry records")
    return tally, wrong
