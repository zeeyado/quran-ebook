# Word dictionary

A StarDict dictionary for KOReader. Long-press any word of the Quran text to see:

- its meaning in English, for that place in the text;
- how it is read (transliteration);
- its grammar: part of speech, case or mood, gender, number, person, verb form;
- its lemma and its root;
- the other words of the Quran from the same root, with their counts.

From an entry you can go on by taps. Each lemma is a link to the lemma's own entry: its meanings, what kind of word it is, and every form in which the Quran writes it. Each of those forms is a link to that word's entry. A root or a grammar term opens an entry of its own on a long-press.

It answers every word of every book, in all three Arabic texts. Words that are alike in every respect share an entry. The lemmas, the roots and the grammar terms have entries of their own.

## Install

**With the plugin:** [quran.koplugin](https://github.com/zeeyado/quran.koplugin) installs it from its "Library & assets" screen.

**By hand:** download [`quran_qpc_en_test.zip`](https://github.com/zeeyado/quran-ebook/releases/download/test-build/quran_qpc_en_test.zip) and unzip it into KOReader's `data/dict/` folder. Restart KOReader.

| Platform | Path |
|----------|------|
| Android | `/sdcard/koreader/data/dict/` |
| Kobo | `/mnt/onboard/.adds/koreader/data/dict/` |
| Kindle | `/mnt/us/koreader/data/dict/` |
| Desktop (Linux) | `~/.config/koreader/data/dict/` |
| Desktop (macOS) | `~/Library/Application Support/koreader/data/dict/` |

```
koreader
└── data
    └── dict
        └── quran_qpc_en
            ├── quran_qpc_en.dict.dz
            ├── quran_qpc_en.idx
            └── quran_qpc_en.ifo
```

Without the plugin, KOReader shows every entry of the word you pressed, and you page through them (1/5, 2/5 and so on). With the plugin, you get the one entry for the place you are reading.

<details><summary>Screenshot</summary>

<p align="center">
  <a href="../screenshots/kahf-ar-dictionary-kitab.png"><img src="../screenshots/kahf-ar-dictionary-kitab.png" width="300" alt="Dictionary popup"></a>
</p>
</details>

## Known limits of the data

- The transliteration comes from the Quran.com API. It leaves out the hamza and sometimes a doubled letter.
- The word meanings are those of the Quran.com word-by-word data. In about 50 surahs they give the meaning of a phrase, not of the single word.
- The lemma follows the Quranic Arabic Corpus and QuranMorph where they agree. Where the Extended Quranic Treebank differs, the entry shows it as a second reading. If you see a wrong lemma, please [report it](https://github.com/zeeyado/quran-ebook/issues).
- The meanings and the grammar follow the Hafs reading. A word that Warsh reads differently opens the entry of the Hafs word in its place.
- An entry says how often a word occurs. Where: a lemma's entry names the surah and ayah of a form that occurs only once, such as "(87:6)". A dictionary cannot open a place in the book; the plugin lists the places and jumps to them.
