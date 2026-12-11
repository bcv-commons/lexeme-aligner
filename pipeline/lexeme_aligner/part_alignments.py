"""bcv-commons/part-alignments (format part-alignments/0.1): alignments keyed by word-parts ids, from a run on the PARTS spine.

Format: internal-docs/part-alignments-format-draft-2026-11-22.md (owner 2026-11-23: Q1-Q4 as proposed).

    _index/<BOOK>_parts.json                {"BOOK C:V": ["<part id>[+<part id>]", ...]}   every source unit, text order; once per book
    _index/_source.json                     format, the word-parts pin, the parts spine's content pin
    <i>/<iso>/<edition>/<BOOK>_<fp8>.json   ["srcOrd:span ...", ...]  one string per index verse, in index order
    <i>/<iso>/<edition>/<BOOK>_<fp8>.meta.json   compact's channels (method, conf, contested, rule; parts = target parts);
                                                 `pairs` (since 2026-12-02; an edition built before has none) = per aligned entry,
                                                 how many entries of the edition link the same lexeme to the same target
                                                 (the linked parts' letters, else the rendering as in `rend`);
                                                 `lexn` (since 2026-12-03) = per aligned entry, how many entries of the edition
                                                 link the same lexeme (to any target): pairs / lexn = the pair's share;
                                                 `dom` (since 2026-12-03) = 1 where the pair is dominant (the family's
                                                 pair_trust thresholds; default pairs >= 2 and share >= .5)
    <i>/<iso>/<edition>+llm+<name>/...      the same for an LLM (Jev) layer; `srcOrd:_` = checked, no rendering (Jev: none)
    manifest.json

`srcOrd` = 0-based position in the verse's list in `_index/<BOOK>_parts.json`, content and function units alike (compact counts content
words only). Span grammar, file names (`fp8` = the book's text fingerprint) and resolution rules are compact's: the main array is
compact_align.build_compact with every unit given an ordinal. A part id is the word-parts id (word id / MACULA id + part number); units
the spine merges (fused names, adjacent same-Strong's words) are their ids joined with `+`.

Run with ALIGNER_SPINE_DB = the parts spine (source_parts.py) on the align files of that run (not the word view in OUT/words).

    python -m lexeme_aligner.part_alignments --iso TAG --publish-iso ISO --usj-dir DIR --out-dir OUT --dest DIR [--book B ...]
        [--edition ID] [--llm-cell 'jevC.TAG.{BOOK}.v4.A.jev-0' --llm-name jev-v4]
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
from pathlib import Path

FORMAT = "part-alignments/0.1"
CHANNELS = ("method", "conf", "contested", "bonus", "rule", "rend", "pairs", "lexn", "dom", "parts", "fn")   # compact_align.SIDECAR_CHANNELS + pairs, lexn, dom, fn
REMOVED_CHANNEL = "removed"                      # links a per-language rule removed (owner 2026-12-11: removed everywhere, kept here)
SPARSE_IF_USED = ("parts", "fn")                 # written only when a book uses them
NONE = "_"


def part_ids(spine_db: Path, book: str) -> dict[str, str]:
    """{spine key: word-parts id} for one book. Parts word-parts does not have (hebrew-nt-source's Hebrew NT, ids `scg:...`) are
    added to part_info from the spine itself (part_kind, surface)."""
    con = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT key, part_id, part_kind, surface, word_key FROM spine_words WHERE book = ?", (book,)).fetchall()
    finally:
        con.close()
    info = part_info()
    for _k, p, kind, text, wk in rows:
        if p and p not in info:
            info[p] = (kind or "", text or "", wk or "")
    return {k: p for k, p, *_ in rows}


_PART_INFO: dict[str, tuple[str, str, str]] = {}


def part_info(parts_dir: Path | None = None) -> dict[str, tuple[str, str, str]]:
    """{word-parts id: (kind, text, written word id)} from the pinned word-parts release (source_parts.PARTS_DIR)."""
    if not _PART_INFO:
        import csv
        from lexeme_aligner.source_parts import PARTS_DIR
        d = Path(parts_dir or PARTS_DIR)
        for f in ("greek/parts.tsv", "hebrew/parts.tsv"):
            with open(d / f, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                    _PART_INFO[r["part_id"]] = (r["kind"], r["text"], r["word_id"])
    return _PART_INFO


def index_folder(spine_db) -> str:
    """`_index`, or `_index-<edition>` when the spine's NT is another source than the Greek (hebrew_nt_source: `_index-heb_scg`). One
    dataset holds both: book names are the same, the units are not, so each source has its own unit lists and an edition's manifest
    entry names the folder its files are parallel to (`index`; absent = `_index`)."""
    from lexeme_aligner.hebrew_nt_source import spine_nt_source
    nts = spine_nt_source(spine_db)
    return f"_index-{nts['edition']}" if nts else "_index"


def book_index(heb, book: str, ids: dict[str, str], full_lexeme: bool = False) -> dict[str, dict]:
    """{"BOOK C:V": {"units": [[id, kind, text, tok], ...], "tokens": [[key, lexeme, content, carrier], ...]}} per raw spine verse.

    `units`: every source unit in source order (srcOrd = position): word-parts id, kind, text, and `tok` = position of its
    token in `tokens`. `tokens`: the MACULA tokens the units belong to (a Greek word; a Hebrew MACULA part, e.g. the
    prefixed בְּ is its own token), in source order: MACULA key(s) (`+` for a merged token), lexeme without the `lang:` prefix,
    (`full_lexeme`: with it, `hbo:new-12`; the index of another NT source writes lexemes in full so that keys of different
    languages cannot be confused under one book name),
    content 1/0 (has a Strong's number and is a content word), and `carrier` = the srcOrd of the unit that carries the
    token's lexeme. compact-alignments' srcOrd = position among the content tokens; its fnOrd = among the others. The
    written word of a unit = the first 11 digits of its id (Greek ids are a word id + 1 digit, Hebrew a MACULA id + 1)."""
    info = part_info()
    out = {}
    for ch in heb.chapters(book):
        for v in heb.verses(book, ch):
            utoks = heb.verse_tokens(book, ch, v)
            tokens, tok_of_key = [], {}
            for o, t in enumerate(utoks):
                keys = t.keys or []
                if keys and "." not in keys[0]:
                    for k in keys:
                        tok_of_key[k] = len(tokens)
                    lexeme = (t.lexeme or "") if full_lexeme else (t.lexeme or "").split(":", 1)[-1]
                    tokens.append(["+".join(keys), lexeme, int(bool(t.strong and t.is_content)), o])
            units = []
            for t in utoks:
                keys = t.keys or []
                pids = [ids.get(k, "") for k in keys]
                rows = [info.get(p, ("", "", "")) for p in pids]
                tok = tok_of_key.get(keys[0].split(".")[0], -1) if keys else -1
                units.append(["+".join(pids), rows[0][0] if rows else "", " ".join(r[1] for r in rows), tok])
            out[f"{book} {ch}:{v}"] = {"units": units, "tokens": tokens}
    return out


def none_marks(cell: str, book: str, out_dir: Path, heb, usj_dir: Path, remap) -> dict[str, list[int]]:
    """{"BOOK C:V" anchor: [srcOrd, ...]} of units Jev checked and found no rendering for (`llm_skipped` status `unrepresented`)."""
    from lexeme_aligner.align_files import tag_files
    from lexeme_aligner.run_pilot import _BOOK_FILE_NUM, pooled_verse_groups
    from lexeme_aligner.usj_source import read_verse_ranges
    skipped: dict[tuple[int, int], set[int]] = {}
    for fp in tag_files(out_dir, "llm", cell):
        with fp.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    linked = {p["h_idx"] for p in r.get("pairs", ()) if p.get("t_idx")}
                    skipped[(r["chapter"], r["verse"])] = {s["h_idx"] for s in r.get("llm_skipped", ())
                                                          if s.get("status") == "unrepresented" and s.get("h_idx") not in linked}
    usj_path = usj_dir / f"{_BOOK_FILE_NUM[book]}-{book}.json"
    ranges = read_verse_ranges(usj_path) if usj_path.exists() else {}
    out = {}
    for ch in heb.chapters(book):
        for anchor_v, _vs, _ve, _text, members in pooled_verse_groups(book, ch, heb, ranges, remap):
            sk = skipped.get((ch, anchor_v))
            if sk:
                units = [tok for orig_v, tok in members if orig_v == anchor_v]
                out[f"{book} {ch}:{anchor_v}"] = [o for o, tok in enumerate(units) if tok.idx in sk]
    return out


def _with_none(entry: str, ords: list[int]) -> str:
    have = {p.split(":", 1)[0] for p in entry.split()}
    parts = entry.split() + [f"{o}:{NONE}" for o in ords if str(o) not in have]
    return " ".join(sorted(parts, key=lambda p: int(p.split(":", 1)[0])))


def write_edition(tag: str, iso: str, usj_dir: Path, out_dir: Path, dest: Path, books: list[str], edition: str, methods,
                  spine_db: Path, heb=None, contest: dict | None = None, llm_cell: str | None = None) -> dict:
    """One edition folder (or LLM layer folder) under `dest`, plus the shared `_index` files it needs. Returns {book: file name}."""
    from lexeme_aligner import text_fingerprint as tf
    from lexeme_aligner.compact_align import build_compact
    from lexeme_aligner.hebrew_source import HebrewSource
    from lexeme_aligner.run_pilot import _BOOK_FILE_NUM
    from lexeme_aligner.versification import remapper
    heb = heb or HebrewSource(spine_db=spine_db)
    remap = remapper(tag, str(usj_dir))
    from lexeme_aligner import repeat_repair, shared_target, language_switches as lsw
    grammar_words = bool(lsw.setting("grammar_words", iso)) and not llm_cell        # per-language switches (config/language_switches.json)
    article_drop = bool(lsw.setting("verb_article_drop", iso)) and not llm_cell
    reattach = (lsw.setting("reattach", iso) or None) if not llm_cell else None          # small_word_reattach: rule names
    verb_complex = bool(lsw.setting("verb_complex", iso)) and not llm_cell   # every edition of the language (owner 2026-12-11); where the
    vc_mark = verb_complex and edition not in lsw.measured_on("verb_complex", iso)   # rule was not measured, the changed links are marked
    drop_carried = edition not in lsw.measured_on("verb_article_drop", iso)          # (meta channel vcx) as carried
    words = {} if (repeat_repair.enabled() or grammar_words or article_drop or reattach or verb_complex) and not llm_cell else None   # a layer made by a model or by people is left as it is
    by_ref, side = build_compact(tag, usj_dir, heb, out_dir, books, methods, contest, cross_edition_iso=iso, all_units=True,
                                 raw_tokens=words)
    from lexeme_aligner import takedown
    from lexeme_aligner.compact_align import LAYER_METHODS, build_layer
    layer = {} if llm_cell else build_layer(tag, usj_dir, heb, out_dir, books, base=by_ref, layer_methods=LAYER_METHODS, all_units=True)
    folder = index_folder(spine_db)
    if folder != "_index":                               # another NT source: the edition holds the NT books only (its Old Testament
        from lexeme_aligner.pa_fold import NT_BOOKS      # is the regular edition's, read with `_index`)
        books = [b for b in books if b in NT_BOOKS]
    idx_dir = dest / folder
    idx_dir.mkdir(parents=True, exist_ok=True)
    edir = dest / iso[0] / iso / edition
    written, map_lines = {}, {}
    from lexeme_aligner.pa_fold import NT_BOOKS as _NT
    indexes = {}
    def _index(book):
        if book not in indexes:
            indexes[book] = book_index(heb, book, part_ids(spine_db, book), full_lexeme=folder != "_index")
        return indexes[book]
    articles = set()
    if article_drop:                                     # the edition's article-like words, over its Hebrew Bible books
        articles = lsw.article_words((by_ref.get(r, ""), ix[r]["tokens"], words.get(r)) for b in books if b not in _NT
                                     and (usj_dir / f"{_BOOK_FILE_NUM[b]}-{b}.json").exists() for ix in [_index(b)] for r in ix)
    word_of, feat = lsw.verb_features(spine_db, books) if grammar_words else ({}, {})
    if reattach:
        from lexeme_aligner import small_word_reattach as swr
        swr_tab = swr.table(lsw._config()["reattach"][iso]["table"]); swr_parts = swr.word_parts(spine_db, books)
    if verb_complex:
        from lexeme_aligner import verb_complex as vcx
        vc_aux = vcx.table(lsw._config()["verb_complex"][iso]["table"]); vc_fin = vcx.finite_keys(spine_db)
    switch_counts = collections.Counter()
    for book in books:
        usj_path = usj_dir / f"{_BOOK_FILE_NUM[book]}-{book}.json"
        if not usj_path.exists():
            continue
        index = _index(book)
        ifp = idx_dir / f"{book}_parts.json"
        if ifp.exists():
            if json.loads(ifp.read_text(encoding="utf-8")) != index:
                raise SystemExit(f"part_alignments: {ifp} was built from another parts spine; rebuild the index (remove it) first")
        else:
            ifp.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        refs = list(index)
        marks = none_marks(llm_cell.format(BOOK=book), book, out_dir, heb, usj_dir, remap) if llm_cell else {}
        array = [_with_none(by_ref.get(r, ""), marks.get(r, [])) if marks.get(r) else by_ref.get(r, "") for r in refs]
        if words is not None and repeat_repair.enabled():   # repeated words of one verse (repeat_repair): twins in order, joined tokens
            for n, r in enumerate(refs):
                if array[n] and words.get(r):
                    through_parts = {int(z.partition(":")[0]) for z in side["parts"].get(r, "").split()}
                    array[n], _ = repeat_repair.repair_entry(array[n], index[r]["tokens"], words[r], skip=through_parts)
        removed = [""] * len(refs)                       # links a rule removed: "srcOrd:target:<rule>[:c]" (c = carried, not measured here)
        if articles and book not in _NT:                 # verb_article_drop: a Hebrew finite verb's one-word link to an article-like word
            for n, r in enumerate(refs):
                drop = lsw.drop_srcords(array[n], index[r]["tokens"], words.get(r) or [], articles)
                if drop:
                    removed[n] = " ".join(z + ":vad" + (":c" if drop_carried else "") for z in array[n].split()
                                          if int(z.partition(":")[0]) in drop)
                    vals = {c: side[c].get(r, "") for c in side}
                    array[n], vals = lsw.remove_links(array[n], vals, drop)
                    for c, v in vals.items():
                        side[c][r] = v
                    switch_counts["verb_article_drop"] += len(drop)
        if grammar_words:                                # grammar_words: a linked verb takes the grammar words just before it
            for n, r in enumerate(refs):
                array[n], k = lsw.grammar_words_entry(array[n], index[r]["tokens"], words.get(r) or [], iso, word_of, feat)
                switch_counts["grammar_words"] += k
        if reattach:                                     # small_word_reattach: a small word moves to the source word its grammar names
            for n, r in enumerate(refs):
                new, moves, origin = swr.reattach(array[n], index[r]["units"], index[r]["tokens"], [w.lower() for w in words.get(r) or []],
                                                  swr_parts, swr_tab, rules=tuple(reattach))
                if moves:
                    vals = swr.realign(array[n], new, origin, {c: side[c].get(r, "") for c in side})
                    for c, v in vals.items():
                        side[c][r] = v
                    array[n] = new; switch_counts["reattach"] += len(moves)
        vcx_marks = [""] * len(refs) if vc_mark else []
        if verb_complex:                                 # verb_complex: a finite verb's auxiliaries after it join its link
            from lexeme_aligner.small_word_reattach import realign
            for n, r in enumerate(refs):
                w = [w.lower() for w in words.get(r) or []]
                if vc_mark:                              # the language's other editions: the items the rule changes, marked as carried
                    vcx_marks[n] = vcx.mark_entry(array[n], index[r]["tokens"], w, vc_fin, vc_aux)
                new, k = vcx.widen(array[n], index[r]["tokens"], w, vc_fin, vc_aux)
                if new != array[n]:
                    vals = realign(array[n], new, {}, {c: side[c].get(r, "") for c in side})
                    for c, v in vals.items():
                        side[c][r] = v
                    array[n] = new; switch_counts["verb_complex"] += k
            switch_counts["verb_complex_carried_items"] += sum(len(m.split()) for m in vcx_marks)
        if not any(array):
            continue
        book_fp, chapter_fps = tf.usj_fingerprints(usj_path)
        digest = tf.file_hash(book_fp)
        map_lines[book] = tf.map_line(book, book_fp, tf.today(), chapter_fps)
        edir.mkdir(parents=True, exist_ok=True)
        name = f"{book}_{digest}.json"
        (edir / name).write_text(json.dumps(array, ensure_ascii=False) + "\n", encoding="utf-8")
        extra = [layer.get(r, "") for r in refs]
        if any(extra):
            (edir / f"{book}_{digest}.extra.json").write_text(json.dumps(extra, ensure_ascii=False) + "\n", encoding="utf-8")
        meta = {c: [side[c].get(r, "") for r in refs] for c in CHANNELS
                if not (c in ("rend", "pairs", "lexn", "dom") and takedown.rend_scope(tag) == "none")   # `pairs`, `lexn` follow `rend`'s takedown
                and not (c in ("pairs", "lexn", "dom") and llm_cell)}          # a layer is built a book at a time: no edition-wide count
        meta = {c: v for c, v in meta.items() if c not in SPARSE_IF_USED or any(v)}   # every channel; `parts` / `fn` only when used
        if shared_target.enabled(iso, book) and not llm_cell:   # low trust: a function unit's link to a word a content unit also links
            low = [shared_target.low_entry(array[n], index[r]["tokens"], side["parts"].get(r, "")) for n, r in enumerate(refs)]
            if any(low):
                meta[shared_target.CHANNEL] = low
        if any(vcx_marks):
            meta[vcx.MARK_CHANNEL] = vcx_marks
        if any(removed):
            meta[REMOVED_CHANNEL] = removed
        if any(any(v) for v in meta.values()):
            (edir / f"{book}_{digest}.meta.json").write_text(json.dumps(meta, ensure_ascii=False) + "\n", encoding="utf-8")
        written[book] = name
    if map_lines:
        tf.update_map(edir, map_lines)                 # _fingerprints.txt, as compact
    if switch_counts:
        print(f"[part_alignments] {edition}: language switches {dict(switch_counts)} (links)", file=sys.stderr)
    return written


def source_record(spine_db: Path) -> dict:
    con = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
    try:
        meta = dict(con.execute("SELECT key, value FROM spine_meta"))
    finally:
        con.close()
    rec = {"format": FORMAT, "word_parts": json.loads(meta.get("source_parts", "null")),
           "parts_spine": {"base": meta.get("source_parts_base"), "base_content_sha256": meta.get("source_parts_base_content_sha256"),
                           "units": int(meta["words"]) if meta.get("words") else None}}
    nts = json.loads(meta.get("nt_source") or meta.get("source_parts_extra") or "null")
    if nts:                                             # the NT books are another source than the Greek NT
        from lexeme_aligner.hebrew_nt_source import EDITIONS as NT_EDITIONS   # heb_scg -> scg:, heb_mod -> del: (the release's ids)
        ed = str(nts.get("edition", ""))
        prefix = NT_EDITIONS.get(ed, ed.split("_")[-1]) + ":"
        rec["nt_source"] = nts
        rec["id_prefix"] = prefix
        rec["nt_books"] = {
            "units": "level-2 pieces of the release (a stem, an ending); a part the release does not cut is one unit `whole`",
            "tokens": "level-1 parts of the release (a prefixed preposition, the article, the stem); key = the level-1 part id, "
                      f"which is a unit id without its last digit (`{prefix}BBCCCVVVWWWN`: book, chapter, verse and word number are "
                      "the release's own, of the edition's OWN verse: WWW = the tokenizer's 0-based position + 1, position 0 being the "
                      "edition's verse-number token; N = part within the written word)",
            "lexemes": "written in full (`hbo:1121`, `hbo:new-12` for the release's new lexemes)",
            "verse_keys": "the GREEK NT's verse numbers, so the keys equal `_index`'s: an edition verse that is part of a Greek verse "
                          "or shifted against it stands under that Greek verse (verse_keys.tsv lists every such verse). A verse the "
                          "Greek NT lacks (Textus Receptus verses) and an edition verse that holds two Greek verses keep their own number.",
            "target_positions": "an edition's file gives, per key, positions in ONE verse of the translation: the verse paired with that "
                                "key exactly as for the Greek NT. Where a key holds two source verses (verse_keys.tsv) that the translation "
                                "numbers as two verses as well (2CO 13:12-13 and ACT 19:40-41 in the English numbering), only the "
                                "first is paired: the units of the second source verse have no target words there."}
    return rec


def verse_keys(idx_dir: Path, prefix: str) -> list[tuple]:
    """(book, source chapter, source verse, index key) for every source verse standing under a key that is not its own number: read
    from the unit ids, which keep the source edition's own verse."""
    from lexeme_aligner.hebrew_source import BOOK_NUMBERS
    name = {f"{n:02d}": b for b, n in BOOK_NUMBERS.items()}
    rows = []
    for fp in sorted(idx_dir.glob("*_parts.json")):
        for key, verse in json.loads(fp.read_text(encoding="utf-8")).items():
            own = []
            for u in verse["units"]:
                for one in u[0].split("+"):
                    if one.startswith(prefix):
                        d = one[len(prefix):]
                        ref = (name.get(d[:2], d[:2]), int(d[2:5]), int(d[5:8]))
                        if ref not in own:
                            own.append(ref)
            book, cv = key.split(" ")
            kc, kv = (int(x) for x in cv.split(":"))
            if any(r != (book, kc, kv) for r in own):
                rows += [(b, c, v, key, len(own)) for b, c, v in own]
    return rows


_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[1]
# published path -> source: the fold library, the readers, the tokenizer every position refers to (bcv-commons/bibles, CC0), the card
COMPANIONS = {"fold.py": _HERE / "pa_fold.py", "fold.mjs": _HERE / "js" / "pa_fold.mjs",
              "read_verse.py": _HERE / "pa_examples" / "read_verse.py", "read_verse.mjs": _HERE / "pa_examples" / "read_verse.mjs",
              "bcv_tokenize.py": _REPO / "pipeline" / "vendor" / "bibles" / "bcv_tokenize.py",
              "tokenize.js": _REPO / "pipeline" / "vendor" / "bibles" / "js" / "tokenize.js",
              "README.md": _REPO / "publish" / "part-alignments" / "README.md"}


def write_companions(dest: Path) -> list[str]:
    """Copy COMPANIONS into `dest` (skipping a source that is the destination itself, i.e. the card in publish/part-alignments)."""
    done = []
    for name, src in COMPANIONS.items():
        out = dest / name
        if src.exists() and src.resolve() != out.resolve():
            tmp = out.with_name(out.name + ".tmp")
            tmp.write_bytes(src.read_bytes())
            tmp.replace(out)
            done.append(name)
    return done


NUMBERING_KEYS = ("versification", "versification_nt", "versification_ot", "verse_map")


def verse_numbering(tag: str, usj_dir: Path, dest: Path, spine_db: Path, heb=None) -> dict:
    """The manifest keys that say which verse of the edition stands under a key, with compact-alignments' names and meaning:
    `versification` (a bcv-commons/bibles scheme code), `versification_nt` / `versification_ot` (the variants this edition has; the
    latter only when it has one) and `verse_map`, the file under `_index/` that maps every key whose edition verse has another number
    (compact_align.write_verse_map: the same file, name and content). An edition aligned against another NT source has the Greek NT's
    verse numbers as keys but a map of its own (`.._eng+heb_scg.json`, 2026-12-07): that source joins verses the Greek divides (Salkinson's
    JHN 8:1 = Greek 7:53 + 8:1, REV 13:1 = 12:18 + 13:1), and the target verse paired with such a key is the first of the two."""
    from lexeme_aligner.compact_align import write_verse_map
    from lexeme_aligner.hebrew_source import HebrewSource
    from lexeme_aligner.versification import edition_nt_variants, edition_ot_variants, edition_scheme, verse_map_name
    scheme = edition_scheme(tag, str(usj_dir))
    nt, ot = edition_nt_variants(tag, str(usj_dir)) or (), edition_ot_variants(tag, str(usj_dir)) or ()
    source = index_folder(spine_db).removeprefix("_index").removeprefix("-")
    name = verse_map_name(scheme, nt, ot, source)
    write_verse_map(heb or HebrewSource(spine_db=spine_db), scheme, dest / "_index", nt, ot, source)
    return {"versification": scheme, "versification_nt": list(nt), **({"versification_ot": sorted(ot)} if ot else {}), "verse_map": name}


def update_manifest(dest: Path, iso: str, edition: str, entry: dict, spine_db: Path) -> None:
    from lexeme_aligner.manifest_io import update_json
    from lexeme_aligner.usj_source import TOKENIZER_VERSION
    folder = index_folder(spine_db)
    (dest / folder).mkdir(parents=True, exist_ok=True)
    rec = source_record(spine_db)
    (dest / folder / "_source.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if folder != "_index":                              # which source verses stand under another verse's key
        rows = verse_keys(dest / folder, rec["id_prefix"])
        (dest / folder / "verse_keys.tsv").write_text(
            "book\tsource_chapter\tsource_verse\tkey\tsource_verses_under_key\n"
            + "".join(f"{b}\t{c}\t{v}\t{k}\t{n}\n" for b, c, v, k, n in rows), encoding="utf-8")

    def mutate(doc):
        doc["format"] = FORMAT
        doc["layout"] = ("<iso[0]>/<iso>/<edition>[+llm+<name>]/<BOOK>_<fp8>.json (+ .meta.json); <index>/<BOOK>_parts.json, <index> = the "
                         "edition entry's `index` (an edition aligned against another NT source, e.g. _index-heb_scg; its `unit_ids` "
                         "is the prefix of that source's unit ids), else _index")
        doc.setdefault("languages", {}).setdefault(iso, {"editions": {}}).setdefault("editions", {})[edition] = {
            **entry, **({"index": folder, "unit_ids": rec["id_prefix"]} if folder != "_index" else {}), "tokenizer_version": TOKENIZER_VERSION}
    update_json(dest / "manifest.json", mutate)
    write_companions(dest)


def main(argv=None) -> int:
    from lexeme_aligner.compact_align import ALL_BOOKS, METHODS, load_contest_rule
    from lexeme_aligner.config import SPINE_DB
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso", required=True, help="the chain's edition tag (names the align files)")
    ap.add_argument("--publish-iso", required=True)
    ap.add_argument("--usj-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True, help="the parts run's align files")
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--edition", default=None, help="edition id (default: compact's, compact_align.edition_id)")
    ap.add_argument("--sources", type=Path, default=Path("config/sources.json"))
    ap.add_argument("--book", action="append")
    ap.add_argument("--methods", default="spanext," + ",".join(METHODS))
    ap.add_argument("--llm-cell", default=None, help="write the LLM layer from these cells instead (may hold {BOOK})")
    ap.add_argument("--llm-name", default="jev-v4")
    ap.add_argument("--entry-extra", type=Path, default=None,
                    help="JSON object merged into the LLM layer's manifest entry (e.g. `parts`: what the parts channel's part numbers "
                         "refer to, `links_from`: other producers of the links)")
    ap.add_argument("--not-in-statistics-pool", action="store_true",
                    help="mark this edition's manifest entry statistics_pool=false: it is aligned and published like every edition, "
                         "but the pooled datasets and the typology / cross-edition votes do not count it (a near copy of an edition "
                         "already counted; the same flag as compact_align's, read through edition_registry)")
    a = ap.parse_args(argv)
    books = [b.upper() for b in a.book] if a.book else [b for b in ALL_BOOKS if any(a.usj_dir.glob(f"*-{b}.json"))]
    sources = json.loads(a.sources.read_text(encoding="utf-8")) if a.sources.exists() else {}
    if a.edition:
        edition = a.edition
    else:                                                 # compact's edition id, so both datasets name an edition the same way
        from lexeme_aligner.compact_align import edition_id
        edition = edition_id(a.publish_iso, a.iso, sources)
    if a.llm_cell:
        lid = f"{edition}+llm+{a.llm_name}"
        files = {}
        for b in books:                                   # one cell per book
            files.update(write_edition(a.iso, a.publish_iso, a.usj_dir, a.out_dir, a.dest, [b], lid, [f"llm:{a.llm_cell.format(BOOK=b)}"],
                                       SPINE_DB, llm_cell=a.llm_cell))
        entry = {"tag": a.iso, "source": "llm", "name": a.llm_name, "cell": a.llm_cell, "books": files,
                 **verse_numbering(a.iso, a.usj_dir, a.dest, SPINE_DB)}
        if a.entry_extra:
            entry.update(json.loads(a.entry_extra.read_text(encoding="utf-8")))
        update_manifest(a.dest, a.publish_iso, lid, entry, SPINE_DB)
    else:
        methods = [m for m in a.methods.split(",") if m]
        files = write_edition(a.iso, a.publish_iso, a.usj_dir, a.out_dir, a.dest, books, edition, methods, SPINE_DB,
                              contest=load_contest_rule())
        from lexeme_aligner.compact_align import _has_parts_channel
        from lexeme_aligner.hebrew_nt_source import spine_nt_source
        from lexeme_aligner.target_parts import parts_pin
        pin = parts_pin(a.iso)                            # target parts: what the meta `parts` channel's part numbers refer to
        edir = a.dest / a.publish_iso[0] / a.publish_iso / edition
        used = _has_parts_channel({b: edir / f for b, f in files.items()})     # a config entry alone is not a parts run (align-text, words)
        nts = spine_nt_source(SPINE_DB)
        from lexeme_aligner import repeat_repair, shared_target, language_switches as lsw
        on = lambda name: bool(lsw.setting(name, a.publish_iso)) and not a.llm_cell
        carried = lambda name: lsw.carried_note(name, a.publish_iso, edition)
        entry = {"tag": a.iso, "methods": methods, "books": files, "source": sources.get(a.iso, {}),   # the text's licence pointer
                 **({"repeat_repair": repeat_repair.RULE} if repeat_repair.enabled() else {}),
                 **({"shared_target_low": shared_target.RULE + ("" if lsw.setting("shared_target_low", a.publish_iso) != "nt" else "; New Testament only")}
                    if any(shared_target.enabled(a.publish_iso, b) for b in files) and not a.llm_cell else {}),
                 **({"grammar_words": lsw.GRAMMAR_WORDS_RULE + carried("grammar_words")} if on("grammar_words") else {}),
                 **({"verb_article_drop": lsw.ARTICLE_RULE + "; each removed link is kept in the meta channel `removed`"
                     + carried("verb_article_drop")} if on("verb_article_drop") else {}),
                 **({"reattach": __import__("lexeme_aligner.small_word_reattach", fromlist=["RULE"]).RULE.format(
                     rules=", ".join(lsw.setting("reattach", a.publish_iso))) + carried("reattach")} if on("reattach") else {}),
                 **({"verb_complex": __import__("lexeme_aligner.verb_complex", fromlist=["RULE"]).RULE} if on("verb_complex")
                    and edition in lsw.measured_on("verb_complex", a.publish_iso) else {}),
                 **({"verb_complex": __import__("lexeme_aligner.verb_complex", fromlist=["CARRIED_RULE"]).CARRIED_RULE.format(
                     measured=", ".join(lsw.measured_on("verb_complex", a.publish_iso)))} if on("verb_complex")
                    and edition not in lsw.measured_on("verb_complex", a.publish_iso) else {}),
                 **({"parts": pin} if pin and used else {}), **({"nt_source": nts} if nts else {}),
                 **verse_numbering(a.iso, a.usj_dir, a.dest, SPINE_DB)}
        if a.not_in_statistics_pool:
            entry["statistics_pool"] = False
        if a.entry_extra:                                 # align-text --split: the split's pin (not in config/target_parts.json)
            entry.update(json.loads(a.entry_extra.read_text(encoding="utf-8")))
        update_manifest(a.dest, a.publish_iso, edition, entry, SPINE_DB)
        from lexeme_aligner import language_steps                 # the language's steps on a built edition (kind marks, trust channel)
        if language_steps.at_build():                             # off (ALIGNER_AFTER_BUILD=0) inside a several-run build: align-text
            done = language_steps.after_build(a.dest, a.publish_iso, edition, a.usj_dir, SPINE_DB)   # runs them after the runs merge
            if done:
                print(f"[part_alignments] {edition}: language steps {json.dumps(done)}", file=sys.stderr)
    print(json.dumps({"edition": edition, "books": len(files)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
