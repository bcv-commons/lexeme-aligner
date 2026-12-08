---
pretty_name: Lexeme-anchored alignments (surface → lexeme, Strong's-bridged)
language:
  - multilingual
tags:
  - bible
  - word-alignment
  - lexeme
  - strongs
  - interlinear
task_categories:
  - translation
  - token-classification
license: cc0-1.0
configs:
  - config_name: default
    data_files:
      - split: train
        path: iso=*/data.parquet
---

# lexeme-alignments — surface → original-language lexeme (Strong's-bridged)

For each language, the attested mapping from target **surface word-forms** → the original-language
**lexeme** they render, mined by the aligner. **Lexeme-anchored, provenance-honest, additive** — the
design principles are in [`docs/publishing-principles.md`](https://github.com/bcv-commons/anaf/blob/main/docs/publishing-principles.md)
(source repo — this dataset card is also published standalone on HF, where a relative link wouldn't resolve). One
language per partition, for consumption by **bcv-commons** and downstream tools.

> The `language:` list above tracks the published partitions; the authoritative list is always
> `manifest.json`.

## Original-language source editions

Every row's `lexeme` is anchored against ONE fixed original-language edition per testament — the same
one for every published language, so cross-language comparison is apples-to-apples:

| testament | edition | source |
|---|---|---|
| Hebrew (OT) | **WLC** (Westminster Leningrad Codex) | Clear-Bible `macula-hebrew@main` |
| Greek (NT) | **Nestle1904** | Clear-Bible `macula-greek@main` |

Combined into one source file, `lexeme-spine-macula.db` (CC BY 4.0, built by geza (formerly bcv-query) from MACULA) — the
source-side counterpart to each target language's own `base_text`.

Since 2026-11-23 the aligner links the **parts** of source words (stem, ending, prefix; see
[part-alignments](https://huggingface.co/datasets/bcv-commons/part-alignments)). A row here counts the links of the part
that carries the word (its stem): what an ending or a prefix alone is linked to is not counted as a rendering of the lexeme.
(17 of 2,375 editions are still aligned on whole source words; the part-alignments manifest marks them `"grain": "word"`.)

## The anchor: lexeme, not Strong's
The anchor of record is the **MACULA lexeme** (`hbo:0430`, `grc:2316`) — the precise dictionary unit.
The bare **Strong's** number is coarser (it conflates homonyms and sense-splits — one Strong's rolls up
several lexemes) and is a pure, lossless *function* of `lexeme` — so it is **not stored** (dropped
2026-07: ~32% smaller Parquet, zero information lost). Derive it yourself (or use `pipeline/scripts/strongs_view.py` of the source repo,
below) — one exception below (`hebrew_lexeme_strong.json`) overrides the mechanical derivation for a
small, verified set of lexemes:
```python
def strong_of(lexeme: str) -> str:
    lang, num = lexeme.split(":", 1)
    digits = "".join(c for c in num if c.isdigit())          # strip any trailing augment letter
    return ("H" if lang == "hbo" else "G") + digits.zfill(4)  # e.g. "hbo:6498a" -> "H6498"
```

## Schema (per row)
| column | type | meaning |
|---|---|---|
| `surface` | string | target rendering, lowercased (content tokens; may be multi-word) |
| `lexeme` | string | **the anchor** — MACULA lexical id (`lang:augmented-strong`) |
| `method` | string | **which method attested this pair** — `eflomal` / `gloss` / `gapfill`, and in some languages `spanext` (a link widened onto a neighbouring article or case marker) |
| `base_text` | string | **which edition** the surface is from (e.g. `BSB`, `eng_ylt`). part-alignments (and compact-alignments) name the same edition `<iso>_<base_text>` when `base_text` does not already start with the ISO code (`BSB` → `eng_BSB`; `eng_ylt` stays) |
| `count` | int32 | times this (surface → lexeme) was aligned **in that method + edition** |
| `hi_conf` | float32 | fraction of this pair's alignments that were intersection-backed (score ≥ 0.9) |

`iso` is recovered from the Hive partition path (`iso=<iso>/`). Two honest provenance axes: `method`
(*how* aligned) and `base_text` (*which* edition).

**Not stored, both exact + lossless from the columns above** (measured: dropping them shrinks the
Parquet ~32% with zero information loss — the two derivations are independent, so drop either or both):
- **`strong`** — see above.
- **`share`** (P(lexeme|surface) within a (surface, method, base_text) group) — group rows by
  `(surface, method, base_text)`, sum their `count`, then `share = count / that sum`.

### It's an additive union — nothing is merged away
Rows are the **union of the methods**, each tagged with its `method`. A surface→lexeme attested by both
eflomal and gloss is **two rows** (eflomal ×N, gloss ×M) — full provenance, no winner-take-all merge.
This means:
- a **gapfill-only** fact says `method=gapfill` — it can never masquerade as eflomal/gloss-attested
  (`gapfill` is the lower-confidence coverage layer — model-free priors filling positions eflomal+gloss
  left uncovered; see `docs/publishing-principles.md` §3 in the source repo for why this
  provenance is never hidden);
- an **enhanced translation** that renders one lexeme with many words keeps all of them — we never force
  a lexeme to a single "canonical" surface;
- `count`s are **per-method**, so *do not sum across methods* to get an occurrence total (the same verse
  is often aligned by more than one method — that would double-count; see the on-ramp script).

**Cross-method agreement** (a real confidence signal, same shape as cross-edition agreement below) —
group rows by `(surface, lexeme, base_text)` and count the *distinct* `method` values present. A fact
independently found by both `eflomal` and `gloss` (two structurally different methods — one statistical,
one dictionary-based) is stronger evidence than either alone. Concrete example from the published `fra`
partition: `(surface="a", lexeme="grc:2192", base_text="fra_lsg")` has both a `method=gloss` row
(count=126) and a `method=eflomal` row (count=107) — two independent methods, same conclusion.

### Multiple editions of one language (pooling)
Many languages have several editions pooled into one partition, each row tagged by `base_text`
(French has five, English 29; the manifest lists them). This
is additive — every edition's renderings are kept, and:
- **single edition** → filter `base_text = '<edition>'`;
- **cross-edition agreement** (a strong confidence signal) → a surface→lexeme attested by **more than one**
  `base_text` is corroborated across independent translations; derive it by counting distinct `base_text`
  per (surface, lexeme). An enhanced/literal edition (e.g. YLT's `begat`/`begotten`) contributes its own
  renderings without overwriting the others.
- **takedown** → if a rights-holder objects, drop that `base_text`'s rows and republish (content-addressed);
  never re-emit provenance-stripped.

The `manifest.json` entry lists the pooled `base_texts`, per-edition row counts (`by_base_text`), and a
`sources` pointer per edition.

## Using the data — pick your operating point
Three independent signals; combine them. The dataset ships the full distribution rather than
pre-filtering, so precision / coverage / provenance are sliders **you** control:

| goal | filter |
|---|---|
| everything / max recall | all rows |
| **exclude the gapfill coverage layer** | `method != 'gapfill'` |
| one edition only | `base_text == '<edition>'` |
| cross-edition-corroborated | keep (surface, lexeme) with ≥2 distinct `base_text` |
| cross-method-corroborated | keep (surface, lexeme, base_text) with ≥2 distinct `method` |
| balanced (recommended default) | argmax-derived-`share` per (surface, method), `count ≥ 2` |
| high precision | `hi_conf ≥ 0.5`, `count ≥ 2` |
| one method only | `method == 'eflomal'` (or `gloss`) |
| treat with extra caution | `lexeme` is a key in `light_lexemes.json` (below) — see that section |

- **`share`** (derived, see above) → *which lexeme* (P(lexeme\|surface) within a method).
- **`hi_conf`** → *how reliable the placement* (intersection-backed share).
- **`count`** → *how much evidence* (`count: 1` rests on a single occurrence).
- **no recommended universal minimum** — `count: 1` rows are real (not noise-filtered away), just
  weaker evidence; if you need a floor, `count ≥ 2` is the ablation-tested "balanced" default above.

## Derived views (example scripts, never a second source of truth)
1. **Strong's on-ramp** — roll `lexeme→strong` from a single base method into a clean Strong's-keyed
   table (surface + frequency), for ecosystem tools:
   ```bash
   # in a clone of the source repo (github.com/bcv-commons/anaf)
   python3 pipeline/scripts/strongs_view.py --iso swe                    # → out/strongs_view_swe.tsv
   python3 pipeline/scripts/strongs_view.py --iso swe --hi-conf 0.5 --min-share 0.02
   ```
   It picks one base method (default `eflomal`) so per-method counts don't double-count, derives `strong`
   from `lexeme` (checking `hebrew_lexeme_strong.json` first — see below), then aggregates per
   (strong, surface) with `share = P(surface | strong)`.
2. **One answer per occurrence** — no longer a recipe: it is published as `iso=<iso>/top.json` (next section).

## Commonest renderings per lexeme — `iso=<iso>/top.json` (since 2026-11)

A small JSON file beside each language's `data.parquet`, for apps that show a gloss in the reader's language under each source word:

```json
{"format": "lexeme-glosses/1", "language": "dan", "revision": "<source repo commit>", "built": "2026-11-04",
 "sources": ["dan_det"], "function": ["hbo:0853", ...],
 "lexemes": {"hbo:0430": [["gud", 1705], ["guds", 532], ["guder", 166]], "hbo:0871a": [["i", 5254], ["på", 1528], ...]}}
```

- **Counted once per occurrence.** Unlike the rows above (one per method, so adding them counts an occurrence two or three times), each
  source word counts once, with the chain's final decision for it: the same one the per-verse alignments publish (span
  extension first, then the eflomal/gloss disagreement rule, then gap fill).
- **Function words included**: prefixes, the article, אֵת and the Greek article and particles, which the rows above leave out. They are
  listed in `function` (a lexeme that is a function token in at least half of its counted occurrences; since 2026-11-09, before
  that a single occurrence was enough, e.g. a Psalm heading); their forms are less reliable, because a word with no counterpart in
  the translation (אֵת) is linked to a neighbouring word.
- **Multi-word renderings** stay one form (`"guds hus"`), lowercased, words in text order, when the chain linked all the words. A
  rendering the aligner linked only in part (`drog op` linked as `op`) is counted as that part.
- **Every edition of the language** in part-alignments is pooled (its main editions: no language-model layers, no `+parts` or
  Hebrew-sourced editions); `sources` lists them by their edition id there (`eng_BSB`, not this dataset's `base_text` `BSB`; see the
  `base_text` row above).
- **Trimmed**: most frequent first, at most 8 forms per lexeme; forms seen once or under 5% of the lexeme's count are dropped, but the
  commonest form is always kept.
- Keys are the spine lexemes with their `hbo:` / `grc:` prefix, as in `lexeme`. Counts only: no positions, no verse text.
- Pin a dataset revision when you fetch it; `revision` names the commit of the source repo (github.com/bcv-commons/anaf) that built it.

## Companion reference resources (root of this dataset, small + committed)
Four small JSON files sit alongside `manifest.json` — each is knowledge our own pipeline uses internally
that can't be *derived* from the row data itself (unlike `strong`/`share` above), so it's published
outright rather than left for every consumer to rediscover independently.

| file | keyed by | directly usable on this dataset's rows? |
|---|---|---|
| `light_lexemes.json` | `lexeme` | **yes** |
| `hebrew_lexeme_strong.json` | `lexeme` | **yes** |
| `greek_morph_strong.json` | `lexeme` + source grammar code | no — needs external morphology |
| `contest_rule.json` | eflomal score + gloss match-type | no — needs per-occurrence data |

- **`light_lexemes.json`** — `{lexeme: avg_target_dominance}`, ~545 entries. Source lexemes so
  semantically broad (light verbs like Hebrew הָיָה/"to be", Greek γίνομαι/"to become"; generic nouns)
  that no single target rendering dominates in *any* language — a single-method row for one of these is
  weaker evidence than for an ordinary content word. **Directly applicable**: if `row.lexeme` is a key
  here, prefer rows that are cross-method-corroborated (see above) over trusting a lone `gloss` row.
  Computed by `cross_lang_prior.py` from cross-lingual target-dominance across every aligned language.
- **`hebrew_lexeme_strong.json`** — `{lexeme: strong}`, a small, verified override for the handful of
  Hebrew lexemes where the mechanical `strong` derivation (above) would be wrong: our spine's own
  "equivalence-canonicalization" occasionally rolls two genuinely distinct lexemes onto one bare
  Strong's number and doesn't always pick the number in wider use (verified case: `hbo:4714` "Egypt"
  mechanically derives to `H4713` "Egyptian" — wrong; this table corrects it to `H4714`, matching
  Clear-Bible gold's own usage 1,633:55). **Directly applicable**: check this table BEFORE the mechanical
  derivation; only 1 entry currently, scoped to verified cases, not a blanket table (a broad, unscoped
  sweep for this was tried and produced nonsense — see `hebrew_lexeme_strong.py`'s docstring).
- **`greek_morph_strong.json`** — `{"lemma_strong|grammar_code": traditional_strong}`. Clear-Bible's gold
  uses the *traditional* Strong's Concordance numbering for irregular Greek verbs — separate numbers per
  tense/person (εἰμί: `G2258` imperfect, `G1526` present-3pl, etc.) — while `lexeme`'s mechanical rollup
  collapses them all to one lemma number (`G1510`). This table recovers the traditional number **if**
  you have the source occurrence's own morphological parse (e.g. `V-IIA-3S`) in the same coding
  convention as `globalbibletools/data`'s `hbo+grc` source (see `greek_morph_strong.py`) — this dataset's
  rows don't carry that, so it's not self-contained, but it's the exact table our own benchmark scoring
  uses, published for anyone doing source-morphology-aware work.
- **`contest_rule.json`** — `{"score <eflomal_score> | <gloss_match_type>": "ef"|"gl"}`. An empirically
  validated (leave-one-out tested across 10 gold languages), universal rule for which method's answer to
  trust when eflomal and gloss *disagree* on the same source token. Published for transparency about what
  the chain's final decision per occurrence (`top.json` above, and the per-verse alignments) actually does — not directly runnable against this
  dataset's aggregated rows (see the table above), since both tier keys need per-occurrence values this
  dataset doesn't carry.

## Layout — why the bulk data isn't in git
```
lexeme-alignments/
  README.md                    # committed — this file
  manifest.json                 # committed — per-language metadata + content hash (the durable record)
  light_lexemes.json            # committed — see "Companion reference resources"
  hebrew_lexeme_strong.json     # committed — see "Companion reference resources"
  greek_morph_strong.json       # committed — see "Companion reference resources"
  contest_rule.json             # committed — see "Companion reference resources"
  iso=<iso>/                   # GIT-IGNORED — bulk data, published out-of-band (HF / object storage)
    data.parquet
    top.json                    # commonest renderings per lexeme (above)
```
`manifest.json` is git's small, diffable record of what exists and what it hashes to; each partition is
keyed by its `content_sha256`.

## Provenance & quality
Per-language provenance (methods present, per-method row counts, testament, counts, `hi_conf_ge_0.9`,
spine tags, content hash) lives in `manifest.json`. Every language is produced by the **same pipeline**,
validated against Clear-Bible manual gold **where it exists** — token-weighted top-1 of ~92–97%
(Strong's grain) / ~89–92% (lexeme grain — the anchor's headline; `docs/benchmark.md` in the
source repo). Languages without
usable gold (`ind`; `rus`, whose only manual reference is itself mis-aligned) run the **identical**
pipeline and are **not lower quality — simply un-cross-checked**. We do **not** stamp a verified/unverified
tier. Your confidence signal is the same for every language: the row-level `method` / `hi_conf` / `count`
(plus the derived `share` — see above). These are raw aligned counts, not hand-checked.

## Reproducibility (content-addressed)
The statistical aligner (eflomal) seeds from `/dev/urandom`, so regeneration varies ~1% run-to-run. This
is a **content-addressed release**: inputs are pinned (spine tags + each source text's `sha256`,
`config/pins/` in the source repo), and each partition is fixed by its **`content_sha256`** in `manifest.json` — that hash
*is* the identity of what was released. Consume a specific release by its hash; a rebuild won't match
byte-for-byte.

## How it is published
From the source repo, with `lexeme-aligner publish --iso <iso>` (`pipeline/scripts/publish_safe.py`; a dry run unless `--push`).
It merges the chosen languages into the manifest that is online and leaves every other language's partition untouched; the
card and the four companion files are uploaded with each push, so they cannot drift apart.

## Changes worth knowing
- 2026-12-08: `grc` (Brenton's Septuagint) rebuilt after 658 Hebrew verses, mostly in EXO, LEV, NUM, DEU and JER, were
  paired with the right Greek verse; rows of that language from before this date carry counts from wrongly paired verses.
- 2026-11-23: alignment on source word parts (see "Original-language source editions").
- 2026-11: `top.json` beside each `data.parquet`.

## Verse mapping

Hebrew and English Bibles number some Old Testament verses differently (Psalm superscriptions, 1 Chronicles 6,
Joel, Malachi, Daniel 4 and 6, ...). Source and target verses are paired with the verse-mapping tables of **TVTMS**
(Translators Versification Traditions with Methodology for Standardisation), part of STEPBible Data by Tyndale
House, Cambridge — **CC BY 4.0**, https://github.com/STEPBible/STEPBible-Data — with each edition's numbering
detected from its own text (cross-checked against bcv-commons/bibles). Source verse references follow the Hebrew
(WLC) numbering of the MACULA source text.

## License
**This catalogue is CC0-1.0.** It is *derived, factual* data — lexeme ids, Strong's rollups, alignment
counts, `share`/`hi_conf` statistics, method tags, and a de-arranged type-level list of word forms. It
does **not** reproduce the running text of any translation (no verse refs, no word order), so the
copyrightable expression of the sources is not present.

Each `surface` is nonetheless a word form from a **source translation**, and those keep their **own**
licenses. Every language's `manifest.json` entry carries a `source` **pointer**
(`provider`/`edition`/`license_url`) — follow it for the authoritative terms. Pointing to a source does
not by itself grant permission to derive from it; for any source whose terms restrict derivatives, obtain
that separately.
