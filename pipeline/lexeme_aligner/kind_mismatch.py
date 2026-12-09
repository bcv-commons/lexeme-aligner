"""Kind mismatch: a per-language switch for Hebrew-sourced editions that link target word PARTS with a labelled cut (Bantu).

A Hebrew finite verb should be linked to a target word the cut reads as a finite verb, a Hebrew noun to a noun. Where the kinds differ
(finite verb -> noun, finite verb -> whole uncut word, noun -> finite verb) the link is

* REMOVED when fewer than three of the edition's three runs made it (`runs` channel), and
* MARKED in the meta channel `kind` (items = the entry's source order) when all three runs made it.

Evidence (research's verdicts, 2026-12-09): bantu_kind_check_v1, Swahili and Ganda, D5 held (such links with fewer than three runs are
wrong .82-.88; with three runs .39-.62: a mark only). nde_kind_transfer_v1: the drop does NOT carry to Ndebele, so the switch is per
LANGUAGE, never per family: `config/language_switches.json` `kind_mismatch.<iso>` = {"value": "drop+mark" | "mark", "editions": [...]}.

The `runs` channel exists only after the three-run merge, so this is a step on a BUILT edition (dry unless `--write`):

    python -m lexeme_aligner.kind_mismatch --root publish/part-alignments --iso swh --edition swh-hm_ulb --usj-dir <usj> [--write]

It refuses an edition that already carries the manifest key `kind_mismatch`, an edition the config does not name, and a meta channel it
does not know (so no channel can fall out of step with the links)."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path

from lexeme_aligner import language_switches as lsw

REPO = Path(__file__).resolve().parents[2]
RULE = ("kind-mismatch/1 (a Hebrew finite verb linked to a target noun or uncut word, or a Hebrew noun linked to a target finite verb: "
        "removed when fewer than three runs made the link, else listed in the meta channel `kind`)")
CHANNEL = "kind"
FINITE = frozenset(("qatal", "wayyiqtol", "yiqtol", "weqatal", "jussive", "cohortative"))
MISMATCH = frozenset((("finite verb", "noun"), ("finite verb", "whole word"), ("noun", "finite verb")))
DENSE = ("method", "conf", "runs")                    # one character per entry
DENSE_SPACED = ("rend", "pairs", "lexn", "dom")       # one value per entry, space-separated
SPARSE = ("contested", "bonus", "rule", "parts", "fn", "low", CHANNEL)   # items "srcOrd[:...]"


def target_kind(cut: list) -> str:
    """The kind of a target word from its cut ([[text, label], ...]); the first rule that fits."""
    labs = [l for _, l in cut]
    if any(l.startswith("v.subject") for l in labs) or "v.tam" in labs:
        return "finite verb"
    if "v.inf" in labs:
        return "infinitive"
    if "v.root" in labs:
        return "verb without subject or tense"
    if "n.stem" in labs or "n.class" in labs:
        return "noun"
    if labs == ["whole"]:
        return "whole word"
    return "other" if labs else "not in the cut"


def hebrew_kind(cls: str | None, form: str | None) -> str | None:
    if cls == "noun":
        return "noun"
    return "finite verb" if cls == "verb" and form in FINITE else None


def _word(tp: str) -> list[int]:
    """Target WORD positions of an entry's target ("3", "3.1", "3-5", "3,7"): parts fold to their word."""
    out = []
    for y in tp.split(","):
        a, _, b = y.partition("-")
        a = a.split(".")[0]; b = b.split(".")[0]
        if a.isdigit():
            out += list(range(int(a), int(b) + 1)) if b.isdigit() else [int(a)]
    return out


def decide(entry: str, runs: str, tokens: list, words: list[str], cut: dict, heb: dict) -> tuple[set[int], set[int]]:
    """(entry numbers to remove, entry numbers to mark) for one verse.

    `entry`: "srcOrd:target ..."; `runs`: one character per entry; `tokens`: the verse's index tokens ([key, lexeme, content, carrier
    srcOrd]); `words`: the verse's target words, lower case; `cut`: word -> [[text, label], ...]; `heb`: Hebrew word id -> (class, form).
    An entry is judged when its carrier has exactly one content token with a single key and every target word of the entry is of a
    mismatched kind."""
    items = entry.split()
    if not items or len(runs) != len(items):
        return set(), set()
    content: dict[int, list] = {}
    for tk in tokens:
        if tk[2]:
            content.setdefault(tk[3], []).append(tk)
    drop, mark = set(), set()
    for n, z in enumerate(items):
        o, _, tp = z.partition(":")
        tks = content.get(int(o), [])
        if tp == "_" or len(tks) != 1 or "+" in str(tks[0][0]):
            continue
        hk = hebrew_kind(*heb.get(str(tks[0][0]).split(":", 1)[-1][:-1], (None, None)))
        pos = _word(tp)
        if not hk or not pos or any(q >= len(words) for q in pos):
            continue
        if all((hk, target_kind(cut.get(words[q]) or [])) in MISMATCH for q in pos):
            (mark if runs[n] == "3" else drop).add(n)
    return drop, mark


def remove(entry: str, meta: dict, drop: set[int]) -> tuple[str, dict]:
    """The entry without the entries numbered `drop`, and the verse's meta values in step with it."""
    items = entry.split(); keep = [n for n in range(len(items)) if n not in drop]; gone = {int(items[n].partition(":")[0]) for n in drop}
    out = {}
    for c, v in meta.items():
        if c in DENSE:
            assert not v or len(v) == len(items), (c, len(v), len(items))
            out[c] = "".join(v[n] for n in keep) if v else v
        elif c in DENSE_SPACED:
            vs = v.split()
            assert not vs or len(vs) == len(items), (c, len(vs), len(items))
            out[c] = " ".join(vs[n] for n in keep) if vs else v
        elif c in SPARSE:
            out[c] = " ".join(z for z in v.split() if int(z.partition(":")[0]) not in gone)
        else:
            raise SystemExit(f"kind_mismatch: unknown meta channel {c!r}: refused")
    return " ".join(items[n] for n in keep), out


def enabled(iso: str, edition: str) -> str | None:
    """"drop+mark" / "mark" when the config switches the edition on, else None."""
    if os.environ.get("ALIGNER_KIND_MISMATCH", "") == "0":
        return None
    e = lsw._config().get("kind_mismatch", {}).get(iso, {})
    return e.get("value") if edition in e.get("editions", []) else None


def apply_edition(root: Path, iso: str, edition: str, usj_dir: Path, write: bool = False) -> dict:
    import pyarrow.parquet as pq
    from lexeme_aligner.eval import pos_score as ps
    from lexeme_aligner.manifest_io import update_json
    from lexeme_aligner.usj_source import read_verses, tokenize
    mode = enabled(iso, edition)
    if not mode:
        raise SystemExit(f"kind_mismatch: not switched on for {iso} {edition} (config/language_switches.json)")
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["languages"][iso]["editions"][edition]
    if "kind_mismatch" in man:
        raise SystemExit(f"kind_mismatch: {edition} already carries the rule: refused")
    src = man["nt_source"]; wp = REPO / "pipeline/vendor" / src["dataset"].split("/")[-1] / src["tag"] / src["edition"] / "words.parquet"
    if hashlib.sha256(wp.read_bytes()).hexdigest() != src["words"]:
        raise SystemExit(f"kind_mismatch: {wp} is not the words table the edition was built from")
    heb = {r["id"].split(":", 1)[-1]: (r["class"], r["form"]) for r in pq.read_table(wp, columns=["id", "class", "form"]).to_pylist()}
    tag = man["tag"]; cut = json.load(gzip.open(REPO / f"pipeline/generated-splits/{tag}/{tag}.split.json.gz"))["words"]
    vm = json.loads((root / "_index" / man["verse_map"]).read_text(encoding="utf-8"))["map"] if man.get("verse_map") else {}
    edir = root / iso[0] / iso / edition; stats = {"mode": mode, "entries": 0, "removed": 0, "marked": 0, "books": 0}
    for book, name in man["books"].items():
        bf = ps._book_file(usj_dir, book)
        if not bf.exists():
            raise SystemExit(f"kind_mismatch: no text for {book} in {usj_dir}")
        text = read_verses(bf); index = json.loads((root / man["index"] / f"{book}_parts.json").read_text(encoding="utf-8"))
        mp = edir / (name[:-5] + ".meta.json"); array = json.loads((edir / name).read_text(encoding="utf-8")); meta = json.loads(mp.read_text(encoding="utf-8"))
        assert len(array) == len(index) and "runs" in meta, (book, len(array), len(index))
        kind = [""] * len(array); changed = False
        for n, (ref, v) in enumerate(index.items()):
            if not array[n]:
                continue
            stats["entries"] += len(array[n].split())
            c, _, vv = vm.get(ref, ref).split(" ")[1].partition(":")
            if not vv.isdigit() or (int(c), int(vv)) not in text:
                continue
            words = [w.lower() for w in tokenize(text[int(c), int(vv)])]
            drop, mark = decide(array[n], meta["runs"][n], v["tokens"], words, cut, heb)
            if mode != "drop+mark":
                mark |= drop; drop = set()
            items = array[n].split()
            marked = sorted(int(items[k].partition(":")[0]) for k in mark)
            if drop:
                array[n], vals = remove(array[n], {ch: meta[ch][n] for ch in meta}, drop)
                for ch, val in vals.items():
                    meta[ch][n] = val
            if marked:
                kind[n] = " ".join(map(str, marked))
            stats["removed"] += len(drop); stats["marked"] += len(marked); changed = changed or bool(drop or marked)
        if any(kind):
            meta[CHANNEL] = kind
        stats["books"] += 1
        if write and changed:
            for p, doc in ((edir / name, array), (mp, meta)):
                tmp = p.with_name(p.name + ".tmp"); tmp.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8"); os.replace(tmp, p)
    if write:
        def put(doc):
            doc["languages"][iso]["editions"][edition]["kind_mismatch"] = RULE + ("" if mode == "drop+mark" else "; mark only")
        update_json(root / "manifest.json", put)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, required=True); ap.add_argument("--iso", required=True); ap.add_argument("--edition", required=True)
    ap.add_argument("--usj-dir", type=Path, required=True); ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps({"edition": a.edition, "written": a.write, **apply_edition(a.root, a.iso, a.edition, a.usj_dir, a.write)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
