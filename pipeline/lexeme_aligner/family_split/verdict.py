"""Verdict on a split, from the split itself and the WORD alignment we already have (no alignment of the parts is run).

A split is {plain word: [part texts]} (labels optional). What a right cut looks like, measured on any split:

  reuse       the cores recur: share of the content-word tokens whose core (longest part) stands in >= 2 different frames (the
              rest of the word); a word left whole counts as not reused
  coherence   the cores mean something: share of divided tokens whose main source word is also the main source word of another
              word with the same core (pend- in a|na|pend|a and wa|li|pend|a both render "love")
  closed      the other parts are a closed class: share of non-core part tokens covered by the 40 most frequent forms
  grounded    the other parts carry grammar: share of non-core part tokens whose form predicts a source feature (person/number,
              subject noun class, negation, object pronoun, tense, verb stem) on word types it was not chosen on (lift >= 1.5)
  coverage    share of tokens divided; of the tokens of verbs; of the tokens of nouns

Each is also computed for a PLACEBO: the same words, the same number of cuts, every cut moved one letter. A split passes on the
margin over its placebo (and floors), not on how many parts got a link.

Reads: a split file {"words": {word: [[text, label], ...]}} (default <work>/out/<tag>.split.json.gz) and the word statistics
(words.words(ed), or words.generic(ed) for a split of any family). Writes: <work>/out/<tag>.verdict.json; with --heldout
<work>/out/<tag>.heldout.json.

    python -m lexeme_aligner family-split verdict --tag TAG --iso ISO [--split FILE] [--generic] [--heldout]
"""
import collections, gzip, hashlib, json, math

from . import words as data

RULE = "split-evidence-2026-12-01"
KEYS = ("reuse", "reuse_divided", "coherence", "closed", "economy", "grounded")
# calibrated on swh_ulb / zin_wbt against the reference splits and their degraded variants (calib.py, out/calib.*.json)
PLACE = {"coherence": 0.08, "closed": 0.20}        # margins over the placebo: the cuts stand in the right places
# floors: enough is cut - inside the divided words (their cores recur), and of the verbs and the nouns
AMOUNT = {"reuse_divided": 0.75, "verb_divided": 0.80, "noun_divided": 0.30}


def core_index(parts):
    """the longest part; of equals the last one that is not a final single vowel"""
    best = 0
    for i, p in enumerate(parts):
        if len(p) > len(parts[best]) or (len(p) == len(parts[best]) and not (i == len(parts) - 1 and len(p) == 1)):
            best = i
    return best


def placebo(parts):
    """every cut one letter to the right (to the left where the right is the word end or another cut)"""
    w = "".join(parts)
    cs, at = [], 0
    for p in parts[:-1]:
        at += len(p)
        cs.append(at)
    new = set()
    for c in cs:
        for d in (1, -1, 2, -2):
            x = c + d
            if 0 < x < len(w) and x not in new and x not in cs:
                new.add(x)
                break
    out, prev = [], 0
    for c in sorted(new):
        out.append(w[prev:c]); prev = c
    out.append(w[prev:])
    return out


def _half(w):
    return hashlib.md5(w.encode()).digest()[0] & 1


def _feats(e):
    f = collections.Counter()
    for k, n in e.get("pn", {}).items(): f["p:" + k] += n
    for k, n in e.get("subj", {}).items(): f["c:" + k] += n
    for k, n in e.get("tense", {}).items(): f["t:" + k] += n
    for k, n in e.get("stem", {}).items(): f["s:" + k] += n
    if e.get("neg"): f["neg"] += e["neg"]
    if e.get("obj"): f["obj"] += e["obj"]
    return f


CONTENT = ("verb", "noun", "adj")


def measure(S, W, words=None):
    """S {word: [parts]}; W word statistics; words = the word set to judge (default: the content words of W: verb, noun, adjective
    by the main source class of their links; names and function words are not judged)"""
    maj = lambda e: max(e["pos"], key=e["pos"].get) if e["pos"] else None
    if words is None:
        words = [w for w in W if maj(W[w]) in CONTENT and w.isalpha()]
    words = [w for w in words if w in W]
    tok = sum(W[w]["n"] for w in words) or 1
    P = {w: (S[w] if w in S and "".join(S[w]) == w else [w]) for w in words}
    div = [w for w in words if len(P[w]) > 1]
    dset = set(div)
    dtok = sum(W[w]["n"] for w in div) or 1
    out = {"divided": sum(W[w]["n"] for w in div) / tok}
    for kind in ("verb", "noun"):
        ws = [w for w in words if maj(W[w]) == kind]
        out[kind + "_divided"] = (sum(W[w]["n"] for w in ws if w in dset) / (sum(W[w]["n"] for w in ws) or 1)) if ws else None
    core, frames = {}, collections.defaultdict(set)
    for w in words:
        ps = P[w]
        i = core_index(ps)
        core[w] = ps[i]
        frames[ps[i]].add(("".join(ps[:i]), "".join(ps[i + 1:])))
    # reuse: over ALL judged tokens (a word left whole has a core nobody shares); >= 2 frames:
    # a noun stem has its singular and its plural prefix, a verb root many more
    out["reuse"] = sum(W[w]["n"] for w in words if len(frames[core[w]]) >= 2) / tok
    # ... and over the divided tokens alone: a noun that has no prefix (a prefixless class, loans) is rightly whole
    out["reuse_divided"] = sum(W[w]["n"] for w in div if len(frames[core[w]]) >= 2) / dtok
    # coherence: of the other word types with my core, the share whose main source word is one of my source words
    top = {w: max(W[w]["lex"], key=W[w]["lex"].get) for w in words if W[w]["lex"]}
    bycore = collections.defaultdict(collections.Counter)
    for w, L in top.items():
        bycore[core[w]][L] += 1
    num = 0.0
    for w, L in top.items():
        c = bycore[core[w]]
        others = sum(c.values()) - 1
        if others > 0:
            num += W[w]["n"] * (sum(c[x] for x in W[w]["lex"]) - 1) / others
    out["coherence"] = num / (sum(W[w]["n"] for w in top) or 1)
    # closed class of the other parts
    forms = collections.Counter()
    for w in div:
        i = core_index(P[w])
        for j, p in enumerate(P[w]):
            if j != i:
                forms[("<" if j < i else ">", p)] += W[w]["n"]
    ftok = sum(forms.values()) or 1
    out["closed"] = sum(n for _f, n in forms.most_common(40)) / ftok
    out["forms_for_90"] = next((k + 1 for k, c in enumerate(_cum(forms)) if c >= 0.9 * ftok), len(forms))
    # economy: description length of the word types as parts against as whole words (lexicon letters + part codes), 1 = no gain
    def cost(Q):
        c = collections.Counter(p for w in words for p in Q[w])
        n = sum(c.values())
        return sum((len(m) + 1) * math.log2(28) for m in c) + sum(-k * math.log2(k / n) for k in c.values())
    out["economy"] = 1 - cost(P) / cost({w: [w] for w in words})
    # grounding on held-out word types (information for the grammar stage; not part of the verdict)
    base = [collections.Counter(), collections.Counter()]
    nb = [0, 0]
    F = {}
    for w in div:
        e = W[w]
        F[w] = (_feats(e), sum(e["pos"].values()))
        h = _half(w)
        base[h].update(F[w][0]); nb[h] += F[w][1]
    by = collections.defaultdict(lambda: [collections.Counter(), collections.Counter(), 0, 0, 0, 0])
    for w in div:
        i = core_index(P[w]); h = _half(w)
        for j, p in enumerate(P[w]):
            if j != i:
                r = by[("<" if j < i else ">", p)]
                r[h].update(F[w][0]); r[2 + h] += F[w][1]; r[4 + h] += 1
    g = 0
    grounded = {}
    for key, r in by.items():
        if r[2] < 10 or r[3] < 10 or r[4] < 3 or r[5] < 3:
            continue
        best = None
        for f, n in r[0].items():
            if n >= 5 and base[0][f]:
                lift = (n / r[2]) / (base[0][f] / nb[0])
                if best is None or lift > best[0]:
                    best = (lift, f)
        if best and best[0] >= 1.5 and base[1][best[1]]:
            lb = (r[1][best[1]] / r[3]) / (base[1][best[1]] / nb[1])
            if lb >= 1.5:
                grounded[key] = (best[1], round(lb, 2))
                g += forms[key]
    out["grounded"] = g / ftok
    out["_grounded_forms"] = grounded
    out["parts_per_divided"] = sum(W[w]["n"] * len(P[w]) for w in div) / dtok
    return out


def _cum(c):
    t = 0
    for _k, n in c.most_common():
        t += n
        yield t


def judge(S, W, words=None):
    """verdict "parts" (the cuts are placed right and there are enough of them), "parts, thin" (placed right, but too little is
    cut: use it, and the splitter has work left), "split needs work" (the places are not backed). Never "words"."""
    m = measure(S, W, words)
    p = measure({w: placebo(ps) if len(ps) > 1 else ps for w, ps in S.items()}, W, words)
    mg = {k: m[k] - p[k] for k in KEYS}
    res = {"rule": RULE, "measures": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items() if not k.startswith("_")},
           "placebo": {k: round(p[k], 3) for k in KEYS}, "margin": {k: round(v, 3) for k, v in mg.items()},
           "evidence": round(m["reuse"] * (mg["coherence"] + mg["closed"]), 3)}
    place = [f"{k} margin over placebo {mg[k]:+.2f} < {v}" for k, v in PLACE.items() if mg[k] < v]
    amount = [f"{k} {m[k]:.2f} < {v}" for k, v in AMOUNT.items() if m.get(k) is not None and m[k] < v]
    res["verdict"] = "split needs work" if place else ("parts, thin" if amount else "parts")
    res["why"] = place + amount
    res["grounded_forms"] = len(m["_grounded_forms"])
    return res


def evidence(S, W, words=None):
    m = measure(S, W, words)
    p = measure({w: placebo(ps) if len(ps) > 1 else ps for w, ps in S.items()}, W, words)
    return m["reuse"] * (m["coherence"] - p["coherence"] + m["closed"] - p["closed"])


PREFIX_KINDS = ("v.inf", "v.pre", "v.neg", "v.subject", "v.tam", "v.object", "n.particle", "n.augment", "n.class", "c.concord")
SUFFIX_KINDS = ("v.ext", "v.final", "v.post")


def without(labelled, kind):
    """the split with the cuts of one kind of part closed (the part joined to its neighbour towards the core)"""
    out = {}
    for w, ps in labelled.items():
        q = []
        glue = False
        for t, l in ps:
            if glue or (l == kind and kind in SUFFIX_KINDS and q):
                q[-1] += t
            else:
                q.append(t)
            glue = l == kind and kind in PREFIX_KINDS
        out[w] = q
    return out


def which_cuts(labelled, W, words=None):
    """per kind of part: what the evidence loses when its cuts are closed. > 0: the cut earns its place; <= 0: close it here"""
    full = {w: [t for t, _l in ps] for w, ps in labelled.items()}
    e0 = evidence(full, W, words)
    kinds = collections.Counter(l for w, ps in labelled.items() if len(ps) > 1 and w in W for _t, l in ps for _ in range(W[w]["n"] and 1))
    out = {}
    for k in PREFIX_KINDS + SUFFIX_KINDS:
        if kinds[k]:
            out[k] = round(e0 - evidence(without(labelled, k), W, words), 3)
    return out


def by_kind(labelled, W):
    """per label kind: tokens, forms, share covered by the 20 most frequent forms, share grounded - which cuts to keep"""
    forms = collections.defaultdict(collections.Counter)
    for w, ps in labelled.items():
        if len(ps) > 1 and w in W:
            for t, l in ps:
                forms[l][t] += W[w]["n"]
    out = {}
    for l, c in forms.items():
        n = sum(c.values())
        out[l] = {"tokens": n, "forms": len(c), "top20": round(sum(x for _f, x in c.most_common(20)) / n, 3),
                  "top": [f for f, _x in c.most_common(12)]}
    return out


def load_split(path):
    """a saved split -> {word: [(text, label), ...]}"""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    return {w: [tuple(x) for x in ps] for w, ps in d["words"].items()}


def main(ed, path=None, generic=False):
    """the verdict on a saved split (default: the edition's own, <work>/out/<tag>.split.json.gz) -> <work>/out/<tag>.verdict.json"""
    lab = load_split(path or ed.out / f"{ed.tag}.split.json.gz")
    W = data.generic(ed) if generic else data.words(ed)
    S = {w: [t for t, _l in ps] for w, ps in lab.items()}
    r = judge(S, W)
    r["which_cuts"] = which_cuts(lab, W)
    r["by_kind"] = by_kind(lab, W)
    ed.out.mkdir(parents=True, exist_ok=True)
    with open(ed.out / f"{ed.tag}.verdict.json", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False)
    return r


def heldout(ed, analyse):
    """W-1, the held-out verdict. WHY something is held back here (the only place where it is): the splitter anchors roots on
    translation families and the verdict's coherence reads translation too, so a split judged on the links it learned from is partly
    right by construction. Placement is therefore judged on the other half of the verses; amount (how much is divided) is counted in
    sample, because a word the split never saw stays whole.
    The held-out verdict: the split is learned from the even verses' statistics and judged on the odd verses' statistics
    (and the other way round); beside it the in-sample verdict (split and judged on all verses). `analyse(W)` -> (out {word:
    [(text, label)]}, stats, model) is the family's splitter (bantu: lambda W: split.analyse(ed, W=W)). The noun cut's tables are
    from all verses (it pairs singular and plural by source word): that part is not held out.
    Reads <work>/out/<tag>.split.json.gz, writes <work>/out/<tag>.heldout.json."""
    res = {"tag": ed.tag}
    full = load_split(ed.out / f"{ed.tag}.split.json.gz")
    W = data.words(ed)
    j = judge({w: [t for t, _l in ps] for w, ps in full.items()}, W)
    res["in_sample"] = {"verdict": j["verdict"], "evidence": j["evidence"], "coherence_margin": j["margin"]["coherence"], "closed_margin": j["margin"]["closed"],
                        "reuse_divided": j["measures"]["reuse_divided"]}
    hs = []
    for a in (0, 1):
        WA, WB = data.words(ed, a), data.words(ed, 1 - a)
        out, stats, m = analyse(WA)
        S = {w: [t for t, _l in ps] for w, ps in out.items()}
        j = judge(S, WB)                       # words of the other half only; words the split never saw stay whole
        seen = sum(e["n"] for w, e in WB.items() if w in WA) / max(sum(e["n"] for e in WB.values()), 1)
        hs.append({"verdict": j["verdict"], "why": j["why"], "evidence": j["evidence"], "coherence_margin": j["margin"]["coherence"],
                   "closed_margin": j["margin"]["closed"], "reuse_divided": j["measures"]["reuse_divided"],
                   "verb_divided": j["measures"]["verb_divided"], "noun_divided": j["measures"]["noun_divided"], "tokens_of_seen_words": round(seen, 3)})
    res["held_out"] = hs
    with open(ed.out / f"{ed.tag}.heldout.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return res
