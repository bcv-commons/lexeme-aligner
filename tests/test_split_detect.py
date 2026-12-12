import json

from lexeme_aligner import split_detect as SD
from lexeme_aligner import split_gen as SG
from lexeme_aligner import target_parts as TP


def test_family_detection_uses_the_glottolog_classification():
    assert SG.family_of("zin") == "bantu" and SG.family_of("swh") == "bantu"
    assert SG.family_of("yor") is None            # Atlantic-Congo but not Narrow Bantu
    assert SG.family_of("kbq") == "tng" and SG.family_of("eng") is None


def _setup(tmp_path, monkeypatch, entries):
    cfg = tmp_path / "config" / "target_parts.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps(entries), encoding="utf-8")
    monkeypatch.setattr(SD, "CONFIG", cfg)
    monkeypatch.setattr(SD, "REPO", tmp_path)
    return cfg


def test_hand_entries_are_never_touched(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"zin_wbt": {"chain": True, "dataset": "bcv-commons/language-analysis"}})
    assert "hand-made" in SD.decide_skip("zin_wbt", "zin", force=True, stale=False)


def test_write_entry_and_the_chain_reads_it(tmp_path, monkeypatch):
    cfg = _setup(tmp_path, monkeypatch, {"heb_scg": {"dataset": "x"}})
    split = tmp_path / "pipeline/generated-splits/ab_x/split/words.parquet"
    split.parent.mkdir(parents=True)
    split.write_bytes(b"parquet bytes")
    info = {"family": "bantu", "template": "config/split_families/bantu.json", "template_sha256": "f" * 64, "split_gen": "0.1",
            "split_detect": SD.VERSION}
    res = {"checked": "2026-11-28", "verdict": "split", "delta": {"content_stable": 0.01}, "figures": {}, "thresholds": {},
           "books": "MRK", "runs": 2}
    SD.write_entry("ab_x", "abc", res, split, info)
    d = json.loads(cfg.read_text(encoding="utf-8"))
    e = d["ab_x"]
    assert e["source"] == SD.SOURCE and e["chain"] is True and e["local"] == "pipeline/generated-splits/ab_x/split/words.parquet"
    assert d["heb_scg"] == {"dataset": "x"}
    monkeypatch.setattr(TP, "__file__", str(tmp_path / "pipeline/lexeme_aligner/target_parts.py"))
    local, entry = TP.for_edition("ab_x", config=cfg)
    assert local == split and entry["sha256"] == e["sha256"]
    SD.write_entry("ab_x", "abc", res | {"verdict": "words"}, split, info)
    assert json.loads(cfg.read_text(encoding="utf-8"))["ab_x"]["chain"] is False
    assert TP.for_edition("ab_x", config=cfg) is None       # chain false: the chain keeps whole words


def test_build_lineage(tmp_path):
    (tmp_path / "languages.csv").write_text("ID,Name,Macroarea,Latitude,Longitude,Glottocode,ISO639P3code,Level,Countries,Family_ID,"
                                            "Language_ID,Closest_ISO369P3code,First_Year_Of_Documentation,Last_Year_Of_Documentation,"
                                            "Is_Isolate\nzinz1238,Zinza,,,,zinz1238,zin,language,,atla1278,,,,,\n"
                                            "narr1281,Narrow Bantu,,,,narr1281,,family,,atla1278,,,,,\n", encoding="utf-8")
    (tmp_path / "values.csv").write_text("ID,Language_ID,Parameter_ID,Value,Code_ID,Comment,Source,codeReference\n"
                                         "zinz1238-classification,zinz1238,classification,atla1278/narr1281,,,,\n", encoding="utf-8")
    assert SG.build_lineage(tmp_path / "languages.csv", tmp_path / "values.csv", tmp_path / "lin.tsv") == 1
    import os
    os.environ["ALIGNER_GLOTTOLOG_LINEAGE"] = str(tmp_path / "lin.tsv")
    try:
        assert SG.lineage_of("zin") == ["atla1278", "narr1281"] and SG.family_of("zin") == "bantu" and SG.lineage_of("xyz") == []
    finally:
        del os.environ["ALIGNER_GLOTTOLOG_LINEAGE"]


def test_recheck_reruns_split_verdicts_made_on_other_source_units(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"ab_x": {"source": SD.SOURCE, "split_check": {"verdict": "split"}},
                                   "ab_y": {"source": SD.SOURCE, "split_check": {"verdict": "words"}},
                                   "ab_z": {"source": SD.SOURCE, "split_check": {"verdict": "split", "source_parts": True}}})
    monkeypatch.setattr(SG, "family_of", lambda iso: "bantu")
    monkeypatch.setattr(SD, "USJ_CACHE", tmp_path)
    for t in ("ab_x", "ab_y", "ab_z"):
        (tmp_path / f"usj-{t}").mkdir()
        (tmp_path / f"usj-{t}" / "41-MRK.json").write_text("{}")
    assert SD.decide_skip("ab_x", "swh", False, False, {"split"}, True) is None
    assert "already checked" in SD.decide_skip("ab_y", "swh", False, False, {"split"}, True)
    assert "already checked" in SD.decide_skip("ab_z", "swh", False, False, {"split"}, True)
    assert "already checked" in SD.decide_skip("ab_x", "swh", False, False, None, True)


def test_check_runs_use_an_iso_prefixed_id_when_the_edition_lacks_it():
    from lexeme_aligner.target_split_check import run_id
    assert run_id("swh_ulb", "swh") == "swh_ulb" and run_id("SWHulb", "swh") == "SWHulb"
    assert run_id("matumbi", "mgw") == "mgw_matumbi"


def test_generator_record_names_split_gen_file_sum():
    """research's condition (2026-12-12): a generated cut names split_gen's file sum beside its version."""
    import hashlib
    from lexeme_aligner import split_detect, split_gen
    info = split_detect.template_info("bantu")
    assert info["split_gen"] == split_gen.VERSION
    assert info["split_gen_sum"] == hashlib.sha256(open(split_gen.__file__, "rb").read()).hexdigest()[:12]
