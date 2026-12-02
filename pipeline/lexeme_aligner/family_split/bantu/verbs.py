"""Bantu verb analyser, family-general (no word list of any one language).

Frame (the family's verb template, bantu.family.json slots.verb):   [NEG] [SM] [F1] [F2] [OM] STEM,   STEM = ROOT [EXT]* FV [POST]
  SM, NEG  forms found per language by grounding: a verb-initial string whose verbs' SOURCE verbs have one person/number, or whose
           subject noun has one noun class (noun cut), or (NEG) stand with a source negation, clearly more often than other verbs.
  F1, F2   the formative places between subject and object marker (tense / aspect, second negative, relative): open, any string
           of one or two open syllables; which strings are real is settled by reuse.
  OM       the subject forms again (family fact: object markers = subject markers for most classes) + forms grounded on a source
           object pronoun.
  STEM     open; a stem is believed in proportion to the number of different prefix strings it is seen after.
One model decides all words together (hard EM): a parse scores  sum log P(form | place) + log P(stem), each P a count with a
letter-model prior (a new form costs its letters), so a cut is kept where its pieces are reused across the verb vocabulary.
"""
import collections, math, re

VOW = set("aeiou")
SYL = re.compile(r"^(?:[^aeiou]{0,3}[aeiou]{1,2}){1,2}$")
PCHAR = 1 / 28


def is_verb(e):
    tot = sum(e["pos"].values())
    return tot > 0 and e["pos"].get("verb", 0) >= 0.5 * tot


def verb_types(W, min_len=3):
    return {w: e for w, e in W.items() if is_verb(e) and w.isalpha() and len(w) >= min_len}


def ground(V, max_len=3, min_types=15, min_count=15, min_lift=1.4, min_share=0.3):
    """{form: (feature, lift, share, count, types)} for verb-initial strings: features = person.number of the source verb ("p:"),
    noun class of the subject ("c:"), source negation ("neg")."""
    def feats(e):
        f = {"p:" + k: n for k, n in e["pn"].items()}
        f.update({"c:" + k: n for k, n in e["subj"].items()})
        return f
    base = collections.Counter()
    nverb = negs = 0
    for e in V.values():
        base.update(feats(e)); nverb += e["pos"]["verb"]; negs += e["neg"]
    fam_tot = collections.Counter()
    for f, n in base.items():
        fam_tot[f[0]] += n
    starts = collections.defaultdict(list)
    for w in V:
        for n in range(1, max_len + 1):
            if len(w) - n >= 2:
                starts[w[:n]].append(w)
    out = {}
    for s, ws in starts.items():
        if len(ws) < min_types:
            continue
        fa, fam, nv, ng = collections.Counter(), collections.Counter(), 0, 0
        for w in ws:
            e = V[w]
            for f, n in feats(e).items():
                fa[f] += n; fam[f[0]] += n
            nv += e["pos"]["verb"]; ng += e["neg"]
        best = None
        for f, c in fa.items():
            if c < min_count:
                continue
            share = c / fam[f[0]]
            lift = share / (base[f] / fam_tot[f[0]])
            if lift >= min_lift and share >= min_share and (best is None or c * math.log(lift) > best[3] * math.log(best[1])):
                best = (f, round(lift, 2), round(share, 2), c, len(ws))
        if ng >= min_count and negs:
            lift = (ng / nv) / (negs / nverb)
            if lift >= 3 and ng / nv >= 0.3:
                best = ("neg", round(lift, 2), round(ng / nv, 2), ng, len(ws))
        if best:
            out[s] = best
    return out


def minimal(G, cover=0.85):
    """Drop a grounded form that is another grounded form plus the start of the next place (wa -> wak, wal ...): s+x goes when s is
    grounded and s+x has under `cover` of s's verb types; s goes when s+x has `cover` or more of them (w -> wa)."""
    keep = dict(G)
    for s in sorted(G, key=len):
        for t in G:
            if t != s and t.startswith(s) and s in keep and t in keep:
                if G[t][4] >= cover * G[s][4]:
                    keep.pop(s, None)
                elif G[t][0] != "neg" or G[s][0] == "neg":
                    keep.pop(t, None)
    return keep


class Model:
    def __init__(self, V, sm, neg, om=None, alpha_stem=5.0, alpha_f=0.5, iters=6, log=None):
        self.V, self.sm, self.neg = V, set(sm), set(neg)
        self.om = set(om) if om is not None else set(sm)
        self.a_stem, self.a_f, self.iters, self.log = alpha_stem, alpha_f, iters, log
        self.c = {k: collections.Counter() for k in ("neg", "sm", "f", "om", "stem")}
        self.n = collections.Counter()
        self.skip = {"neg": [1, 9], "sm": [5, 5], "f1": [5, 5], "f2": [1, 9], "om": [1, 9]}     # [filled, empty] counts

    def p0(self, s):
        return PCHAR ** len(s) * 0.5

    def lp(self, kind, form, alpha):
        return math.log((self.c[kind][form] + alpha * self.p0(form)) / (self.n[kind] + alpha))

    def lskip(self, slot, filled):
        a, b = self.skip[slot]
        return math.log((a if filled else b) / (a + b))

    def parses(self, w):
        out = []
        for ng in [""] + [x for x in self.neg if w.startswith(x)]:
            r0 = w[len(ng):]
            for sm in [""] + [x for x in self.sm if r0.startswith(x)]:
                r1 = r0[len(sm):]
                if sm and not (set(sm) & VOW) and not (r1[:1] in VOW):       # a consonant-only subject form stands before a vowel
                    continue
                if ng and not sm and ng not in self.sm:
                    pass
                for k1 in range(0, min(5, len(r1) - 1) + 1):
                    f1 = r1[:k1]
                    if f1 and not SYL.match(f1):
                        continue
                    r2 = r1[k1:]
                    for k2 in range(0, (min(4, len(r2) - 1) if f1 else 0) + 1):
                        f2 = r2[:k2]
                        if f2 and not SYL.match(f2):
                            continue
                        r3 = r2[k2:]
                        for om in [""] + [x for x in self.om if r3.startswith(x)]:
                            st = r3[len(om):]
                            if om and not (set(om) & VOW) and not (st[:1] in VOW):
                                continue
                            if len(st) < 2 or not (set(st) & VOW) or st[-1] not in VOW:
                                continue
                            out.append((ng, sm, f1, f2, om, st))
        return out

    def score(self, p):
        ng, sm, f1, f2, om, st = p
        s = self.lskip("neg", bool(ng)) + self.lskip("sm", bool(sm)) + self.lskip("f1", bool(f1)) + self.lskip("om", bool(om))
        if f1:
            s += self.lskip("f2", bool(f2))
        if ng: s += self.lp("neg", ng, 1.0)
        if sm: s += self.lp("sm", sm, 1.0)
        if f1: s += self.lp("f", f1, self.a_f)
        if f2: s += self.lp("f", f2, self.a_f)
        if om: s += self.lp("om", om, 1.0)
        return s + self.lp("stem", st, self.a_stem)

    def count(self, best):
        self.c = {k: collections.Counter() for k in self.c}
        self.skip = {k: [1, 1] for k in self.skip}
        frames = collections.defaultdict(set)
        for w, p in best.items():
            ng, sm, f1, f2, om, st = p
            for slot, x in (("neg", ng), ("sm", sm), ("f1", f1), ("om", om)):
                self.skip[slot][0 if x else 1] += 1
            if f1:
                self.skip["f2"][0 if f2 else 1] += 1
            if ng: self.c["neg"][ng] += 1
            if sm: self.c["sm"][sm] += 1
            for f in (f1, f2):
                if f: self.c["f"][f] += 1
            if om: self.c["om"][om] += 1
            frames[st].add((ng, sm, f1, f2, om))
        for st, fr in frames.items():
            self.c["stem"][st] = len(fr)                       # a stem counts once per different prefix string
        self.n = collections.Counter({k: sum(v.values()) for k, v in self.c.items()})

    def init(self):
        """Start: stems = word ends seen after many different word starts; formatives = nothing yet."""
        tails = collections.defaultdict(set)
        for w in self.V:
            for j in range(0, len(w) - 1):
                tails[w[j:]].add(w[:j])
        for t, hs in tails.items():
            if len(hs) >= 3 and len(t) >= 2 and t[-1] in VOW:
                self.c["stem"][t] = len(hs)
        for x in self.sm: self.c["sm"][x] = 5
        for x in self.neg: self.c["neg"][x] = 5
        for x in self.om: self.c["om"][x] = 2
        self.n = collections.Counter({k: sum(v.values()) for k, v in self.c.items()})

    def fit(self):
        self.init()
        P = {w: self.parses(w) for w in self.V}
        best = {}
        for it in range(self.iters):
            best = {w: max(ps, key=self.score) for w, ps in P.items() if ps}
            self.count(best)
            if self.log:
                print(f"iter {it}: stems {len(self.c['stem'])} formatives {len(self.c['f'])} top f "
                      f"{self.c['f'].most_common(25)} sm {self.c['sm'].most_common(20)} om {self.c['om'].most_common(12)} "
                      f"neg {self.c['neg'].most_common(6)} skip {self.skip}", file=self.log)
        self.best = best
        return best


FV_ONLY = True


def parts(p, cut_final=True):
    """A parse as part texts: neg | sm | f1 | f2 | om | root(+ext) | final vowel."""
    ng, sm, f1, f2, om, st = p
    out = [x for x in (ng, sm, f1, f2, om) if x]
    if cut_final and len(st) >= 2 and st[-1] in VOW and (len(st) >= 3 or st[0] not in VOW):
        out += [st[:-1], st[-1]]
    else:
        out.append(st)
    return out


def analyse(W, log=None, **kw):
    V = verb_types(W)
    G = minimal(ground(V))
    sm = [s for s, g in G.items() if g[0] != "neg"]
    neg = [s for s, g in G.items() if g[0] == "neg"]
    m = Model(V, sm, neg, log=log, **kw)
    best = m.fit()
    return {w: parts(p) for w, p in best.items()}, m, G
