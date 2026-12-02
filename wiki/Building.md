# Building

Every book is built by the code in this repo, from pinned data. You can build one book, the published set, or every combination.

## One book

```bash
pip install -e ".[dev]"
quran-ebook build configs/bilingual/en_sahih.yaml
```

The book lands in `output/`. Each YAML file in [`configs/`](../configs/) describes one book: its Arabic text, its layout, its translation.

## Many books

```bash
quran-ebook build --set release_set.txt    # the published set (262 books)
quran-ebook build --all configs/           # every config (679 books)
quran-ebook validate                       # run the built books through epubcheck
```

There are many more combinations of translation, layout and Arabic text than are published. The published ones are listed in [`release_set.txt`](../release_set.txt). Build any other one yourself, or ask for it in an [issue](https://github.com/zeeyado/quran-ebook/issues).

## Where the data comes from

The first build fetches the Quran text, the translations and the word data from their sources and keeps them in `.cache/`. Later builds reuse them.

- `quran-ebook build --cached ...` never asks and never fetches again.
- `quran-ebook build --fresh ...` fetches again what is older than 30 days.
- `quran-ebook build --offline ...` builds from a pinned snapshot only and stops when something is missing. The published books are built this way, so the same input always gives the same file, byte for byte.

## The word dictionary

```bash
python tools/build_dictionary.py --instance --eqtb PATH/Quranic.csv
```

The file is the main table of the Extended Quranic Treebank (linked under [Credits](Credits.md)). The build also needs a morphology data file that is made outside this repo. Without it the tool says so and falls back to the treebank's own lemmas.

## Contributing

Pull requests and requests for a book are welcome.
