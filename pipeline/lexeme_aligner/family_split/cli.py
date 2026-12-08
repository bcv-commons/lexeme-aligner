"""`python -m lexeme_aligner family-split <step> --tag TAG [--iso ISO] [--work DIR] ...` - the front door of family_split.

    dump       the edition's verses as (source tokens with grammar, target tokens, links)    -> <work>/data/<tag>.raw.pkl.gz
               reads --out-dir (word-view alignment files, default config.OUT), --usj (default pipeline/work/ingest-cache/usj-<tag>),
               the spine and the prior pack (config)
    words      the word statistics [--generic: the family-neutral ones, no noun cut needed]   -> <work>/cache/<tag>.words.json.gz
    noun-cut   Bantu noun cut: prep -> choose_key -> pairs -> agreement -> patterns -> number -> cut
               [--sticky-keys FILE] [--key choose|fixed|of-old|richer] [--halves]            -> <work>/nouncut/<iso>/<tag>/{nouns,classes}.tsv
    split      the Bantu splitter [--ref REFERENCE.parquet]                                  -> <work>/out/<tag>.split.json.gz
    verdict    the split verdict [--split FILE] [--generic] [--heldout]                      -> <work>/out/<tag>.verdict.json [, .heldout.json]
    spec       apply a language cut specification: --spec FILE | hf://<repo>@<rev>/<file> [--ref FILE] [--heldout]
                                                                                             -> <work>/out/spec/<tag>.*
    inventory  what the text alone found [--grammar FILE]                                    -> <work>/out/inventory/<tag>.*
    bundle     the split as a split-engine bundle [--close KIND ...] [--base-bundle FILE]    -> <work>/out/bundles/<tag>/seg_facts.json
    run        dump (when there is none, or --redo-dump) -> noun-cut -> split -> verdict, for one edition

Everything is written under --work (default pipeline/work/family-split/). --iso is the edition's language (the noun cut's tables
are kept per language); every step but dump, bundle and `words --generic` needs it. --family-data FILE (or
$LEXEME_ALIGNER_FAMILY_DATA; default config/family-internal/bantu.json) is the family's internal table file the noun cut reads.
Each step prints one JSON line with its result; the stages' own lines go to stderr.
"""
import argparse, gzip, json, pickle, sys

from .edition import WORK, Edition

STEPS = ("dump", "words", "noun-cut", "split", "verdict", "spec", "inventory", "bundle", "run")


def parser():
    ap = argparse.ArgumentParser(prog="lexeme-aligner family-split", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True, metavar="{" + ",".join(STEPS) + "}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--tag", required=True, help="the edition (the tag of its alignment files and USJ folder)")
    common.add_argument("--iso", help="the edition's language code")
    common.add_argument("--work", help=f"everything this tool writes (default {WORK})")
    common.add_argument("--usj", help="the edition's USJ folder (default pipeline/work/ingest-cache/usj-<tag>)")
    common.add_argument("--out-dir", help="the word-view alignment files (default config.OUT = pipeline/work/out)")
    common.add_argument("--family-data", help="the family's internal table file (default config/family-internal/bantu.json)")
    p = {s: sub.add_parser(s, parents=[common]) for s in STEPS}
    p["words"].add_argument("--generic", action="store_true", help="the family-neutral statistics (no noun cut)")
    for s in ("noun-cut", "run"):
        p[s].add_argument("--sticky-keys", help="{edition: pattern key rule} an edition keeps unless the other rule is clearly better "
                                                "(default <work>/keys-sticky.json when it exists)")
        p[s].add_argument("--key", default="choose", choices=("choose", "fixed", "of-old", "richer"))
        p[s].add_argument("--halves", action="store_true", help="also the split-half report (<work>/data/<tag>.halves.json)")
    for s in ("dump", "run"):
        p[s].add_argument("--books", help="only these books: NT, OT or a list (MAT,MRK); needs a --work of its own, so that a partial dump "
                                          "never stands in for the whole text")
    p["run"].add_argument("--redo-dump", action="store_true")
    p["run"].add_argument("--heldout", action="store_true")
    p["split"].add_argument("--ref", help="a reference split (parquet: book, chapter, verse, i, part, text, word) to score against")
    p["verdict"].add_argument("--split", help="the split file to judge (default <work>/out/<tag>.split.json.gz)")
    p["verdict"].add_argument("--generic", action="store_true", help="judge with the family-neutral statistics")
    p["verdict"].add_argument("--heldout", action="store_true", help="also: split on one half of the verses, judged on the other")
    p["spec"].add_argument("--spec", required=True, help="the specification (bcv-override/0.1): a local path or hf://<repo>@<rev>/<file>")
    p["spec"].add_argument("--ref")
    p["spec"].add_argument("--heldout", action="store_true")
    p["inventory"].add_argument("--grammar", help="a grammar file's closed lists to set the inventory against (internal comparison)")
    p["bundle"].add_argument("--close", nargs="*", default=[], help="kinds of part to close (v.ext ...)")
    p["bundle"].add_argument("--base-bundle", help="the bundle whose orthography / vocabulary is kept (default pipeline/generated-splits/<tag>/bundle/seg_facts.json)")
    p["bundle"].add_argument("--split", help="the split file (default <work>/out/<tag>.split.json.gz)")
    return ap


def _verdict(ed, a):
    from . import verdict
    from .bantu import split
    r = verdict.main(ed, a.split if a.step == "verdict" else None, generic=getattr(a, "generic", False))
    if a.heldout:
        r = {"verdict": r, "heldout": verdict.heldout(ed, lambda W: split.analyse(ed, W=W))}
    return r


def book_list(arg):
    """`NT`, `OT` or a list of book codes -> the set of codes"""
    from lexeme_aligner.run_pilot import NT_BOOKS, OT_BOOKS
    groups = {"NT": set(NT_BOOKS), "OT": set(OT_BOOKS)}
    out = set()
    for x in arg.upper().replace(" ", "").split(","):
        if x not in groups and x not in groups["NT"] | groups["OT"]:
            raise SystemExit(f"family-split: --books {arg}: {x or 'an empty name'} is no book")
        out |= groups.get(x, {x})
    return out


def _dump(ed, a, log):
    """words.dump, then only the books asked for. Here and not in words.py: that file is part of every delivery id (spec.CODE)."""
    from . import words
    if not a.books:
        return {"verses": words.dump(ed, log=log)}
    if not a.work:
        raise SystemExit("family-split: --books needs --work DIR (the default work folder holds the whole text)")
    books = book_list(a.books)
    whole = ed.raw.with_name(ed.raw.name + ".whole")
    words.dump(ed, out=whole, log=log)
    with gzip.open(whole, "rb") as f:
        verses = [v for v in pickle.load(f) if v["ref"][0] in books]
    whole.unlink()
    if not verses:
        raise SystemExit(f"family-split: no linked verse in --books {a.books}")
    with gzip.open(ed.raw, "wb") as f:
        pickle.dump(verses, f)
    return {"verses": len(verses), "books": sorted({v["ref"][0] for v in verses})}


def run_step(a):
    from . import family_data, words
    ed = Edition(a.tag, a.iso, a.work, a.usj, a.out_dir)
    if a.family_data:
        family_data.use(a.family_data)
    log = sys.stderr
    if a.step == "dump":
        return {"tag": ed.tag, **_dump(ed, a, log), "dump": str(ed.raw)}
    if a.step == "words":
        W = words.generic(ed) if a.generic else words.words(ed)
        return {"tag": ed.tag, "types": len(W), "tokens": sum(e["n"] for e in W.values())}
    if a.step == "noun-cut":
        from . import nouncut
        return {"tag": ed.tag, **nouncut.run(ed, a.sticky_keys, a.key, a.halves, log=log), "tables": str(ed.tables)}
    if a.step == "split":
        from .bantu import split
        return split.main(ed, a.ref)
    if a.step == "verdict":
        return _verdict(ed, a)
    if a.step == "spec":
        from . import spec
        return spec.main(ed, a.spec, a.ref, a.heldout, log=log)
    if a.step == "inventory":
        from . import inventory
        return inventory.main(ed, a.grammar)
    if a.step == "bundle":
        from . import bundle
        return bundle.main(ed, a.close, a.base_bundle, a.split)
    if a.step == "run":
        from . import nouncut
        from .bantu import split
        res = {"tag": ed.tag}
        if a.redo_dump or a.books or not ed.raw.exists():
            res.update(_dump(ed, a, log))
        res["noun_cut"] = nouncut.run(ed, a.sticky_keys, a.key, a.halves, log=log)
        res["split"] = split.main(ed)["stats"]
        res["verdict"] = _verdict(ed, a)
        return res
    raise SystemExit(f"family-split: unknown step {a.step}")


def main(argv=None):
    a = parser().parse_args(argv)
    print(json.dumps(run_step(a), ensure_ascii=False))
    return 0
