"""Boundary score of a split against a REFERENCE split file (evaluation only, read only). The reference is a parquet of word
parts with the columns book, chapter, verse, i, part, text, word (the split-file form); its path is given by the caller
(--ref FILE): no reference ships with the package.

    load(path)   -> ({(book, ch, v, i): [part texts]}, {(book, ch, v, i): word})
    types(path)  -> {lower word: Counter(tuple(parts))}
    score(analyse, path)   analyse(word lower) -> list of part texts
"""
import collections


def load(path):
    import pyarrow.parquet as pq
    t = pq.read_table(path, columns=["book", "chapter", "verse", "i", "part", "text", "word"]).to_pylist()
    d, w = collections.defaultdict(list), {}
    for r in t:
        k = (r["book"], r["chapter"], r["verse"], r["i"])
        d[k].append((r["part"], r["text"] or ""))
        w[k] = r["word"]
    return {k: [x[1] for x in sorted(v)] for k, v in d.items()}, w


def cuts(parts):
    out, at = set(), 0
    for p in parts[:-1]:
        at += len(p)
        out.add(at)
    return out


def types(path):
    toks, words = load(path)
    by = collections.defaultdict(collections.Counter)
    for k, parts in toks.items():
        by[words[k].lower()][tuple(p.lower() for p in parts)] += 1
    return by


def syl_cuts(w, cs):
    """the cuts at a syllable boundary (vowel | consonant): where a morph boundary is not blurred by fusion or by convention
    (final vowel, glide forms, vowel-initial stems are consonant | vowel or vowel | vowel cuts)"""
    V = set("aeiouáéíóúàèìòùâêîôû")
    return {p for p in cs if 0 < p < len(w) and w[p - 1] in V and w[p] not in V}


def score(analyse, path, only_divided=True, neutral=False):
    """analyse(word lower) -> list of part texts (joined = the word). Token-weighted boundary precision / recall / F1 against the
    reference, over reference tokens that are divided (only_divided) or all; plus exact-match share."""
    by = types(path)
    tp = fp = fn = same = n = 0
    for w, c in by.items():
        mine = analyse(w)
        cm = cuts(mine) if "".join(mine) == w else set()
        for parts, k in c.items():
            if only_divided and len(parts) < 2:
                continue
            cr = cuts(list(parts))
            if neutral:
                cr, cmm = syl_cuts(w, cr), syl_cuts(w, cm)
            else:
                cmm = cm
            tp += k * len(cmm & cr); fp += k * len(cmm - cr); fn += k * len(cr - cmm)
            same += k * (cmm == cr); n += k
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return {"tokens": n, "P": round(p, 3), "R": round(r, 3), "F1": round(2 * p * r / max(p + r, 1e-9), 3), "exact": round(same / max(n, 1), 3)}
