# lexeme-aligner — developer architecture

> **History.** Kept as written; not updated. Paths and names are those of its date (see [README.md](README.md) in this folder). Current state: [../architecture.md](../architecture.md).

**Not what you're looking for?** If you just want to *use* the published data, see the
[root README](../../README.md) and [`publish/lexeme-alignments/README.md`](../../publish/lexeme-alignments/README.md) instead —
this doc is for building, running, or extending the pipeline itself.

The "you are here" map. **Which external resources the pipeline needs, where each comes from and which step reads it:
[`docs/architecture.md`](resource-map-2026-10-21.md)** (the data structures it produces: [`docs/data-structures.md`](../data-structures.md)).
Detail lives in the companion docs: **`aligner-plan.md`** (the ensemble +
projection channels, the full spec), **`bibles-recipe-layer.md`** (target-text ingest),
**`benchmark.md`** (validation), **`data-contracts.md`** (cross-repo/service flows), **`DATA.md`**
(input/output schemas), **`publishing-principles.md`** (the lexeme-anchored, additive-union publish
design), **`llm-experiment.md`** (the opt-in, measured LLM-alignment pass — never part of the default chain).

## What this is
An **offline producer of data**, not a service. Given any Bible translation, it aligns the target
text to the **original-language backbone** (Hebrew/Greek, MACULA lexeme-anchored) and emits a
word-level interlinear + **`publish/lexeme-alignments`** (`surface → lexeme`, Strong's-bridged) per language.
Because everything keys on the backbone, aligning once also unlocks mined multilingual glosses/senses
and stopword lists (the projection channels — `aligner-plan.md`).

## Getting started

```bash
pip install -e .            # core: eflomal + numpy
pip install -e '.[ingest]'  # + usfmtc, needed to convert USFM/USX/PKF → the internal USJ format
pip install -e '.[publish]' # + pyarrow, huggingface_hub — needed to export/publish
```

**eflomal on macOS (Apple clang):** the PyPI wheel fails on `-fopenmp`. Build from source with libomp:
```bash
brew install libomp
git clone https://github.com/robertostling/eflomal && cd eflomal
# in src/Makefile: -fopenmp → "-Xpreprocessor -fopenmp -I$(brew --prefix libomp)/include"
#                  LDFLAGS  → "-lm -L$(brew --prefix libomp)/lib -lomp"
pip install Cython && pip install --no-build-isolation .
```

**One front door: `lexeme-aligner`** (`python -m lexeme_aligner …`, or the `lexeme-aligner` command after `pip install -e .`). It is a thin
dispatcher over the entry points below — every subcommand passes its remaining arguments straight through, so `<subcommand> --help` shows that
entry point's own options. The `Makefile` keeps short aliases (`make help`). Publishing to Hugging Face is always a separate, deliberate step.
```bash
lexeme-aligner run tgl                             # one language, the full chain  (= full_chain --iso tgl --clean-out)
lexeme-aligner batch --all --workers 3 --nice 10   # resumable chain over every onboarded language; also --isos a,b, --list FILE, --stale-before DATE
lexeme-aligner batch --catalog --include-dbt       # onboard catalog languages that are not done yet (onboard_catalog)
lexeme-aligner grammar all                         # article_bound -> derive_typology -> gram_struct: the grammar facts the chain reads
lexeme-aligner grammar regate --snapshot           # BEFORE a grammar rebuild; afterwards `grammar regate --before <dir>` lists the languages to re-run
lexeme-aligner publish --list-ready                # which languages are safe to publish now, and why the others are not
lexeme-aligner publish --ready-file pipeline/work/logs/publish_ready_latest.json [--push]   # dry run unless --push
lexeme-aligner status | eval … | text-strip        # coverage report | positional gold scoring | bracket/paren evidence
make new-catalog / update-language ISO=ceb / publish ISO=ceb [PUSH=1] / publish-all [PUSH=1]  # the same things as Makefile aliases
```
The chain's steps (`full_chain.py`): ingest → eflomal align → export eflomal-only (local) → gloss align (priors bootstrapped from that export) →
span extension (4b) → gap-fill → residual re-alignment (5b) → export the final union (local) → `aligned_mwe` (pooled over every edition) →
`senses_attested` (+ the UBS-keyed variant, 8b) → `compact-alignments` (one run per edition). Steps 1-3 delegate to `onboard.py`; the later steps are
individually best-effort (a failure warns and the chain continues) except the final export, which is load-bearing for everything published
downstream. The chain does not write a language's `pipeline_decisions` ledger entry; `lexeme-aligner batch` does that after each language.

**Publishing is always `publish_safe.py`** (`lexeme-aligner publish`): it merges only the selected languages into the manifest that is on Hugging Face
now, never deletes, runs a per-language preflight, guards the schema and verifies afterwards — a dry run unless `--push`. `compact-alignments` is
three repos with identical relative paths: the alignment arrays (`bcv-commons/compact-alignments`) and the optional `.meta.json` / `.extra.json`
sidecars (`compact-alignments-meta` / `-extra`). Do not publish a language while a chain for it is running.

**Measuring a change on gold:** `pipeline/scripts/tools/measure_flag.py --flag typology_fallback --langs spa,ben,asm,hin --convention-aware`
A/B-tests one span-extension flag in a private scratch folder (the live output is only read) and prints a win / wash / loss table per language;
the grammar-phase protocol it belongs to is in `internal-docs/pipeline-consolidation-plan.md` (section 5).

The older direct CLI still exists underneath and is useful for iterating on one stage without re-running
the others, or for a single edition/book:
```bash
python3 -m lexeme_aligner.run_pilot --method eflomal --ot --usj-dir <dir> --iso ind --lang-name Indonesian
# methods: gloss | stat | eflomal | gapfill | all
python3 -m lexeme_aligner.export_lex --iso ind --lang-name Indonesian
python3 -m lexeme_aligner.eval.benchmark --gold clear --iso ind --method eflomal
```
`lexeme_aligner.pipeline` (the old "one command per language, ingest through publish" driver this doc
used to lead with) was removed on 2026-10-02. The single front door is now `lexeme-aligner`
(`lexeme_aligner/cli.py`, also `python -m lexeme_aligner`), a thin dispatcher over `full_chain` and the batch,
grammar and publish entry points: `run`, `batch`, `grammar`, `publish`, `status`, `eval`, `text-strip`.

Alignment output goes to `$ALIGNER_OUT` (default `pipeline/work/out/`, gitignored):
`align_<method>_<iso>_<BOOK>.jsonl` + `report_<method>_<iso>.md`.

### Config (all env-overridable — see `config.py`)
| env | what | required? |
|---|---|---|
| `ALIGNER_SPINE_DB` | original-language backbone (`spine_words`, lexeme-anchored) | **yes** |
| `ALIGNER_HBO_DB` | per-occurrence sense sidecar | optional — sense-mining only |
| `ALIGNER_RESOURCES` | gloss priors dir (external CSVs) | optional — gloss falls back to bootstrap priors if absent |
| `ALIGNER_OUT` | experiment output dir | defaults to `pipeline/work/out/` |
| `--usj-dir` | target text as USJ (`<NN>-<BOOK>.json`) | **yes**, per run |

The **eflomal** method needs only the spine + target USJ — no glosses, no senses — the cleanest
decoupling check that the standalone core has minimal inputs. Full schemas: `DATA.md`.

## The pipeline — `full_chain.py`'s 9 steps, fronted by the Makefile
`benchmark` is the separate QA gate, run on demand, not part of the chain.

```
  backbone (spine) ─┐
                    ├─►  ALIGN (eflomal→gloss→gapfill)  ─►  EXPORT (local)  ─►  PUBLISH (deliberate, separate)
  target text (USJ)─┘                                        Parquet+manifest        HF dataset
        ▲                                                          │
        │ INGEST (pin)                                             └─►  BENCHMARK  (vs clear | lexicon gold)
  cdn.bibel.wiki PKF / helloAO JSON / DBT
```

| stage | module | in → out |
|---|---|---|
| **ingest** | `cdn_source` (PKF, Node edge) · `helloao_source` (JSON, pure Python) · `dbt_source` (Bible Brain API) · `catalog_source` (cross-source discovery/routing) | source text → pin + USJ |
| **align** | `run_pilot` + `eflomal_align` / `stat_align` / `gloss_align` / `gapfill` | spine + USJ → per-verse `align_<method>_<iso>_<BOOK>.jsonl` |
| **export** | `export_lex` | jsonl → `publish/lexeme-alignments/iso=<iso>/data.parquet` + `manifest.json` (LOCAL only — chain runs this twice: eflomal-only, then the final union) |
| **companion exports** | `export_mwe` · `senses_attested` · `compact_align` | jsonl/prior partitions → their own `publish/*` trees (LOCAL only) |
| **publish** | `publish_safe.py` (`lexeme-aligner publish`; dry run unless `--push`; merges only the selected languages into the live HF manifest) — `publish_lang.py` / `make publish-all` still exist but upload the local manifest whole | partition + manifest + companion resources + card → Hugging Face dataset — always a separate, deliberate step |
| **benchmark** | `benchmark` (`--gold clear\|lexicon`, `--method <mode>`) | scored vs a manual gold |

## The alignment methods (the ensemble)
No single method covers every language; they run as an ensemble (agreement ⇒ confidence). Detail in
`aligner-plan.md`.
- **statistical** — **eflomal** (`eflomal_align`, HMM distortion) needs only parallel text + the
  backbone → works for any language, no LLM/encoder. **The universal spine and the workhorse.** IBM-1
  (`stat_align`, pure Python) exists as a lighter fallback.
- **gloss-anchored** (`gloss_align`, $0) — match target tokens against known per-Strong's glosses.
  Precise but dictionary-bounded; bootstraps its own priors from this language's *own* `eflomal` output
  when no external gloss CSVs are supplied (`bootstrap_priors`). Tags semantically **light** source
  lexemes (light verbs, generic nouns — `cross_lang_prior.build_light_lexemes`) so their gloss calls
  don't outvote eflomal on exactly the class of word where a dictionary approach is least reliable
  (`compact_align`'s contest resolution reads this tag — see below).
- **gapfill** (`gapfill_align`, `gapfill.py`) — model-free gap-filling for tokens neither eflomal nor
  gloss aligned. No target-language model — works for any language, same as eflomal/gloss. A neural
  (LaBSE/bge-m3) approach was tried and retired: measured ~7.5% target-selection contribution on its
  best-case language, zero on languages without encoder coverage — most of the actual target population.
  Priors, all extracted algorithmically from the taken pool (no external model):
  strong-rollup back-off · cross-edition vocab (a sibling pooled edition's known rendering) · name
  transliteration · grammatical (bootstrapped target-POS) · cross-lingual span extension
  (`cross_lang_prior`) · BHSA phrase-syntax (OT-only, `phrase_id`/`function`/`rela` — a gap token anchors
  to an already-aligned phrase-mate, within-phrase directly or, failing that, to the nearest adjacent
  covered phrase via a learned cross-phrase function-order table) · a self-training second pass (the
  first pass's own fills enrich the taken pool for the residual gaps). The phrase mechanism is
  **confidence-gated per language**: gold-validated as a precision CLIFF, not a slope (languages whose
  learned construct-order sits within ~0.01 of a coin-flip score near-zero; every language at ≥0.20
  deviation scores double-digit) — below that gate the whole phrase prior is disabled for that language,
  not just its direction default. A morphology (number/gender) tie-break was built and gold-validated as
  a genuine no-op — kept as documented inert code, not ripped out (see `gapfill_align.py`). All of this
  stays sub-hi_conf (score 0.75) except strong/name/cross-edition hi-conf fills (0.9) — additive coverage
  on otherwise-zero tokens, never out-voting eflomal/gloss.
- **merge** (the retired `merge_align.py`, removed 2026-10-04 — git history; `compact_align` now owns the contest) — a single-best-answer-per-token derived view.
  When eflomal and gloss disagree, `contest_rule.json` (empirically validated, leave-one-out tested
  across 10 gold languages) decides the winner. Lossy by design — drops valid alternatives — so it's a
  convenience regenerable from the union, never the published source of truth
  (`publishing-principles.md` §5).

## Canonical internal format: USJ
**USJ is the format-agnostic seam.** Every source (PKF, helloAO JSON, eBible USFM/USX) is converted to
USJ on ingest; everything downstream of USJ (align, export, publish, benchmark) is source-, format-,
and language-agnostic. Adding a source = adding one adapter that emits USJ.

## The anchor: lexeme, Strong's is the bridge
Everything keys on the **MACULA lexeme** (`hbo:0430`, `grc:2316` — lang + augmented-Strong's), the
precise dictionary unit. Bare **Strong's** is coarser (it conflates homonyms and sense-splits — one
Strong's rolls up several lexemes), so it's derived as a **bridge**, never the anchor — and, since it's
a pure function of `lexeme`, it isn't even stored in the published data (see
`publish/lexeme-alignments/README.md`'s derivation note). `hebrew_source` reads `lexeme` from the spine when
present, else derives `<paddedStrong>|<lemma>` — so the pipeline works either way.

Two small, narrowly-scoped correction tables exist for cases the mechanical Strong's derivation gets
wrong (both `benchmark.py`-side only — see `greek_morph_strong.py` and `hebrew_lexeme_strong.py`'s
docstrings for the full story, and `publish/lexeme-alignments/README.md` for how a consumer can use them):
- **`greek_morph_strong.json`** — Clear-Bible's gold uses tense/case-specific traditional Strong's
  numbers for irregular Greek verbs (εἰμί etc.); our lemma-level rollup collapses them to one number.
  Derived from source morphology, independent of any target language.
- **`hebrew_lexeme_strong.json`** — a handful of verified cases where the spine's own bare-Strong's
  rollup merges two genuinely distinct lexemes and picks the minority-usage direction.

## Data model
| artifact | role | source | schema |
|---|---|---|---|
| **spine** (`lexeme-spine.db`) | original-language backbone | shoresh (pinned, MACULA-based) | `spine_words(book,chapter,verse,idx,surface,lexeme,strong,lemma,morph,is_content,gloss,role)` |
| **target USJ** | the translation to align | CDN/helloAO (pinned) | one `<NN>-<BOOK>.json`, USJ 3.0 |
| **lexeme-alignments** | the published product | this repo | `surface, lexeme, method, base_text, count, hi_conf` (`strong`/`share` are derived, not stored) |
| **canonical ordinal index** + per-language compact array | maximum-compact per-verse companion to lexeme-alignments (type-level, can't reconstruct one verse's alignment) — one shared flat `["BOOK C:V", ...]` index + a position-parallel per-language array of `"srcOrd:span ..."` strings | this repo (`compact_align.py`) | see `../docs/compact-alignments.md` |

Full schemas in `DATA.md`.

## Reproducibility — content-addressed
eflomal seeds from `/dev/urandom` (non-deterministic by design; no seed knob). So we don't promise
byte-reproducible rebuilds: **inputs are pinned** (spine tags + each text's `sha256`), and each
published partition's **`content_sha256`** in `manifest.json` *is* the release identity. A re-run
yields a new, equally-valid partition with a new hash (~1% drift). See `publish/lexeme-alignments/README.md`.

## Key design decisions (and why)
- **USJ seam** — one format layer; sources are pluggable adapters.
- **Source pinning (recipe layer)** — text stays at origin; we pin version + `sha256`, never cache the
  text. Rebuild re-fetches + verifies. See `bibles-recipe-layer.md`.
- **Content-addressed releases** — stochastic aligner ⇒ pin inputs + the output hash, not the process.
- **Lexeme-anchored, additive-union publishing** — never merge methods/editions away; carry provenance
  on every row. See `publishing-principles.md`.
- **Benchmark-side-only correctness fixes** — the Strong's correction tables above only affect
  `benchmark.py`'s scoring, never the published `strong`/`lexeme` fields — a documented, narrow scope
  rather than silently changing what ships.
- **CC0 catalogue + license pointers** — our derived data is CC0; each `surface`'s source translation
  keeps its own license, linked (never copied) in the manifest `source` block.
- **Multi-source, prefer no-Node** — helloAO (pure Python) before PKF (Node edge), per the recipe layer.
- **Cross-repo via pinned artifacts, not code/services** — see `data-contracts.md`; keeps this repo
  standalone and avoids double implementations of the backbone logic.

## Module map
**Core pipeline:** `config` (paths) · `refs` (BBCCCVVV + `BOOK_NUMBERS`, vendored) · `usj_source` ·
`hebrew_source` (spine + optional hbo.db; NT→G/OT→H) · `gloss_priors` · `bootstrap_priors` ·
`gloss_align` · `stat_align` · `eflomal_align` · `gapfill_align` · `gapfill` ·
`run_pilot` (runner + report) · `export_lex` (→ Parquet + manifest).

**Ingest:** `cdn_source` (PKF) · `helloao_source` (JSON) · `dbt_source` (Bible Brain API, needs
`BIBLE_API_KEY`) · `catalog_source` (cross-source discovery) · `pipeline/pkf2usfm/` (the one Node edge,
Proskomma PKF→USFM).

**Onboarding-at-scale (the current entry point, fronted by the `Makefile`):** `onboard.py` (single
language: ingest every edition, align, export one pooled partition, stops before publish) ·
`onboard_batch.py` (hand-curated spec list, resumable) · `onboard_catalog.py` (full ~1,876-language
catalog walk) · `full_chain.py` (the 9-step orchestrator both `new-language` and the batch paths call)
· `pipeline/scripts/{status,publish_lang,publish_safe,clean_out*}.py` (ops scripts).

**Benchmark & correctness:** `benchmark` (clear|lexicon golds) · `greek_morph_strong` ·
`hebrew_lexeme_strong` · `cross_lang_prior` (span profile + light-lexeme detection) ·
`target_stopwords` · `target_morph`.

**Other published exports:** `export_mwe` (multi-word expressions) · `export_stopwords` ·
`export_morph` · `compact_align` (canonical ordinal index + per-language compact array, see
`../docs/compact-alignments.md`).

**Gap-fill quality R&D (BHSA phrase syntax, OT-only):** `constituent_order`
(per-language word-order typology profile vs Hebrew, `config/constituent_order/`) · `score_gapfill` (the honest
gap-fill metric — of the tokens eflomal+gloss both missed, how many did gapfill fill correctly, by
prior).

**Occurrence-alignment research (separate from the main pipeline)** — `gbt_align` / `gbt_fetch` (globalbibletools/data).
The first-generation extractors `bsb_align` / `bsb_fetch`, `clear_align` and `occurrence_union` were removed on 2026-10-02; the gold sources are now
`gold_to_fullalign`, `bsb_tables`, `door43_*`, `sword_source` and `helfi_source`.

**Vendored/misc:** `versification` (KJV-standard verse mapping).
