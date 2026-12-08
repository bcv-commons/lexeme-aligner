"""Step A: singular / plural noun pairs from the source's number, and the prefix pairs that alternate.

    main(base)   reads <base>.pkl.gz (prep's text), <base>.lang.json  -> <base>.pairs.json (and <base>.lang.json when prep left none)
"""
import collections
import gzip
import json
import os
import pickle
import re
import sys
import unicodedata


class _Null:
    """a log that keeps nothing (the stages run on the halves of a text)"""
    def write(self, s):
        return len(s)

    def flush(self):
        pass


NULL = _Null()


def class_fix(which):
    """FAMILY_SPLIT_CLASS_FIX=1, or some of glide,pair,lone,cap,vowel,fill,weak (off unless asked for; 2026-12-07): seven faults in how a noun gets its class.
      glide   -y before a vowel comes from a class vowel i only, -w from u only (number.fit: vy- is 8, not 2)
      pair    m|wanafunzi ~ |wanafunzi -> mw|anafunzi ~ w|anafunzi (own_glide)
      lone    a prefix pair under 3 nouns show whose 'plural' is mostly singular in the source is no pair (mchafu ~ uchafu)
      cap     12 observations per noun and role, shared out in proportion, not 12 per form (patterns.cluster: kabila la 110, ya 26)
      vowel   the vowel after a prefix that a pair left without it (number.fit_next: eb|igambo is 8, not 14)
      fill    a guessed prefix gives a class where initial vowel, consonant and vowel all fit one class only (not part of `1`)
      weak    a rare prefix pair on thin ground is no pair (weak_pair: obuso 'face' ~ méeso 'eyes'; not part of `1`)"""
    on = os.environ.get("FAMILY_SPLIT_CLASS_FIX", "")
    return (on == "1" and which not in ("fill", "weak")) or which in on.split(",")


def load(path):
    with gzip.open(path, "rb") as f:
        return pickle.load(f)


def save(obj, path):
    with gzip.open(path, "wb") as f:
        pickle.dump(obj, f)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

NUM = {"singular": "sg", "plural": "pl", "dual": "pl"}
NOT_NOUNS = {"hbo:3605", "hbo:3606"}          # the source's "all": a quantifier, although the word-class list calls it a noun


def noun_tokens(V):
    """Per source noun occurrence: (lexeme, number, verse index, source idx, chosen target token idx)."""
    assoc, freq = collections.Counter(), collections.Counter()
    for v in V:
        for t in v["tgt"]:
            freq[t.lower()] += 1
        for s in v["src"]:
            if s["pos"] == "noun" and s["content"] and s["lex"] not in NOT_NOUNS:
                for i in v["links"].get(s["i"], ()):
                    assoc[s["lex"], v["tgt"][i].lower()] += 1
    out = []
    for vi, v in enumerate(V):
        for s in v["src"]:
            if s["pos"] != "noun" or not s["content"] or s["num"] not in NUM or s["lex"] in NOT_NOUNS:
                continue
            ls = v["links"].get(s["i"], ())
            if not ls:
                continue
            best = max(ls, key=lambda i: assoc[s["lex"], v["tgt"][i].lower()] ** 2 / freq[v["tgt"][i].lower()])
            out.append((s["lex"], NUM[s["num"]], vi, s["i"], best))
    return out, freq


def common_suffix(a, b):
    n = 0
    while n < min(len(a), len(b)) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


# a class prefix is at most an augment vowel + one syllable + a nasal (u-mu-, i-zin-, a-ba-, bu-); indod|ana ~ bantw|ana is no prefix pair
PREFIX_SHAPE = re.compile(r"[aeiou]?[^aeiou]{0,3}[aeiou]{0,2}[mn]?")


def shape_ok(pre):
    return bool(PREFIX_SHAPE.fullmatch("".join(c for c in unicodedata.normalize("NFD", pre) if not unicodedata.combining(c))))


def lexeme_pairs(V, toks, min_n=3, max_pre=3, banned=frozenset()):
    by = collections.defaultdict(lambda: {"sg": collections.Counter(), "pl": collections.Counter()})
    for lex, num, vi, si, ti in toks:
        by[lex][num][V[vi]["tgt"][ti].lower()] += 1
    pairs = []
    for lex, d in by.items():
        ns, np_ = sum(d["sg"].values()), sum(d["pl"].values())
        if ns < min_n or np_ < min_n:
            continue
        best = None
        for s, cs in d["sg"].most_common(4):
            for p, cp in d["pl"].most_common(4):
                if s == p or cs < 2 or cp < 2 or (s, p) in banned:
                    continue
                if cs / ns <= d["pl"][s] / np_ or cp / np_ <= d["sg"][p] / ns:      # each form typical of its own number
                    continue
                k = common_suffix(s, p)
                if k < 2 or len(s) - k > max_pre or len(p) - k > max_pre:
                    continue
                score = (cs / ns) * (cp / np_)
                if not best or score > best[0]:
                    best = (score, s, p, k, cs, cp)
        if best:
            pairs.append({"lex": lex, "sg": best[1], "pl": best[2], "k": best[3], "n_sg": best[4], "n_pl": best[5], "score": round(best[0], 3)})
    return pairs, by


def regularise(pairs, share=0.85, min_members=4):
    """Prefix pair by the longest common ending; then move the cut right while (nearly) all members share the next letter."""
    for p in pairs:
        p["a"], p["b"], p["stem"] = p["sg"][:len(p["sg"]) - p["k"]], p["pl"][:len(p["pl"]) - p["k"]], p["sg"][len(p["sg"]) - p["k"]:]
    changed = True
    while changed:
        changed = False
        groups = collections.defaultdict(list)
        for p in pairs:
            groups[p["a"], p["b"]].append(p)
        for (a, b), ms in groups.items():
            if len(ms) < min_members:
                continue
            first = collections.Counter(m["stem"][:1] for m in ms)
            c, n = first.most_common(1)[0]
            if c and n / len(ms) >= share and all(len(m["stem"]) > 2 for m in ms if m["stem"][:1] == c):
                for m in ms:
                    if m["stem"][:1] == c:
                        m["a"], m["b"], m["stem"] = m["a"] + c, m["b"] + c, m["stem"][1:]
                changed = True
    return pairs


def weak_pair(p, forms):
    """For a prefix pair under 3 nouns show: two words of one source word that only end alike. Either the 'plural' stands for the singular
    ten times as often as the 'singular' does (olugulu 4, igulu 143), or they share two letters or fewer (tone marks aside) and the pair is rare among the word's forms."""
    if forms["sg"][p["pl"]] >= 10 * forms["sg"][p["sg"]]:
        return True
    a, b = ("".join(c for c in unicodedata.normalize("NFD", x) if not unicodedata.combining(c)) for x in (p["sg"], p["pl"]))
    k = common_suffix(a, b)
    return k <= 2 and k < min(len(a), len(b)) and p["score"] < 0.2


def own_glide(p):
    """a consonant prefix on one side, none on the other, and the shared part begins with a glide + vowel: the glide is the prefix's"""
    one = p["a"] or p["b"]
    if bool(p["a"]) != bool(p["b"]) and one[-1] not in VOWELS and one[-1] not in "wy" and p["stem"][:1] in ("w", "y") and p["stem"][1:2] in VOWELS \
            and p["stem"][1:2] and len(p["stem"]) > 3:
        g = p["stem"][0]
        p["a"], p["b"], p["stem"] = p["a"] + g, p["b"] + g, p["stem"][1:]


VOWELS = set("aeiouáéíóúàèìòùâêîôûãẽĩõũɛɔəɪʊ")


def find_pairs(V, toks, vowel_first=None):
    """Pairs with prefixes up to 5 letters; kept that way only when the language's prefixes start with a vowel (an augment before the
    class prefix: u-mu-, a-ba-), else redone with the short limit that keeps chance pairs out."""
    out = None
    number = collections.defaultdict(collections.Counter)
    for _lex, num, vi, _si, ti in toks if class_fix("lone") else ():
        number[V[vi]["tgt"][ti].lower()][num] += 1
    for max_pre in ((5, 3) if vowel_first is None else (5,) if vowel_first else (3,)):
        banned = set()
        while True:
            pairs, by = lexeme_pairs(V, toks, max_pre=max_pre, banned=banned)
            seen, uniq = set(), []
            for p in sorted(pairs, key=lambda p: -p["score"]):      # one row per written pair (several source words may share it)
                if (p["sg"], p["pl"]) not in seen:
                    seen.add((p["sg"], p["pl"]))
                    uniq.append(p)
            pairs = regularise(uniq)
            if class_fix("pair"):
                for p in pairs:
                    own_glide(p)
            types = collections.Counter((p["a"], p["b"]) for p in pairs)
            # FAMILY_SPLIT_PAIR_SHAPE=1 (off unless asked for): two words of one meaning that only end alike are no number pair; the
            # source word's next best pair is tried. A prefix pair that 3+ nouns show stands whatever its shape.
            bad = {(p["sg"], p["pl"]) for p in pairs if types[p["a"], p["b"]] < 3 and not (shape_ok(p["a"]) and shape_ok(p["b"]))} \
                if os.environ.get("FAMILY_SPLIT_PAIR_SHAPE") == "1" else set()
            if class_fix("lone"):
                bad |= {(p["sg"], p["pl"]) for p in pairs if types[p["a"], p["b"]] < 3
                        and number[p["pl"]]["sg"] >= 0.7 * sum(number[p["pl"]].values())}
            if class_fix("weak"):
                bad |= {(p["sg"], p["pl"]) for p in pairs if types[p["a"], p["b"]] < 3 and weak_pair(p, by[p["lex"]])}
            if not bad:
                break
            banned |= bad
        solid = [p for p in pairs if types[p["a"], p["b"]] >= 3]
        vowel = sum(1 for p in solid if p["a"][:1] in VOWELS and p["b"][:1] in VOWELS) / max(len(solid), 1)
        out = (pairs, by, vowel >= 0.5 if vowel_first is None else vowel_first)
        if vowel >= 0.5:
            break
    return out


def main(base, log=None):
    log = log or sys.stdout
    V = load(base + ".pkl.gz")
    toks, freq = noun_tokens(V)
    lang_path = base + ".lang.json"
    known = read_json(lang_path) if os.path.exists(lang_path) else {}
    pairs, by, augment = find_pairs(V, toks, known.get("augment") if known.get("by") == "prep" else None)
    types = collections.Counter((p["a"], p["b"]) for p in pairs)
    print(len(toks), "noun tokens;", len(by), "noun lexemes;", len(pairs), "with a singular / plural pair; augment language:", augment, file=log)
    for (a, b), n in types.most_common(30):
        ex = [f"{p['sg']}/{p['pl']}" for p in pairs if (p["a"], p["b"]) == (a, b)][:5]
        print(f"  {a or '-':4} / {b or '-':4} {n:4}  {', '.join(ex)}", file=log)
    print("  other pair types:", sum(1 for n in types.values() if n < 3), "with fewer than 3 nouns", file=log)
    with open(base + ".pairs.json", "w", encoding="utf-8") as f:
        json.dump(pairs, f, ensure_ascii=False, indent=0)
    if known.get("by") != "prep":
        with open(lang_path, "w", encoding="utf-8") as f:
            json.dump({"augment": augment}, f)
