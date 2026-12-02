"""Step 0b: one noun, one written form. Two kinds of variants are led back to the noun's free form, in every language:
  - something joined in front (Ndebele le-zihlahla 'and trees', ye-xuku 'of the crowd'; Shona pa-nyika, ne-vanhu): the free form is kept,
    what stood in front is kept per token (`pre`);
  - the noun without its initial vowel (Luganda muntu beside omuntu): led to the form with the vowel (`bare` holds the token positions).
A kind of front material counts only when 10 or more nouns show it and it does not go with the noun's number (ma-, ba- do: plural prefixes).

    main(base)   reads <base>.raw.pkl.gz (the verse dump, kept as it is)  -> <base>.pkl.gz (the prepared text), <base>.lang.json
"""
import collections
import json
import sys

from .pairs import NOT_NOUNS, VOWELS, find_pairs, load, noun_tokens, save

PL = ("plural", "dual")


def one_syllable(pre):
    """Consonants, then at most one vowel: l-, le-, nga-, kw-, kwe-."""
    body = pre[:-1] if pre[-1] in VOWELS else pre
    return bool(body) and not any(ch in VOWELS for ch in body)


def variants(V, vowel_first=False, min_types=10, max_pre=4, min_alt=0.2):
    """({written form: (free form, what stands in front)}, {kind of front material: nouns}, vowel_first); a missing initial vowel has
    front ''. `vowel_first`: the language's free noun forms begin with a vowel (known from the number pairs), or is found here: a fifth
    or more of the frequent noun forms occur both with and without an initial vowel. Only then is a vowel alone taken as front
    material, and only then may the vowel of what is joined in front have merged with the noun's own first vowel."""
    first = _variants(V, True, min_types, max_pre)
    forms5 = {w for w, n in first[3].items() if n >= 5}
    alt = {x for w, (f, pre) in first[0].items() if pre == "" for x in (w, f)}
    share = len(alt & forms5) / max(len(forms5), 1)
    vowel_first = vowel_first or share >= min_alt
    out, kinds, _, _ = first if vowel_first else _variants(V, False, min_types, max_pre)
    return out, kinds, vowel_first, round(share, 3)


def _variants(V, vowel_first, min_types, max_pre):
    by = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))     # lexeme -> surface -> sg / pl
    for v in V:
        for s in v["src"]:
            if s["pos"] == "noun" and s["content"] and s["lex"] not in NOT_NOUNS:
                for i in v["links"].get(s["i"], ()):
                    by[s["lex"]][v["tgt"][i].lower()]["pl" if s["num"] in PL else "sg"] += 1
    cand = collections.defaultdict(collections.Counter)          # surface -> {(free, pre): support}
    num, count = collections.defaultdict(collections.Counter), collections.Counter()
    vocab = collections.Counter(t.lower() for v in V for t in v["tgt"])
    nominal, other = collections.Counter(), collections.Counter()
    for v in V:
        for s in v["src"]:
            for i in v["links"].get(s["i"], ()):
                (nominal if s["pos"] in ("noun", "name") else other)[v["tgt"][i].lower()] += 1
    is_noun = lambda w: nominal[w] >= other[w]                   # a word mostly linked to something else (a verb form) is no free form
    for lex, c in by.items():
        forms = [w for w, n in c.items() if sum(n.values()) >= 2]
        for w in forms:
            num[w].update(c[w])
            count[w] += sum(c[w].values())
        for f in forms:
            if len(f) < 4 or not is_noun(f):
                continue
            for w in forms:
                if len(w) <= len(f):
                    continue
                if w.endswith(f):
                    pre = w[:len(w) - len(f)]
                elif vowel_first and f[0] in VOWELS and w.endswith(f[1:]) and w[len(w) - len(f)] in VOWELS:
                    pre = w[:len(w) - len(f) + 1]                # the two vowels met: le + izihlahla -> lezihlahla
                else:
                    continue
                if len(pre) == 1 and pre in VOWELS:
                    if vowel_first and f[0] not in VOWELS:
                        cand[w][f, pre] += min(sum(c[w].values()), sum(c[f].values()))
                elif 0 < len(pre) <= max_pre and one_syllable(pre) and (vowel_first or pre[-1] in VOWELS):
                    # where nouns do not begin with a vowel, a word joined in front is a whole syllable (pa-, ne-), not a bare consonant
                    cand[w][f, pre] += min(sum(c[w].values()), sum(c[f].values()))
    # of two readings (cha + mwari, ch + amwari) the one whose free form is the commoner word
    best = {w: max(c.items(), key=lambda x: (count[x[0][0]], x[1], -len(x[0][1])))[0] for w, c in cand.items()}

    def with_number(w, f):
        """The longer form is the plural of the shorter one (or the reverse), not the same noun with something in front."""
        a, b = num[w], num[f]
        if sum(a.values()) < 3 or sum(b.values()) < 3:
            return False
        return abs(a["pl"] / sum(a.values()) - b["pl"] / sum(b.values())) > 0.5
    types = collections.defaultdict(list)
    for w, (f, pre) in best.items():
        types[pre].append((w, f))
    closed = {pre for pre, wf in types.items() if len({f for w, f in wf}) >= min_types and sum(1 for w, f in wf if with_number(w, f)) < 0.3 * len(wf)}
    rel = {w: fp for w, fp in best.items() if fp[1] in closed and not with_number(w, fp[0])}
    vowel_pre = {p for p in closed if p in VOWELS}
    cons_pre = closed - vowel_pre
    # other words of the text built the same way on a known free form
    free = {f for f, pre in rel.values()} | {w for w, n in count.items() if n >= 3 and is_noun(w)}
    tail = collections.defaultdict(set)
    for f in free:
        if f[0] in VOWELS:
            tail[f[1:]].add(f)
    for w in vocab:
        if w in rel or w in free:
            continue
        hits = set()
        for pre in cons_pre:
            if w.startswith(pre) and len(w) > len(pre) + 2:
                rest = w[len(pre):]
                if vowel_first and pre[-1] in VOWELS:
                    hits |= {(f, pre) for f in tail.get(rest, ())}
                if rest in free and len(rest) >= 4:
                    hits.add((rest, pre))
        if len(hits) == 1:
            rel[w] = hits.pop()
    # the form with the initial vowel is the free form: a noun without it is led to it; one with something joined in front, to what follows
    out = {}
    for w, (f, pre) in rel.items():
        if pre in vowel_pre:
            out.setdefault(f, (w, ""))                           # f is the noun without its vowel, w the free form
        else:
            out[w] = (f, pre)

    def resolve(w, depth=0):
        f, pre = out[w]
        while f in out and f != w and depth < 4:
            f2, pre2 = out[f]
            f, pre, depth = f2, pre or pre2, depth + 1
        return f, pre
    out = {w: resolve(w) for w in out}
    kinds = {pre: len({f for w, f in types[pre]}) for pre in closed}
    return {w: fp for w, fp in out.items() if fp[0] != w}, kinds, None, count


def main(base, log=None):
    log = log or sys.stdout
    V = load(base + ".raw.pkl.gz")
    for v in V:
        v["tgt"] = [t.lower() for t in v["tgt"]]
    toks, freq = noun_tokens(V)
    norm, closed, vowel_first, share = variants(V, find_pairs(V, toks)[2])
    with open(base + ".lang.json", "w", encoding="utf-8") as f:
        json.dump({"augment": vowel_first, "by": "prep", "nouns_with_and_without_vowel": share}, f)
    n_tok = n_bare = 0
    for v in V:
        low = [t.lower() for t in v["tgt"]]
        v["pre"] = {i: norm[t][1] for i, t in enumerate(low) if t in norm and norm[t][1]}
        v["bare"] = {i for i, t in enumerate(low) if t in norm and not norm[t][1]}
        v["tgt"] = [norm[t][0] if t in norm else t for t in low]
        n_tok += len(v["pre"]); n_bare += len(v["bare"])
    save(V, base + ".pkl.gz")
    print("vowel before the class prefix:", vowel_first, f"(nouns with and without it {share})", "| written forms led back to a free form:", len(norm), "| running words with something joined in front:", n_tok,
          "| running words without the initial vowel:", n_bare, file=log)
    if closed:
        print("what stands in front (with the number of nouns):", sorted(closed.items(), key=lambda x: -x[1]), file=log)
        ex = collections.defaultdict(list)
        for w, (f, pre) in norm.items():
            if len(ex[pre]) < 3:
                ex[pre].append(f"{w}<-{f}")
        print({p: e for p, e in list(ex.items())[:40]}, file=log)
