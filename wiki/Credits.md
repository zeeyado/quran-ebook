# Credits

This project stands on the work of others. These are its sources. Each book also names its own sources and fonts in its metadata.

## Quran text

- **Hafs, Uthmani script:** the Hafs text of the King Fahd Glorious Quran Printing Complex ([KFGQPC](https://qurancomplex.gov.sa/)), its data version 2.0, from the [Quran.com API](https://quran.com/) of the Quran Foundation. Page numbers of the Madinah mushaf.
- **Hafs, IndoPak script:** the [Quran.com API](https://quran.com/). Page numbers of the 15-line IndoPak mushaf: [QUL](https://qul.tarteel.ai/), the Quranic Universal Library by Tarteel.
- **Warsh:** the digital text of the King Fahd Glorious Quran Printing Complex, its Warsh data version 2.1. The file is in this repo unchanged ([`data/warshData_v2-1.json`](../data/warshData_v2-1.json)).

## Translations and tafsir

- Most translations: the [Quran.com API](https://quran.com/). Each book carries its translator's name on its cover and in its metadata, and [BOOKS.md](../BOOKS.md) lists them all.
- Muhammad Asad's translation, the Thai translation (King Fahd Complex), the Ukrainian translation (Dr. Mikhailo Yaqubovic), Al-Mukhtasar (Tafsir Center for Quranic Studies) and the abridged Tafsir Ibn Kathir: [QUL](https://qul.tarteel.ai/).
- The Spanish translation of Isa Garcia, with its notes: [QuranEnc](https://quranenc.com/), the Encyclopedia of the Noble Quran, the publishers' own site.
- The Clear Quran (Dr. Mustafa Khattab) and the Fulfulde translation: [fawazahmed0/quran-api](https://github.com/fawazahmed0/quran-api).
- The annotated editions of The Clear Quran and of Muhammad Asad's The Message of the Quran: taken from the published editions.
- Word-by-word meanings: the [Quran.com API](https://quran.com/).
- Surah names: the [Quran.com API](https://quran.com/), and [QuranEnc](https://quranenc.com/) for languages it does not have.

## Fonts

- **KFGQPC Uthmanic Script Hafs** and **KFGQPC Warsh Uthmanic Script**: King Fahd Glorious Quran Printing Complex. Both unchanged.
- **AlQuran IndoPak** by QuranWBW (Ayman Siddiqui, based on the Al Qalam Quran Majeed fonts), from [QUL](https://qul.tarteel.ai/). The books carry a changed copy: the rules that place the pause signs were changed so that every reading app draws a sign beside its own word. The letters are untouched. The tool that makes the copy is in this repo ([`tools/mend_indopak_font.py`](../tools/mend_indopak_font.py)).
- [Scheherazade New](https://software.sil.org/scheherazade/): SIL Global, SIL Open Font License 1.1. Used for signs, numbers and the contents pages.
- Quran Common (the basmala) and Surah Name V4 (the surah headers): [QUL](https://qul.tarteel.ai/), King Fahd Complex.
- me_quran: Meor Ridzuan, free for non-commercial use. Used for two small labels in the surah headers.

## Word dictionary

- Word meanings and transliteration: the [Quran.com API](https://quran.com/).
- Grammar and syntax: the [Extended Quranic Treebank](https://data.mendeley.com/datasets/rk96pn66m4/1) (EQTB), CC BY 4.0.
- Lemmas: the [Quranic Arabic Corpus](https://corpus.quran.com/) and QuranMorph (Birzeit University).

The old dictionaries (see [The old plugin and its dictionaries](Old-plugin-and-dictionaries.md)) add: tafsir texts and surah overviews from the Quran.com API, and i'rab from the Quranic Arabic Corpus.

## Projects that showed the way

- [rockneverdies55/quran-epub](https://github.com/rockneverdies55/quran-epub): showed that people want open Quran ebooks.
- [bilalsaci/compare-quran-scripts-and-fonts](https://github.com/bilalsaci/compare-quran-scripts-and-fonts): found which text goes with which font, and why other pairings break.
- [mohd-akram/mushaf](https://github.com/mohd-akram/mushaf): a clean EPUB 3 structure to learn from.
- [mostafa-khaled775/quran-epub-builder](https://github.com/mostafa-khaled775/quran-epub-builder): how to handle several riwayat.

## Corrections and removal

This is a free, non-commercial project. If something here is yours and you want it credited differently, corrected or removed, [open an issue](https://github.com/zeeyado/quran-ebook/issues). It will be done at once.

## License

The code is under GPL-3.0. The Quran text, the translations, the tafsir and the fonts belong to their owners and are credited above.
