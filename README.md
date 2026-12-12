# anaf

Word alignments between Bible translations and the Hebrew and Greek texts they translate, for 1,808 languages, and the
code that makes them. Everything is published as open data on Hugging Face under
[`bcv-commons`](https://huggingface.co/bcv-commons).

*anaf* (עָנָף) is Hebrew for "branch". Until December 2026 this repository was called `lexeme-aligner`; old links
redirect. The Python package (`lexeme_aligner`), the command (`lexeme-aligner`) and the dataset names have not changed.

## What we aim for

**Reliable word links for every language, each marked with how sure it is.** The case we build for is a language with a New
Testament and no alignment made by people. Languages that have one (English, Spanish, Arabic, Hindi, Bengali, Swahili, Ganda and
others) are where an idea is measured first; the gain that counts is what then reaches the other languages.

- **Structure and links in a loop.** What a language does (how its words divide into parts, which small words go with a verb,
  which word kinds belong together) is learned from the links, and then corrects and extends the links. Every rule is planned
  with its bar before it is counted, counted once, and judged by a project other than the one that built it.
- **A rule adopted for a language is used for every text of that language**, on every source it was aligned against (Greek,
  Hebrew, any later source). Where it was not measured, each change it makes is marked as carried. A rule that removes links keeps
  every removed link in a side channel, so nothing is lost without a trace. A rule is not carried to another language without a
  measurement there.
- **Confidence on every link, not pass or fail.** Every measured signal (how many runs agree, how many methods agree, a word-kind
  mismatch, a trust score) is published beside the link, so a user can choose how strict to be.
- **The language analysis is moving to its own project**, [lashon](https://github.com/bcv-commons/lashon): one versioned
  description ("kit") per language, open also to texts other than the Bible. anaf keeps the alignments and applies the kits.
  The source side (Hebrew and Greek analysis) is [geza](https://github.com/bcv-commons/geza).

## Use the data

You need no installation and no clone: the datasets are plain files.

### Which words render this verse: `part-alignments`

For every edition (2,386 texts in 1,808 languages), verse by verse: each **part** of each Greek or Hebrew word (stem,
ending, prefix) linked to the words of the translation. Every edition's entry carries a plain-language `description` of what it
is: which text, which books, linked to which source, by whole words or by word parts. For Swahili, Ganda, Ndebele and Zinza the
New Testament is also linked to a Hebrew translation of it (Salkinson-Ginsburg), part to part.
[**bcv-commons/part-alignments**](https://huggingface.co/datasets/bcv-commons/part-alignments), CC BY 4.0.

Part of one verse, as the dataset's own reader prints it:

```
$ python read_verse.py . fra fra_lsg "MRK 1:1" "Commencement de l’Évangile de Jésus-Christ, Fils de Dieu."
    0  410010010011     stem           Ἀρχ          -> Commencement
    3  410010010031     stem           εὐαγγελί     -> Évangile
    4  410010010032     ending         ου           -> Évangile de
    8  410010010061     stem           Υἱ           -> Fils
    9  410010010062     ending         οῦ           -> de
```

The dataset ships `read_verse.py`, a fold library that gives the same links by whole words (`fold.py`,
`fold.mjs`) and the tokenizer the word positions refer to. The format, the verse-numbering rule and the trust signals are
in its card: [publish/part-alignments/README.md](publish/part-alignments/README.md). The trust signals sit in `-meta` beside
the links: `conf` and `method` (how the link was found), `runs` (how many of three runs made it), and per language `kind`, `vcx`,
`low`, `trust` and `removed`; the card says what each means and in which languages it is used. The translation texts are not in the
dataset: each edition's manifest entry points to its source and licence.

### How a language renders a word: `lexeme-alignments`

For every language, all editions pooled: each target word form found for each Hebrew or Greek **lexeme** (dictionary
word, e.g. `grc:26` ἀγάπη), with counts, the method that found it and the edition it was found in.
[**bcv-commons/lexeme-alignments**](https://huggingface.co/datasets/bcv-commons/lexeme-alignments), CC0 1.0.

```python
import pandas as pd
df = pd.read_parquet("hf://datasets/bcv-commons/lexeme-alignments/iso=fra/data.parquet")
df[df.lexeme == "grc:26"]        # ἀγάπη: every French rendering found, with counts
```

Schema, the Strong's number bridge and worked examples: [publish/lexeme-alignments/README.md](publish/lexeme-alignments/README.md).

### All datasets

Each has a card in `publish/<name>/README.md` (the same text as on Hugging Face) and a `manifest.json` that lists what
is in it. The manifests are the current record; counts here are of 2026-12-11.

| Dataset | What it holds | Licence |
|---|---|---|
| [part-alignments](https://huggingface.co/datasets/bcv-commons/part-alignments), with [-meta](https://huggingface.co/datasets/bcv-commons/part-alignments-meta) and [-extra](https://huggingface.co/datasets/bcv-commons/part-alignments-extra) | per verse, source word parts linked to target words; method and trust per link in `-meta`, the residual layer in `-extra` | CC BY 4.0 |
| [lexeme-alignments](https://huggingface.co/datasets/bcv-commons/lexeme-alignments) | per language, the renderings of each lexeme | CC0 |
| [senses-attested](https://huggingface.co/datasets/bcv-commons/senses-attested) | the renderings of each Hebrew lexeme per sense of the UBS Dictionary of Biblical Hebrew (536 languages) | CC BY-SA 4.0 |
| [aligned-mwe](https://huggingface.co/datasets/bcv-commons/aligned-mwe) | lexemes rendered by a phrase of several words | CC0 |
| [full-alignments-manual](https://huggingface.co/datasets/bcv-commons/full-alignments-manual), [-manual-sa](https://huggingface.co/datasets/bcv-commons/full-alignments-manual-sa) | alignments made by people (Clear, HELFI, Door43 and others), converted to one format | CC BY 4.0, CC BY-SA 4.0 |
| [full-alignments-llm](https://huggingface.co/datasets/bcv-commons/full-alignments-llm) | alignments checked verse by verse by a language model | CC0 |
| [alignment-conventions](https://huggingface.co/datasets/bcv-commons/alignment-conventions) | the rules those models were given, each with its origin | CC BY 4.0 |
| [alignments-by-id](https://huggingface.co/datasets/bcv-commons/alignments-by-id), [alignments-tr](https://huggingface.co/datasets/bcv-commons/alignments-tr) | New Testament alignments keyed by MACULA Greek word ids and by Textus Receptus word ids | CC0 |
| [bantu-noun-classes](https://huggingface.co/datasets/bcv-commons/bantu-noun-classes) | noun classes found in 122 Bantu editions | CC0 and CC BY 4.0 |
| [gram-struct](https://huggingface.co/datasets/bcv-commons/gram-struct) | grammar facts per language (word order, articles and more), from typology databases and from our alignments | per part, see card |
| [target-stopwords](https://huggingface.co/datasets/bcv-commons/target-stopwords), [target-morphology](https://huggingface.co/datasets/bcv-commons/target-morphology) | function-word lists and affix lists learned from each language's text | CC0 |
| [cross-lingual-span-profile](https://huggingface.co/datasets/bcv-commons/cross-lingual-span-profile) | per lexeme: does it usually need one word or several, across all languages | CC0 |
| [compact-alignments](https://huggingface.co/datasets/bcv-commons/compact-alignments) (with -meta, -extra) | **frozen since 2026-11-23**, still online: the per-verse alignments by whole words. Use part-alignments; its fold library gives this shape | CC0 |
| [senses-attested-bhsa](https://huggingface.co/datasets/bcv-commons/senses-attested-bhsa) | **retired**: the older sense numbering | CC BY-NC-SA 4.0 |

These are machine alignments unless a card says otherwise. Where a dataset was measured against alignments made by
people, its card gives the figures.

## Align your own text

You have a translation or a draft, in any language, and want it aligned on your own machine:

```bash
lexeme-aligner fetch-inputs --iso xyz
lexeme-aligner align-text --text my-draft/ --edition xyz_draft --iso xyz --out ~/xyz-out
```

The text can be plain text (`RUT 1:1 ...` per line), USFM, USJ or the eBible corpus layout. Nothing is uploaded. The
output is in the part-alignments format. Guide: [docs/align-your-own-text.md](docs/align-your-own-text.md).

## Documentation

| Page | For |
|---|---|
| [docs/align-your-own-text.md](docs/align-your-own-text.md) | aligning a text of your own |
| [docs/architecture.md](docs/architecture.md) | how the alignments are made: inputs, steps, outputs, publishing; what a clone needs |
| [docs/publishing-principles.md](docs/publishing-principles.md) | what we publish and what we never merge away |
| [docs/split-format.md](docs/split-format.md) | the file format for a translation's words divided into parts (`bcv-split/0.1`) |
| [docs/benchmark.md](docs/benchmark.md) | scoring the lexicon against alignments made by people |
| [docs/data-structures.md](docs/data-structures.md), [docs/compact-alignments.md](docs/compact-alignments.md) | reference: record formats of the grammar facts, the full alignments and the frozen compact format |
| [docs/history/](docs/history/) | earlier plans and measurement logs, kept as they were written |
| [config/PROVENANCE.txt](config/PROVENANCE.txt) | every outside input: source, version, licence |

## Run the whole pipeline

For work on the aligner itself, or to rebuild a language as we do:

```bash
git clone https://github.com/bcv-commons/lashon.git      # language analysis + the base layer anaf imports
git clone https://github.com/bcv-commons/anaf.git && cd anaf
python3 -m venv .venv && .venv/bin/pip install -e ../lashon && .venv/bin/pip install -e '.[ingest,publish]'
.venv/bin/lexeme-aligner run fra          # one language: fetch its editions, align, write local files
.venv/bin/lexeme-aligner publish --iso fra    # a dry run; nothing is pushed without --push
```

`run` needs the source-language data files in place; [docs/architecture.md](docs/architecture.md) lists them and says
where each comes from. Tests: `.venv/bin/pip install pytest`, then `.venv/bin/python -m pytest tests`.

## Licences

- **Code:** GPL-3.0-or-later (the statistical aligner we build on, eflomal, is GPL).
- **Data:** per dataset, as in the table. The alignment data holds links, counts and word forms, never the running text of
  a translation. Each manifest points to the source and licence of every text.
- **Sources:** the Hebrew and Greek analysis is MACULA (Clear Bible, CC BY 4.0). Credit MACULA when you publish
  something built on part-alignments. All other inputs are listed in [config/PROVENANCE.txt](config/PROVENANCE.txt).
