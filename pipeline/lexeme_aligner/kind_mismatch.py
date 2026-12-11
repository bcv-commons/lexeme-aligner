"""Kind mismatch: a per-language switch for editions that link target word PARTS with a labelled cut (Bantu).

A source finite verb should be linked to a target word the cut reads as a finite verb, a source noun to a noun. Where the kinds differ
(finite verb -> noun, finite verb -> whole uncut word, noun -> finite verb) the link is

* REMOVED when fewer than three of the edition's three runs made it (`runs` channel), and written to the meta channel `removed`
  (items "srcOrd:target:kind", with ":c" where the rule is carried, i.e. not measured on this edition), and
* MARKED in the meta channel `kind` (items = the entry's source order) when all three runs made it.

Evidence (research's verdicts, 2026-12-09): bantu_kind_check_v1, Swahili and Ganda, D5 held (such links with fewer than three runs are
wrong .82-.88; with three runs .39-.62: a mark only), measured on the Hebrew-sourced NT editions. nde_kind_transfer_v1: the drop does NOT
carry to Ndebele, so the switch is per LANGUAGE, never per family.

OWNER 2026-12-11: a repair adopted for a language runs in EVERY edition and source route of that language, marked as carried where it
was not measured; a rule that removes links keeps each removed link in `removed`. So `config/language_switches.json`
`kind_mismatch.<iso>` = {"value": "drop+mark" | "mark", "measured_on": [...]} holds for every edition of <iso> that has a labelled
cut (manifest `parts`). The rule's condition is carried WHOLE (agreed with research): an edition built with ONE run cannot tell
"fewer than three runs", so there every mismatch is a mark and nothing is removed; it removes once the edition is built in three runs.
Source kinds: a Hebrew-sourced NT from its words table (class, form); the Hebrew Bible from
config/language-switches/hbo_kinds.tsv.gz (MACULA Hebrew class and verb form per part, CC BY 4.0, via geza part-context 0.4
590fb4aadff2); the Greek NT from the parts spine's ending codes (N-... = noun; V-... indicative, subjunctive, optative = finite).

The `runs` channel exists only after the three-run merge, so this is a step on a BUILT edition, run by
`lexeme_aligner.language_steps` after every build (dry unless `--write`):

    python -m lexeme_aligner.kind_mismatch --root publish/part-alignments --iso swh --edition swh-hm_ulb --usj-dir <usj> [--write]

It refuses an edition that already carries the manifest key `kind_mismatch`, a language the config does not name, and a meta channel
it does not know (so no channel can fall out of step with the links)."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path

from lexeme_aligner import language_switches as lsw

REPO = Path(__file__).resolve().parents[2]
RULE = ("kind-mismatch/1 (a source finite verb linked to a target noun or uncut word, or a source noun linked to a target finite verb: "
        "removed when fewer than three runs made the link and kept in the meta channel `removed`, else listed in the meta channel `kind`)")
HBO_KINDS = REPO / "config" / "language-switches" / "hbo_kinds.tsv.gz"
REMOVED = "removed"                                   # meta channel: items "srcOrd:target:<rule>[:c]" of links a rule removed
PASS = (REMOVED,)                                     # channels that are records, not values of the entry's items
CHANNEL = "kind"
FINITE = frozenset(("qatal", "wayyiqtol", "yiqtol", "weqatal", "jussive", "cohortative"))
MISMATCH = frozenset((("finite verb", "noun"), ("finite verb", "whole word"), ("noun", "finite verb")))
DENSE = ("method", "conf", "runs")                    # one character per entry
DENSE_SPACED = ("rend", "pairs", "lexn", "dom")       # one value per entry, space-separated
SPARSE = ("contested", "bonus", "rule", "parts", "fn", "low", "vcx", CHANNEL)   # items "srcOrd[:...]"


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


def decide(entry: str, runs: str, tokens: list, words: list[str], cut: dict, heb) -> tuple[set[int], set[int]]:
    """(entry numbers to remove, entry numbers to mark) for one verse.

    `entry`: "srcOrd:target ..."; `runs`: one character per entry; `tokens`: the verse's index tokens ([key, lexeme, content, carrier
    srcOrd]); `words`: the verse's target words, lower case; `cut`: word -> [[text, label], ...]; `heb`: Hebrew word id -> (class, form),
    or a function from the token's key to (class, form) (other source routes).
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
    look = heb if callable(heb) else (lambda key: heb.get(key.split(":", 1)[-1][:-1], (None, None)))
    for n, z in enumerate(items):
        o, _, tp = z.partition(":")
        tks = content.get(int(o), [])
        if tp == "_" or len(tks) != 1 or "+" in str(tks[0][0]):
            continue
        hk = hebrew_kind(*look(str(tks[0][0])))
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
        elif c in PASS:
            out[c] = v
        else:
            raise SystemExit(f"kind_mismatch: unknown meta channel {c!r}: refused")
    return " ".join(items[n] for n in keep), out


def enabled(iso: str, edition: str | None = None) -> str | None:
    """"drop+mark" / "mark" when the config switches the LANGUAGE on (every edition of it), else None."""
    if os.environ.get("ALIGNER_KIND_MISMATCH", "") == "0":
        return None
    return lsw._config().get("kind_mismatch", {}).get(iso, {}).get("value") or None


def source_kinds(man: dict, spine_db: Path | None = None):
    """The edition's source kinds, as `decide` takes them: a dict (Hebrew-sourced NT) or a function of the token key (MACULA route)."""
    import pyarrow.parquet as pq
    src = man.get("nt_source")
    if src:
        wp = REPO / "pipeline/vendor" / src["dataset"].split("/")[-1] / src["tag"] / src["edition"] / "words.parquet"
        if hashlib.sha256(wp.read_bytes()).hexdigest() != src["words"]:
            raise SystemExit(f"kind_mismatch: {wp} is not the words table the edition was built from")
        return {r["id"].split(":", 1)[-1]: (r["class"], r["form"]) for r in pq.read_table(wp, columns=["id", "class", "form"]).to_pylist()}
    kinds = {}
    with gzip.open(HBO_KINDS, "rt", encoding="utf-8") as f:           # Hebrew Bible: part key -> n | f
        for line in f:
            k, _, v = line.rstrip("\n").partition("\t"); kinds[k] = v
    if spine_db is not None:                                          # Greek NT: word key -> n | f, from the ending codes
        import sqlite3
        db = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
        for wk, lex in db.execute("select word_key, lexeme from spine_words where lexeme like 'grc:~ending:%'"):
            c = lex.split("~ending:")[1].split("-")
            if c[0] == "N":
                kinds.setdefault(wk, "n")
            elif c[0] == "V" and len(c) > 1 and len(c[1]) == 3 and c[1][-1] in "ISO":
                kinds[wk] = "f"
        db.close()
    pair = {"n": ("noun", None), "f": ("verb", "qatal")}              # in `hebrew_kind`'s terms: a noun / a finite verb
    return lambda key: pair.get(kinds.get(key), (None, None))


def apply_edition(root: Path, iso: str, edition: str, usj_dir: Path, write: bool = False, spine_db: Path | None = None) -> dict:
    from lexeme_aligner.eval import pos_score as ps
    from lexeme_aligner.manifest_io import update_json
    from lexeme_aligner.usj_source import read_verses, tokenize
    mode = enabled(iso)
    if not mode:
        raise SystemExit(f"kind_mismatch: not switched on for {iso} (config/language_switches.json)")
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["languages"][iso]["editions"][edition]
    if "kind_mismatch" in man:
        raise SystemExit(f"kind_mismatch: {edition} already carries the rule: refused")
    tag = man["tag"]; cp = REPO / f"pipeline/generated-splits/{tag}/{tag}.split.json.gz"
    if not man.get("parts") or not cp.exists():                       # the rule reads the cut's labels: no labelled cut, no rule
        return {"mode": None, "skipped": "no labelled cut (manifest `parts`) for this edition"}
    dp = cp.with_name(f"{tag}.delivery.json"); pinned = man["parts"].get("delivery")
    if not pinned or not dp.exists() or json.loads(dp.read_text(encoding="utf-8")).get("id") != pinned:
        return {"mode": None, "skipped": f"the cut in {cp.parent.name}/ is not the one this edition was built with ({pinned or 'no delivery id'})"}
    heb = source_kinds(man, spine_db)
    cut = json.load(gzip.open(cp))["words"]
    vm = json.loads((root / "_index" / man["verse_map"]).read_text(encoding="utf-8"))["map"] if man.get("verse_map") else {}
    carried = edition not in lsw.measured_on("kind_mismatch", iso)
    three = man.get("runs") == 3                                      # the condition is carried whole: one run = marks only
    edir = root / iso[0] / iso / edition
    stats = {"mode": mode if three else "mark", "carried": carried, "runs": man.get("runs") or 1, "entries": 0, "removed": 0, "marked": 0, "books": 0}
    for book, name in man["books"].items():
        bf = ps._book_file(usj_dir, book)
        if not bf.exists():
            raise SystemExit(f"kind_mismatch: no text for {book} in {usj_dir}")
        text = read_verses(bf); index = json.loads((root / man.get("index", "_index") / f"{book}_parts.json").read_text(encoding="utf-8"))
        mp = edir / (name[:-5] + ".meta.json"); array = json.loads((edir / name).read_text(encoding="utf-8")); meta = json.loads(mp.read_text(encoding="utf-8"))
        assert len(array) == len(index) and (not three or "runs" in meta), (book, len(array), len(index))
        kind = [""] * len(array); gone = list(meta.get(REMOVED) or [""] * len(array)); changed = False
        for n, (ref, v) in enumerate(index.items()):
            if not array[n]:
                continue
            items = array[n].split(); stats["entries"] += len(items)
            c, _, vv = vm.get(ref, ref).split(" ")[1].partition(":")
            if not vv.isdigit() or (int(c), int(vv)) not in text:
                continue
            words = [w.lower() for w in tokenize(text[int(c), int(vv)])]
            runs = meta["runs"][n] if three else "3" * len(items)
            drop, mark = decide(array[n], runs, v["tokens"], words, cut, heb)
            if mode != "drop+mark":
                mark |= drop; drop = set()
            marked = sorted(int(items[k].partition(":")[0]) for k in mark)
            if drop:
                gone[n] = " ".join(filter(None, [gone[n]] + [f"{items[k]}:kind" + (":c" if carried else "") for k in sorted(drop)]))
                array[n], vals = remove(array[n], {ch: meta[ch][n] for ch in meta}, drop)
                for ch, val in vals.items():
                    meta[ch][n] = val
            if marked:
                kind[n] = " ".join(map(str, marked))
            stats["removed"] += len(drop); stats["marked"] += len(marked); changed = changed or bool(drop or marked)
        if any(kind):
            meta[CHANNEL] = kind
        if any(gone):
            meta[REMOVED] = gone
        stats["books"] += 1
        if write and changed:
            for p, doc in ((edir / name, array), (mp, meta)):
                tmp = p.with_name(p.name + ".tmp"); tmp.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8"); os.replace(tmp, p)
    if write:
        note = RULE + ("" if mode == "drop+mark" and three else "; mark only" + ("" if three else " (this edition has one run; the rule "
               "removes only once it is built in three runs)")) + lsw.carried_note("kind_mismatch", iso, edition)
        def put(doc):
            doc["languages"][iso]["editions"][edition]["kind_mismatch"] = note
        update_json(root / "manifest.json", put)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, required=True); ap.add_argument("--iso", required=True); ap.add_argument("--edition", required=True)
    ap.add_argument("--usj-dir", type=Path, required=True); ap.add_argument("--write", action="store_true")
    ap.add_argument("--spine-db", type=Path, default=None, help="the parts spine the edition was built on (Greek NT kinds; not for a Hebrew-sourced NT)")
    a = ap.parse_args(argv)
    print(json.dumps({"edition": a.edition, "written": a.write, **apply_edition(a.root, a.iso, a.edition, a.usj_dir, a.write, a.spine_db)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
