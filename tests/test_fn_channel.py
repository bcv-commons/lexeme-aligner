import json

from lexeme_aligner.compact_align import _merged_pairs


def _w(d, m, pairs):
    (d / f"align_{m}_xx_t_RUT.jsonl").write_text(json.dumps({"chapter": 1, "verse": 1, "pairs": pairs}) + "\n", encoding="utf-8")


def test_fn_flag_agreed_differed_filled(tmp_path):
    _w(tmp_path, "eflomal", [{"h_idx": 0, "t_idx": [0], "target": "a"}, {"h_idx": 1, "t_idx": [1], "target": "b"}])
    _w(tmp_path, "fnrule", [{"h_idx": 0, "t_idx": [0], "target": "a", "prior": "window"},
                            {"h_idx": 1, "t_idx": [2], "target": "c", "prior": "window"},
                            {"h_idx": 2, "t_idx": [3], "target": "d", "prior": "window"}])
    v = _merged_pairs("xx_t", "RUT", tmp_path, ("eflomal", "fnrule"), None)[(1, 1)]
    assert (v[0]["fn"], v[1]["fn"], v[2]["fn"]) == ("a", "d", "f")
    assert v[0]["char"] != "w" and v[1]["char"] == "w" and v[1]["alt"]["t_idx"] == [1]
