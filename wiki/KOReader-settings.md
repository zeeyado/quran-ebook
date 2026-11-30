# KOReader settings

A Quran book needs a few KOReader settings to read well: the book's own style and fonts, notes in a popup, page turns from right to left.

**With the plugin, most of this is done for you.** When you first open a Quran book, [quran.koplugin](https://github.com/zeeyado/quran.koplugin) switches on the book's style and fonts, sets the font weight the Quran fonts need, gives the page turns the right direction, makes room in the margins, and lets a tap on a note open a popup. It tells you once what it did, and it never changes a setting you made yourself.

**Without the plugin**, set these by hand. Some settings are kept per book; a long-press on a setting makes it the default for new books.

## Wrong font or broken layout? Embedded Style and Embedded Fonts

These books carry their own style and fonts, and KOReader uses them by default. If you have made "off" your default (some readers do, to read every book in their own font), a newly opened Quran book shows a fallback font and a broken layout. Books you opened earlier keep their own saved setting. To fix a book:

1. Open the book.
2. Bottom menu → last tab (gear icon) → set **Embedded Style** to on, then **Embedded Fonts** to on.

## Important: note popups

The books with a translation behind each ayah number, and the books with notes, are made for popups. In a fresh KOReader a tap on a number jumps to the notes page instead. To get popups:

1. Open a book.
2. Switch off notes on the page: Top menu → Document icon → Style tweaks → In-page footnotes → uncheck "In-page EPUB footnotes" (long-press and choose "Don't use on all books").
3. Switch on popups: Top menu → Gear icon → Taps and gestures → Links → check "Show footnotes in popup".
4. Popup font size: in the same Links menu → Footnote popup settings → Footnote popup font size → set the relative size to -2.
5. Tip: check "Allow larger area around links". An ayah number is then easier to tap.

## Page turns from right to left

KOReader does not take the page direction from the book. Without this, a swipe goes the wrong way:

1. Open a book.
2. Top menu → Gear icon → Taps and gestures → Page turns → check **Invert page turn taps and swipes**.
3. For a device with page-turn buttons: Top menu → Gear icon → Navigation → Physical buttons → check **Invert page turn buttons**. This one is for the whole device, not per book.

## Mushaf page numbers

The books carry the page numbers of the printed mushaf (see [Choosing a book](Choosing-a-book.md#the-three-arabic-texts)):

1. Top menu → Bookmark icon → Settings → Stable page numbers.
2. Check "Use stable page numbers": the status bar and the contents list then count mushaf pages.
3. Check "Show stable page numbers in margin": the margin then shows where each mushaf page begins.
4. Set the same under "Default settings for new books" if you want it for every book.

## Hide the notes at the end of the book

Without this, the pages of notes (and of translations, in a tap-translation book) are part of the page flow at the end of the book:

1. Open a book that has such pages.
2. Top menu → Bookmark icon → Settings → **Hide non-linear fragments**. Long-press it to make it the default.

## Font weight

The Quran fonts have one weight. If your default font weight is not 0, a new Quran book is drawn thinner or thicker than the font is: Bottom menu → Contrast icon → Font weight → 0.

## Status bar and margins

- Top menu → Gear icon → Status bar → check **Overlap status bar**. The bar then lies over the page and takes no room from it.
- Margins: Bottom menu → Crop icon. With small margins the page fills the screen. If you show mushaf page numbers in the margin, the side margins need to be wide enough for them.

## Font size, word spacing, line heights

- Size: Bottom menu → Letter icon.
- Fewer gaps in justified text: Bottom menu → Letter icon → Word spacing → Small.
- The books set a steady line height so that the Arabic marks have the same room on every line. To set your own: Top menu → Document icon → Style tweaks → Text → Line heights → check "Ignore publisher line heights".
