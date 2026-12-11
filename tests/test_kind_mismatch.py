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


def test_enabled_per_language(monkeypatch):
    # owner 2026-12-11: the switch holds for every edition and source route of its language
    assert km.enabled("swh", "swh-hm_ulb") == "drop+mark" and km.enabled("swh", "swh_ulb") == "drop+mark" and km.enabled("nde", "nde-hm_bib") is None
    monkeypatch.setenv("ALIGNER_KIND_MISMATCH", "0")
    assert km.enabled("swh", "swh-hm_ulb") is None


def test_source_kinds_as_a_function_and_the_removed_record():
    # another source route gives the kinds as a function of the token key
    look = lambda key: {"scg:1001": ("verb", "qatal"), "scg:2001": ("noun", None)}.get(key, (None, None))
    assert km.decide("0:0 1:1", "23", TOK, ["neno", "alisema"], CUT, look) == ({0}, {1})
    # the record of removed links is not a value of the entry's items: it stays as it is
    entry, meta = km.remove("0:0 1:1", {"method": "ab", "removed": "7:3:vad", "vcx": "0 1"}, {0})
    assert entry == "1:1" and meta == {"method": "b", "removed": "7:3:vad", "vcx": "1"}


def _edition(tmp_path, runs):
    """A one-book Swahili edition on the Hebrew Bible route (GEN 1:1), linking the verb to a noun and the noun to a finite verb."""
    import gzip, json
    root = tmp_path / "pa"; edir = root / "s" / "swh" / "swh_t"; edir.mkdir(parents=True); (root / "_index").mkdir()
    index = {"GEN 1:1": {"units": [], "tokens": [["010010010021", "1254", 1, 0], ["010010010031", "0430", 1, 1], ["010010010012", "7225", 1, 2]]}}
    (root / "_index" / "GEN_parts.json").write_text(json.dumps(index), encoding="utf-8")
    (edir / "GEN_aaaaaaaa.json").write_text(json.dumps(["0:0 1:1 2:0"]), encoding="utf-8")
    (edir / "GEN_aaaaaaaa.meta.json").write_text(json.dumps({"method": ["eee"], "conf": ["111"], **({"runs": ["231"]} if runs == 3 else {})}), encoding="utf-8")
    man = {"languages": {"swh": {"editions": {"swh_t": {"tag": "swh_t", "books": {"GEN": "GEN_aaaaaaaa.json"}, "parts": {"delivery": "swh_t@1"},
                                                         **({"runs": 3} if runs == 3 else {})}}}}}
    (root / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    usj = tmp_path / "usj"; usj.mkdir()
    (usj / "01-GEN.json").write_text(json.dumps({"type": "USJ", "version": "3.1", "content": [
        {"type": "book", "marker": "id", "code": "GEN", "content": []}, {"type": "chapter", "marker": "c", "number": "1"},
        {"type": "para", "marker": "p", "content": [{"type": "verse", "marker": "v", "number": "1"}, "Neno alisema"]}]}), encoding="utf-8")
    cut = tmp_path / "generated-splits" / "swh_t"; cut.mkdir(parents=True)
    with gzip.open(cut / "swh_t.split.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"words": CUT}, f)
    (cut / "swh_t.delivery.json").write_text(json.dumps({"id": "swh_t@1"}), encoding="utf-8")
    return root, usj, edir


@pytest.mark.parametrize("runs", [3, 1])
def test_every_edition_of_the_language_and_one_run_marks_only(tmp_path, monkeypatch, runs):
    import json
    root, usj, edir = _edition(tmp_path, runs)
    monkeypatch.setattr(km, "REPO", tmp_path / "x"); (tmp_path / "x" / "pipeline").mkdir(parents=True)
    (tmp_path / "generated-splits").rename(tmp_path / "x" / "pipeline" / "generated-splits")
    st = km.apply_edition(root, "swh", "swh_t", usj, write=True)
    meta = json.loads((edir / "GEN_aaaaaaaa.meta.json").read_text(encoding="utf-8")); entry = json.loads((edir / "GEN_aaaaaaaa.json").read_text(encoding="utf-8"))[0]
    note = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["languages"]["swh"]["editions"]["swh_t"]["kind_mismatch"]
    assert st["carried"] and "CARRIED: measured on swh-hm_ulb" in note
    if runs == 3:      # verb -> noun with 2 runs: removed and recorded as carried; noun 0430 -> finite verb with 3 runs: marked
        assert entry == "1:1 2:0" and meta["removed"] == ["0:0:kind:c"] and meta["kind"] == ["1"] and meta["runs"] == ["31"] and st["removed"] == 1
    else:              # one run: the condition "fewer than three runs" cannot be told, so nothing is removed
        assert entry == "0:0 1:1 2:0" and "removed" not in meta and meta["kind"] == ["0 1"] and "mark only" in note and st["removed"] == 0
    with pytest.raises(SystemExit):                       # a second time: refused
        km.apply_edition(root, "swh", "swh_t", usj, write=True)
