"""The Bantu noun cut: per edition, the noun classes and the cut of each noun form (augment | class prefix | stem), learned from
the word alignment (the source's number, the agreement words next to each noun). The stages, in order (run()):

    prep        one noun, one written form (joined front material, missing initial vowel)        <base>.raw.pkl.gz -> <base>.pkl.gz, .lang.json
    choose_key  which pattern key rule for this edition (both rules on two halves; sticky)       -> <base>.key.json
    pairs       singular / plural noun pairs and their prefix pairs                              -> <base>.pairs.json
    agreement   the agreement forms seen next to each noun                                       -> <base>.agree.pkl.gz, .agree_num.pkl.gz
    patterns    agreement patterns (the key of a class)                                          -> <base>.patterns.json
    number      a class number per noun form                                                     -> <base>.nouns.json
    cut         the two tables                                                                   -> <work>/nouncut/<iso>/<tag>/nouns.tsv, classes.tsv
    (halves     the gold-free split-half report, on request                                      -> <base>.halves.json)

<base> = <work>/data/<tag>. Stage 0 (the verse dump) is words.dump. The class numbering's family knowledge is read from the
family's internal data file (family_data), never from this code. The research switches of the stages are environment variables
with the names they had in the work folder (STICKY, STICKY_MARGIN, FIRST_KEY, SPLIT_*, OF_*, SOFT*, OWNER_*, PNUM_SHARE,
OTHER_SHARE, HEAD_PRE, GRK_SUBJ, NO_TIE); unset = the accepted run's settings.
"""
import json, os, sys


def run(ed, sticky=None, key="choose", halves_report=False, log=None):
    """key: "choose" (choose_key), "fixed" (keep <base>.key.json as it is), or a rule name ("of-old" / "richer").
    sticky: the sticky keys file {edition: rule} (default <work>/keys-sticky.json when it exists)."""
    from .. import words
    from . import agreement, choose_key, cut, halves, number, pairs, patterns, prep
    log = log or sys.stdout
    base = ed.base
    if sticky is None and (ed.work / "keys-sticky.json").exists():
        sticky = ed.work / "keys-sticky.json"
    if not ed.raw.exists():
        raise SystemExit(f"family-split noun-cut: no verse dump {ed.raw} (run the `dump` step first)")
    prep.main(base, log=log)
    if key == "choose":
        choose_key.main(base, str(sticky) if sticky else None, log=log)
    elif key != "fixed":
        with open(base + ".key.json", "w", encoding="utf-8") as f:
            json.dump({"rule": key, "tested": None, "prior": None, "kept_prior": False, "given": True}, f)
    elif not os.path.exists(base + ".key.json"):
        raise SystemExit(f"family-split noun-cut: --key fixed, but there is no {base}.key.json")
    pairs.main(base, log=log)
    agreement.main(base, log=log)
    patterns.main(base, log=log)
    number.main(base, log=log)
    res = cut.main(base, ed.iso, ed.tables, log=log)
    if halves_report:
        res["halves"] = halves.run(base, log=log)
    words.forget(ed)                                             # the word statistics hold the nouns' classes: built anew next time
    return res
