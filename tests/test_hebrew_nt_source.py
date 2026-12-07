from pathlib import Path

from lexeme_aligner import align_text
from lexeme_aligner import fetch_inputs as fi
from lexeme_aligner import hebrew_nt_source as HNS
from lexeme_aligner.compact_align import marked_edition, unmarked_edition
from lexeme_aligner.source_parts import carrier_index


def test_marks_combine_and_unmark():
    assert marked_edition("swh_ulb", "swh", "h") == "swh-h_ulb"
    assert marked_edition("swh-h_ulb", "swh", "m") == "swh-hm_ulb" == marked_edition("swh_ulb", "swh", "mh")
    assert marked_edition("kvg-m_wbt", "kvg", "m") == "kvg-m_wbt"
    assert unmarked_edition("swh-hm_ulb") == "swh_ulb" and unmarked_edition("kvg-m_wbt") == "kvg_wbt"


def test_strong_int():
    assert HNS.strong_int("1886a", "hbo:1886a") == 1886 and HNS.strong_int("0430", "hbo:0430") == 430
    assert HNS.strong_int(None, "hbo:new-12") == 900012 and HNS.strong_int("", "hbo:x") is None


def _w(wid, b, c, v, pos):
    return {"id": wid, "book": b, "chapter": c, "verse": v, "position": pos}


def _p(pid, wid, n, text, cls, lex, strong):
    return {"part_id": pid, "word_id": wid, "n": n, "text": text, "class": cls, "lexeme": lex, "strong": strong, "lemma": text}


def test_nt_rows_join_gal_4_27_and_assimilated_articles():
    words = {"a": _w("a", "GAL", 4, 27, 1), "b": _w("b", "GAL", 4, 28, 1), "c": _w("c", "GAL", 4, 28, 2)}
    lvl1 = [_p("b1", "b", 1, "רָנִּי", "verb", "hbo:7442", "7442"), _p("a1", "a", 1, "כִּי", "cj", "hbo:3588a", "3588a"),
            _p("c1", "c", 1, "בַּ", "prep", "hbo:0871a", "0871a"), _p("c2", "c", 2, "", "art", "hbo:1886a", "1886a"),
            _p("c3", "c", 3, "עִיר", "noun", "hbo:5892", "5892")]
    cols = ["book", "chapter", "verse", "idx", "key", "surface", "lexeme", "strong", "lemma", "is_content", "morph", "gloss", "role",
            "is_superscription", "head_idx"]
    rows, assim, stats = HNS.nt_rows(words, lvl1, cols)
    assert [(r["verse"], r["idx"], r["key"]) for r in rows] == [(28, 0, "a1"), (28, 1, "b1"), (28, 2, "c1"), (28, 3, "c3")]
    assert [r["is_content"] for r in rows] == [0, 1, 0, 1] and assim == [("GAL", 4, 28, 2)]
    assert stats["renumbered_verse_parts"] == 1
    # Greek verse numbers (the default build): the inquit and the quotation both go under the Greek 4:27
    rows, assim, stats = HNS.nt_rows(words, lvl1, cols, {("GAL", 4, 27): ("GAL", 4, 27), ("GAL", 4, 28): ("GAL", 4, 27)})
    assert [(r["verse"], r["idx"], r["key"]) for r in rows] == [(27, 0, "a1"), (27, 1, "b1"), (27, 2, "c1"), (27, 3, "c3")]
    assert assim == [("GAL", 4, 27, 2)]


def test_greek_keys_from_the_verse_map(tmp_path):
    d = tmp_path / "heb_scg"
    d.mkdir()
    (d / "verse_map.tsv").write_text("book\tchapter\tverse\tgreek_verses\tkind\tnote\n"
                                     "GAL\t4\t27\tGAL 4:27\tsplit\t\nGAL\t4\t28\tGAL 4:27\tshifted\t\nGAL\t4\t29\tGAL 4:28\tshifted\t\n"
                                     "JHN\t8\t1\tJHN 7:53 JHN 8:1\tjoined\t\nMAT\t17\t21\t\tno_greek\t\n", encoding="utf-8")
    assert HNS.greek_keys(tmp_path, "heb_scg") == {("GAL", 4, 28): ("GAL", 4, 27), ("GAL", 4, 29): ("GAL", 4, 28)}


def test_carrier_flag_wins_over_kind():
    ps = [{"kind": "stem", "carrier": False, "part_id": "x1"}, {"kind": "stem", "carrier": True, "part_id": "x2"}]
    assert carrier_index(ps) == 1


def test_nt_source_files_only_on_request():
    lst = fi.load_list()
    names = lambda ws: {w["name"] for w in ws}
    assert not any(n.startswith("hebrew_nt_source") for n in names(fi.wanted(lst, [], jev=False)))
    got = names(fi.wanted(lst, [], jev=False, nt_source="heb_scg"))
    assert {"hebrew_nt_source_heb_scg_words", "hebrew_nt_source_heb_scg_parts"} <= got


def test_plan_marks_the_edition_h(tmp_path):
    steps = align_text.plan(tmp_path / "usj", "swh_bib", "swh", tmp_path, "--nt", False, None, None, None, tmp_path / "w.db", mark="h")
    for name in ("part-alignments", "compact"):
        cmd = dict((s[0], s) for s in steps)[name][1]
        assert cmd[cmd.index("--edition") + 1] == "swh-h_bib"
    parts = align_text.plan_parts(tmp_path / "usj", "swh_bib", "swh", tmp_path, "--nt", False, None, tmp_path / "s.parquet",
                                  word_spine=tmp_path / "w.db", mark="h")
    pa = dict((s[0], s) for s in parts)["part-alignments"][1]
    assert pa[pa.index("--edition") + 1] == "swh-hm_bib"


def test_grc_needs_no_spines():
    assert align_text.nt_source_env("grc", None) == ({}, {"used": "grc", "what": "Greek NT (MACULA Nestle 1904)"})


def test_each_hebrew_nt_edition_has_its_own_pin():
    from lexeme_aligner import hebrew_nt_source as HNS
    assert set(HNS.EDITIONS) == set(HNS.PINS) == {"heb_scg", "heb_mod"}
    assert HNS.pin_of("heb_scg") is HNS.PIN and HNS.pin_of("heb_scg")["tag"] == "v0.6"
    assert HNS.pin_of("heb_mod")["revision"] == HNS.PIN["revision"] and HNS.pin_of("heb_mod")["part_ids"] != HNS.PIN["part_ids"]
    import pytest
    with pytest.raises(SystemExit):
        HNS.pin_of("heb_xyz")


def test_unit_id_prefix_is_the_releases_own(tmp_path):
    import json, sqlite3
    from lexeme_aligner import part_alignments as pa
    for ed, want in (("heb_scg", "scg:"), ("heb_mod", "del:")):
        db = tmp_path / f"{ed}.db"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE spine_meta (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("INSERT INTO spine_meta VALUES ('nt_source', ?)", (json.dumps({"edition": ed}),))
        con.commit(); con.close()
        assert pa.source_record(db)["id_prefix"] == want


def test_a_local_tag_is_opt_in(monkeypatch):
    from lexeme_aligner import hebrew_nt_source as HNS
    import pytest
    monkeypatch.delenv("ALIGNER_NT_SOURCE_TAG", raising=False)
    assert HNS.pin_of("heb_scg")["tag"] == "v0.6"
    monkeypatch.setenv("ALIGNER_NT_SOURCE_TAG", "v0.4-local")
    assert HNS.pin_of("heb_scg")["tag"] == "v0.4-local" and HNS.pin_of("heb_mod")["tag"] == "v0.4-local"
    monkeypatch.setenv("ALIGNER_NT_SOURCE_TAG", "v0.4")
    assert HNS.pin_of("heb_scg")["revision"].startswith("9100bf8e") and HNS.pin_of("heb_scg")["revision"] != HNS.PIN["revision"]
    monkeypatch.setenv("ALIGNER_NT_SOURCE_TAG", "v9")
    with pytest.raises(SystemExit):
        HNS.pin_of("heb_scg")
