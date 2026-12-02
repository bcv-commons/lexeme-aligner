"""Bantu verb analyser v2, family-general: a verb = a chain of one-syllable prefixes + a stem.

Family rule (bantu.family.json: slots.verb; research notes syllables_and_morphophonology): every place before the root (negative,
subject, tense/aspect, relative, object) is filled by ONE open syllable (C)(C)(C)V(V), a syllabic nasal, or - before a vowel - the
consonant (+ glide) form of such a syllable (tw-, mw-, y-, b-). So the only open question per word is where the stem starts; the
places are then labelled by position and by the language's grounded subject / negative forms (verbs.ground).
Model (hard EM over the verb types): P(word) = P(u1 | start) * prod P(u_i+1 | u_i) * P(stem starts | u_k) * P(stem); every P is a
count with a letter prior. A stem counts once per different prefix chain, so stems are believed by reuse.
"""
import collections, math, re

from ..words import plain
from . import families, verbs as V1

VOW = set("aeiou")
SYL = re.compile(r"[^aeiou]{0,3}[aeiou]{1,2}$")
PCHAR = 1 / 28
MAXU = 6


def units_at(w, i, glides, syl=frozenset(), banned=frozenset()):
    """prefix units that can start at w[i:]: open syllable; syllabic nasal before a consonant; a grounded consonant form before a vowel"""
    out = []
    n = len(w)
    j = i
    while j < n and w[j] not in VOW and j - i < 3:
        j += 1
    if j < n and w[j] in VOW:
        out.append(w[i:j + 1])
        if j + 1 < n and w[j + 1] == w[j] and not (j > i and w[i:j] in glides):
            out.append(w[i:j + 2])                              # a long vowel may be one unit; two different vowels are two
        long = j + 1 < n and w[j + 1] == w[j]
        if j > i and w[i:j] in glides and (long if w[j - 1] not in "wy" else (w[i:j + 1] not in syl or long)):
            out.append(w[i:j])                                  # consonant form before a vowel (ba|a..., but b|aa: a long vowel)
    if w[i] in "mn" and i + 1 < n and w[i + 1] not in VOW:
        out.append(w[i])
    return [u for u in out if u not in banned] if banned else out


def stem_ok(st):
    """a stem ends in a vowel and has a consonant; with no other vowel it is a one-syllable stem (-nyw-a, -f-a, -j-a)"""
    return len(st) >= 2 and st[-1] in VOW and any(c not in VOW for c in st) and (bool(set(st[:-1]) & VOW) or len(st) <= 5)


class Chain:
    def __init__(self, Vt, sm=(), neg=(), glides=(), a_stem=5.0, a_u=5.0, iters=10, min_stems=5, anchor=None, bonus=2.0, log=None):
        self.V, self.sm, self.neg, self.glides = Vt, set(sm), set(neg), set(glides)
        self.a_stem, self.a_u, self.iters, self.log, self.min_stems = a_stem, a_u, iters, log, min_stems
        self.big = collections.defaultdict(collections.Counter)      # prev -> next ("$" = the stem starts)
        self.stem = collections.Counter()
        self.nstem = 0
        self.root, self.nroot, self.end, self.nend = collections.Counter(), 0, collections.Counter(), 0
        self.endings, self.mono = set(), set()
        self.banned = set()
        self.anchor, self.bonus = anchor or {}, bonus          # {word: where its root starts} from the translation families
        self.famroots = {}                                      # {word: roots its families show}
        self.uni = collections.Counter()
        self.nuni = 0

    def parses(self, w):
        out = []

        def go(i, acc):
            st = w[i:]
            if stem_ok(st) and (not self.mono_only or (set(st[:-1]) & VOW) or st in self.mono):
                out.append((tuple(acc), st))
            if len(acc) >= MAXU or len(w) - i <= 2:
                return
            for u in units_at(w, i, self.glides, self.sm, self.banned if i else frozenset()):
                if len(w) - i - len(u) >= 2:
                    go(i + len(u), acc + [u])
        go(0, [])
        return out

    def cut_stem(self, st):
        """(root, ending) of a stem: the known ending (longest first) that leaves the best-known root; else root + final vowel"""
        best = None
        for k in range(min(6, len(st) - 1), 0, -1):
            e, r = st[-k:], st[:-k]
            if (k == 1 or e in self.endings) and r and any(c not in VOW for c in r):
                c = self.root.get(r, 0)
                if best is None or c > best[0]:
                    best = (c, r, e)
        return (best[1], best[2]) if best else (st, "")

    def lp_stem(self, st, own=0):
        r, e = self.cut_stem(st)
        cr = max(self.root.get(r, 0) - own, 0)
        lr = math.log((cr + self.a_stem * PCHAR ** len(r) * 0.5) / (self.nroot + self.a_stem))
        le = math.log((self.end.get(e, 0) + 0.5 * PCHAR ** len(e)) / (self.nend + 1)) if e else -8.0
        return lr + le

    def lp(self, prev, nxt):
        c = self.big[prev]
        if nxt == "$":
            p0 = 0.5
        else:                                                   # back off to the unit's share of all prefix units (object = subject forms)
            p0 = 0.5 * (self.uni[nxt] + PCHAR ** len(nxt)) / (self.nuni + 1)
        return math.log((c[nxt] + self.a_u * p0) / (sum(c.values()) + self.a_u))

    def score(self, p, cur=None):
        """`cur`: the word's present parse; its own use of a stem is left out of that stem's count (a stem seen once is new)"""
        us, st = p
        s, prev = 0.0, "^"
        for u in us:
            s += self.lp(prev, u); prev = u
        return s + self.lp(prev, "$") + self.lp_stem(st, 1 if cur is not None and cur[1] == st else 0)

    def count(self, best):
        self.big = collections.defaultdict(collections.Counter)
        frames = collections.defaultdict(set)
        for w, (us, st) in best.items():
            prev = "^"
            for u in us:
                self.big[prev][u] += 1; prev = u
            self.big[prev]["$"] += 1
            frames[st].add(us)
        self.stem = collections.Counter({st: len(fr) for st, fr in frames.items()})
        self.uni = collections.Counter()
        before = collections.defaultdict(set)                   # unit -> the different stems it stands right before
        for w, (us, st) in best.items():
            self.uni.update(us)
            if us:
                before[us[-1]].add(st)
        self.nuni = sum(self.uni.values())
        # a prefix place is filled from a small, productive set: a unit seen right before fewer than MIN_STEMS different stems
        # (hu|dhu|ri|a) is no prefix (first place and grounded forms excepted)
        self.banned = {u for u in self.uni if len(before[u]) < self.min_stems and u not in self.sm and u not in self.neg}
        self.absorb(frames)
        self.nstem = sum(self.stem.values())
        self.roots_from(frames)

    def absorb(self, frames):
        """Type-level move: a stem X (seen after c chains) that is a prefix unit u + a known stem R is given up when all its words
        are likelier as ... u | R. Fused: X is a new lexicon entry (pays its letters once), then reused c-1 times. Split: every
        word pays the unit u in its chain and uses R. Longest stems first, so nayafanya -> yafanya -> fanya."""
        N = max(sum(self.stem.values()), 1)
        for st in sorted(self.stem, key=len, reverse=True):
            c, chains = self.stem[st], frames.get(st)
            if not chains:
                continue
            prevs = [ch[-1] if ch else "^" for ch in chains]
            fused = len(st) * math.log(PCHAR) + math.log(0.5) + sum(math.log(i / N) for i in range(1, c)) + sum(self.lp(p, "$") for p in prevs)
            for u in units_at(st, 0, self.glides, self.sm, self.banned):
                rest = st[len(u):]
                cr = self.stem.get(rest, 0)
                if not cr or not stem_ok(rest):
                    continue
                split = sum(self.lp(p, u) for p in prevs) + c * (self.lp(u, "$") + math.log(cr / N))
                if split > fused:
                    del self.stem[st]
                    self.stem[rest] += c
                    frames[rest] = set(frames.get(rest, ())) | {ch + (u,) for ch in chains}
                    break

    def roots_from(self, frames, min_roots=8):
        """roots, endings and their counts from the stems: a root counts once per different (prefix chain, ending); an ending is a
        string after a well-known root (>= 3 frames with a plain final vowel) in other stems, kept when >= min_roots roots take it"""
        plain = collections.Counter()
        for st in self.stem:
            plain[st[:-1]] += self.stem[st]
        good = {r for r, c in plain.items() if c >= 3 and any(ch not in VOW for ch in r)}
        cand = collections.defaultdict(set)
        for st in self.stem:
            for k in range(2, min(6, len(st) - 1) + 1):
                if st[:-k] in good and st[-k] in "aeiouwy":         # an ending starts with a vowel or a glide (extensions, -w-)
                    cand[st[-k:]].add(st[:-k])
        self.endings = {e for e, rs in cand.items() if len(rs) >= min_roots}
        self.root, self.end = collections.Counter(), collections.Counter()
        for st in self.stem:
            r, e = self.cut_stem_static(st, plain)
            self.root[r] += max(len(frames.get(st, ())), 1) if frames else self.stem[st]
            self.end[e] += 1
        self.nroot, self.nend = sum(self.root.values()), sum(self.end.values())

    def cut_stem_static(self, st, plain):
        best = None
        for k in range(min(6, len(st) - 1), 0, -1):
            e, r = st[-k:], st[:-k]
            if (k == 1 or e in self.endings) and r and any(c not in VOW for c in r):
                c = plain.get(r, 0)
                if best is None or c > best[0]:
                    best = (c, r, e)
        return (best[1], best[2]) if best else (st, "")

    def init(self):
        tails = collections.defaultdict(set)
        for w in self.V:
            if self.anchor:
                if w in self.anchor:                            # start: the stems the translation families show
                    j = self.anchor[w]
                    tails[w[j:]].add(w[:j])
                continue
            for j in range(0, len(w) - 1):
                tails[w[j:]].add(w[:j])
        for t, hs in tails.items():
            if len(hs) >= (1 if self.anchor else 3) and len(t) >= 2 and t[-1] in VOW:
                self.stem[t] = len(hs)
        self.nstem = sum(self.stem.values())
        self.mono = {t for t in self.stem if not (set(t[:-1]) & VOW)}        # one-syllable stems: only those a family shows
        self.mono_only = bool(self.anchor)
        self.roots_from(None)
        for s in self.sm | self.neg:
            self.big["^"][s] += 5
        self.big["^"]["$"] += 5

    def fit(self):
        self.init()
        best = {}
        for it in range(self.iters):
            P = {w: self.parses(w) for w in self.V}
            def total(w, p, c, a):
                s = self.score(p, c)
                if a is not None and len(w) - len(p[1]) == a:
                    s += self.bonus
                fr = self.famroots.get(w)
                if fr and self.cut_stem(p[1])[0] in fr:          # the root is one its source verb's family shows in other words
                    s += self.bonus
                return s
            def backed(w, ps):
                """a root of consonants only (-f-a, -p-a) is taken only where the word's own source words show it in their
                family; else the parses with a fuller stem stand (rare verbs were cut down to such roots: mu|ti|ga|th|i|i)"""
                if not self.anchor:
                    return ps
                fr = self.famroots.get(w, ())
                keep = [p for p in ps if (set(self.cut_stem(p[1])[0]) & VOW) or self.cut_stem(p[1])[0] in fr]
                return keep or [max(ps, key=lambda p: len(p[1]))]
            best = {w: max(backed(w, ps), key=lambda p, c=best.get(w), a=self.anchor.get(w): total(w, p, c, a))
                    for w, ps in P.items() if ps}
            self.count(best)
            if self.log:
                first = self.big["^"].most_common(22)
                mid = collections.Counter()
                for prev, c in self.big.items():
                    if prev != "^":
                        for u, n in c.items():
                            if u != "$": mid[u] += n
                print(f"iter {it}: stems {len(self.stem)} first {first} later {mid.most_common(30)}", file=self.log)
        self.best = best
        return best


def respell(w, pieces):
    """the cut of the plain form, on the written form (tone marks stay with their letter)"""
    import unicodedata
    out, i = [], 0
    for k, p in enumerate(pieces):
        n, j = len(p), i
        while j < len(w) and (n > 0 or unicodedata.combining(w[j])):
            if not unicodedata.combining(w[j]):
                n -= 1
            j += 1
        out.append(w[i:j]); i = j
    out[-1] += w[i:]
    return out


def split_any(m, w, A=None, min_stem=2):
    """the model's parse of any written word: cut only when the stem is a known stem (seen after >= min_stem different chains)"""
    pw = plain(w)
    if A is not None and pw in A:
        return respell(w, A[pw])
    ps = [p for p in m.parses(pw) if p[0] and m.stem.get(p[1], 0) >= min_stem] if pw.isalpha() else []
    return respell(w, parts(max(ps, key=m.score), m)) if ps else [w]


def parts(p, m=None, ext=False):
    """the parse as part texts: prefix units | root(+extensions) | final vowel [| enclitic]; ext=True also cuts the extensions"""
    us, st = p
    out = list(us)
    if m is None or len(st) < 2:
        return out + ([st[:-1], st[-1]] if len(st) >= 2 and st[-1] in VOW and (len(st) >= 3 or st[0] not in VOW) else [st])
    r, e = m.cut_stem(st)
    if not e:
        return out + [st]
    # ending = extensions (VC, w, y)* + final vowel [+ enclitic CV]: an enclitic follows a full vowel-final form
    post = ""
    k = len(e) - 1
    while k > 0 and e[k - 1] not in VOW:
        k -= 1
    if 0 < k < len(e) and e[k:] in m.post and (e[:k] in m.endings or e[:k] in VOW):
        e, post = e[:k], e[k:]
    if ext and len(e) > 1:
        return out + [r, e[:-1], e[-1]] + ([post] if post else [])
    return out + [r + e[:-1], e[-1]] + ([post] if post else [])


def analyse(W, log=None, **kw):
    Vt = V1.verb_types(W)
    G = V1.ground(Vt)
    sm = [s for s, g in G.items() if g[0] != "neg"]
    neg = [s for s, g in G.items() if g[0] == "neg"]
    OPEN = re.compile(r"^(?:[^aeiou]{0,2}[aeiou]|[mn])$")
    sm = [x for x in sm if OPEN.match(x)]                       # a subject form is one open syllable (or a syllabic nasal)
    neg = [x for x in neg if OPEN.match(x)]
    both = set(sm) | set(neg)                                   # ... and not a shorter grounded form + another syllable (m|ta, n|di)
    sm = [x for x in sm if not any(x != y and x.startswith(y) and len(x) - len(y) >= 2 for y in both)]
    neg = [x for x in neg if not any(x != y and x.startswith(y) and len(x) - len(y) >= 2 for y in both)]
    glides = set()                                              # family sound rule: before a vowel Cu -> Cw, Ci -> Cy, CV -> C, i -> y, u -> w
    for x in sm:
        c, v = x[:-1], x[-1]
        if x in ("m", "n"):
            glides |= {x + "w"} if x == "m" else set()
            continue
        if c:
            glides |= {c + "w"} if v in "uo" else ({c + "y"} if v in "ie" else set())
            if c in G and G[c][0] == G[x][0]:                   # the bare consonant only where the text grounds it too (Zinza b-, n-)
                glides.add(c)
        else:
            glides |= {"y"} if v in "iea" else {"w"}
    glides -= {""}
    if kw.pop("families", True):
        anc, bestfam = families.anchors(Vt)
        kw["anchor"] = {w: a for w, (a, b) in anc.items()}
        byfam = collections.defaultdict(collections.Counter)
        for w, (sc, i, j, L, r) in bestfam.items():
            byfam[L][r] += 1
        fam = families.families(Vt)
        famroots = collections.defaultdict(set)
        for L, ws in fam.items():
            rs = {r for r, n in byfam[L].items() if n >= 2}
            for w in ws:
                famroots[w] |= rs
    else:
        famroots = {}
    m = Chain(Vt, sm, neg, glides, log=log, **kw)
    m.famroots = famroots
    best = m.fit()
    # enclitics (plural addressee, relative, locative after the final vowel: sem|e|ni, a|ju|a|ye, a|li|ho): a syllable CV after
    # a / e, where (1) what is left without it is mostly a word of the text itself (seme, ajua), and (2) after that vowel the
    # consonant takes no other final vowel (an extension does: pend|an|a, pend|an|e)
    m.post = set()
    fin = collections.defaultdict(set)
    for e in m.endings:
        k = len(e) - 1
        while k > 0 and e[k - 1] not in VOW:
            k -= 1
        if k >= 1:
            fin[(e[k - 1], e[k:-1])].add(e[-1])
    allw = set(W)
    for (pv, c), vs in fin.items():
        if pv in "ae" and c and len(vs) == 1:
            x = c + next(iter(vs))
            hosts = [w[:-len(x)] for w in Vt if w.endswith(pv + x) and len(w) - len(x) >= 3]
            if len(hosts) >= 10 and sum(h in allw for h in hosts) >= 0.3 * len(hosts):
                m.post.add(x)
    # where a form stands: followed by another prefix place (medial) or right before the stem - an object form is never medial
    m.medial, m.prestem = collections.Counter(), collections.Counter()
    for w, (us, st) in best.items():
        for k, u in enumerate(us):
            if k > 0:
                (m.prestem if k == len(us) - 1 else m.medial)[u] += 1
    return {w: parts(p, m) for w, p in best.items()}, m, G
