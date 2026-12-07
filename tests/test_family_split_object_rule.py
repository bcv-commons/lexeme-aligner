from lexeme_aligner.family_split.bantu import object_rule as R


def test_object_rule_frozen_cases():
    sm = ["a", "ba", "tu", "wa"]
    W = {
        "abaakulaba": [["a", "v.subject"], ["ba", "v.tam"], ["a", "v.tam"], ["ku", "v.tam"], ["lab", "v.root"], ["a", "v.final"]],
        "abulaba": [["a", "v.subject"], ["ba", "v.tam"], ["bul", "v.root"], ["a", "v.final"]],
        "anapenda": [["a", "v.subject"], ["na", "v.tam"], ["pend", "v.root"], ["a", "v.final"]],
        "anakupenda": [["a", "v.subject"], ["na", "v.tam"], ["ku", "v.tam"], ["pend", "v.root"], ["a", "v.final"]],
        "anatupenda": [["a", "v.subject"], ["na", "v.tam"], ["tu", "v.tam"], ["pend", "v.root"], ["a", "v.final"]],
        "anawapenda": [["a", "v.subject"], ["na", "v.tam"], ["wa", "v.tam"], ["pend", "v.root"], ["a", "v.final"]],
        "mtu": [["m", "n.class"], ["tu", "n.stem"]],
    }
    out, rep = R.apply(W, sm)
    assert out["abaakulaba"][0][1] == "v.rel" and out["abaakulaba"][1][1] == "v.subject" and out["abaakulaba"][3][1] == "v.object"
    assert out["anapenda"][1][1] == "v.tam"                      # na: a first tense place before another place -> stays tense
    assert out["anakupenda"][2][1] == "v.object" and out["anatupenda"][2][1] == "v.object"
    assert out["mtu"] is W["mtu"] and W["abaakulaba"][3][1] == "v.tam"   # nouns untouched; the input is not changed
    assert [t for t, _l in out["abaakulaba"]] == [t for t, _l in W["abaakulaba"]]   # labels only
    assert rep["rule"] == R.NAME


def test_object_rule_off_by_default(monkeypatch):
    monkeypatch.delenv("FAMILY_SPLIT_OBJECT_RULE", raising=False)
    assert not R.on()
    monkeypatch.setenv("FAMILY_SPLIT_OBJECT_RULE", "1")
    assert R.on()


def test_relabeller_takes_a_cut_marked_off(tmp_path):
    import gzip, json
    src, dst = tmp_path / "a.split.json.gz", tmp_path / "b.split.json.gz"
    w = {"anakupenda": [["a", "v.subject"], ["na", "v.tam"], ["ku", "v.tam"], ["pend", "v.root"], ["a", "v.final"]]}
    with gzip.open(src, "wt", encoding="utf-8") as f:
        json.dump({"stats": {"subject_forms": ["a"], "object_rule": "off"}, "words": w}, f)
    R.main([str(src), str(dst)])
    d = json.load(gzip.open(dst, "rt", encoding="utf-8"))
    assert d["stats"]["object_rule"]["rule"] == R.NAME
    import pytest
    with pytest.raises(SystemExit):
        R.main([str(dst), str(tmp_path / "c.split.json.gz")])
