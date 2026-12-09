"""Maximum-compact per-verse alignment format — the token-level companion to `lexeme-alignments`
(which is aggregated/type-level and can't reconstruct what happened in any one verse).

Two artifacts:
  1. The CANONICAL ORDINAL INDEX — published ONCE, shared by every language: a flat array where
     index i -> "BOOK C:V" (raw spine verse order, OT_BOOKS then NT_BOOKS, EVERY verse incl. ones
     with zero content lexemes — so the index never has to change shape and any language's array is
     always the same length / same meaning at each position). Reverse lookup (ref -> ordinal) is
     NOT published — trivially derived client-side (`{ref: i for i, ref in enumerate(index)}`), and
     shipping it would just duplicate every "BOOK C:V" string a second time for free.
  2. Per-LANGUAGE compact array — same length as the index, position-parallel. Each entry is a
     string "srcOrd:span srcOrd:span ..." where srcOrd is the 0-based ordinal among that verse's
     CONTENT lexemes only (in spine order — an unaligned lexeme's ordinal is simply absent, no null
     padding) and span is a target-token-index single int / contiguous "a-b" range / scattered
     "a,b,c" list. A verse with no aligned content lexeme (or no target text at all) is "".

     Uses run_pilot.pooled_verse_groups() — the SAME range-pooling + idx-renumbering logic
     build_corpus()/gapfill.py use — so a PKF-style "M-N" range's ANCHOR verse's string covers every
     content lexeme in the WHOLE pooled range (ordinals span the group), and non-anchor member
     verses are "" (their translation lives in the anchor's combined block, not a real gap).

     Alignment source = the ADDITIVE UNION of eflomal+gloss+gapfill jsonl (align_files.tag_files,
     exact-tag matched — see the 2026-07-24 sibling-tag glob bug), same "what's actually aligned"
     definition used throughout this session's reverse-check work.

    python3 -m lexeme_aligner.compact_align --build-index --out resources/canonical_index/whole_bible.json
    python3 -m lexeme_aligner.compact_align --iso ind --index resources/canonical_index/whole_bible.json \\
        --out out/compact_ind.json
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from lexeme_aligner import takedown
from lexeme_aligner import text_fingerprint as tf
from lexeme_aligner.align_files import tag_files
from lexeme_aligner.config import OUT
from lexeme_aligner.hebrew_source import HebrewSource
from lexeme_aligner.run_pilot import NT_BOOKS, OT_BOOKS, _BOOK_FILE_NUM, pooled_verse_groups
from lexeme_aligner.manifest_io import update_json
from lexeme_aligner.usj_source import (TOKENIZER_VERSION, read_verse_ranges, remap_clean_to_raw,
                                       _rules_for, annotation_spans, _token_spans, tokenize)
from lexeme_aligner.reverse_align_check import load_lexeme_vocab_scored
from lexeme_aligner.versification import (edition_nt_variants, edition_ot_variants, edition_scheme, remapper, verse_map,
                                          verse_map_name)

ALL_BOOKS = OT_BOOKS + NT_BOOKS
METHODS = ("eflomal", "gloss", "gapfill")
# `residual` (residual_align.py) is NOT in METHODS. It reaches source tokens the three above left with
# nothing — 93-96% of them, against gap-fill's 13-30% — but at 23-27% gold precision against a file
# that is otherwise 70-90%. Merging it into the main array would dilute every consumer silently, so it
# ships as a SEPARATE OPT-IN LAYER instead: `<BOOK>_<hash>.extra.json`, same string format, same
# ordinals. Consequences that make this the better shape:
#   * every existing per-book file stays BYTE-IDENTICAL — no republish churn across 49,476 files;
#   * a consumer who ignores the layer keeps today's exact semantics AND today's precision;
#   * merging is string concatenation per verse — no new parser, no tokenizer_version change;
#   * the layer is honestly what it is: a second, weaker alignment pass, not metadata about the first.
# Merge rule for clients: if an ordinal already appears in the base entry, the BASE WINS.
LAYER_METHODS = ("residual",)

CONTEST_RULE = Path("config/contest_rule.json")
_AGREE_SCORE = 0.97          # >=2 methods produce the same span -> hi-conf (>= export_lex _HI_SCORE 0.9)


def _merge_norm(target: str | None) -> str:
    """Comparison form of a produced target string (two methods "agree" when these are equal)."""
    return (target or "").strip().lower()


def _merge_tier(mode: str, p: dict) -> str:
    """The confidence tier a pair belongs to inside its method — the key config/contest_rule.json is written in (contest_rule.py imports this)."""
    if mode == "eflomal":
        return f"score {p.get('score')}"
    if mode == "gloss":
        return p.get("method", "?")
    if mode == "gapfill":
        return p.get("prior", "?")                          # 'strong' or 'name'
    return "all"


# One character per aligned token in the `.method.json` sidecar. Case carries the method's OWN
# high-confidence tier — free, and it is the exact input the contest rule keys on:
#   e/E = eflomal at score 0.6 / 0.9      g/G = gloss weak (head,fuzzy,prefix,multi) / strong (exact,stem)
#   f   = gapfill (already gated to the strong/name priors)      r = residual (opt-in layer)
#   x   = spanext (opt-in layer, like residual — see LAYER_METHODS/build_layer's docstring for why)
#   w   = function_rule (function tokens only; written only where it differs from the chain, else the chain's char + one more `conf`)
_METHOD_CHAR = {"eflomal": "e", "gloss": "g", "gapfill": "f", "residual": "r", "stat": "s", "llm": "l",
               "spanext": "x", "fnrule": "w"}
SIDECAR_CHANNELS = ("method", "conf", "contested", "bonus", "rule", "rend", "parts")
# "fn" (2026-11-29, make-tanakh-research's request) — sparse, srcOrd:a|d|f, the function-word window rule's (function_rule.py) verdict
# on a linked unit: a = it gave the same link as the chain (the chain's pair kept), d = it gave a different link and won (the chain's is
# in `contested`), f = it linked a unit the chain left unlinked. Written by build_compact into `side`, published in part-alignments
# only (compact is frozen: its meta files keep the seven channels above).
FN_CHANNEL = "fn"
# "parts" (2026-10-28) — sparse, srcOrd:tok.part[,tok.part ...], for an edition aligned by PARTS (target_parts.py): which part of
# each linked token the source word went to, numbered as the edition's pinned part analysis numbers them (manifest `parts`). A
# token linked whole is written bare (`tok`). Only entries where at least one token is linked through a part are listed.
# "rule" (2026-09-28) — sparse, srcOrd:label[+label], the SPECIFIC named mechanism (span_extension's own
# `prior` tag, e.g. "possessor_after"/"name_after"/"struct_before", or gapfill's own bare prior label
# like "strong"/"name"/"phrase") that produced/widened a position whose `method` char is 'x' or 'f' —
# `method` only says WHICH STAGE won (spanext/gapfill), not which of that stage's several internal
# mechanisms did. `config/pipeline_decisions.json` (a separate, per-LANGUAGE companion file, NOT
# per-position) is the complementary piece: it says whether/why a given mechanism was enabled for this
# language at all. See pipeline_decisions.py's own module docstring for the full relationship.
_RULE_PREFIX = "spanext_"
_GLOSS_STRONG = {"exact", "stem"}


def load_contest_rule(path: Path = CONTEST_RULE) -> dict:
    """{(eflomal_tier, gloss_tier): 'ef'|'gl'} — the LOO-validated universal disagreement rule.

    Same file and same shape merge_align.load_contest_rule reads. Missing file -> {} -> the caller
    falls back to plain method priority, i.e. exactly the pre-2026-09 behaviour."""
    p = Path(path)
    if not p.exists():
        return {}
    return {tuple(k.split(" | ")): v for k, v in json.loads(p.read_text(encoding="utf-8")).items()}


def _rule_label(prior: str | None, raw_idx_of: list[int] | None = None) -> str | None:
    """span_extension's own `prior` field is `"spanext_<label>_<direction>:<clean_text_position>"`,
    possibly two joined with `+` (a leading AND a trailing extension on the same occurrence — at most
    one per direction). Strips the redundant `spanext_` prefix (the `rule` CHANNEL NAME already scopes
    it to "a named mechanism fired here") and, the 2026-09-28 REVERSIBILITY addition, remaps the
    embedded position from span_extension's own clean-text coordinates to the RAW-text coordinates
    this file's main array publishes in (via `raw_idx_of`, the same per-verse mapping `build_compact`
    already computes for the main span itself) — so the published position lines up with the
    positions in the compact string, and a client can compute `original_span = published_span -
    {every position named here}` to fully undo the fold, no extra data needed. If a position can't be
    remapped (e.g. `raw_idx_of` wasn't given), the label is kept but its position is dropped rather
    than publish a clean-text index in a raw-text array, which would silently point at the wrong word.
    gapfill's own prior labels (`"strong"`/`"name"`/`"phrase"`/...) carry no `:position` at all — there
    is no more primitive span to revert to (gapfill fills a total gap, it doesn't widen one) — and pass
    through unchanged."""
    if not prior:
        return None
    parts = []
    for lbl in prior.split("+"):
        if lbl.startswith(_RULE_PREFIX):
            lbl = lbl[len(_RULE_PREFIX):]
        if ":" in lbl:
            name, clean_pos_str = lbl.rsplit(":", 1)
            clean_pos = int(clean_pos_str)
            if raw_idx_of and 0 <= clean_pos < len(raw_idx_of) and raw_idx_of[clean_pos] >= 0:
                parts.append(f"{name}:{raw_idx_of[clean_pos]}")
            else:
                parts.append(name)
        else:
            parts.append(lbl)
    return "+".join(parts)


def _method_char(pair: dict) -> str:
    m = pair.get("_method", "")
    ch = _METHOD_CHAR.get(m, "?")
    if m == "eflomal" and (pair.get("score") or 0) >= 0.9:
        return ch.upper()
    if m == "gloss" and pair.get("method") in _GLOSS_STRONG:
        return ch.upper()
    return ch

_SCHEMA = ["_index/<BOOK>.json = [\"BOOK C:V\", ...] — shared verse-ref index, published once per book",
          "<iso[0]>/<iso>/<edition>/<BOOK>_<hash>.json = [\"srcOrd:span ...\", ...] — position-parallel "
          "to that book's _index/<BOOK>.json; hash = the book's text fingerprint (TEXT FINGERPRINT paragraph)",
          "span punctuation is a CONFIDENCE signal, free to use: '-' is a contiguous range, ',' a "
          "scattered one, and a scattered span is measurably weaker — with span length held constant at "
          "2, token precision against Clear gold is eng 62.3% scattered vs 84.5% contiguous, hin 64.0 vs "
          "82.5. Filter on it if you need precision over coverage. (Russian, which Grambank codes "
          "GB026=1 for legitimate discontinuity, shows no such gap — so this is a strong default, not a "
          "universal law.)",
          "<BOOK>_<hash>.meta.json = OPTIONAL provenance sidecar, {\"method\":[...], \"conf\":[...], "
          "\"contested\":[...], \"bonus\":[...]}. Every array is position-parallel to the same "
          "book_index as the alignment file. method/conf are DENSE — one character per aligned token, "
          "in the same order as that verse's compact entry, so character i describes the i-th "
          "'srcOrd:span' of the alignment string. method: e/E = eflomal at score 0.6/0.9, g/G = gloss "
          "weak/strong (exact,stem), f = gapfill, r = residual. conf: how many methods produced that "
          "identical span ('1'..'9'); NOT A GUARANTEE — agreement's availability depends on how many "
          "methods happened to work for a language, so it ranks well WITHIN an edition and must not be "
          "compared as an absolute across editions. contested is SPARSE — the positions where eflomal "
          "and gloss proposed DIFFERENT spans and the rule picked one, as 'srcOrd:method:span' naming "
          "the LOSER (the winner is in the alignment file at the same srcOrd), space-separated, '' "
          "where nothing was contested. That is the only place a discarded alternative survives for a "
          "CONTESTED position; everything else is a winner-take-all projection. bonus is SPARSE — "
          "'srcOrd:span:count:pct' for a word found inside a `[...]`/`(...)` annotation span in this "
          "verse's RAW text that the corpus-wide vocabulary (lexeme-alignments) independently attests "
          "as a real rendering of that srcOrd's lexeme: count is the raw corpus-wide occurrence count, "
          "pct its corpus-wide share of that word's renderings (0-100) — UNFILTERED, apply your own "
          "threshold. srcOrd here is ALWAYS a gap in the main alignment file (annotation text never "
          "wins a slot there, even when eflomal/gloss/gapfill's own decode landed on it — see "
          "build_compact's docstring), so a bonus entry only ever ADDS information, never contests one.",
          "rule is SPARSE — 'srcOrd:label[+label]' for a position whose winning method (x=spanext, "
          "f=gapfill) recorded which SPECIFIC named mechanism produced/widened it (e.g. 'possessor_after', "
          "'name_after', 'struct_before', or gapfill's own 'strong'/'name'/'phrase'); '' where the "
          "winning method didn't record one (plain eflomal/gloss/residual never do). REVERSIBLE fold "
          "(2026-09-28): a spanext label always carries the WIDENED position too, 'label:targetIdx' "
          "(e.g. 'possessor_after:48'), in this array's own RAW-text coordinates — a client who wants "
          "the pre-extension (un-folded) span computes `published_span - {every :targetIdx named here}` "
          "and needs nothing else (no second lookup, no separate schema): e.g. main-array '10:47-48' + "
          "rule '10:name_after:48' reverts to the original eflomal/gloss span {47}. A double-sided "
          "extension (one leading, one trailing — at most one per side) lists both, '+'-joined, each "
          "with its own position. gapfill's own bare labels ('strong'/'name'/...) carry no position at "
          "all — a gapfill fill has no more primitive span to revert TO, it filled a total gap, so "
          "'reverting' it just means dropping the position back to unaligned, which method='f' alone "
          "already tells a client without needing rule at all. method/conf/rule "
          "together answer 'what produced this span, and specifically how' at the PER-POSITION level; "
          "config/pipeline_decisions.json (a separate, per-LANGUAGE, catalog-wide companion file, "
          "published alongside every dataset) answers the complementary question — whether/why that "
          "named mechanism was enabled for this language at all, with its own source attribution "
          "(Grambank / gram_struct fallback / self-derived). See pipeline_decisions.py's module "
          "docstring for the full three-layer relationship (method -> rule -> pipeline_decisions.json). "
          "LOOKUP: pipeline_decisions.json is keyed by the bare published iso — the SAME `<iso>` "
          "segment already in this file's own path (`<iso[0]>/<iso>/<edition>/...`) and in the "
          "manifest's own nesting (`languages.<iso>.editions.<edition>`), so no separate pointer field "
          "is published per edition — you already have the key. This also covers a fact NOT visible "
          "anywhere in this per-position sidecar at all: target-side stemming (`target_normalization` "
          "in pipeline_decisions.json) is a per-LANGUAGE eflomal-training setting, constant across every "
          "position in an edition's alignment, so it is never represented as a per-token `method`/`rule` "
          "entry — look it up in pipeline_decisions.json[iso], not here.",
          "FULL ALIGNMENTS (since 2026-10): for editions that also have a hand-made layer, the .meta.json carries the statistical "
          "full alignment in extra keys fn / wp / fp / wx / rows / off (every row of every method, function words included), "
          "decoded with <edition>/_layer.json in the meta repo; every existing key and the main array keep their meaning. "
          "Hand-made layers are in bcv-commons/full-alignments-manual and -manual-sa (layer id <edition>+manual+<source>, same "
          "paths and _index/). Format: the full-alignments-manual card, 'File format'.",
          "tokenizer_version = the tokenization these target positions are indexed against. Target words "
          "are addressed by POSITION in the verse's own tokenized text, so a consumer MUST reproduce that "
          "exact tokenization — the file-name fingerprint is computed WITH the tokenizer, so a different tokenizer "
          "finds no file rather than a wrong one, but check the version anyway. Use the published tokenize.js (bcv-commons/bibles "
          "verse-text, the same code the producer runs) or match it exactly; if your "
          "implementation declares a different version, REFUSE TO DECODE rather than silently resolve "
          "positions to the wrong words.",
          "SIDECAR REPOS (since 2026-10-02): the optional <BOOK>_<hash>.meta.json and <BOOK>_<hash>.extra.json files are published in "
          "their own repos, bcv-commons/compact-alignments-meta and bcv-commons/compact-alignments-extra, under the IDENTICAL relative "
          "path <iso[0]>/<iso>/<edition>/ (with the optional _fingerprints.txt map in the meta repo). The alignment arrays, _index/, manifest.json, tokenize.js and text_fingerprint.mjs stay in this repo.",
          "parts (meta sidecar, since 2026-10-28) is SPARSE and present only for editions aligned by word PARTS (prefixes, stem, "
          "tone, suffixes): 'srcOrd:tok.part[,tok.part ...]' for an entry whose source word was linked to part(s) of target tokens, "
          "space-separated; tok is the raw target token position (as in the main span), part the part's number within that token, "
          "a token linked whole is written bare. The parts are not published as text: the edition's manifest entry `parts` pins how "
          "to reproduce them (the part analysis or segmenter, its version and sha256, and the numbering rule, e.g. the segmenter's "
          "split of the WRITTEN token, bcv-commons/bibles tokenize_written, part = its list index). An entry not listed is linked by "
          "whole tokens. MARKED EDITIONS: a special alignment of an edition is published as its own edition with a mark after the "
          "iso, beside the edition's own: `<iso>-m_<rest>` = morphed (aligned by word parts), e.g. kvg_wbt and kvg-m_wbt.",
          "rend (meta sidecar, since 2026-10) is DENSE like method/conf but space-separated: one integer per aligned entry, in "
          "the same order as that verse's 'srcOrd:span' parts. It is the n-th DISTINCT rendering of that entry's lexeme in THIS "
          "edition, numbered by first appearance in canonical order (books, verses, entries in order); a rendering = the aligned "
          "raw target words, case-folded, with the language's target-stopwords removed (exact match against the published "
          "target-stopwords list; if every word is a stopword the original rendering is kept), joined by one space. The edition's "
          "manifest entry records `rend_stopwords` = sha256 of the list used (null = none, nothing dropped). Ids are comparable only "
          "within one edition and one lexeme (e.g. to split a lexeme's occurrences by how this translation renders them) and "
          "carry no text.",
          "VERSIFICATION (since 2026-10): arrays are keyed by SPINE verse (_index refs; Hebrew/WLC numbering in the OT). Each "
          "edition's manifest entry carries `versification` (a bcv-commons/bibles scheme code: eng, org, orgw, catm, lxx, vul, rso), "
          "and _index/_versification_<scheme>.json maps every spine verse whose target verse differs to the target ref (identity "
          "elsewhere; 'C:title' = a verse that scheme leaves unnumbered, e.g. a Psalm superscription, which then has no target "
          "words). Read a span's target words from the MAPPED target verse: spine 'PSA 3:2' -> English 'PSA 3:1'. Mapping "
          "authority: TVTMS (STEPBible Data, CC BY 4.0).",
          "NT VERSIFICATION (since 2026-10-12): New Testament numbering differs per edition in a few chapters. Each edition's manifest "
          "entry carries `versification_nt` (bcv-commons/bibles nt-variants.json names, e.g. [\"3JN1-14\", \"REV12-17\"]; [] = eng.vrs NT "
          "numbering) and `verse_map`, the _index file to use for THAT edition: _versification_<scheme>.json, or "
          "_versification_<scheme>+<variant>....json when it has variants. The spine's NT (Nestle 1904) numbers 2CO 13 with 13 verses "
          "and ACT 19 with 40, so the plain scheme files now also carry NT rows (spine 2CO 13:13 -> English 13:14). Where one spine "
          "verse covers two target verses (spine 2CO 13:12 = English 13:12-13) the span is read from the FIRST.",
          "OT BLOCK VARIANTS (since 2026-10-16): a few Old Testament blocks are laid out differently by editions of the same scheme "
          "(Job 38-41: five layouts; Ecclesiastes 11-12; Hosea 13-14). An edition whose layout moves verses there carries "
          "`versification_ot` in its manifest entry (bcv-commons/bibles ot-variants.json names of the blocks whose layout differs from "
          "its scheme's map, e.g. [\"ECC-lsg\", \"HOS-eng\"]; absent = the scheme's own layout), and its `verse_map` file name lists them before the NT variants "
          "(_versification_orgw+ECC-lsg+HOS-eng+JOB-lsg.json). The map file already applies them; nothing else changes.",
          "FUNCTION-WORD INDEX (since 2026-10): _index/<BOOK>_fn.json = {\"BOOK C:V\": [lexeme, ...]} has the same key order as "
          "_index/<BOOK>_lexemes.json and lists each verse's source tokens that have NO srcOrd slot (articles, prepositions, "
          "conjunctions, suffix pronouns, particles) in source order; the list position is the token's fnOrd. A token without a "
          "lexeme is ''. Nothing in the alignment arrays uses fnOrd; it is the source side for layers that align function words. "
          "Stamped in _index/_source.json as fn_sha256 per book.",
          "SOURCE TOKEN KEYS (since 2026-10): _index/<BOOK>_keys.json and _index/<BOOK>_fn_keys.json = {\"BOOK C:V\": [key, ...]} are "
          "position-parallel to _lexemes.json and _fn.json: entry k of a verse is the MACULA node key of the srcOrd k (resp. fnOrd k) "
          "token (12 digits BBCCCVVVWWWM for Hebrew, 11 for Greek; a merged token holding two nodes lists both joined by '+'). "
          "Stamped in _index/_source.json as keys_sha256 / fn_keys_sha256.",
          "REND SCOPE (since 2026-10): an edition under a takedown rule (config/takedown.json) has `rend_scope` in its manifest entry: "
          "'eflomal' = entries another stage added carry 0 (withheld, no id taken), 'none' = no rend array; no rend_scope = every entry has "
          "an id. rend is published for compact alignments only, never for full-alignment layers.",
          "TEXT FINGERPRINT (text_fp_version 1, since 2026-10): <hash> in <BOOK>_<hash>.json is the first 8 hex characters of the book's "
          "text fingerprint, computed from the edition's own text in its own verse numbering: tokenize each verse (tokenize.js); a verse "
          "line is '<verse>:<tokens joined by one space>' (verses with no tokens are left out, a bridged verse counts under its first "
          "number); a chapter fingerprint is SHA-256 of its verse lines joined by '\\n'; the book fingerprint is SHA-256 of the lines "
          "'<chapter>:<chapter fingerprint>' joined by '\\n'. Reference implementation: text_fingerprint.mjs (with tokenize.js; "
          "bcv-commons/bibles verse-text). Have text, want its alignment: compute the fingerprint and fetch <BOOK>_<hash>.json; no file = "
          "no alignment for exactly that text. Older versions of a book stay published under their own fingerprints. OPTIONAL map in the "
          "meta repo: <iso[0]>/<iso>/<edition>/_fingerprints.txt, one line per book for the LATEST version: book, hash, the date that "
          "version was built, then the first 5 hex characters of each chapter fingerprint in chapter order ('n:xxxxx' where the "
          "chapter sequence breaks) — compare your own chapter fingerprints with it to find where your text differs."]


_STOPWORD_DIR = Path("publish/target-stopwords")


def load_rend_stopwords(iso: str, root: Path | None = None) -> tuple[frozenset[str], str | None]:
    """(case-folded stopwords, sha256 of the list file) of the language's PUBLISHED target-stopwords list, or
    (frozenset(), None) when the language has none (nothing is dropped then)."""
    fp = (root or _STOPWORD_DIR) / f"{iso}.txt"
    if not fp.exists():
        return frozenset(), None
    data = fp.read_bytes()
    words = frozenset(w.strip().casefold() for w in data.decode("utf-8").splitlines() if w.strip())
    return words, hashlib.sha256(data).hexdigest()


def rend_entry(scope: str, char: str, rend_ids: dict, lexeme: str, raw_toks: list[str], positions: list[int],
               stopwords: frozenset[str]) -> str | None:
    """What one aligned entry contributes to the `rend` array under the edition's takedown scope (takedown.rend_scope): the id,
    `"0"` for an entry withheld because another stage than eflomal produced it (scope 'eflomal'), or None when the edition
    carries no rend channel (scope 'none'). A withheld entry does not take an id, so the numbering reveals nothing about it."""
    if scope == "none":
        return None
    if scope == "eflomal" and char not in ("e", "E"):
        return "0"
    return str(rend_id(rend_ids, lexeme, raw_toks, positions, stopwords))


def rend_id(rend_ids: dict[str, dict[str, int]], lexeme: str, raw_toks: list[str], positions: list[int],
            stopwords: frozenset[str] = frozenset()) -> int:
    """The `rend` id of one aligned entry: n-th distinct rendering of `lexeme` in this edition, numbered by first
    appearance — `rend_ids` is the edition-wide state, passed in canonical order. A rendering = the aligned raw target
    words, case-folded, with the language's target-stopwords removed (exact match; if EVERY word is a stopword the
    original rendering is kept), joined by one space — bcv-query's measured recommendation (2026-10-06): it keeps
    "the spirit", "spirit" and "his spirit" together, where plain numbering gave them three ids."""
    words = [raw_toks[m].casefold() for m in positions if m < len(raw_toks)]
    kept = [w for w in words if w not in stopwords] or words
    surface = " ".join(kept)
    ids = rend_ids.setdefault(lexeme, {})
    return ids.setdefault(surface, len(ids) + 1)


PAIRS_CHANNEL = "pairs"      # part-alignments only (2026-12-02): dense like `rend`, one integer per aligned entry
LEXN_CHANNEL = "lexn"        # part-alignments only (2026-12-03, owner): beside `pairs`, the lexeme's aligned entries in the build
DOM_CHANNEL = "dom"          # part-alignments only (2026-12-03, owner): 1 = the entry's pair is its lexeme's dominant pair
PAIR_TRUST_DEFAULT = {"min_links": 2, "min_share": 0.5}   # dominant = links >= min_links and share >= min_share; a family file's
                                                          # `pair_trust` (config/split_families/<family>.json) overrides it


CONCEPTS_ENV = "ALIGNER_PAIR_CONCEPTS"   # local trial (2026-12-03, make-tanakh-research's pair_trust_concept_v1): a parquet with
                                         # part_id + concept (bcv-query's NT concept labels); unset = lexeme keys as published


def load_concepts(path: str | None = None) -> dict[str, str]:
    """part_id -> concept from $ALIGNER_PAIR_CONCEPTS (or `path`); {} when unset. Only for the trust keys (pairs / lexn / dom)."""
    path = path or os.environ.get(CONCEPTS_ENV)
    if not path:
        return {}
    import pyarrow.parquet as pq
    return {r["part_id"]: r["concept"] for r in pq.read_table(path, columns=["part_id", "concept"]).to_pylist() if r["concept"]}


def trust_lexeme(lexeme: str, keys: list[str] | None, concepts: dict[str, str]) -> str:
    """The source side of a pair for pairs / lexn / dom: the lexeme, or `lexeme#concept` where one of the unit's part ids carries a
    concept label (a contested lemma's renderings split by concept instead of looking like scatter)."""
    for k in keys or ():
        c = concepts.get(k)
        if c:
            return f"{lexeme}#{c}"
    return lexeme


def pair_key(t_units: str | None, raw_toks: list[str], positions: list[int], stopwords: frozenset[str] = frozenset()) -> str:
    """The target side of an aligned entry's pair for the `pairs` channel: the linked parts' own letters where the entry is linked
    through word parts (`t_units`, written by target_parts.fold: on a stems-only run that is the stem), else the rendering as `rend`
    defines it (the aligned raw words, case-folded, without the language's target-stopwords)."""
    if t_units:
        return "\x00" + t_units.casefold()                # its own key space: a part "a" is not the word "a"
    words = [raw_toks[m].casefold() for m in positions if m < len(raw_toks)]
    return " ".join([w for w in words if w not in stopwords] or words)


def pair_counts(pair_keys: dict[str, list]) -> dict[str, str]:
    """`pairs` per verse: for each aligned entry, in the entries' order, how many aligned entries of THIS build (the books given,
    one edition) link the same lexeme to the same target key (pair_key); `0` = withheld under the edition's takedown scope, as in
    `rend`. A pair linked once is right about half the time, one linked twenty times or more about nine times in ten
    (make-tanakh-research's count on four Bantu editions against a paid reference, 2026-12-02): a trust signal the reader
    thresholds itself."""
    n = collections.Counter(k for ks in pair_keys.values() for k in ks if k is not None)
    return {ref: " ".join("0" if k is None else str(n[k]) for k in ks) for ref, ks in pair_keys.items()}


def lexeme_counts(pair_keys: dict[str, list]) -> dict[str, str]:
    """`lexn` per verse: for each aligned entry, in the entries' order, how many aligned entries of THIS build link the same source
    lexeme (to any target); `0` = withheld, as in `pairs`. `pairs / lexn` = the pair's share of its lexeme: a pair holding half or
    more of its lexeme's links (dominant) was right in .88 / .85 (Swahili / Ganda) from its second link on and .98 / .97 from its
    fifth, against .87 / .81 for a non-dominant pair linked five times or more (make-tanakh-research's count against a paid
    reference, 2026-12-03). A trust signal the reader thresholds; it changes no link."""
    n = collections.Counter(k[0] for ks in pair_keys.values() for k in ks if k is not None)
    return {ref: " ".join("0" if k is None else str(n[k[0]]) for k in ks) for ref, ks in pair_keys.items()}


def pair_trust(iso: str | None) -> dict:
    """The dominance thresholds for a language: its family file's `pair_trust` (split_gen.family_of), else PAIR_TRUST_DEFAULT."""
    if iso:
        try:
            from lexeme_aligner import split_gen
            fam = split_gen.family_of(iso)
        except Exception:                                 # no Glottolog table on this box: the default
            fam = None
        if fam:
            got = json.loads((split_gen.FAMILIES / f"{fam}.json").read_text(encoding="utf-8")).get("pair_trust")
            if got:
                return {**PAIR_TRUST_DEFAULT, **{k: v for k, v in got.items() if k in PAIR_TRUST_DEFAULT}}
    return dict(PAIR_TRUST_DEFAULT)


def dominant_flags(pair_keys: dict[str, list], min_links: int = 2, min_share: float = 0.5) -> dict[str, str]:
    """`dom` per verse: for each aligned entry, in the entries' order, `1` when its pair (lexeme, target key) has min_links or more
    entries in this build AND holds min_share or more of its lexeme's entries (`pairs` >= min_links, `pairs / lexn` >= min_share),
    else `0` (also where withheld). The thresholds are the language family's (pair_trust)."""
    pc = collections.Counter(k for ks in pair_keys.values() for k in ks if k is not None)
    lc = collections.Counter(k[0] for ks in pair_keys.values() for k in ks if k is not None)
    def dom(k):
        return k is not None and pc[k] >= min_links and pc[k] / lc[k[0]] >= min_share
    return {ref: " ".join("1" if dom(k) else "0" for k in ks) for ref, ks in pair_keys.items()}


def write_verse_map(heb, scheme: str, index_root: Path, nt_variants=(), ot_variants=(), source: str = "") -> Path:
    """`_index/_versification_<scheme>.json`: {spine ref: target ref} for every verse where this numbering scheme differs
    from the spine (Hebrew/WLC numbering in the OT), exactly as the aligner paired them. Compact arrays are keyed by
    SPINE verse, so a client reads the target words of spine "PSA 3:2" from target verse "PSA 3:1" (English
    numbering). Written only when missing or different, so a re-run does not touch an unchanged file. `source` = the NT source when
    it is not the Greek NT (heb_scg): a file of its own, `..+heb_scg.json`, because that source joins verses the Greek divides."""
    vm = verse_map(scheme, ((b, ch, v) for b in OT_BOOKS + NT_BOOKS for ch in heb.chapters(b) for v in heb.verses(b, ch)),
                   nt_variants, ot_variants)
    doc = {"scheme": scheme, **({"ot_variants": sorted(ot_variants)} if ot_variants else {}),
           **({"nt_variants": sorted(nt_variants)} if nt_variants else {}), **({"nt_source": source} if source else {}),
           "doc": "Spine verse -> this scheme's verse, only where they differ (identity elsewhere). Spine = the MACULA "
                  "source text's numbering (Hebrew/WLC in the OT). 'C:title' = a verse this scheme leaves unnumbered "
                  "(Psalm superscription). Mapping authority: TVTMS (STEPBible Data, CC BY 4.0).",
           "map": vm}
    fp = index_root / verse_map_name(scheme, nt_variants, ot_variants, source)
    data = json.dumps(doc, ensure_ascii=False, indent=0, sort_keys=False) + "\n"
    if not fp.exists() or fp.read_text(encoding="utf-8") != data:
        index_root.mkdir(parents=True, exist_ok=True)
        tmp = fp.with_suffix(".tmp")
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(fp)
    return fp


def update_manifest(path: Path, iso: str, edition: str, entry: dict) -> None:
    """Merge one (iso, edition)'s entry into the deterministic (sorted, timestamp-free) manifest —
    same pattern as export_lex.py's own update_manifest, so both datasets' manifests stay diffable the
    same way. A language can carry several editions (each independently aligned/hashed)."""
    def _merge(doc: dict) -> None:
        doc["schema"] = _SCHEMA
        doc["tokenizer_version"] = TOKENIZER_VERSION
        doc["text_fp_version"] = tf.TEXT_FP_VERSION
        doc.setdefault("languages", {}).setdefault(iso, {}).setdefault("editions", {})[edition] = entry

    update_json(path, _merge, default={"schema": _SCHEMA, "languages": {}})


def build_index(heb: HebrewSource, books: list[str] = ALL_BOOKS) -> list[str]:
    """Flat ["BOOK C:V", ...] — raw spine verse order, EVERY verse (see module docstring)."""
    index = []
    for book in books:
        for ch in heb.chapters(book):
            for v in heb.verses(book, ch):
                index.append(f"{book} {ch}:{v}")
    return index


def build_source_lexemes(heb: HebrewSource, book: str) -> dict[str, list[str]]:
    """{"BOOK C:V": [lexeme, lexeme, ...]} — the CONTENT lexemes of that verse, in source order, using
    the RAW (unpooled) spine verse — i.e. exactly what `srcOrd` in a compact string counts, published
    directly so a client never has to reconstruct `is_content` themselves.

    Motivating case (live client feedback): H0853 (the Hebrew direct-object marker) and its rare noun
    homonym share the SAME bare Strong's/lexeme id in both our spine and a client's own lexicon — no
    letter suffix distinguishes them. Our own `is_content` isn't derived from lexeme/Strong's at all;
    it's MACULA's per-occurrence `class` field (noun/verb/adj vs particle) — the exact same kind of
    per-occurrence morphological signal a client would otherwise have to read from THEIR OWN corpus
    (grammar/POS tag) and hope it agrees with ours. Publishing the already-resolved content-lexeme
    sequence removes that requirement entirely: a client decodes `srcOrd:span` as
    `build_source_lexemes(...)["BOOK C:V"][srcOrd]` — a pure array lookup, no morphology involved.

    EDITION-INDEPENDENT and shared like `_index/<BOOK>.json` — this is the source (Hebrew/Greek) side
    only, published ONCE per book, not per edition. CAVEAT (pooled target-verse ranges): this list is
    per RAW spine verse; an edition whose own verse-range markers pool several source verses into one
    anchor (see module docstring) needs the raw per-verse lists of every member verse concatenated, in
    verse order, to match that edition's own combined ordinal count — same as how `""` on a non-anchor
    member verse already signals "folded into the anchor" for compact strings themselves.

    Lexemes are published WITHOUT the `lang:` prefix (`lexeme-alignments`' full `lang:augmented-strong`,
    e.g. `hbo:0430`, becomes plain `0430`) — redundant here specifically: a BOOK is always entirely one
    testament (OT_BOOKS/NT_BOOKS never overlap), so every entry in one file shares the same implicit
    `hbo`/`grc` prefix; the book code itself already tells a client which one. NOT safe to drop in a
    context that mixes testaments (e.g. `lexeme-alignments`, one partition per LANGUAGE spanning both)."""
    out: dict[str, list[str]] = {}
    for ch in heb.chapters(book):
        for v in heb.verses(book, ch):
            toks = heb.verse_tokens(book, ch, v)
            out[f"{book} {ch}:{v}"] = [t.lexeme.split(":", 1)[-1] for t in toks
                                       if t.strong and t.is_content]
    return out


def build_source_function_words(heb: HebrewSource, book: str) -> dict[str, list[str]]:
    """{"BOOK C:V": [lexeme, ...]} — the tokens of each RAW spine verse that have NO `srcOrd` slot (everything
    `build_source_lexemes` leaves out: articles, prepositions, conjunctions, suffix pronouns, particles), in source order.
    The position in this list is the token's `fnOrd`, used by the full-align `fn` channel the same way `srcOrd` indexes
    `_lexemes.json`. Same `lang:`-less lexeme form; a token the spine gives no lexeme is an empty string."""
    out: dict[str, list[str]] = {}
    for ch in heb.chapters(book):
        for v in heb.verses(book, ch):
            toks = heb.verse_tokens(book, ch, v)
            out[f"{book} {ch}:{v}"] = [(t.lexeme or "").split(":", 1)[-1] for t in toks
                                       if not (t.strong and t.is_content)]
    return out


def build_source_keys(heb: HebrewSource, book: str, function_words: bool = False) -> dict[str, list[str]]:
    """{"BOOK C:V": [key, ...]} — the MACULA node keys of the SAME tokens, in the SAME order, as `build_source_lexemes`
    (`function_words=False`: the srcOrd tokens) or `build_source_function_words` (`True`: the fnOrd tokens). A key is the
    spine's per-occurrence id, 12 digits for Hebrew (`BBCCCVVVWWWM`: book, chapter, verse, word, morpheme) and 11 for Greek (one per
    word). A merged token that holds two nodes (the Hebrew בֵּית לֶחֶם) lists both, joined by `+`; a token without a key is ''.
    Published as `_index/<BOOK>_keys.json` and `_index/<BOOK>_fn_keys.json` so a client can join a `srcOrd` or `fnOrd` to its
    own MACULA data without re-deriving the index."""
    out: dict[str, list[str]] = {}
    for ch in heb.chapters(book):
        for v in heb.verses(book, ch):
            toks = heb.verse_tokens(book, ch, v)
            out[f"{book} {ch}:{v}"] = ["+".join(t.keys or []) for t in toks
                                       if (not (t.strong and t.is_content)) == function_words]
    return out


def _encode_span(t_idx: list[int]) -> str:
    if len(t_idx) == 1:
        return str(t_idx[0])
    lo, hi = min(t_idx), max(t_idx)
    if hi - lo + 1 == len(t_idx):                      # contiguous
        return f"{lo}-{hi}"
    return ",".join(str(i) for i in sorted(t_idx))


def _encode_parts(t_parts, raw_idx_of: list[int]) -> str | None:
    """`parts` channel entry for one aligned position: "tok.part" per token linked through a part, bare "tok" for a token linked
    whole, in raw-text token coordinates, sorted. None when no token is linked through a part (or nothing maps to raw text)."""
    if not t_parts or all(pt is None for _t, pt in t_parts):
        return None
    out = sorted({(raw_idx_of[t], pt) for t, pt in t_parts if t < len(raw_idx_of) and raw_idx_of[t] >= 0},
                 key=lambda x: (x[0], -1 if x[1] is None else x[1]))
    if not any(pt is not None for _t, pt in out):
        return None
    return ",".join(str(t) if pt is None else f"{t}.{pt}" for t, pt in out)


def confidence_sidecar(compact: list[str], agree: dict, verse_refs: list[str],
                       ordinals: list[list[int]]) -> list[str]:
    """Position-parallel confidence channel for one book — a SIDECAR, never inlined.

    Written as `<BOOK>_<hash>.conf.json` beside the alignment file: one string per verse, one character
    per aligned source token, in the SAME order as that verse's compact entry. Character = how many
    methods produced the identical span ('1'..'4'); see verse_checks.agreement for the measurements.

    A sidecar rather than a third field in "srcOrd:span" because that string is a published contract
    guarded by tokenizer_version: inlining would force every existing decoder to change and make the
    channel mandatory forever, while a separate file leaves current consumers untouched and can be
    withdrawn if it stops earning its place. Contiguity, the other validated signal, needs no channel at
    all — it is already carried by the '-' vs ',' punctuation of the span itself."""
    out: list[str] = []
    for entry, ref, ords in zip(compact, verse_refs, ordinals):
        if not entry:
            out.append("")
            continue
        per = agree.get(ref, {})
        out.append("".join(str(min(9, per.get(h, 1))) for h in ords))
    return out


def _merged_pairs(iso: str, book: str, out_dir: Path, methods=METHODS, contest: dict | None = None) -> dict:
    """{(chapter, verse): {h_idx: {t_idx, char, agree, alt}}} — the per-position resolution.

    `residual` sits LAST in method priority deliberately. It only ever aligns source tokens no other
    method reached, so it cannot displace anything — but the priority order is what guarantees that,
    not the residual pass's own restraint, and it should stay last if that pass is ever loosened.

    HOW OVERLAPS ARE RESOLVED (changed 2026-09-03). This used to be a flat "first method in `methods`
    wins", i.e. eflomal beat gloss on every position both reached — so wherever eflomal fired, eflomal
    is what shipped, and gloss only ever filled gaps. That contradicted the project's own measurements:
    `config/contest_rule.json` is a LOO-validated rule for exactly this decision (merge_align has used
    it as "the PROVEN standard" since 2026-07), and it hands 6 of 12 tier-pairs to gloss — notably every
    low-confidence-eflomal pairing except `head`. Measured on swk (536,223 positions): eflomal and gloss
    both fire on 40.0%, of which 20.3% contest, and the rule flips 32.8% of those — 2.66% of all
    positions, dominated by `eflomal 0.6 x gloss exact` (11,488 of 14,256).

    Pass `contest=None` to get the old flat-priority behaviour back verbatim.

    A LIGHT gloss pair (semantically general source lexeme, low cross-lingual target dominance) does not
    VOTE — merge_align's rule, mirrored here — but it is still emitted if nothing else covers the
    position. Dropping it instead would have cost swk 1,308 aligned positions for no gain: not voting is
    about who decides a contest, not about whether an alignment exists.

    A `methods` entry may be `<method>:<out-tag>` (same convention as export_lex.aggregate) to read
    align_<method>_<out-tag>_*.jsonl instead of align_<method>_<iso>_*.jsonl — needed for "llm", whose
    jsonl is tagged with the LLM run's own out-tag, not the plain edition iso every other method shares.
    `_method`/the `mp` dict key are always the bare method name."""
    raw: dict[tuple[int, int], dict[int, dict]] = {}
    for method_spec in methods:
        m, _, explicit_tag = method_spec.partition(":")
        for fp in tag_files(out_dir, m, explicit_tag or iso):
            if fp.stem.rsplit("_", 1)[-1] != book:
                continue
            for line in fp.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                d = raw.setdefault((rec["chapter"], rec["verse"]), {})
                for p in rec["pairs"]:
                    if not p.get("t_idx"):
                        continue
                    p = dict(p, _method=m)
                    d.setdefault(p["h_idx"], {})[m] = p

    by_verse: dict[tuple[int, int], dict[int, dict]] = {}
    for key, hs in raw.items():
        out = by_verse.setdefault(key, {})
        for h_idx, mp in hs.items():
            win, alt = _resolve(mp, methods, contest)
            if win is None:
                continue
            agree = sum(1 for p in mp.values() if _merge_norm(p.get("target")) == _merge_norm(win.get("target")))
            out[h_idx] = {"t_idx": win["t_idx"], "char": _method_char(win), "agree": agree,
                          "alt": ({"char": _method_char(alt), "t_idx": alt["t_idx"]} if alt else None),
                          "rule": win.get("prior")}
            if "fnrule" in mp:                  # the function rule's verdict on this unit: a agreed, d differed (it won), f filled
                out[h_idx]["fn"] = "a" if win is not mp["fnrule"] else ("d" if alt else "f")
            if win.get("t_parts") is not None:          # target_parts.fold: which part of each token (not in the compact arrays)
                out[h_idx]["t_parts"] = win["t_parts"]
            if win.get("t_units"):                      # the linked parts' letters (part-alignments' `pairs` channel)
                out[h_idx]["t_units"] = win["t_units"]
    return by_verse


def _resolve(mp: dict, methods, contest: dict | None):
    """One position -> (winning_pair, losing_pair_or_None). See _merged_pairs for the why.

    FIXED 2026-09-23: `spanext` (span_extension.py), when present for this position, now wins
    UNCONDITIONALLY, before the eflomal/gloss contest-rule check is even considered. It used to fall
    through to that check, which hardcodes `mp.get("eflomal")`/`mp.get("gloss")` and picks between only
    those two — silently ignoring spanext even when present in `mp`, discarding its (measured, real)
    widened span in favor of whichever of eflomal/gloss the contest rule preferred. spanext is not a
    THIRD independent opinion to relitigate the same way eflomal-vs-gloss is: it is a validated
    REFINEMENT of whichever of the two it read its own span from (a strictly wider version of an
    existing decision, never a competing one), so it should always win once it fires — there is no
    "disagreement" to resolve. Found live testing compact_align's own opt-in layer mechanism as a home
    for spanext instead (build_layer drops any layer entry a position the base array already covers,
    which is EVERY spanext entry by construction — that route is a dead end, this is the real fix)."""
    if "fnrule" in mp:
        # function_rule.py (2026-11-28): a function token the window rule placed. Same link as the chain's -> the chain's pair stays the
        # winner (the rule's agreement shows in `agree`); a different link -> the rule wins, the chain's pair is the alternative.
        fr = mp["fnrule"]
        win, alt = _resolve({m: p for m, p in mp.items() if m != "fnrule"}, methods, contest) if len(mp) > 1 else (None, None)
        if win is not None and list(win.get("t_idx") or []) == list(fr.get("t_idx") or []):
            return win, alt
        return fr, win
    if "spanext" in mp:
        return mp["spanext"], None
    ef, gl = mp.get("eflomal"), mp.get("gloss")
    if contest and ef and gl and not gl.get("light"):
        if _merge_norm(ef.get("target")) == _merge_norm(gl.get("target")):
            return ef, None                                   # agreement — nothing was contested
        side = contest.get((_merge_tier("eflomal", ef), _merge_tier("gloss", gl)), "ef")
        return (ef, gl) if side == "ef" else (gl, ef)
    for method_spec in methods:                                 # flat priority (also the no-rule path)
        m = method_spec.partition(":")[0]
        if m in mp:
            return mp[m], None
    return None, None


def build_compact(iso: str, usj_dir: Path, heb: HebrewSource, out_dir: Path = OUT,
                  books: list[str] = ALL_BOOKS, methods=METHODS,
                  contest: dict | None = None, cross_edition_iso: str | None = None, all_units: bool = False,
                  raw_tokens: dict | None = None) -> tuple[dict, dict]:
    """Per-language compact array, position-parallel to build_index()'s canonical ordinal index.

    `raw_tokens` (a dict, filled when given): ref -> the target block's raw tokens, the words the published positions count
    (part_alignments' repair of repeated words reads them).

    Target-token positions (`span` in "srcOrd:span") are published in RAW-TEXT coordinates — indices
    into `tokenize()` of the edition's UNMODIFIED verse text — even though the alignment itself ran
    against opt-in-cleaned text (config/text_strip_rules.json; see usj_source.py). `_merged_pairs`'s
    `t_idx` values are clean-text indices (that's what the aligner actually tokenized); `remap_clean_to_raw`
    converts each one using a diff between this same verse block's raw and clean text. This matters for
    two reasons: (1) `book_content_hash` (below) hashes raw text, and a client always tokenizes ITS OWN
    untouched copy of the verse — clean-basis positions would silently resolve to the wrong word on any
    edition with an active strip rule; (2) it gives "word inside a stripped span" the correct semantics
    for free — such a word exists in the raw token stream but was never part of what the aligner saw, so
    it never gets a mapped position and is simply absent from the compact string, which already means
    "unaligned" under this format's existing convention. No special-casing needed for stripped content;
    it just never appears as a source of a valid raw_idx.

    A winning candidate whose raw position lands inside ANY `[...]`/`(...)` span (2026-09-10, `bonus`
    below) is excluded here too, by the same reasoning — that target position is annotation text, not
    running translation, so it doesn't get to claim the source lexeme's slot even when it survived
    stripping (a KEPT, non-noise paren: see text_strip_rules.json). It becomes an ordinary gap instead,
    and the word itself is still published, just in `bonus` rather than the main string."""
    remap = remapper(iso, str(usj_dir))
    try:
        vocab_scored = load_lexeme_vocab_scored(cross_edition_iso or iso)
    except SystemExit:
        vocab_scored = {}
    by_ref: dict[str, str] = {}                        # "BOOK C:V" -> compact string, filled as we go
    side: dict[str, dict[str, str]] = {name: {} for name in (*SIDECAR_CHANNELS, "fn", PAIRS_CHANNEL, LEXN_CHANNEL, DOM_CHANNEL)}   # "fn", "pairs": part-alignments only
    pair_keys: dict[str, list] = {}                        # ref -> one (lexeme, target key) per aligned entry; None = withheld
    concepts = load_concepts()                             # {} unless $ALIGNER_PAIR_CONCEPTS (local trial)
    # `rend` (2026-10-05, for bcv-query's hebrew-word-senses): per aligned entry, the n-th DISTINCT rendering of its
    # lexeme in this edition, numbered by first appearance in canonical order (books in order, verses in order,
    # entries in compact-string order). A rendering = the aligned RAW target words, case-folded, minus the language's
    # target-stopwords (see rend_id), joined by one space.
    # Ids are only comparable within one edition and one lexeme; they carry no text.
    rend_ids: dict[str, dict[str, int]] = {}
    rend_stop, _ = load_rend_stopwords(cross_edition_iso or iso)
    rend_scope = takedown.rend_scope(iso)                  # 'all' unless config/takedown.json says otherwise for this edition
    from lexeme_aligner.text_faults import drops as _fault_drops
    faults = _fault_drops(iso)
    for book in books:
        usj_path = usj_dir / f"{_BOOK_FILE_NUM[book]}-{book}.json"
        strip_rules = _rules_for(usj_path)
        ranges = read_verse_ranges(usj_path) if usj_path.exists() else {}
        raw_ranges = read_verse_ranges(usj_path, rules={}) if usj_path.exists() else {}
        pairs_by_verse = _merged_pairs(iso, book, out_dir, methods, contest)
        for ch in heb.chapters(book):
            for anchor_v, vs, ve, text, members in pooled_verse_groups(book, ch, heb, ranges, remap):
                pairs = pairs_by_verse.get((ch, anchor_v), {})
                anchor_content = [tok for orig_v, tok in members           # all_units (part_alignments): every source unit gets an ordinal
                                  if orig_v == anchor_v and (all_units or (tok.strong and tok.is_content))]
                # Same (tc, vs) key pooled_verse_groups used internally to fetch `text` (see its
                # docstring/source) — re-derived here to fetch the RAW counterpart of the exact same
                # target block, so the two texts being diffed are guaranteed to correspond.
                tc, _tv = (remap(book, ch, anchor_v)[1:] if remap else (ch, anchor_v))
                raw_info = raw_ranges.get((tc, vs))
                raw_text = raw_info["text"] if raw_info else ""
                raw_idx_of = remap_clean_to_raw(raw_text, text, strip_rules) if raw_text else []
                annot_spans = annotation_spans(raw_text) if raw_text else []
                raw_toks = tokenize(raw_text) if raw_text else []
                raw_spans = _token_spans(raw_text) if raw_text else []
                # bcv-query's text faults, fix `drop` (keyed by the EDITION's verse, in raw-token positions): no link to those tokens
                gone = faults.get((book, tc, vs)) if faults else None
                if gone and annot_spans:
                    # a bracket holding a text-fault `drop` token (e.g. heb_mod's "[ (Romans 7:26) ... ]") is running text whose
                    # marker is the fault (bcv-query 2026-11-23): the marker gets no link (_merged_pairs), the rest is kept
                    hit = [raw_spans[t] for t in gone if t < len(raw_spans)]
                    annot_spans = [(ps, pe) for ps, pe in annot_spans if not any(ps <= a and b <= pe for a, b in hit)]
                parts, meth, conf, contested, bonus, rule, rend, tparts, fn = [], [], [], [], [], [], [], [], []
                pkeys = []
                gap_ordinals: list[tuple[int, object]] = []
                for ordinal, tok in enumerate(anchor_content):
                    rec = pairs.get(tok.idx)
                    if not rec:
                        gap_ordinals.append((ordinal, tok))
                        continue
                    if gone:
                        keep = [i for i in rec["t_idx"] if not (i < len(raw_idx_of) and raw_idx_of[i] in gone)]
                        if len(keep) < len(rec["t_idx"]):
                            rec = dict(rec, t_idx=keep, **({"t_parts": [tp for tp in rec["t_parts"] if tp[0] in keep]}
                                                            if rec.get("t_parts") else {}))
                    mapped = [raw_idx_of[i] for i in rec["t_idx"]
                              if i < len(raw_idx_of) and raw_idx_of[i] >= 0]
                    if not mapped:
                        gap_ordinals.append((ordinal, tok))
                        continue
                    # A winning candidate landing inside `[...]`/`(...)` doesn't get to claim this
                    # slot — see build_compact's docstring. It's still real signal, just not THIS
                    # signal, so the ordinal falls through to the bonus search below instead.
                    if annot_spans and any(
                            m < len(raw_spans) and raw_spans[m][0] < pe and raw_spans[m][1] > ps
                            for m in mapped for ps, pe in annot_spans):
                        gap_ordinals.append((ordinal, tok))
                        continue
                    parts.append(f"{ordinal}:{_encode_span(mapped)}")
                    if (tp := _encode_parts(rec.get("t_parts"), raw_idx_of)) is not None:
                        tparts.append(f"{ordinal}:{tp}")
                    r_entry = rend_entry(rend_scope, rec["char"], rend_ids, tok.lexeme or tok.strong, raw_toks, mapped, rend_stop)
                    if r_entry is not None:
                        rend.append(r_entry)
                        pkeys.append(None if r_entry == "0" else
                                     (trust_lexeme(tok.lexeme or tok.strong, tok.keys, concepts),
                                      pair_key(rec.get("t_units"), raw_toks, mapped, rend_stop)))
                    # The two DENSE channels are one character per aligned token, in the same order as
                    # `parts` — the shape confidence_sidecar() was designed around. Appended in the same
                    # loop as `parts` so they cannot drift out of step with it.
                    meth.append(rec["char"])
                    conf.append(str(min(9, rec["agree"])))
                    if rec.get("fn"):
                        fn.append(f"{ordinal}:{rec['fn']}")
                    label = _rule_label(rec.get("rule"), raw_idx_of)
                    if label:
                        rule.append(f"{ordinal}:{label}")
                    alt = rec["alt"]
                    if alt:
                        alt_mapped = [raw_idx_of[i] for i in alt["t_idx"]
                                      if i < len(raw_idx_of) and raw_idx_of[i] >= 0]
                        if alt_mapped:
                            contested.append(f"{ordinal}:{alt['char']}:{_encode_span(alt_mapped)}")
                # Bonus channel: for every gap (never a "taken" position, so it can only ever ADD
                # coverage, never contest anything) search this verse's OWN annotation text — ALL of
                # it, kept or noise, stripped or not, since a bonus match trains nothing and claims
                # nothing — for a word the corpus-wide vocabulary independently attests as a real
                # rendering of the gap's lexeme. Published with its raw count/proportion, unfiltered:
                # see load_lexeme_vocab_scored for why the threshold decision is left to the consumer.
                if gap_ordinals and annot_spans and raw_toks:
                    annot_tok_idxs = [i for i, (s, e) in enumerate(raw_spans)
                                      if any(s < pe and e > ps for ps, pe in annot_spans)]
                    for ordinal, tok in gap_ordinals:
                        cand = vocab_scored.get(tok.lexeme)
                        if not cand:
                            continue
                        for ti in annot_tok_idxs:
                            if ti >= len(raw_toks):          # spans and tokens must index identically (usj_source._token_spans)
                                continue
                            hit = cand.get(raw_toks[ti].lower())
                            if hit:
                                count, pct = hit
                                bonus.append(f"{ordinal}:{ti}:{count}:{round(pct * 100)}")
                ref = f"{book} {ch}:{anchor_v}"
                by_ref[ref] = " ".join(parts)
                if raw_tokens is not None:
                    raw_tokens[ref] = raw_toks
                side["method"][ref] = "".join(meth)
                side["conf"][ref] = "".join(conf)
                side["contested"][ref] = " ".join(contested)
                side["bonus"][ref] = " ".join(bonus)
                side["rule"][ref] = " ".join(rule)
                side["rend"][ref] = " ".join(rend)
                side["parts"][ref] = " ".join(tparts)
                side["fn"][ref] = " ".join(fn)
                pair_keys[ref] = pkeys
                for orig_v, _tok in members:
                    if orig_v != anchor_v:
                        by_ref.setdefault(f"{book} {ch}:{orig_v}", "")   # pooled non-anchor member
    side[PAIRS_CHANNEL] = pair_counts(pair_keys)
    side[LEXN_CHANNEL] = lexeme_counts(pair_keys)
    side[DOM_CHANNEL] = dominant_flags(pair_keys, **pair_trust(cross_edition_iso or iso.split("_")[0]))
    return by_ref, side


def book_content_hash(usj_path: Path) -> str:
    """LEGACY (file names before text fingerprint v1, 2026-10-21; the last 5 hex chars): kept only to recognise old-scheme files during the
    transition (pipeline/scripts/tools/migrate_fp_names.py). File names now come from `text_fingerprint` (tokens + verse numbers).

    SHA-256 hex digest over a book's TRANSLATABLE TEXT ONLY (not its USJ file bytes/structure) — a
    reader must be able to reproduce this from any copy of the same edition's text, in any container
    format (USJ, USFM, plain verse dump), so the hash basis is the WORDS, not our JSON serialization.
    Deliberately sensitive to any revision: verse text is joined as `"{chapter}:{verse}:{text}"` per
    verse (own-verse `\\n`-joined, ascending chapter/verse) — so a wording change, a re-versification
    (verse split/merge), OR a chapter/verse renumbering all change the hash, per the "extremely sensitive
    to any word difference" requirement. Caller truncates to the last N hex chars for the filename; the
    full digest is returned here so a client wanting stronger collision resistance always has it.

    Hashed over RAW text (`rules={}`, bypassing config/text_strip_rules.json), never the aligner's
    internal cleaned text — a client verifying "is this the same edition I have" only ever has the
    unmodified source file, and this promise predates and is independent of that internal cleaning
    step (see build_compact's docstring for how alignment positions, which DO need the clean/raw
    distinction, are handled separately)."""
    ranges = read_verse_ranges(usj_path, rules={})
    parts = [f"{ch}:{v}:{info['text']}" for (ch, v), info in sorted(ranges.items())]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


# Where publish_compact moves the files of an OLDER version of a book when it writes a new one (the text changed): every edition folder holds
# exactly one version per book (publish_safe checks it); the older version stays published on Hugging Face under its own name.
SUPERSEDED = Path("pipeline/work/compact-superseded")


def _has_parts_channel(written: dict[str, Path]) -> bool:
    for fp in written.values():
        meta = fp.with_name(fp.name.removesuffix(".json") + ".meta.json")
        if meta.exists() and any(json.loads(meta.read_text(encoding="utf-8")).get("parts") or ()):
            return True
    return False


def move_superseded(edition_dir: Path, book: str, digest: str, out_root: Path, superseded_root: Path = SUPERSEDED) -> list[Path]:
    """Move every <BOOK>_<other hash>.* file in `edition_dir` to the same relative path under `superseded_root` (never deleted)."""
    import shutil
    moved = []
    for f in sorted(edition_dir.glob(f"{book}_*.json")):
        if f.name.split(".", 1)[0] != f"{book}_{digest}":
            dst = superseded_root / f.parent.relative_to(out_root) / f.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dst))
            moved.append(dst)
    return moved


SAFE_EDITION = re.compile(r"[A-Za-z0-9_.\-]+")    # 2026-10-09: "HAUBIB (Hausa Contemporary Bible / OHCB)" split a compact folder in two


EDITION_MARKS = {"m": "morphed: aligned by word parts (prefixes, stem, tone, suffixes); the meta `parts` channel + manifest `parts` pin",
                 "h": "NT aligned against a Hebrew NT (bcv-commons/hebrew-nt-source, e.g. heb_scg) instead of the Greek NT; manifest `nt_source`"}


def marked_edition(edition: str, iso: str, mark: str) -> str:
    """Owner convention 2026-10-28: a special alignment of an edition is published as its own edition with a mark after the iso,
    `kvg_wbt` -> `kvg-m_wbt` (m = morphed: aligned by word parts). The original edition keeps its id, so both sit side by side under `<iso[0]>/<iso>/`
    and every reader that lists editions sees two. Marks in EDITION_MARKS; several marks join in sorted order (`swh-hm_ulb` = Hebrew NT
    source + morphed), and marking an already marked edition adds only the letters it lacks."""
    bad = [c for c in mark if c not in EDITION_MARKS]
    if bad or not mark:
        raise ValueError(f"unknown edition mark {mark!r} (known: {sorted(EDITION_MARKS)})")
    if not edition.lower().startswith(iso.lower()):
        raise ValueError(f"edition {edition!r} does not start with its iso {iso!r}")
    rest = edition[len(iso):]
    m = re.match(r"^-([a-z]+)(_.*)?$", rest)
    have = ""
    if m and all(c in EDITION_MARKS for c in m.group(1)):
        have, rest = m.group(1), m.group(2) or ""
    return f"{edition[:len(iso)]}-{''.join(sorted(set(have + mark)))}{rest}"


def unmarked_edition(edition: str) -> str:
    """The edition a marked edition was made from (`kvg-m_wbt` -> `kvg_wbt`): same text, so same licence. Unmarked ids come back as they are."""
    m = re.match(r"^([A-Za-z0-9]+)-([a-z]+)(_.*)?$", edition)
    return f"{m.group(1)}{m.group(3) or ''}" if m and all(c in EDITION_MARKS for c in m.group(2)) else edition


def edition_id(iso: str, tag: str, sources: dict) -> str:
    """The path's `<edition>` segment: iso-prefixed so it's self-describing even out of context, but
    without DOUBLE-prefixing an edition string that already carries the iso (helloAO-sourced tags like
    `arb_vdv`/`swe_fol` already do; CDN/PKF-sourced ones like `BSB` don't). Derived from `data/sources.json`
    (`source.edition` — the string published as `base_text` in `lexeme-alignments`; the id adds the iso prefix when that string
    lacks it, so a join must add it too: see the compact card) with a same-tag fallback if the tag
    isn't in `sources` at all. e.g. iso=eng tag=bsb source.edition='BSB' -> 'eng_BSB';
    iso=arb tag=arb_vdv source.edition='arb_vdv' -> 'arb_vdv' (no double prefix)."""
    ed = (sources.get(tag) or {}).get("edition") or tag
    if not SAFE_EDITION.fullmatch(ed):
        raise ValueError(f"edition name {ed!r} (config/sources.json, tag {tag!r}) is not path-safe: use letters, digits, '_', '.', '-' only "
                         "(it becomes a folder name in every compact repo and a base_text value)")
    return ed if ed.lower().startswith(iso.lower()) else f"{iso}_{ed}"


COMPACT_MANIFEST = Path(__file__).resolve().parents[2] / "publish/compact-alignments/manifest.json"


def edition_tags(iso: str, manifest: Path | dict = COMPACT_MANIFEST) -> dict[str, str]:
    """{published edition id: chain tag} for one language, from the compact-alignments manifest: the inverse of edition_id().
    The two names differ on purpose: the tag names our work files, caches and pins (`bsb`, `arbasv`), the edition id is what is
    published (`eng_BSB`, `ARBASV`). Every manifest entry records the tag it was built from, so read it from there; never guess it
    from the id (case-folding gets `ARBASV` right and `eng_BSB` wrong)."""
    doc = manifest if isinstance(manifest, dict) else json.loads(Path(manifest).read_text(encoding="utf-8"))
    eds = (doc.get("languages", {}).get(iso) or {}).get("editions", {})
    return {ed: e.get("tag") or ed for ed, e in eds.items()}


def publish_compact(tag: str, iso: str, usj_dir: Path, heb: HebrewSource, out_root: Path,
                    index_root: Path,
                    books: list[str] = ALL_BOOKS, methods=METHODS,
                    out_dir: Path = OUT, edition: str | None = None,
                    sources_path: Path = Path("config/sources.json"),
                    with_layer: bool = True, contest: dict | None = None,
                    with_sidecars: bool = True, layer_methods=LAYER_METHODS,
                    superseded_root: Path = SUPERSEDED, from_parts: Path | None = None,
                    fold_rule: str = "fold") -> dict[str, Path]:
    """`from_parts`: a part-alignments root (part_alignments.py) holding this edition: every book's main / meta / extra arrays are the FOLD of
    its part-alignments files (pa_fold.fold_book) instead of a resolution of the align files — compact is derived from part-alignments
    (owner 2026-11-23), so what clients get and what fold.py / fold.mjs compute are the same by construction. `fold_rule`: pa_fold's
    rule ("fold" = carrier + unclaimed links of the other units; "stem" = the carrier unit only); recorded in the manifest entry.

    Writes one compact-alignment JSON per (edition, book) at
    `<out_root>/<iso[0]>/<iso>/<edition>/<BOOK>_<fp8>.json` (fp8 = the book's text fingerprint, `text_fingerprint`) — `iso` is
    the true published language code (NOT the internal alignment `tag`, which can be an edition-specific
    id like `arb_vdv`), `edition` defaults to `edition_id(iso, tag, ...)` unless overridden. The content
    fingerprint makes the filename itself the integrity check: a client fingerprints ITS OWN copy of the book's text
    (tokens + verse numbers, bibles' bcv_tokenize) and looks for a matching file; if the edition was revised since this was
    published, no matching filename exists, so a stale alignment is never silently served. Each written book also replaces
    its line in the edition's `_fingerprints.txt` (latest version per book, with chapter fingerprints; meta repo).

    Per-edition files are a PLAIN ARRAY of compact strings, position-parallel to that book's own shared
    `index_root/<BOOK>_lexemes.json` — `{"BOOK C:V": [lexeme, ...], ...}` (see `build_source_lexemes`) —
    published ONCE, shared by EVERY edition of EVERY language (the verse structure is spine-derived,
    identical regardless of which edition aligns to it). There is deliberately NO separate flat
    `["BOOK C:V", ...]` ref-index file: it would be a pure, lossless subset of `_lexemes.json`'s own
    (ordered) keys — verified byte-identical in content and order — so publishing both would just
    duplicate every ref string a second time for free (same "don't publish a pure derivation of
    something already published" principle as not shipping the reverse ref->ordinal index, or `strong`/
    `share` in lexeme-alignments). A client derives the ref list with one line — see the README. Written
    lazily here (only if missing), so the first edition published for a book creates it and every
    subsequent edition just reuses it — no ref string is ever repeated across the hundreds of edition
    files that will eventually exist for one book.
    `index_root` is REQUIRED and has no default, deliberately. This function has TWO output locations —
    `out_root` for the per-edition arrays and `index_root` for the shared per-book lexeme index — and it
    should not invent either. It previously defaulted to `config/canonical_index`, which is the wrong
    directory (that holds `whole_bible.json`, a different artifact consumed by --build-index/--index and
    cross-repo) and which no caller ever used: main() always passes --index-root, whose default is the
    real published home, `publish/compact-alignments/_index/`. The stale default only fired on a direct
    in-process call and silently dropped stray index files there. Defaulting it to the CLI's value would
    have moved the same footgun somewhere worse — into the published tree, where strays are tracked and
    would ship. Requiring it removes the failure mode instead of relocating it.

    Returns {book: written_path} for books that actually have target text (skips ones that don't)."""
    if edition is None:
        sources = json.loads(sources_path.read_text(encoding="utf-8")) if sources_path.exists() else {}
        edition = edition_id(iso, tag, sources)
    written: dict[str, Path] = {}
    map_lines: dict[str, str] = {}
    if from_parts is not None:
        from lexeme_aligner import pa_fold
        by_ref, side, layer = {}, {}, {}
        pa_dir = from_parts / iso[0] / iso / edition
    else:
        by_ref, side = build_compact(tag, usj_dir, heb, out_dir, books, methods, contest, cross_edition_iso=iso)
        layer = (build_layer(tag, usj_dir, heb, out_dir, books, base=by_ref, layer_methods=layer_methods)
                if with_layer else {})
    for book in books:
        usj_path = usj_dir / f"{_BOOK_FILE_NUM[book]}-{book}.json"
        if not usj_path.exists():
            continue
        if from_parts is not None:
            book_fp, chapter_fps = tf.usj_fingerprints(usj_path)
            pa_main = pa_dir / f"{book}_{tf.file_hash(book_fp)}.json"
            if not pa_main.exists():
                continue
        else:
            book_refs = [ref for ref in by_ref if ref.startswith(f"{book} ")]
            if not book_refs:
                continue
        lexemes_fp = index_root / f"{book}_lexemes.json"
        if not lexemes_fp.exists():
            from lexeme_aligner.source_index import refresh as _refresh_index
            _refresh_index(heb, index_root, [book])          # writes the file AND (re)stamps the index
        else:
            # 2026-09-29: the index used to be trusted blindly once written. Refuse to write an array whose
            # srcOrd values would disagree with the published index (spine changed since it was built).
            from lexeme_aligner.source_index import ensure_current as _ensure_index_current
            _ensure_index_current(heb, book, index_root)
        book_index = list(json.loads(lexemes_fp.read_text(encoding="utf-8")).keys())
        if from_parts is not None:
            pfolder, punit_ids = pa_fold.edition_index(from_parts, iso, edition)     # `_index`, or another NT source's own folder
            pidx = json.loads((from_parts / pfolder / f"{book}_parts.json").read_text(encoding="utf-8"))
            pa_fold.check_index(pidx, book, edition, punit_ids)
            if list(pidx) != book_index:
                raise SystemExit(f"compact_align: {from_parts}/{pfolder}/{book}_parts.json and {lexemes_fp} list different verses")
            stem = pa_main.name[:-len(".json")]
            pmeta_fp, pextra_fp = pa_dir / f"{stem}.meta.json", pa_dir / f"{stem}.extra.json"
            array, fmeta, fextra = pa_fold.fold_book(
                pidx, json.loads(pa_main.read_text(encoding="utf-8")),
                json.loads(pmeta_fp.read_text(encoding="utf-8")) if pmeta_fp.exists() else {},
                json.loads(pextra_fp.read_text(encoding="utf-8")) if pextra_fp.exists() else None, fold_rule)
        else:
            array = [by_ref.get(ref, "") for ref in book_index]
        if not any(array):                                   # text but no alignment (a testament outside the chain's scope,
            continue                                         # e.g. heb OT, excluded): an all-empty file is not "aligned"
        book_fp, chapter_fps = tf.usj_fingerprints(usj_path)
        digest = tf.file_hash(book_fp)
        out_fp = out_root / iso[0] / iso / edition / f"{book}_{digest}.json"
        map_lines[book] = tf.map_line(book, book_fp, tf.today(), chapter_fps)
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        out_fp.write_text(json.dumps(array, ensure_ascii=False) + "\n", encoding="utf-8")
        move_superseded(out_fp.parent, book, digest, out_root, superseded_root)
        written[book] = out_fp
        # the opt-in layer, written ONLY when it has content — its absence means "no residual here",
        # which is exactly true for every edition published before it existed, so there is no
        # backfill gap and no inconsistency to explain to a consumer.
        extra = fextra if from_parts is not None else [layer.get(ref, "") for ref in book_index]
        if any(extra) and with_layer:
            (out_fp.parent / f"{book}_{digest}.extra.json").write_text(
                json.dumps(extra, ensure_ascii=False) + "\n", encoding="utf-8")
        # provenance sidecar — ONE file carrying all three channels, same "write only if non-empty"
        # rule and the same position-parallel indexing the alignment array uses. One file rather than
        # three per book because HF caps commits at 128/hour/repo and this dataset is ~66 books x 1,626
        # editions: three separate channels put the full-catalog publish at ~1,210 commits (~9.5h of
        # pure rate-limit), one file puts it at ~725 (~5.7h). Channels stay separate arrays inside it,
        # so each is still read independently.
        if with_sidecars and from_parts is not None:
            meta = {c: v for c, v in fmeta.items() if c != "parts" or any(v)}
            if any(any(a) for a in meta.values()):
                (out_fp.parent / f"{book}_{digest}.meta.json").write_text(
                    json.dumps(meta, ensure_ascii=False) + "\n", encoding="utf-8")
        elif with_sidecars:
            meta = {name: [side[name].get(ref, "") for ref in book_index]
                    for name in SIDECAR_CHANNELS
                    if not (name == "rend" and takedown.rend_scope(tag) == "none")
                    and not (name == "parts" and not any(side[name].get(ref) for ref in book_index))}   # only parts editions carry it
            if any(any(a) for a in meta.values()):
                (out_fp.parent / f"{book}_{digest}.meta.json").write_text(
                    json.dumps(meta, ensure_ascii=False) + "\n", encoding="utf-8")
    if map_lines:
        tf.update_map(out_root / iso[0] / iso / edition, map_lines)
    return written


def build_layer(tag: str, usj_dir: Path, heb: HebrewSource, out_dir: Path = OUT,
                books: list[str] = ALL_BOOKS, base: dict | None = None,
                layer_methods=LAYER_METHODS, all_units: bool = False) -> dict[str, str]:
    """The opt-in `residual` layer: same "srcOrd:span" strings, same ordinals, but ONLY for source
    tokens the base methods left unaligned. Ordinals are spine-derived (position among a verse's content
    lexemes), so they are identical in both files by construction — the layer is joinable without any
    shared state beyond the verse ref.

    Anything the base already covers is dropped here rather than left to the client's merge rule, so the
    two files cannot contradict each other even if a consumer merges them naively.

    `layer_methods` defaults to the module constant `LAYER_METHODS` (residual only, unchanged behavior
    for every existing caller) but may be overridden — e.g. `("residual", "llm:<out-tag>")` — to fold an
    opt-in LLM run into the SAME layer file for one language/run, without touching `LAYER_METHODS` itself
    or any other language's build. Entries may use the `<method>:<out-tag>` spec `build_compact`/
    `_merged_pairs` already support."""
    kw = {"all_units": True} if all_units else {}
    layer, _ = build_compact(tag, usj_dir, heb, out_dir, books, layer_methods, **kw)
    if base is None:
        base, _ = build_compact(tag, usj_dir, heb, out_dir, books, METHODS, **kw)
    out: dict[str, str] = {}
    for ref, entry in layer.items():
        if not entry:
            continue
        taken = {p.split(":", 1)[0] for p in base.get(ref, "").split() if p}
        keep = [p for p in entry.split() if p.split(":", 1)[0] not in taken]
        if keep:
            out[ref] = " ".join(keep)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build-index", action="store_true", help="write the shared canonical ordinal index")
    ap.add_argument("--iso", default=None, help="internal alignment TAG (align_<method>_<tag>_*.jsonl) — "
                    "the language's TRUE published iso for --publish is --publish-iso, below")
    ap.add_argument("--publish-iso", default=None,
                    help="true published language code for --publish's path (default: same as --iso) — "
                         "set when the tag differs from the iso, e.g. --iso arb_vdv --publish-iso arb")
    ap.add_argument("--not-in-statistics-pool", action="store_true",
                    help="mark this edition's manifest entry statistics_pool=false: it gets compact files like every edition, but the "
                         "pooled datasets and the typology / cross-edition votes do not count it (a spelling variant or near copy of "
                         "an edition already counted)")
    ap.add_argument("--usj-dir", type=Path, default=None)
    ap.add_argument("--index", type=Path, default=Path("config/canonical_index/whole_bible.json"),
                    help="the canonical ordinal index (read to align array positions, or write with --build-index)")
    ap.add_argument("--methods", default=",".join(METHODS),
                    help="alignment sources for the MAIN array. `residual` is deliberately absent — it "
                         "ships as the opt-in .extra.json layer instead; see METHODS/LAYER_METHODS")
    ap.add_argument("--no-layer", action="store_true",
                    help="skip the opt-in residual layer (<BOOK>_<hash>.extra.json)")
    ap.add_argument("--layer-methods", default=",".join(LAYER_METHODS),
                    help="methods folded into the opt-in .extra.json layer (default: residual only, "
                         "unchanged for every existing publish). An entry may be '<method>:<out-tag>' "
                         "(e.g. --layer-methods residual,llm:fra-lsg.full.sonnet5.cli.reviewed) to also "
                         "fold in one LLM run — additive, never republishes anything by itself.")
    ap.add_argument("--contest-rule", type=Path, default=CONTEST_RULE,
                    help="LOO-validated eflomal-vs-gloss disagreement rule used to resolve a position "
                         "both methods reached (default: config/contest_rule.json)")
    ap.add_argument("--no-contest-rule", action="store_true",
                    help="resolve overlaps by flat method priority instead — the pre-2026-09 behaviour, "
                         "i.e. eflomal wins every position it reached")
    ap.add_argument("--no-sidecars", action="store_true",
                    help="skip the provenance sidecars (<BOOK>_<hash>.{method,conf,contested}.json)")
    ap.add_argument("--out-dir", type=Path, default=OUT)
    ap.add_argument("--out", type=Path, default=None,
                    help="single whole-bible array output path (dev/debug mode)")
    ap.add_argument("--publish", type=Path, default=Path("publish/compact-alignments"),
                    help="root dir for the per-book, hash-named publish layout "
                         "(<root>/<iso[0]>/<iso>/<edition>/<BOOK>_<hash>.json) — pass --no-publish to "
                         "use the whole-bible dev/debug mode (--out) instead")
    ap.add_argument("--no-publish", action="store_true",
                    help="use the whole-bible single-array dev/debug mode (--out) instead of --publish")
    ap.add_argument("--edition", default=None,
                    help="edition path segment for --publish (default: derived from data/sources.json)")
    ap.add_argument("--morphed", action="store_true",
                    help="publish the alignment by word parts as its own edition, marked m: kvg_wbt -> kvg-m_wbt (beside the edition's own)")
    ap.add_argument("--parts-pin", type=Path, default=None,
                    help="JSON file: the manifest `parts` pin for a split not in config/target_parts.json (align-text --split)")
    ap.add_argument("--sources", type=Path, default=Path("config/sources.json"))
    ap.add_argument("--index-root", type=Path, default=Path("publish/compact-alignments/_index"),
                    help="root for the shared per-book verse-ref indices (--publish mode)")
    ap.add_argument("--from-parts", type=Path, default=None,
                    help="a part-alignments root holding this edition (part_alignments.py): the arrays are its fold (pa_fold), not a "
                         "resolution of the align files; --methods/--layer-methods then only describe the manifest entry")
    ap.add_argument("--fold-rule", choices=("fold", "stem"), default="fold",
                    help="with --from-parts: pa_fold's rule (fold = carrier + unclaimed links of the other units; stem = carrier only)")
    args = ap.parse_args()

    heb = HebrewSource()
    contest = None if args.no_contest_rule else load_contest_rule(args.contest_rule)
    if contest:
        print(f"[compact_align] contest rule: {len(contest)} tier-pair(s) from {args.contest_rule}",
              file=sys.stderr)
    elif not args.no_contest_rule:
        print(f"[compact_align] WARNING: no contest rule at {args.contest_rule} — falling back to flat "
              f"method priority (eflomal wins every contested position)", file=sys.stderr)

    if args.build_index:
        out = args.out or Path("config/canonical_index/whole_bible.json")
        index = build_index(heb)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(index, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[compact_align] {len(index)} verse(s) → {out}", file=sys.stderr)
        return 0

    if not args.iso:
        raise SystemExit("--iso required (or use --build-index)")
    usj_dir = args.usj_dir or Path(f"pipeline/work/ingest-cache/usj-{args.iso}")
    methods = tuple(m.strip() for m in args.methods.split(","))
    layer_methods = tuple(m.strip() for m in args.layer_methods.split(","))

    if not args.no_publish:
        publish_iso = args.publish_iso or args.iso
        sources = json.loads(args.sources.read_text(encoding="utf-8")) if args.sources.exists() else {}
        resolved_edition = args.edition or edition_id(publish_iso, args.iso, sources)
        if args.morphed:
            resolved_edition = marked_edition(resolved_edition, publish_iso, "m")
        written = publish_compact(args.iso, publish_iso, usj_dir, heb, args.publish,
                                  methods=methods, out_dir=args.out_dir,
                                  with_layer=not args.no_layer, contest=contest,
                                  with_sidecars=not args.no_sidecars,
                                  edition=resolved_edition, sources_path=args.sources,
                                  index_root=args.index_root, layer_methods=layer_methods, from_parts=args.from_parts,
                                  fold_rule=args.fold_rule)
        for book, fp in sorted(written.items()):
            print(f"[compact_align] {publish_iso}/{book} → {fp}", file=sys.stderr)
        scheme = edition_scheme(args.iso, str(usj_dir))
        nt_variants = edition_nt_variants(args.iso, str(usj_dir)) or ()
        ot_variants = edition_ot_variants(args.iso, str(usj_dir)) or ()   # only those that change this edition's pairing
        vm_fp = write_verse_map(heb, scheme, args.index_root, nt_variants, ot_variants)
        manifest_entry = {"tag": args.iso, "books": sorted(written),
                          "source": sources.get(args.iso, {}), "versification": scheme,
                          "versification_nt": list(nt_variants), "verse_map": vm_fp.name,
                          "rend_stopwords": load_rend_stopwords(publish_iso)[1]}
        if ot_variants:
            manifest_entry["versification_ot"] = sorted(ot_variants)   # absent = the scheme's own OT layout everywhere
        if takedown.rend_scope(args.iso) != "all":
            manifest_entry["rend_scope"] = takedown.rend_scope(args.iso)      # absent = every aligned entry carries an id
        if args.not_in_statistics_pool:
            manifest_entry["statistics_pool"] = False
        if args.from_parts is not None:
            from lexeme_aligner.part_alignments import FORMAT as _PA_FORMAT
            manifest_entry["derived_from"] = _PA_FORMAT          # the arrays are the fold of the edition's part-alignments
            manifest_entry["fold_rule"] = args.fold_rule         # which pa_fold rule made them (fold.py / fold.mjs --fold-rule)
            pa_man = args.from_parts / "manifest.json"
            pa_ed = (json.loads(pa_man.read_text(encoding="utf-8")).get("languages", {}).get(publish_iso, {}).get("editions", {})
                     .get(resolved_edition, {}) if pa_man.exists() else {})
            if "runs" in pa_ed:
                manifest_entry["runs"] = pa_ed["runs"]          # the folded `runs` channel counts that many runs
        from lexeme_aligner.target_parts import parts_pin
        pin = json.loads(args.parts_pin.read_text(encoding="utf-8")) if args.parts_pin else parts_pin(args.iso)
        if pin and _has_parts_channel(written):
            manifest_entry["parts"] = pin                     # what the meta `parts` channel's part numbers refer to         # absent = counted (every edition published before 2026-10-07)
        from lexeme_aligner.hebrew_nt_source import spine_nt_source
        from lexeme_aligner.config import SPINE_DB as _SPINE
        if nts := spine_nt_source(_SPINE):
            manifest_entry["nt_source"] = nts                # NT aligned against a Hebrew NT (hebrew_nt_source.py), edition marked h
        update_manifest(args.publish / "manifest.json", publish_iso, resolved_edition, manifest_entry)
        print(f"[compact_align] {publish_iso}/{resolved_edition}: {len(written)} book file(s) written "
              f"under {args.publish}, manifest updated", file=sys.stderr)
        return 0

    if not args.out:
        raise SystemExit("--out required for the whole-bible array mode (or use --publish)")
    index = json.loads(args.index.read_text(encoding="utf-8"))
    by_ref, _ = build_compact(args.iso, usj_dir, heb, args.out_dir, methods=methods,
                              contest=contest)
    array = [by_ref.get(ref, "") for ref in index]

    n_aligned_verses = sum(1 for s in array if s)
    n_pairs = sum(s.count(":") for s in array)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(array, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[compact_align] {args.iso}: {n_aligned_verses}/{len(array)} verse(s) with ≥1 aligned lexeme, "
          f"{n_pairs} aligned pair(s) → {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
