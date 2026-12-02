"""Gold-free check: the verses split in two halves (even / odd), every step run on each half alone, and the class of each noun compared.

    run(base)   reads <base>.pkl.gz (the prepared text of prep), .key.json, .lang.json  -> <base>.halves.json
                (the halves' own files live in a temporary folder beside <base> and are removed)
"""
import collections, json, os, shutil, sys, tempfile

from ..family_data import BANTU as FAM
from . import agreement, number, pairs, patterns
from .pairs import NULL, load, read_json, save


def run(base, split=None, first_key=None, write=True, log=None):
    """split="pairs": verses 0,1 | 2,3 | ... alternate (another split than the even / odd one, for choose_key); `first_key`: the
    pattern key rule to run the halves with (choose_key tests both); write=False: the result is returned only"""
    half_of = (lambda i: i // 2 % 2) if split == "pairs" else (lambda i: i % 2)
    V = load(base + ".pkl.gz")
    tmp = tempfile.mkdtemp(dir=os.path.dirname(base))
    res = []
    try:
        for h in (0, 1):
            hb = os.path.join(tmp, f"h{h}")
            save([v for i, v in enumerate(V) if half_of(i) == h], hb + ".pkl.gz")
            if os.path.exists(base + ".key.json"):                   # the whole text's choice of the pattern key
                shutil.copy(base + ".key.json", hb + ".key.json")
            if os.path.exists(base + ".lang.json"):                  # the whole text's decision on the vowel before the prefix
                shutil.copy(base + ".lang.json", hb + ".lang.json")
            pairs.main(hb, log=NULL)
            agreement.main(hb, log=NULL)
            patterns.main(hb, first_key=first_key, log=NULL)
            number.main(hb, log=NULL)
            res.append(read_json(hb + ".nouns.json"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = {}
    one_pair = set(FAM.ONE_FORM_PAIR)
    for basis in (("both",), ("agreement",), ("prefix",), ("both", "agreement", "prefix")):
        a = {w: n["class"] for w, n in res[0].items() if n.get("class") and n.get("basis") in basis}
        b = {w: n["class"] for w, n in res[1].items() if n.get("class") and n.get("basis") in basis}
        both = set(a) & set(b)
        one_form = lambda w: res[0][w].get("both_numbers") or res[1][w].get("both_numbers")
        same = sum(1 for w in both if a[w] == b[w] or {a[w], b[w]} in FAM.SAME or ({a[w], b[w]} == one_pair and one_form(w)))
        out["+".join(basis)] = {"in_both_halves": len(both), "same_class": round(same / len(both), 3) if both else None}
    # the same question one step earlier: is a noun in the same agreement PATTERN in both halves (patterns of the two halves matched one to
    # one by the nouns they share)? The class number is a label put on a pattern afterwards; a whole pattern relabelled moves all its nouns
    pa = {w: n["pattern"] for w, n in res[0].items() if n.get("pattern") is not None}
    pb = {w: n["pattern"] for w, n in res[1].items() if n.get("pattern") is not None}
    cells = collections.Counter((pa[w], pb[w]) for w in set(pa) & set(pb))
    used_a, used_b, hit = set(), set(), 0
    for (x, y), n in cells.most_common():
        if x not in used_a and y not in used_b:
            used_a.add(x); used_b.add(y); hit += n
    tot = sum(cells.values())
    out["pattern"] = {"in_both_halves": tot, "same_pattern": round(hit / tot, 3) if tot else None}
    # and of the nouns in matched patterns: the share whose class number differs between the halves (a relabelled pattern)
    m = {}
    ua, ub = set(), set()
    for (x, y), n in cells.most_common():
        if x not in ua and y not in ub:
            ua.add(x); ub.add(y); m[x] = y
    inm = [w for w in set(pa) & set(pb) if m.get(pa[w]) == pb[w] and res[0][w].get("class") and res[1][w].get("class")]
    diff = sum(1 for w in inm if res[0][w]["class"] != res[1][w]["class"] and {res[0][w]["class"], res[1][w]["class"]} not in FAM.SAME)
    out["pattern"]["same_pattern_other_number"] = round(diff / len(inm), 3) if inm else None
    if write:
        with open(base + ".halves.json", "w", encoding="utf-8") as f:
            json.dump(out, f)
        print(os.path.basename(base), out, file=log or sys.stdout)
    return out
