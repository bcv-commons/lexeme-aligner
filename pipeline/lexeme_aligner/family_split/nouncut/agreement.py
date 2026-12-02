"""Step B: the agreement forms seen next to each noun ("of", possessive, subject marker, demonstrative, "all", adjective).

    main(base)   reads <base>.pkl.gz, <base>.pairs.json, config/grc_frames/frames.tsv  -> <base>.agree.pkl.gz, <base>.agree_num.pkl.gz ;
                 logs a first view by prefix-pair group
Each observation: (role, source side HEB|GRK, noun surface, agreeing word as written, extra).
"""
import collections
import os
import sys

from ..edition import REPO
from ..family_data import BANTU as FAM
from .pairs import load, noun_tokens, read_json, save

DEM_H = {"hbo:2088": "near", "hbo:2063": "near", "hbo:0428": "near"}
DEM_G = {"grc:3778": "near", "grc:1565": "far"}
PRON_G = {"grc:1473": "1", "grc:4771": "2", "grc:846": "3"}
NOMINAL = ("noun", "name")
FRAMES_TSV = str(REPO / "config" / "grc_frames" / "frames.tsv")


def greek_frames(path=FRAMES_TSV):
    """Greek NT verbs and their arguments (bcv-query's frames table): {verb key: [argument key, ...]}; an unexpressed one has key 0."""
    out = collections.defaultdict(list)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            next(f)
            for line in f:
                verb, role, arg = line.rstrip("\n").split("\t")
                out[verb].append(arg)
    return out


def observe(V, skip_head=()):
    """`skip_head`: kinds of front material (prep.py's `pre`) whose noun is not taken as the head of an agreement observation."""
    SKIP_HEAD = os.environ.get("HEAD_PRE") == "skip" and "all" or set(skip_head)
    okind, cur = [], [None]                                  # per observation: what stood in front of its head noun
    onum, cur_num = [], [None]                               # per observation: the head noun's number in the source (fix 2026-11-30)

    class Rec(list):
        def append(self, o):
            list.append(self, o)
            okind.append(cur[0])
            onum.append(cur_num[0])
    toks, freq = noun_tokens(V)
    nt = collections.defaultdict(dict)                       # verse index -> {source idx: target idx of the noun}
    for lex, num, vi, si, ti in toks:
        nt[vi][si] = ti
    obs, counts = Rec(), collections.Counter()
    frames = greek_frames()
    for vi, v in enumerate(V):
        src, tgt, links, nmap = v["src"], [t.lower() for t in v["tgt"]], v["links"], nt.get(vi, {})
        pre = v.get("pre", {})
        heb = bool(src) and (src[0]["lex"] or "").startswith("hbo")
        side = "HEB" if heb else "GRK"
        by_i = {s["i"]: s for s in src}
        order = [s["i"] for s in src]
        nxt = {a: b for a, b in zip(order, order[1:])}

        def first_link(i, after=None):
            ls = sorted(links.get(i, ()))
            if after is not None:
                ls = [x for x in ls if x > after]
            return ls[0] if ls else None

        for s in src:
            i = s["i"]
            if i not in nmap:
                continue
            n_t, noun = nmap[i], tgt[nmap[i]]
            cur[0] = pre.get(n_t)
            cur_num[0] = NUM.get(s.get("num"))
            if n_t in pre and (SKIP_HEAD == "all" or pre[n_t] in SKIP_HEAD):
                counts["head_with_front_material_skipped", side] += 1     # what stands in front changes the agreement (a locative)
                continue
            j, j2 = nxt.get(i), nxt.get(nxt.get(i))
            sj, sj2 = by_i.get(j), by_i.get(j2)
            # ---- "of" between two nouns
            rect = None
            if heb and s["crole"] in ("regens", "regens+rectum"):
                for c in (sj, sj2):
                    if c and c["cgroup"] == s["cgroup"] and c["pos"] in NOMINAL and not c["person"]:
                        rect = c
                        break
            elif not heb:
                for c in (sj, sj2):
                    if c and c["pos"] in NOMINAL and c["case"] == "genitive":
                        rect = c
                        break
                    if not (c and c["pos"] == "det"):
                        break
            if rect:
                r_t = nmap.get(rect["i"], first_link(rect["i"], n_t))
                if r_t is not None and r_t - n_t == 2:
                    obs.append(("of", side, noun, tgt[n_t + 1], None))
                elif r_t is not None and r_t - n_t == 1 and r_t in pre:      # "of" written joined to the second noun: ye-xuku
                    p, first = pre[r_t], tgt[r_t][:1]
                    # the joined vowel must be the connective's vowel merged with the noun's first vowel (the family's table); another
                    # vowel is a different word
                    if p[-1] not in "aeiou" or p[-1] == FAM.OF_COALESCENCE.get(first, p[-1]):
                        obs.append(("of", side, noun, p.rstrip("aeiou") or p, "joined"))
                elif r_t is not None and r_t - n_t == 1:
                    obs.append(("of", side, noun, "-", None))
            # ---- possessive
            pr = None
            if heb and sj and sj["person"] and sj["pos"] != "verb" and sj["crole"] == "rectum" and sj["cgroup"] == s["cgroup"]:
                pr = (sj, {"first": "1", "second": "2", "third": "3"}.get(sj["person"], "?") + ("p" if sj["num"] == "plural" else "s"))
            elif not heb:
                for c in (sj, sj2):
                    if c and c["lex"] in PRON_G and c["case"] == "genitive":
                        pr = (c, PRON_G[c["lex"]] + ("p" if c["num"] == "plural" else "s"))
                        break
                    if not (c and c["pos"] == "det"):
                        break
            if pr and n_t + 1 < len(tgt):
                ls = links.get(pr[0]["i"], ())
                if n_t + 1 in ls:
                    obs.append(("poss", side, noun, tgt[n_t + 1], pr[1]))
                elif not ls:
                    counts["poss_no_link", side] += 1
            # ---- demonstrative, "all", adjective: a source word next to the noun, its linked target word near the noun
            near = [c for c in (sj, sj2) if c]
            before = [by_i[k] for k in order[max(0, order.index(i) - 2):order.index(i)]]
            for c in near + before:
                role = None
                if c["lex"] in DEM_H or (c["lex"] in DEM_G and c["case"] == s["case"] and c["num"] == s["num"]):
                    role = "dem"
                elif c["lex"] in ("hbo:3605", "hbo:3606") and c in before:
                    role = "all"
                elif c["lex"] == "grc:3956" and c["case"] == s["case"] and c["num"] == s["num"]:
                    role = "all"
                elif c["pos"] == "adj" and c in near and c["num"] == s["num"] and (heb or c["case"] == s["case"]):
                    role = "adj"
                if role:
                    ls = [x for x in links.get(c["i"], ()) if x != n_t and abs(x - n_t) <= 3]
                    if len(ls) == 1:
                        obs.append((role, side, noun, tgt[ls[0]], None))
        # ---- subject marker on the verb (Hebrew: the clause's subject phrase is marked in the source)
        if heb:
            for s in src:
                if s["pos"] != "verb" or s["person"] != "third":
                    continue
                ls = links.get(s["i"], ())
                if len(ls) != 1:
                    continue
                verb = tgt[ls[0]]
                subj = [c for c in src if c["head"] == s["i"] and c["role"] == "s"]
                nouns = [c for c in subj if c["i"] in nmap and c["crole"] in (None, "regens")]
                cur[0] = pre.get(nmap[nouns[0]["i"]]) if nouns else None
                cur_num[0] = NUM.get(nouns[0].get("num")) if nouns else None
                if nouns:
                    obs.append(("subj", side, tgt[nmap[nouns[0]["i"]]], verb, s["num"]))
                elif not subj:
                    obs.append(("subj0", side, None, verb, s["num"]))
                else:
                    counts["subj_other", side] += 1
        # ---- Greek: the verb's arguments come from the frames table; the subject is the argument in the nominative
        else:
            by_key = {c["key"]: c for c in src if c["key"]}
            for s in src:
                if s["pos"] != "verb" or s["person"] != "third" or s["key"] not in frames or os.environ.get("GRK_SUBJ") == "0":
                    continue
                ls = links.get(s["i"], ())
                if len(ls) != 1:
                    continue
                verb = tgt[ls[0]]
                subj = [by_key[a] for a in frames[s["key"]] if a in by_key and by_key[a]["case"] == "nominative"]
                nouns = [c for c in subj if c["i"] in nmap and c["num"] == s["num"]]
                cur[0] = pre.get(nmap[nouns[0]["i"]]) if nouns else None
                cur_num[0] = NUM.get(nouns[0].get("num")) if nouns else None
                if nouns:
                    obs.append(("subj", side, tgt[nmap[nouns[0]["i"]]], verb, s["num"]))
                elif not subj:
                    obs.append(("subj0", side, None, verb, s["num"]))
                else:
                    counts["subj_other", side] += 1
    # the Greek-side subject is used only where the Hebrew side gives less (New Testament only, or few Old Testament books):
    # on whole Bibles it added nothing in the two known-answer checks, on a New Testament alone it helped
    n = collections.Counter(o[1] for o in obs if o[0] == "subj")
    if n["HEB"] >= n["GRK"] and os.environ.get("GRK_SUBJ") != "1":
        counts["subj_greek_side_unused"] = sum(1 for o in obs if o[0] in ("subj", "subj0") and o[1] == "GRK")
        keep = [not (o[0] in ("subj", "subj0") and o[1] == "GRK") for o in obs]
        obs, okind, onum = [o for o, k in zip(obs, keep) if k], [x for x, k in zip(okind, keep) if k], [x for x, k in zip(onum, keep) if k]
    # What stands in front of a noun may change its agreement (a locative: pa-musi takes pa- forms, not the noun's own). Per kind of
    # front material: of the "of" / possessive forms seen with a noun carrying it, the share that equal that noun's commonest form
    # when it stands free. A kind below one half (20 or more observations) is no head of an agreement observation.
    free = collections.defaultdict(collections.Counter)
    for o, k in zip(obs, okind):
        if k is None and o[0] in ("of", "poss") and o[2]:
            free[o[0], o[2]][o[3]] += 1
    hit, tot = collections.Counter(), collections.Counter()
    for o, k in zip(obs, okind):
        if k is not None and o[0] in ("of", "poss") and sum(free[o[0], o[2]].values()) >= 3:
            tot[k] += 1
            hit[k] += o[3] == free[o[0], o[2]].most_common(1)[0][0]
    drop = {k for k in tot if tot[k] >= 20 and hit[k] / tot[k] < 0.5} if os.environ.get("HEAD_PRE") != "keep" else set()
    if drop:
        counts["front_material_changing_agreement"] = " ".join(f"{k}:{hit[k] / tot[k]:.2f}/{tot[k]}" for k in sorted(drop))
        counts["observations_left_out"] = sum(1 for k in okind if k in drop)
        onum = [x for x, k in zip(onum, okind) if k not in drop]
        obs = [o for o, k in zip(obs, okind) if k not in drop]
    counts["front_material_keeping_agreement"] = " ".join(f"{k}:{hit[k] / tot[k]:.2f}/{tot[k]}" for k in sorted(tot) if k not in drop and tot[k] >= 20)
    return list(obs), counts, list(onum)


NUM = {"singular": "sg", "plural": "pl"}


def main(base, log=None):
    log = log or sys.stdout
    V = load(base + ".pkl.gz")
    obs, counts, onum = observe(V)
    assert len(onum) == len(obs)
    save(obs, base + ".agree.pkl.gz")
    save(onum, base + ".agree_num.pkl.gz")
    print(len(obs), "observations:", dict(collections.Counter((o[0], o[1]) for o in obs)), dict(counts), file=log)
    pairs = read_json(base + ".pairs.json")
    group = {}
    for p in pairs:
        group.setdefault(p["sg"], f"{p['a'] or '-'}/{p['b'] or '-'} sg")
        group.setdefault(p["pl"], f"{p['a'] or '-'}/{p['b'] or '-'} pl")
    big = [g for g, n in collections.Counter(group.values()).most_common(16)]
    for role in ("of", "poss", "dem", "all", "adj", "subj"):
        print(f"== {role}", file=log)
        tab = collections.defaultdict(collections.Counter)
        for r, side, noun, form, extra in obs:
            if r == role and noun in group:
                if role == "poss" and extra != "3s":
                    continue
                tab[group[noun]][form[:2] if role == "subj" else form] += 1
        for g in big:
            c = tab.get(g)
            if c:
                n = sum(c.values())
                print(f"  {g:12} {n:5}  " + "  ".join(f"{w} {k / n:.2f}" for w, k in c.most_common(6)), file=log)
