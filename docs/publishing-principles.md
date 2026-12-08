# Publishing principles

What our published data promises, and what we deliberately do not collapse. These decisions shape the schemas. The five
principles were written for the lexicon dataset (lexeme-alignments) in 2026; section 2 says how they hold for the
per-verse dataset (part-alignments). State of 2026-12-08.

## 1. The five principles

### 1. The lexeme is the anchor
Data is keyed on the **MACULA lexeme** (`hbo:0430`, `grc:2316`), not on the bare Strong's number. A Strong's number
conflates homonyms and can cover several lexemes (`H1516` covers seven). The lexeme is the precise dictionary unit, and
every other view is derived from the lexeme-keyed data.

### 2. Strong's numbers are a bridge
Most Bible software keys on Strong's numbers, so they must stay easy to reach. A Strong's number is a pure function of
the lexeme (strip the letter, pad, add H or G), so it is not stored in lexeme-alignments; the card gives the rule, and
`pipeline/scripts/strongs_view.py` writes a Strong's-keyed view. The coarse key is a convenience; the fine key is the
record.

### 3. Say how each datum was made
Every link and every lexicon row names the **method** that produced it (`eflomal`, `gloss`, `spanext`, `gapfill`, and
in part-alignments also the function-word rule) and carries a confidence. A rendering that exists only because the
gap-fill step proposed it says so, and a reader can leave such rows out.

### 4. Many to many
Translations add words, split one source word over several, and render several by one. A lexeme maps to many target
forms and to phrases (aligned-mwe); a target form need not map back to one lexeme. Counts give the distribution. We
never reduce a lexeme to one "right" rendering.

### 5. Add, do not merge
Picking one winner per source word throws away valid alternatives. The published form is the union of what the methods
found, each contribution tagged. Where a single answer per position is needed (the per-verse files), the answer that
lost is kept beside the winner.

## 2. How this looks in the datasets

**lexeme-alignments** (per language, all editions pooled):

| column | meaning | principle |
|---|---|---|
| `lexeme` | the anchor | 1 |
| `surface` | the target form, lowercased; may be several words | 4 |
| `method` | which method found this pair | 3, 5 |
| `base_text` | which edition it was found in | 4 |
| `count` | how often, by that method in that edition | 3, 4 |
| `hi_conf` | the share of those links that both alignment directions agree on | 3 |

A pair found by two methods is two rows. `strong` and `share` are not stored: both follow from the columns above
(principle 2; the files are about a third smaller without them). Typical filters: everything (all rows); without gap
fill (`method != "gapfill"`); high precision (`hi_conf` high and `count >= 2`). A pair attested in several editions
(`base_text`) is stronger evidence than one edition's own agreement.

**part-alignments** (per edition, per verse):

- The main file gives one answer per source part. Its `.meta.json` names the method per link (3), a confidence that
  counts the methods that agree, and under `contested` the link that lost (5).
- Links for source parts the main answer leaves out are a layer of their own (`.extra.json`), never mixed in (3).
- A layer checked by a language model or made by people is a separate edition (`<edition>+llm+<name>`) or dataset
  (full-alignments-manual), never written over the statistical one (3, 5).
- The view by whole words is computed from the parts by a published rule (`fold.py`), so it cannot disagree with them.
- Trust signals (`runs`, `pairs`, `lexn`, `dom`) change no link. The reader sets the threshold (3).

**All datasets** hold links, counts and word forms. The running text of a translation is not in them; each manifest
points to the text's source and licence.

## 3. Views that are derived, never the record

1. **Strong's view**: `strongs_view.py`, above.
2. **One best rendering per lexeme**: `top.json` beside each language's lexeme-alignments file lists the most frequent
   renderings, counted once per occurrence from the final per-verse decision. It is lossy by design.
3. **Whole-word alignments**: the fold of part-alignments.

## 4. Inputs and their licences

- **MACULA** Hebrew and Greek (Clear Bible, CC BY 4.0): the source analysis. Since 2026-10-04 no column derived from
  the ETCBC BHSA (CC BY-NC-SA) is used in any published output.
- **bcv-commons/word-parts** (CC BY 4.0): the source word parts.
- **UBS Dictionary of Biblical Hebrew** (CC BY-SA 4.0): the sense ids of senses-attested, which is share-alike for
  that reason.
- **bcv-commons/prior-pack** (CC BY-SA 4.0): we read word class, transliteration and Septuagint equivalents. Its
  `keyness` column uses modern-Hebrew word frequencies (`wordfreq`, CC BY-SA 4.0); we use only whether it is empty, as a
  content-word filter, and publish no value from it.

The full ledger is [config/PROVENANCE.txt](../config/PROVENANCE.txt).
