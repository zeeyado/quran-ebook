<!-- v1.0.0 --> <!-- DRAFT: take the word DRAFT out of this line when tagging. The release workflow refuses notes that still carry it. -->

## New file names: read this first

Every book has a new, permanent file name. The name now says what the book is: riwayah and script, font, layout, translation. The old names are gone. `renamed-files.csv` (below) lists the old and the new name of every book.

To keep your highlights and your place in KOReader when you replace a book:

1. In KOReader's file browser, long-press the old book, choose **Rename**, and give it the new name. KOReader moves your data with it. Then copy the new file over it.
2. Or on a computer: rename both `old.epub` and its folder `old.sdr` to the new name, then replace the EPUB.

If you delete the old book and add the new one without one of these, the highlights and the reading position of that book are lost.

## New

- **IndoPak script (Nastaleeq).** The Arabic text alone, with a translation under each ayah in 42 languages, and word by word with English glosses. Page numbers follow a 15-line subcontinent mushaf (610 pages). Beta. (#15)
- **Warsh with translations.** A translation under each ayah in 42 languages. Where Warsh joins or splits ayahs, the translation follows. Beta.
- **Arabic with one ayah per paragraph**, in all three scripts. (#16)
- **Al-Mukhtasar** in Arabic as a second text under each ayah. (#5)
- **An OPDS catalog**: browse and download the books inside KOReader. Every page of it can be narrowed by language, layout and script. (#10)
- **The word dictionary answers all three scripts.** A long-press on a word in an IndoPak or a Warsh book now finds it too. Its entries are new: the meaning, the reading, the grammar, the lemma and the root on a few lines. Every lemma, root and grammar term an entry shows has an entry of its own, so a lookup inside the popup finds it. The dictionary is one of the files of this release (see below); the README says how to install it.
- **The Arabic-only Warsh book has the framed surah header** of the other books: the surah's number, its name and its count of ayahs between two lines, where it had the bare name. A bookmark at the start of a surah still leads to it.
- **The page of the thirty parts shows each part's name** beside its number: the first words of the part, taken from the book's own text (for example تلك الرسل for part 3). In a Warsh book these are the words by which the Maghreb knows the hizb that starts the part. The IndoPak books now divide the parts as IndoPak mushafs do; seven parts start at another ayah there than in the Madinah mushaf (parts 4, 7, 11, 14, 20, 21 and 23).
- **A Warsh book lists the sixty ahzab** after the thirty parts, each with its opening words, as the Maghreb names them. Its surah list, and the line برواية ورش عن نافع on its cover and its title page, are set in the Warsh font.
- **The contents list of a reading app** has an entry for the surah list, and in a Warsh book one for the ahzab, so each opens directly.
- **Each book carries its own version**, on its title page. After v1.0.0 a new release changes only the books whose content changed: every other book keeps its file and its version.
- **Every book can be built again, byte for byte,** from this repository: the data it is made of is pinned, and nothing of the build machine goes into a book.
- **262 books** in this release. Every other combination of script, layout and translation builds with one command: see "Build Your Own EPUBs" in the README.

## Fixed

- The Turkish, Hausa and Russian books showed `&quot;` where quotation marks belong.
- **Text on the wrong ayah.** In three translations a run of ayahs held the translation of a neighbouring ayah, as their source serves them: Polish (Bielawski) 17:32 to 17:81, Albanian (Ahmeti) 17:47 to 17:75 and Hausa (Gumi) 27:48 to 27:55. Each text stands at its own ayah again.
- **Ayahs that arrived damaged from the source.** Amharic (Sadiq and Sani): 35 ayahs are repaired, most of them had lost their end. German (Bubenheim and Elyas) 26:63 and English (Hilali and Khan) 27:1 were cut off; French (Hamidullah) 42:3 and 42:4 carried a repeated sentence. One word each: Indonesian (Ministry) 2:135 lacked "tidak" (not), German (Bubenheim and Elyas) 25:26 and English (Sahih International) 3:32 had a wrong word.
- **Ukrainian** (Yaqubovic): the text had lost the last character of 5,653 of its 6,236 ayahs, most often a punctuation mark, in 105 the last letter of a word. It comes from another copy of the same translation now, which has them.
- **Thai** (King Fahad Quran Complex): the books carry another digital copy of the same translation, as its source serves it. A comparison by program: in 113 ayahs the former copy lacks ten letters or more that the new one has, in 27 it is the other way round. Nobody who reads Thai has checked either copy; what is known about the new one is in the list of known issues (below).
- **How a text is repaired.** An ayah is changed on facts a program can check, for example a second public copy of the same translation that has the ayah whole. A fault that only a reader of the language can judge is listed, not changed. The list of known issues (below) has every changed ayah with what the change rests on, and every known fault that is not fixed.
- Arabic tafsir text was laid out left to right, so each full stop sat at the wrong end of its line.
- One note in the Maududi translation was cut short, and two were broken across lines.
- The Tamil, Hindi and Turkish word-by-word books carry the English meaning for every word that the source has no meaning for in that language (Tamil 15,971, Hindi 6,907, Turkish 6,890 of 77,429 words). Those words looked like the rest. They now stand in italics, and the book's description says how many there are.
- **The Quran text follows the King Fahd Complex's newest files.** Hafs (its data version 2.0): the word "kalla" was drawn stretched in 33 places and is not any more. Warsh (its data version 2.1, with the publisher's newer font): 75 ayahs are corrected, mostly pause signs and small marks, with a hizb sign at 15:22. The places of prostration stay the eleven of the printed Warsh mushaf. The word dictionary of this release answers the new spellings and the old ones.
- Every book now names its own sources in its metadata: where its Quran text, its translation and its fonts come from. Until now each book named one source, which was wrong for the Warsh books and for a few translations.

## Beta: Warsh and IndoPak need your eyes

We read the Hafs text in the Uthmani script and cannot proofread these two ourselves. If you read them, please open an issue when you see wrong or missing marks, an ayah marker in the wrong place or at the start of a line, cramped or loose lines, or clipped letters. They leave beta when readers say they are right.
