"""The Bantu splitter (experimental, family-general): every word type of an edition -> labelled parts.

    verb      [prefix units ...] root(+extensions) final-vowel [enclitic]      verbs2 (syllable chain + stems from translation families)
    noun      [joined particle] [augment] [class prefix] stem                  the noun cut's tables (<work>/nouncut/<iso>/<tag>/nouns.tsv)
    concord   concord | stem   for a word whose rest occurs after >= 3 different concords (possessives, 'all', 'having' ...)
    other     whole (names, particles, words with no evidence)
Reads: words.words(ed) (word statistics from the word alignment, <work>/cache/<tag>.words.json.gz), the noun cut's nouns.tsv /
classes.tsv (<work>/nouncut/<iso>/<tag>/). No word list of any language.
Writes: <work>/out/<tag>.split.json.gz  {"stats": {...}, "words": {word: [[text, label], ...]}}  (main() also returns the coverage).

    python -m lexeme_aligner family-split split --tag TAG --iso ISO [--ref REFERENCE.parquet]
"""
import collections, gzip, json, os

from .. import words as data
from . import verbs2

VOW = set("aeiou")


def verb_labels(p, m):
    """labels by place: [v.pre] v.subject [v.tam ...] [v.object] root [v.ext ...] v.final [v.post]. The subject is the first
    grounded subject form among the first two places; the last place before the stem is an object when it is a concord form and
    either a tense place stands before it or the form is (almost) never followed by another place (a|mu|kol|e)."""
    us, st = p
    conc = m.sm | m.glides
    inf = getattr(m, "inf_chain", None)
    if inf and tuple(us[:len(inf)]) == inf and len(us) <= len(inf) + 1:
        # the infinitive: its chain, then at most an object place (ku|m|pend|a)
        labels = ["v.inf"] * len(inf) + ["v.object" if us[-1] in conc else "v.tam"] * (len(us) - len(inf))
        return _stem_labels(p, m, list(zip(us, labels)))
    si = next((k for k in (0, 1) if k < len(us) and us[k] in conc), None)
    labels = []
    for k, u in enumerate(us):
        if si is None:
            labels.append("v.pre" if k == 0 else "v.tam")
        elif k < si:
            labels.append("v.neg" if u in m.neg else "v.pre")
        elif k == si:
            labels.append("v.subject")
        elif k == len(us) - 1 and u in conc and (k > si + 1 or m.medial[u] <= 0.03 * (m.medial[u] + m.prestem[u])):
            labels.append("v.object")
        else:
            labels.append("v.tam")
    return _stem_labels(p, m, list(zip(us, labels)))


def _stem_labels(p, m, out):
    us, st = p
    pieces = verbs2.parts(p, m, ext=True)[len(us):]
    r, e = m.cut_stem(st)
    if len(pieces) == 1:
        return out + [(pieces[0], "v.stem")]
    out.append((pieces[0], "v.root"))
    rest = pieces[1:]
    post = rest[-1] if len(rest) >= 2 and rest[-1] in m.post else None
    if post:
        rest = rest[:-1]
    for x in rest[:-1]:
        out.append((x, "v.ext"))
    out.append((rest[-1], "v.final"))
    if post:
        out.append((post, "v.post"))
    return out


def infinitive_chain(m, W, min_types=100):
    """the prefix chain of the infinitive (ku-, o|ku-, uku-): of the chains of 1-2 places, the one with the most verb types among
    those whose words are rarely linked to a source verb WITH a person (a finite verb): under half the rate of all verbs"""
    by = collections.defaultdict(lambda: [0, 0, 0])
    tot = [0, 0]
    for w, (us, st) in m.best.items():
        e = W[w]
        nv, npn = e["pos"].get("verb", 0), sum(e["pn"].values())
        tot[0] += nv; tot[1] += npn
        if 1 <= len(us) <= 2:
            r = by[tuple(us)]
            r[0] += 1; r[1] += nv; r[2] += npn
    base = tot[1] / max(tot[0], 1)
    cand = [(r[0], ch) for ch, r in by.items() if r[0] >= min_types and r[1] >= 50 and r[2] / r[1] < 0.5 * base]
    return max(cand)[1] if cand else None


def noun_parts(r):
    out = []
    if r["augment"]:
        out.append((r["augment"], "n.augment"))
    if r["prefix"]:
        out.append((r["prefix"], "n.class"))
    out.append((r["stem"], "n.stem"))
    return out


def analyse(ed, log=None, W=None, syllable=None):
    W = W if W is not None else data.words(ed)
    fix_on = os.environ.get("FAMILY_SPLIT_NOUN_FIX") == "1"          # one noun, one cut (bantu/noun_fix.py); off unless asked for
    syllable = syllable or os.environ.get("FAMILY_SPLIT_NOUN_FIX_SYLLABLE")
    if fix_on and syllable is None:
        # the repair's syllable rule in two forms, the edition's own split decides: the form with the higher evidence of the verdict
        # is kept, "gated" on a tie. The open form is the truer cut but shows a sound change as two stems.
        from .. import verdict
        best, seen = None, {}
        for form in ("gated", "open"):
            r = analyse(ed, log=log, W=W, syllable=form)
            seen[form] = verdict.judge({w: [t for t, _l in ps] for w, ps in r[0].items()}, W)["evidence"]
            best = best if best and best[0] >= seen[form] else (seen[form], form, r)
        best[2][1]["noun_fix_syllable_rule"] = {"chosen": best[1], "evidence": seen}
        return best[2]
    A, m, G = verbs2.analyse(W)
    # v.inf stays a declared kind without an assignment: infinitive_chain() (few finite-verb links) picked a-ki- for Swahili and
    # e-ya- for Luganda on 2026-12-01 - wrong; the dump has no source infinitive flag for Hebrew. The language layer names it.
    m.inf_chain = None
    nouns = {}
    for r in data.table(ed, "nouns"):
        s = data.plain(r["surface"])
        if (r["augment"] + r["prefix"] + r["stem"]) == s:
            nouns[s] = r
    noun_fix_report = None
    if fix_on:
        from . import noun_fix
        nouns, noun_fix_report = noun_fix.fix(nouns, W, set(A) & set(m.best), syllable=syllable)
    out, kind = {}, {}
    majority = lambda e: max(e["pos"], key=e["pos"].get) if e["pos"] else None
    # joined particles in front of a noun: P + noun, or P (ending in a vowel) + the noun without its initial vowel (le|zihlahla)
    pre = collections.defaultdict(set)
    cand = {}
    for w, e in W.items():
        if w in nouns or w in A or not w.isalpha() or len(w) < 4:
            continue
        for k in (1, 2, 3):
            P, rest = w[:k], w[k:]
            if P[-1] not in VOW:
                continue
            if rest in nouns:
                pre[P].add(rest); cand.setdefault(w, []).append((P, rest, False))
            for v in sorted(VOW):
                if (v + rest) in nouns and nouns[v + rest]["augment"]:
                    pre[P].add(v + rest); cand.setdefault(w, []).append((P, v + rest, True))
    top = lambda w: max(W[w]["lex"], key=W[w]["lex"].get) if W.get(w, {}).get("lex") else None
    # a joined particle keeps the noun's meaning: the noun's main source word is among the joined word's source words. Measured
    # 2026-12-01: real joined particles .40-.60 of their words (Ndebele la/le/lo, Shona na/ne/pa/mu, Chichewa ya/wa/la), chance
    # look-alikes .05-.30 (verb prefixes before a string that happens to be a noun; Swahili and Luganda have none above .32)
    same = collections.defaultdict(list)
    for w, cs in cand.items():
        for P, n, _f in cs:
            if W[w]["lex"] and top(n):
                same[P].append(top(n) in W[w]["lex"])
    particles = {P for P in pre if len(same[P]) >= 30 and sum(same[P]) >= 0.33 * len(same[P])}
    cand = {w: [c for c in cs if c[0] in particles and top(c[1]) in W[w]["lex"]] for w, cs in cand.items()}
    cand = {w: cs for w, cs in cand.items() if cs}
    # concord words: front = a concord of the class table, rest seen after >= 3 different concords
    fronts = set()
    for r in data.table(ed, "classes"):
        if r["role"] in ("possessive", "quantifier", "of"):
            f = data.plain(r["form"].strip("-"))
            if f:
                fronts.add(f)
                if r["role"] == "of" and len(f) > 1 and f[-1] in VOW:
                    fronts.add(f[:-1])
    stems = collections.defaultdict(set)
    for w, e in W.items():
        if w in A or w in nouns or not w.isalpha():
            continue
        for f in fronts:
            if w.startswith(f) and len(w) - len(f) >= 2:
                stems[w[len(f):]].add(f)
    cstems = {s for s, fs in stems.items() if len(fs) >= 3}
    # what a root means: the main source words of the verb types that have it
    rootlex = collections.defaultdict(collections.Counter)
    for w, p in m.best.items():
        t = top(w)
        if t:
            rootlex[m.cut_stem(p[1])[0]][t] += 1

    def verb_like(w, p):
        """the word's own source words are among those of its root's other words"""
        rl = rootlex.get(m.cut_stem(p[1])[0])
        if not rl:
            return False
        good = {L for L, n in rl.items() if n >= 2}
        return any(L in good for L in W[w]["lex"])

    for w, e in W.items():
        if not w.isalpha() or len(w) < 3:
            out[w], kind[w] = [(w, "whole")], "other"
            continue
        maj = majority(e)
        if w in A and w in m.best:
            out[w], kind[w] = verb_labels(m.best[w], m), "verb"
        elif w in nouns:
            out[w], kind[w] = noun_parts(nouns[w]), "noun"
        elif maj == "name":
            out[w], kind[w] = [(w, "whole")], "name"
        elif w in cand and any(P in particles for P, _n, _f in cand[w]):
            # the longest noun; of two rows that fit (i|li|zwi and e|lizwi behind ye|lizwi) the one seen more often, then by
            # its spelling: the order of a set decided this until 2026-12-02 and moved from run to run
            P, n, fused = min((c for c in cand[w] if c[0] in particles), key=lambda c: (len(c[0]), c[2], -W.get(c[1], {}).get("n", 0), c[1]))
            np_ = noun_parts(nouns[n])
            if fused:                                        # the particle's vowel has taken the place of the noun's first vowel
                np_ = [(t, l) for t, l in np_]
                first = np_[0][0][1:]
                np_ = ([(first, np_[0][1])] if first else []) + np_[1:]
            out[w], kind[w] = [(P, "n.particle")] + np_, "noun"
        else:
            vshare = e["pos"].get("verb", 0) / max(sum(e["pos"].values()), 1)
            pw = [p for p in m.parses(w) if p[0] and m.root.get(m.cut_stem(p[1])[0], 0) >= 3
                  and ((set(m.cut_stem(p[1])[0]) & VOW) or m.cut_stem(p[1])[0] in m.famroots.get(w, ()))]
            c = None
            for f in sorted(fronts, key=len, reverse=True):
                if w.startswith(f) and w[len(f):] in cstems:
                    c = [(f, "c.concord"), (w[len(f):], "c.stem")]
                    break
            bp = max(pw, key=m.score) if pw else None
            # a verb form outside the verb types (the word alignment tied it to a noun, a conjunction, or to nothing): cut when
            # its source words are those of its root (a|na|wa|oko|a "he saves them" for "saviour"; tu|wez|e after "so that")
            # ... or when the form itself is plainly a verb: >= 2 prefix places before a well-known stem of two syllables or more
            plain_verb = bp and maj != "name" and len(bp[0]) >= 2 and len(w) >= 7 and m.stem.get(bp[1], 0) >= 5 \
                and bool(set(m.cut_stem(bp[1])[0]) & VOW)
            # a concord word has a short closed stem (-angu, -ote, -onna); a long rest that parses as a verb is a verb with a
            # one-consonant subject form (b|aleetera = ba|leet|er|a)
            if c and bp and len(c[1][0]) > 5 and m.stem.get(bp[1], 0) >= 3:
                c, plain_verb = None, maj != "name"
            if bp and (vshare >= 0.3 or verb_like(w, bp) or plain_verb):
                out[w], kind[w] = verb_labels(bp, m), "verb"
            elif c:
                out[w], kind[w] = c, "concord"
            else:
                out[w], kind[w] = [(w, "whole")], "other"
    vowel_root_report = None
    if os.environ.get("FAMILY_SPLIT_VOWEL_ROOT") == "1":             # a verb root that begins with a vowel (bantu/vowel_root.py); off unless asked for
        from . import vowel_root
        out, vowel_root_report = vowel_root.fix(out, W)
    for w, ps in out.items():
        assert "".join(t for t, _l in ps) == w, (w, ps)
    tok = collections.Counter(); div = collections.Counter(); parts_n = 0
    for w, e in W.items():
        tok[kind[w]] += e["n"]
        if len(out[w]) > 1:
            div[kind[w]] += e["n"]; parts_n += e["n"] * len(out[w])
    N = sum(tok.values())
    stats = {"tag": ed.tag, "tokens": N, "types": len(W), "divided": round(sum(div.values()) / N, 3),
             "parts_per_divided": round(parts_n / max(sum(div.values()), 1), 2),
             "tokens_by_kind": {k: round(v / N, 3) for k, v in tok.most_common()},
             "divided_by_kind": {k: round(div[k] / max(tok[k], 1), 3) for k in tok},
             "particles": sorted(particles), "concord_stems": len(cstems), "verb_endings": sorted(m.endings, key=lambda x: -m.end[x])[:30],
             "enclitics": sorted(m.post), "infinitive": list(m.inf_chain) if m.inf_chain else None,
             "verb_tokens_consonant_root": round(sum(W[w]["n"] for w, ps in out.items() if kind[w] == "verb" and
                                                     any(l == "v.root" and not (set(t) & VOW) for t, l in ps)) / max(tok["verb"], 1), 3), "subject_forms": sorted(m.sm), "neg_forms": sorted(m.neg)}
    if noun_fix_report:
        stats["noun_fix"] = noun_fix_report
    if vowel_root_report:
        stats["vowel_root"] = vowel_root_report
    return out, stats, m


def save(ed, out, stats):
    from . import object_rule                                         # family object rule on the open cut; off unless asked for
    if object_rule.on():
        out, stats["object_rule"] = object_rule.apply(out, stats.get("subject_forms", []))
    else:
        stats["object_rule"] = "off"
    ed.out.mkdir(parents=True, exist_ok=True)
    with gzip.open(ed.out / f"{ed.tag}.split.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"stats": stats, "words": out}, f, ensure_ascii=False)


def splitter(out):
    """written word -> part texts, for refs.score"""
    def f(w):
        ps = out.get(data.plain(w))
        return verbs2.respell(w, [t for t, _l in ps]) if ps else [w]
    return f


def _merge_ext(ps):
    o = []
    for t, l in ps:
        if l == "v.ext" and o:
            o[-1] += t
        else:
            o.append(t)
    return o


def main(ed, ref=None):
    """split one edition, save it; `ref`: a reference split file (refs.load) to score the boundaries against"""
    out, stats, m = analyse(ed)
    save(ed, out, stats)
    res = {"stats": stats}
    if ref:
        from .. import refs
        merged = lambda w: (lambda ps: verbs2.respell(w, _merge_ext(ps)) if ps else [w])(out.get(data.plain(w)))
        res["ref"] = {"strict": refs.score(splitter(out), ref), "extensions kept in the root": refs.score(merged, ref),
                      "syllable-boundary cuts": refs.score(merged, ref, neutral=True)}
    return res
