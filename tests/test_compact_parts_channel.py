"""compact meta `parts` channel (2026-10-28, option A): part numbers of the edition's pinned analysis, no part text."""
import json

from lexeme_aligner import compact_align as ca, target_parts as tp


def test_encode_parts_maps_to_raw_tokens_and_keeps_whole_tokens_bare():
    raw = [0, 1, 2, 5, 6]                                  # clean token -> raw token (a strip rule moved two tokens)
    assert ca._encode_parts([[4, None], [3, 2], [3, 0]], raw) == "5.0,5.2,6"


def test_encode_parts_none_when_nothing_went_through_a_part():
    assert ca._encode_parts(None, [0]) is None
    assert ca._encode_parts([[0, None], [1, None]], [0, 1]) is None
    assert ca._encode_parts([[7, 1]], [0, 1]) is None      # a token that does not map to raw text


def test_parts_is_a_sidecar_channel():
    assert "parts" in ca.SIDECAR_CHANNELS


def test_parts_pin_leaves_out_a_local_file(tmp_path):
    cfg = tmp_path / "target_parts.json"
    cfg.write_text(json.dumps({
        "hub": {"dataset": "d", "revision": "v1", "file": "f.parquet", "sha256": "abc", "min_p_split": 0.9},
        "loc": {"chain": False, "format": "bcv-split", "local": "x/words.parquet", "sha256": "def",
                "segmenter": {"revision": "r"}, "numbering": "list index"}}))
    assert tp.parts_pin("hub", cfg) == {"dataset": "d", "revision": "v1", "file": "f.parquet", "sha256": "abc"}
    assert tp.parts_pin("loc", cfg) == {"format": "bcv-split", "segmenter": {"revision": "r"}, "numbering": "list index"}
    assert tp.parts_pin("none", cfg) is None
    assert tp.for_edition("loc", cfg) is None              # chain: false -> the chain keeps whole words


def test_marked_edition_inserts_the_mark_after_the_iso():
    import pytest
    assert ca.marked_edition("kvg_wbt", "kvg", "m") == "kvg-m_wbt"
    assert ca.marked_edition("eng_BSB", "eng", "m") == "eng-m_BSB"
    assert ca.marked_edition("heb", "heb", "m") == "heb-m"
    with pytest.raises(ValueError):
        ca.marked_edition("kvg_wbt", "kvg", "q")
    with pytest.raises(ValueError):
        ca.marked_edition("BSB", "eng", "m")


def test_unmarked_edition_strips_only_a_known_mark():
    from lexeme_aligner.compact_align import unmarked_edition
    assert unmarked_edition("kvg-m_wbt") == "kvg_wbt"
    assert unmarked_edition("kvg_wbt") == "kvg_wbt"
    assert unmarked_edition("kvg-x_wbt") == "kvg-x_wbt"
    assert unmarked_edition("HEBM95") == "HEBM95"


def test_pair_key_is_the_linked_parts_letters_or_the_rendering():
    toks = ["Wa", "na", "wa", "Israeli"]
    assert ca.pair_key("Sem", toks, [0]) == "\x00sem"                        # through a part: the part, in a key space of its own
    assert ca.pair_key(None, toks, [1, 3], frozenset({"na"})) == "israeli"    # whole words: the rendering as `rend` defines it
    assert ca.pair_key(None, toks, [1], frozenset({"na"})) == "na"            # nothing but stopwords: kept


def test_pair_counts_are_per_lexeme_and_target_over_the_build_and_zero_where_withheld():
    keys = {"GEN 1:1": [("H1", "a"), ("H2", "a"), None], "GEN 1:2": [("H1", "a"), ("H1", "b")], "GEN 1:3": []}
    assert ca.pair_counts(keys) == {"GEN 1:1": "2 1 0", "GEN 1:2": "2 1", "GEN 1:3": ""}


def test_pairs_is_a_part_alignments_channel_only():
    from lexeme_aligner import part_alignments as pa
    assert "pairs" in pa.CHANNELS and "pairs" not in ca.SIDECAR_CHANNELS and "pairs" not in pa.SPARSE_IF_USED


def test_aramaic_bridge_keys_come_from_the_config_and_an_experiment_can_switch_them(tmp_path):
    import hashlib
    import pytest
    from lexeme_aligner import nt_bridge as nb
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "words.parquet").write_bytes(b"x")
    cfg = {"aramaic": {"enabled": True, "mode": "list", "dir": "unused", "sha256": {"data/words.parquet": hashlib.sha256(b"x").hexdigest()}}}
    assert nb.aramaic_setting(cfg, {"ALIGNER_NT_BRIDGE_ARAMAIC_DIR": str(tmp_path)}) == ("list", tmp_path)
    assert nb.aramaic_setting(cfg, {"ALIGNER_NT_BRIDGE_ARAMAIC": "off"}) is None
    assert nb.aramaic_setting(cfg, {"ALIGNER_NT_BRIDGE_ARAMAIC": "cognate", "ALIGNER_NT_BRIDGE_ARAMAIC_DIR": "d"})[0] == "cognate"
    assert nb.aramaic_setting({"aramaic": {"enabled": False}}, {}) is None and nb.aramaic_setting({}, {}) is None
    (tmp_path / "data" / "words.parquet").write_bytes(b"y")                       # not the pinned file: the run stops
    with pytest.raises(SystemExit):
        nb.aramaic_setting(cfg, {"ALIGNER_NT_BRIDGE_ARAMAIC_DIR": str(tmp_path)})


def test_lexn_and_dom_channels_from_the_pair_keys():
    keys = {"GEN 1:1": [("H1", "a"), ("H2", "a"), None], "GEN 1:2": [("H1", "a"), ("H1", "b")], "GEN 1:3": [("H1", "a")]}
    assert ca.lexeme_counts(keys) == {"GEN 1:1": "4 1 0", "GEN 1:2": "4 4", "GEN 1:3": "4"}
    # H1 -> a: 3 of 4 links, dominant; H1 -> b: once; H2 -> a: once (a lexeme's only pair is not dominant below two links)
    assert ca.dominant_flags(keys) == {"GEN 1:1": "1 0 0", "GEN 1:2": "1 0", "GEN 1:3": "1"}
    assert ca.dominant_flags(keys, min_links=4) == {"GEN 1:1": "0 0 0", "GEN 1:2": "0 0", "GEN 1:3": "0"}
    assert ca.dominant_flags(keys, min_share=0.8) == {"GEN 1:1": "0 0 0", "GEN 1:2": "0 0", "GEN 1:3": "0"}


def test_pair_trust_thresholds_come_from_the_family_file(monkeypatch):
    from lexeme_aligner import split_gen
    monkeypatch.setattr(split_gen, "family_of", lambda iso: "bantu" if iso == "swh" else None)
    assert ca.pair_trust("swh") == {"min_links": 2, "min_share": 0.5}
    assert ca.pair_trust("xyz") == ca.PAIR_TRUST_DEFAULT and ca.pair_trust(None) == ca.PAIR_TRUST_DEFAULT


def test_lexn_and_dom_are_part_alignments_channels():
    from lexeme_aligner import part_alignments as pa
    assert "lexn" in pa.CHANNELS and "dom" in pa.CHANNELS
    assert "lexn" not in ca.SIDECAR_CHANNELS and "dom" not in ca.SIDECAR_CHANNELS


def test_trust_lexeme_keys_by_concept_where_labelled(tmp_path, monkeypatch):
    import pyarrow as pa, pyarrow.parquet as pq
    from lexeme_aligner import compact_align as ca
    fp = tmp_path / "labels.parquet"
    pq.write_table(pa.table({"part_id": ["scg:1", "scg:2"], "concept": ["H4428.1", None], "confidence": [0.9, 0.1]}), fp)
    monkeypatch.setenv(ca.CONCEPTS_ENV, str(fp))
    con = ca.load_concepts()
    assert con == {"scg:1": "H4428.1"}
    assert ca.trust_lexeme("H4428", ["scg:1"], con) == "H4428#H4428.1"
    assert ca.trust_lexeme("H4428", ["scg:2"], con) == "H4428"
    assert ca.trust_lexeme("H4428", [], con) == "H4428"
    # two concepts of one lexeme are two lexemes for dom: each rendering dominant in its own concept
    keys = {"v": [("H1#a", "x"), ("H1#a", "x"), ("H1#b", "y"), ("H1#b", "y"), ("H1#b", "y")]}
    assert ca.dominant_flags(keys)["v"] == "1 1 1 1 1"
    assert ca.dominant_flags({"v": [(k[0].split("#")[0], k[1]) for k in keys["v"]]})["v"] == "0 0 1 1 1"
