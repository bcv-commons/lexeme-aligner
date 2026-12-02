"""A split as a split-engine bundle (bcv-segfacts/0.1 word entries with `parts`, the form split_vote writes), so the existing
engine / export / chain can run on it unchanged. Orthography and vocabulary are taken from the edition's current generated
bundle (--base-bundle, default pipeline/generated-splits/<tag>/bundle/seg_facts.json; absent: a bare bundle); only `words` is
replaced. Experimental: reads <work>/out/<tag>.split.json.gz, writes <work>/out/bundles/<tag>/seg_facts.json, wires nothing.

    python -m lexeme_aligner family-split bundle --tag TAG [--close KIND ...]     --close: kinds of part the verdict says to close for this edition
"""
import collections, datetime, json, unicodedata
from pathlib import Path

from . import verdict, words
from .edition import PIPELINE

CORE = ("v.root", "v.stem", "n.stem", "c.stem")
BY = "bantu-research/splitter 2026-12-01 (syllable chain + translation families; noun cut run 6)"


def entries(labelled):
    out = []
    for w, ps in sorted(labelled.items()):
        e = {"id": f"w:{w}", "kind": "word", "form": w, "value": "WORD", "method": "generated", "by": BY}
        if len(ps) > 1:
            ci = next((i for i, (_t, l) in enumerate(ps) if l in CORE), max(range(len(ps)), key=lambda i: len(ps[i][0])))
            e["parts"] = [{"form": (t + "-" if i < ci else ("-" + t if i > ci else t)), "text": t, "slot": l} for i, (t, l) in enumerate(ps)]
        out.append(e)
    return out


def marks_of(tokens):
    """the combining marks of a text's words, most frequent first, as the engine's `ignore_marks` ("U+0301"). The split is keyed
    on plain words; a text written with marks must declare them, or the engine finds none of its marked words (zin_wbt: 39% of
    the tokens carry an acute, and every one of them stayed whole in a chain run before this was declared)."""
    c = collections.Counter(ch for t in tokens for ch in unicodedata.normalize("NFD", t) if unicodedata.combining(ch))
    return [f"U+{ord(ch):04X}" for ch, _n in c.most_common()]


def close_kinds(lab, close):
    """the labelled split with the cuts of the kinds in `close` closed (verdict.without), the labels carried over by position"""
    for k in close:
        closed = verdict.without(lab, k)                       # texts only: carry the labels over by position
        new = {}
        for w, ps in lab.items():
            q, it = [], iter(ps)
            for t in closed[w]:
                acc, labs = "", []
                while acc != t:
                    x, l = next(it); acc += x; labs.append(l)
                q.append((t, next((l for l in labs if l in CORE), labs[-1] if k in verdict.PREFIX_KINDS else labs[0])))
            new[w] = q
        lab = new
    return lab


def main(ed, close=(), base=None, split=None):
    tag, close = ed.tag, list(close)
    lab = close_kinds(verdict.load_split(split or ed.out / f"{tag}.split.json.gz"), close)
    base = Path(base) if base else PIPELINE / "generated-splits" / tag / "bundle" / "seg_facts.json"
    facts = json.load(open(base, encoding="utf-8")) if base.exists() else {"spec": "bcv-segfacts/0.1", "project": tag}
    marks = marks_of(t for v in words.load_dump(ed) for t in v["tgt"]) if ed.raw.exists() else []
    if marks and not (facts.get("orthography") or {}).get("ignore_marks"):
        facts["orthography"] = {"tone": {"written": "none"}, **(facts.get("orthography") or {}), "ignore_marks": marks}
    facts.update({"date": datetime.date.today().isoformat(), "generator": BY, "words": entries(lab)})
    facts["closed_kinds"] = close
    out = ed.out / "bundles" / tag
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "seg_facts.json", "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False)
    cut = [e for e in facts["words"] if "parts" in e]
    assert all("".join(p["text"] for p in e["parts"]) == e["form"] for e in cut)
    return {"tag": tag, "words": len(facts["words"]), "with_parts": len(cut), "closed": close, "bundle": str(out / "seg_facts.json")}
