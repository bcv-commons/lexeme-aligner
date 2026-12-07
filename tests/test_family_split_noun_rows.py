from lexeme_aligner.family_split.bantu import noun_rows as N


def test_rows_fill_only_a_gap_and_need_a_recurring_stem(tmp_path):
    t = tmp_path / "classes.tsv"
    t.write_text("class\trole\tform\n1\tnoun\to-mu-\n", encoding="utf-8")
    spec = {"names": [{"kind": "n.class", "form": "mu", "class": 1, "augment": "o", "where": "before consonant"},
                      {"kind": "n.class", "form": "bu", "class": 14, "augment": "o", "where": "before consonant"},
                      {"kind": "n.class", "form": "lu", "class": 11, "augment": "o", "where": "before consonant"}]}
    out = {"obulami": [["obulami", "whole"]], "omulami": [["omulami", "whole"]], "obuzigo": [["obuzigo", "whole"]],
           "omukama": [["omukama", "whole"]]}
    out, r = N.apply(out, spec, t)
    assert out["obulami"] == [["o", "n.augment"], ["bu", "n.class"], ["lami", "n.stem"]]   # class 14 is a gap; lami recurs after mu
    assert out["obuzigo"] == [["obuzigo", "whole"]]                                       # zigo seen nowhere else
    assert out["omukama"] == [["omukama", "whole"]]                                       # class 1 is learned: no override
    assert r["types"] == 1 and r["cuts"][0]["row_class"] == 14


def test_a_verb_stem_is_an_infinitive_under_15_and_left_alone_elsewhere(tmp_path):
    t = tmp_path / "classes.tsv"
    t.write_text("class\trole\tform\n", encoding="utf-8")
    spec = {"names": [{"kind": "n.class", "form": "ku", "class": 15, "where": "before consonant"},
                      {"kind": "n.class", "form": "tu", "class": 13, "where": "before consonant"},
                      {"kind": "n.class", "form": "ka", "class": 12, "where": "before consonant"},
                      {"kind": "v.final", "form": "a"}, {"kind": "v.final", "form": "e"}]}
    out = {"kubona": [["kubona", "whole"]], "tubone": [["tubone", "whole"]], "kabone": [["kabone", "whole"]],
           "abona": [["a", "v.subject"], ["bon", "v.root"], ["a", "v.final"]]}
    out, r = N.apply(out, spec, t)
    assert out["kubona"] == [["ku", "v.inf"], ["bona", "v.stem"]]
    assert out["tubone"] == [["tubone", "whole"]]
    assert r["cuts"][0]["as"] == "infinitive"
