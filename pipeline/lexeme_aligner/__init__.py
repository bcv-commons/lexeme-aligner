"""aligner — the Strong's word-alignment factory (offline producer).

Design: docs/history/aligner-plan.md. Generic pipeline (any language via a source adapter +
iso639-3); Indonesian is the pilot. Stage (a) = the $0 deterministic gloss-anchored
strategy; stage (b) = eflomal (statistical); gapfill = model-free gap-filling for the
tokens neither aligned. Language-independent throughout — no target-language model,
runs on any language with a translation. Experiment artifacts go to aligner/out/
(gitignored); nothing writes to resources/ until it passes the benchmark gate.
"""

# Modules moved to lashon (github.com/bcv-commons/lashon) keep their old names here: `lexeme_aligner.<old>` IS the lashon
# module (same object: patches, private names and `python -m lexeme_aligner.<old>` all work). lashon must be installed.
from lexeme_aligner import _moved as _moved_names  # noqa: E402

_moved_names.install({
    "refs": "lashon.base.refs",
    "span_roles": "lashon.base.span_roles",
    "usj_source": "lashon.base.usj_source",
    "versification": "lashon.base.versification",
    "hebrew_source": "lashon.base.hebrew_source",
    "text_fingerprint": "lashon.base.text_fingerprint",
    "manifest_io": "lashon.base.manifest_io",
    "family_split": "lashon.cuts.family_split",
    "split_gen": "lashon.cuts.split_gen",
    "split_vote": "lashon.cuts.split_vote",
    "split_export": "lashon.cuts.split_export",
    "split_format": "lashon.cuts.split_format",
    "target_stopwords": "lashon.lists.target_stopwords",
    "target_morph": "lashon.lists.target_morph",
    "kin_prior": "lashon.lists.kin_prior",
    "dilution": "lashon.lists.dilution",
    "typology": "lashon.profile.typology",
    "uriel_plus": "lashon.profile.uriel_plus",
    "grambank_fetch": "lashon.profile.grambank_fetch",
    "language_switches": "lashon.repairs.language_switches",
    "verb_complex": "lashon.repairs.verb_complex",
    "small_word_reattach": "lashon.repairs.small_word_reattach",
    "kind_mismatch": "lashon.repairs.kind_mismatch",
    "shared_target": "lashon.repairs.shared_target",
    "trust_score": "lashon.repairs.trust_score",
    "language_steps": "lashon.repairs.language_steps",
})
