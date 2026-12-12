# How the alignments are made

State of 2026-12-08. This page describes the pipeline as it runs today: what goes in, the steps, what comes out, how it
is published, and what a clone needs. To use the published data you need none of this: see the [README](../README.md).
To align one text of your own, see [align-your-own-text.md](align-your-own-text.md).

The repository is an offline producer of data. Nothing here is a service.

## 1. The idea

Every translation is aligned to the same two source texts: the Hebrew Bible and the Greek New Testament, as analysed
word by word in MACULA (Clear Bible). Because all languages link to the same source words, one alignment per text gives
both the links themselves (part-alignments) and, counted over a whole language, a lexicon of how that language renders
each source word (lexeme-alignments and the datasets derived from it).

Words used on this page:

| Word | Meaning |
|---|---|
| **lexeme** | a source dictionary word, written `hbo:0430` (Hebrew, four digits and sometimes a letter) or `grc:2316` (Greek). It is the MACULA lemma id. A Strong's number can be derived from it; the reverse is not always possible, because one Strong's number can cover several lexemes. |
| **spine** | the source text as a SQLite file: one row per source unit, in reading order, with lexeme and morphology. |
| **source part** | a piece of a source word: stem, ending, prefix, augment and so on, from [bcv-commons/word-parts](https://huggingface.co/datasets/bcv-commons/word-parts). Since 2026-11-23 the source units of every alignment are parts, not whole words. |
| **edition** | one text of one language, with an id such as `fra_lsg`. A language can have several. |
| **USJ** | the JSON form of a Bible text (Unified Scripture JSON). Every text is converted to USJ when it is fetched; all later steps read only USJ. |
| **split** | a file that divides the words of an edition into prefixes, stem and suffixes ([split-format.md](split-format.md)). An edition with a split is aligned part to part. |

## 2. The steps

`lexeme-aligner run <iso>` runs the whole chain for one language (`full_chain.py`). All steps write local files only.

```
 source: parts spine (Hebrew + Greek word parts)      target: every edition of the language, as USJ
                         \                               /
  1  ingest            fetch each edition's text, convert to USJ, record a pin (sha256, licence pointer)
  2  eflomal           statistical alignment, both directions, per edition
  3  first export      a lexicon from step 2 alone, which seeds step 4
  4  gloss             links by dictionary: the source word's known renderings in this language
  4b span extension    widen a link onto a neighbouring article or case marker, where the grammar facts allow it
  5  gap fill          fill what is still open: names, known renderings from sibling editions, neighbours
  5b residual          a second statistical pass over what is left; kept apart as the residual layer
  5d function words    place function words between the content links around them
  5c fold              the same links by whole source words, for the datasets that count words
  6  final export      lexeme-alignments for the language, all editions pooled
  7  aligned_mwe       renderings that are phrases
  8  senses_attested   renderings per dictionary sense (Hebrew)
  9d part-alignments   per edition, per book: the links by source part, with method and trust per link
```

Notes on the steps:

- **Step 1** reads the list of a language's editions from the catalogue of
  [bcv-commons/bibles](https://huggingface.co/datasets/bcv-commons/bibles) (a copy is in `config/dbt_catalog/`). The text
  stays at its origin: we keep a pin (`config/pins/<tag>.json`), not a published copy.
- **Step 2** is [eflomal](https://github.com/robertostling/eflomal). It needs only the two texts, so it works for any
  language. It samples, so two runs differ slightly; an edition can be run several times, and the number of runs that
  agree on a link is then published with it (`runs`).
- **An edition with a partial Old Testament** (one to 38 books, and at least 20 New Testament books) is aligned New Testament first; what that alignment shows
  is carried to the Old Testament as starting weights, through the Greek words the Septuagint uses for each Hebrew word
  (`nt_bridge.py`, settings and measurements in `config/nt_bridge.json`).
- **Steps 4b and 5** read grammar facts per language (section 5). Without them these steps do less; the output stays valid.
- **Step 5c** makes two folds for two uses. The lexicon datasets take only the link of the part that carries the word
  (the stem), so an ending's "of" does not count as a rendering of the noun (`parts_fold.py`). The fold library published
  with part-alignments offers that rule and a wider one (`fold.py`; the card of part-alignments compares them).
- **No method is merged away.** Each link keeps the method that made it, and where methods disagree the loser is kept as
  an alternative ([publishing-principles.md](publishing-principles.md)).
- **compact-alignments** (the per-verse links by whole words) is frozen since 2026-11-23. The chain builds it only with
  `--compact`. `--no-source-parts` runs the older chain on whole source words.

### The target side: whole words, parts, or stems only

By default the words of the translation are aligned whole. Three settings change that, per edition, in
`config/target_parts.json`:

- **By parts.** An edition with a split is rewritten as its parts, aligned, and the links are mapped back to the written
  words, with the part recorded (`target_parts.py`). Examples: the Hebrew New Testament `heb_scg`, Zinza (`zin_wbt`).
- **Stems only.** For Bantu languages the stems of divided words carry the links and the prefixes get none: against an
  independently made reference this found more of the content words' links. Swahili (`swh_ulb`) and Ganda (`lug_bib`)
  are published this way, each with a second edition `+parts` in which every part can be linked.
- **Detected.** `lexeme-aligner split-detect` makes a split for an edition from a family template
  (`config/split_families/`: Narrow Bantu, Nuclear Trans New Guinea), aligns a sample both ways and keeps the split only
  if it wins. `lexeme-aligner family-split` is the newer, experimental splitter for Bantu (verb prefixes, noun classes,
  a verdict on the split itself, and a correction file a language team can write).

### A Hebrew New Testament as source

An edition's New Testament can also be aligned to the Salkinson-Ginsburg Hebrew New Testament instead of the Greek
(`hebrew_nt_source.py`, on [bcv-commons/hebrew-nt-source](https://huggingface.co/datasets/bcv-commons/hebrew-nt-source)).
Such an edition has an id marked `h` (`swh-hm_ulb`) and stands beside the Greek-sourced one, never in its place.

## 3. What comes out

Local folders, and the dataset each becomes:

| Local | Holds | Published as |
|---|---|---|
| `publish/part-alignments/` | per edition and book: links by source part, `.meta.json` (method, trust), `.extra.json` (residual layer), the source index `_index/` | part-alignments, -meta, -extra |
| `publish/lexeme-alignments/iso=<iso>/` | the language's lexicon, one Parquet file, plus `top.json` (most frequent renderings) | lexeme-alignments |
| `publish/senses_attested/`, `publish/aligned_mwe/` | per language | senses-attested, aligned-mwe |
| `publish/target-stopwords/`, `publish/target-morphology/` | lists learned from the language's text; also read by later steps | the datasets of those names |
| `publish/full-alignments-manual[-sa]/`, `publish/full-alignments-llm/` | layers made by people or checked by a model, where an edition has one | the datasets of those names |
| `pipeline/work/out-parts/`, `pipeline/work/out/` | the working files of every step, by source part and by source word (`align_<method>_<tag>_<BOOK>.jsonl.gz`) | not published |
| `pipeline/work/ingest-cache/usj-<tag>/` | the fetched texts | not published |
| `config/pipeline_decisions.json` | per language, which mechanisms the run used | copied into the datasets |

In `publish/`, each dataset's `README.md` (its card) and `manifest.json` are tracked in git; the data files are not.
`publish/<dataset>/published.json` records what was pushed, per language.

Which editions exist is read from the part-alignments manifest (`edition_registry.py`).

## 4. Publishing

Publishing is a separate, deliberate step, always through `pipeline/scripts/publish_safe.py`
(`lexeme-aligner publish`):

```bash
lexeme-aligner publish --iso fra,deu            # a dry run: says what would be pushed
lexeme-aligner publish --iso fra,deu --push     # pushes
lexeme-aligner publish --drift                  # which local builds are newer than what is published
```

It merges only the chosen languages into the manifest that is on Hugging Face, deletes nothing, checks each language
before the push and compares after it. The default datasets are lexeme-alignments, senses-attested and part-alignments
(three repositories with the same relative paths, so that none passes 100,000 files). A frozen dataset is refused.
Do not publish a language while a chain for it is running.

What may be published, and what is never collapsed: [publishing-principles.md](publishing-principles.md).

## 5. Inputs

The ledger of every outside input, with version, checksum and licence, is [config/PROVENANCE.txt](../config/PROVENANCE.txt).
The pins used by `fetch-inputs` are in `config/align_inputs.json`. The main ones:

| Input | From | Licence | In a clone |
|---|---|---|---|
| Word spine `pipeline/lexeme-spine-macula.db` (607,255 Hebrew and Greek words) | built by geza (formerly bcv-query) from MACULA; release in `bcv-commons/spine-releases` | CC BY 4.0 | fetch |
| Word parts v1.1 | [bcv-commons/word-parts](https://huggingface.co/datasets/bcv-commons/word-parts) | CC BY 4.0 | fetch |
| Parts spine `pipeline/lexeme-spine-macula-parts-v1.1.db` | built here from the two above (`python -m lexeme_aligner.source_parts --out ...`); its content is pinned | CC BY 4.0 | build |
| Prior pack (per lexeme: word class, transliteration, Septuagint equivalents) | [bcv-commons/prior-pack](https://huggingface.co/datasets/bcv-commons/prior-pack) | CC BY-SA 4.0; nothing from it is published | fetch |
| Hebrew NT words and parts (`heb_scg`) | bcv-commons/hebrew-nt-source v0.6 | CC BY 4.0 | fetch, only for that route |
| Aramaic-Hebrew equivalents | bcv-commons/aramaic-hebrew-equivalents v0.1.1 | CC BY-SA 4.0 | fetch, for the NT bridge |
| Target texts | Proskomma files and republished editions on `cdn.bibel.wiki`, `bible.helloao.org`, the Digital Bible Platform | each text's own | fetched per language |
| Verse numbering tables `pipeline/vendor/versification/`, `config/bibles_vrs/` | bcv-commons/bibles, from TVTMS (STEPBible) | CC BY 4.0 | tracked |
| Tokenizer and text fingerprint `pipeline/vendor/bibles/` | bcv-commons/bibles; never edited here | CC0 | tracked |
| UBS dictionary senses `pipeline/ubs-senses.db` | built by `python -m lexeme_aligner.ubs_senses --build` from the UBS open-licence files | CC BY-SA 4.0 | build; step 8 is skipped without it |
| Grammar facts `config/gram_struct/<iso>.json` | built by `lexeme-aligner grammar all`, or fetched from [bcv-commons/gram-struct](https://huggingface.co/datasets/bcv-commons/gram-struct) | per part | build or fetch |
| Language families | Glottolog 5.4 | CC BY 4.0 | fetch, for split detection |
| Alignments made by people | Clear-Bible, BSB tables, Door43, HELFI, Global Bible Tools and others | each its own | fetch; only for scoring and the manual layers |

Text sources by catalogue letter: `p` Proskomma (`cdn_source.py`; needs Node and `npm install` in `pipeline/pkf2usfm`),
`h` helloAO (`helloao_source.py`), `d` Digital Bible Platform (`dbt_source.py`; needs `BIBLE_API_KEY`), `o` / `c` / `e`
editions republished by bcv-commons/bibles (`openbible_source.py`).

**Grammar facts** are one sheet per language: which side an adposition stands on, whether the article is a word of its
own, the order of possessor and noun, and so on. They come from Grambank, WALS, URIEL and Glottolog, and from counts
over our own alignments of the language; each fact names its origin. The record format is in
[data-structures.md](data-structures.md), section 2.

## 6. Measuring

- `lexeme-aligner eval` scores links by position against an alignment made by people (`eval/pos_score.py`). The gold
  languages and their quarantine notes are in `config/gold_langs.json`.
- [benchmark.md](benchmark.md) scores the lexicon rather than the positions.
- One run of the statistical aligner is noisy: two runs of the same text differ in a share of their links. Compare
  settings over several runs each.
- For languages without such gold, the published trust signals do the work: `runs`, `pairs`, `lexn`, `dom` in the
  part-alignments meta files say how often a link recurs.
- Repeated words in one verse are repaired when part-alignments is written (`repeat_repair.py`: same-lexeme source words on
  one target word are attached in order to the word's free occurrences; a joined source token takes a second occurrence
  within three words; `ALIGNER_REPEAT_REPAIR=0` turns it off; the manifest entry says `repeat_repair`). It is measured on the
  same human-made alignments. An edition gets it at its next build.

## 7. Language models

No language model is part of the chain. Two optional uses exist, each for single editions:

- A checking pass in which a model sees each clause with the chain's proposal and keeps, changes or removes links
  (`align-text --jev`, TypeSafe's Jev model; paid, with a spending cap). Its result is a separate layer,
  `<edition>+llm+<name>`, published in part-alignments and in full-alignments-llm.
- The rules given to the model are published in alignment-conventions.

A layer is published only where the text's licence, or an agreement with its owner, allows it.

## 8. Commands

```
lexeme-aligner run ISO                     one language, the whole chain
lexeme-aligner batch --isos a,b | --all    many languages, resumable
lexeme-aligner batch --catalog             every catalogue language not yet done
lexeme-aligner grammar all                 rebuild the grammar facts from the alignments
lexeme-aligner publish ...                 section 4
lexeme-aligner status                      coverage report
lexeme-aligner eval ...                    score against gold
lexeme-aligner fetch-inputs / align-text   one text, into one folder (align-your-own-text.md)
lexeme-aligner split-detect / family-split splits for the target side (section 2)
lexeme-aligner dilution --iso ISO          how freely one edition translates, against another of the same language
```

Each passes its arguments to the module named in `lexeme-aligner --help`; `<command> --help` shows that module's
options. `python -m lexeme_aligner ...` is the same command. The `Makefile` has short names for the common ones (`make help`).

Settings by environment variable (all have defaults inside the repository, `pipeline/lexeme_aligner/config.py`):
`ALIGNER_SPINE_DB`, `ALIGNER_PARTS_SPINE_DB`, `ALIGNER_WORD_SPINE_DB`, `ALIGNER_OUT`, `ALIGNER_PARTS_OUT`,
`ALIGNER_PRIOR_PACK`, `ALIGNER_LEX_ROOT`, `ALIGNER_RESOURCES`, `ALIGNER_LLM_CACHE`, `ALIGNER_HF_CHUNK_SIZE`,
`ALIGNER_GEZA_ROOT` (the sibling project geza; default: `../geza`, else `../bcv-query`).
Secrets go in `.env` (never committed): `BIBLE_API_KEY` for Digital Bible Platform texts, `TYPESAFE_API_KEY` or
`ANTHROPIC_API_KEY` for model passes. Publishing needs a Hugging Face login with write access.

## 9. What a clone needs

| Goal | Needs |
|---|---|
| use the data | nothing |
| align one text | Python 3.10 or newer, a C compiler, `pip install -e '.[publish]'`, then `fetch-inputs`, which downloads and checks everything else |
| run the chain for a language | lashon beside anaf (`pip install -e ../lashon`), `pip install -e '.[ingest,publish]'`; the word spine and the parts spine in `pipeline/`; the prior pack in `pipeline/vendor/prior-pack/` |
| ... with Digital Bible Platform texts | `BIBLE_API_KEY` |
| ... with Proskomma texts | Node, `npm install` in `pipeline/pkf2usfm` |
| the same result as ours | the grammar facts in `config/gram_struct/`; `pipeline/ubs-senses.db` for step 8 |
| publish | write access to `bcv-commons` on Hugging Face |

Known gaps for a clone: `fetch-inputs` places its files in a data folder for `align-text`, not in the places the full
chain reads; there is no single set-up command for the full chain yet. Three readers use files of sibling projects checked out beside
this repo, and need them only for their own job: the nearest-relative grammar prior (`kin_prior.py`) and the edition fact
sheet read `resources/languages/languages.db` of geza (formerly bcv-query), the choice of a Textus Receptus or Byzantine source
reads the two spines in its `datasets/macula/`, and the Digital Bible Platform reader uses audio-sync's chapter cache when it is
there. `ALIGNER_GEZA_ROOT`, `ALIGNER_LANGUAGES_DB`, `ALIGNER_GEZA_MACULA_DIR` and `AUDIO_SYNC_BB_DIR` point them elsewhere.

## 10. Repeating a result

The inputs are pinned: the spine by content checksum, each text by the sha256 of what was fetched. The statistical
aligner has no seed, so a rebuild gives slightly different links. A published file is therefore identified by what is
in it: `content_sha256` in the lexeme-alignments manifest, and in part-alignments a file name that carries the
fingerprint of the text it was made on, so that a reader with a revised text finds no file instead of a wrong one. Each
language folder of part-alignments has a language map `_fingerprints.txt` (all its editions' book and chapter fingerprints, plus,
prefixed `<dataset>/<layer id>`, those of editions that have only a full alignment) and `_editions.json` (verse map, tokenizer
version and index folder per edition); `publish_safe.py` rewrites both at every publish of the language, and writes the verse-label
files `<index folder>/verses/<verse map>/<BOOK>.json` (the edition's own verse label of every index line, one file per book and map).

Per-language switches of the builder live in `config/language_switches.json` (`lexeme_aligner.language_switches`): each is off for
every language the file does not list, and each entry names the measurement it rests on. A switch holds for EVERY edition and
source route of its language (owner 2026-12-11): the entry's `measured_on` names the editions it was measured on, and every other
edition's manifest entry says "CARRIED: measured on ..., not on this edition". A rule that removes links removes them everywhere and
writes each removed link to the meta channel `removed` (items `srcOrd:target:<rule>`, with `:c` where the rule is carried; rules:
`vad` = verb_article_drop, `kind` = kind_mismatch). A rule's condition is carried whole: where an edition cannot evaluate it, the
rule does only what is safe there. Now: `grammar_words` (English: a linked
verb also takes the grammar words just before it), `verb_article_drop` (English: a Hebrew finite verb's link to an article is
removed), `shared_target_low` (English, Spanish, Arabic New Testament: a small word's link to a word a content word also links
is marked in the meta channel `low`) and `reattach` (`lexeme_aligner.small_word_reattach`; English: a small word moves to the
neighbouring source word its source grammar names; four rules, each adopted on research's adoption bar, `small_word_reattach_v1`, and a fifth, `of-genitive-np` (Greek "of" from a content word or article, never a preposition), `near_miss_eng_v1`, 2026-12-11; Spanish: the two possessive rules, `reattach_spa_v1`) and `verb_complex` (`lexeme_aligner.verb_complex`, table
`config/language-switches/verb_complex.<iso>.json`, one POOLED list per language since 2026-12-11; measured on HINIRV and ben_irv (config `measured_on`), applied as CARRIED in every other edition of the language (every changed entry item listed in the meta channel `vcx`): a finite verb linked to one word takes the auxiliaries right after it,
at most three, from a list learned from the language's editions' own links; adopted on research's adoption bar, `verb_complex_v1` and `verb_complex_pooled_v1`; not Assamese).
`trust_score` (`lexeme_aligner.trust_score`, model `config/language-switches/trust.eng.json`) is a step on a built edition, like
`kind_mismatch`: it writes the meta channel `trust` (per linked target word, the tenth of a logistic trust score; fitted on eng_BSB
against Clear, `trust_score_eng_v1`; carried untested to the other English editions). An edition built with one carries the rule's name in its manifest entry.
`kind_mismatch` (`lexeme_aligner.kind_mismatch`; Swahili and Ganda, every edition with a labelled cut, on both source routes;
measured on the Hebrew-sourced New Testament editions) is a step on a built edition, because it reads the `runs` channel of the
three-run merge: a link between words of different kinds (source finite verb and target noun or uncut word; source noun and target
finite verb) is removed when fewer than three runs made it (and kept in `removed`) and listed in the meta channel `kind` when all
three did. An edition built with ONE run cannot tell "fewer than three runs": there every mismatch is a mark and nothing is removed.
Source kinds: the Hebrew-sourced NT's words table; `config/language-switches/hbo_kinds.tsv.gz` for the Hebrew Bible; the parts
spine's ending codes for the Greek NT. It is per language, never per family: the removal did not hold in Ndebele.
The steps on a built edition are run by `lexeme_aligner.language_steps` (kind_mismatch, then trust_score): `part_alignments` calls it
at the end of a one-run build; `align-text --runs N` sets `ALIGNER_AFTER_BUILD=0` for its runs and runs it once after the run
agreement, before compact is folded again. A script that merges runs itself must do the same. A step leaves an edition that already
carries its manifest key.

## 11. Where things are in the code

Since 2026-12-11 the base layer and the language analysis live in [lashon](https://github.com/bcv-commons/lashon) (Apache-2.0),
installed beside anaf (`pip install -e ../lashon`). Their old names still work: `lexeme_aligner.usj_source`,
`lexeme_aligner.family_split`, `python -m lexeme_aligner.kind_mismatch` and the rest ARE the lashon modules
(`lexeme_aligner/_moved.py`; same module objects). In lashon: `base/` (`refs`, `usj_source`, `versification`, `hebrew_source`,
`corpus` = book lists and `build_corpus`, `text_fingerprint`, `span_roles`, `manifest_io`, `normalize`), `cuts/` (`family_split/`,
`split_gen`, `split_vote`, `split_export`, `split_format`), `lists/` (`target_stopwords`, `target_morph`, `kin_prior`, `dilution`),
`profile/` (`typology`, `uriel_plus`, `grambank_fetch`), `repairs/` (`language_switches`, `verb_complex`,
`small_word_reattach`, `kind_mismatch`, `shared_target`, `trust_score`, `language_steps`).

`pipeline/lexeme_aligner/` (anaf's own, and the moved names marked *lashon*):

| Area | Modules |
|---|---|
| front door | `cli.py`, `full_chain.py`, `onboard.py` (steps 1-3), `batch.py`, `onboard_catalog.py` |
| texts | `cdn_source`, `helloao_source`, `dbt_source`, `openbible_source`, `catalog_source`, `text_input`; *lashon*: `usj_source`, `versification` |
| source | `source_parts` (builds the parts spine), `hebrew_nt_source`; *lashon*: `hebrew_source` (reads a spine) |
| alignment steps | `run_pilot`, `eflomal_align`, `gloss_align`, `span_extension`, `gapfill`, `residual_align`, `function_rule`, `nt_bridge`, `pool_priors` |
| target parts | `target_parts`, `split_detect`, `target_split_check`; *lashon*: `split_format`, `split_gen`, `family_split/` |
| outputs | `part_alignments`, `pa_fold` (published as `fold.py`), `parts_fold`, `export_lex`, `export_mwe`, `senses_attested`, `compact_align` (frozen format), `fullalign_build` |
| grammar | `gram_struct`, `derive_typology`, `article_bound`, `constituent_order`; *lashon*: `typology`, `grambank_fetch` |
| per-language rules | `repeat_repair`; *lashon*: `language_switches`, `verb_complex`, `small_word_reattach`, `kind_mismatch`, `trust_score`, `language_steps` |
| one text | `align_text`, `fetch_inputs`, `write_guard` |
| scoring | `eval/` |

Tests are in `tests/` (`pytest tests`). Publishing is `pipeline/scripts/publish_safe.py`.
