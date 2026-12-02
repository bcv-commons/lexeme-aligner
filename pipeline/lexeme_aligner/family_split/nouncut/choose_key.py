"""Step C0: which pattern key for this edition. Both rules of patterns.py ("of-old", "richer") are run on two halves of the text (split by
verse pairs, not the even / odd split that halves.py reports), and the rule whose noun classes repeat better is kept:
score = nouns with the same class in both halves minus nouns with a different class. Gold-free; the reported split-half figure uses
the other split, so it is not the number this choice was made on.

    main(base, sticky=None)   reads <base>.pkl.gz, .lang.json [, the sticky keys file {edition: rule}]  -> <base>.key.json
"""
import json, os, sys

from . import halves
from .pairs import read_json


def main(base, sticky=None, log=None):
    log = log or sys.stdout
    if os.path.exists(base + ".key.json"):
        os.remove(base + ".key.json")
    res = {}
    for rule in ("of-old", "richer"):
        try:
            h = halves.run(base, split="pairs", first_key=rule, write=False)["both+agreement+prefix"]
        except Exception:                                        # a step failed on a half (too little text): the rule is not tested
            res[rule] = None
            continue
        n, same = h["in_both_halves"], h["same_class"] or 0.0
        res[rule] = {"n": n, "same": same, "score": round(n * (2 * same - 1), 1)}
    ok = {k: v for k, v in res.items() if v}
    rule = max(ok, key=lambda k: (ok[k]["score"], k == "of-old")) if ok else "richer"
    # sticky (owner 2026-11-30): an edition keeps the key it had before (the sticky keys file, run 4's choices) unless the other rule
    # scores clearly better (by STICKY_MARGIN of the kept rule's score); the two rules often score about alike and the choice flipped
    # run to run
    STICKY_MARGIN = float(os.environ.get("STICKY_MARGIN", "0.15"))
    prior = read_json(sticky).get(os.path.basename(base)) if sticky and os.path.exists(sticky) else None
    kept = False
    if prior in ok and rule != prior and os.environ.get("STICKY", "1") == "1":
        p = ok[prior]["score"]
        if ok[rule]["score"] < p + STICKY_MARGIN * abs(p):
            rule, kept = prior, True
    with open(base + ".key.json", "w", encoding="utf-8") as f:
        json.dump({"rule": rule, "tested": res, "prior": prior, "kept_prior": kept}, f)
    print(os.path.basename(base), "pattern key:", rule, res, file=log)
    return rule
