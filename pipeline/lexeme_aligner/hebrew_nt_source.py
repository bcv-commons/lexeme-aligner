"""A Hebrew NT as the NT source (2026-11-29): bcv-query's hebrew-nt-source release -> a word spine and a parts spine whose NT books are
that Hebrew NT instead of MACULA's Greek (Nestle 1904). The OT stays MACULA's Hebrew Bible, unchanged.

Roles (owner, 2026-11-29): bcv-query makes the units (words, parts, ids, verse map, fingerprints, faults; CC BY 4.0); we make the links.
An alignment made on these spines links a translation's NT to the Hebrew NT words (`scg:` ids), a second hop beside the Greek: it is
an alternative layer (align-text marks the edition `h`, e.g. swh-h_ulb) and never mixed into Greek-source data.

The word spine (same table layout as lexeme-spine-macula.db, so every chain step reads it unchanged):
  - OT rows: MACULA's, as they are;
  - NT rows: one per LEVEL-1 part of the release (a prefixed preposition, the article, the stem: like a MACULA OT row), in reading
    order; key = the level-1 part id (scg:BBCCCVVVWWWN), lexeme / strong / lemma from the release (strong augment-stripped to an
    integer; hbo:new-<n> keys have strong 900000+n), is_content = noun / verb / adj with a strong, as MACULA counts content;
  - the verses carry the GREEK NT's numbers (bcv-query's advice, 2026-11-30), through the release's verse_map: a Salkinson verse that is
    part of a Greek verse or shifted against it goes under that Greek verse (GAL 4:27 inquit + 4:28 quotation = Greek 4:27, 4:29 =
    4:28 ...; 2CO 13:12+13 = 13:12, 13:14 = 13:13; ACT 19:40+41 = 19:40). So the index of a Hebrew-sourced layer lines up key for key
    with the Greek-sourced one, and every target is paired exactly as on the Greek spine (the spine's own NT variants are detected
    from its structure: 2CO13-13, ACT19-40 as Nestle, plus 3JN1-14, JHN7-52, REV12-17: a Salkinson verse that holds two Greek verses,
    JHN 8:1, 3JN 1:14, REV 13:1, keeps its own number). Salkinson's own verse stays in every part id (scg:BBCCCVVV...).
    `verse_keys="edition"` keeps Salkinson's numbering instead (only GAL 4:27 joined to 4:28), the first build's rule;
  - Textus Receptus verses the Greek lacks (verse_map kind no_greek) stay: a target that has them is paired with them;
  - parts with no letters (an article unwritten inside בַּ / לַ / כַּ) are not rows; they go into spine_assimilated_articles, as MACULA's.
The parts spine: source_parts.build on the word spine, with the release's level-2 pieces for the NT keys (carrying piece as marked).

    python -m lexeme_aligner.hebrew_nt_source --src pipeline/vendor/hebrew-nt-source/v0.6 --out pipeline/work/hebrew-nt-source/v0.6
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EDITIONS = {"heb_scg": "scg", "heb_mod": "del"}     # heb_mod = Delitzsch (2026-12-03: one local, unpublished run, owner's yes)
RELEASE = {"dataset": "bcv-commons/hebrew-nt-source", "tag": "v0.6", "revision": "58c4a5a8c107b78d28a6f5dbaa76c25b7be42c61", "licence": "CC BY 4.0"}
# 2026-12-07 (owner's yes): v0.4 -> v0.6. Against v0.4 29 heb_scg / 178 heb_mod words are cut anew, and an id there can name ANOTHER part:
# carry ids over with the release's <edition>/id_map_v0.4.tsv (only `old_id_now` = same keeps its id); about 920 / 1,200 more words have another lexeme.
PIN = {**RELEASE, "part_ids": "Salkinson's mended table; 29 words cut anew against v0.1-v0.4 (heb_scg/id_map_v0.4.tsv)"}
PINS = {"heb_scg": PIN,
        "heb_mod": {**RELEASE, "part_ids": "Delitzsch's mended table; ids del:BBCCCVVVWWWN, positions from 0 (no verse number token); "
                                           "178 words cut anew against v0.4 (heb_mod/id_map_v0.4.tsv)"}}


# earlier builds, only on request ($ALIGNER_NT_SOURCE_TAG=v0.4 or v0.4-local; spines in work/hebrew-nt-source/<tag>), kept so that the runs
# made on them can be repeated. v0.4-local is from before the release: heb_scg's words and parts equal v0.4, heb_mod's are OLDER.
_V04 = {**RELEASE, "tag": "v0.4", "revision": "9100bf8e6ac65cf5137ade0cddc2fd26ce815265"}
_V04_IDS = {"heb_scg": "Salkinson's mended table, ids and cuts = v0.1-v0.3; v0.4 gives 1,583 words / 3,721 parts a Tanakh lexeme "
                       "instead of a minted key (`lexeme_basis`)",
            "heb_mod": "Delitzsch's mended table; ids del:BBCCCVVVWWWN, positions from 0 (no verse number token)"}
_LOCAL = {**_V04, "tag": "v0.4-local",
          "revision": "local, unpublished: bcv-query releases-2026-12-03/hebrew-nt-source-v0.4 (code 0922adf+uncommitted)"}
LOCAL_PINS = {(ed, p["tag"]): {**p, "part_ids": ids} for ed, ids in _V04_IDS.items() for p in (_V04, _LOCAL)}


def pin_of(edition: str, tag: str | None = None) -> dict:
    """The hebrew-nt-source pin of a Hebrew NT edition (the published v0.6). `tag` (or $ALIGNER_NT_SOURCE_TAG) picks a LOCAL_PINS build
    instead."""
    import os
    tag = tag or os.environ.get("ALIGNER_NT_SOURCE_TAG")
    if tag and (edition, tag) in LOCAL_PINS:
        return LOCAL_PINS[(edition, tag)]
    if tag and tag != PINS.get(edition, {}).get("tag"):
        raise SystemExit(f"hebrew_nt_source: no {tag!r} build of {edition!r} (local: {sorted(LOCAL_PINS)})")
    if edition not in PINS:
        raise SystemExit(f"hebrew_nt_source: no pin for {edition!r} (known: {sorted(PINS)})")
    return PINS[edition]


FILES = {"words": "words.parquet", "parts": "parts.parquet", "verse_map": "verse_map.tsv", "new_lexemes": "new_lexemes.tsv"}
CONTENT = {"noun", "verb", "adj"}
NEW_BASE = 900000
JOIN_EDITION = {("GAL", 4, 27): ("GAL", 4, 28)}  # verse_keys="edition": the inquit verse joins the quotation (both = Greek 4:27)


def greek_keys(src: Path, edition: str) -> dict[tuple, tuple]:
    """{edition verse: Greek verse} for the verse_map rows `split` / `shifted` (one Greek verse named). Rows `joined` (two Greek verses
    in one edition verse) and `no_greek` (Textus Receptus verses) keep their own number, so they are not in the map."""
    import csv
    out = {}
    with open(src / edition / FILES["verse_map"], encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["kind"] not in ("split", "shifted"):
                continue
            m = re.match(r"^(\w+) (\d+):(\d+)$", r["greek_verses"].strip())
            if not m or m.group(1) != r["book"]:
                raise ValueError(f"verse_map row {r} names no single Greek verse of its own book")
            v, g = (r["book"], int(r["chapter"]), int(r["verse"])), (m.group(1), int(m.group(2)), int(m.group(3)))
            if v != g:
                out[v] = g
    return out


def word_spine_name(edition: str) -> str:
    return f"lexeme-spine-{edition}.db"


def parts_spine_name(edition: str) -> str:
    return f"lexeme-spine-{edition}-parts.db"


def _sha(fp: Path) -> str:
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def spine_nt_source(spine_db) -> dict | None:
    """The hebrew-nt-source pin a spine was built with (spine_meta nt_source; a parts spine carries it as source_parts_extra), else None."""
    try:
        con = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
        try:
            meta = dict(con.execute("SELECT key, value FROM spine_meta WHERE key IN ('nt_source', 'source_parts_extra')").fetchall())
        finally:
            con.close()
    except sqlite3.Error:
        return None
    raw = meta.get("nt_source") or meta.get("source_parts_extra")
    return json.loads(raw) if raw else None


def strong_int(strong, lexeme: str) -> int | None:
    m = re.match(r"^hbo:new-(\d+)$", lexeme or "")
    if m:
        return NEW_BASE + int(m.group(1))
    m = re.match(r"^0*(\d+)", str(strong or ""))
    return int(m.group(1)) if m else None


def load(src: Path, edition: str):
    import pyarrow.parquet as pq
    d = src / edition
    parts = pq.read_table(d / FILES["parts"]).to_pylist()
    lvl1 = [p for p in parts if p["level"] == 1]
    lvl2 = collections.defaultdict(list)
    for p in parts:
        if p["level"] == 2:
            lvl2[p["parent_id"]].append(p)
    words = {w["id"]: w for w in pq.read_table(d / FILES["words"]).to_pylist()}
    return words, lvl1, lvl2


def nt_rows(words: dict, lvl1: list, cols: list[str], join: dict | None = None) -> tuple[list[dict], list[tuple], collections.Counter]:
    """(spine rows, assimilated articles (book, chapter, verse, after_idx), stats) for the NT books."""
    stats = collections.Counter()
    order = sorted(lvl1, key=lambda p: (words[p["word_id"]]["book"], words[p["word_id"]]["chapter"], words[p["word_id"]]["verse"],
                                        words[p["word_id"]]["position"], p["n"]))
    from lexeme_aligner.run_pilot import NT_BOOKS
    rank = {b: i for i, b in enumerate(NT_BOOKS)}
    by_verse: dict[tuple, list] = collections.defaultdict(list)
    JOIN = JOIN_EDITION if join is None else join
    for p in order:
        w = words[p["word_id"]]
        v = (w["book"], w["chapter"], w["verse"])
        if v in JOIN:
            stats["renumbered_verse_parts"] += 1
        by_verse[JOIN.get(v, v)].append((w, p))
    rows, assim = [], []
    for v in sorted(by_verse, key=lambda v: (rank[v[0]], v[1], v[2])):
        idx = 0
        for w, p in by_verse[v]:
            if not p["text"]:
                if idx:
                    assim.append((*v, idx - 1))
                stats["assimilated_article"] += 1
                continue
            strong = strong_int(p["strong"], p["lexeme"])
            row = {c: None for c in cols}
            row.update(book=v[0], chapter=v[1], verse=v[2], idx=idx, key=p["part_id"], surface=p["text"], lexeme=p["lexeme"] or None,
                       strong=strong, lemma=p["lemma"], is_content=int(p["class"] in CONTENT and strong is not None), morph="",
                       gloss="", role="", is_superscription=0)
            stats["rows"] += 1
            stats["content"] += row["is_content"]
            stats["no_strong"] += strong is None
            rows.append(row)
            idx += 1
    return rows, assim, stats


def extra_parts(lvl2: dict, keys: set[str]) -> dict:
    out = {}
    for k in keys:
        ps = sorted(lvl2.get(k, ()), key=lambda p: p["n"])
        out[k] = [{"part_id": p["part_id"], "n": p["n"], "text": p["text"], "kind": p["kind"], "features": p["features"] or "",
                   "lang": "hbo", "carrier": bool(p["carrier"])} for p in ps if p["text"]] or [
            {"part_id": k + "1", "n": 1, "text": "", "kind": "whole", "features": "", "lang": "hbo", "carrier": True}]
    return out


def build(src: Path, out: Path, edition: str = "heb_scg", macula: Path | None = None, parts_dir: Path | None = None,
          verse_keys: str = "greek") -> dict:
    from lexeme_aligner import source_parts
    from lexeme_aligner.config import SPINE_DB
    macula = Path(macula or SPINE_DB)
    words, lvl1, lvl2 = load(src, edition)
    out.mkdir(parents=True, exist_ok=True)
    wout = out / word_spine_name(edition)
    tmp = wout.with_suffix(".db.tmp")
    tmp.unlink(missing_ok=True)
    shutil.copyfile(macula, tmp)
    con = sqlite3.connect(tmp)
    cols = [r[1] for r in con.execute("PRAGMA table_info(spine_words)")]
    from lexeme_aligner.run_pilot import NT_BOOKS
    q = ",".join("?" * len(NT_BOOKS))
    gone = con.execute(f"DELETE FROM spine_words WHERE book IN ({q})", NT_BOOKS).rowcount
    con.execute(f"DELETE FROM spine_assimilated_articles WHERE book IN ({q})", NT_BOOKS)
    rows, assim, stats = nt_rows(words, lvl1, cols, greek_keys(src, edition) if verse_keys == "greek" else None)
    con.executemany(f"INSERT INTO spine_words ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [[r[c] for c in cols] for r in rows])
    acols = [r[1] for r in con.execute("PRAGMA table_info(spine_assimilated_articles)")]
    if acols == ["book", "chapter", "verse", "after_idx"]:
        con.executemany("INSERT INTO spine_assimilated_articles VALUES (?, ?, ?, ?)", assim)
    pin = {**pin_of(edition), "edition": edition, "verse_keys": verse_keys, "units": "tokens = level-1 parts, units = level-2 pieces", **{k: _sha(src / edition / f) for k, f in FILES.items() if (src / edition / f).exists()}}
    meta = {"nt_source": json.dumps(pin), "source_greek": f"none: NT = {edition} (bcv-commons/hebrew-nt-source {pin_of(edition)['tag']})",
            "words": str(con.execute("SELECT COUNT(*) FROM spine_words").fetchone()[0]),
            "base_spine": macula.name, "base_spine_sha256": _sha(macula)}
    con.execute("DELETE FROM spine_meta WHERE key IN ('spine_content_sha256', 'macula_spine_sha256')")
    con.executemany("INSERT OR REPLACE INTO spine_meta VALUES (?, ?)", sorted(meta.items()))
    con.commit()
    con.execute("VACUUM")
    con.close()
    tmp.replace(wout)
    pout = out / parts_spine_name(edition)
    pstats = source_parts.build(wout, pout, Path(parts_dir or source_parts.PARTS_DIR), extra_parts(lvl2, {r["key"] for r in rows}), pin)
    return {"word_spine": str(wout), "parts_spine": str(pout), "greek_rows_removed": gone, "nt": dict(stats),
            "assimilated": len(assim), "parts": pstats}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=REPO / "pipeline/vendor/hebrew-nt-source/v0.6", help="the release folder")
    ap.add_argument("--edition", default="heb_scg", choices=sorted(EDITIONS))
    ap.add_argument("--spine", type=Path, default=None, help="the MACULA word spine (OT kept; default config.SPINE_DB)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--verse-keys", default="greek", choices=["greek", "edition"], help="verse numbers of the NT rows: the Greek NT's "
                    "(default; through the release's verse_map) or the edition's own")
    a = ap.parse_args(argv)
    print(json.dumps(build(a.src, a.out, a.edition, a.spine, verse_keys=a.verse_keys), ensure_ascii=False, indent=1), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
