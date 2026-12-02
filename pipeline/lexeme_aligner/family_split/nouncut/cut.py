"""Step E: the two tables of an edition, in the approved format (format-draft.md).

    main(base, iso, out)   reads <base>.pkl.gz, .nouns.json, .patterns.json, .lang.json, .agree.pkl.gz, .agree_num.pkl.gz, .pairs.json
                           -> <out>/nouns.tsv, classes.tsv   (out = <work>/nouncut/<iso>/<edition>/)
"""
import collections
import csv
import os
import sys

from ..family_data import BANTU as FAM
from .pairs import VOWELS, load, noun_tokens, read_json
from .patterns import features, split_numbers, subject_marker, SEP

OTHER_SHARE = float(os.environ.get("OTHER_SHARE", "0.6"))
ROLE = {"of": "of", "poss": "possessive", "subj": "subject", "dem": "demonstrative", "all": "quantifier"}


def conf(n):
    gap = n.get("gap") or 0.0
    b = n.get("basis")
    if b == "both":
        return 0.9 if gap >= 0.2 else 0.7
    if b == "agreement":
        return 0.75 if gap >= 0.2 else 0.6
    if b == "prefix":
        return 0.8 if gap >= 0.2 else 0.6
    return 0.4


def main(base, iso, out, log=None):
    log = log or sys.stdout
    edition = os.path.basename(base)
    V = load(base + ".pkl.gz")
    N = read_json(base + ".nouns.json")
    P = read_json(base + ".patterns.json")
    lang = read_json(base + ".lang.json") if os.path.exists(base + ".lang.json") else {"augment": False}
    obs = load(base + ".agree.pkl.gz")
    one_form = "/".join(str(c) for c in FAM.ONE_FORM_PAIR)       # the class label of a noun written alike in both numbers
    toks0, _ = noun_tokens(V)
    number0 = collections.defaultdict(collections.Counter)
    for lx, num, vi, si, ti in toks0:
        number0[V[vi]["tgt"][ti].lower()][num] += 1
    onum = load(base + ".agree_num.pkl.gz") if os.path.exists(base + ".agree_num.pkl.gz") else None
    obs, _, _ = split_numbers(base, obs, number0)              # the same per-number reading as patterns.py
    if onum is not None and len(onum) == len(obs):
        feats, stems, keep, fnum = features(obs, nums=onum)
    else:
        feats, stems, keep = features(obs); fnum = [None] * len(feats)
    joined_of = {o[3] for o in obs if o[0] == "of" and o[4] == "joined"}
    toks, freq = noun_tokens(V)
    lex = collections.defaultdict(collections.Counter)
    for lx, num, vi, si, ti in toks:
        lex[V[vi]["tgt"][ti].lower()][lx] += 1
    agree = collections.defaultdict(collections.Counter)
    agree_num = collections.defaultdict(collections.Counter)     # (noun, role, form) -> head noun's number counts
    for (role, noun, f), x in zip(feats, fnum):
        if noun and role in ROLE:
            agree[noun][role, f] += 1
            if x:
                agree_num[noun, role, f][x] += 1
    out = str(out)
    os.makedirs(out, exist_ok=True)

    def cut(w, n):
        pre = n.get("prefix")
        if not pre or not w.startswith(pre):
            return "", "", w
        aug = pre[0] if lang["augment"] and pre[0] in VOWELS else ""
        return aug, pre[len(aug):], w[len(pre):]

    # a locative form of a noun (Swahili mikono-ni 'in the hands'): a noun of a locative class whose front is another noun and whose ending
    # is shared by 5+ such nouns (fix 2026-11-30: shown as a locative form, not as a noun of its own class)
    real = {w for w in N if SEP not in w}
    loc_base = {}
    for w, n in N.items():
        if SEP not in w and n.get("class") in FAM.LOCATIVE:
            for k in range(len(w) - 1, 2, -1):
                if w[:k] in real and len(w) - k <= 3:
                    loc_base[w] = (w[:k], w[k:]); break
    endings = collections.Counter(e for b, e in loc_base.values())
    loc_base = {w: b for w, (b, e) in loc_base.items() if endings[e] >= 5}

    pid = lambda k: f"p{k + 1}"
    rows = []
    for w, n in sorted(N.items(), key=lambda x: -x[1]["count"]):
        if not n.get("basis") or SEP in w:                      # w#pl: the other number of a noun written alike, folded into w's row
            continue
        q = N.get(n.get("number_entry") or "") or {}
        aug, pre, stem = cut(w, n)
        cls = n.get("class")
        ag_cls, pf_cls = n.get("class_agreement"), n.get("class_prefix")
        rows.append({"iso": iso, "edition": edition, "surface": w, "augment": aug, "prefix": pre, "stem": stem,
                     "pattern": pid(n["pattern"]) if n.get("pattern") is not None else "",
                     "class": (f"{cls}/{q['class']}" if cls and q.get("class") and q["class"] != cls else
                               one_form if cls in FAM.ONE_FORM_PAIR and n.get("both_numbers") else cls) or "",
                     "candidates": "" if cls else " ".join(map(str, n.get("candidates") or [])),
                     "number": "sg/pl" if n.get("both_numbers") else n["num"], "partner_surface": (n.get("partner") or "").split(SEP)[0],
                     "lexemes": " ".join(f"{k}={c}" for k, c in lex[w].most_common(6)),
                     "agreement": " ".join(f"{ROLE[r]}:{f}={c}" for (r, f), c in (agree[w] + agree[n.get("number_entry") or ""]).most_common(8)),
                     "animate_agreement": "yes" if ag_cls in (1, 2) and pf_cls not in (None, 1, 2) and pre else "",
                     "basis": n["basis"], "count": n["count"], "p": conf(n), "locative_of": loc_base.get(w, "")})
    with open(os.path.join(out, "nouns.tsv"), "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        wr.writeheader(); wr.writerows(rows)

    # ---- class table: one row per pattern x role x form
    members = collections.defaultdict(list)
    for w, n in N.items():
        if n.get("pattern") is not None and n.get("basis") in ("both", "agreement"):
            members[n["pattern"]].append(w)
    subj0 = collections.Counter()
    for role, side, noun, form, extra in obs:
        if role == "subj0":
            subj0[subject_marker(form), "sg" if extra == "singular" else "pl"] += 1
    partner_pat = collections.defaultdict(collections.Counter)
    for w, n in N.items():
        q = N.get(n.get("partner") or "")
        if n.get("pattern") is not None and q and q.get("pattern") is not None:
            partner_pat[n["pattern"]][q["pattern"]] += 1
    crow = []
    for k, ws in sorted(members.items()):
        if len(ws) < 3:
            continue
        cl = collections.Counter(N[w]["class"] for w in ws if N[w].get("class"))
        tot = sum(cl.values()) or 1
        label = "+".join(str(c) for c, x in sorted(cl.items()) if x / tot >= 0.15) or "x" + str(k + 1)
        num = P["seeds"][k][2]
        pp = partner_pat[k].most_common(1)
        paired = sum(1 for w in ws if N[w].get("partner"))
        partner = f"{pid(pp[0][0])} ({pp[0][1] / max(paired, 1):.2f})" if pp else ""
        how = "pair+agreement" if paired >= 3 else "agreement"
        common = {"iso": iso, "edition": edition, "pattern": pid(k), "number": num, "partner": partner}
        # the nouns' own prefixes, by class
        pre = collections.defaultdict(lambda: [0, 0, collections.Counter()])
        for w in ws:
            aug, p, stem = cut(w, N[w])
            c = N[w].get("class") or ""
            e = pre[c, aug, p]
            e[0] += 1; e[1] += N[w]["count"]; e[2]["vowel" if stem[:1] in VOWELS else "consonant"] += 1
        for (c, aug, p), (nn, tk, ctx) in sorted(pre.items(), key=lambda x: -x[1][0]):
            if nn < 2:
                continue
            context = "any" if min(ctx["vowel"], ctx["consonant"]) / nn >= 0.1 else "before " + ctx.most_common(1)[0][0]
            crow.append({**common, "class": c or label, "role": "noun", "form": (aug + "-" if aug else "") + (p + "-" if p else "(none)"),
                         "context": context, "separable": "yes" if p else "no", "nouns": nn, "tokens": tk,
                         "tokens_with_noun": "", "tokens_without_noun": "", "default": "", "numbered_by": how, "p": round(min(0.95, 0.5 + nn / 40), 2)})
        ag = collections.defaultdict(lambda: [set(), 0])
        agn = collections.defaultdict(collections.Counter)
        for w in ws:
            for (r, f), c in agree[w].items():
                ag[r, f][0].add(w); ag[r, f][1] += c
                agn[r, f].update(agree_num[w, r, f])
        # fix 2026-11-30: a form of this pattern seen mostly (OTHER_SHARE, 60%+) with nouns of the OTHER number is the partner class's form
        # (a noun written alike in the plural takes the plural class's form): such a row carries the partner's class number, taken
        # from the other-number entries of this pattern's nouns (<noun>#pl)
        other_cls = collections.Counter(N[N[w]["number_entry"]].get("class") for w in ws
                                        if N[w].get("number_entry") in N and N[N[w]["number_entry"]].get("class"))
        other_label = str(other_cls.most_common(1)[0][0]) if other_cls else None
        def label_of(r, f):
            c = agn[r, f]
            if other_label and sum(c.values()) >= 5 and c["pl" if num == "sg" else "sg"] / sum(c.values()) >= OTHER_SHARE:
                return other_label, ("pl" if num == "sg" else "sg")
            return label, num
        by_role = collections.Counter()
        for (r, f), (s, c) in ag.items():
            by_role[r] += c
        for (r, f), (s, c) in sorted(ag.items(), key=lambda x: (x[0][0], -x[1][1])):
            if c / by_role[r] < 0.15 or len(s) < 2:
                continue
            joined = r in ("poss", "all", "subj") or (r == "of" and f in joined_of)
            lab, rnum_ = label_of(r, f)
            row = {**common, "number": rnum_, "class": lab, "role": ROLE[r], "form": f + "-" if joined else f, "context": "any", "separable": "",
                   "nouns": len(s), "tokens": c, "tokens_with_noun": "", "tokens_without_noun": "", "default": "", "numbered_by": how,
                   "p": round(c / by_role[r], 2)}
            if r == "subj":
                row["tokens_with_noun"], row["tokens_without_noun"] = c, subj0.get((f, num), 0)
            crow.append(row)
    for num in ("sg", "pl"):                                     # the subject form most used when no noun stands in the clause
        cands = [r for r in crow if r["role"] == "subject" and r["number"] == num and r["tokens_without_noun"]]
        if cands:
            max(cands, key=lambda r: r["tokens_without_noun"])["default"] = "yes"
    if crow:
        with open(os.path.join(out, "classes.tsv"), "w", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=list(crow[0]), delimiter="\t")
            wr.writeheader(); wr.writerows(crow)
    print(f"{edition}: nouns.tsv {len(rows)} rows, classes.tsv {len(crow)} rows -> {out}", file=log)
    return {"nouns": len(rows), "classes": len(crow)}
