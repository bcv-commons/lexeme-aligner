"""Reader round 5 (2026-12-05, Zinza v0.4): the specification's n.class rows cut nouns where the learned noun table has no
row for the class. A step on the specified cut, after the learning; on only when the specification has n.class rows.

A word is cut when:
  - it is whole (one part, "whole" or "n.stem"), not in whole_words / function_words, and not a verb of the cut;
  - it starts with a row's prefix, with or without the row's augment, and the row's `where` holds at the stem's first letter;
  - the row's class has no prefixed noun row in the learned table (classes.tsv), and no learned class's row has the same form,
    so the grammar fills a gap, never overrides; a one-consonant prefix (b, m, k, h before a vowel) only after its augment;
  - the evidence gate of the noun repair: the stem has 3+ letters and recurs, i.e. it is also seen after another prefix of
    the rows, or as the stem of a noun the cut divides.
The longest prefix that passes wins. Parts: n.augment, n.class, n.stem. A form that serves two classes is cut; its class
number is not decided here (left to concord). Every cut is listed with its row (traceable; one step to undo)."""
import csv, collections

VOW = set("aeiou")


def rows_of(spec):
    return [r for r in spec.get("names", []) if r.get("kind") == "n.class" and r.get("form")]


def learned_classes(path):
    out = set()
    try:
        for r in csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"):
            if r["role"] == "noun" and r["form"] not in ("(none)", "i-(none)") and any(x for x in r["form"].split("-")[-2:] if x):
                out |= set(r["class"].split("+"))
    except FileNotFoundError:
        pass
    return out


def where_ok(where, stem):
    if where in (None, "", "any"):
        return True
    if where == "before vowel":
        return stem[:1] in VOW
    if where == "before consonant":
        return stem[:1] != "" and stem[:1] not in VOW
    return None


def apply(out, spec, classes_tsv, verbs=(), whole=(), fwords=()):
    rows = rows_of(spec)
    have = learned_classes(classes_tsv)
    # a gap row: its class has no learned prefixed row, and no row of a learned class has its form (mu of 18 = mu of 1: learned)
    shared = {r["form"] for r in rows if str(r["class"]) in have}
    gap = [r for r in rows if str(r["class"]) not in have and r["form"] not in shared]
    if not gap:
        return out, {"rows": len(rows), "gap_rows": 0, "types": 0, "tokens": None, "cuts": []}
    cand = {w for w, ps in out.items() if len(ps) == 1 and ps[0][1] in ("whole", "n.stem") and w not in verbs and w not in whole and w not in fwords}
    # the stems the text shows: what is left after any row's prefix (+ augment), and every noun stem / whole word of the cut
    seen = collections.Counter()
    known = {t for ps in out.values() for t, l in ps if l == "n.stem" and len(ps) > 1}     # a stem the noun cut itself gave
    def splits(w):
        for r in rows:
            for aug in ([r.get("augment")] if r.get("augment") else []) + [""]:
                p = aug + r["form"]
                if w.startswith(p) and len(w) - len(p) >= 3:
                    st = w[len(p):]
                    if where_ok(r.get("where"), st) is not False:
                        yield r, aug, st
    for w in out:
        for r, aug, st in splits(w):
            seen[(st, r["form"])] += 1
    by_stem = collections.defaultdict(set)
    for (st, f) in seen:
        by_stem[st].add(f)
    # a stem that is a verb root of the cut + a final of the specification is a verb: under class 15 (ku-, the infinitive in
    # Zinza, Odom 2016) it is cut and labelled v.inf + v.stem; under any other row the word is left to the verb reader (tu|bone)
    roots = {t for ps in out.values() for t, l in ps if l == "v.root"}
    finals = {r["form"] for r in spec.get("names", []) if r.get("kind") == "v.final"}
    verbal = lambda st: any(st.endswith(f) and st[: len(st) - len(f)] in roots for f in finals)
    cuts = []
    for w in sorted(cand):
        best = None
        for r, aug, st in splits(w):
            if r not in gap or (len(r["form"]) == 1 and not aug):
                continue                                       # a one-consonant prefix (k, h, b, m before a vowel) only after its augment
            if len(by_stem[st] - {r["form"]}) == 0 and st not in known and not (str(r["class"]) == "15" and verbal(st)):
                continue                                       # the gate: the stem recurs elsewhere (an infinitive: its verb root)
            if best is None or len(aug + r["form"]) > len(best[1] + best[0]["form"]):
                best = (r, aug, st)
        if best and verbal(best[2]) and str(best[0]["class"]) != "15":
            best = None
        if best:
            r, aug, st = best
            inf = str(r["class"]) == "15" and verbal(st)
            out[w] = ([[aug, "n.augment"]] if aug else []) + ([[r["form"], "v.inf"], [st, "v.stem"]] if inf else [[r["form"], "n.class"], [st, "n.stem"]])
            two = sorted({str(x["class"]) for x in rows if x["form"] == r["form"] and x.get("augment", "") == r.get("augment", "")})
            cuts.append({"word": w, "augment": aug, "prefix": r["form"], "stem": st, "row_class": r["class"], "where": r.get("where") or "any",
                         "classes_of_the_form": "+".join(two), "as": "infinitive" if inf else "noun", "evidence": ",".join(sorted(by_stem[st] - {r["form"]})) or "stem known"})
    return out, {"rows": len(rows), "gap_rows": len(gap), "gap_classes": sorted({str(r["class"]) for r in gap}, key=lambda x: int(x) if x.isdigit() else 99),
                 "types": len(cuts), "cuts": cuts}
