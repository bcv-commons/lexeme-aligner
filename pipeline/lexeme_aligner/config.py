"""Config — every external path in ONE place, env-overridable.

This is the aligner's only coupling to its host layout. Defaults point at the repo's `pipeline/`
directory (spine.db lives there, gitignored — see config/PROVENANCE.txt); set the env vars to run
against a different spine, published bcv-commons datasets, or a spine built from STEPBible+MACULA.
See docs/history/DATA.md. Repo layout (2026-07 reorg): `publish/` (staged HF datasets), `config/` (small tracked
config/pins), `pipeline/` (this package + vendor snapshots + transient `work/`).

  ALIGNER_SPINE_DB   original-language backbone (spine_words: book,chapter,verse,idx,surface,strong,lemma,morph,is_content)
  ALIGNER_HBO_DB     per-occurrence sense sidecar (occurrence: ref,lex,stem,sp,strong,gloss,sense,sense_conf) — optional
  ALIGNER_RESOURCES  dir holding gloss priors (word_glosses/, llm_strongs_glosses/, strongs_tw.tsv, tw_articles/) — optional
  ALIGNER_OUT        experiment output dir (gitignored)
  ALIGNER_LLM_CACHE  llm_align.py's on-disk response cache (gitignored; default pipeline/work/llm-cache)
  ALIGNER_HF_CHUNK_SIZE  files per HF commit for every publish_chunked() call project-wide (default
                     200 — HF's 128/hour-per-repo commit-rate limit means fewer, bigger commits go
                     further, but very large chunks have been observed to time out on this
                     connection; lower it, e.g. 100, if a publish run starts hitting a ReadTimeout/
                     WriteTimeout — no code change needed, just re-run with the env var set)
"""
from __future__ import annotations

import os
from pathlib import Path

# _PIPELINE = pipeline/ (parent of this lexeme_aligner/ package dir) — spine.db, vendor/, work/ all
# live there. _REPO_ROOT = the actual repo root, one level further up — publish/ lives there.
_PIPELINE = Path(__file__).resolve().parent.parent
_REPO_ROOT = _PIPELINE.parent


def _p(env: str, default: Path) -> Path:
    v = os.environ.get(env)
    return Path(v) if v else default


def _first(*paths: Path) -> Path:
    """The first path that exists; the first one when none does (a clone without the sibling projects)."""
    return next((p for p in paths if p.exists()), paths[0])


# Sibling projects, read in place where they are checked out beside this repo (all optional: every reader falls back when the
# file is missing). geza = the original-language project (formerly bcv-query; sections shoresh, alim, datasets, anaf-query).
# Since 2026-12-08 its MACULA builders and databases are in datasets/macula (before: shoresh/macula).
_SIBLINGS = _REPO_ROOT.parent
GEZA_ROOT = _p("ALIGNER_GEZA_ROOT", _first(_SIBLINGS / "geza", _SIBLINGS / "bcv-query"))
GEZA_LANGUAGES_DB = _p("ALIGNER_LANGUAGES_DB", GEZA_ROOT / "resources" / "languages" / "languages.db")
GEZA_MACULA_DIR = _p("ALIGNER_GEZA_MACULA_DIR", _first(GEZA_ROOT / "datasets" / "macula", GEZA_ROOT / "shoresh" / "macula"))
AUDIO_SYNC_BB = _p("AUDIO_SYNC_BB_DIR", _SIBLINGS / "audio-sync" / "downloads" / "BB")  # audio-sync's fetched chapter cache


# The MACULA-ONLY spine (no BHSA-derived columns) since 2026-10-04. pipeline/lexeme-spine.db (the previous spine, BHSA columns included) and
# pipeline/lexeme-spine-bhsa-baseline.db are PRIVATE measurement baselines — never the source of anything published (config/PROVENANCE.txt).
SPINE_DB = _p("ALIGNER_SPINE_DB", _PIPELINE / "lexeme-spine-macula.db")  # required — lexeme-anchored (see config/PROVENANCE.txt)
# The WORD spine a parts-spine run (source_parts.py, ALIGNER_SPINE_DB = the parts spine) aligns its whole words on (run_pilot
# PARTS_HYBRID): eflomal on the parts spine aligns Hebrew words worse, so words come from a word-spine eflomal run, parts from the parts run.
WORD_SPINE_DB = _p("ALIGNER_WORD_SPINE_DB", _PIPELINE / "lexeme-spine-macula.db")
# The PARTS spine (source_parts.py: the spine with every word cut into its word-parts v1.1 parts; built, content-pinned in
# config/align_inputs.json `parts_spine`). Since 2026-11-23 (owner: switch fully to part-alignments) the source units of every chain run
# (full_chain / align-text --no-source-parts: whole words).
PARTS_SPINE_DB = _p("ALIGNER_PARTS_SPINE_DB", _PIPELINE / "lexeme-spine-macula-parts-v1.1.db")
BHSA_BASELINE_SPINE = _PIPELINE / "lexeme-spine-bhsa-baseline.db"       # A/B arm only (measure_*.py tools), with ALIGNER_SYNTAX_SOURCE=bhsa
HBO_DB = _p("ALIGNER_HBO_DB", _PIPELINE / "hbo.db")               # optional — per-occurrence sense sidecar
RESOURCES = _p("ALIGNER_RESOURCES", _PIPELINE / "vendor" / "resources")  # optional — gloss priors (bcv-commons/strongs)
OUT = _p("ALIGNER_OUT", _PIPELINE / "work" / "out")               # experiment output (gitignored, transient)
# full_chain --source-parts: the parts run's own align files (parts spine positions); OUT then gets their word view (parts_fold)
PARTS_OUT = _p("ALIGNER_PARTS_OUT", _PIPELINE / "work" / "out-parts")
# on-disk response cache for the opt-in LLM-alignment experiment (llm_align.py): keyed by a hash of the
# whole request, so re-running or re-scoring a finished cell never re-spends. Lives under work/ (gitignored).
LLM_CACHE = _p("ALIGNER_LLM_CACHE", _PIPELINE / "work" / "llm-cache")
LEX_ROOT = _p("ALIGNER_LEX_ROOT", _REPO_ROOT / "publish" / "lexeme-alignments")  # published dataset root (was aligned_lex)
# language-independent prior pack pulled from bcv-commons/prior-pack (HF, CC-BY) — read by span_extension / article_bound for lexeme POS
# and keyness. (The old `recipes` module that also read it was removed 2026-10-02.)
PRIOR_PACK = _p("ALIGNER_PRIOR_PACK", _PIPELINE / "vendor" / "prior-pack" / "prior_pack.parquet")
HF_CHUNK_SIZE = int(os.environ.get("ALIGNER_HF_CHUNK_SIZE", "200"))  # files per HF commit, project-wide
# per-edition opt-in bracket/paren text-strip decisions (usj_source.py) — see config/text_strip_rules.json
TEXT_STRIP_RULES = _p("ALIGNER_TEXT_STRIP_RULES", _REPO_ROOT / "config" / "text_strip_rules.json")


# Last-known-good DNS fallback for every aligner process (this machine's DNS goes flaky for minutes) — see dns_cache.py.
from lexeme_aligner import dns_cache as _dns_cache  # noqa: E402
_dns_cache.install()
