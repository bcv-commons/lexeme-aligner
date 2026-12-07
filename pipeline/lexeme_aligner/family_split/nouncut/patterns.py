"""Step C: agreement patterns. Nouns are grouped by the set of agreement forms they occur with; the pattern is the key of a class.

    main(base, first_key=None)   reads <base>.pkl.gz, .agree.pkl.gz, .agree_num.pkl.gz, .pairs.json, .key.json (choose_key's rule)
                                 -> <base>.patterns.json (+ a logged table)
"""
import collections
import os
import json
import math
import sys

from .pairs import class_fix, load, noun_tokens, read_json

VOWELS = set("aeiouáéíóúàèìòùâêîôûãẽĩõũɛɔəɪʊ")
ROLES = ("of", "poss", "subj", "dem", "all")


def best_ending(counter, min_share=0.01):
    """The stem of a closed-list word ('-ake', '-ote'): the longest vowel-initial ending such that what stands before it, in the
    frequent forms, is a consonant group only (the agreement part before a vowel) and that covers nearly as much as any ending does."""
    n = sum(counter.values())
    forms = {w: c for w, c in counter.items() if c / n >= min_share and len(w) >= 3}
    cover, kinds = collections.Counter(), collections.defaultdict(set)
    for w, c in forms.items():
        for k in range(2, len(w) + 1):
            e, rest = w[-k:], w[:-k]
            if e[0] in VOWELS and not any(ch in VOWELS for ch in rest):
                cover[e] += c
                kinds[e].add(rest)
    good = {e: c for e, c in cover.items() if len(kinds[e]) >= 3}
    if not good:
        return None
    top = max(good.values())
    return max((e for e, c in good.items() if c >= 0.8 * top), key=len)


def subject_marker(verb):
    w = verb
    if not w:
        return None
    if w[0] in VOWELS:
        return w[0]
    for k in (1, 2, 3):
        if k < len(w) and w[k] in VOWELS:
            return w[:k + 1]
    return None


def features(obs, min_share=0.012, nums=None):
    """Each observation -> (noun, 'role:form') with the closed-list word reduced to its agreement part. With `nums` (the head noun's
    number per observation), a fourth list comes back: the number of each kept feature."""
    by_role = collections.defaultdict(collections.Counter)
    for role, side, noun, form, extra in obs:
        by_role[role if role != "poss" else f"poss.{extra}"][form] += 1
    stems = {r: best_ending(c) for r, c in by_role.items() if r.startswith("poss.") or r == "all"}
    raw, rnum = [], []
    for oi, (role, side, noun, form, extra) in enumerate(obs):
        if role == "of":
            f = form if form != "-" and len(form) <= 4 else None
        elif role == "poss":
            st = stems.get(f"poss.{extra}")
            f = (form[:-len(st)] or "0") if st and form.endswith(st) else None
        elif role == "all":
            st = stems.get("all")
            f = (form[:-len(st)] or "0") if st and form.endswith(st) else None
        elif role in ("subj", "subj0"):
            f = subject_marker(form)
        elif role == "dem":
            f = form
        else:
            continue
        if f:
            raw.append((role, noun, f))
            rnum.append(nums[oi] if nums is not None else None)
    tot = collections.defaultdict(collections.Counter)
    for role, noun, f in raw:
        tot[role][f] += 1
    keep = {role: {f for f, c in cnt.items() if c / sum(cnt.values()) >= min_share} for role, cnt in tot.items()}
    kept = [(role, noun, f) for role, noun, f in raw if f in keep[role]]
    if nums is not None:
        return kept, stems, keep, [x for (role, noun, f), x in zip(raw, rnum) if f in keep[role]]
    return kept, stems, keep


KEY_RULE = "richer"
SEP = "#"
SPLIT_MIN = int(os.environ.get("SPLIT_MIN", "2"))
SPLIT_SHARE = float(os.environ.get("SPLIT_SHARE", "0.1"))
OF_KEEP_SHARE = float(os.environ.get("OF_KEEP_SHARE", "0.5"))
SPLIT_OBS = int(os.environ.get("SPLIT_OBS", "8"))      # of / possessive observations needed in EACH number to split a noun


def one_form_nouns(number, partners):
    """Nouns written alike in both numbers (no partner form; the source's other number at 3+ places and a quarter or more): the
    same rule as number.py's `both_numbers`."""
    out = set()
    for w, c in number.items():
        if w in partners or len(c) < 2:
            continue
        top = c.most_common(1)[0][1]
        minority = sum(c.values()) - top
        if minority >= SPLIT_MIN and minority >= SPLIT_SHARE * sum(c.values()):
            out.add(w)
    return out


def split_numbers(base, obs, number):
    """fix 2026-11-30: a noun written alike in singular and plural (Swahili dhambi) takes the singular's agreement in its singular
    places and the plural's in its plural places (ya / za). Its observations are read as two entries, `w#sg` and `w#pl`, so the
    two numbers fall into their own patterns instead of one joined pattern. -> (obs, number, {w: (w#sg, w#pl)})"""
    if os.environ.get("SPLIT_NUMBERS", "1") != "1" or not os.path.exists(base + ".agree_num.pkl.gz"):
        return obs, number, {}
    onum = load(base + ".agree_num.pkl.gz")
    if len(onum) != len(obs):
        return obs, number, {}
    partners = set()
    if os.path.exists(base + ".pairs.json"):
        for p in read_json(base + ".pairs.json"):
            partners.update((p["sg"], p["pl"]))
    one = one_form_nouns(number, partners)
    # split only where the two numbers really take different agreement: the commonest 'of' or possessive word differs between the
    # singular and the plural places (2+ observations each). A mass noun (singular or plural in the source, one agreement form
    # either way) stays one entry.
    per = collections.defaultdict(collections.Counter)
    for o, num in zip(obs, onum):
        if o[2] in one and num in ("sg", "pl") and o[0] in ("of", "poss"):
            per[o[2], o[0], num][o[3]] += 1
    differ = set()
    for w in one:
        for role in ("of", "poss"):
            a, b = per.get((w, role, "sg")), per.get((w, role, "pl"))
            if a and b and sum(a.values()) >= SPLIT_OBS and sum(b.values()) >= SPLIT_OBS and a.most_common(1)[0][0] != b.most_common(1)[0][0]:
                differ.add(w)
    one &= differ
    new_obs = []
    for o, num in zip(obs, onum):
        if o[2] in one and num in ("sg", "pl"):
            o = (o[0], o[1], o[2] + SEP + num, o[3], o[4])
        new_obs.append(o)
    new_num = collections.defaultdict(collections.Counter, {w: c for w, c in number.items() if w not in one})
    for w in one:
        for num in ("sg", "pl"):
            if number[w][num]:
                new_num[w + SEP + num][num] = number[w][num]
    return new_obs, new_num, {w: (w + SEP + "sg", w + SEP + "pl") for w in one}


def cluster(feats, number, min_seed=4, rounds=3, key_rule=None):
    """Seeds in three levels: (1) the 'of' form, with the possessive and 'all' agreement mapped onto it; (2) the subject marker, with the
    demonstrative mapped onto it; (3) the noun's number. Then every noun with evidence goes to its likeliest pattern."""
    ev = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))      # noun -> role -> form counts
    for role, noun, f in feats:
        if noun and role in ROLES:
            ev[noun][role][f] += 1
    for noun in ev:
        if number.get(noun):
            ev[noun]["num"].update(number[noun])

    def top(c, share=0.6, n=2):
        if not c or sum(c.values()) < n:
            return None
        f, k = c.most_common(1)[0]
        return f if k / sum(c.values()) >= share else None

    def mapping(role_a, role_b):
        """form of role_a -> the form of role_b it most often shares a noun with."""
        co = collections.defaultdict(collections.Counter)
        for noun, r in ev.items():
            a, b = top(r[role_a], 0.7, 2), top(r[role_b], 0.7, 2)
            if a and b:
                co[a][b] += 1
        return {a: c.most_common(1)[0][0] for a, c in co.items() if c.most_common(1)[0][1] >= 2 and c.most_common(1)[0][1] / sum(c.values()) >= 0.6}

    def strong(role):
        c = collections.Counter(top(r[role], 0.6, 2) for r in ev.values())
        return {f for f, n in c.items() if f and n >= min_seed}

    # the first key is the "of" form or the possessive's agreement part, whichever shows more agreement forms. An "of" form counts
    # only when it goes with one possessive form (a word that stands with nouns of every kind, like 'and', is no agreement form).
    s_of, s_poss = strong("of"), strong("poss")
    raw_of, raw_poss = sorted(s_of), sorted(s_poss)
    of2poss, poss2of = mapping("of", "poss"), mapping("poss", "of")
    # the "of" form as the key with nothing dropped ("of-old"), or the richer of "of" / possessive with non-agreeing "of" forms
    # dropped ("richer"): neither wins everywhere, so choose_key.py picks per edition the one whose classes repeat better between
    # two halves of the text (<tag>.key.json, handed in as `key_rule` by main(), where the environment variable overrides it)
    OLD = (key_rule or os.environ.get("FIRST_KEY") or KEY_RULE) == "of-old"
    if len(s_poss) >= 3 and not OLD:
        s_of = {g for g in s_of if g in of2poss or g in poss2of.values()}
    # fix 2026-11-30: also under "of-old", an "of" form that goes with no one possessive form (Swahili `na` 'and') is not an agreement form
    if OLD and len(s_poss) >= 3 and os.environ.get("OF_FILTER", "1") == "1":
        # kept when mapped either way, or when it is a possessive's agreement part + -a (the connective's shape: kw- + a = kwa)
        drop = {g for g in s_of if g not in of2poss and g not in poss2of.values() and not (g.endswith("a") and g[:-1] in s_poss)}
        # fix 2026-11-30 (after run 5d): drop only on evidence that the form does not agree: 5+ of its nouns show a possessive and
        # under OF_KEEP_SHARE of them share one possessive form (swh na 'and, with' stands with nouns of every class: dropped). A form
        # that agrees but only lacks a mapped possessive mate (yom lu / mu, lug lwa), or has too little evidence, is kept.
        if OF_KEEP_SHARE > 0:
            for g in sorted(drop):
                co = collections.Counter(r["poss"].most_common(1)[0][0] for r in ev.values() if r["of"].get(g) and r["poss"])
                share = co.most_common(1)[0][1] / sum(co.values()) if co else 0.0
                if os.environ.get("DEBUG_OF"):
                    print("DEBUG of-form", g, sum(co.values()), round(share, 2), co.most_common(3))
                if sum(co.values()) < 5 or share >= OF_KEEP_SHARE:   # dropped only on evidence that it does not agree
                    drop.discard(g)
        s_of -= drop
        for r in ev.values():
            for f in [f for f in r["of"] if f in drop]:
                del r["of"][f]
    anchor, other = ("of", "poss") if OLD or len(s_of) >= len(s_poss) else ("poss", "of")
    ok_anchor = s_of if anchor == "of" and len(s_poss) >= 3 and not OLD else None
    other2a, all2a = mapping(other, anchor), mapping("all", anchor)
    if ok_anchor is not None:
        other2a = {f: g for f, g in other2a.items() if g in ok_anchor}
        all2a = {f: g for f, g in all2a.items() if g in ok_anchor}
    poss2of, all2of = other2a, all2a                             # names kept: other role -> first key, 'all' -> first key
    if len(s_poss) >= 3 and not OLD:                             # an "of" form that is no agreement form is no evidence either
        keep_of = s_of | set(of2poss) | set(poss2of.values() if anchor == "of" else ())
        for r in ev.values():
            for f in [f for f in r["of"] if f not in keep_of]:
                del r["of"][f]
    lvl1 = {}
    for noun, r in ev.items():
        votes = collections.Counter({f: n for f, n in r[anchor].items() if ok_anchor is None or f in ok_anchor})
        for f, n in r[other].items():
            if f in other2a:
                votes[other2a[f]] += n
        for f, n in r["all"].items():
            if f in all2a:
                votes[all2a[f]] += n
        t = top(votes, 0.6, 3)
        if t:
            lvl1[noun] = t
    # subject forms that tell level-1 groups apart (a form spread over all groups, like a negative, says nothing)
    spread = collections.defaultdict(collections.Counter)
    for noun, g in lvl1.items():
        for f, n in ev[noun]["subj"].items():
            spread[f][g] += n
    telling = {f for f, c in spread.items() if sum(c.values()) >= 20 and c.most_common(1)[0][1] / sum(c.values()) >= 0.45}
    dem2subj = collections.defaultdict(collections.Counter)
    for noun, r in ev.items():
        a = top(r["dem"], 0.7, 2)
        b = top(collections.Counter({f: n for f, n in r["subj"].items() if f in telling}), 0.6, 2)
        if a and b:
            dem2subj[a][b] += 1
    dem2subj = {a: c.most_common(1)[0][0] for a, c in dem2subj.items() if c.most_common(1)[0][1] >= 2}
    sig = {}
    for noun, g in lvl1.items():
        r = ev[noun]
        votes = collections.Counter({f: n for f, n in r["subj"].items() if f in telling})
        for f, n in r["dem"].items():
            if f in dem2subj:
                votes[dem2subj[f]] += n
        s2, num = top(votes, 0.55, 2), top(r["num"], 0.7, 2)
        if not s2:                                   # no subject evidence: the demonstrative itself is the second key
            d = top(r["dem"], 0.6, 2)
            s2 = f"dem:{d}" if d and d not in dem2subj else None
        if num:
            sig[noun] = (g, s2, num)
    # a (group, number) is one pattern, unless its nouns split into two or more subject forms with enough nouns each
    seeds, member = [], {}
    by_gn = collections.defaultdict(collections.Counter)
    for noun, (g, s2, num) in sig.items():
        by_gn[g, num][s2] += 1
    for (g, num), c in sorted(by_gn.items(), key=lambda x: -sum(x[1].values())):
        if sum(c.values()) < min_seed:
            continue
        subs = [s2 for s2, n in c.most_common() if s2 and n >= min_seed]
        if len(subs) >= 2:
            for s2 in subs:
                seeds.append((g, s2, num))
        else:
            seeds.append((g, subs[0] if subs else "*", num))
    # a "dem:" seed and a subject seed of the same group and number are one pattern when their nouns share that demonstrative
    joined = {}
    for sd in list(seeds):
        if str(sd[1]).startswith("dem:"):
            d = sd[1][4:]
            for other in seeds:
                if other[0] == sd[0] and other[2] == sd[2] and other is not sd and not str(other[1]).startswith("dem:") and other[1] != "*":
                    c = collections.Counter()
                    for noun, sg in sig.items():
                        if sg == other:
                            c.update(ev[noun]["dem"])
                    if c and c.most_common(1)[0][0] == d:
                        joined[sd] = other
    seeds = [sd for sd in seeds if sd not in joined]
    sig = {noun: joined.get(sg, sg) for noun, sg in sig.items()}
    for noun, (g, s2, num) in sig.items():
        if (g, s2, num) in seeds:
            member[noun] = seeds.index((g, s2, num))
        else:
            one = [k for k, sd in enumerate(seeds) if sd[0] == g and sd[2] == num]
            if len(one) == 1:
                member[noun] = one[0]
    roles = ROLES + ("num",)
    vocab = collections.defaultdict(set)
    for noun, r in ev.items():
        for role, c in r.items():
            vocab[role].update(c)
    assign, prob = {}, []
    for _ in range(rounds):
        prob = []
        for k in range(len(seeds)):
            cnt = collections.defaultdict(collections.Counter)
            for noun, kk in member.items():
                if kk == k:
                    for role, c in ev[noun].items():
                        cnt[role].update(c)
            prob.append({role: {f: (cnt[role][f] + 0.5) / (sum(cnt[role].values()) + 0.5 * len(vocab[role])) for f in vocab[role]} for role in roles})
        prior = collections.Counter(member.values())
        assign = {}
        for noun, r in ev.items():
            ll = []
            for k in range(len(seeds)):
                x = math.log(prior[k] + 1)
                for role, c in r.items():
                    w = 0.5 if role == "num" else 1.0
                    q = min(1.0, 12 / sum(c.values())) if class_fix("cap") and c else None
                    for f, n in c.items():
                        x += w * (min(n, 12) if q is None else q * n) * math.log(prob[k][role][f])
                ll.append(x)
            order = sorted(range(len(seeds)), key=lambda k: -ll[k])
            if not order:                                   # too little text for any pattern
                continue
            margin = ll[order[0]] - ll[order[1]] if len(order) > 1 else 9.0
            n_agree = sum(sum(c.values()) for role, c in r.items() if role != "num")
            assign[noun] = (order[0], round(margin, 2), n_agree, order[1] if len(order) > 1 else None)
        member = {noun: a[0] for noun, a in assign.items() if a[1] >= 2.0 and a[2] >= 3}
    return seeds, assign, ev, prob, {"first_key": anchor, "key_rule": "of-old" if OLD else "richer", "strong_of": raw_of, "strong_poss": raw_poss, "poss2of": poss2of, "all2of": all2of, "dem2subj": dem2subj, "telling_subject_forms": sorted(telling)}


def main(base, first_key=None, log=None):
    """`first_key`: the pattern key to use whatever <base>.key.json says (choose_key tests both rules on halves of the text)"""
    log = log or sys.stdout
    V = load(base + ".pkl.gz")
    obs = load(base + ".agree.pkl.gz")
    toks, freq = noun_tokens(V)
    number = collections.defaultdict(collections.Counter)
    for lex, num, vi, si, ti in toks:
        number[V[vi]["tgt"][ti].lower()][num] += 1
    key_rule = first_key or os.environ.get("FIRST_KEY") or (read_json(base + ".key.json")["rule"] if os.path.exists(base + ".key.json") else None)
    obs, number, split = split_numbers(base, obs, number)
    print("nouns written alike in both numbers, read per number:", len(split), file=log)
    feats, stems, keep = features(obs)
    print("stems found:", stems, file=log)
    print("forms kept:", {r: sorted(v) for r, v in keep.items()}, file=log)
    seeds, assign, ev, prob, maps = cluster(feats, number, key_rule=key_rule)
    print("maps:", maps, file=log)
    sure = {n: a[0] for n, a in assign.items() if a[1] >= 2.0 and a[2] >= 2}
    print(len(assign), "noun forms with agreement evidence;", len(sure), "assigned with margin >= 2;", len(seeds), "patterns", file=log)
    rows = []
    for k, s in enumerate(seeds):
        ns = [n for n, kk in sure.items() if kk == k]
        num = collections.Counter()
        pre = collections.Counter()
        for n in ns:
            num[number[n].most_common(1)[0][0] if number[n] else "?"] += 1
            pre[n[:2]] += 1
        best = {role: max(prob[k][role].items(), key=lambda x: x[1]) for role in ROLES if prob[k][role]}
        rows.append((k, s, len(ns), num, pre, best, sorted(ns, key=lambda n: -assign[n][2])[:8]))
    for k, s, n, num, pre, best, ex in sorted(rows, key=lambda r: -r[2]):
        print(f"P{k:<2} {str(s):22} nouns {n:4}  sg {num['sg']:4} pl {num['pl']:4} | " + "  ".join(f"{r} {f} {p:.2f}" for r, (f, p) in best.items()), file=log)
        print("      first letters: " + " ".join(f"{a} {c}" for a, c in pre.most_common(7)) + " | " + ", ".join(ex), file=log)
    with open(base + ".patterns.json", "w", encoding="utf-8") as f:
        json.dump({"stems": stems, "seeds": seeds, "assign": assign, "maps": maps,
                   "patterns": [{role: sorted(((f, round(p, 3)) for f, p in prob[k][role].items() if p >= 0.03), key=lambda x: -x[1]) for role in ROLES + ("num",)} for k in range(len(seeds))]},
                  f, ensure_ascii=False)
