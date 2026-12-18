# Known issues in the texts

This page is written by a command (`quran-ebook texts page`) from the data files of this repository. Do not edit it by hand: change the data, then write the page again.

It lists what is known to be wrong in the translations and commentaries that the published books carry, how heavy each issue is, and what was done about it.

## How an issue is handled

- **A book prints a text as its source serves it.** Most of what is listed here is the source's own (a publisher's digital text, or a site's copy of it), and many places serve the same copy.
- **An ayah is changed here on facts a program can check,** without anybody reading the language. There are four kinds: the source's own words stand at the wrong ayah and are moved to theirs; a text is served twice; a second public copy of the same translation has the ayah whole, and the source's text is the start of it; the source has announced the correction. In each kind a program checks that nothing in the changed ayah is written here: every stretch of it is the source's own text or the second copy's. A reading, a person's or a model's, is no ground for a change.
- **A program cannot show which of two texts that differ is the right one.** So every change is counted on this page with what it rests on: shown by program (the source itself or the text itself shows it), a second copy, the names and numbers of the Arabic (for two runs of ayahs whose texts are one ayah off), or the maintainer's word.
- **A few changes fit none of the four kinds and are kept on the maintainer's word.** They were made before this rule. Each mends a fault that a count shows (a passage of a translator's note inside an ayah, a stray piece of another ayah after an ayah's end, one ayah's text served at another), but which of two copies is right there is not a thing a program shows. No new change of this sort is made: such a find is listed here as open.
- **Everything else stays as the source has it, is listed here, and is a point for a report to the source,** who can check it against the print.
- **A text with a fault too heavy to print is held back** until it is mended.

If you read one of these languages and can check a place against a printed edition, please open an issue: that is the help this page asks for.

## In short

The 262 published books carry 51 texts. 80 issues are known in 36 of them: 22 fixed here, 57 open, 1 put off with a note, 0 accepted as they are.

Of the 58 that are not fixed: 6 are wrong text at an ayah, 11 are something missing, 41 are text that is right but damaged or cluttered.

Ayahs changed here, in these texts: 140 (5 shown by program, 67 resting on a second copy, 56 resting on the names and numbers of the Arabic, 12 kept on the maintainer's word). Notes mended here: 960.

## By text

### Albanian: Sherif Ahmeti

In 5 books; 29 ayahs changed here (29 resting on a second copy).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 13 places | '0' stands for ')' (as in '(mrekulli0'). | damaged or cluttered | open | Found by the kept check T5. |
| 17:47-17:75 | Each of 17:47 to 17:73 holds the translation of the next ayah; 17:74 and 17:75 hold the same sentence; the translation of 17:47 is missing. The same in Quran.com, QUL and Tanzil; a copy of another origin has all of them at their ayahs. | wrong text at an ayah | fixed here | Found by the kept check T3b. 17:48 to 17:74 are the source's own texts, moved to their ayah. 17:47 is not in this source: its words are those of a second copy of the same translation (of another origin), and since 2026-12-08 they stand as that copy writes them, character for character (the apostrophe as an acute accent, speech opened with a plain mark, no closing mark and no full stop at the end: until then the entry had set those in this text's usual form, marks of the repairer's own). 17:75 had two words doubled; the source's second copy of the sentence (it stood at 17:74) is used. QUL's copy still has the fault (T3 counts 28). |

### Amharic: Sadiq and Sani

In 5 books; 35 ayahs changed here (33 resting on a second copy, 2 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 4:71 | A Latin letter inside an Amharic word. | damaged or cluttered | open | Found by the kept check T5. |
| 24:11 | The ayah is cut so that it says the opposite of the Arabic: it ends 'it is an evil thing for you' where the Arabic says 'do not think it evil for you; rather it is good for you', and four clauses are missing. | wrong text at an ayah | fixed here | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. QUL's copy (87) and QuranEnc (amharic_sadiq 1.1.2) have the whole ayah. The ayah as the publisher's later revision has it (the word at the cut is worded anew there). |
| 32 ayahs (4:25, 6:91, 22:13, 24:23, 24:53, 24:54, 25:2, 26:27, 27:18, 28:19, 28:48, 30:43, 31:14, 32:26, 33:5, 33:25, 34:31, 35:9, 35:25, 35:45, 38:22, 38:23, 39:32, 39:71, 40:50, 41:50, 42:45, 45:15, 46:17, 57:8, 59:21, 59:24) | The ayah loses its end (26:27 is only the bracketed word for 'Pharaoh'; 22:13 lacks its second exclamation; 33:5 stops inside a bracket). At 6:91 and 42:45 the end is not lost: it stands at the start of the next ayah (6:92, 42:46). Counted anew on 2026-12-05: the line said 21 ayahs. In five more ayahs (7:51, 17:91, 17:92, 29:68, 53:20) the books' text is complete and the later copies only add a gloss in brackets or closing marks: no damage. | something is missing | fixed here | Found by the kept check T3, T4. QUL's copy (87) and QuranEnc (amharic_sadiq 1.1.2) hold the whole text of every one and agree letter for letter (one copy: a later revision). The ends they add are typed in another hand (another full stop, plain quotation marks), and a second reader found slips in some of them (24:54, 35:45 and nine more). 29 ayahs: the ayah as the publisher's later revision has it (its start is the books' text, letter for letter; the end is the later revision's own typing, taken as it stands: the owner's choice of 2026-12-06; where a second reader marked a slip in it, the entry names it). 33:5: the later revision's ayah whole since 2026-12-08 (the owner's word; until then the books' own words were kept and only the later revision's end added, on a reader's opinion: that revision words the clause before the cut anew). 6:91 and 42:45: the end moved back from the start of the next ayah of the books' own copy (6:92, 42:46). |

### Arabic: Al-Mukhtasar

In 1 book.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 21 passages (2:3-4, 3:3-4, 4:66-68, 37:167-170 ...) | A passage that covers several ayahs is printed again under each ayah it covers, each time with a one-ayah label. | damaged or cluttered | open | Found by F4. |

### Chinese: Ma Jian

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 9:36, 11:92, 12:96 | Garbled characters. | damaged or cluttered | open | Found by the kept check T5. |

### Dutch: Sofian S. Siregar

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 28:53 | After its own text the ayah carries a sentence that stands, in slightly other words, at 28:60 ('En welke dingen jullie ook gegeven werden: ...'). | wrong text at an ayah | open | Found by the kept check T4. Tanzil's copy (nl.siregar) and QUL's (144) hold the same: no copy without the fault was found. Repaired by a cut from 2026-12-05 to 2026-12-08 and then taken out again. The sentence stands at 28:60 in other words, not letter for letter: that it does not belong here is a reading, and a reading is no ground for a repair (the rule of 2026-12-08). The book prints the ayah as the source serves it. A point for a report to the source. |
| 28:57, 28:61 | Misspelled words: 'waaheen' for 'waarheen', 'aait wie' for 'aan wie'. | damaged or cluttered | open | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. Tanzil's copy (nl.siregar) and QUL's (144) have the same. |
| 44:37 | Arabic vowel marks inside a Dutch word. | damaged or cluttered | open | Found by the kept check T5. |

### English: Al-Hilali & Khan

In 3 books; 1 ayah changed here (1 resting on a second copy); 4 notes mended here.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 27:1 | The ayah stopped after the note on its opening letters. | something is missing | fixed here | Found by the fault record of 2026-11. |
| notes at 1:6, 2:3, 2:219, 17:1 | The note was cut off. | something is missing | fixed here | Found by the fault record of 2026-11. |

### English: Muhammad Asad (The Message of the Quran)

In 3 books; 3 ayahs changed here (2 resting on a second copy, 1 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 26 words (2:255, 6:6, 6:7, 6:8, 6:20, 6:46, 6:65, 7:73, 7:75, 21:36, 21:69, 21:91, 25:32, 26:34, 27:30, 28:88, 30:12, 30:28, 31:12, 38:59, 40:13, 43:49, 46:15, 47:7) | A word differs from the bundled annotated text only in its capital letter ('We' and 'we', 'Salih' and 'salih', 'Pharaoh' and 'pharaoh', 'His Wonders' and 'His wonders'). Which copy is right was not read for each. | damaged or cluttered | open | Found by a comparison of the two copies (2026-12-05). |
| 18:12 | A passage of one of the translator's notes stood in the middle of the ayah. | wrong text at an ayah | fixed here | Found by the fault record of 2026-11. |
| 7:1 | Reads 'Alif. Lam. Mim.' without 'Sad'. | wrong text at an ayah | fixed here | Found by the kept check T3 (a second copy). |
| 40:11 | Lacks its second sentence ('But now that we have acknowledged our sins...'). | something is missing | fixed here | Found by the kept check T3 (a second copy). |

### English: Muhammad Asad (The Message of the Quran, Annotated)

In 3 books; 4 ayahs changed here (4 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 26 words (2:255, 6:6, 6:7, 6:8, 6:20, 6:46, 6:65, 7:73, 7:75, 21:36, 21:69, 21:91, 25:32, 26:34, 27:30, 28:88, 30:12, 30:28, 31:12, 38:59, 40:13, 43:49, 46:15, 47:7) | A word differs from QUL's copy (919) only in its capital letter ('We' and 'we', 'Salih' and 'salih', 'Pharaoh' and 'pharaoh', 'His Wonders' and 'His wonders'). Which copy is right was not read for each. | damaged or cluttered | open | Found by a comparison of the two copies (2026-12-05). |
| 26:110, 26:169, 27:32, 36:13, 46:9, 52:17, 52:22 | After the ayah's text stands a reference in brackets ('(26:110)', '(26:70)', '(26:33)', '(34:14)', '(45:10)', '(51:18)', '(51:23)') that a second copy of the same translation does not have. The same at 36:1 ('(26:2)'), where a repair takes it out. | damaged or cluttered | open | Found by a count over the whole text by program (2026-12-08): 8 of 6,236 ayahs end with such a reference. QUL's copy of the same translation without notes (919) has all eight ayahs without the reference. A fault of a kind: whether it comes from the edition's digital text or from the way this repository took the text out of it is not established. One of the eight is repaired, seven are not: they are to be decided as one. |
| 39:38 | A passage of a note stands inside the ayah ('...or in saints allegedly endowed with semi-divine powers.'). | wrong text at an ayah | fixed here | Found by the kept check T3 (a second copy). |
| 36:1 | After the ayah and its note mark stood a reference in brackets, '(26:2)'. | damaged or cluttered | fixed here | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. |
| 41:1, 46:1 | The second letter's name read 'Min' for 'Mim'. | damaged or cluttered | fixed here | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. |

### English: Sahih International

In 6 books; 1 ayah changed here (1 shown by program).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| the note at 17:1 | An editor's working remark inside the note ('After Seeing add ftnt:'). | damaged or cluttered | open | Found by a reading (no check reads a note's wording). |
| 3:32 | "But if you turn away" where the edition says "But if they turn away". | wrong text at an ayah | fixed here | Found by the public change log of QUL (a correction there on 2026-08-18), then a third copy of another origin. Quran.com (the books' source): has it. QUL: corrected on 2026-08-18. The edition eng-ummmuhammad of the fawazahmed0 collection: "they". |

### English: Sayyid Abul Ala Maududi (Tafhim ul-Quran)

In 3 books; 956 notes mended here.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 84 notes | The note ends on a colon or a comma ('This can have two meanings:' at 99:6). | something is missing | open | Found by the kept check T6. |
| 30 ayahs | The source has the replacement character where a dash belongs; the loader writes a long dash there, which is a guess. | damaged or cluttered | open | Found by the kept check T5. |
| 8 pairs of notes | Two notes in a row have the same text. | damaged or cluttered | open | Found by the kept check T6. |
| surah 9 | Every ayah starts with a label '[9:N]' (129 ayahs). | damaged or cluttered | open | Found by the kept check T7. |

### Filipino: Dar Al-Salam Center

In 5 books; 1 ayah changed here (1 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 25:20 | Holds a variant of 25:19; its own text is missing (QUL's copy has it). | wrong text at an ayah | fixed here | Found by the kept check T3. The publisher's own site (QuranEnc, tagalog_rwwad 1.1.4) and QUL's copy (211) have the ayah's own text; both are a later revision of the translation than the copy the books use (3,556 of 6,236 ayahs are the same letters). |

### French: Muhammad Hamidullah

In 6 books; 2 ayahs changed here (2 shown by program).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 42:3, 42:4 | The sentence of 42:3 stood there twice, and again at the end of 42:4. | wrong text at an ayah | fixed here | Found by the fault record of 2026-11. Quran.com (the books' source): has it. QUL: 42:3 corrected on 2026-09-24, to the text of our repair. |

### Fulfulde: Rowad Translation Center

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 85:17 | Names Musa where the Arabic names the soldiers. | wrong text at an ayah | put off, with a note | Found by the kept check T3 (a second copy). The publisher's own site (QuranEnc, fulani_rwwad 1.0.3) and QUL's copy (800) have the same sentence: no copy without the fault is known, so there is no text to repair it from. The fault is in the publisher's own text: no copy without it is known, and a repair writes no new words. It waits for a report to the publisher (the Rowwad Translation Center, whose text the publishers' site serves). |
| 2:279 | Ends in damaged letters ('MakkoJJJɓJ'). | damaged or cluttered | open | Found by the kept check T3 (a second copy). |

### German: Frank Bubenheim and Dr. Nadeem Elyas

In 6 books; 2 ayahs changed here (1 shown by program, 1 resting on a second copy).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 26:1; 38:14 | The basmala is glued to 26:1; a bracket inside a word at 38:14. | damaged or cluttered | open | Found by the kept check T7, T5. |
| 2:136, 2:140, 12:6, 21:72, 2:133, 6:86, 15:32 | A small L for a capital I ('lshaq', 'lsma'il', 'lblis'). | damaged or cluttered | open | Found by the kept check T5. |
| 26:63 | The ayah stopped after its first sentence. | something is missing | fixed here | Found by the fault record of 2026-11. |
| 25:26 | A misspelled word: "Allerbanner" where the edition means "Allerbarmer" (the All-Merciful). | damaged or cluttered | fixed here | Found by the public change log of QUL (a correction there on 2026-09-24), then the edition's own spelling at 57 other places. Quran.com (the books' source): has it. QUL: corrected on 2026-09-24. |

### Hausa: Abubakar Mahmoud Gumi

In 5 books; 8 ayahs changed here (6 resting on the names and numbers of the Arabic, 2 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 59:23 | A character that Unicode has not assigned. | damaged or cluttered | open | Found by the kept check T5. |
| 27:48-27:55 | 27:48 holds the translations of 27:48 and 27:49; each of 27:49 to 27:54 holds the next ayah's; 27:55 is only the label '49.'. The same in Tanzil's copy and on the publisher's own site, which has another sentence at 27:55. | wrong text at an ayah | fixed here | Found by the kept check T1, then a reading. The source's one text for 27:48 and 27:49 is cut where the second ayah starts ('Suka ce:'); 27:50 to 27:55 are the source's own texts, moved to their ayah; the label '49.' is gone. Proof by content: nine, swear, their houses, Lut, men stand at their ayah now. Every other copy still has the fault (T3 counts 8). |

### Hindi: Maulana Azizul Haque al-Umari

In 7 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 94 notes | The note ends on a reference that lost its number. | something is missing | open | Found by the kept check T6. |
| 6:162, 26:68, 26:104, 39:30, 37:178, 56:18 | A Latin letter where the Hindi full stop belongs; letters of another script. | damaged or cluttered | open | Found by the kept check T5. |

### Indonesian: Indonesian Islamic Affairs Ministry

In 7 books; 1 ayah changed here (1 shown by program).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 104 note marks | A note mark leads to no note text in the source; some notes end with the start of the next. | something is missing | open | Found by the kept check T6. |
| 2:135 | The word "tidak" (not) was missing: the sentence said that Ibrahim was among those who associate partners with God. | wrong text at an ayah | fixed here | Found by the public change log of QUL (a correction there on 2026-06-23), then the Arabic and the edition's own wording of the same clause at 3:67, 3:95, 6:161, 16:120 and 16:123. Quran.com (the books' source): has it. QUL: corrected on 2026-06-23. |

### Italian: Hamza Roberto Piccardo

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| the last ayah of 109 surahs; 21:68 | The last ayah of a surah carries the surah's notes as running text after its translation (2:286 has 72,260 letters and 232 note marks). | wrong text at an ayah | open | Found by the kept check T4, T2. |

### Japanese: Saeed Sato

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 37:67 to 37:73, 42:48 and 42:49, 7:155, 43:24 | 37:67 to 37:73 each hold the next ayah's text (the text of 37:67 itself is missing; 37:73 and 37:74 hold the same text). 42:48 stops halfway and 42:49 holds its second half in place of its own text. 7:155 stops in the middle of a sentence. 43:24 lacks its second sentence. Read against the publisher's copy on 2026-12-05: the earlier line named only 37:73 in surah 37. | wrong text at an ayah | open | Found by the kept check T3, T2. The publisher's own site (QuranEnc, japanese_saeedsato 1.0.13) has all of them in order and whole; QUL's copy (218) has 42:48 and 42:49 right and the shift in surah 37. The books' copy is an earlier revision (2,745 of 6,236 ayahs are the same letters as QUL's). |
| 3,486 ayahs | Note numbers stand in the text (4,909 of them) and the source has no notes for them. | damaged or cluttered | open | Found by the kept check T5. |

### Kazakh: Khalifa Altay

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 39:62 | May lack its first clause. | something is missing | open | Found by the kept check T4. |
| 22 words | Latin letters inside Cyrillic words. | damaged or cluttered | open | Found by the kept check T5. |

### Korean: Hamed Choi

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 16:59, 30:55, 32:25, 33:7, 49:10 | Escape codes as plain text ('\xCD'). | damaged or cluttered | open | Found by the kept check T5. |

### Kurdish: Muhammad Saleh Bamoki

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 3:189, 6:33, 23:42 | An empty pair of ayah brackets. | damaged or cluttered | open | Found by the kept check T5. |

### Malay: Abdullah Muhammad Basmeih

In 7 books; 2 ayahs changed here (1 resting on a second copy, 1 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 3:183 | Lacks words of the Arabic ('which you spoke of: why then did you kill them'): it reads '... dan dengan (korban) yang kamu membunuh mereka'. | something is missing | open | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. QUL's copy (784) and Tanzil's (ms.basmeih) lack the same words, and the publishers' site has no Malay edition. A damaged copy of this ayah's end stood after 3:180 until that ayah's repair of 2026-12-05 (it is kept in the repair's entry): it reads 'yang katakan, maka membunuh mereka' and '(dalam apa yang kamu dakwakan itu)?', so it has 'katakan, maka' and 'apa', which this ayah lacks, and lacks words itself. No copy with the whole sentence is known. |
| 3:180 | After the ayah's end stood a damaged piece of the end of 3:183. | wrong text at an ayah | fixed here | Found by a second reading of a repair by an AI model (2026-12-05); no person has checked it. |
| 27:30 | Stops at the opening quotation mark of Sulaiman's letter. | something is missing | fixed here | Found by the kept check T3 (a second copy). |

### Persian: Hussein Taji Kal Dari

In 7 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 39:47 | A character from a private range. | damaged or cluttered | open | Found by the kept check T5. |

### Polish: Józef Bielawski

In 5 books; 50 ayahs changed here (50 resting on the names and numbers of the Arabic).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 3:140, 7:156, 18:94, 56:60, 69:41 | Characters decoded twice (shown as pairs of wrong letters). | damaged or cluttered | open | Found by the kept check T5. |
| 6:136, 6:138, 6:145, 7:135, 7:148, 20:131 | A stray 'Â' with a soft hyphen inside the text. | damaged or cluttered | open | Found by the kept check T5. |
| 17:32-17:81 | Each of 17:32 to 17:80 holds the translation of the next ayah, and 17:81 holds that of 17:32. The same in every copy looked at (Quran.com, QUL, Tanzil). | wrong text at an ayah | fixed here | Found by the kept check T3b. Every text is the source's own, moved to the ayah it translates; no text is new and none is lost. Proof by content: 14 names and words that can stand at one ayah only (Dawud, Thamud, Iblis, the orphan, iron ...) stood one ayah off and stand at their ayah now. The other copies still have the fault, which the check T3 now counts against QUL's (50). |

### Portuguese: Helmi Nasr

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 2,556 notes | The source serves the notes, but the text has no note marks: no book shows any of them. | something is missing | open | Found by the kept check T6. |

### Russian: Elmir Kuliev

In 6 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 3 words | Latin letters inside Cyrillic words. | damaged or cluttered | open | Found by the kept check T5. |

### Spanish: Sheikh Isa Garcia

In 6 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 40:85 | The note stops inside a word: '... cuando se desencadene el castigo de Di'. | something is missing | open | Found by the kept check T6. QUL's file of 2025-05-27 has the same cut, and QUL's public copy serves the mark without the note; Quran.com's older revision has the note whole: '... el castigo de Dios.' |
| 2:223, 10:19, 36:19 | A stray digit 1 stands before the note mark: 'quieran1', 'nación1', 'ustedes1'. | damaged or cluttered | open | Found by the kept check T5. QUL's copy has the same three; Quran.com's older revision has it in 10:19 alone. |
| 40:75, 68:42 | A bracket missing or one too many: 40:75 begins 'Los ángeles dirán:]' with no '['; 68:42 reads '[divina], manifestándose la gravedad de la situación]', one ']' too many. | damaged or cluttered | open | Found by the kept check T7. QUL's copy the same; Quran.com's older revision has both right. |
| 69 places in the notes of 66 ayahs (2:62, 2:140, 2:146 ...) | A lone letter r follows the Prophet's name: 'el Profeta r', 'Mujámmad r', 'el Mensajero de Dios r' (most likely the blessing sign of a symbol font that the copy lost; not read against the print). | damaged or cluttered | open | Found by a count over the whole text by program (2026-12-18). Quran.com's older revision the same (82 places in the notes of 78 ayahs). |
| 96:17 | The note of 96:16 stands again on 96:17 (on the front part of the brain; 96:16 speaks of the forehead, 96:17 does not). | damaged or cluttered | open | Found by the kept check T6. Quran.com's older revision and QUL's file of 2025-05-27 have the note on 96:17 alone (QUL's public copy: a mark on 96:17 alone). |

### Tajik: Khawaja Mirof & Khawaja Mir

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 9:28 | Stops after 'мушрикон'; its note is only a reference. | something is missing | open | Found by the kept check T3. |
| 48:3, 16:72 | A letter of another script inside a word ('ёрm'). | damaged or cluttered | open | Found by the kept check T5. |

### Tamil: Abdul Hameed Baqavi

In 6 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 34:33 | A Latin letter glued to a Tamil word. | damaged or cluttered | open | Found by the kept check T5. |
| 66 ayahs | A label 'N.' at the start of ayahs that the source groups. | damaged or cluttered | open | Found by the kept check T7. |

### Thai: King Fahad Quran Complex

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 26 ayahs (2:152, 2:168, 3:80, 4:102, 4:144, 6:66, 8:7, 8:42, 8:61, 8:66, 8:73, 10:46, 20:66, 24:39, 24:56, 31:27, 34:25, 34:51, 34:52, 50:6, 54:22, 56:65, 71:12, 71:21, 71:28, 94:8) | A word that changes the sense, or a word missing or misplaced: 'two thousand' for 'a thousand' (8:66), 'near' for 'far' (34:52), 'you people' for 'Lord' (71:28), 'they' for 'you' or 'he' and the like. | wrong text at an ayah | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy (Quran.com 51, the same translation in another typing) reads otherwise at each place; which typing is right there was judged by that reading alone. No third copy is known. Repairs made from the former copy on 2026-12-06 were taken out again on 2026-12-07: the text is printed as the source serves it, and the places are points for a report to the source. |
| 28:70, 47:19 | A part of the ayah is missing: 28:70 says 'praise in the next world' where the Arabic has 'in the first and the last'; 47:19 has 'and for the believing women' without 'the believing men'. | something is missing | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy has the same two gaps (both typings go back to one document). No copy with the words is known. |
| 2:102, 10:104 | A clause is missing in each: 'and does not benefit them' (2:102), 'those whom you worship' (10:104). | something is missing | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy (Quran.com 51, the same translation in another typing) reads otherwise at each place; which typing is right there was judged by that reading alone. No third copy is known. Repairs made from the former copy on 2026-12-06 were taken out again on 2026-12-07: the text is printed as the source serves it, and the places are points for a report to the source. |
| 2:49 | A clause stands twice: 'and let your daughters live and let your daughters live'. | damaged or cluttered | open | Found by a second reading of a repair by an AI model (2026-12-06); no person has checked it. The books' former copy has 'let your sons live' as the first of the two, which contradicts the Arabic (the sons were killed): no copy with the clause once is known. A repair that took the former copy's word was stopped by its second reader. |
| 6:122, 21:7, 23:67, 36:20 | Read as possibly damaged, not certain: 6:122 'ออกมามันเลย' seems to lack 'จาก' (from); 21:7 'มนุษย์เพศ' may have lost 'ชาย' (male); 23:67 says 'they' where the Arabic verb says 'you' (the former copy has 'you' in the second clause only); 36:20 has no word for 'he said' before the speech. | damaged or cluttered | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy words 6:122 otherwise, holds another ayah's text at 21:7 and is cut at 36:20. |
| 89 ayahs (2:34, 2:126, 2:158, 2:165, 2:174, 2:176, 2:177, 2:178, 2:182, 2:187, 2:196, 2:211, 2:213, 3:6, 3:9, 3:13, 3:34, 3:41, 3:42, 3:44, 3:50, 3:52, 3:53, 3:59, 3:73, 3:79, 3:81, 3:87, 3:152, 4:116, 4:120, 4:157, 4:171, 5:6, 5:12, 5:39, 5:48, 5:56, 6:4, 6:6, 6:34, 6:54, 6:91, 6:99, 6:100, 6:143, 8:11, 8:20, 8:29, 8:32, 8:56, 9:20, 9:37, 9:51, 9:118, 9:121, 10:1, 10:5, 12:5, 12:100, 14:22, 19:4, 23:46, 25:25, 25:44, 27:10, 34:19, 34:38, 38:70, 40:26, 40:31, 42:10, 49:3, 50:27, 53:23, 53:28, 53:36, 55:31, 56:47, 57:25, 58:13, 59:1, 60:1, 62:1, 64:1, 66:11, 71:3, 71:25, 107:7) | Small slips of typing, 103 places: a missing, doubled or wrong letter or tone mark (some make another word: 5:6 'in order that' for 'when', 8:20 'bury' for 'listen', 9:51 'but' for 'upon'). | damaged or cluttered | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy (Quran.com 51, the same translation in another typing) has the right text at each place. |
| 9:99, 41:43 | Words stand twice: a sentence at 9:99 (the first time with other words at its end), three words at 41:43. | damaged or cluttered | open | Found by a reading of both typings against the Arabic by an AI model (2026-12-06); no person has checked it. The books' former copy (Quran.com 51, the same translation in another typing) reads otherwise at each place; which typing is right there was judged by that reading alone. No third copy is known. Repairs made from the former copy on 2026-12-06 were taken out again on 2026-12-07: the text is printed as the source serves it, and the places are points for a report to the source. |

### Turkish: Diyanet İşleri

In 7 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 1,413 ayahs in 570 runs | The source gives a group of ayahs one joint text (up to 12 in a row, 26:124-135); a book shows the whole text under each ayah of the group. | damaged or cluttered | open | Found by the kept check T2. |

### Ukrainian: Dr. Mikhailo Yaqubovic

In 5 books; 1 ayah changed here (1 kept on the maintainer's word).

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 472 ayahs | The translation's 472 notes do not reach the reader. QUL's API serves the note marks and not the notes, and QUL's page offers this text only without notes (read on 2026-12-06). The marks are taken out of the text. | something is missing | open | Found by the loader's count. Quran.com's copy has neither the marks nor the notes. No place that serves the notes is known. |
| 5 words | Latin letters inside Cyrillic words ('Іcі'). | damaged or cluttered | open | Found by the kept check T5. Quran.com's copy has the same letters (the fault line of that copy, since 2026-12-01). |
| 89:29 | Holds the text of 89:30 too. | wrong text at an ayah | fixed here | Found by the kept check T3. Quran.com's copy (217) has the same doubled text. |

### Urdu: Fatah Muhammad Jalandhari

In 7 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 11:108 | The ayah stands twice: first a run of it that ends with the last sentence of 11:107 ('your Lord does what He wills'), then the ayah whole with its own end ('a gift that is never cut off'). | wrong text at an ayah | open | Found by the kept check T2. Tanzil's copy (ur.jalandhry) and QUL's (234) hold the same doubled text: no copy without the fault was found. Repaired by a cut from 2026-12-05 to 2026-12-08 and then taken out again. The first run is typed otherwise than the second (a comma, another spelling of one word), so the words that were cut stand nowhere else letter for letter: that they are a double is a reading, and a reading is no ground for a repair (the rule of 2026-12-08). The book prints the ayah as the source serves it. A point for a report to the source. |

### Urdu: Sayyid Abul Ala Maududi (Tafheem-ul-Quran)

In 4 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 14 notes | Characters from a private range, which no ordinary font draws (17 of them). | damaged or cluttered | open | Found by the kept check T6. |

### Uyghur: Muhammad Saleh

In 5 books.

| Where | What | How heavy | State | How it was found, other copies, notes |
|---|---|---|---|---|
| 189 runs; 431 ayahs | A group of ayahs has one joint text, shown under each ayah; 431 ayahs carry the source's group labels in the text ('[160ـ161]'). | damaged or cluttered | open | Found by the kept check T2, T7. |

## Held back

Texts that no published book carries at the moment, because of a fault too heavy to print:

- English: Al-Mukhtasar
- English: Tafsir Ibn Kathir (abridged)

