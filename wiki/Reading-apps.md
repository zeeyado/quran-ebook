# Reading apps

The books use embedded Arabic fonts and EPUB 3 features such as popup notes. Reading apps differ a lot in how well they handle these.

| App | How the books do |
|:--|:--|
| **KOReader** (Android, Kobo, Kindle, PocketBook, desktop) | Best. Everything works. See [KOReader settings](KOReader-settings.md). |
| Apple Books (iPhone, iPad, Mac) | Works. The lines of a note in its popup stand close together. |
| Calibre's viewer (Windows, Mac, Linux) | Works. |
| Readest | Works in its engine on a desktop. Not yet tried on a phone. |
| Kobo's own reader | Struggles with Arabic. Install KOReader (no jailbreak needed). |
| Kindle's own reader | Does not show Arabic EPUBs correctly. KOReader needs a [jailbreak](https://kindlemodding.org/jailbreaking/). |
| Android apps such as Moon+ Reader, ReadEra, Librera | Formatting errors. Use KOReader where you can. |

## What was checked

- **KOReader**, its current stable release and a newer build: every book opens, no ayah number or sign is cut off from its word, and the contents page fits.
- **The two browser engines** that most desktop and phone reading apps are built on (Chromium, as in Calibre's viewer, and WebKit, as in Apple Books): every page opens without error, the fonts load, the text runs right to left, no link is broken, and no ayah number stands alone on a line.
- Every kind of text has **the same size** in KOReader, Calibre's viewer, Readest's engine and Apple's.

## Known small things

- On a phone, a very long word meaning in a word-by-word book can run past the edge of the screen. This is seen in two places.
- The version line on the title page has a slightly different size in each app.
- In KOReader's note popup, a translation in Arabic, Urdu, Persian, Bengali or Hindi is drawn in a fallback font, and two Arabic signs of blessing show as empty boxes. The [plugin](https://github.com/zeeyado/quran.koplugin) mends this.

## Fonts for the translation

The Quran fonts are inside each book. The translation uses the font of your reading app. For a script other than Latin (Urdu, Bengali, Hindi and so on) the device needs a font for it. KOReader comes with Noto fonts for most scripts.

Found something that looks wrong in your app? [Open an issue](https://github.com/zeeyado/quran-ebook/issues) and name the app, the device and the book.
