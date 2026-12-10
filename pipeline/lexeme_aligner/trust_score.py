"""Trust score per linked target word (switch `trust_score`, config/language_switches.json; model config/language-switches/trust.<iso>.json).

A step on a BUILT edition (after every builder switch): for each link of a source word to a target word it computes a score from signals the
edition already carries, and writes the meta channel `trust`: per entry item, in entry order and separated by spaces, one digit per target
position of the item (ascending), the tenth the score falls in (0 = lowest, 9 = highest). A verse whose text cannot be read gets "".
It removes or changes no link. Signals (as registered in trust_score_eng_v1, pipeline/work/trust-score-eng/PLAN.md), per pair (source word =
first 11 characters of the unit id, target word), taken from the entry item of that source word holding the word (the content-carrying unit
first): method, conf, pairs (bin), dom, ntw (target words of the source word, 1 / 2 / 3+), shared (another source word holds the word too),
widened (a grammar word just before a linked verb, per the grammar_words table), cell (source kind x small / other target word), pos (the word
against the source word's other words: alone, inside, edge, one apart, far). Model: logistic regression, one weight per signal value.
English: fitted on eng_BSB against Clear's human alignment (research's verdict 2026-12-09: E1, E2 under its named limit, E3 held); every other
English edition carries it UNTESTED (manifest says so). Rerunning the step recomputes the channel from the current files."""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import sqlite3
from pathlib import Path

from lexeme_aligner import language_switches as lsw

REPO = Path(__file__).resolve().parents[2]
CHANNEL = "trust"
ART = {"hbo:1886a", "grc:3588"}
PREP = {"hbo:" + x for x in "3807a 0871a 4480 0413 5921 5973 5704 0854 8478 1157 0310 6440 5048 3644".split()} | {"grc:" + x for x in "1722 1519 1537 1909 4314 1223 2596 3326 5259 575 3844 5228 4012 4253 1715 3694 891 3360 4862 473 5228 1799 1715 3844".split()}
CONJ = {"hbo:" + x for x in "2050a 2050b 3588 0518 0834 0176 1571 3651 6435 0389".split()} | {"grc:" + x for x in "2532 1161 1063 3754 3767 235 2443 5613 1487 2228 3739 5037 1437 3704 2531 3305 3761 3777 4133".split()}
PRON = {"grc:" + x for x in "846 1473 4771 2249 5210 1438 4572 1683 3778 1565 5101 5100".split()} | {"hbo:" + x for x in "2967a 3509a 3509b 3509c 3641b 3963a 5105a 5204a 1930a 2050c 1886d 0859 1931 0589 0595 0587 1992".split()}


def pbin(v) -> str:
    n = int(v) if str(v).isdigit() else 0
    return "0" if n == 0 else "1" if n == 1 else "2-4" if n < 5 else "5-19" if n < 20 else "20+"


def kinds(spine_db, books) -> dict:
    db = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True); P = collections.defaultdict(list); q = ",".join("?" * len(books))
    for key, lex, cont, kind, st, case, te, mo, stem in db.execute(
            f"select key,lexeme,is_content,part_kind,state,case_,tense,mood,stem from spine_words where book in ({q})", list(books)):
        P[key[:11]].append((lex or "", bool(cont), kind or "", bool(st or case), bool(te or mo or stem)))
    db.close(); K = {}
    for w, ps in P.items():
        src = next((l[:3] for l, *_ in ps if l[:3] in ("hbo", "grc")), "?"); lexes = {l for l, *_ in ps}
        if any(c and v for _, c, _, _, v in ps): k = "verb"
        elif any(c and s for _, c, _, s, _ in ps): k = "noun"
        elif any(c for _, c, *_ in ps): k = "other content"
        elif lexes & ART: k = "article"
        elif lexes & PREP: k = "preposition"
        elif lexes & CONJ: k = "conjunction"
        elif lexes & PRON or any(kd == "suffix" for _, _, kd, *_ in ps): k = "pronoun or suffix"
        else: k = "other function"
        K[w] = f"{src} {k}"
    return K


def verse_pairs(entry: str, units: list, tokens: list, W: list[str], meta: dict, K: dict, featw: dict, allow: dict, stop: set):
    """[(item index, target position, signals)] of one verse, or None when a position lies outside the verse's words."""
    items = entry.split(); n = len(items)
    ch = lambda name, dense: (list(meta[name]) if dense else meta[name].split()) if meta.get(name) else [""] * n
    meth, conf, prs, dom = ch("method", True), ch("conf", True), ch("pairs", False), ch("dom", False)
    carriers = {tk[3] for tk in tokens if tk[2]}; O = collections.defaultdict(set); holder = {}; at = []
    for i, z in enumerate(items):
        o, _, tp = z.partition(":"); o = int(o); w = units[o][0][:11]; ps = lsw.positions(tp); at.append((w, ps))
        for q in ps:
            O[w].add(q); prev = holder.get((w, q))
            if prev is None or (o in carriers and prev[1] not in carriers):
                holder[w, q] = (i, o)
    if any(q >= len(W) for ps in O.values() for q in ps):
        return None
    users = collections.Counter(q for w in O for q in O[w]); sig = {}
    for (w, q), (i, o) in holder.items():
        rest = O[w] - {q}
        if not rest: pos = "alone"
        elif min(rest) < q < max(rest): pos = "inside"
        else:
            d = min(abs(q - r) for r in rest); pos = "edge" if d == 1 else "one apart" if d == 2 else "far"
        wid = "0"; vf = featw.get(w)
        if vf and rest and q < min(rest) and min(rest) - q <= 3:
            ok = set().union(*(allow.get((vf[0], fe, va), set()) for fe, va in vf[1].items())); wid = str(int(W[q] in ok))
        sig[w, q] = dict(method=meth[i] or "?", conf=conf[i] or "?", pairs=pbin(prs[i]) if len(prs) == n else "?",
                         dom=(dom[i] if len(dom) == n and dom[i] else "?"), ntw=str(min(len(O[w]), 3)), shared=str(int(users[q] > 1)),
                         widened=wid, cell=K.get(w, "? ?") + " -> " + ("small" if W[q] in stop else "other"), pos=pos)
    return [(i, q, sig[w, q]) for i, (w, ps) in enumerate(at) for q in ps]


def model(iso: str) -> dict:
    cfg = lsw._config().get("trust_score", {}).get(iso)
    if not cfg:
        raise SystemExit(f"trust_score: not switched on for {iso} (config/language_switches.json)")
    m = json.loads((REPO / cfg["model"]).read_text(encoding="utf-8")); m["fitted_on"] = cfg["fitted_on"]; return m


def score(m: dict, sig: dict) -> float:
    z = m["intercept"] + sum(m["weights"].get(f"{f}={sig[f]}", 0.0) for f in m["signals"])
    return round(1 / (1 + math.exp(-z)), 3)


def apply_edition(root: Path, iso: str, edition: str, usj_dir: Path, spine_db: Path, write: bool = False) -> dict:
    from lexeme_aligner.eval import pos_score as ps
    from lexeme_aligner.manifest_io import update_json
    from lexeme_aligner.usj_source import read_verses, tokenize
    m = model(iso)
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["languages"][iso]["editions"][edition]
    books = sorted(man["books"]); K = kinds(spine_db, books); _, feat = lsw.verb_features(spine_db, books)
    featw = {k[:11]: f for k, f in feat.items()}; allow = lsw._table(iso)
    stop = {l.strip().lower() for l in open(REPO / f"publish/target-stopwords/{iso}.txt", encoding="utf-8") if l.strip() and not l.startswith("#")}
    vm = json.loads((root / "_index" / man["verse_map"]).read_text(encoding="utf-8"))["map"] if man.get("verse_map") else {}
    edir = root / iso[0] / iso / edition; stats = collections.Counter()
    for book, name in man["books"].items():
        bf = ps._book_file(usj_dir, book)
        if not bf.exists():
            raise SystemExit(f"trust_score: no text for {book} in {usj_dir}")
        text = read_verses(bf); index = json.loads((root / man.get("index", "_index") / f"{book}_parts.json").read_text(encoding="utf-8"))
        mp = edir / (name[:-5] + ".meta.json"); array = json.loads((edir / name).read_text(encoding="utf-8")); meta = json.loads(mp.read_text(encoding="utf-8"))
        assert len(array) == len(index), (book, len(array), len(index))
        out = [""] * len(array)
        for n, (ref, v) in enumerate(index.items()):
            if not array[n] or "_" in array[n]:
                continue
            c, _, vv = vm.get(ref, ref).split(" ")[1].partition(":")
            if not vv.isdigit() or (int(c), int(vv)) not in text:
                stats["verses without text"] += 1; continue
            W = [w.lower() for w in tokenize(text[int(c), int(vv)])]
            pr = verse_pairs(array[n], v["units"], v["tokens"], W, {ch: meta[ch][n] for ch in meta if isinstance(meta[ch], list)}, K, featw, allow, stop)
            if pr is None:
                stats["verses not matching their text"] += 1; continue
            digits = [[] for _ in array[n].split()]
            for i, q, sig in pr:
                d = min(9, int(score(m, sig) * 10)); digits[i].append(str(d)); stats[f"tenth {d}"] += 1
            out[n] = " ".join("".join(x) for x in digits); stats["verses"] += 1
        meta[CHANNEL] = out; stats["books"] += 1
        if write:
            tmp = mp.with_name(mp.name + ".tmp"); tmp.write_text(json.dumps(meta, ensure_ascii=False) + "\n", encoding="utf-8"); os.replace(tmp, mp)
    if write:
        note = (m["rule"] + ("" if edition == m["fitted_on"] else f"; carried from {m['fitted_on']}: UNTESTED on this edition"))
        def put(doc):
            doc["languages"][iso]["editions"][edition]["trust_score"] = note
        update_json(root / "manifest.json", put)
    return dict(stats)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, required=True); ap.add_argument("--iso", required=True); ap.add_argument("--edition", required=True)
    ap.add_argument("--usj-dir", type=Path, required=True); ap.add_argument("--write", action="store_true")
    ap.add_argument("--spine-db", type=Path, default=REPO / "pipeline/lexeme-spine-macula-parts-v1.1.db")
    a = ap.parse_args(argv)
    print(json.dumps({"edition": a.edition, "written": a.write, **apply_edition(a.root, a.iso, a.edition, a.usj_dir, a.spine_db, a.write)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
