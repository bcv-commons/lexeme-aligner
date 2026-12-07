"""Step D: a class number per noun form, from its agreement pattern, its own prefix and its other-number partner.
The numbering is the one comparative Bantu studies use; what each class's forms can look like in a daughter language (the class
shapes, reflex sets and pairings) is family knowledge used as a guide, never output: it is not in this file but in the family's
internal data file (family_data.BANTU, config/family-internal/bantu.json).

    main(base)   reads <base>.pkl.gz, .patterns.json, .pairs.json, .lang.json  -> <base>.nouns.json
"""
import collections
import math
import os
import json
import sys
import unicodedata

from ..family_data import BANTU as FAM
from .pairs import class_fix, load, noun_tokens, read_json
from .patterns import VOWELS, SEP, one_form_nouns

SOFT = os.environ.get("SOFT", "1") == "1"
SOFT_MIN = int(os.environ.get("SOFT_MIN", "3"))
SOFT_MARGIN = float(os.environ.get("SOFT_MARGIN", "0.5"))
OWNER_NEAR = float(os.environ.get("OWNER_NEAR", "0.12"))
OWNER_FORMS = os.environ.get("OWNER_FORMS", "1")
OWNER_PAIR = os.environ.get("OWNER_PAIR", "0")   # off: swh 910/83 -> 900/94 with it (class table cleaner, nouns worse)
PNUM_SHARE = float(os.environ.get("PNUM_SHARE", "0.65"))
FILL_TYPES = int(os.environ.get("FILL_TYPES", "10"))
FILL_FIT = float(os.environ.get("FILL_FIT", "0.85"))
OWNER_MATCH = os.environ.get("OWNER_MATCH", "0")   # off: swh_ulb 887/92 -> 877/109 with it


def reflexes(proto):
    """A (consonant, vowel) shape may have its own reflex set (the family data's override), else the consonant's."""
    return FAM.REFLEX_OVERRIDE.get(proto) or FAM.REFLEX[proto[0]]


def deglide(form):
    """A subject form that is glide + vowel may be the class vowel before a tense vowel: wa- = u + a, ya- = i + a."""
    c, v = split_cv(form)
    return {"w": "u", "y": "i"}.get(c) if v else None


# letters that write the same sounds as plain ones (for comparing a written form with a reconstructed shape only; the tables keep
# the edition's own spelling): tone and length marks go, special vowel and consonant letters go to their plain neighbours
PLAIN = {"ɛ": "e", "ɔ": "o", "ə": "e", "ɪ": "i", "ʊ": "u", "ɨ": "i", "ʉ": "u", "ɓ": "b", "ɗ": "d", "β": "b", "ʋ": "v", "ŋ": "ng", "ɣ": "g",
         "ɲ": "ny", "ʼ": "", "'": "", "’": "", "ꞌ": ""}


def plain(form):
    out = "".join(ch for ch in unicodedata.normalize("NFD", form) if not unicodedata.combining(ch))
    return "".join(PLAIN.get(ch, ch) for ch in out)


def split_cv(form):
    """'cha' -> ('ch', 'a'); 'a' -> ('', 'a'); 'vy' -> ('vy', '')."""
    form = plain(form)
    i = 0
    while i < len(form) and form[i] not in VOWELS:
        i += 1
    return form[:i], form[i:i + 1]


def fit(form, proto, drop_vowel=False):
    """0..1: how well a written form fits a reconstructed (consonant, vowel)."""
    if form is None:
        return None
    form = plain(form)
    c, v = split_cv(form)
    pc, pv = proto
    rs = reflexes(proto)
    if form and form[-1] in "nm" and len(form) > 1 and any(ch in VOWELS for ch in form[:-1]):
        # a syllable and then a nasal (zi-n-): the nasal classes with something before; for other classes the nasal is unexplained
        return 0.9 if not pv else 0.4 * fit(form[:-1], proto)
    cs = 0.0 if c not in rs else (1.0 if rs.index(c) == 0 or c == pc else 0.8 if c else 0.45)
    if drop_vowel:
        return cs
    if not pv:                                               # a class whose prefix has no vowel: a prefix with a vowel of its own is something else
        return cs * (0.3 if v else 1.0)
    if not v and c == pc and c in FAM.SYLLABIC:              # a syllabic consonant: the prefix's vowel lost (the family's table)
        return 0.6 * cs + 0.4 * FAM.SYLLABIC[c].get(pv, FAM.SYLLABIC[c]["other"])
    vs = 1.0 if v in FAM.VREFLEX[pv] else 0.0
    if not v and c and c[-1] in ("w", "y"):                  # the vowel became a glide before a vowel: kw-, vy-, mw-
        vs = 1.0 if (c[-1] == "w") == (pv == "u") else 0.3
        if class_fix("glide") and c[-1] == "y" and pv not in ("i", "u"):      # -y is the glide of i: of no other class vowel
            vs = 0.3
        cs = max(cs, 0.8 if c[:-1] in rs or c in rs else 0.0)
    return 0.6 * cs + 0.4 * vs


def open_of(w):
    """'obulungi' -> 'obu', 'okwagala' -> 'okw': initial vowel, consonant(s), vowel or its glide; None for another shape or when hardly anything is left"""
    if not w or plain(w[0]) not in VOWELS:
        return None
    i = 1
    while i < len(w) and plain(w[i]) not in VOWELS:
        i += 1
    if not 1 < i <= 3 or len(w) <= i + 3:
        return None
    return w[:i] if i > 2 and w[i - 1] in "wy" else w[:i + 1]


def augment_vowels(words):
    """The initial vowel -> the class vowel it copies, as this edition writes it: the family's table (u-mu-, i-mi-), or o-mu-, e-mi- where
    more nouns open with o + consonant + u than with u + consonant + u"""
    n = collections.Counter(plain(x[0]) + plain(x[-1]) for w in words if (x := open_of(w)))
    return {**FAM.AUGMENT_VOWEL, "o": "u", "e": "i"} if n["ou"] > n["uu"] else FAM.AUGMENT_VOWEL


def fit_next(pre, rest, proto):
    """fit() of a noun prefix cut off before its vowel: singular and plural share it (Ganda ek|igambo ~ eb|igambo), so the pair leaves `b` where
    the prefix is bi. The vowel after it is read too. It speaks for a class with that vowel, and against a class whose vowel is another i / u and
    whose consonant is unchanged: before another vowel that one would be a glide (bu + i = bwi). A changed consonant (ch|akula) says nothing."""
    f, (c, v), (pc, pv) = fit(pre, proto), split_cv(pre), proto
    if not c or v or c[-1] in "wyn" or not rest:
        return f
    nxt = plain(rest[0])
    if nxt in ("w", "y") and plain(rest[1:2]) in VOWELS and rest[1:]:        # eb|yambalo: the glide is the class vowel (bi + a)
        nxt = {"w": "u", "y": "i"}[nxt]
    if nxt not in VOWELS:
        return f
    if pv and nxt in FAM.VREFLEX[pv] and nxt in "iu":
        return max(f, fit(pre + nxt, proto)) if c in (pc, reflexes(proto)[0]) else f
    return 0.5 * f if pv in ("i", "u") and c == pc else f


def fit_fused(c, proto):
    """How well the consonant part of an agreement word that stands before a vowel ('of' w-a, possessive ch-ake) fits a class:
    the class's vowel shows as a glide (u -> w, i -> y), alone when the consonant was lost, or after it (kw, mw, vy)."""
    pc, pv = proto
    c = plain(c)
    glide = {"u": "w", "i": "y"}.get(pv, "")
    rs = reflexes(proto)
    best = 0.0
    if glide and c == glide and "" in rs:
        best = 0.7                                            # consonant lost: fits, but says little (many classes allow it)
    if glide and len(c) > 1 and c.endswith(glide) and c[:-1] in rs:
        best = 1.0
    if c and c in rs:
        direct = 1.0 if rs.index(c) == 0 or c == pc else 0.8
        if c in ("w", "y") and glide and c != glide:
            direct = 0.6                                      # the wrong glide for this class's vowel
        best = max(best, direct)
    return best


def pattern_forms(pat, telling):
    def top(role, ok=lambda f: True, p=0.25):
        for f, pr in pat.get(role, []):
            if ok(f) and pr >= p:
                return f
        return None
    return {"subj": top("subj", lambda f: f in telling, p=0.35), "of": top("of", p=0.4), "poss": top("poss", p=0.4), "num": top("num", p=0.7)}


def agreement_score(forms, cls):
    np_, pp, num = FAM.PROTO[cls]
    parts = []
    special = FAM.SUBJECT_FORMS.get(cls, {})      # subject forms of the class outside the regular fit
    s = forms.get("subj")
    if s:
        def one(x):
            return max(fit(x, pp), special.get(x, 0.0))
        alt = deglide(s)
        parts.append(max(one(s), 0.9 * one(alt) if alt else 0.0) * 1.2)
    for role in ("of", "poss"):
        f = forms.get(role)
        if f:
            c, v = split_cv(f)
            parts.append(fit_fused(c, pp))
    return sum(parts) / len(parts) if parts else None


def main(base, log=None):
    log = log or sys.stdout
    PROTO, PAIRINGS = FAM.PROTO, FAM.PAIRINGS
    V = load(base + ".pkl.gz")
    P = read_json(base + ".patterns.json")
    pairs = read_json(base + ".pairs.json")
    toks, freq = noun_tokens(V)
    number, count = collections.defaultdict(collections.Counter), collections.Counter()
    for lex, num, vi, si, ti in toks:
        w = V[vi]["tgt"][ti].lower()
        number[w][num] += 1
        count[w] += 1
    telling = set(P["maps"]["telling_subject_forms"])
    lang = base + ".lang.json"
    augment = read_json(lang)["augment"] if os.path.exists(lang) else False
    pforms = [pattern_forms(p, telling) for p in P["patterns"]]
    for k, f in enumerate(pforms):
        f["num"] = f["num"] or P["seeds"][k][2]              # the seed's number when the members' own counts are mixed
    prefix, partner, pair_side = {}, {}, {}
    for p in pairs:
        pair_side.setdefault(p["sg"], "sg"); pair_side.setdefault(p["pl"], "pl")
        prefix.setdefault(p["sg"], p["a"]); prefix.setdefault(p["pl"], p["b"])
        partner.setdefault(p["sg"], p["pl"]); partner.setdefault(p["pl"], p["sg"])
    # prefixes each pattern's paired nouns show: a guess for nouns of that pattern without a pair
    by_pat = collections.defaultdict(collections.Counter)
    for w, a in P["assign"].items():
        if a[1] >= 2.0 and w in prefix:
            by_pat[a[0]][prefix[w]] += 1
    inventory = {"a": collections.Counter(p["a"] for p in pairs), "b": collections.Counter(p["b"] for p in pairs)}
    # a prefix that stands on one side only of the number pairs tells the number of an unpaired noun too
    prefix_side = {x: "sg" for x, k in inventory["a"].items() if x and k >= 3 and k >= 4 * inventory["b"].get(x, 0)}
    prefix_side.update({x: "pl" for x, k in inventory["b"].items() if x and k >= 3 and k >= 4 * inventory["a"].get(x, 0)})
    one = one_form_nouns(number, set(partner)) if os.environ.get("SPLIT_NUMBERS", "1") == "1" else set()
    one = {w for w in one if any(w + SEP + x in P["assign"] for x in ("sg", "pl"))}

    def assignment(a):
        """-> (pattern, second pattern for a soft one)"""
        if a and a[1] >= 2.0 and a[2] >= 2:
            return a[0], None
        if SOFT and a and a[2] >= SOFT_MIN and a[1] >= SOFT_MARGIN and a[3] is not None:
            return a[0], a[3]
        return None, None
    # fill: the openings (initial vowel, consonant, vowel) that FILL_TYPES or more nouns of the edition share, for a class whose nouns have no plural (obu-, oku-)
    opening = collections.Counter(x for w in count if count[w] >= 2 and (x := open_of(w))) if class_fix("fill") and augment else {}
    aug_vowel = augment_vowels([w for w in count if count[w] >= 2]) if class_fix("vowel") and augment else FAM.AUGMENT_VOWEL
    nouns = {}
    for w in count:
        if count[w] < 2:
            continue
        a = P["assign"].get(w)
        if w in one:                                             # written alike in both numbers: the majority number's entry
            a = P["assign"].get(w + SEP + number[w].most_common(1)[0][0])
        # SOFT (fix 2026-11-30): enough agreement but two near-twin patterns compete (same 'of', differing in a weak subject form):
        # keep the likelier pattern, and let the class come from the better of the two patterns' fits plus the noun's own prefix
        pat, pat2 = assignment(a)
        num = number[w].most_common(1)[0][0]
        pre, pre_basis = prefix.get(w), "pair" if w in prefix else None
        if not pre and pat is not None:                          # also when the pair left no prefix letter (the shared part began at a vowel)
            cands = [x for x, n in by_pat[pat].items() if x and n >= 2 and w.startswith(x) and len(w) > len(x) + 1]
            if cands:
                pre, pre_basis = max(cands, key=len), "pattern" if pre is None else "pair+pattern"
        hint = None
        if pre is None and (pat is None or pat2 is not None):
            side = "a" if num == "sg" else "b"
            cands = [x for x, n in inventory[side].items() if x and n >= 3 and w.startswith(x) and len(w) > len(x) + 1]
            if cands and pat is None:
                pre, pre_basis = max(cands, key=len), "guess"
            else:                                                # a soft noun: the guessed prefix helps choose between the two patterns' classes
                both = [x for side_ in ("a", "b") for x, n in inventory[side_].items() if x and n >= 3 and w.startswith(x) and len(w) > len(x) + 1]
                hint = max(both, key=len) if both else None
        if opening and (x := open_of(w)) and opening[x] >= FILL_TYPES and pat is None and len(hint or "") < 2 and pre_basis in (None, "guess") and len(x) > len(pre or ""):
            pre, pre_basis, hint = x, "guess", None
        minority = sum(number[w].values()) - number[w][num]
        nouns[w] = {"pattern": pat, "pattern2": pat2, "num": num, "prefix": pre, "prefix_basis": pre_basis, "prefix_hint": hint, "count": count[w],
                    "n_agree": a[2] if a else 0, "margin": a[1] if a else None,
                    # one written form for both numbers: no partner form, and the source's other number at 3+ places and a quarter or more
                    "both_numbers": w not in partner and minority >= 3 and minority >= 0.25 * sum(number[w].values())}

    # the other number of a noun written alike in both: an entry of its own (w#pl), its partner, so 9 pairs with 10
    for w in one:
        if w not in nouns:
            continue
        major = nouns[w]["num"]
        other = "pl" if major == "sg" else "sg"
        q = w + SEP + other
        a = P["assign"].get(q)
        pat, pat2 = assignment(a)
        if pat is None or number[w][other] < 2:
            continue
        nouns[q] = {"pattern": pat, "pattern2": pat2, "num": other, "prefix": nouns[w]["prefix"], "prefix_basis": nouns[w]["prefix_basis"],
                    "count": number[w][other], "n_agree": a[2], "margin": a[1], "both_numbers": False, "number_of": w}
        partner[w], partner[q] = q, w
        pair_side[w], pair_side[q] = major, other
        nouns[w]["number_entry"] = q

    # patterns compete for a class: the pattern whose agreement forms fit a class best owns it; a pattern clearly behind the owner
    # (another pattern of the same number fits that class better) does not get it from agreement
    ag_table = [{cls: agreement_score(f, cls) for cls in PROTO} for f in pforms]
    num_share = [max((pr for x, pr in p.get("num", []) if x == f["num"]), default=0.0) for p, f in zip(P["patterns"], pforms)]
    owner = {}
    size = collections.Counter(a[0] for a in P["assign"].values() if a[1] >= 2.0)
    for cls in PROTO:
        cand = [(t[cls], k) for k, t in enumerate(ag_table) if t[cls] is not None and pforms[k]["num"] == PROTO[cls][2]
                and size[k] >= 4]
        if cand:
            # fix 2026-11-30: among the patterns that fit about as well as the best (within OWNER_NEAR), the one with the most nouns
            # owns the class; a small pattern whose forms happen to fit a shade better no longer takes a class from a large one
            # (Ndebele: a 14-noun z- pattern took class 5 from the 137-noun l- pattern)
            best = max(cand)[0]
            near = [c for c in cand if best - c[0] <= OWNER_NEAR]
            # fix 2026-11-30 (run 5): not a pattern that clearly belongs to another class (its best class fits it more than OWNER_NEAR
            # better): nde, the 447-noun y- pattern (class 9 at 1.0) took class 5 (.70) from the l- pattern (.80) by size
            mine = [c for c in near if c[0] == best or max(v for v in ag_table[c[1]].values() if v is not None) - c[0] <= OWNER_NEAR]
            near = mine or near
            owner[cls] = max(near, key=lambda c: (size[c[1]], c[0])) if OWNER_NEAR > 0 else max(cand)
    if OWNER_MATCH == "1" and owner:
        # fix 2026-11-30 (run 5): a pattern owns at most one class of its number. Each class's eligible patterns are those within
        # OWNER_NEAR of its best fit; one matching per number maximises the summed fit x log(size) (fits under 0.5 not eligible). swh run 5: the y- plural
        # pattern had owned 4 and 10, the w-/wa- plural pattern 2 and 6, so za/z- patterns lost class 10.
        from scipy.optimize import linear_sum_assignment
        for num in ("sg", "pl"):
            cls_n = [c for c in PROTO if PROTO[c][2] == num and c in owner]
            pats = sorted({k for k, t in enumerate(ag_table) if pforms[k]["num"] == num and size[k] >= 4})
            if not cls_n or not pats:
                continue
            W = [[0.0] * len(cls_n) for _ in pats]
            for i, k in enumerate(pats):
                for j, c in enumerate(cls_n):
                    f = ag_table[k][c]
                    best = max(ag_table[q][c] for q in pats if ag_table[q][c] is not None)
                    if f is not None and f >= 0.5 and best - f <= OWNER_NEAR:
                        W[i][j] = f * math.log(1 + size[k])     # a large pattern counts more than a second, small one
            rows, cols = linear_sum_assignment(W, maximize=True)
            for c in cls_n:
                owner.pop(c, None)
            for i, j in zip(rows, cols):
                if W[i][j] > 0:
                    owner[cls_n[j]] = (ag_table[pats[i]][cls_n[j]], pats[i])

    if OWNER_PAIR == "1" and owner:
        # fix 2026-11-30 (after run 5d): a plural pattern's class follows its singular partner pattern. The fit to the comparative
        # shapes cannot tell plural classes apart where their forms are alike (in one edition three plural classes tie), but the pairing
        # can: a singular class has its plural class (the family's pairings). Each plural pattern with 3+ noun pairs scores each plural
        # class it fits (>= .5) by its pairs' prefixes on both sides (the best singular partner class) plus its own fit; classes are then
        # given one to one, best mean score first. A plural class with no such owner keeps its fit-only owner unless that pattern now
        # owns a class by pairing.
        conf = {w: a[0] for w, a in P["assign"].items() if a[1] >= 2.0}
        def pre_fit(pre, cls):                                   # the noun's own prefix against a class's noun prefix (as in scores)
            if pre is None:
                return None
            if augment and pre and pre[0] in VOWELS:
                pre = pre[1:]
            if pre == "":
                return 0.6 if cls in FAM.PREFIXLESS else 0.1
            return fit(pre, PROTO[cls][0])
        opts = []
        for q in sorted(k for k, f in enumerate(pforms) if f["num"] == "pl" and size[k] >= 4):
            prs = [p for p in pairs if conf.get(p["pl"]) == q]
            if len(prs) < 3:
                continue
            score = collections.Counter()
            for c2 in PROTO:
                f2 = ag_table[q][c2]
                if PROTO[c2][2] != "pl" or f2 is None or f2 < 0.5:
                    continue
                for p in prs:                                    # the best singular class for this pair, given c2
                    best = max(((pre_fit(p["a"], c) or 0.0) + (pre_fit(p["b"], c2) or 0.0) for c in PROTO
                                if PROTO[c][2] == "sg" and ((c, c2) in PAIRINGS or (c2, c) in PAIRINGS)), default=None)
                    if best is not None:
                        score[c2] += best + f2
            if os.environ.get("DEBUG_NOUNS"):
                print("DEBUG pair-score", q, size[q], len(prs), {c: round(v / len(prs), 2) for c, v in score.most_common(4)})
            opts += [(v / len(prs), q, c2, len(prs)) for c2, v in score.items()]
        claims, used = {}, set()                                 # one class per pattern and one pattern per class, best mean score first
        for v, q, c2, n in sorted(opts, reverse=True):
            if q not in used and c2 not in claims:
                claims[c2] = (ag_table[q][c2], q, n, size[q])
                used.add(q)
        taken = {q for _, q, _, _ in claims.values()}
        for c2 in [c for c in owner if PROTO[c][2] == "pl"]:
            if c2 not in claims and owner[c2][1] in taken:      # its fit-only owner now owns a class by pairing
                del owner[c2]
        for c2, (fit_, q, _, _) in claims.items():
            owner[c2] = (fit_, q)
        if os.environ.get("DEBUG_NOUNS"):
            print("DEBUG pair-owners", {c2: (q, n) for c2, (_, q, n, _) in claims.items()})

    def other_forms(k, cls):
        # fix 2026-11-30 (run 5): the class's owner writes its of / possessive concord differently from pattern k (both roles differ):
        # k is another class, even where the loose proto fit cannot tell them apart (swh z- fits 2, 8 and 10 alike; a wa- subject
        # near ny- plurals then made them class 2, though class 2's own pattern has wa / w-)
        if OWNER_FORMS != "1" or cls not in owner or owner[cls][1] == k:
            return False
        a, b = pforms[k], pforms[owner[cls][1]]
        roles = [r for r in ("of", "poss") if a.get(r) and b.get(r)]
        return bool(roles) and all(a[r] != b[r] for r in roles)

    def scores(w, partner_cls=None, only=None):
        n = nouns[w]
        out = {}
        for cls, (np_, pp, cnum) in PROTO.items():
            ag = ag_table[n["pattern"]][cls] if n["pattern"] is not None and only != "prefix" else None
            if ag is not None and cls in owner and owner[cls][1] != n["pattern"] and (owner[cls][0] - ag > 0.08 or other_forms(n["pattern"], cls)):
                ag -= 0.3
            if ag is not None and n.get("pattern2") is not None:      # soft: the better of the two competing patterns
                ag2 = ag_table[n["pattern2"]][cls]
                if ag2 is not None and cls in owner and owner[cls][1] != n["pattern2"] and (owner[cls][0] - ag2 > 0.08 or other_forms(n["pattern2"], cls)):
                    ag2 -= 0.3
                ag = max(ag, ag2) if ag2 is not None else ag
            pre, aug = n["prefix"] if n["prefix"] is not None else n.get("prefix_hint"), None
            if augment and pre and pre[0] in VOWELS:             # the vowel before the class prefix is not part of it
                aug, pre = pre[0], pre[1:]
            if only == "agreement":
                pre, aug = None, None
            full = n["prefix"] if n["prefix"] is not None else n.get("prefix_hint")
            pf = None if pre is None else fit_next(pre, w[len(full):], np_) if class_fix("vowel") and pre and w.startswith(full) else fit(pre, np_)
            if aug in aug_vowel:                                 # that vowel copies the class's own vowel (the family's table)
                match = aug_vowel[aug] == (np_[1] or FAM.AUGMENT_BARE)
                pf = (pf if pre != "" else 0.1 if class_fix("vowel") and cls not in FAM.PREFIXLESS else 0.6) * (1.0 if match else 0.4)
            elif pre == "" and pf is not None:             # no prefix letter at all: only classes that can be prefixless
                pf = 0.6 if cls in FAM.PREFIXLESS else 0.1
            if ag is None and pf is None:
                continue
            x = (ag if ag is not None else 0.0) * 1.0 + (pf if pf is not None else 0.0) * (0.8 if ag is not None else 1.0)
            # fix 2026-11-30 (after run 5d): the pattern's number only when the pattern is clearly of one number (PNUM_SHARE); a pattern
            # that holds two classes with the same forms in both numbers (swh 4 and 9: i-, ya, y-) leaves it to the noun's own number
            pnum = pair_side.get(w) or prefix_side.get(n["prefix"]) or (pforms[n["pattern"]]["num"] if n["pattern"] is not None and pforms[n["pattern"]]["num"] and n.get("pattern2") is None and num_share[n["pattern"]] >= PNUM_SHARE else n["num"])
            if cnum != pnum:
                x -= 0.35
            if partner_cls and ((cls, partner_cls) in PAIRINGS or (partner_cls, cls) in PAIRINGS):
                x += 0.3 if ag is not None else 0.5          # agreement outranks the plural partner (a noun may agree in one class and pluralise in another)
            out[cls] = x
        return out

    if os.environ.get("DEBUG_NOUNS"):
        print("DEBUG pforms", {k: (f, size[k]) for k, f in enumerate(pforms)})
        for k, t in enumerate(ag_table):
            print("DEBUG fit", k, pforms[k]["num"], size[k], {c: round(v, 2) for c, v in sorted(t.items(), key=lambda x: -(x[1] or -9))[:5] if v is not None})
    for w in os.environ.get("DEBUG_NOUNS", "").split():
        print("DEBUG", w, nouns[w]["pattern"], pforms[nouns[w]["pattern"]] if nouns[w]["pattern"] is not None else None,
              {c: round(x, 2) for c, x in sorted(scores(w).items(), key=lambda x: -x[1])[:5]}, "owner", {c: (round(o[0], 2), o[1]) for c, o in owner.items()})
    first = {w: max(s.items(), key=lambda x: x[1])[0] for w in nouns if (s := scores(w))}
    first = {w: max(s.items(), key=lambda x: x[1])[0] for w in nouns if (s := scores(w, first.get(partner.get(w))))}
    for w, n in nouns.items():
        s = scores(w, first.get(partner.get(w)))
        if not s:
            n["class"], n["basis"] = None, None
            continue
        order = sorted(s.items(), key=lambda x: -x[1])
        n["class"], n["second"] = order[0][0], order[1][0] if len(order) > 1 else None
        n["candidates"] = [c for c, x in order if order[0][1] - x <= 0.15][:5]
        only_ag, only_pf = scores(w, None, "agreement"), scores(w, None, "prefix")
        n["class_agreement"] = max(only_ag.items(), key=lambda x: x[1])[0] if only_ag else None
        n["class_prefix"] = max(only_pf.items(), key=lambda x: x[1])[0] if only_pf else None
        n["gap"] = round(order[0][1] - order[1][1], 2) if len(order) > 1 else None
        n["basis"] = ("both" if n["pattern"] is not None and n["prefix"] is not None else "agreement" if n["pattern"] is not None
                      else "prefix (guess)" if n["prefix_basis"] == "guess" else "prefix")
        if n["basis"] == "prefix (guess)":                       # a guessed prefix alone gives candidates, not a class
            own = [c for c in n["candidates"] if c not in (16, 17, 18)]          # the place classes hold hardly a noun of their own
            if not (class_fix("fill") and augment and w[0] in VOWELS and len(own) == 1 and only_pf[own[0]] >= FILL_FIT and count[w] >= 3):
                own = [None]                                # (fill: unless initial vowel, consonant and vowel all fit one class only)
            elif n["class"] in (16, 17, 18) or n["second"] in (16, 17, 18):      # the lead over the next class that is no place class (oku-: 15, not 17)
                rest = [x for c, x in order if c not in (16, 17, 18, own[0])]
                n["gap"] = round(s[own[0]] - rest[0], 2) if rest else n["gap"]
            n["class"] = own[0]
        elif n["basis"] == "agreement" and n["gap"] is not None and n["gap"] < 0.1 and os.environ.get("NO_TIE") != "1":
            n["class"], n["basis"] = None, "agreement (tie)"     # two classes fit the agreement forms about equally: candidates only
        n["partner"] = partner.get(w)
    with open(base + ".nouns.json", "w", encoding="utf-8") as f:
        json.dump(nouns, f, ensure_ascii=False, indent=0)
    done = [n for n in nouns.values() if n.get("class")]
    print(len(nouns), "noun forms (seen twice or more);", len(done), "with a class;", dict(collections.Counter(n["basis"] for n in done)), file=log)
    print("pattern -> class of its nouns:", file=log)
    for k, f in enumerate(pforms):
        c = collections.Counter(n["class"] for n in done if n["pattern"] == k)
        if c:
            print(f"  P{k:<2} {P['seeds'][k]!s:26} {f} -> " + "  ".join(f"{cl}: {n}" for cl, n in c.most_common(4)), file=log)
