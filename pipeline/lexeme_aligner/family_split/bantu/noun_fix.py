"""One noun, one cut: repairs of the noun table's rows before the splitter uses them (2026-12-02; found by reading
make-tanakh-research's lemma -> stem file: one stem in two shapes). Family rule + what the edition's own rows show; no word list.

  R1  the prefix's vowel stands on the stem (Ganda e|k|igambo, e|b|igambo, o|b|ulamu): a prefix of consonants only, whose
      rows have ONE stem-initial vowel far more often than chance, and that vowel is the vowel of a class with this consonant in
      the family table  ->  the vowel goes to the prefix (e|ki|gambo). A stem that really begins with a vowel keeps a glide or a
      long vowel in the spelling (e|ky|alo, e|r|iiso) and is not touched.
  R2  a prefix longer than a syllable (Ganda o|mul|iro, e|mir|embe; Shona mak|ore): the prefix ends after its vowel when that
      shorter prefix is one the edition has (o|mu|liro). A nasal with the stem's consonant (Ndebele i|nk|osi) -> the nasal alone.
  R3  the same noun with and without its augment is cut alike (bantu like a|ba|ntu, kintu like e|ki|ntu), when the two words
      have a source word in common.
Returns (rows by surface, report). Rows keep every column; `fix` names the rule.

Off unless asked for: bantu.split.analyse runs it under $FAMILY_SPLIT_NOUN_FIX=1 and lets the edition's own split choose the form
of R2 (`syllable`: "gated" moves a noun only when no noun of its stem loses its other forms; "open" moves every one)."""
import collections
import re

from .. import family_data

VOW = set("aeiou")
VOWX = VOW | set("ɛɔəɨʉɪʊ")              # the vowel letters of the editions' own spelling (R2 only; the family table has a e i o u)
MARKS = set("ꞌʼ'’ʻ`")                    # written after a syllabic nasal (mꞌ, nʼ): part of the prefix
MIN_ROWS, SHARE, SHARE_REFLEX, MIN_PREFIX_ROWS = 10, 0.25, 0.5, 5


def family_vowels(fam):
    """{(consonant reflex, class): {vowel: 'proto' | 'reflex'}} for the classes that have a prefix of consonant + vowel"""
    out = collections.defaultdict(dict)
    less = {str(c) for c in fam.get("prefixless_classes", ())}
    for c, sh in fam["proto"].items():
        C, V = sh["noun"]
        if c in less or not V:
            continue
        for r in fam["reflex"].get(C, [C]):
            if not r or set(r) & VOW:
                continue
            for v in fam["vowel_reflex"].get(V, [V]):
                if v in VOW:
                    out[(r, c)][v] = "proto" if v == V else "reflex"
    return out


def fix(nouns, W, verbs=frozenset(), fam=None, rules=("R1", "R2", "R3"), syllable="gated"):
    fam = fam or family_data.load()["noun_classes"]
    FV = family_vowels(fam)
    rows = {s: dict(r) for s, r in nouns.items()}
    rep, ex = collections.Counter(), collections.defaultdict(list)
    tok = lambda w: W.get(w, {}).get("n", 0)
    cut = lambda r: bool(r["prefix"])

    def note(rule, s, r, old):
        rep[rule + ": rows"] += 1; rep[rule + ": tokens"] += tok(s)
        r["fix"] = rule
        if len(ex[rule]) < 14:
            ex[rule].append(f"{old} -> {r['augment']}|{r['prefix']}|{r['stem']}")

    ON = set(rules)
    # R2: a prefix longer than a syllable
    # (family-wide trial 2026-12-02, 122 editions: the first form of this rule lowered the evidence in 49. Three causes, now closed:
    #  a vowel letter outside a e i o u was read as a consonant (mɛ|sa -> m|ɛsa); a mark written after a syllabic nasal was moved
    #  to the stem (mꞌ|ngʼanda -> m|ꞌngʼanda); and a move that parts a stem from its other forms (Makonde nn|ungu, mil|ungu ->
    #  n|nungu, mi|lungu: the sound change after the nasal makes two stems of one). So: the edition's own vowel letters, marks stay,
    #  and a row moves only when its stem is then shared by at least as many nouns as before - one stem, one cut.)
    have = collections.Counter(r["prefix"] for r in rows.values() if cut(r))
    V_, M_ = "".join(sorted(VOWX)), "".join(sorted(MARKS))
    cand = {}
    for s, r in rows.items() if "R2" in ON else ():
        p = r["prefix"]
        if not cut(r) or set(p) & MARKS:
            continue
        m = re.fullmatch(f"([^{V_}]*[{V_}])([^{V_}{M_}]+)", p) or re.fullmatch(f"([nm])([^{V_}{M_}wy]+)", p)
        if m and have[m.group(1)] >= MIN_PREFIX_ROWS and not (m.group(2) in "wy" and r["stem"][:1] in VOWX):
            cand[s] = (m.group(1), m.group(2) + r["stem"])
    # decided for the nouns of one stem together: if any of them (moved or left) would then share its stem with fewer nouns than
    # before, none of them moves (Ngulu mil|ungu went to mi|lungu beside other -lungu nouns and left mn|ungu alone)
    before = collections.Counter(r["stem"] for r in rows.values() if cut(r))
    group = collections.defaultdict(list)
    for s, r in rows.items():
        if cut(r):
            group[r["stem"]].append(s)
    live = set(cand)
    while syllable != "open":                          # open: every candidate moves; chosen per edition in bantu.split.analyse
        new = lambda s: cand[s][1] if s in live else rows[s]["stem"]
        after = collections.Counter(new(s) for s, r in rows.items() if cut(r))
        drop = {s for S, g in group.items() if any(x in live for x in g) and any(after[new(x)] < before[S] for x in g) for s in g if s in live}
        if not drop:
            break
        live -= drop
    for s in sorted(cand, key=lambda x: -tok(x)):
        r = rows[s]
        if s not in live:
            rep["R2 not moved, the stem would lose its other forms: rows"] += 1; rep["R2 not moved, the stem would lose its other forms: tokens"] += tok(s)
            continue
        old = f"{r['augment']}|{r['prefix']}|{r['stem']}"
        r["prefix"], r["stem"] = cand[s]
        note("R2 prefix longer than a syllable", s, r, old)
    # R1: the prefix's vowel on the stem. Learned from the rows that have a class: the vowel must be that class's vowel in the
    # family table (Ndebele i|s|andla is class 7, whose vowel is i: a stem in a- stays; Swahili ch|akula the same).
    classes = lambda r: [c for c in r.get("class", "").split("/") if c]
    bare = lambda p: bool(p) and not (set(p) & VOW) and p[-1] not in "wy"
    lead = lambda r: r["stem"][0] if len(r["stem"]) >= 3 and r["stem"][0] in VOW and r["stem"][1] not in VOW else None
    seen, of = collections.Counter(), collections.Counter()
    for r in rows.values():
        if bare(r["prefix"]):
            for c in classes(r):
                if (r["prefix"], c) in FV:
                    of[(r["prefix"], c)] += 1
                    if lead(r) in FV[(r["prefix"], c)]:
                        seen[(r["prefix"], c, lead(r))] += 1
    learned = {}
    for (p, c, v), k in seen.items():
        kind = FV[(p, c)][v]
        if k >= MIN_ROWS and k / of[(p, c)] >= (SHARE if kind == "proto" else SHARE_REFLEX):
            learned[(p, v)] = learned.get((p, v), []) + [[c, k, of[(p, c)], kind]]
    for s_, r in sorted(rows.items(), key=lambda x: -tok(x[0])):
        p, v = r["prefix"], lead(r)
        if "R1" in ON and bare(p) and (p, v) in learned and (not classes(r) or any(c == x[0] for c in classes(r) for x in learned[(p, v)])):
            old = f"{r['augment']}|{p}|{r['stem']}"
            r["prefix"], r["stem"] = p + v, r["stem"][1:]
            note("R1 the prefix's vowel", s_, r, old)
    # R3: with and without the augment
    top = lambda w: max(W[w]["lex"], key=W[w]["lex"].get) if W.get(w, {}).get("lex") else None
    akin = lambda a, b: bool(top(a) and top(a) in W.get(b, {}).get("lex", {})) or bool(top(b) and top(b) in W.get(a, {}).get("lex", {}))
    augs = collections.Counter((r["augment"], r["prefix"]) for r in rows.values() if cut(r) and r["augment"])
    new = {}
    for s, r in rows.items():
        if not cut(r) or "R3" not in ON:
            continue
        if r["augment"]:
            twins = [(r["prefix"] + r["stem"], "")]
        else:
            twins = [(a + s, a) for (a, p), k in augs.items() if p == r["prefix"] and k >= 3]
        for w, a in twins:
            o = rows.get(w)
            if w not in W or w in verbs or w in new or (o and cut(o)) or not akin(s, w):
                continue
            new[w] = {**(o or r), "surface": w, "augment": a, "prefix": r["prefix"], "stem": r["stem"]}
            note("R3 as the same noun " + ("without" if r["augment"] else "with") + " its augment", w, new[w],
                 f"{(o or {}).get('augment', '')}|{(o or {}).get('prefix', '')}|{(o or {}).get('stem', w) if o else w + ' (no row)'}")
    rows.update(new)
    for s, r in rows.items():
        assert r["augment"] + r["prefix"] + r["stem"] == s or (nouns.get(s) and nouns[s]["augment"] + nouns[s]["prefix"] + nouns[s]["stem"] != s), (s, r)
    return rows, {"counts": dict(rep), "prefix vowels learned [class, rows, rows of the prefix in the class, family]": {f"{p}+{v}": k for (p, v), k in sorted(learned.items())},
                  "examples": dict(ex)}
