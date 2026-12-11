"""Per-language switches of the part-alignments builder (owner 2026-12-09): `config/language_switches.json`.

Each switch is off for every language the file does not list, and an environment variable turns it off for a run
(`ALIGNER_GRAMMAR_WORDS=0`, `ALIGNER_VERB_ARTICLE_DROP=0`; `shared_target` reads its own, see that module).

grammar_words      a linked source VERB's link is widened to the unlinked target words just before its first target word (at most 3)
                   that the language's grammar-word table names for the verb's person + number or verb form ("he", "will", "is" ...).
                   The rule of pipeline/work/jev-anatomy/pass/pass_parts.py, adopted on research's adoption bar
                   (pipeline/work/grammar-pass-adopt2/RESULT.md). Features from the parts spine's carrying row of the word; a Hebrew
                   verb's form from the verb code on its affix rows (a Hebrew verb without one is not widened, as measured).
                   Adds positions to an existing link: no link is added or removed, so every meta channel keeps its place.
verb_article_drop  a Hebrew finite verb's link to ONE target word that is article-like in the edition (>= 200 of its one-word links come
                   from the Hebrew article and they are >= half of them) is removed (grammar-facts step 5 rule A). Finite verbs:
                   config/language-switches/hbo_finite_verbs.txt.gz (MACULA Hebrew verb forms, CC BY 4.0, via geza part-context 0.3
                   6952e4ca37f4: qatal, wayyiqtol, yiqtol, weqatal, imperative, jussive, cohortative). The link's entry and its values in
                   the meta channels go with it.
An LLM layer is left as it is (the caller skips it)."""
from __future__ import annotations

import collections
import functools
import gzip
import json
import os
import sqlite3
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG = REPO / "config" / "language_switches.json"
FINITE = REPO / "config" / "language-switches" / "hbo_finite_verbs.txt.gz"
GRAMMAR_WORDS_RULE = "grammar-words/1 (a linked verb takes the grammar words just before it that the language's table names)"
ARTICLE_RULE = "verb-article-drop/1 (a Hebrew finite verb's one-word link to an article-like word is removed)"
ARTICLE_LEXEME = "1886a"                          # the Hebrew article, as `_index` tokens name it
DENSE = ("method", "conf")                        # one character per entry
DENSE_SPACED = ("rend", "pairs", "lexn", "dom")   # one value per entry, space-separated
SPARSE = ("contested", "bonus", "rule", "parts", "fn")   # items "srcOrd:..."
VF = {"p": "qatal", "q": "weqatal", "i": "yiqtol", "w": "wayyiqtol", "h": "cohortative", "j": "jussive", "v": "imperative",
      "r": "participle", "s": "participle passive", "a": "infinitive absolute", "c": "infinitive construct"}


@functools.lru_cache(maxsize=1)
def _config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}


def setting(name: str, iso: str):
    """The switch's value for `iso` (None = off)."""
    if os.environ.get(f"ALIGNER_{name.upper()}", "") == "0":
        return None
    v = _config().get(name, {}).get(iso, {}).get("value")
    return v or None


def measured_on(name: str, iso: str) -> list[str]:
    """The editions the switch was measured on for `iso` (config `measured_on`; a trust model's `fitted_on`)."""
    e = _config().get(name, {}).get(iso, {})
    return list(e.get("measured_on") or ([e["fitted_on"]] if e.get("fitted_on") else []))


def carried_note(name: str, iso: str, edition: str) -> str:
    """"" for an edition the switch was measured on, else the note its manifest entry carries (owner 2026-12-11: a repair adopted
    for a language runs in every edition and source route of it, marked as carried where it was not measured)."""
    m = measured_on(name, iso)
    return "" if edition in m or not m else f"; CARRIED: measured on {', '.join(m)}, not on this edition"


# ---- positions ------------------------------------------------------------------------------------------------------------------
def positions(tp: str) -> list[int]:
    out = []
    for y in tp.split(","):
        a, _, b = y.partition("-")
        if a.isdigit():
            out += list(range(int(a), int(b) + 1)) if b.isdigit() else [int(a)]
    return out


def fmt(pos) -> str:
    """"3", "3-5", "3,7" from positions."""
    ps = sorted(set(pos)); runs = []
    for p in ps:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


# ---- grammar_words --------------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=4)
def _table(iso: str) -> dict:
    t = _config().get("grammar_words", {}).get(iso, {}).get("table")
    raw = json.loads((REPO / t).read_text(encoding="utf-8"))["forms"] if t else {}
    return {tuple(k.split("|")): set(v) for k, v in raw.items()}


def verb_features(spine_db: Path, books) -> tuple[dict, dict]:
    """({key: word key}, {word key: (source, {feature: value})}) for the verbs of `books` (as pass_parts.py)."""
    db = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
    q = ",".join("?" * len(books)); word_of, hvf, feat = {}, {}, {}
    for key, wk in db.execute(f"select key, word_key from spine_words where book in ({q})", list(books)):
        word_of[key] = wk
    for wk, morph in db.execute(f"select word_key, morph from spine_words where book in ({q}) and lexeme like 'hbo:%' and morph like 'V%'", list(books)):
        if len(morph) > 2 and morph[2] in VF:
            hvf[wk] = VF[morph[2]]
    inv = {v: k for k, v in VF.items()}
    for key, lex, morph, pe, nu, te, mo in db.execute(f"select key, lexeme, morph, person, number, tense, mood from spine_words "
                                                       f"where book in ({q}) and key = word_key", list(books)):
        src = (lex or "")[:3]; f = {}
        if src == "hbo" and key in hvf:
            morph = "V?" + inv[hvf[key]]
        if pe or nu:
            f["verb person+number"] = (pe or "u")[:1] + (nu or "u")[:1] if (te or mo or (morph or "").startswith("V")) else None
        if src == "grc" and (te or mo):
            f["verb form"] = (te + " " + mo).strip()
        if src == "hbo" and morph and morph[:1] == "V" and len(morph) > 2 and morph[2] in VF:
            f["verb form"] = VF[morph[2]]
        f = {k: x for k, x in f.items() if x}
        if f and "verb form" in f:
            feat[key] = (src, f)
    return word_of, feat


def grammar_words_entry(entry: str, tokens: list, words: list[str], iso: str, word_of: dict, feat: dict) -> tuple[str, int]:
    """(the widened entry, links widened) of one verse."""
    allow = _table(iso)
    if not entry or not words or not allow:
        return entry, 0
    items = [z.partition(":") for z in entry.split()]
    pos = {int(o): positions(tp) for o, _, tp in items if o.isdigit() and tp != "_"}
    claimed = {p for ps in pos.values() for p in ps}
    by_word, carrier_of = collections.defaultdict(set), {}
    for tk in tokens:
        for key in str(tk[0]).split("+"):
            wk = word_of.get(key)
            if wk is None or tk[3] not in pos:
                continue
            by_word[wk].add(tk[3])
            if key == wk:
                carrier_of[wk] = tk[3]
    low = [w.lower() for w in words]; widened = 0; new = {}
    for wk, carriers in by_word.items():
        if wk not in feat:
            continue
        ps = set().union(*(pos[c] for c in carriers))
        if not ps:
            continue
        src, f = feat[wk]; ok = set().union(*(allow.get((src, k, v), set()) for k, v in f.items()))
        first = min(ps); q = first - 1; add = set()
        while q >= 0 and first - q <= 3 and q not in claimed and q < len(low) and low[q] in ok:
            add.add(q); q -= 1
        if add:
            c = carrier_of.get(wk, min(carriers))
            new[c] = new.get(c, set(pos[c])) | add; claimed |= add; widened += 1
    if not widened:
        return entry, 0
    return " ".join(f"{o}:{fmt(new[int(o)])}" if o.isdigit() and int(o) in new else f"{o}:{tp}" for o, _, tp in items), widened


# ---- verb_article_drop ----------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def finite_verbs() -> frozenset:
    with gzip.open(FINITE, "rt", encoding="utf-8") as f:
        return frozenset(x.strip() for x in f if x.strip())


def article_words(verses) -> set[str]:
    """The edition's article-like words, from (entry, tokens, words) of its Hebrew Bible verses."""
    towrd, fromart = collections.Counter(), collections.Counter()
    for entry, tokens, words in verses:
        if not entry or not words:
            continue
        got = {int(o): positions(tp) for o, _, tp in (z.partition(":") for z in entry.split()) if o.isdigit() and tp != "_"}
        for tk in tokens:
            g = got.get(tk[3])
            if "+" in str(tk[0]) or g is None or len(g) != 1 or g[0] >= len(words):
                continue
            w = words[g[0]].lower(); towrd[w] += 1; fromart[w] += tk[1] == ARTICLE_LEXEME
    return {w for w in towrd if fromart[w] >= 200 and fromart[w] / towrd[w] >= .5}


def drop_srcords(entry: str, tokens: list, words: list[str], art: set[str]) -> set[int]:
    """The carriers whose link (one target word, an article-like one) belongs to a Hebrew finite verb."""
    if not entry or not words or not art:
        return set()
    fin = finite_verbs(); out = set()
    got = {int(o): positions(tp) for o, _, tp in (z.partition(":") for z in entry.split()) if o.isdigit() and tp != "_"}
    for tk in tokens:
        key = str(tk[0]); g = got.get(tk[3])
        if "+" in key or key not in fin or g is None or len(g) != 1 or g[0] >= len(words):
            continue
        if words[g[0]].lower() in art:
            out.add(tk[3])
    return out


def remove_links(entry: str, side_values: dict, drop: set[int]) -> tuple[str, dict]:
    """The entry without the links of carriers `drop`, and the verse's meta values with theirs removed."""
    items = entry.split(); keep = [n for n, z in enumerate(items) if int(z.partition(":")[0]) not in drop]
    out = {}
    for c, v in side_values.items():
        if c in DENSE and len(v) == len(items):
            out[c] = "".join(v[n] for n in keep)
        elif c in DENSE_SPACED and v and len(v.split()) == len(items):
            vs = v.split(); out[c] = " ".join(vs[n] for n in keep)
        elif c in SPARSE:
            out[c] = " ".join(z for z in v.split() if int(z.partition(":")[0]) not in drop)
        else:
            out[c] = v
    return " ".join(items[n] for n in keep), out
