"""A verb root that begins with a vowel (off unless FAMILY_SPLIT_VOWEL_ROOT=1).

Family sound rule: before a vowel a CV prefix loses its vowel or turns it into a glide. The syllable chain (verbs2) reads such a word as
CV + a consonant-initial root, or leaves the consonant on the root. Both are repaired on the finished cut, from its own forms:

  shifted     the root stands almost only after units that end in one and the same e / o, one of them with a glide that only arises
              before a vowel (kwe-), and its words are linked to verbs: the vowel is the root's (be|mbes|a, kwe|mbes|w|a -> b|embes|a)
  swallowed   the root is a consonant form + a root that is known to begin with a vowel, and the word has a main source word of that
              root (benz|a -> b|enz|a "do"; sebenz- "work" has other source words and stays)

Only the border between the last prefix and the root moves. a / i / u are left alone in `shifted`: many tense and subject forms end in them."""
import collections, re

VOW = set("aeiou")
MIN_UNITS, SHARE, VERB, MIN_ROOTS = 3, 0.8, 0.5, 3
GLIDE = re.compile(r"^[^aeiou]+[wy][aeiou]$")
PREFIX = ("v.subject", "v.object", "v.tam", "v.pre", "v.neg", "v.rel", "v.inf")


def _root_at(ps):
    return next((i for i, (_t, l) in enumerate(ps) if l == "v.root"), None)


def _main(e):
    """the word's main source word"""
    return min(e["lex"], key=lambda x: (-e["lex"][x], x)) if e.get("lex") else None


def _meanings(ws, W):
    """what a root means: the main source words that two or more of its words share"""
    c = collections.Counter(_main(W[w]) for w in ws)
    return {L for L, n in c.items() if L and n >= 2}


def fix(out, W):
    """(out with the borders moved, report)"""
    new, at, words = dict(out), {}, collections.defaultdict(list)
    for w, ps in out.items():
        i = _root_at(ps)
        if i is not None and w in W:
            at[w] = i; words[ps[i][0]].append(w)
    unit = lambda w: new[w][at[w] - 1][0] if at[w] else ""

    def verbal(ws):
        n = sum(sum(W[w]["pos"].values()) for w in ws)
        return n > 0 and sum(W[w]["pos"].get("verb", 0) for w in ws) >= VERB * n

    shifted, vroots = {}, collections.defaultdict(set)              # vowel-initial root -> main source words of its words
    for r, ws in words.items():
        us = collections.Counter(u for u in map(unit, ws) if u)
        if r[0] in VOW:
            if len(r) >= 3 and verbal(ws) and any(u[-1] in "wy" and len(u) > 1 for u in us):
                vroots[r] |= _meanings(ws, W)
            continue
        n = sum(us.values())
        for v in "eo":
            mine = [u for u in us if u[-1] == v]
            if len(mine) >= MIN_UNITS and sum(us[u] for u in mine) >= SHARE * n and any(GLIDE.match(u) for u in mine) and verbal(ws):
                shifted[r] = v
                vroots[v + r] |= _meanings([w for w in ws if unit(w).endswith(v)], W)
    moved = {"shifted": [], "swallowed": []}
    strip = collections.defaultdict(set)                            # consonant left by the move -> the roots that show it
    for r, v in shifted.items():
        for w in words[r]:
            if unit(w).endswith(v):
                strip[unit(w)[:-1]].add(r)
    for r, v in shifted.items():
        for w in words[r]:
            i = at[w]
            if not i or new[w][i - 1][0][-1] != v or new[w][i - 1][1] not in PREFIX \
                    or len(strip[new[w][i - 1][0][:-1]]) < MIN_ROOTS:         # a|ba|hle|hlel|a: hl- is no prefix
                continue
            ps = [list(p) for p in new[w]]
            ps[i - 1][0], ps[i][0] = ps[i - 1][0][:-1], v + r
            if not ps[i - 1][0]:
                del ps[i - 1]
            new[w] = ps; moved["shifted"].append(w)
    # consonant forms the edition shows before vowel-initial roots
    before = collections.defaultdict(set)
    for w, ps in new.items():
        i = _root_at(ps)
        if i and ps[i][0] in vroots and ps[i - 1][0][-1] not in VOW:
            before[ps[i - 1][0]].add(ps[i][0])
    cons = sorted((c for c, rs in before.items() if len(rs) >= MIN_ROOTS), key=len, reverse=True)
    for r, ws in words.items():
        if r in shifted or r[0] in VOW:
            continue
        c = next((c for c in cons if r.startswith(c) and r[len(c):] in vroots), None)
        if c is None:
            continue
        mean = vroots[r[len(c):]]
        same = [w for w in ws if _main(W[w]) in mean]
        if len(same) < 0.5 * len(ws):                               # a root of its own that only looks like it (leth- "bring")
            continue
        for w in same:
            ps, i = [list(p) for p in new[w]], at[w]
            label = "v.object" if any(l == "v.subject" for _t, l in ps[:i]) else "v.subject"
            new[w] = ps[:i] + [[c, label], [r[len(c):], "v.root"]] + ps[i + 1:]
            moved["swallowed"].append(w)
    for w in moved["shifted"] + moved["swallowed"]:
        assert "".join(p[0] for p in new[w]) == w, (w, new[w])
    show = lambda w: "|".join(p[0] for p in out[w]) + " -> " + "|".join(p[0] for p in new[w])
    rep = {"roots_shifted": {v + r: len(words[r]) for r, v in sorted(shifted.items())}, "consonant_forms": cons}
    for k, ws in moved.items():
        ws = sorted(ws, key=lambda w: (-W[w]["n"], w))
        rep[k] = {"types": len(ws), "tokens": sum(W[w]["n"] for w in ws), "e.g.": [show(w) for w in ws[:40]]}
    return new, rep
