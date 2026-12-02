"""For the language layer (make-tanakh-research asked 2026-12-01): what the text alone found, per edition.

  <work>/out/inventory/<tag>.forms.tsv       every learned form per kind of part: tokens, word types, different cores it stands with, the
                                      source features it predicts on word types it was not chosen on (held-out lift >= 1.5)
  out/inventory/<tag>.vs_grammar.tsv  set against a grammar file's closed lists (the language layer's own file, given by path, read only):
                                      which of their forms the text found and under which kind; which of ours have no name there
  out/inventory/<tag>.unsettled.tsv   what the text could not settle = the work list of the language layer
Internal: the comparison restates closed lists learned from grammars; never published.

Reads: the word statistics and the noun cut tables (it runs the free split). Writes only under <work>/out/inventory/.

    python -m lexeme_aligner family-split inventory --tag TAG --iso ISO [--grammar FILE]
"""
import collections, csv, hashlib, json

from . import verdict, words as data
from .bantu import split as bsplit

VOW = set("aeiou")
CORE = ("v.root", "v.stem", "n.stem", "c.stem", "whole")
# their closed list -> our kinds (first = where we expect it)
MAP = {"negative": ["v.neg", "v.pre", "v.tam"], "subject": ["v.subject"], "subject_class": ["v.subject"], "subject_negative": ["v.pre", "v.neg", "v.subject"],
       "tam": ["v.tam"], "relative": ["v.tam", "v.post"], "object": ["v.object", "v.tam"], "extension": ["v.ext"], "final": ["v.final"],
       "infinitive": ["v.inf", "v.pre", "v.tam"], "augment": ["n.augment", "v.pre"]}


def half(w):
    return hashlib.md5(w.encode()).digest()[0] & 1


def main(ed, grammar=None):
    tag, inv = ed.tag, ed.out / "inventory"
    W = data.words(ed)
    out, stats, m = bsplit.analyse(ed)
    inv.mkdir(parents=True, exist_ok=True)
    div = {w: ps for w, ps in out.items() if len(ps) > 1}
    feats = {w: (verdict._feats(W[w]), sum(W[w]["pos"].values())) for w in div}
    base = [collections.Counter(), collections.Counter()]; nb = [0, 0]
    for w in div:
        h = half(w); base[h].update(feats[w][0]); nb[h] += feats[w][1]
    F = collections.defaultdict(lambda: {"tokens": 0, "types": 0, "cores": set(), "f": [collections.Counter(), collections.Counter()], "n": [0, 0], "ex": []})
    for w, ps in div.items():
        core = next((t for t, l in ps if l in CORE), "")
        for t, l in ps:
            if l in CORE:
                continue
            r = F[(l, t)]
            r["tokens"] += W[w]["n"]; r["types"] += 1; r["cores"].add(core)
            h = half(w); r["f"][h].update(feats[w][0]); r["n"][h] += feats[w][1]
            if len(r["ex"]) < 3 and W[w]["n"] >= 2:
                r["ex"].append("|".join(x for x, _l in ps))
    rows = []
    for (l, t), r in F.items():
        pred = []
        if r["n"][0] >= 10 and r["n"][1] >= 10:
            for f, n in r["f"][0].items():
                if n >= 5 and base[0][f] and base[1][f]:
                    la = (n / r["n"][0]) / (base[0][f] / nb[0]); lb = (r["f"][1][f] / r["n"][1]) / (base[1][f] / nb[1])
                    if la >= 1.5 and lb >= 1.5:
                        pred.append((min(la, lb), f))
        pred.sort(reverse=True)
        rows.append({"kind": l, "form": t, "tokens": r["tokens"], "word_types": r["types"], "cores": len(r["cores"]),
                     "predicts": "; ".join(f"{f} x{v:.1f}" for v, f in pred[:4]), "examples": " ".join(r["ex"])})
    rows.sort(key=lambda r: (r["kind"], -r["tokens"]))
    with open(inv / f"{tag}.forms.tsv", "w", newline="", encoding="utf-8") as f:
        w_ = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t"); w_.writeheader(); w_.writerows(rows)
    bykind = collections.defaultdict(dict)
    for r in rows:
        bykind[r["form"]][r["kind"]] = r
    summary = {"tag": tag, "forms": len(rows), "by_kind": {k: sum(1 for r in rows if r["kind"] == k) for k in sorted({r["kind"] for r in rows})}}
    # --- against the grammar file
    if grammar:
        g = json.load(open(grammar, encoding="utf-8")); closed = g.get("closed", {})
        named = set(); cmp = []
        for key, kinds in MAP.items():
            v = closed.get(key)
            if v is None:
                continue
            items = []
            if isinstance(v, list):
                items = [(x, "") for x in v]
            elif key == "extension":
                items = [(x, name) for name, xs in v.items() for x in xs]
            elif key in ("subject", "subject_negative"):
                items = [(x, name) for name, x in v.items()]
            else:
                items = [(x, val if isinstance(val, str) else "") for x, val in v.items() if isinstance(x, str)]
            for form, value in items:
                form = data.plain(form.strip("- "))
                if not form.isalpha():
                    cmp.append({"list": key, "form": form, "value": value, "found_as": "", "tokens": "", "elsewhere": "", "note": "not a single form"}); continue
                mine = bykind.get(form, {})
                hit = next((k for k in kinds if k in mine), None)
                if hit:
                    named.add((hit, form))
                cmp.append({"list": key, "form": form, "value": value, "found_as": hit or "", "tokens": mine[hit]["tokens"] if hit else 0,
                            "elsewhere": " ".join(f"{k}:{r['tokens']}" for k, r in sorted(mine.items(), key=lambda x: -x[1]["tokens"]) if k != hit),
                            "note": (mine[hit]["predicts"] if hit else ("found only under another kind" if mine else "not found in the text's cut"))})
        nameless = [r for r in rows if (r["kind"], r["form"]) not in named and r["tokens"] >= 50 and not r["kind"].startswith(("n.stem", "c.stem"))]
        for r in sorted(nameless, key=lambda r: -r["tokens"]):
            cmp.append({"list": "(ours, no name in the grammar file)", "form": r["form"], "value": "", "found_as": r["kind"], "tokens": r["tokens"],
                        "elsewhere": "", "note": r["predicts"] + " | " + r["examples"]})
        with open(inv / f"{tag}.vs_grammar.tsv", "w", newline="", encoding="utf-8") as f:
            w_ = csv.DictWriter(f, fieldnames=list(cmp[0]), delimiter="\t"); w_.writeheader(); w_.writerows(cmp)
        theirs = [c for c in cmp if not c["list"].startswith("(") and c["note"] != "not a single form"]
        summary["grammar"] = {"their_forms": len(theirs), "found_under_expected_kind": sum(1 for c in theirs if c["found_as"]),
                              "found_only_elsewhere": sum(1 for c in theirs if not c["found_as"] and c["elsewhere"]),
                              "not_found": sum(1 for c in theirs if not c["found_as"] and not c["elsewhere"]),
                              "by_list": {k: f"{sum(1 for c in theirs if c['list'] == k and c['found_as'])}/{sum(1 for c in theirs if c['list'] == k)}" for k in MAP if k in closed},
                              "ours_without_name_ge50_tokens": len(nameless)}
    # --- unsettled
    U = []
    maj = lambda e: max(e["pos"], key=e["pos"].get) if e["pos"] else None
    conc = m.sm | m.glides
    for w, ps in out.items():
        e = W[w]
        if not w.isalpha() or len(w) < 3:
            continue
        if len(ps) == 1:
            pp = [p for p in m.parses(w) if p[0] and m.root.get(m.cut_stem(p[1])[0], 0) >= 3]
            mono = [p for p in pp if not (set(m.cut_stem(p[1])[0]) & VOW)]
            if mono and e["pos"].get("verb", 0) >= 5:
                p = max(mono, key=m.score)
                U.append(("one-consonant root without family backing (copula / auxiliary?)", w, e["n"], w, "|".join(bsplit.verbs2.parts(p, m)), f"verb links {e['pos'].get('verb', 0)}"))
            elif maj(e) == "verb" and e["n"] >= 5:
                U.append(("verb by its links, no cut found", w, e["n"], w, "", ""))
            elif maj(e) == "noun" and e["n"] >= 20:
                U.append(("noun by its links, no noun-cut row (no prefix, or unseen pairing)", w, e["n"], w, "", ""))
            continue
        if ps[0][1].startswith("v."):
            us = [t for t, l in ps if l not in ("v.root", "v.stem", "v.ext", "v.final", "v.post")]
            root = next((t for t, l in ps if l in ("v.root", "v.stem")), "")
            # a concord form fused at the stem start
            for u in sorted(conc, key=len, reverse=True):
                if root.startswith(u) and len(root) - len(u) >= 2 and m.root.get(root[len(u):], 0) >= 5 and m.root.get(root, 0) <= m.root.get(root[len(u):], 0):
                    U.append(("object or reflexive fused with the stem?", w, e["n"], "|".join(t for t, _l in ps), f"...{u}|{root[len(u):]}...",
                              f"root {root} x{m.root.get(root, 0)} against {root[len(u):]} x{m.root.get(root[len(u):], 0)}"))
                    break
            if us and us[0] in m.glides and us[0] not in m.sm:
                U.append(("subject form before a vowel: where is the cut (b|aa or ba|a)?", w, e["n"], "|".join(t for t, _l in ps), "", ""))
            if len(us) == 2 and ps[1][1] in ("v.tam", "v.object") and us[1] in conc and m.medial[us[1]] > 0:
                U.append(("second place: tense or object?", w, e["n"], "|".join(f"{t}" for t, _l in ps), ps[1][1], f"form {us[1]}: medial {m.medial[us[1]]}, before stem {m.prestem[us[1]]}"))
    for r in rows:
        if r["tokens"] >= 100 and not r["predicts"] and r["kind"] in ("v.pre", "v.tam", "v.post", "v.neg"):
            U.append(("frequent form, no source feature found: what is it?", r["form"], r["tokens"], r["examples"], r["kind"], f"{r['cores']} cores"))
    U.sort(key=lambda u: (u[0], -u[2]))
    with open(inv / f"{tag}.unsettled.tsv", "w", newline="", encoding="utf-8") as f:
        w_ = csv.writer(f, delimiter="\t"); w_.writerow(["question", "word_or_form", "tokens", "our_cut", "alternative", "note"]); w_.writerows(U)
    cnt = collections.Counter(); tk = collections.Counter()
    for u in U:
        cnt[u[0]] += 1; tk[u[0]] += u[2]
    summary["unsettled"] = {k: {"items": cnt[k], "tokens": tk[k]} for k in cnt}
    with open(inv / f"{tag}.summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    return summary
