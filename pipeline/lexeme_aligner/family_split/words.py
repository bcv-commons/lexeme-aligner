"""The verse dump of an edition and its word statistics (nothing here is text that leaves the work folder: the dump stays in
<work>/data, the statistics are word types with counts).

dump(ed)      stage 0. Reads only: the word-view alignment files (ed.out_dir, default config.OUT), the edition's USJ (ed.usj), the
              spine (config.SPINE_DB), the prior pack (config.PRIOR_PACK: word class). Writes <work>/data/<tag>.raw.pkl.gz: per verse
              {ref, src: source tokens with grammar, tgt: target tokens, links: {source idx: [target idx]}}.
words(ed)     the Bantu splitter's statistics, from the dump and the noun cut's tables (<work>/nouncut/<iso>/<tag>/nouns.tsv).
              Cached as <work>/cache/<tag>.words.json.gz (.half0 / .half1: the even / odd verses alone).
              words[w] = {n: tokens, pos: {source pos: linked tokens}, pn: {"<person>.<number>": n} of linked source verbs, neg: n (a
              source negation linked to it or the verb it renders is negated), obj: n (a source pronoun in object role linked to the
              same word as a verb), subj: {class: n} class of the noun that is the linked verb's subject (noun cut's class),
              tense: {...}, stem: {binyan / voice: n}, half: [n even verses, n odd verses], lex: {source lexeme: n} (top 5),
              prep: {source preposition: n} (top 3)}
generic(ed)   the family-neutral statistics of ANY edition (no noun cut needed), cached as <work>/cache/<tag>.gwords.json.gz:
              words[w] = {n, pos{}, lex{top 5}, pn{}, tense{}, stem{}, num{}, gen{}, state{}, neg, obj, pre{source words linked
              together with a content word: prepositions, conjunctions, article - the joined-function evidence}}
"""
import collections, csv, gzip, json, os, pickle, sys, unicodedata
from pathlib import Path

from .edition import REPO

METHODS = ("spanext", "eflomal", "gloss", "gapfill", "residual", "fnrule")
NEG = {"hbo:3808", "hbo:0408", "hbo:0369", "hbo:1115", "hbo:1077", "hbo:1097", "grc:3756", "grc:3361", "grc:3761", "grc:3366",
       "grc:3780", "grc:3777", "grc:3383", "grc:3762", "grc:3367", "grc:3765", "grc:3371", "grc:3768", "grc:3380"}


def plain(w):
    return "".join(c for c in unicodedata.normalize("NFD", w.lower()) if not unicodedata.combining(c))


def dump(ed, out=None, log=sys.stderr):
    """one edition's verses as (source tokens with grammar, target tokens, links) -> <work>/data/<tag>.raw.pkl.gz (or `out`)"""
    import pyarrow.parquet as pq
    from lexeme_aligner import config, usj_source, versification as V
    from lexeme_aligner.compact_align import _merged_pairs, load_contest_rule
    from lexeme_aligner.hebrew_source import HebrewSource
    from lexeme_aligner.run_pilot import NT_BOOKS, OT_BOOKS
    if Path.cwd().resolve() != REPO:
        # versification / compact_align read their tables (pipeline/vendor/versification, config/pins ...) relative to the repository
        # root; from another directory they would silently find none. `python -m lexeme_aligner family-split dump` runs from there.
        raise SystemExit(f"family-split dump: run it through `python -m lexeme_aligner family-split dump` or from {REPO} "
                         "(the alignment modules read their tables relative to the repository root)")
    tag, usj = ed.tag, ed.usj
    if not usj.is_dir():
        raise SystemExit(f"family-split dump: no USJ folder {usj} (--usj DIR)")
    pos = {r["lexeme"]: r["pos"] for r in pq.read_table(config.PRIOR_PACK, columns=["lexeme", "pos"]).to_pylist()}
    heb = HebrewSource()
    rm = V.remapper_for_scheme(V.scheme_of(tag, str(usj)), V.edition_nt_variants(tag, str(usj)), V.edition_ot_variants(tag, str(usj)))
    contest = load_contest_rule(REPO / "config" / "contest_rule.json")
    verses = []
    with open(os.devnull, "w") as null:
        for book in list(OT_BOOKS) + list(NT_BOOKS):
            fs = sorted(usj.glob(f"*-{book}.json"))
            if not fs:
                continue
            text = usj_source.read_verses(fs[0], warn=null)
            res = _merged_pairs(tag, book, Path(ed.out_dir), METHODS, contest)
            for (ch, v), by_h in sorted(res.items()):
                tb, tc, tv = rm(book, ch, v) if rm else (book, ch, v)
                if tb != book or (tc, tv) not in text:
                    continue
                ttoks = usj_source.tokenize(text[(tc, tv)])
                stoks = heb.verse_tokens(book, ch, v)
                src = [{"i": t.idx, "lex": t.lexeme, "pos": pos.get(t.lexeme), "content": bool(t.is_content), "num": t.number, "gen": t.gender,
                        "state": t.state, "case": t.case_, "person": t.person, "head": t.head_idx, "role": t.phrase_role, "cgroup": t.construct_group,
                        "crole": t.construct_role, "key": (t.keys or [None])[0], "surface": t.surface, "tense": t.tense, "stem": t.stem} for t in stoks]
                links = {h: [i for i in rec["t_idx"] if i < len(ttoks)] for h, rec in by_h.items() if rec.get("t_idx") and h < len(stoks)}
                verses.append({"ref": (book, ch, v), "src": src, "tgt": ttoks, "links": links})
            if log:
                print(book, len(verses), file=log)
    out = Path(out) if out else ed.raw
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wb") as f:
        pickle.dump(verses, f)
    return len(verses)


def load_dump(ed):
    if not ed.raw.exists():
        raise SystemExit(f"family-split: no verse dump {ed.raw} (run the `dump` step first)")
    with gzip.open(ed.raw, "rb") as f:
        return pickle.load(f)


def build(ed, only_half=None):
    """only_half 0 / 1: the statistics of the even / odd verses alone (held-out verdict: split on one half, judge on the other)"""
    V = load_dump(ed)
    if only_half is not None:
        V = [v for v in V if (v["ref"][1] * 1000 + v["ref"][2]) % 2 == only_half]
    nouns = {}
    p = ed.tables / "nouns.tsv"
    if p.exists():
        for r in csv.DictReader(open(p, encoding="utf-8"), delimiter="\t"):
            nouns[r["surface"]] = r
    W = collections.defaultdict(lambda: {"n": 0, "pos": collections.Counter(), "pn": collections.Counter(), "neg": 0, "obj": 0,
                                         "subj": collections.Counter(), "tense": collections.Counter(), "stem": collections.Counter(),
                                         "half": [0, 0], "lex": collections.Counter(), "prep": collections.Counter()})
    for vi, v in enumerate(V):
        tgt = [plain(t) for t in v["tgt"]]
        half = (v["ref"][1] * 1000 + v["ref"][2]) % 2
        for t in tgt:
            W[t]["n"] += 1
            W[t]["half"][half] += 1
        src = {s.get("i", 0): s for s in v["src"]}
        tlinks = collections.defaultdict(list)                 # target index -> source tokens
        for h, ts in v["links"].items():
            if h in src:
                for i in ts:
                    tlinks[i].append(src[h])
        subj_of = collections.defaultdict(list)                # verb source idx -> subject noun source tokens
        for s in v["src"]:
            if s.get("role") == "s" and s.get("pos") in ("noun", "name") and s.get("head") is not None:
                subj_of[s["head"]].append(s)
        for i, ss in tlinks.items():
            if i >= len(tgt):
                continue
            e = W[tgt[i]]
            verb = [s for s in ss if s["pos"] == "verb"]
            for s in ss:
                e["pos"][s["pos"] or "?"] += 1
                if s["content"]:
                    e["lex"][s["lex"]] += 1
                if s["lex"] in NEG:
                    e["neg"] += 1
                if s["pos"] == "prep":
                    e["prep"][s["lex"]] += 1
            for s in verb:
                if s.get("person") and s.get("num"):
                    e["pn"][f"{s['person']}.{s['num']}"] += 1
                if s.get("tense"):
                    e["tense"][s["tense"]] += 1
                if s.get("stem"):
                    e["stem"][s["stem"]] += 1
                for sn in subj_of.get(s.get("i", 0), []):
                    for j in v["links"].get(sn.get("i", 0), []):
                        r = nouns.get(tgt[j]) if j < len(tgt) else None
                        if r and r["class"]:
                            e["subj"][r["class"]] += 1
            if verb and any(s["pos"] == "pron" and s.get("role") in ("o", "o2") for s in ss):
                e["obj"] += 1
    out = {}
    for w, e in W.items():
        out[w] = {"n": e["n"], "pos": dict(e["pos"]), "pn": dict(e["pn"]), "neg": e["neg"], "obj": e["obj"], "subj": dict(e["subj"]),
                  "tense": dict(e["tense"]), "stem": dict(e["stem"]), "half": e["half"], "lex": dict(e["lex"].most_common(5)),
                  "prep": dict(e["prep"].most_common(3))}
    return out


def _cached(c, make):
    if not c.exists():
        c.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(c, "wt", encoding="utf-8") as f:
            json.dump(make(), f, ensure_ascii=False)
    with gzip.open(c, "rt", encoding="utf-8") as f:
        return json.load(f)


def words(ed, only_half=None):
    c = ed.cache / (f"{ed.tag}.words.json.gz" if only_half is None else f"{ed.tag}.half{only_half}.words.json.gz")
    return _cached(c, lambda: build(ed, only_half))


def forget(ed):
    """drop the cached statistics of an edition (after a new dump or a new noun cut: they are built from both)"""
    for c in ed.cache.glob(f"{ed.tag}.*words.json.gz"):
        c.unlink()


def table(ed, name):
    p = ed.tables / f"{name}.tsv"
    return list(csv.DictReader(open(p, encoding="utf-8"), delimiter="\t")) if p.exists() else []


def build_generic(V):
    mk = lambda: {"n": 0, "pos": collections.Counter(), "lex": collections.Counter(), "pn": collections.Counter(), "tense": collections.Counter(),
                  "stem": collections.Counter(), "num": collections.Counter(), "gen": collections.Counter(), "state": collections.Counter(),
                  "neg": 0, "obj": 0, "pre": collections.Counter()}
    W = collections.defaultdict(mk)
    for v in V:
        tgt = [plain(t) for t in v["tgt"]]
        for t in tgt:
            W[t]["n"] += 1
        src = {s.get("i", 0): s for s in v["src"]}
        tl = collections.defaultdict(list)
        for h, ts in v["links"].items():
            if h in src:
                for i in ts:
                    tl[i].append(src[h])
        for i, ss in tl.items():
            if i >= len(tgt):
                continue
            e = W[tgt[i]]
            has_content = any(s["content"] for s in ss)
            for s in ss:
                e["pos"][s["pos"] or "?"] += 1
                if s["content"]:
                    e["lex"][s["lex"]] += 1
                elif has_content:
                    e["pre"][s["lex"]] += 1
                if s["lex"] in NEG:
                    e["neg"] += 1
                if s["pos"] == "verb":
                    if s.get("person") and s.get("num"):
                        e["pn"][f"{s['person']}.{s['num']}"] += 1
                    if s.get("tense"):
                        e["tense"][s["tense"]] += 1
                    if s.get("stem"):
                        e["stem"][s["stem"]] += 1
                elif s["pos"] in ("noun", "adj"):
                    for k in ("num", "gen", "state"):
                        if s.get(k):
                            e[k][s[k]] += 1
            if any(s["pos"] == "verb" for s in ss) and any(s["pos"] == "pron" and s.get("role") in ("o", "o2") for s in ss):
                e["obj"] += 1
    return {w: {k: (dict(x.most_common(5)) if k in ("lex", "pre") else dict(x) if isinstance(x, collections.Counter) else x)
                for k, x in e.items()} for w, e in W.items()}


def generic(ed):
    """the family-neutral statistics; needs the verse dump (<work>/data/<tag>.raw.pkl.gz), no noun cut"""
    return _cached(ed.cache / f"{ed.tag}.gwords.json.gz", lambda: build_generic(load_dump(ed)))
