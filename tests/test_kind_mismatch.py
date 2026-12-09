"""kind_mismatch: the per-verse decision and the removal that keeps every meta channel in step."""
import pytest

from lexeme_aligner import kind_mismatch as km

CUT = {"alisema": [["a", "v.subject"], ["li", "v.tam"], ["sem", "v.root"], ["a", "v.final"]], "neno": [["neno", "n.stem"]], "na": [["na", "whole"]],
       "kusema": [["ku", "v.inf"], ["sem", "v.root"], ["a", "v.final"]]}
HEB = {"100": ("verb", "qatal"), "200": ("noun", None), "300": ("verb", "infinitive construct")}
TOK = [["scg:1001", "hbo:1", 1, 0], ["scg:2001", "hbo:2", 1, 1], ["scg:3001", "hbo:3", 1, 2], ["scg:4001", "hbo:4", 0, 3]]


def test_kinds():
    assert km.target_kind(CUT["alisema"]) == "finite verb" and km.target_kind(CUT["neno"]) == "noun"
    assert km.target_kind(CUT["na"]) == "whole word" and km.target_kind(CUT["kusema"]) == "infinitive" and km.target_kind([]) == "not in the cut"
    assert km.hebrew_kind("verb", "qatal") == "finite verb" and km.hebrew_kind("verb", "participle active") is None and km.hebrew_kind("noun", None) == "noun"


def test_decide_drops_weak_and_marks_strong():
    words = ["neno", "alisema", "na", "kusema"]
    # verb -> noun (2 runs): drop; noun -> finite verb (3 runs): mark; infinitive -> whole word: not judged; function unit: not judged
    drop, mark = km.decide("0:0 1:1 2:2 3:2", "2331", TOK, words, CUT, HEB)
    assert drop == {0} and mark == {1}
    assert km.decide("0:1 1:0", "11", TOK, words, CUT, HEB) == (set(), set())          # matching kinds
    assert km.decide("0:0,1", "1", TOK, words, CUT, HEB) == (set(), set())             # one of the entry's words matches
    assert km.decide("0:9", "1", TOK, words, CUT, HEB) == (set(), set())               # position outside the verse
    assert km.decide("0:0", "", TOK, words, CUT, HEB) == (set(), set())                # no run counts: nothing


def test_remove_keeps_channels_in_step():
    entry, meta = km.remove("0:0 1:1 2:2", {"method": "abc", "conf": "123", "runs": "231", "rend": "x y z", "pairs": "", "parts": "0:0.1 2:2.0", "bonus": "5"}, {0})
    assert entry == "1:1 2:2" and meta == {"method": "bc", "conf": "23", "runs": "31", "rend": "y z", "pairs": "", "parts": "2:2.0", "bonus": "5"}
    with pytest.raises(SystemExit):
        km.remove("0:0", {"strange": "x"}, {0})


def test_enabled_per_language_and_edition(monkeypatch):
    assert km.enabled("swh", "swh-hm_ulb") == "drop+mark" and km.enabled("swh", "swh_ulb") is None and km.enabled("nde", "nde-hm_bib") is None
    monkeypatch.setenv("ALIGNER_KIND_MISMATCH", "0")
    assert km.enabled("swh", "swh-hm_ulb") is None
