"""Family object rule for the OPEN cut (make-tanakh-research pool_open_calib_v2, frozen 2026-12-04 as simulated in
pipeline/work/pool/object_sim.py variant C; no tuning after). Off unless $FAMILY_SPLIT_OBJECT_RULE=1. Labels only: no cut moves.
  F1 object forms = the edition's learned subject forms + the family person object forms (n, m, ni, ku, kw, mu, mw)
  F2 a lone a / e / o labelled v.subject before a learned subject form is v.rel; the next place is the subject; (b, 2026-12-04,
     a defect fix agreed with make-tanakh-research) only when that form is not tense-like by the F3 statistic (Swahili a|li, a|ta)
  F3 the place before the root, labelled v.tam, is v.object when its form is in F1 and a subject stands before it, and either a
     place stands between them or the open cut itself mostly does not use the form as a first tense place before another place
  d1 (2026-12-04, frozen with make-tanakh-research; pa NOT added) a ku right after a tense place T is not an object when T is
     followed by ku in half or more of T's uses before another place before the root (n >= 20): a chain (progressive ri|ku)
Relabel a finished open split file:  python -m lexeme_aligner.family_split.bantu.object_rule IN.split.json.gz OUT.split.json.gz"""
import collections, gzip, json, os, sys

NAME = "family_object_rule_2026-12-04d"   # d = b + d1; b: F2 under the F3 guard; C (...-04): F2 unguarded
PERSON = frozenset({"n", "m", "ku", "kw", "mu", "mw", "ni"})


def on():
    return os.environ.get("FAMILY_SPLIT_OBJECT_RULE") == "1"


def apply(words, subject_forms, guard_f2=True, chain_ku=True):
    """words: {word: [[text, label], ...]} (open cut) -> (new words, report). Pure; the input is not changed."""
    sm = set(subject_forms); OBJ = sm | PERSON
    tamfirst, after = collections.Counter(), collections.Counter()
    for ps in words.values():
        labs = [l for _t, l in ps]
        if "v.root" in labs:
            r = labs.index("v.root")
            for k in range(1, r):
                if labs[k - 1] == "v.subject" and labs[k] == "v.tam":
                    (tamfirst if k < r - 1 else after)[ps[k][0]] += 1
    nxt = collections.defaultdict(collections.Counter)                # d1: what follows a tense place before another place
    for ps in words.values():
        labs = [l for _t, l in ps]
        if "v.root" in labs:
            r = labs.index("v.root")
            for k in range(1, r):
                if labs[k - 1] == "v.tam":
                    nxt[ps[k - 1][0]][ps[k][0]] += 1
    chain = {t: sum(n.values()) >= 20 and n["ku"] >= 0.5 * sum(n.values()) for t, n in nxt.items()} if chain_ku else {}
    out, c = {}, collections.Counter()
    for w, ps in words.items():
        labs = [l for _t, l in ps]
        if "v.root" not in labs:
            out[w] = ps; continue
        r = labs.index("v.root"); q = [list(x) for x in ps]
        tl = lambda f: tamfirst[f] > 0.5 * (tamfirst[f] + after[f] + 1)  # noqa: E731  the frozen F3 statistic
        if r >= 2 and q[0][0] in ("a", "e", "o") and q[1][0] in sm and q[0][1] == "v.subject" and not (guard_f2 and tl(q[1][0])):
            q[0][1] = "v.rel"; q[1][1] = "v.subject"; c["F2 pre-initial vowel -> v.rel (types)"] += 1
        k = r - 1; si = next((i for i, x in enumerate(q[:k]) if x[1] in ("v.subject", "v.neg+v.subject")), None)
        if si is not None and k > si and q[k][1] == "v.tam" and q[k][0] in OBJ:
            between = k > si + 1
            tense_like = tl(q[k][0])
            is_chain = q[k][0] == "ku" and q[k - 1][1] == "v.tam" and chain.get(q[k - 1][0], False)
            if is_chain:
                c["d1 ku after a chain tense kept v.tam (types)"] += 1
            if (between or not tense_like) and not is_chain:
                q[k][1] = "v.object"; c["F3 v.tam -> v.object (types)"] += 1
        out[w] = [list(x) for x in q] if q != [list(x) for x in ps] else ps
    return out, {"rule": NAME if (guard_f2 and chain_ku) else NAME[:-1] + ("b" if guard_f2 else ""), "switch": "FAMILY_SPLIT_OBJECT_RULE=1", **c}


def main(argv):
    src, dst = argv
    d = json.load(gzip.open(src, "rt", encoding="utf-8"))
    if isinstance(d["stats"].get("object_rule"), dict):              # "off" = written by a cut made with the switch off
        sys.exit(f"{src}: the object rule is applied already")
    d["words"], rep = apply(d["words"], d["stats"].get("subject_forms", []))
    d["stats"]["object_rule"] = {**rep, "applied_to": "a finished open split (relabelled afterwards)"}
    with gzip.open(dst, "wt", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    print(json.dumps(d["stats"]["object_rule"], ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
