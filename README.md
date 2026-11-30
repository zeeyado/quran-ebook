<div align="center">

<h3>الحمد لله رب العالمين، والصلاة والسلام على سيدنا محمد خاتم النبيين وإمام المرسلين</h3>

# Quran Ebook

</div>

> **Preview.** This branch shows the coming version of the project. Its books are **test builds**: they are replaced often, and they are not a release. The stable release is [v0.10.0](../../releases/latest), described on the [main branch](../../tree/main). To report what you find here, [open an issue](../../issues).

<p align="center">
  <a href="screenshots/kahf-ar-no-margin-page.png"><img src="screenshots/kahf-ar-no-margin-page.png" width="250" alt="Arabic flowing text"></a>
  <a href="screenshots/kahf-ar-en.png"><img src="screenshots/kahf-ar-en.png" width="250" alt="Arabic with English under each ayah"></a>
  <a href="screenshots/ibrahim-wbw.png"><img src="screenshots/ibrahim-wbw.png" width="250" alt="Word by word"></a>
</p>

Free Quran EPUBs with correct Arabic: the Arabic text alone, and with 50 translations in 42 languages. There are three Arabic texts (Hafs in the Uthmani script, Hafs in the IndoPak script, and Warsh) and several layouts: 263 books in all. Every book is built by the code in this repo.

## Get a book

- [Arabic, one ayah per paragraph](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_ayah_ar.epub)
- [Arabic, flowing text](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_flow_ar.epub)
- [Arabic with English under each ayah (Sahih International)](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_ayah-inline_ar-en-sahih.epub)
- [Arabic, flowing text, with the English in a popup (Sahih International)](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_flow-popup_ar-en-sahih.epub)
- [Word by word, English](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_word-inline_ar-en-sahih.epub)
- [English under each ayah, with Tafsir Ibn Kathir (abridged) in a popup (beta)](../../releases/download/test-build/quran_hafs-uthmani_kfgqpc_ayah-inline_ar-en-sahih_tafsir-ibnkathir.epub)
- [IndoPak script, Arabic (beta)](../../releases/download/test-build/quran_hafs-indopak_nastaleeq_ayah_ar.epub)
- [IndoPak script, word by word, English (beta)](../../releases/download/test-build/quran_hafs-indopak_nastaleeq_word-inline_ar-en-sahih.epub)
- [Warsh, Arabic (beta)](../../releases/download/test-build/quran_warsh-uthmani_kfgqpc_ayah_ar.epub)

**All 263 books, by language and layout: [BOOKS.md](BOOKS.md).** Which one is for you: [Choosing a book](wiki/Choosing-a-book.md).

**In KOReader** you can browse and download the books on the device. Add this address to its OPDS catalogs (Search, then OPDS catalog):

```
https://zeeyado.github.io/quran-ebook/test/opds/root.xml
```

## Read it

The books are made for **[KOReader](https://koreader.rocks/)** (Android, Kobo, Kindle, PocketBook, desktop), where everything works. They also open in Apple Books, Calibre's viewer and Readest. The stock readers of Kobo and Kindle do not show them correctly. More: [Reading apps](wiki/Reading-apps.md).

KOReader needs a few settings for a Quran book: the book's own style and fonts, notes in a popup, page turns from right to left.

- **With the plugin** (next section) this is done for you when you first open a book.
- **Without it**, set them once by hand: [KOReader settings](wiki/KOReader-settings.md).

## The KOReader plugin

**[quran.koplugin](https://github.com/zeeyado/quran.koplugin)** turns KOReader into a Quran reader for these books. It is in testing and lives in its own repo. In short:

- It sets up each Quran book when you first open it.
- For any ayah it shows the translation, a tafsir, the grammar of each word, and related ayahs.
- It shows the surah and the juz in a bar, and goes to any surah and ayah.
- It downloads the books, the dictionaries and its data on the device.

How to install it: [the plugin's README](https://github.com/zeeyado/quran.koplugin#readme).

## Word dictionary

A dictionary for KOReader. Long-press any word of the Quran text to see its meaning in English, how it is read, its grammar, its lemma and its root. It answers every word of every book here.

Download [`quran_qpc_en_test.zip`](../../releases/download/test-build/quran_qpc_en_test.zip) and unzip it into KOReader's `data/dict/` folder. The plugin can install it for you. More: [Word dictionary](wiki/Word-dictionary.md).

## Coming from v0.10.0

The file names are new, and they are permanent from now on. To keep your place and your notes when you replace a book: [Updating](wiki/Updating.md).

## Build Your Own EPUBs

```bash
pip install -e ".[dev]"
quran-ebook build configs/bilingual/en_sahih.yaml
```

Each file in [`configs/`](configs/) describes one book. There are 679 of them; the 263 that are published are listed in [`release_set.txt`](release_set.txt). Build any other one yourself, or ask for it in an issue. More: [Building](wiki/Building.md).

## Credits

This project stands on the work of others: the King Fahd Glorious Quran Printing Complex, the Quran Foundation (Quran.com), QUL by Tarteel, the translators and many more. Every source and every font is named in [Credits](wiki/Credits.md), and each book names its own in its metadata.

If something here is yours and you want it credited differently, corrected or removed, [open an issue](../../issues). It will be done at once.

## License

The code is under GPL-3.0. The Quran text, the translations, the tafsir and the fonts belong to their owners.
