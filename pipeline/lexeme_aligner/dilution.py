"""Dilution: how freely one edition translates, measured against another edition of the same language (bcv-query's measure, taken over
2026-12-07; their design and registered test: internal-docs/tbta-line/formal/dilution/ in bcv-query).

    python -m lexeme_aligner.dilution --iso eng                       every whole-NT edition against every other
    python -m lexeme_aligner.dilution --iso eng --against eng_ylt     every edition against one
    python -m lexeme_aligner.dilution --iso swh --editions swh_bib,swh_ulb --json out.json

Source clauses = the lines of bcv-commons/greek-nt-clause-layout (MACULA Greek). Links = publish/part-alignments, Greek-sourced editions only.
For a pair A, B only the Greek content words linked in BOTH count, so link coverage cannot make the difference; a clause counts when it
has at least two such words. Per clause, averaged over the clauses:
  pieces    into how many separate runs the clause's words fall in the translation (1 = stays together);
  mixing    the share of other clauses' words inside the clause's span;
  literal   1 where the clause is one run with nothing mixed in.
More pieces, more mixing and a lower literal share = the freer edition.

What it is NOT (bcv-query's findings): not a ranking of books or genres (the Septuagint test failed: the source's own nesting decides), not
comparable across languages, and a lower bound (the aligner prefers near links). The yardstick test (free against literal editions, 12 of
12 pairs) was made on English only.

Checked 2026-12-07: on bcv-query's own clause files the 12 registered pairs come out identical. The default here is the release we pin
(v0.5), whose lines differ in a few places: 1 to 4 clauses more per pair, figures within 0.0001.
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PARTS = REPO / "publish/part-alignments"
CLAUSES = REPO / "pipeline/vendor/greek-nt-clause-layout/v0.5/data/clauses.parquet"
WORD = 11                                                                  # a unit id's first 11 digits = the MACULA word id


def clause_of_word(path: Path = CLAUSES) -> dict[str, tuple]:
    """{MACULA word id: (book, chapter, verse, seg)}"""
    import pyarrow.parquet as pq
    rows = pq.read_table(path, columns=["book", "chapter", "verse", "seg", "words"]).to_pylist()
    return {w: (r["book"], r["chapter"], r["verse"], r["seg"]) for r in rows for w in r["words"]}


def _verse(ref: str):
    m = re.match(r"\S+ (\d+):(\d+)", ref)
    return (int(m.group(1)), int(m.group(2))) if m else None


def positions(spec: str) -> set[int]:
    """'3' / '3-5' / '3,7' -> word positions"""
    out = set()
    for one in spec.split(","):
        lo, _, hi = one.partition("-")
        out.update(range(int(lo), int(hi or lo) + 1))
    return out


def links(entry: dict, folder: Path, root: Path, w2c: dict, cache: dict | None = None) -> dict | None:
    """{Greek content word id: {(chapter, verse, word position)}}; None for an edition without the whole NT or not aligned to the Greek."""
    books = sorted({c[0] for c in w2c.values()})
    if entry.get("index", "_index") != "_index" or any(b not in entry["books"] for b in books):
        return None
    cache = {} if cache is None else cache
    vm = json.loads((root / "_index" / entry["verse_map"]).read_text(encoding="utf-8"))["map"] if entry.get("verse_map") else {}
    out: dict[str, set] = {}
    for b in books:
        if b not in cache:
            cache[b] = json.loads((root / "_index" / f"{b}_parts.json").read_text(encoding="utf-8"))
        al = json.loads((folder / entry["books"][b]).read_text(encoding="utf-8"))
        for (ref, v), row in zip(cache[b].items(), al, strict=True):
            at = _verse(vm.get(ref) or ref) if ref not in vm or vm[ref] else None
            if not row or not at:
                continue
            content = {t[0] for t in v["tokens"] if t[2] == 1}
            for tok in row.split():
                u, _, spec = tok.partition(":")
                uid, kind = v["units"][int(u)][:2]
                w = uid[:WORD]
                if spec and spec != "_" and kind == "stem" and w in content and w in w2c:
                    out.setdefault(w, set()).update((*at, p) for p in positions(spec))
    return out


def measure(link: dict, words: list[str], w2c: dict) -> dict[tuple, tuple[int, float, float]]:
    """{clause: (pieces, mixing share, literal 0/1)} over clauses with two or more of `words`"""
    members = collections.defaultdict(list)
    for w in words:
        members[w2c[w]].append(w)
    at: dict = collections.defaultdict(lambda: collections.defaultdict(set))
    pos = {}
    for c, ws in members.items():
        pos[c] = set().union(*(link[w] for w in ws))
        for p in pos[c]:
            at[c[0]][p].add(c)
    runs, order, rank = collections.Counter(), {}, {}
    for b, d in at.items():
        order[b], prev = sorted(d), set()
        rank[b] = {p: i for i, p in enumerate(order[b])}
        for p in order[b]:
            for c in d[p] - prev:
                runs[c] += 1
            prev = d[p]
    res = {}
    for c, ws in members.items():
        if len(ws) < 2:
            continue
        b = c[0]
        span = order[b][rank[b][min(pos[c])]:rank[b][max(pos[c])] + 1]
        mixed = sum(1 for p in span if c not in at[b][p])
        res[c] = (runs[c], mixed / (mixed + len(pos[c])), float(runs[c] == 1 and mixed == 0))
    return res


def pair(a: dict, b: dict, w2c: dict) -> dict:
    """Edition a against edition b on the Greek words linked in both; every figure is [a, b]."""
    words = [w for w in a if w in b]
    ma, mb = measure(a, words, w2c), measure(b, words, w2c)
    n = len(ma)
    out = {"clauses": n, "words": len(words)}
    if not n:
        return out
    for i, name in enumerate(("pieces", "mixing", "literal")):
        out[name] = [round(sum(v[i] for v in m.values()) / n, 4) for m in (ma, mb)]
    books = collections.defaultdict(lambda: [0, 0])
    for c in ma:
        books[c[0]][0] += ma[c][0]
        books[c[0]][1] += mb[c][0]
    out["books_a_higher"] = sum(x > y for x, y in books.values())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso", required=True)
    ap.add_argument("--editions", help="comma-separated; default all Greek-sourced whole-NT editions of the language")
    ap.add_argument("--against", help="compare every edition with this one only")
    ap.add_argument("--parts", type=Path, default=PARTS, help="the part-alignments folder")
    ap.add_argument("--clauses", type=Path, default=CLAUSES)
    ap.add_argument("--json", type=Path, help="also write the figures here")
    a = ap.parse_args(argv)
    eds = json.loads((a.parts / "manifest.json").read_text(encoding="utf-8"))["languages"][a.iso]["editions"]
    want = a.editions.split(",") if a.editions else sorted(e for e in eds if "+llm+" not in e)
    if a.against and a.against not in want:
        want.append(a.against)
    if unknown := [e for e in want if e not in eds]:
        raise SystemExit(f"dilution: no such edition of {a.iso}: {unknown}")
    w2c, cache, got, skipped = clause_of_word(a.clauses), {}, {}, []
    for e in want:
        link = links(eds[e], a.parts / a.iso[0] / a.iso / e, a.parts, w2c, cache)
        if link is None:
            skipped.append(e)
        else:
            got[e] = link
    if a.against and a.against not in got:
        raise SystemExit(f"dilution: {a.against} has no whole Greek-sourced New Testament")
    todo = [(e, a.against) for e in got if e != a.against] if a.against else list(itertools.combinations(got, 2))
    fig = {f"{x} | {y}": pair(got[x], got[y], w2c) for x, y in todo}
    print("A | B\tclauses\tpieces A/B\tmixing A/B\tliteral A/B\tbooks A higher")
    for k, r in sorted(fig.items(), key=lambda kv: -(kv[1]["pieces"][0] - kv[1]["pieces"][1]) if "pieces" in kv[1] else 0):
        if "pieces" in r:
            print(k, r["clauses"], *("{:.3f} / {:.3f}".format(*r[m]) for m in ("pieces", "mixing", "literal")), r["books_a_higher"], sep="\t")
    if skipped:
        print("skipped (not the whole NT, or Hebrew-sourced):", ", ".join(skipped))
    if a.json:
        a.json.write_text(json.dumps({"iso": a.iso, "clauses": str(a.clauses), "pairs": fig, "skipped": skipped}, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
