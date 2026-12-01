"""The eight checks of the intake check (F1 to F8). Each takes a Unit (see
audit_lib) and returns rows: dicts with the keys of ROW_KEYS. F5 takes two
copies of one work.

Every rule and threshold is the same for every work. Three rules were
corrected while the checks were first tried on known faults: F2 looks
past neighbouring short entries, F3 knows
Urdu's closing quote and trailing references, F4 counts one contained
entry, not two.

F1  coverage and spans
F2  fragment: shorter than a tenth of the work's median entry, beside an
    entry at least ten times longer (and at least the median); a run of
    such fragments counts as standing beside the long entry
F3  cut: an end with a lead-in (: , ; - and the like), an end without the
    script's full stop, an English end inside an Arabic quote, a bare
    number after the last full stop; a start with a small letter or
    closing punctuation
F4  repeats: one text on several entries, an entry that holds most (60%
    of the word 4-grams) of another entry of its surah, a surah's first
    entry with half of its word 4-grams in the surah before
F5  two copies: where each ayah's entry starts
F6  characters: U+FFFD, control, private use, unassigned, tags or entities
    shown as text, text decoded twice, inline [[...]] apparatus; in the
    second-text path, paragraphs glued together
F7  self-reference: the ayah numbers an entry gives itself must lie in the
    span it is shown for
F8  labels: a leftover number label at the start, an entry with only the
    translation line, an entry that is only a pointer or a placeholder,
    print page marks (on a line of their own or inline "[ ص: N ]"); for
    QUL 169's markup, commentary that runs on inside a translation line up
    to the ayah number. The last three were added after reading samples.
"""

from __future__ import annotations

import collections
import re
import statistics
import unicodedata

from audit_lib import (DIG, Entry, Unit, consonant_words, containment, cut, end_class, hafs_words,
                       norm_for_compare, norm_ws, shingles, start_class, to_int)

ROW_KEYS = ["check", "unit", "work", "use", "used_in", "place", "class", "measure", "text"]


def row(check: str, u: Unit, place: str, cls: str, measure: str, text: str) -> dict:
    return {"check": check, "unit": u.uid, "work": u.work, "use": u.use, "used_in": u.used_in,
            "place": place, "class": cls, "measure": measure, "text": text}


# ---------------------------------------------------------------------------
# F1 coverage and spans
# ---------------------------------------------------------------------------

def f1(u: Unit, source_has_text: dict | None = None) -> tuple[list[dict], dict]:
    rows = []
    stats = {}
    total = sum(u.ayah_counts.values())
    covered = sum(1 for k in u.per_ayah if k[1] >= 1)
    stats["ayahs"] = total
    stats["covered"] = covered
    stats["multi_spans"] = sum(1 for e in u.entries if e.end != e.start)
    complete = covered >= 0.9 * total
    stats["complete"] = complete
    for (s, a), what, detail in u.issues:
        rows.append(row("F1", u, f"{s}:{a}", what, detail, ""))
    # whole surahs without an entry
    empty = [s for s in sorted(u.ayah_counts) if not any((s, a) in u.per_ayah
                                                          for a in range(1, u.ayah_counts[s] + 1))]
    stats["empty_surahs"] = len(empty)
    stats["last_surah"] = max((s for (s, a) in u.per_ayah), default=0)
    if complete:
        for s in empty:
            rows.append(row("F1", u, f"{s}", "no entry in the whole surah",
                            f"{u.ayah_counts[s]} ayahs", ""))
        words = hafs_words() if u.numbering == "hafs" else {}
        for s in sorted(u.ayah_counts):
            if s in empty:
                continue
            missing = [a for a in range(1, u.ayah_counts[s] + 1) if (s, a) not in u.per_ayah]
            for a in missing:
                # are the ayah's words quoted in the entry before or after it?
                aw = set(words.get((s, a), []))
                where = []
                for step, label in ((-1, "before"), (1, "after")):
                    b = a + step
                    while 1 <= b <= u.ayah_counts[s] and (s, b) not in u.per_ayah:
                        b += step
                    j = u.per_ayah.get((s, b))
                    if j is not None and len(aw) >= 2:
                        share = len(aw & set(consonant_words(u.entries[j].text))) / len(aw)
                        if share >= 0.6:
                            where.append(f"{label} ({u.entries[j].place}, {share:.0%} of its words)")
                cls = ("no entry for this ayah; its words are quoted in the entry " + " and ".join(w.split(" (")[0] for w in where)
                       if where else "no entry for this ayah")
                rows.append(row("F1", u, f"{s}:{a}", cls, "; ".join(where), ""))
    else:
        run = []
        for s in list(range(1, 115)) + [999]:
            if s in empty:
                run.append(s)
                continue
            if len(run) >= 5:
                rows.append(row("F1", u, f"{run[0]}-{run[-1]}", "no entry in a run of whole surahs",
                                f"{len(run)} surahs; coverage {covered}/{total} ayahs; last surah with an entry {stats['last_surah']}", ""))
            run = []
    # spans
    if u.use != "book second text":
        seen_ayah = {}
        for i, e in enumerate(u.entries):
            n = u.ayah_counts.get(e.surah, 0)
            if e.start > e.end or e.start < 1 or e.end > n:
                rows.append(row("F1", u, e.place, "a span outside its surah or reversed",
                                f"surah has {n} ayahs", cut(e.text, 80)))
                continue
            want = set(range(e.start, e.end + 1))
            have = set(e.ayahs)
            if want - have:
                lost = sorted(want - have)
                where = []
                for a in lost:
                    j = u.per_ayah.get((e.surah, a))
                    where.append(f"{a}->" + (u.entries[j].place if j is not None else "none"))
                rows.append(row("F1", u, e.place, "the span names ayahs that show another entry or none",
                                "; ".join(where[:8]), cut(e.text, 80)))
            if have - want:
                rows.append(row("F1", u, e.place, "ayahs outside the span show this entry",
                                ",".join(str(a) for a in sorted(have - want)), cut(e.text, 80)))
            for a in want:
                if (e.surah, a) in seen_ayah and seen_ayah[(e.surah, a)] != i:
                    rows.append(row("F1", u, f"{e.surah}:{a}", "two spans claim this ayah",
                                    f"{u.entries[seen_ayah[(e.surah, a)]].place} and {e.place}", ""))
                seen_ayah[(e.surah, a)] = i
    # spans that the builder inferred: ayahs the source left empty
    if source_has_text is not None:
        inferred = []
        for (s, a), j in u.per_ayah.items():
            if not source_has_text.get((s, a)):
                inferred.append((s, a, u.entries[j].place))
        stats["inferred_ayahs"] = len(inferred)
    return rows, stats


# ---------------------------------------------------------------------------
# F2 fragments
# ---------------------------------------------------------------------------

def f2(u: Unit) -> tuple[list[dict], dict]:
    rows = []
    lens = [e.length for e in u.entries if e.length]
    if not lens:
        return rows, {"median": 0}
    med = statistics.median(lens)
    by = u.surah_entries()
    for s, idxs in by.items():
        # one text shown on several entries counts once
        seq = []
        for i in idxs:
            if seq and u.entries[seq[-1]].text == u.entries[i].text:
                continue
            seq.append(i)
        def short(x):
            return x.length <= 0.1 * med

        for k, i in enumerate(seq):
            e = u.entries[i]
            L = e.length
            if not L or L > 0.1 * med:
                continue
            # the nearest entry on each side that is not itself that short
            # (a run of fragments stands beside the long entry as a whole)
            nb = []
            for step in (-1, 1):
                j = k + step
                while 0 <= j < len(seq) and abs(j - k) <= 6 and short(u.entries[seq[j]]):
                    j += step
                if 0 <= j < len(seq) and abs(j - k) <= 6:
                    nb.append(u.entries[seq[j]])
            big = max(nb, key=lambda x: x.length, default=None)
            if big is None or big.length < max(10 * L, med):
                continue
            rows.append(row("F2", u, e.place, "far shorter than the work's median, beside a far longer entry",
                            f"{L} letters; median {int(med)}; neighbour {big.place} {big.length} letters",
                            cut(e.text, 160)))
    return rows, {"median": int(med)}


# ---------------------------------------------------------------------------
# F3 cut in mid sentence
# ---------------------------------------------------------------------------

def f3(u: Unit) -> list[dict]:
    rows = []
    seen = set()
    for e in u.entries:
        key = (e.surah, e.text)
        if key in seen:
            continue
        seen.add(key)
        if not e.text.strip():
            continue
        ec = end_class(e.text, u.lang)
        if ec:
            rows.append(row("F3", u, e.place, ec[0], f"{e.length} letters", "... " + ec[1]))
        sc = start_class(e.text)
        if sc:
            rows.append(row("F3", u, e.place, sc[0], f"{e.length} letters", sc[1] + " ..."))
    return rows


# ---------------------------------------------------------------------------
# F4 repeats
# ---------------------------------------------------------------------------

def _same_words(u: Unit, e1: Entry, e2: Entry) -> bool:
    q1 = [u.quran_text.get((e1.surah, a)) for a in range(e1.start, e1.end + 1)]
    q2 = [u.quran_text.get((e2.surah, a)) for a in range(e2.start, e2.end + 1)]
    if not all(q1) or not all(q2):
        return False
    return q1 == q2 or q1[0] == q2[0]


def f4(u: Unit) -> list[dict]:
    rows = []
    groups = collections.defaultdict(list)
    for i, e in enumerate(u.entries):
        t = norm_ws(e.text)
        if len(t) >= 20:
            groups[t].append(i)
    for t, idxs in groups.items():
        if len(idxs) < 2:
            continue
        idxs.sort(key=lambda i: (u.entries[i].surah, u.entries[i].start))
        # runs of neighbours
        run = [idxs[0]]
        runs = []
        for i in idxs[1:]:
            p, e = u.entries[run[-1]], u.entries[i]
            if e.surah == p.surah and e.start == p.end + 1:
                run.append(i)
            else:
                runs.append(run)
                run = [i]
        runs.append(run)
        for r in runs:
            if len(r) > 1:
                first, last = u.entries[r[0]], u.entries[r[-1]]
                cls = ("the same passage under each ayah, with a one-ayah label each"
                       if u.use == "book second text" else "the same text on neighbouring entries")
                rows.append(row("F4", u, f"{first.surah}:{first.start}-{last.end}", cls,
                                f"{len(r)} entries; {len(t)} letters", cut(t, 120)))
        if len(runs) > 1:
            heads = [u.entries[r[0]] for r in runs]
            for k in range(1, len(heads)):
                e0, e1 = heads[0], heads[k]
                same = _same_words(u, e0, e1)
                cls = ("the same text on ayahs that are the same words (a refrain)" if same
                       else "the same text on ayahs that are not the same words")
                rows.append(row("F4", u, f"{e1.place} = {e0.place}", cls, f"{len(t)} letters", cut(t, 120)))
    # an entry that holds most of the text of two or more other entries of
    # its surah (word 4-grams; an entry needs 20 of them to count)
    by = u.surah_entries()
    prev_sh, prev_s = {}, None
    for s in sorted(by):
        idxs = by[s]
        sh = {i: shingles(norm_for_compare(u.entries[i].text), 4) for i in idxs}
        if len(idxs) >= 3:
            texts = {i: norm_ws(u.entries[i].text) for i in idxs}
            med = statistics.median(len(t) for t in texts.values())
            for i in idxs:
                t = texts[i]
                if len(t) < 2 * med or len(t) < 400:
                    continue
                hits = [j for j in idxs if j != i and texts[j] != t and len(sh[j]) >= 10
                        and len(sh[j] & sh[i]) >= 0.6 * len(sh[j])]
                if len(hits) >= 1:
                    e = u.entries[i]
                    rows.append(row("F4", u, e.place, "holds most of the text of other entries of its surah",
                                    f"{len(hits)} of {len(idxs) - 1}: " + ", ".join(u.entries[j].place for j in sorted(hits, key=lambda j: u.entries[j].start)[:8]) + f"; {len(t)} letters",
                                    cut(t, 120)))
        # a surah's first entry that carries text of the surah before: half
        # or more of its word 4-grams are found in one entry of the surah
        # before. When that entry is about an ayah of the same words (the
        # opening letters "Ha Mim" of surahs 40 to 46), it is a refrain.
        first_i = idxs[0]
        first = u.entries[first_i]
        if (u.use != "overview" and prev_s == s - 1 and s > 1 and first.start == 1
                and len(sh[first_i]) >= 20 and prev_sh):
            best_j, best = None, 0.0
            for j, shj in prev_sh.items():
                share = len(sh[first_i] & shj) / len(sh[first_i])
                if share > best:
                    best_j, best = j, share
            if best >= 0.5:
                same = _same_words(u, first, u.entries[best_j])
                cls = ("the surah's first entry repeats the entry of the same words in the surah before (a refrain)"
                       if same else "the surah's first entry carries text of the surah before")
                rows.append(row("F4", u, first.place, cls,
                                f"{best:.0%} of its word 4-grams are in {u.entries[best_j].place}", cut(first.text, 120)))
        prev_sh = sh
        prev_s = s
    return rows


# ---------------------------------------------------------------------------
# F5 two copies of one work
# ---------------------------------------------------------------------------

def starts_from_spans(spans: dict) -> dict:
    """spans: (s, a) -> (start, end) or None. Returns (s, a) -> start."""
    return {k: v[0] for k, v in spans.items() if v}


def f5(name: str, used_in: str, a_spans: dict, b_spans: dict, a_text: dict, b_text: dict,
       counts: dict, a_label: str, b_label: str, compare_text: bool = True) -> tuple[list[dict], dict]:
    """a_spans/b_spans: (s, a) -> (start, end) of the entry the ayah shows, or
    None. a_text/b_text: (s, start) -> plain text of that entry."""
    rows = []
    stats = collections.Counter()

    class U:  # a stand-in for row()
        uid = name
        work = name
        use = "two copies"
    U.used_in = used_in

    def r(place, cls, measure, text):
        rows.append(row("F5", U, place, cls, measure, text))

    sa = {k for k, v in a_spans.items() if v and v[0] == k[1]}
    sb = {k for k, v in b_spans.items() if v and v[0] == k[1]}
    diff = sorted(sa ^ sb)
    diffset = set(diff)
    for (s, a) in diff:
        in_a = (s, a) in sa
        other_spans = b_spans if in_a else a_spans
        other_only = (sb - sa) if in_a else (sa - sb)
        here, there = (a_label, b_label) if in_a else (b_label, a_label)
        ov = other_spans.get((s, a))
        if ov is None:
            cls = f"{here} has an entry here; {there} has none for this ayah"
        elif (s, a - 1) in other_only or (s, a + 1) in other_only:
            cls = "shift by one ayah"
        elif ov[0] < a:
            cls = f"{here} starts an entry here; {there} groups this ayah with the ayahs before"
        else:
            cls = f"{here} starts an entry here; {there}'s entry starts later"
        stats[cls] += 1
        mine = (a_spans if in_a else b_spans).get((s, a))
        r(f"{s}:{a}", cls, f"{here} {s}:{mine[0]}-{mine[1]}; {there} " + (f"{s}:{ov[0]}-{ov[1]}" if ov else "none"),
          cut((a_text if in_a else b_text).get((s, a), ""), 100))
    # same start, different text; or a fragment in one copy
    # lengths in letters without vowel marks or punctuation: a vowelled copy
    # and an unvowelled one of the same text then measure the same
    na_all = {k: norm_for_compare(t) for k, t in a_text.items()}
    nb_all = {k: norm_for_compare(t) for k, t in b_text.items()}
    common = sorted(sa & sb)
    for (s, a) in common:
        ta, tb = a_text.get((s, a), ""), b_text.get((s, a), "")
        na, nb = na_all.get((s, a), ""), nb_all.get((s, a), "")
        la, lb = len(na), len(nb)
        if (la < 300 and lb > max(800, 3 * la)) or (lb < 300 and la > max(800, 3 * lb)):
            stats["a fragment in one copy, a commentary in the other"] += 1
            r(f"{s}:{a}", "a fragment in one copy, a commentary in the other",
              f"{a_label} {la} letters; {b_label} {lb} letters", cut(ta if la < lb else tb, 100))
            continue
        if not compare_text:
            continue
        c = containment(shingles(na, 3), shingles(nb, 3))
        if c < 0.3 and min(la, lb) >= 40:
            stats["the same start, a different text"] += 1
            r(f"{s}:{a}", "the same start, a different text",
              f"shared word triples {c:.2f}; {a_label} {la}, {b_label} {lb} letters",
              f"{a_label}: {cut(ta, 70)} | {b_label}: {cut(tb, 70)}")
    # volume per surah
    for s in range(1, 115):
        va = sum(len(t) for (ss, _), t in na_all.items() if ss == s)
        vb = sum(len(t) for (ss, _), t in nb_all.items() if ss == s)
        if va == 0 and vb == 0:
            continue
        ratio = (vb / va) if va else float("inf")
        if ratio < 0.75 or ratio > 1.33:
            stats["volume differs by more than a quarter"] += 1
            r(f"{s}", "volume differs by more than a quarter",
              f"{a_label} {va} letters; {b_label} {vb} letters; ratio {ratio:.2f}", "")
    stats["starts in A"] = len(sa)
    stats["starts in B"] = len(sb)
    stats["starts differ"] = len(diff)
    return rows, stats


# ---------------------------------------------------------------------------
# F6 characters
# ---------------------------------------------------------------------------

_LEFT_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]{0,120})?/?>")
_LEFT_ENT = re.compile(r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_MOJIBAKE = re.compile("(?:â€[\u0080-¿‘-›€™œšžŸ˜]"
                       "|Ã[\u0080-¿‘-›ŒœŠšŸŽž]"
                       "|Â[ -¿]"
                       "|[ØÙÚÛ][\u0080-¿‘-›ŒœŠšŸŽžƒˆ˜€™])")
_APPARATUS = re.compile(r"\[\[.*?\]\]", re.S)
_PARA_JOIN = re.compile(r"(?:</p>|</div>|<br\s*/?>|</h\d>)\s*(?:<(?:p|div|h\d)\b[^>]*>)?")
_TAGS = re.compile(r"<[^>]+>")


def char_class(ch: str) -> str | None:
    if ch == "�":
        return "U+FFFD replacement character"
    cat = unicodedata.category(ch)
    if cat == "Cc" and ch not in "\n\t\r":
        return "control character"
    if cat == "Co":
        return "private-use character"
    if cat == "Cn":
        return "unassigned code point (Unicode 15.1)"
    return None


def f6(u: Unit) -> list[dict]:
    rows = []
    seen = set()
    for e in u.entries:
        if (e.surah, e.text) in seen:
            continue
        seen.add((e.surah, e.text))
        t = e.text
        found = collections.defaultdict(list)
        for i, ch in enumerate(t):
            c = char_class(ch)
            if c:
                found[c].append((i, ch))
        for c, hits in found.items():
            i = hits[0][0]
            cps = sorted({f"U+{ord(ch):04X}" for _, ch in hits})
            rows.append(row("F6", u, e.place, c, f"{len(hits)}x " + " ".join(cps[:6]),
                            norm_ws(t[max(0, i - 50):i + 50])))
        if u.use == "book second text" and e.src_html:
            # the second-text path strips tags without a space: where one
            # paragraph ends and the next begins, the words are glued
            glued = 0
            for m in _PARA_JOIN.finditer(e.src_html):
                before = _TAGS.sub("", e.src_html[max(0, m.start() - 200):m.start()])[-1:]
                after = _TAGS.sub("", e.src_html[m.end():m.end() + 200])[:1]
                if before and after and not before.isspace() and not after.isspace():
                    glued += 1
            if glued:
                rows.append(row("F6", u, e.place, "paragraphs glued together (no space where one ended)",
                                f"{glued} joins", cut(t, 100)))
        for cls, rx in (("a tag shown as text", _LEFT_TAG), ("an entity shown as text", _LEFT_ENT),
                        ("text decoded twice (mojibake)", _MOJIBAKE),
                        ("inline apparatus [[...]] shown as text", _APPARATUS)):
            ms = list(rx.finditer(t))
            if ms:
                m = ms[0]
                rows.append(row("F6", u, e.place, cls, f"{len(ms)}x; first {m.group(0)[:40]!r}",
                                norm_ws(t[max(0, m.start() - 50):m.end() + 50])))
    return rows


# ---------------------------------------------------------------------------
# F7 self-reference
# ---------------------------------------------------------------------------

def _label_bayan(t):
    m = re.match(r"^\s*آیا?ت\s*([" + DIG + r"]+)(?:\s*(?:تا|‘|’|،|,|-|–|اور|و)\s*([" + DIG + r"]+))?", t)
    return (to_int(m.group(1)), to_int(m.group(2) or m.group(1))) if m else None


def _label_zilal(t):
    m = re.match(r"^\s*آیت\s*[”“\"]?\s*نمبر\s*([" + DIG + r"]+)(?:\s*(?:تا|-|–|‘)\s*(?:نمبر\s*)?([" + DIG + r"]+))?", t)
    return (to_int(m.group(1)), to_int(m.group(2) or m.group(1))) if m else None


# "আয়াত" (ayat): the source writes য় as one character (U+09DF); NFC splits it
_BN_AYAT = chr(0x986) + "(?:" + chr(0x9DF) + "|" + chr(0x9AF) + chr(0x9BC) + ")" + chr(0x9BE) + chr(0x9A4)
_BN_NUM = "[" + chr(0x9E6) + "-" + chr(0x9EF) + "]+"
_BN_LABEL = re.compile(r"^\s*(" + _BN_NUM + r")(?:\s*(?:-|–|" + chr(0x993) + r"|থেকে)\s*(" + _BN_NUM + r"))?\s*"
                       + chr(0x9A8) + chr(0x982) + r"\s*" + _BN_AYAT)


def _label_bn(t):
    m = _BN_LABEL.match(t)
    return (to_int(m.group(1)), to_int(m.group(2) or m.group(1))) if m else None


def _label_mukh_bn(t):
    m = re.match(r"^\s*([০-৯]+)(?:\s*-\s*([০-৯]+))?\s*\.", t)
    return (to_int(m.group(1)), to_int(m.group(2) or m.group(1))) if m else None


def _label_range_dash(t):
    m = re.match(r"^\s*([" + DIG + r"]+)\s*-\s*([" + DIG + r"]+)\s*-", t)
    return (to_int(m.group(1)), to_int(m.group(2))) if m else None


LABEL_PARSERS = {
    "qc159": _label_bayan,          # Bayan ul Quran: "آیت 3", "آیات 1 تا 5", "آیت 7 ‘ 8"
    "qc157": _label_zilal,          # Fi Zilal (Urdu): "آیت ” نمبر 136"
    "qc164": _label_bn,             # Ibn Kathir (Bengali): "১১-১২ নং আয়াতের তাফসীর"
    "qc381": _label_bn,             # Fathul Majid: "২৩-২৪ নং আয়াতের তাফসীর"
    "qul180": _label_mukh_bn,       # al-Mukhtasar (Bengali): "৩." "১০-১১."
    "qul1276": _label_range_dash,   # al-Mukhtasar (Pashto): a few "3- 4-"
}

_IK_SPAN_NUM = re.compile(r"<span>\((\d{1,3})\)</span>")
_IK_SECTION = re.compile(r"\((\d{1,3})\. [A-Z\"'`(]")
_REBAR = re.compile(r"\[\s*[^\[\]]*?\(([٠-٩]{1,3})\)\s*\]")


def f7(u: Unit) -> tuple[list[dict], str]:
    """Returns rows and what was checked (or 'n/a')."""
    rows = []
    fam = u.family
    if u.numbering == "warsh":
        return rows, "n/a (the work numbers itself in Hafs numbering)"
    if fam in LABEL_PARSERS:
        parse = LABEL_PARSERS[fam]
        n_lab = 0
        for e in u.entries:
            lab = parse(norm_ws(e.text))
            if not lab:
                continue
            n_lab += 1
            lo, hi = lab
            if (lo, hi) == (e.start, e.end):
                continue
            if lo >= e.start and hi <= e.end:
                cls = "the span is wider than the entry's own label"
            elif lo <= e.start and hi >= e.end:
                cls = "the entry's own label names more ayahs than its span"
            else:
                cls = "the entry's own label names other ayahs"
            rows.append(row("F7", u, e.place, cls, f"label {lo}" + (f"-{hi}" if hi != lo else "") + f"; span {e.start}-{e.end}",
                            cut(e.text, 100)))
        return rows, f"leading label, {n_lab} entries carry one"
    if fam == "qul169" and u.numbering == "hafs":
        n = 0
        for e in u.entries:
            src = e.src_html
            nums = [int(x) for x in _IK_SPAN_NUM.findall(src)] + [int(x) for x in _IK_SECTION.findall(src)]
            n += len(nums)
            out = sorted({x for x in nums if not (e.start <= x <= e.end)})
            if out:
                rows.append(row("F7", u, e.place, "quotes ayah numbers of its surah outside its span",
                                f"numbers {','.join(map(str, out[:10]))}; span {e.start}-{e.end}", cut(e.text, 100)))
        return rows, f"ayah numbers in the translation lines and section openers ({n} numbers)"
    if fam == "qc804":
        n = 0
        for e in u.entries:
            nums = [to_int(x) for x in _REBAR.findall(e.text)]
            n += len(nums)
            out = sorted({x for x in nums if not (e.start <= x <= e.end)})
            if out:
                rows.append(row("F7", u, e.place, "quotes ayah numbers of its surah outside its span",
                                f"numbers {','.join(map(str, out[:10]))}; span {e.start}-{e.end}", cut(e.text, 100)))
        return rows, f"ayah numbers in bracketed quotes ({n} numbers)"
    return rows, "n/a"


# ---------------------------------------------------------------------------
# F8 labels
# ---------------------------------------------------------------------------

_REMNANT = re.compile(r"^\s*(?:[&+،,]\s*[" + DIG + r"]{1,3}\s*[.\-]|[" + DIG + r"]{1,3}\s*(?:&|and|،|,)\s*[" + DIG + r"]{1,3}\s*\.|[" + DIG + r"]{1,3}\s*[.\-]\s)")
_POINTER = re.compile(r"^\s*[\[(]?\s*(?:راجع|انظر|ينظر|see\b|cf\.|vedi\b|voir\b|lihat\b|bkz\.|см\.)", re.I)
_PAGE_MARK = re.compile(r"(?m)^(?:صفحہ\s*نمبر\s*[" + DIG + r"]+|[" + DIG + r"]{2,6})$")
_PAGE_INLINE = re.compile(r"\[\s*ص\s*:\s*[" + DIG + r"]+\s*\]")
_PLACEHOLDER = re.compile(r"^\s*(?:لا يوجد تفسير لهذه|\*+\s*$)")
_RUN_ON = re.compile(r"([A-Za-z]+)\s*<span>\((\d+)\)</span>\s*$")
_CLOSED_QUOTE = re.compile(r"[.!?]\)\s+[A-Z]")
_GRAY = re.compile(r'<span class="gray">|</span>')


def f8(u: Unit) -> tuple[list[dict], str]:
    rows = []
    starts = [bool(_REMNANT.match(norm_ws(e.text))) for e in u.entries if e.text.strip()]
    labelled_work = starts and sum(starts) / len(starts) >= 0.1
    seen = set()
    for e in u.entries:
        if (e.surah, e.text) in seen or not e.text.strip():
            continue
        seen.add((e.surah, e.text))
        t = norm_ws(e.text)
        if not labelled_work and _REMNANT.match(t):
            rows.append(row("F8", u, e.place, "a number label left at the start", "", cut(t, 100)))
        if len(t) < 80 and _POINTER.match(t):
            rows.append(row("F8", u, e.place, "the entry is only a pointer to another place",
                            f"{len(t)} letters", t))
        pm = _PAGE_MARK.findall(e.text)
        if pm:
            rows.append(row("F8", u, e.place, "print page marks or bare numbers on a line of their own",
                            f"{len(pm)}x; first {pm[0]!r}", cut(t, 80, "end")))
        pi = _PAGE_INLINE.findall(e.text)
        if pi:
            rows.append(row("F8", u, e.place, "print page marks inside the text ([ ص: N ])",
                            f"{len(pi)}x; first {pi[0]!r}", cut(t, 80)))
        if _PLACEHOLDER.match(t):
            rows.append(row("F8", u, e.place, "a placeholder instead of commentary", f"{len(t)} letters", t[:80]))
        if u.family == "qul169" and e.src_html:
            paras = re.findall(r"<(p|div|h\d)\b([^>]*)>", e.src_html)
            commentary = [p for p in paras if not ('translation' in p[1] or 'class="ar' in p[1])]
            if paras and not commentary:
                rows.append(row("F8", u, e.place, "only the work's translation line, no commentary",
                                f"{len(t)} letters", cut(t, 140)))
            # commentary that runs on inside a translation paragraph, which
            # then ends with a word and the ayah number: "Most Great.) Allah sai (34)"
            for p in re.findall(r"<p\b[^>]*>(.*?)</p>", e.src_html, re.S):
                m = _RUN_ON.search(p)
                if m and _CLOSED_QUOTE.search(_GRAY.sub("", p)):
                    pl = _TAGS.sub("", p)
                    rows.append(row("F8", u, e.place, "commentary runs on inside the translation line, up to the ayah number",
                                    f"last word {m.group(1)!r} before ({m.group(2)})", "... " + norm_ws(pl)[-110:]))
    what = "number labels are the norm here (see F7)" if labelled_work else "label remnants, pointers, page marks"
    if u.family == "qul169":
        what += ", translation-only entries"
    return rows, what
