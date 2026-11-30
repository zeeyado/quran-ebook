# Choosing a book

Every book is one EPUB file. Two things decide which one you want: the **layout** (how the page looks) and the **Arabic text** (which riwayah, in which script). The table of all books is [BOOKS.md](../BOOKS.md).

## The layouts

The names are the ones used in [BOOKS.md](../BOOKS.md) and in the OPDS catalog.

- **Ayah-by-ayah with translation.** The Arabic, with the translation under each ayah. Good for study.
- **Continuous + tap-translation.** The page shows Arabic only, flowing like a page of a mushaf. A tap on an ayah's number opens its translation in a popup.
- **Word-by-word.** Each Arabic word with its meaning under it, and the full translation after each ayah.
- **Ayah-by-ayah (Arabic only)** and **Continuous flow.** The Arabic text and nothing else: one ayah per paragraph, or flowing.
- **With a tafsir.** One book has Al-Mukhtasar in Arabic under each ayah. One has the abridged Tafsir Ibn Kathir in English in the popups, beside the Sahih International translation.

**Word meanings.** Eight languages have their own word meanings: Bengali, English, Hindi, Indonesian, Persian, Tamil, Turkish and Urdu. A word-by-word book in another language uses the English ones. In the Tamil, Hindi, Turkish and Persian lists some words have no meaning in that language. The source gives the English meaning there, and the book sets it in italics.

**Held back for now.** The books with Al-Mukhtasar in English are not published at the moment: in six places the source puts an explanation under the wrong ayah.

<details><summary>Screenshots</summary>

<p align="center">
  <a href="../screenshots/kahf-ar-no-margin-page.png"><img src="../screenshots/kahf-ar-no-margin-page.png" width="250" alt="Arabic, full page"></a>
  <a href="../screenshots/muminun-ar-mid-surah.png"><img src="../screenshots/muminun-ar-mid-surah.png" width="250" alt="Arabic, middle of a surah"></a>
  <a href="../screenshots/kahf-ar-en.png"><img src="../screenshots/kahf-ar-en.png" width="250" alt="Arabic with English"></a>
  <a href="../screenshots/arrad-pop-up-trans-eng-sahih.png"><img src="../screenshots/arrad-pop-up-trans-eng-sahih.png" width="250" alt="Translation in a popup"></a>
  <a href="../screenshots/fatiha-wbw.png"><img src="../screenshots/fatiha-wbw.png" width="250" alt="Word by word, English"></a>
  <a href="../screenshots/chinese-biling.png"><img src="../screenshots/chinese-biling.png" width="250" alt="Chinese"></a>
  <a href="../screenshots/french-biling.png"><img src="../screenshots/french-biling.png" width="250" alt="French"></a>
  <a href="../screenshots/turkish-biling.png"><img src="../screenshots/turkish-biling.png" width="250" alt="Turkish"></a>
  <a href="../screenshots/bangla-biling.png"><img src="../screenshots/bangla-biling.png" width="250" alt="Bengali"></a>
</p>
</details>

## The three Arabic texts

| Text | Riwayah | Script and source | Pages | Status |
|:--|:--|:--|:--|:--|
| Hafs · Uthmani | Hafs 'an 'Asim | Uthmani script. Text and font of the King Fahd Glorious Quran Printing Complex | The Madinah mushaf, 604 pages | stable |
| Hafs · IndoPak | Hafs 'an 'Asim | IndoPak spelling in a Nastaleeq font | The 15-line IndoPak mushaf, 610 pages | beta |
| Warsh · Uthmani | Warsh 'an Nafi' | Uthmani script. The King Fahd Complex's Warsh text and Warsh font | The Complex's printed Warsh mushaf, 604 pages | beta |

A text and its font belong together. A Warsh text drawn with a Hafs font shows broken marks, and the other way round. Each book carries the font made for its text.

**Ayah numbers** follow each riwayah. The Hafs books count 6,236 ayahs, and the basmala is ayah 1 of Al-Fatihah. The Warsh books count 6,214 ayahs, and the basmala has no number.

**Translations in a Warsh book.** Every translation is written for the Hafs count. In a Warsh book each translation is matched to the Warsh ayah it belongs to. Where one Warsh ayah holds what Hafs counts as two or more ayahs, their translations stand together, each marked with its Hafs number, like this: (H 4).

**The thirty parts.** Each book's contents page lists the thirty parts (juz) by number and name. A name is the first words of the part, taken from the book's own text. The parts follow each tradition: the Madinah division in the Hafs Uthmani books, the IndoPak division in the IndoPak books (seven parts start at another ayah there), and the publisher's own division in the Warsh books.

**Beta** means the book is complete and waits for readers who know that script. The maintainer reads the Hafs Uthmani text and cannot proof the other two. If you read an IndoPak or a Warsh book, please [report](https://github.com/zeeyado/quran-ebook/issues) what you see: a wrong or missing mark, an ayah number in the wrong place, lines that are too tight or too loose, marks that overlap. "It looks right on my device" helps as much.

## How to read a file name

```
quran_hafs-uthmani_kfgqpc_ayah-inline_ar-en-sahih.epub
      |            |      |           |
      |            |      |           languages and edition: Arabic with Sahih International
      |            |      layout: one ayah per paragraph, the translation under it
      |            font
      riwayah and script
```

A file name never changes once a book is published. To update a book, replace the file.
