"""The family's internal tables: what was learned from grammars about a family (class shapes, reflex sets, pairings) is used as
a guide by the method, never output and never republished - so it is NOT in the tracked tree. It lives in one data file per
family, config/family-internal/<family>.json (git-ignored; an out-of-band asset like the spines), loaded at run time.

    path:  use(path) (the CLI's --family-data)  >  $LEXEME_ALIGNER_FAMILY_DATA  >  config/family-internal/bantu.json
    BANTU.PROTO, BANTU.REFLEX ...   the tables of the Bantu noun cut (nouncut/number.py, cut.py, halves.py, agreement.py), read on first use

A missing file is an error that names the file: nothing here falls back to a built-in table.
"""
import functools, json, os
from pathlib import Path

from .edition import REPO

ENV = "LEXEME_ALIGNER_FAMILY_DATA"
DEFAULT = REPO / "config" / "family-internal" / "bantu.json"
FORMAT = "family-internal/0.1"
_chosen = None


def use(path):
    """set the data file for this process (None: back to the environment variable / the default)"""
    global _chosen
    _chosen = str(path) if path else None
    _tables.cache_clear()


def path():
    return Path(_chosen or os.environ.get(ENV) or DEFAULT)


def load(p=None):
    p = Path(p) if p else path()
    if not p.exists():
        raise SystemExit(f"family-split: the family data file is missing: {p}\n"
                         f"  It holds the family's internal tables (not in git). Put it there, or give its place with --family-data FILE "
                         f"or ${ENV}.")
    d = json.load(open(p, encoding="utf-8"))
    if d.get("format") != FORMAT:
        raise SystemExit(f"family-split: {p}: format {d.get('format')!r}, this reader wants {FORMAT!r}")
    return d


@functools.lru_cache(maxsize=4)
def _tables(p):
    n = load(p)["noun_classes"]
    pair = lambda x: (x[0], x[1])
    return {
        # class: (noun prefix consonant, vowel), (agreement consonant, vowel), number
        "PROTO": {int(c): (pair(r["noun"]), pair(r["agreement"]), r["number"]) for c, r in n["proto"].items()},
        "REFLEX": {c: list(v) for c, v in n["reflex"].items()},                      # what a reconstructed consonant can have become
        "VREFLEX": {c: list(v) for c, v in n["vowel_reflex"].items()},
        "REFLEX_OVERRIDE": {pair(r["proto"]): list(r["reflexes"]) for r in n["reflex_override"]},      # (consonant, vowel) with its own set
        "PAIRINGS": {(a, b) for a, b in n["pairings"]},                              # (class, class of its other number)
        "SUBJECT_FORMS": {int(c): dict(v) for c, v in n["subject_forms"].items()},   # class: {subject form outside the regular fit: score}
        "PREFIXLESS": tuple(n["prefixless_classes"]),                                # classes whose nouns may show no prefix letter
        "LOCATIVE": tuple(n["locative_classes"]),
        "SAME": [frozenset(x) for x in n["same_class_sets"]],                        # class numbers the halves check takes as one
        "ONE_FORM_PAIR": tuple(n["one_form_pair"]),                                  # singular / plural classes of a noun written alike in both
        "AUGMENT_VOWEL": dict(n["augment_vowel"]),                                   # initial vowel -> the class vowel it copies
        "AUGMENT_BARE": n["augment_vowel_of_bare_class"],                            # ... for a class whose prefix has no vowel
        "OF_COALESCENCE": dict(n["of_coalescence"]),                                 # noun's first vowel -> vowel of a joined 'of'
        "SYLLABIC": {c: dict(v) for c, v in n["syllabic_prefix"].items()},           # prefix consonant that may stand without its vowel: {vowel: fit}
    }


class _Lazy:
    def __getattr__(self, name):
        try:
            return _tables(str(path()))[name]
        except KeyError:
            raise AttributeError(name) from None


BANTU = _Lazy()
