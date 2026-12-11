"""Verb-complex widening (switch `verb_complex`, config/language_switches.json; table config/language-switches/verb_complex.<iso>.json).

In a verb-final language a verb's auxiliaries and light verbs follow it as separate words. A source FINITE verb linked to exactly ONE target
word gets the contiguous target words right after that word (at most 3) that are in the language's auxiliary list; those words are taken
out of any other source word's link in the verse (arm M of verb_complex_v1). An item left without a target word is removed, and its values in
the meta channels go with it. Finite verbs: Hebrew from config/language-switches/hbo_finite_verbs.txt.gz (language_switches.finite_verbs),
Greek from the parts spine's verb ending codes with mood indicative / subjunctive / imperative / optative.
The auxiliary list was learned once per language from the edition's own published links (no reference) by the registered rule r2 of
pipeline/work/rule-pool/verb-complex/develop.py (d662373c46ef). Measured: verb_complex_v1, research's verdict 2026-12-10: adoptable for Hindi
(F1 +.0033 / +.0034 on two builds) and Bengali (+.0075 / +.0077), not for Assamese; pipeline/work/rule-pool/verb-complex/PLAN.md and
counted/. Owner's yes 2026-12-10 for hin and ben. Since 2026-12-11 the list is the language's POOLED list (verb_complex_pooled_v1), and the
language's OTHER editions (every edition not in config `measured_on`) get the rule too, and every entry item it changes there is listed in the meta channel
`vcx` as carried (measured on the edition named in `editions`, not on this one; owner 2026-12-11)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RULE = "verb-complex/1 (a finite verb linked to one word takes the auxiliary words right after it, at most 3, from the language's list)"
MARK_CHANNEL = "vcx"
CARRIED_RULE = (RULE + "; CARRIED: measured on {measured}, not on this edition; the meta channel `vcx` lists the source order of each "
                "entry item the rule changed")
MAX_TAIL = 3


def table(path: str | Path) -> frozenset:
    return frozenset(json.loads((REPO / path).read_text(encoding="utf-8"))["aux"])


def finite_keys(spine_db) -> frozenset:
    """Hebrew finite-verb token keys (language_switches.finite_verbs) and Greek finite-verb word ids (11 characters) from the parts spine."""
    from lexeme_aligner import language_switches as lsw
    fin = set(lsw.finite_verbs())
    db = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
    for key, lex in db.execute("select key, lexeme from spine_words where lexeme like 'grc:~ending:V-%'"):
        c = lex.split("~ending:")[1].split("-")
        if len(c) > 1 and len(c[1]) == 3 and c[1][-1] in "ISMO":
            fin.add(key[:11])
    db.close()
    return frozenset(fin)


def widen(entry: str, tokens: list, words: list[str], fin: frozenset, aux: frozenset) -> tuple[str, int]:
    """(new entry, number of target words added to a verb) of one verse. `words` lower-cased. An entry with an item this rule does not
    know (`_`) is left as it is. Tokens in index order; each verb sees the links as the verse had them (a verb linked to one word in the
    original entry), the additions and removals accumulate in that order, as measured."""
    if not entry or not words or not aux:
        return entry, 0
    from lexeme_aligner.small_word_reattach import _fmt, _positions
    items = [z.partition(":") for z in entry.split()]
    if not all(o.isdigit() and tp != "_" for o, _, tp in items):
        return entry, 0
    got = {int(o): set(_positions(tp)) for o, _, tp in items}
    g = {o: set(s) for o, s in got.items()}
    added = 0
    for tk in tokens:
        k = str(tk[0])
        if not (k in fin or k[:11] in fin) or len(got.get(tk[3], ())) != 1:
            continue
        p = next(iter(got[tk[3]]))
        tail = []
        for q in range(p + 1, min(p + 1 + MAX_TAIL, len(words))):
            if words[q] in aux:
                tail.append(q)
            else:
                break
        if not tail:
            continue
        added += len(set(tail) - g[tk[3]])
        g[tk[3]] |= set(tail)
        for o in g:
            if o != tk[3]:
                g[o] -= set(tail)
    if g == got:
        return entry, 0
    return " ".join(f"{o}:{_fmt(ps)}" for o, ps in sorted(g.items()) if ps), added


def mark_entry(entry: str, tokens: list, words: list[str], fin: frozenset, aux: frozenset) -> str:
    """The `vcx` string of one verse: the source orders, in order, of the entry items whose target positions widen() changes (a verb that
    gains auxiliaries, an item that loses one but keeps a word; an item removed for want of a word is not in the entry, so not listed); "" if none. Computed on the entry BEFORE widen()."""
    new, _ = widen(entry, tokens, words, fin, aux)
    if new == entry:
        return ""
    from lexeme_aligner.small_word_reattach import _positions
    pos = lambda e: {int(o): set(_positions(tp)) for o, _, tp in (z.partition(":") for z in e.split())}
    a, b = pos(entry), pos(new)
    return " ".join(str(o) for o in sorted(b) if a.get(o, set()) != b[o])        # items still in the entry after the rule
