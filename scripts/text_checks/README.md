# Text checks

Every text the books carry (a translation, a tafsir) and every package the reader's plugin downloads is checked here before it ships, the same way each time. The checks are mechanical: they read letters, lengths, positions, labels, and a second copy of the same work where one exists. They cannot judge meaning.

Three parts work together:

| Part | Where | What it does |
|---|---|---|
| The list | `data/texts.json` | One entry per text: the state it was last checked in (a digest), the day, what the checks counted, every known fault, and what was decided about it |
| The checks | `scripts/text_checks/` | Two suites, one for translations and one for tafsir and commentary, and `record.py`, which writes their outcome into the list |
| The gate | `src/quran_ebook/texts.py` | Every build compares the texts it has just loaded with the list; the publisher of the plugin's packages does the same |

## The rules of the gate

- A text that is **not in the list** was never checked. A build of the release set stops.
- A text whose **digest differs** has changed since its check: its source, a repair, or the loader. It is checked again before it ships.
- A text the list marks **out** does not ship: a build of the release set stops, and the publisher takes the package off the channel.
- A fault is **open** until a person decides. There are four decisions:
  - `repaired`: a repair is in place and the check no longer finds it.
  - `accepted`: it ships as it is, for good, with the fault on record.
  - `deferred`: it ships as it is for now. The decision is put off, and the fault's `note` says why and what it waits for. Without a note a deferred fault counts as open. Deferred faults stay in every listing, and the gate names them each time.
  - the text goes **out**.
- A test build goes on with open faults and names them. A release does not: `quran-ebook texts gate --set release_set.txt --release` stops on every open fault.

The tools write digests, dates and counts. They never write a fault's state or `out`: those lines are a person's.

## Commands

```zsh
# Would the release set pass? (offline, under a minute, changes nothing)
quran-ebook texts gate --set release_set.txt

# The list as a table
quran-ebook texts list

# Every known fault, one line each (open and deferred ones unless --state says otherwise)
quran-ebook texts faults --set release_set.txt
quran-ebook texts faults --state accepted --state repaired

# Every repair of an ayah, to read through: what was wrong, the words taken out, the words put in, how we know
quran-ebook texts repairs
quran-ebook texts repairs --day 2026-12-05 --full      # one day's repairs, each ayah whole before and after
quran-ebook texts repairs --notes                      # the repaired notes
quran-ebook texts repairs --day 2026-12-05 --json --set release_set.txt
                                                       # the same as one JSON document (see "Showing the repairs to a person")

# The public page of known issues (KNOWN_ISSUES.md), written from the list, the repairs and the mended notes
quran-ebook texts page
quran-ebook texts page --check                         # is the page on file the one the data gives?

# The rule for repairs, on made-up cases and on the repair file: every entry rests on a ground a program can check
python scripts/check_repair_rule.py
python scripts/check_repair_rule.py --list             # every entry with its ground and its standing

# Every repair read against the ayahs beside it (a second; run it after any change to the repair file)
python -I scripts/text_checks/translations/repairs_check.py
python -I scripts/text_checks/translations/repairs_check.py --proposed <a file of repairs not written yet>

# The translation checks: about 6 minutes. The work folder must be new and outside the repository.
python -I scripts/text_checks/translations/load_sets.py --work <work folder>
python -I scripts/text_checks/translations/run_checks.py --work <work folder> --out <results folder>
python -I scripts/text_checks/translations/calibrate.py --work <work folder> --out <results folder>

# The tafsir and commentary checks: about 4 minutes
python scripts/text_checks/tafsir/run_audit.py --out <results folder>
python scripts/text_checks/tafsir/calibrate.py --out <results folder>

# Write what was checked into the list
python scripts/text_checks/record.py --translations <results folder> --tafsir <results folder> \
    --packages output/test_components/dicts.json
```

A build applies the gate by itself: `quran-ebook build --set release_set.txt` stops a book whose text is unlisted, changed or out; a build of single books says it in a line and goes on (`--texts` chooses).

Both suites run offline: the data cache is set to "offline" and every network call in the process is refused. They read the books' texts through the builder's own loaders (repairs applied), the plugin's packages from the staged zips in `output/test_components/`, and second copies from the data cache where it has them. What is not there is left out, and the run says so.

## When a text changes or a new one comes

1. Run the suite for its kind. Read what the reliable checks flag (the tables below say which those are).
2. For every real fault, write a line into the text's entry in `data/texts.json`: where, what, how heavy it is for a reader (`"severity"`, below), whose (the source's, ours, not established), which check found it, and `"state": "open"`.
3. Run `record.py`. It records the new state. Where a count of a reliable check has risen, it refuses until someone has looked: `--reviewed`.
4. Decide each open fault before a release: repair it (`data/translation_patches.json`, `data/footnote_patches.json`, or the loader; the next section says how, step by step), accept it (`"state": "accepted"`), put it off with the reason (`"state": "deferred", "note": "..."`), or take the text out (`"out": {"since": ..., "why": ...}`). The day of a decision may be written as `"decided"`.
5. Write the page of known issues again (`quran-ebook texts page`) and commit it with the change. The page is what a reader is sent to, and it is written from the same data: a run on GitHub stops in its first job when the page on file is not the one the data gives.

A fault's line can also say what is known beyond this project: `"copies"` (which other copies of the work have the fault and which do not) and `"reported"` (where and when it was reported to the source). `quran-ebook texts faults` prints both.

**Severity.** Every fault is filed by what a reader meets, so that the list can be worked through from the top:

| `"severity"` | What it means | Examples |
|---|---|---|
| `wrong` | What stands at an ayah is not that ayah's text | the text of the next ayah; a missing "not"; a commentary under the wrong ayah |
| `missing` | Something that belongs there is not there | an ayah cut short; an empty entry; notes that do not reach the reader |
| `look` | The right text is there, damaged or cluttered | characters no font draws; a leftover label; page marks; a group's text under each of its ayahs |

`quran-ebook texts faults` lists the heaviest first and counts each kind; `--severity wrong` shows one kind. The filing is a reading, not a measurement: change a line when it is filed wrongly.

A fault found by reading a book is a sign that a check is missing: add the check for its kind, run it over every text, and keep it.

## How a fault is repaired

**The rule (2026-12-08): a repair rests on facts a program can check, never on a reading of the language.** `src/quran_ebook/repair_rule.py` holds it. Every entry of `data/translation_patches.json` names its ground and carries its evidence, and the loader refuses the file when an entry does not pass. The program checks two things: that no character of the new text is the repairer's own, and that the served text stands to the evidence in the way the entry's ground says.

| Ground | The facts the program checks | The evidence in the entry |
|---|---|---|
| `moved` | The new text is the source's own, taken from the ayahs it is served at: a text one ayah off, two ayahs served as one, an ayah's end served at the next ayah. Every such ayah has an entry of its own, and the entries take each served word exactly once: a text is not copied and not cut | `from` (the ayahs), `placed_by`: `second-copy` with a `witness` that has the text at the new ayah, or `names` (the names and numbers of the Arabic; only in the runs the rule lists, where no second copy has the texts in order) |
| `doubled` | Nothing is put in. The ayah is served as one text twice in a row; or it is served with the whole text of the ayah before or after it at its start or end | for a neighbour: `from`, and `from_texts` where that ayah has no entry |
| `second-copy` | The new text is a second public copy's ayah (or the served text with that copy's end put in), and the served text is the start of the witness's ayah, or another entry moves its whole served text away | `witness`: which copy, its public address, the day it was read, its text at this ayah |
| `announced` | The source's own note about this ayah of this text is on record, and the new text is its corrected ayah | `announcement` (the note in `data/source_watch.json`) and the corrected ayah as the `witness` |

**What a program cannot show** is which of two texts that differ is the right one. A served text that is the start of a second copy's ayah may be cut short, or the second copy may have words more: five ayahs of one text are on record as complete although a later revision continues each of them. So an entry's standing says how far the program's word goes:

- `proven`: the source itself or the text itself shows it, and nothing rests on a choice between two texts: a correction the source announced, a text served twice.
- `by-copy`: the facts are checked by program. That the second copy is the right one of the two is the premise of the kind, not a thing a program shows.
- `by-names`: the words are checked to be the source's own, each served word once, one ayah off the same way across a run the rule lists. That the run is off, and where it starts, is told by the names and numbers of the Arabic.
- `owner`: the facts of no kind hold; the owner has ruled to keep the entry, with their words and the day in it.
- `waits`: the facts of no kind hold; the entry was on file before the rule, and the owner has not ruled yet.

Which entries of a kind were written was chosen by reading: a kind's facts hold at more ayahs than are repaired. The kinds are the owner's to accept or to decline as kinds. The entries that stand as `owner` or `waits` are named in the rule's module with a pin of their two texts: no other entry can take such a standing, and a named one loses it when a text changes. The gate names the entries that wait, and a release stops on them.

**What is no repair.** Two copies that differ in a way no kind covers (a clause one has and the other lacks inside the ayah, a word written otherwise, a stretch one has more) do not say which of them is right. A find of that sort, and any find that rests on a reading, a person's or a model's, is not lost: it is an open fault of the text, with everything that was found and whose reading it is, and a point for a report to the source, who can check it against the print. A second reader does not turn a reading into a ground.

`python scripts/check_repair_rule.py` tries the rule on made-up cases (what it must let through and what it must refuse), holds the repair file to it, and compares what the file records with the sources on the machine; `--list` prints every entry with its ground and its standing.

**Two layers.** The first reads the repair file alone and trusts what it records; the loader runs it on every load. The second compares every recorded text (the pinned served text, the text of another ayah, the witness) with the sources on the machine, so that a wrong record cannot pass as proof; the gate runs both and stops on a difference. A witness that is not in the data cache cannot be compared: fetch it through the loader first. **The loader stops** when a pinned text is neither what the source serves nor the repaired text: the entries of a surah rest on each other, so a surah is never left half repaired. After a fetch in which a source changed a repaired ayah, look at the entry again.

**A rule is proven on what it must refuse.** Before a change to the rule lands: run it on the repairs that were taken out, each under every ground with the best evidence there is, and let a second reviewer try to break it. The first form of this rule passed every entry on file and would have let through 14 repairs that a reading had decided.

One way for every fault. Work through `quran-ebook texts faults --set release_set.txt` from the top: the heaviest kind first.

| # | Step | What it leaves behind |
|---|---|---|
| 1 | **Name the fault.** Its line in `data/texts.json` says where, what, how heavy, whose | the line, `"state": "open"` |
| 2 | **Look for what a program can check.** The source's own change notes (`quran-ebook sources watch`); the same source's text at the ayahs around it (is this ayah's text served one ayah off, twice, or at the next ayah); a copy of another origin (the publisher's own edition, another place's copy), compared over the whole text first, so that it is known what that copy is | which of the four grounds holds, and its evidence |
| 3 | **No ground: no repair.** The fault's line stays open and says what was found: what each copy has, what a reading suggests and whose reading it is ("by an AI model; no person has checked it"). It is a point for a report to the source (`quran-ebook sources report <place>`). The owner can still decide: accept, defer with a note, or the text out | the line, with `copies` and `found_by` |
| 4 | **Write the entry** with its ground and its evidence: `data/translation_patches.json` for an ayah's text (every source's texts pass through it: the key is `<id>:<surah>:<ayah>` for Quran.com, `qul:<id>:...`, `local:<edition>:...` for a text bundled here, `fawazahmed0:<edition>:...`, `quranenc:<edition>:...` for a text from the publishers' own site), `data/footnote_patches.json` for a note of Quran.com (a note of a text from the publishers' site has no way to be mended yet: its loader refuses an entry there), the loader only for a fault of a whole kind | the entry |
| 5 | **Hold it to the rule:** `python scripts/check_repair_rule.py` | its standing, or the reason it is refused |
| 6 | **Read the repair against its neighbours** (a program that reads the surah as served: `repairs_check.py --proposed <file>`). Two questions: does text the repair ADDS stand in the ayah before or after it already (it would then stand twice), and do words the repair CUTS stand anywhere else (if not, they would leave the book: such a cut is no repair) | the two lists, and what was read at each place on top |
| 7 | **Check and record.** The suite for the text's kind: the fault is gone and no count of a reliable check has risen. Then `record.py`, and the fault's line says `"state": "repaired"` | the new digest and counts in the list |
| 8 | **Know which books change.** `quran-ebook books expect --set release_set.txt --against test` names them from the record of what each book is made of, before anything is built; the build then checks it | the books of the next publish |

A reading still has its use: it casts the net. A reader, a person or a model, who is given both copies and the Arabic finds faults that no check finds. What a reading finds is written down as a fault and reported; what a program can then show about it decides whether it is repaired.

### Showing the repairs to a person

`quran-ebook texts repairs --json --set release_set.txt` (with `--day`, `--since`, `--text` or `--notes`) prints one JSON document, made for a program or an assistant that walks a person through the repairs. Per repair it holds: the text's key in the list, its language and name, the surah and ayah, the day, what was wrong, the stretches of words taken out and put in, the ayah whole before and after, how we know, the element that holds the ayah in a book (`ayah-<surah>-<ayah>`, in the usual count and in the Warsh count, where one ayah may hold the text of two), and the books of the set that print the text, each with its numbering and layout.

A walk through the repairs that a person can check by eye:

1. Group the repairs by text and by day. One table per text: the ayah, what was wrong in plain words, the words taken out, the words put in.
2. Name one book per text to open (a file name from `books`) and the ayah to go to. In a Warsh book go to the ayah the `warsh` entry names.
3. Say for each repair where its words come from (`how_we_know`): the source's own words moved, another copy's, or a later revision's as it stands.
4. A repair of the same day that changes two ayahs next to each other (an end moved back) is shown as one row.

Rules of thumb, each learned from a repair that went wrong first:

- **Copies that agree letter for letter are one copy.** Three places can serve the same faulty text. A witness counts only when its origin is another.
- **A repair moves or restores the source's own words.** It never writes new ones, and it never sets a mark of the repairer's own: a second copy's ayah is taken as that copy writes it, punctuation included. Where a whole newer revision of a text is the cure, that revision goes through the whole suite as a new text before it replaces the old one.
- **Nothing is said beyond what the check can see.** A comparison that reads short entries proves nothing about long ones; a count comes from the output, not from memory.
- **Know what the other copy is before it is a witness.** Count the ayahs that are the same in both copies, spaces and punctuation aside (marks count as letters: in Thai and the Indic scripts the vowels are marks, and a count of letters alone calls different ayahs the same). All of them: one copy, no witness. Nearly all: the same edition, a witness where the two differ. About half: another revision of the translation; its words are a later state of the text, and an entry that takes them says so.
- **Read the next ayah before an end is restored.** An ayah that stops early may have its end at the start of the next ayah of the same copy. Then the repair is a move of the source's own words; an end taken from another copy would stand twice.
- **A fault's line is a pointer, not a measure.** Read the place anew against the other copy before the repair is written: the line may name one ayah of a stretch, or half of the ayahs.
- **Before words are cut, ask where else they stand.** A stray piece after an ayah is often a damaged copy of another ayah's end, and it can hold words that the other ayah has lost. Words that stand nowhere else letter for letter are not cut by a repair: the piece is an open fault of both ayahs, and a point for the source.
- **A batch is sized by a count over the whole text.** Before a number of damaged ayahs is given to anyone, compare the copy with its witness over every ayah (where does one hold a stretch the other lacks, the longest first) and read the list down. A reader's estimate from a sample is not a count: one text was called "about 40 damaged ayahs" and had 105.
- **Ask first whether a better copy of the whole text exists.** A copy that is damaged in a hundred ayahs is not patched ayah by ayah when another typing or a later revision of the same translation is whole there. The better copy becomes the text (as a new text: the whole suite, its own entry in the list), by the owner's decision. Where the better copy differs from the old one, a program cannot say which is right: those places are open faults and points for the source, not repairs.
- **Read both copies against the original.** The better copy has faults of its own. A reader who gets both texts and the Arabic and is asked for the state of each finds them; a reader who is asked only what is wrong with the damaged copy does not.
- **A verdict from a short excerpt is a pointer.** A reader who sees a few letters around a difference can say which reading looks right; whether it IS right needs the whole ayah. At one ayah the copy had a clause twice ("let your daughters live", twice), the other copy had "let your sons live" as the first of the two, and the excerpt made that look like the right word. The second reader, with the whole ayah and the Arabic, stopped it.
- **A mark without its note is taken out, and counted.** A source may serve a translation's note marks without the notes (QUL's copies do). An empty note in a book is worse than none: the marks are taken out at loading, the count is written into the text's entry as a fault of the kind "missing", and it is decided like any other fault. A text from the publishers' own site comes with its notes, and its reader is strict instead: a mark without its note or a note without its mark stops the build (`src/quran_ebook/data/quranenc.py`).

## Where everything comes from

One overview of the places a build reads from, of what is held of each and of which day, joined from the files that hold the facts (`data/sources.json`, the list of texts, the snapshot's list, the two repair files, the font registry):

```
quran-ebook sources list                     the places, and what comes from each
quran-ebook sources texts [--set release_set.txt] [--source qul]
                                             every text: from where, our copy of which day, checked when,
                                             faults by severity, ayahs repaired, notes mended
quran-ebook sources holdings                 the Quran texts, tables, layouts, word data, fonts
quran-ebook sources report quran_com         the points of a report to one place: every fault that is the
                                             source's, heaviest first, with what is known of other copies
quran-ebook sources watch [--record]         a source's own change notes that are new, and those that wait
```

`report` prints points, not a letter: a report is written when it is sent, and each point is checked a second time before that. A fault that was repaired here stays a point until its line says `"reported"`: the source still serves the damaged text.

**The watch.** QUL lists its own corrections on a public page. `quran-ebook sources watch` reads it (no sign-in; nothing of ours is sent), names the notes that `data/source_watch.json` does not have yet, and lists the recorded notes that still wait for work. `--record` adds the new ones. Then say for each note what it is about (`"ours"`: a text, a package, a file of ours, or nothing) and what was done (`"done"`: a line that starts with `open` waits for work). For a note that names an ayah, compare that ayah at once; for one that renews a whole edition, fetch the copy anew and run the suite. Run the watch before a release and after any round on the sources: a source's own notes find what no check finds (a missing "not", a misspelled word).

Not in the overview yet: the sources of the data on words, roots and grammar that the knowledge base compiles.

## The translation checks

Thresholds are constants at the top of `translations/checks.py`.

| Check | What it looks for |
|---|---|
| T1 coverage | An ayah that is missing, empty, or has no letters |
| T2 repeats | The same text on ayahs whose Arabic differs (a refrain is skipped); an ayah's text, or a long sentence of it, inside its neighbour; a sentence twice in one ayah |
| T3 second copy | Where two copies of an edition differ in letters: is the text one ayah off, does one copy hold two ayahs, does one copy hold the other's text and much more |
| T3b stretch | No second copy needed. Over windows of 10 ayahs: do the edition's lengths follow the usual lengths of the ayah before or after better than those of the same ayah. Two or more overlapping windows make a stretch |
| T4 length | The length of an ayah against its Arabic and against the usual length, far outside the edition's own spread |
| T5 characters | The replacement character, control, private-use and unassigned characters, tags and entities shown as text, text decoded twice, escape codes, letters of a script foreign to the edition, note numbers left in the text, typo-like forms |
| T6 notes | A mark without a note, a note without a mark, damaged characters, a note that ends on a colon or comma, a note equal to the one before |
| T7 edges | A number or label at the start or end, a basmala glued to a first or last ayah, unbalanced brackets, an ayah that ends on a colon while its Arabic has the words that were said |
| T8 | The classes of difference between two copies |

The usual length of every ayah (for T3b and T4) is kept in `data/ayah_length_profile.json`, made from 202 editions, so the checks give the same answer on any machine. `run_checks.py --write-profile` makes it again where those editions are all there.

### How often a flag is real (first run, 2026-12-01; "real" means lost, extra, misplaced or damaged text)

| Check | Flagged | Read | Real |
|---|---|---|---|
| T3 shift or merge against a second copy | 21 | all | 21 |
| T3 one copy holds the other and more | 70 | all | 54 (16 are a revision that adds clarifications) |
| T3b stretches of two or more windows | 8 places | all | 7 |
| T3b single windows | 11 places | all | 0 |
| T5 damaged characters, markup, script | 142 | all | 121 |
| T6 a note ends on a colon or comma | 224 | 10 | 10 |
| T7 a number at the start | 223 | 10 | 10 |
| T2 whole text inside a neighbour | 51 | 10 | 10 |
| T2 same text, Arabic differs | about 100 | 15 | 5 |
| T4 far (outside three known patterns) | about 280 | 20 | 4 |
| T7 unbalanced brackets | about 620 | 10 | 6 |
| T7 ends on a colon | 87 | 16 | 7 |

In short: T1, T3, T3b (stretches), T5 (damaged characters and markup) and T6 are right nearly every time they fire, and `record.py` asks for a look when one of them rises. T2, T4 and T7 find real faults too, but mostly flag an edition's style: they need reading.

`calibrate.py` proves that the checks find the faults already on record (the same ones as before each release), and plants 42 faults of every kind in a clean text: all must fire.

## The tafsir and commentary checks

All rules are in `tafsir/checks.py`, the same for every work.

| Check | What it looks for |
|---|---|
| F1 coverage and spans | Ayahs and whole surahs without an entry; spans that are reversed, overlap, or name ayahs that show another entry |
| F2 fragment | An entry under a tenth of the work's usual length, beside one at least ten times longer |
| F3 cut | An end with a lead-in; an end without the script's full stop; an English end inside an Arabic quote; a start with a small letter |
| F4 repeats | One text on several entries; an entry that holds most of another; a surah's first entry that repeats the surah before |
| F5 two copies | Where each ayah's entry starts in each copy; a fragment in one copy where the other has a commentary; volume per surah |
| F6 characters | The replacement character, control, private-use and unassigned characters, tags or entities shown as text, text decoded twice; paragraphs glued together |
| F7 self-reference | The ayah numbers a work gives itself must lie inside the entry's span (only for works that number themselves) |
| F8 labels | A leftover number label; an entry that is only a pointer or a placeholder; print page marks; a translation line that runs on into the commentary |

### How often a flag is real (first run, 2026-12-01)

| Check | Read | Real | What the false flags are |
|---|---|---|---|
| F6 characters | 20 | 20 | |
| F8 pointers, labels, page marks | 26 | 26 | |
| F8 a translation line that runs on | 33 | 25 | 8 not settled |
| F7, a work with numbered lines | 7 | 6 | a hadith that quotes ayahs |
| F7, a work with leading labels | 12 | 12 | |
| F4 an entry holds another | 16 | 15 | a split by design |
| F5 against a second copy | 48 | 17 | one copy groups what the other splits |
| F3 cut, a work with long entries | 59 | 34 | an entry that ends with a quoted ayah |
| F3 cut, other works | 20 | 1 | the work's own sentence across ayahs |
| F2 fragment | 31 | 5 | short ayahs, short explanations |

A copy of al-Mukhtasar from its publisher's own channel can serve as a second copy: name its folder in `QURAN_QURANENC_DIR` (one file per surah as that channel's API answers, `english_mokhtasar_<n>.json` and `arabic_mokhtasar_<n>.json`). Without it that comparison is left out, and the run says so.

## What no check here can find

- **Meaning.** A text on the right ayah with wrong or weak wording passes every check unless its length is far off.
- **A fault every copy has.** Three of the five misplaced stretches of the first run stand in every copy that could be compared: a comparison of copies sees nothing there. T3b found the long ones by length alone; a short one (eight ayahs) showed only through a leftover label. A test by names (a name the translation gives one ayah while the Arabic has it in the next) would find short ones too: not built.
- **A loss with the right label and a usual length**, where there is no second copy.
- **Not looked at:** quotation marks across ayahs, spelling and grammar, word-by-word meanings, the wording of a note.

So a text also gets a reading: a fixed sample, beside a second copy or the Arabic, by a person. The checks say where to look first.
