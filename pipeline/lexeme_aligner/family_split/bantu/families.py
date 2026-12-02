"""Stems from translation families: the target words linked to one source verb share a root.

family(L) = the edition's verb word types whose main source lexeme is L. A root of the family = a string r such that many of its
words end in r + final vowel; found by growing r leftwards from the word end while most of the words still share it
(n -> on -> bon; a|bon would lose half the family, so the root is bon). Several roots per family (synonyms). Then the endings:
whatever stands between a family root and the word end in the family's other words (bon|il|e, bon|w|a) is collected; an ending
seen with many roots is an ending of the language (extensions, perfect, post-final clitics) and the root is found before it too.
Result: anchors {word: (root start, root end)} - the place where the stem starts is known for these words.
"""
import collections

VOW = set("aeiou")


def families(V, min_share=0.3):
    fam = collections.defaultdict(list)
    for w, e in V.items():
        lex = e.get("lex") or {}
        tot = sum(lex.values())
        for L, n in lex.items():
            if tot and n >= min_share * tot:
                fam[L].append(w)
    return fam


def anchors(V, min_fam=3, min_lift=3.0, max_root=10, log=None):
    """{word: (root start, root end)}: for a word of family L the root is the string r before the final vowel that is most
    specific to L: maximises  cover_L(r) * log( cover_L(r) / cover_all(r) ),  cover = share of (the family's / all) verb types
    whose part before the final vowel ends in r. A prefix letter added to the root lowers the cover in the family (the prefixes
    vary inside a family); a letter taken off the root raises the cover among all verbs (many roots end alike)."""
    import math
    fam = families(V)
    allc, nall = collections.Counter(), 0
    for w in V:
        if len(w) >= 3 and w[-1] in VOW:
            nall += 1
            b = w[:-1]
            for i in range(max(0, len(b) - max_root), len(b)):
                allc[b[i:]] += 1
    best = {}
    for L, ws in fam.items():
        ws = [w for w in ws if len(w) >= 3 and w[-1] in VOW]
        if len(ws) < min_fam:
            continue
        fc = collections.Counter()
        for w in ws:
            b = w[:-1]
            for i in range(max(0, len(b) - max_root), len(b)):
                fc[b[i:]] += 1
        for w in ws:
            b = w[:-1]
            for i in range(max(0, len(b) - max_root), len(b)):
                r = b[i:]
                if fc[r] < min_fam or (i == 0 and len(w) > 4 and False):
                    continue
                cov = fc[r] / len(ws)
                lift = cov / (allc[r] / nall)
                if lift < min_lift or not any(c not in VOW for c in r):
                    continue
                sc = cov * math.log(lift)
                if w not in best or sc > best[w][0]:
                    best[w] = (sc, i, len(b), L, r)
    anchor = {w: (i, j) for w, (sc, i, j, L, r) in best.items()}
    if log:
        print(f"families {len(fam)}; anchored {len(anchor)} of {len(V)} verb types", file=log)
    return anchor, best
