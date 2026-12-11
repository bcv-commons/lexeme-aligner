---
license: cc-by-4.0
pretty_name: Part alignments (Greek and Hebrew word parts to translation words)
tags:
- bible
- alignment
- word-alignment
- morphology
- greek
- hebrew
---

# part-alignments — every Greek and Hebrew word PART, linked to the words of a translation

Format `part-alignments/0.1`. Built by [anaf](https://github.com/bcv-commons/anaf) (formerly lexeme-aligner); the source units are
[bcv-commons/word-parts](https://huggingface.co/datasets/bcv-commons/word-parts) v1.1.

## One verse, read

Mark 1:1 in Louis Segond 1910 (`fra/fra_lsg`), printed by `read_verse.py` (in this repo; `read_verse.mjs` prints the same):

```
$ python read_verse.py . fra fra_lsg "MRK 1:1" "Commencement de l’Évangile de Jésus-Christ, Fils de Dieu."
source parts:
    0  410010010011     stem           Ἀρχ          -> Commencement
    1  410010010012     ending         ὴ            -> -
    2  410010010021     stem           τοῦ          -> de l
    3  410010010031     stem           εὐαγγελί     -> Évangile
    4  410010010032     ending         ου           -> Évangile de
    5  410010010041     stem           Ἰησοῦ        -> Jésus
    6  410010010051     stem           Χριστ        -> Christ
    7  410010010052     ending         οῦ           -> Christ
    8  410010010061     stem           Υἱ           -> Fils
    9  410010010062     ending         οῦ           -> de
   10  410010010071     stem           Θε           -> Dieu
   11  410010010072     ending         οῦ           -> -
whole words (compact-alignments view, by the fold):
    0  Ἀρχὴ           746        -> Commencement
    -  τοῦ            3588       (function word: no slot in compact)
    1  εὐαγγελίου     2098       -> Évangile de
    2  Ἰησοῦ          2424       -> Jésus
    3  Χριστοῦ        5547       -> Christ
    4  Υἱοῦ           5207       -> Fils de
    5  Θεοῦ           2316       -> Dieu
```

The files behind it:

```
_index/MRK.json            "MRK 1:1": {"tokens": [["41001001001", "746", 1, 0], ["41001001002", "3588", 0, 2], ...],
                                       "unit_token": [0, 0, 1, 2, ...]}
_index/MRK_units.json      "MRK 1:1": [["stem", "Ἀρχ"], ["ending", "ὴ"], ...]
f/fra/fra_lsg/MRK_<fp8>.json   [..., "0:0 2:1-2 3:3 4:3-4 5:5 6:6 7:6 8:7 9:8 10:9", ...]     one string per verse of the index
```

**Two index files per book, no field in both.** `<BOOK>.json` is all a display needs: per verse the source tokens (MACULA key, lexeme,
content 1/0, carrier = the unit that carries the token's lexeme) and `unit_token`, the token of every unit (a unit = a word part; its
position is the `srcOrd` the links use). Fold a unit's links onto its token and you have word-level links. `<BOOK>_units.json` adds,
per unit in the same order, its kind and its letters; the unit's id is its token's key + its number within that token (1, 2, ...), so
`410010010011` above is the first part of token `41001001001`. Only a unit of a token that joins two source words (key `A+B`, about
0.4 % of the units) carries its id as a third value. `joinIndex` (fold.mjs) / `join_index` (fold.py) put the two together.

`0:0` = unit 0 (Ἀρχ) links target word 0 (*Commencement*); `4:3-4` = unit 4 (the ending ου) links words 3-4 (*Évangile de*).
Target positions count the verse's words as `bcv_tokenize.py` / `tokenize.js` (in this repo) cut them: `l’Évangile` is two words.

**Which verse of the translation?** The keys are the source text's verse numbers (Hebrew numbering in the Old Testament). A
translation often numbers differently: a Psalm's superscription is no verse of its own, a chapter breaks one verse later. The
edition's manifest entry says how: `versification` (a [bcv-commons/bibles](https://huggingface.co/datasets/bcv-commons/bibles)
scheme code: eng, org, orgw, catm, lxx, vul, rso), `versification_nt` and `versification_ot` (the variants this edition has, by their
names in bibles' `nt-variants.json` / `ot-variants.json`; `versification_ot` only where it has one) and `verse_map`, the file to
read: `_index/_versification_<scheme>[+<variant>...].json`. Its `map` holds every key whose verse has another number in the edition:
`"PSA 3:2": "PSA 3:1"` = the units of key PSA 3:2 link words of the edition's PSA 3:1; `"PSA 3:1": "PSA 3:title"` = the edition
leaves that verse unnumbered (a superscription), so it has no words to link. A key that is not in the map has the same number in
the edition. Without the map the positions of such a verse are read against the wrong verse. (Entries published before 2026-12-02
lacked these keys; they are the same keys and files as compact-alignments'.)

Brenton's Septuagint (`grc_bre`) has rows of its own besides its scheme (`BRE-own` in `versification_ot`; the rows are in the map file).
There `"JER 33:14": "JER 33:title"` means that the Greek lacks the passage. Corrected on 2026-12-08: 658 Hebrew verses, mostly in EXO,
LEV, NUM, DEU and JER, were paired with the wrong Greek verse or with none; links made before that date are wrong there, all other verses kept their links.
PRO 30:1-14 has no links: the Greek has the text in one verse, 24:22.

## Where the files live: three repos, one path scheme

As compact-alignments did, the dataset is split so no repo passes Hugging Face's recommended 100,000 files:

| Repo | Holds |
|---|---|
| `bcv-commons/part-alignments` (this one) | README, manifest, `_index/`, every `<BOOK>_<fp8>.json`, `_fingerprints.txt`, the fold library, readers and tokenizers |
| [`bcv-commons/part-alignments-meta`](https://huggingface.co/datasets/bcv-commons/part-alignments-meta) | every `<BOOK>_<fp8>.meta.json` (provenance per unit) |
| [`bcv-commons/part-alignments-extra`](https://huggingface.co/datasets/bcv-commons/part-alignments-extra) | every `<BOOK>_<fp8>.extra.json` (the residual layer) |

The relative path of a file is the same in all three. Download the ones you need into ONE folder and `fold.py` / `read_verse.py`
find the sidecars beside the main files.

## Grain: part or word

An edition's manifest entry says how it was aligned:

- no `grain` key: aligned on the parts. An ending, prefix or augment has links of its own.
- `"grain": "word"`: aligned on whole words. The editions not re-run on the parts yet were converted from the last compact-alignments
  release, with each word's links on its carrying unit (the stem, or the word's only unit) and nothing on its other units. They say
  which target words render the whole source word, not which part renders what. Folding them gives back that compact release
  exactly. Re-running an edition on the parts replaces its entry.

This dataset replaces compact-alignments, which is frozen since 2026-11-23: it gets no further updates. It stays online until further
notice (the removal announced for 2026-12-04 is put off, with no new date); please use this dataset for new work. Clients that need
compact's word-level shape can make it from these files with the fold library (`fold.py` / `fold.mjs`, below).

**Editions still on whole words.** 17 editions (of 2,378) are still `"grain": "word"`; `manifest.json` marks each one. They will be
re-run on the parts, and each entry is replaced when that happens.

## Stems only, and the version with every part (`+parts`)

The Swahili and Ganda editions `swh_ulb` and `lug_bib` link the stems of divided words only (their `parts` pin has `link` = `stems`):
a verb's subject, tense and object prefixes have no links there. `swh_ulb+parts` and `lug_bib+parts` are the same texts, cut the same
way, with every part open to a link (`link` = `parts`; `parts_of` names the main edition). Use the main edition unless you need
the prefixes and endings:

- Against an independently produced reference for the New Testament (make-tanakh-research, December 2026, an earlier version of the
  cut, links to the Hebrew New Testament), stems only found more of the content words' links, at about the same precision: Swahili
  precision / recall .867 / .845, all parts .874 / .820; Ganda .806 / .794, all parts .802 / .761.
- **Links to prefixes and endings are low trust.** The meta channel `low` lists them, written like `parts`
  (`srcOrd:tok.part[,tok.part]`): every link whose target part is a prefix, suffix or infix. Take them out and the links to stems and
  whole words are left. They have not been measured on their own.
- The two versions are separate runs of the aligner, so their content links differ too. Count a text once: do not add the two together.

## Editions aligned against the Hebrew New Testament

Most editions link their New Testament to the Greek text. An edition whose id carries the mark `h` after the language code
(`swh-hm_ulb`; `m` = by word parts) links it to a Hebrew New Testament instead: Salkinson-Ginsburg (`heb_scg`), as analysed in
[`bcv-commons/hebrew-nt-source`](https://huggingface.co/datasets/bcv-commons/hebrew-nt-source) (CC BY 4.0). The same translation can
have both: `swh_ulb` (Greek) and `swh-hm_ulb` (Hebrew) are two editions of one text. Editions so far: `swh-hm_ulb`
(Swahili), `lug-hm_bib` (Ganda), `zin-hm_wbt` (Zinza), `nde-hm_bib` (North Ndebele, 2026-12-11). The Swahili, Ganda and Ndebele ones
link the stems of divided words only (their `parts` pin has `link` = `stems`), as their Greek-sourced editions do. `nde-hm_bib` stands
beside `nde_bib`, which links the whole Bible by whole words: its cut is the Ndebele cut learned on the New Testament, with words that
cut leaves whole re-read by the edition's own parts (measured on a fresh two-way reference sample before it was adopted).

Since 2026-12-07 `_index-heb_scg` follows hebrew-nt-source **v0.6** (before: v0.4), and all three editions are aligned on it anew. Against v0.4,
29 words are cut differently, so **some unit ids now name another part**: carry ids over with that release's `heb_scg/id_map_v0.4.tsv` (an id
keeps its meaning only where `old_id_now` is `same`). About 920 more words have another lexeme, and the content flags differ in 37 verses. The
target part numbers of `heb_scg`, `heb_scg+llm+jev-v4` and `heb_mod+llm+jev-v4` count v0.6's parts too; their links are the same.

Such an edition has its own source index, because its units are Hebrew parts, not Greek ones:

```
_index-heb_scg/<BOOK>.json, <BOOK>_units.json   the 27 NT books, in the two-file form above (Hebrew parts as units)
_index-heb_scg/_source.json        the hebrew-nt-source pin (tag, revision, sha256 of its files) and the rules below
_index-heb_scg/verse_keys.tsv      every Hebrew verse that stands under a key other than its own number
```

Its manifest entry says so: `"index": "_index-heb_scg"`, `"unit_ids": "scg:"` and `nt_source` (the pin). An entry without `index`
reads `_index`. `fold.py`, `fold.mjs` and the readers follow the entry, and refuse an edition whose index holds the other source's
unit ids: the book names and verse keys are the same in both folders, so nothing else would notice.

- **Unit ids** are `scg:BBCCCVVVWWWNM`: book, chapter and verse as Salkinson numbers them, `WWW` = the word (the tokenizer's 0-based
  position + 1; position 0 is the edition's verse-number token), `N` = the part within the written word (a prefixed preposition, the
  article, the stem, a suffix pronoun), `M` = the piece within that part (stem, ending). A **token** is one such part (`scg:` + 12
  digits = a unit id without its last digit); a **unit** is one piece of it.
- **Lexemes** are written in full: `hbo:1121`, and `hbo:new-12` for words the release adds to the Old Testament's lexemes.
- **Verse keys are the Greek New Testament's**, so a key means the same verse in both index folders. Where Salkinson divides a
  verse differently, his verses stand under the Greek verse they render (`verse_keys.tsv`); the unit ids keep his own numbers. The
  15 verses the Greek text of `_index` lacks (Textus Receptus verses such as MAT 17:21) keep their own key.
- **Target positions** count the words of ONE verse of the translation: the verse paired with the key, exactly as for a Greek-sourced
  edition. The edition's `verse_map` (in `_index/`) applies in the same way, but it is a file of its own (`…+heb_scg.json`): Salkinson joins two
  Greek verses in JHN 8:1 (7:53 + 8:1) and REV 13:1 (12:18 + 13:1), and the links there count the words of the first one, JHN 7:53 and REV 12:18
  (Zinza has no JHN 7:53: its 8:1). **Until 2026-12-07 these editions named the Greek map, which is wrong for these two keys.** Two keys hold two Hebrew verses that most translations also number as two (2CO 13:12 and ACT 19:40): only the first is
  paired, so the units of the second Hebrew verse have no target words there.
- Such an edition holds the 27 NT books only. The Old Testament of the same translation is in its regular edition.

## Files

```
_index/<BOOK>.json                        per verse: tokens [key, lexeme, content, carrier] and unit_token (each unit's token)
_index/<BOOK>_units.json                  per verse, per unit: [kind, text] (+ id for a unit of a joined token)
_index/_source.json                       format, the word-parts pin, the parts spine's content pin
_index/_versification_<scheme>[+...].json  key -> the edition's verse, where the numbers differ (manifest entry `verse_map`)
_index/verses/<verse map>/<BOOK>.json     the edition's own verse label ("C:V") of every line of _index/<BOOK>.json, same order
<iso[0]>/<iso>/<edition>/<BOOK>_<fp8>.json        ["srcOrd:span srcOrd:span ...", ...]  one string per index verse, index order
<iso[0]>/<iso>/<edition>/<BOOK>_<fp8>.meta.json   per entry: method, conf, contested, bonus, rule, rend, parts[, pairs][, runs]
<iso[0]>/<iso>/<edition>/<BOOK>_<fp8>.extra.json  the residual layer (links for units the main array leaves out)
<iso[0]>/<iso>/<edition>/_fingerprints.txt        book and chapter text fingerprints of the aligned text
<iso[0]>/<iso>/_fingerprints.txt                  the language map: every edition's lines, prefixed by its folder name; then the
                                                  editions that have ONLY a full alignment, prefixed by "<dataset>/<layer id>"
<iso[0]>/<iso>/_editions.json                     {edition: {verse_map, tokenizer_version, index}}: what a reader needs per edition
<iso[0]>/<iso>/<edition>+llm+<name>/...           an LLM-checked layer, same shape; `srcOrd:_` = checked, renders nothing
<iso[0]>/<iso>/<edition>+parts/...                the same text with every word part linked, same shape; meta also has `low`
manifest.json                             per edition: books (file names), methods, tokenizer_version, text licence pointer[, grain,
                                          parts (the target split, see below)]
fold.py / fold.mjs                        the fold library: part-alignments -> compact-alignments (no dependencies)
read_verse.py / read_verse.mjs            the example above
bcv_tokenize.py / tokenize.js             the tokenizer every target position refers to (bcv-commons/bibles, CC0)
```

- **Which edition is this text?** Hash the text on screen as the bibles fingerprint does and look its book or chapter
  fingerprints up in the language map `<iso[0]>/<iso>/_fingerprints.txt` (one request per language). A first field with a `/`
  (e.g. `full-alignments-manual-sa/hin_higlt+manual+door43`) names an edition that has only a full alignment: the dataset and folder
  that hold its files (bcv-commons/full-alignments-manual, -manual-sa, -llm; each layer folder has the same lines in its own
  `_fingerprints.txt`). These lines were in compact-alignments' maps before 2026-12-09; the form is unchanged.
- **`_editions.json`** (2026-12-09) gives per edition the `verse_map` file in `_index/` (every edition has one; where its numbering is the
  source's, the file's map is empty), the
  `tokenizer_version` and `index` (the parts index folder the edition is keyed to: `_index`, or e.g. `_index-heb_scg` for a New
  Testament aligned to the Hebrew New Testament), so a reader need not load the whole `manifest.json`. Written from the manifest at
  every publish of the language. Since 2026-12-11 also `description`: one plain-language sentence per edition (language, translation
  title where the catalogue gives one, where the text came from, which books, what it is linked to, by whole words or by word parts,
  and any rule carried from another edition), the same text as the manifest entry's `description`. Read it to tell editions of one
  language apart; the other fields stay the ones to read by program.
- **Links in the edition's own verse numbering** (2026-12-09): `<index folder>/verses/<verse map without .json>/<BOOK>.json` is a list
  with one label per line of that book's parts index, in the same order: the verse as THIS edition numbers it (`"31:55"` where the
  source has GEN 32:1; `"3:title"` for a Psalm superscription the edition leaves unnumbered). Line n of an edition's book file belongs
  to label n, so a reader keys the links by the edition's verses without applying the map. One file per book and verse map, shared by
  every edition with that map (name it from `_editions.json`); rewritten at every publish.
- **Per-language rules** (2026-12-09): an edition's manifest entry names the rules its build used, each switched on only for languages
  where it was measured to help. From an edition's next build (2026-12-11) a language's rule is used in EVERY edition of that
  language, whichever source text it was aligned against; where the rule was not measured on that edition, its manifest entry says
  "CARRIED: measured on <edition>, not on this edition". A rule that removes links writes each removed link to the meta channel
  `removed` (written like `parts`; items `srcOrd:target:<rule>`, the entry item as it stood, with `:c` at the end where the rule is
  carried; rules `vad` = verb_article_drop, `kind` = kind_mismatch), so nothing is lost and a reader can put the links back. The rules: `grammar_words` (a linked verb also takes the grammar words just before it, e.g. "he will"),
  `verb_article_drop` (a Hebrew finite verb's link to an article is removed), `shared_target_low` (the meta channel `low`, written like
  `parts`, lists a small word's links to a target word that a content word of the verse also links: less sure, never removed),
  `kind_mismatch` (Swahili and Ganda editions aligned by word parts; measured on the Hebrew-sourced New Testaments: where a source
  finite verb is linked to a word the cut reads as a noun or leaves uncut, or a source noun to a finite verb, the link is removed when
  fewer than three of the three runs made it; when all three made it, the meta channel `kind` lists the entry's source order: less
  sure, kept. An edition built with one run cannot tell the two apart: there every such link is listed in `kind` and none is removed), `reattach` (English: a small word moves
  to the neighbouring source word the source grammar names: "of" after a Hebrew noun in the construct state to the next word, "the" to
  such a noun, a possessive to a Hebrew word with a pronoun suffix or from a Greek article to the genitive pronoun after it, and, from an edition's next build, "of" from a Greek content word or article to the genitive word after it (never from a preposition such as "out of"); no linked
  word is added or removed; a word moved to a unit that had no link gets a new entry that takes the method and confidence of the entry
  it came from and 0 in `rend`, `pairs`, `lexn`; Spanish, from an edition's next build: the two possessive moves only), `verb_complex` (Hindi and Bengali, from an edition's next build: a source finite verb linked to one word also takes the auxiliary words right after it, at most three, from one list per language learned from its editions' own links; those words leave any other source word's link in the verse; an item left without a word is removed with its meta values. Measured on HINIRV and ben_irv; in the other Hindi and Bengali editions it is CARRIED, not measured there: their manifest entry says so, and the meta channel `vcx` lists, like `kind`, the source order of every entry item the rule changed), `trust_score` (English: the meta channel `trust` gives every linked target word a
  digit 0-9, the tenth of a trust score; per entry item, in entry order and separated by spaces, one digit per target position of the
  item, lowest position first; "" where the verse was not scored. The score weighs signals the edition already carries (method, conf,
  pairs, dom, how many words the source word has, whether another source word holds the word, source word kind x small word, the word's
  position against the source word's other words). It was fitted on eng_BSB against Clear's human alignment; there, in the registered
  reading, links in the lowest tenth were wrong about 90 % of the time and links in the highest about 6 %. On every other English
  edition the score is carried UNTESTED, and its manifest entry says so. It changes no link). An edition carries them from its next build.
- **A unit** is one part of word-parts v1.1. Greek: a Nestle 1904 word cut into preverb / augment / reduplication / stem / ending /
  fused / particle (article, relatives and indeclinables stay one `particle`). Hebrew: a MACULA part (prefixed particles and
  pronominal suffixes are already parts there) cut into prefix (yiqtol person) / stem / ending / fused. The part id is the word id
  (Greek 11 digits = spine key; Hebrew 12 digits = MACULA id) plus the part number. Units the source text merges (fused names such as
  בֵּית לֶחֶם, adjacent words with the same Strong's number) are their ids joined with `+`.
- **`srcOrd`** = position in the verse's `units` list: every unit, content and function alike.
- **`tokens`**: the source words as compact-alignments counts them. `content` 1 = has a slot in compact (`srcOrd` = rank among
  the content tokens), 0 = a function word (compact's `_fn` index). `carrier` = the unit that carries the word's lexeme; the written
  word is the units with that `token` together.
- **Span grammar** (compact's): `3` one word, `3-5` a run, `3,7` scattered; positions in the edition's own verse text.
- **Repeated words in one verse** (editions whose manifest entry has `repeat_repair`; "where you go I will go", "your people
  my people"): two source words of one lexeme that were linked to the same target word are attached in order to that word's
  occurrences, when the verse has exactly as many free occurrences (no other link points to them) as such source words. A
  token that holds two source words (`key` with `+`) takes a second target word (`19,22`) when the same form stands free
  within three words. Only identical forms are moved (not `goest` / `go`); the meta channels describe the link as it was
  built. Judged against alignments made by people (Hebrew Bible; English, Arabic, Spanish): of the moved links 50 / 17 / 20
  became right and 3 / 1 / 6 became wrong; of the tokens given a second word 35 of 38, 9 of 10, 28 of 33 are right. It
  changes about 160 verses of a Bible.
- **`<fp8>`** = the text fingerprint of the edition's book (as compact): fingerprint YOUR copy of the text (`text_fingerprint.mjs` in
  compact-alignments) and take the file with that name; a revised text finds no file rather than a wrong one.
- Units with no link are left out. In an LLM layer `srcOrd:_` means: checked, the unit renders nothing in this translation.
- **Target parts** (meta `parts`): for an edition aligned on the PARTS of its own words (prefixes, stem, suffixes; today heb_scg and
  zin_wbt), `parts` lists, per entry, which part of each linked target token the unit links to: `srcOrd:tok.part[,tok.part]` (a bare `tok`
  = the whole token). Only entries with a part link are listed; an empty string = none in that verse. The edition's `parts` entry in
  `manifest.json` names the split the part numbers refer to (dataset, revision, file, sha256, or a segmenter bundle + numbering rule).
  Editions without a `parts` entry are aligned on whole target words.
- **Meta `pairs`** (from the next update of each edition; an edition built before 2026-12-02 has none): one integer per linked
  entry, space-separated, in the entries' order (dense, like `rend`): how many linked entries of this edition join the same source
  lexeme to the same target. The target is the linked parts' own letters where the entry is linked through word parts, and
  otherwise the rendering as `rend` defines it. `0` = withheld, as in `rend`. It is a trust signal the reader thresholds: on four
  Bantu editions checked against an independently produced reference alignment (make-tanakh-research, 2026-12-02), a pair linked once was right about
  half the time, a pair linked twenty times or more about nine times in ten.
- **Meta `lexn` and `dom`** (from the next update of each edition): `lexn` = one integer per linked entry, like `pairs`: how many
  linked entries of this edition join the same source lexeme to any target, so `pairs / lexn` is the pair's share of its lexeme.
  `dom` = `1` where the pair is its lexeme's dominant rendering: linked at least twice and holding at least half of the lexeme's
  entries (the thresholds are set per language family; these are the Bantu and default values), else `0`. Checked against the same
  independent reference on the Swahili and Ganda New Testaments: a dominant pair linked two to four times was right in 88 % / 85 %
  of its links, one linked five times or more in 98 % / 97 %, against 87 % / 81 % for a non-dominant pair linked five times or more.
  Both are trust signals for the reader; they change no link. `0` in `lexn` = withheld, as in `pairs`.
  **Counted by concept** where the manifest entry has `pair_concepts` (`swh-hm_ulb`, `lug-hm_bib`): a Hebrew lexeme with several
  meanings is counted separately per meaning in `pairs`, `lexn` and `dom`, so a rendering can be dominant for one meaning of a word.
  The meanings are those of `bcv-commons/hebrew-word-concepts-model` v0.6; which one a New Testament word has was labelled by geza (formerly bcv-query)
  with a language model (Claude Opus 5.5). The labels themselves are not in this dataset. They change no link.
- **Meta `runs`** (only in an edition whose manifest entry has `runs` = N, N > 1): the statistical aligner samples, so two runs on the
  same text differ; such an edition was run N times. The links are those of run 1; `runs` has one digit per linked entry (dense,
  like `conf`): in how many of the N runs (run 1 included, so 1..N) the IDENTICAL entry stands, same source unit and the same
  whole target span. It is not counted per target word: `7:4-5` in run 1 and `7:4` in run 2 count as different. In the first two
  editions built so (`swh-hm_ulb`, `lug-hm_bib`, three runs): 76 % and 67 % of the entries stand in all three runs, 12 % and 16 %
  in run 1 alone. An edition without `runs` in its entry is one run.
- **Meta `method` `w`** (from the next update of each edition): a function unit placed by the function-word window rule, a free pass
  after the statistical chain (`function_rule.py` in the source repo, after a rule proposed by bible-song-builder). Between the links of
  the content words around it, the rule takes the unlinked target words this edition's links use most for that source word, when
  their number matches. `w` appears only where the rule moved the chain's link; where the two agree, the chain's character stays and
  `conf` counts the rule as one more agreeing method. Measured against Clear (Arabic) and HELFI (Finnish) gold: function-word F1
  +0.1 to +0.6 points, content links unchanged; where the rule moves a link, gold backs the rule about twice as often as the chain.
- **Meta `fn`** (from the next update of each edition; only in books where the rule placed something): the window rule's verdict per
  linked unit, sparse `srcOrd:a|d|f`. `a` = the rule gave the same link as the chain (two independent witnesses agree; on gold such
  links are right far more often than the rest), `d` = it gave a different link and won (the chain's link is in `contested`), `f` = it
  linked a unit the chain left unlinked. A unit not listed was not placed by the rule. The rule never says "no word of its own".

## The word view = compact-alignments

[compact-alignments](https://huggingface.co/datasets/bcv-commons/compact-alignments) is computed FROM these files by `fold.py`
(equally `fold.mjs`), the same code shipped here, so the two never disagree. Its manifest says so per edition
(`derived_from: part-alignments/0.1`). To read compact from part-alignments yourself:

```python
from fold import fold_book
index = json.load(open("_index/MRK.json"))          # folding needs this file only
main, meta, extra = fold_book(index, json.load(open(".../MRK_<fp8>.json")), json.load(open(".../MRK_<fp8>.meta.json")))
```

```js
import { foldBook } from "./fold.mjs";
const [main, meta, extra] = foldBook(index, partMain, partMeta, partExtra);
```

`python fold.py --parts DIR --out DIR` does a whole downloaded tree; `--index-only` writes compact's `_index` files
(`<BOOK>_lexemes.json`, `_keys`, `_fn`, `_fn_keys`). The rule, per verse: a word's target words are its carrier unit's, plus the
words its other units link that no other word's carrier claims; provenance comes from the carrier (else the first linked unit).
See the docstring of `fold.py`.

**Two fold rules.** The rule above is `fold` (the default, and what compact-alignments is made with: each compact manifest entry
says so in `fold_rule`). `stem` keeps only the carrier unit: Υἱοῦ in the example becomes *Fils*, not *Fils de*; the ending's link
to *de* stays here in part-alignments. Choose `stem` if you follow the convention of gold standards that leave such words (French
*de*, Spanish *se*) unaligned; it equals the whole-word alignments made before part-alignments. The links are the same either way;
only the word view differs.

```python
main, meta, extra = fold_book(index, part_main, part_meta, part_extra, fold_rule="stem")
```

```js
const [main, meta, extra] = foldBook(index, partMain, partMeta, partExtra, "stem");
```

`python fold.py --parts DIR --out DIR --fold-rule stem` (and `node fold.mjs ... --fold-rule stem`) does a whole tree that way.

**Choosing a fold rule.** It is a convention, not a quality setting: does a word like French *de* or English *of*, which renders
a Greek or Hebrew ending, belong to the noun's rendering? Measured against manual gold alignments (content words, link F1; New
Testament unless noted), each gold standard prefers the rule that matches its own convention:

| Gold alignment | `stem` | `fold` |
|---|---|---|
| English, BSB | .524 | **.569** |
| Hindi, IRV | .612 | **.655** |
| French, Louis Segond (leaves *de* unaligned) | **.873** | .780 |
| Spanish, Reina-Valera 1909 (leaves *de*, *se* unaligned) | **.849** | .810 |
| Arabic, Van Dyck (NT / OT) | .700 / **.884** | **.704** / .883 |

Two in-between rules were measured as well: folding only the parts' links that touch the word's own words, and folding everything
but endings. Neither beat the better of `stem` and `fold` for any of these gold alignments, so the fold library ships just the two.

## Licences

Data: CC BY 4.0 — source analysis from MACULA Greek and Hebrew (Clear Bible, CC BY 4.0) through the spine and word-parts v1.1
(CC BY 4.0, see its card). Alignment links are ours (CC BY 4.0 here, attribution: bcv-commons). The translation texts are NOT
included; each edition's manifest entry points at its source and licence. `fold.py`, `fold.mjs`, `read_verse.*`: GPL-3.0-or-later
(from github.com/bcv-commons/anaf, formerly lexeme-aligner). `bcv_tokenize.py`, `tokenize.js`: CC0 1.0 (bcv-commons/bibles).
