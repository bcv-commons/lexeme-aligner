"""Small-word re-attachment (switch `reattach`, config/language_switches.json; table config/language-switches/reattach.<iso>.json).

A rule MOVES a small target word from the one source word that holds it to a neighbouring source word, by the source grammar of the parts spine.
No linked target word is added or removed. A word is looked at only when exactly one source word holds it; source words are in source order;
positions are visited left to right and each move is seen by the next.
 of-construct       (Hebrew) "of": A has a construct-state noun; B = the next source word, linked, all of it after the word.
 the-construct      (Hebrew) "the": B = the linked source word whose target words start right after it; B has a construct-state noun and no article.
 possessive-suffix  (Hebrew) a possessive: A has no content part; B = the linked source word whose target words start right after it, with a pronoun suffix.
 possessive-pronoun (Greek)  a possessive: A is an article; B = the first genitive personal pronoun among the next three source words (linked or not).
 of-genitive        (Greek)  "of": A has no genitive part; B = the first source word with a genitive part among the next two, linked, all of it after the word.
 of-genitive-np     (Greek)  as of-genitive, but only when A is a content word or an article (never a preposition such as "out of").
 to-article         (Greek)  "to": A is an article; B = the linked source word with a content part whose target words start right after it.
The word goes to B's linked content carrier (else B's first linked unit; for an unlinked B, B's carrying unit as a new entry item). An item left
without a target word is removed. Measured: small_word_reattach_v1 (research's verdict 2026-12-09: the first four rules adoptable for English;
of-genitive and to-article not); pipeline/work/small-word-reattach/RESULT.md. of-genitive-np: near_miss_eng_v1 (research's verdict 2026-12-11:
adoptable for English, F1 +.0044 / +.0030 on unread NT books; pipeline/work/near-miss/)."""
from __future__ import annotations

import collections
import json
import sqlite3
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RULE = "small-word-reattach/1 (a small word moves to the neighbouring source word its grammar names: {rules})"
RULES = ("of-construct", "the-construct", "possessive-suffix", "possessive-pronoun", "of-genitive", "to-article", "of-genitive-np")
ART = {"hbo:1886a", "grc:3588"}
PRON = {"grc:846", "grc:1473", "grc:4771", "grc:2249", "grc:5210", "grc:1438", "grc:4572", "grc:1683"}
DENSE = ("method", "conf", "runs")
DENSE_SPACED = ("rend", "pairs", "lexn", "dom")
COUNTS = ("rend", "pairs", "lexn")                    # a new item has no count of its own: 0 (= withheld, as the card defines it)


def table(path: str | Path) -> dict:
    raw = json.loads((REPO / path).read_text(encoding="utf-8"))
    return {k: set(v) for k, v in raw.items() if k != "_doc"}


def word_parts(spine_db, books) -> dict:
    """source word id (first 11 characters of a part id) -> its parts, from the parts spine."""
    db = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
    F: dict = collections.defaultdict(list)
    q = ",".join("?" * len(books))
    for key, lex, cont, kind, state, case, te, mo, morph in db.execute(
            f"select key,lexeme,is_content,part_kind,state,case_,tense,mood,morph from spine_words where book in ({q}) "
            f"order by book,chapter,verse,idx", list(books)):
        F[key[:11]].append({"lex": lex or "", "cont": bool(cont), "kind": kind or "", "state": state or "", "case": case or "",
                            "verb": bool(te or mo or (morph or "").startswith("V"))})
    db.close()
    return F


def _positions(tp: str) -> list[int]:
    out = []
    for y in tp.split(","):
        a, _, b = y.partition("-")
        if a.isdigit():
            out += list(range(int(a), int(b) + 1)) if b.isdigit() else [int(a)]
    return out


def _fmt(pos) -> str:
    ps = sorted(set(pos)); runs = []
    for p in ps:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def reattach(entry: str, units: list, tokens: list, words: list[str], F: dict, tab: dict, rules=RULES) -> tuple[str, list, dict]:
    """(new entry, moves [(rule, position, from word, to word)], {new item srcOrd: the srcOrd whose meta values it takes}) of one verse.
    `words` lower-cased. An entry with an item this rule does not know (`_`) is left as it is."""
    if not entry or not words or not tab:
        return entry, [], {}
    items = [z.partition(":") for z in entry.split()]
    if not all(o.isdigit() and tp != "_" for o, _, tp in items):
        return entry, [], {}
    pos = {int(o): set(_positions(tp)) for o, _, tp in items}
    if any(o >= len(units) for o in pos) or any(p >= len(words) for ps in pos.values() for p in ps):
        return entry, [], {}
    wid = lambda o: units[o][0][:11]
    order = list(dict.fromkeys(u[0][:11] for u in units)); at = {w: i for i, w in enumerate(order)}
    O: dict = collections.defaultdict(set)
    for o, ps in pos.items():
        O[wid(o)] |= ps
    carrier_content = {tk[3] for tk in tokens if tk[2]}
    has = lambda w, **kw: any(all(x[a] == v for a, v in kw.items()) for x in F.get(w, ()))
    noun = lambda w, **kw: any(x["cont"] and not x["verb"] and all(x[a] == v for a, v in kw.items()) for x in F.get(w, ()))
    content = lambda w: any(x["cont"] for x in F.get(w, ()))
    article = lambda w: any(x["lex"] in ART for x in F.get(w, ()))
    src = lambda w: next((x["lex"][:3] for x in F.get(w, ()) if x["lex"]), "")
    starts_after = lambda p, a: [w for w in order if w != a and O.get(w) and min(O[w]) == p + 1]
    moves, origin = [], {}
    for p, word in enumerate(words):
        own = [w for w, ps in O.items() if p in ps]
        if len(own) != 1:
            continue
        a = own[0]; s = src(a); nxt = order[at[a] + 1:at[a] + 4]; rule = b = None
        if word in tab.get("of", ()) and s == "hbo" and "of-construct" in rules:
            if noun(a, state="construct") and nxt and O.get(nxt[0]) and min(O[nxt[0]]) > p:
                rule, b = "of-construct", nxt[0]
        elif word in tab.get("of", ()) and s == "grc" and "of-genitive" in rules:
            g = [w for w in nxt[:2] if has(w, case="genitive")]
            if not has(a, case="genitive") and g and O.get(g[0]) and min(O[g[0]]) > p:
                rule, b = "of-genitive", g[0]
        elif word in tab.get("of", ()) and s == "grc" and "of-genitive-np" in rules:
            g = [w for w in nxt[:2] if has(w, case="genitive")]
            if not has(a, case="genitive") and (content(a) or article(a)) and g and O.get(g[0]) and min(O[g[0]]) > p:
                rule, b = "of-genitive-np", g[0]
        elif word in tab.get("the", ()) and s == "hbo" and "the-construct" in rules:
            c = starts_after(p, a)
            if c and noun(c[0], state="construct") and not article(c[0]):
                rule, b = "the-construct", c[0]
        elif word in tab.get("possessive", ()) and s == "hbo" and "possessive-suffix" in rules:
            c = [w for w in starts_after(p, a) if has(w, kind="suffix")]
            if not content(a) and c:
                rule, b = "possessive-suffix", c[0]
        elif word in tab.get("possessive", ()) and s == "grc" and "possessive-pronoun" in rules:
            pr = [w for w in nxt[:3] if any(x["lex"] in PRON and x["case"] == "genitive" for x in F.get(w, ()))]
            if article(a) and pr:
                rule, b = "possessive-pronoun", pr[0]
        elif word in tab.get("to", ()) and s == "grc" and "to-article" in rules:
            c = [w for w in starts_after(p, a) if content(w)]
            if article(a) and c:
                rule, b = "to-article", c[0]
        if not rule:
            continue
        linked = sorted((o for o in pos if wid(o) == b and pos[o]), key=lambda o: (o not in carrier_content, o))
        car = linked or sorted((tk[3] for tk in tokens if str(tk[0])[:11] == b and tk[3] < len(units)),
                               key=lambda o: (o not in carrier_content, o))
        if not car:
            continue
        frm = next(o for o in sorted(pos) if wid(o) == a and p in pos[o])
        for o in pos:
            if wid(o) == a:
                pos[o].discard(p)
        if car[0] not in pos:
            pos[car[0]] = set(); origin[car[0]] = frm
        pos[car[0]].add(p); O[a].discard(p); O[b].add(p); moves.append((rule, p, a, b))
    if not moves:
        return entry, [], {}
    return " ".join(f"{o}:{_fmt(ps)}" for o, ps in sorted(pos.items()) if ps), moves, {o: f for o, f in origin.items() if pos[o]}


def realign(old_entry: str, new_entry: str, origin: dict, side_values: dict) -> dict:
    """The verse's meta values for `new_entry`: kept items keep theirs, removed items lose theirs, a new item takes its origin's
    method / conf / dom / runs and 0 in the counts."""
    old = [int(z.partition(":")[0]) for z in old_entry.split()]; new = [int(z.partition(":")[0]) for z in new_entry.split()]
    at = {o: n for n, o in enumerate(old)}; out = {}
    for c, v in side_values.items():
        if c in DENSE and len(v) == len(old):
            out[c] = "".join(v[at[o]] if o in at else v[at[origin[o]]] for o in new)
        elif c in DENSE_SPACED and v and len(v.split()) == len(old):
            vs = v.split()
            out[c] = " ".join(vs[at[o]] if o in at else ("0" if c in COUNTS else vs[at[origin[o]]]) for o in new)
        elif c in DENSE + DENSE_SPACED and v:
            raise ValueError(f"small_word_reattach: channel {c} does not match the entry")
        elif v and c in ("contested", "bonus", "rule", "parts", "fn"):
            out[c] = " ".join(z for z in v.split() if int(z.partition(":")[0]) in set(new))
        else:
            out[c] = v
    return out
