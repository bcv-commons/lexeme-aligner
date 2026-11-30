"""pa_fold: part-alignments -> compact-alignments (Python), and the same result from the JavaScript fold."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from lexeme_aligner import pa_fold

REPO = Path(__file__).resolve().parents[1]

# Greek-like verse: three tokens. tok0 = καί (function word, one unit), tok1 = λέγει (stem + ending), tok2 = αὐτοῖς (stem + ending)
VERSE = {
    "units": [["400010010011", "particle", "καὶ", 0],
              ["400010010021", "stem", "λέγ", 1], ["400010010022", "ending", "ει", 1],
              ["400010010031", "stem", "αὐτ", 2], ["400010010032", "ending", "οῖς", 2]],
    "tokens": [["40001001001", "2532", 0, 0], ["40001001002", "3004", 1, 1], ["40001001003", "0846", 1, 3]],
}


def test_ending_adds_unclaimed_words_only():
    # stem λέγ -> 1 ("says"), ending ει -> 0 ("he") and 3 ("them", claimed by αὐτ's carrier) -> folded λέγει = 0-1
    main, meta, extra = pa_fold.fold_verse(VERSE, "0:2 1:1 2:0,3 3:3", {"method": "EEeE", "conf": "2112"})
    assert main == "0:0-1 1:3"                         # compact srcOrd: λέγει = 0, αὐτοῖς = 1; καί has no slot
    assert meta == {"method": "EE", "conf": "12"}      # from the carriers (units 1 and 3: the 2nd and 4th entry)
    assert extra == ""


def test_word_with_only_an_ending_link_and_llm_none():
    main, meta, _ = pa_fold.fold_verse(VERSE, "1:_ 2:4 3:_", {"method": "l", "conf": "1"})
    assert main == "0:4"                               # the ending gives the word its link; `_` gives nothing
    assert meta == {"method": "l", "conf": "1"}        # dense channels follow the linked entries only


def test_bonus_and_extra_for_gaps():
    main, meta, extra = pa_fold.fold_verse(VERSE, "1:1", {"method": "E", "bonus": "3:7:12:40"}, "3:5 4:6")
    assert main == "0:1"
    assert meta["bonus"] == "1:7:12:40"                # αὐτοῖς (compact 1) has no entry: its carrier's bonus
    assert extra == "1:5-6"                            # its units' residual words together


def test_stem_rule_keeps_the_carrier_only():
    main, meta, _ = pa_fold.fold_verse(VERSE, "0:2 1:1 2:0,3 3:3", {"method": "EEeE", "conf": "2112"}, fold_rule="stem")
    assert main == "0:1 1:3"                           # the ending's "he" (0) is not folded into λέγει
    assert meta == {"method": "EE", "conf": "12"}
    main, _, _ = pa_fold.fold_verse(VERSE, "1:_ 2:4", {"method": "l"}, fold_rule="stem")
    assert main == ""                                  # carrier unlinked: no entry (the ending's link stays in part-alignments)
    with pytest.raises(ValueError):
        pa_fold.fold_verse(VERSE, "1:1", fold_rule="ending")


def test_compact_index():
    ix = pa_fold.compact_index({"MAT 1:1": VERSE})
    assert ix == {"lexemes": {"MAT 1:1": ["3004", "0846"]}, "keys": {"MAT 1:1": ["40001001002", "40001001003"]},
                  "fn": {"MAT 1:1": ["2532"]}, "fn_keys": {"MAT 1:1": ["40001001001"]}}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_javascript_fold_matches_python(tmp_path):
    parts = tmp_path / "pa"
    (parts / "_index").mkdir(parents=True)
    (parts / "_index" / "MAT_parts.json").write_text(json.dumps({"MAT 1:1": VERSE, "MAT 1:2": VERSE}), encoding="utf-8")
    ed = parts / "e" / "eng" / "x"
    ed.mkdir(parents=True)
    (ed / "MAT_0000abcd.json").write_text(json.dumps(["0:2 1:1 2:0,3 3:3", "1:_ 2:4"]), encoding="utf-8")
    (ed / "MAT_0000abcd.meta.json").write_text(json.dumps({"method": ["EEeE", "l"], "conf": ["2112", "1"], "contested": ["1:g:2", ""],
                                                           "bonus": ["", "3:7:12:40"], "rule": ["", ""], "rend": ["1 1 2 1", "3"]}), encoding="utf-8")
    (ed / "MAT_0000abcd.extra.json").write_text(json.dumps(["", "3:5 4:6"]), encoding="utf-8")
    py, js = tmp_path / "py", tmp_path / "js"
    pa_fold.fold_edition(parts, ed, py)
    pa_fold.write_compact_index(parts, py)
    mjs = REPO / "pipeline/lexeme_aligner/js/pa_fold.mjs"
    subprocess.run(["node", str(mjs), "--parts", str(parts), "--out", str(js)], check=True)
    subprocess.run(["node", str(mjs), "--parts", str(parts), "--out", str(js), "--index-only"], check=True)
    files = sorted(p.relative_to(py) for p in py.rglob("*") if p.is_file())
    assert files == sorted(p.relative_to(js) for p in js.rglob("*") if p.is_file())
    for f in files:
        assert (py / f).read_bytes() == (js / f).read_bytes(), f
    assert json.loads((py / "e/eng/x/MAT_0000abcd.json").read_text()) == ["0:0-1 1:3", "0:4"]
    py_s, js_s = tmp_path / "py_stem", tmp_path / "js_stem"
    pa_fold.fold_edition(parts, ed, py_s, fold_rule="stem")
    subprocess.run(["node", str(mjs), "--parts", str(parts), "--out", str(js_s), "--fold-rule", "stem"], check=True)
    files = sorted(p.relative_to(py_s) for p in py_s.rglob("*") if p.is_file())
    assert files == sorted(p.relative_to(js_s) for p in js_s.rglob("*") if p.is_file())
    for f in files:
        assert (py_s / f).read_bytes() == (js_s / f).read_bytes(), f
    assert json.loads((py_s / "e/eng/x/MAT_0000abcd.json").read_text()) == ["0:1 1:3", ""]


def test_parts_fold_replaces_an_editions_old_files(tmp_path, monkeypatch):
    """full_chain folds into the shared out dir: a book the parts run wrote nothing for must not keep an older run's file of that method;
    other editions and methods the run did not produce stay."""
    import gzip
    from lexeme_aligner import hebrew_source, parts_fold, run_pilot, versification
    monkeypatch.setattr(hebrew_source, "HebrewSource", lambda **k: None)
    monkeypatch.setattr(run_pilot, "build_corpus", lambda *a, **k: [])
    monkeypatch.setattr(versification, "remapper", lambda *a: None)
    src, dst = tmp_path / "parts", tmp_path / "out"
    src.mkdir(); dst.mkdir()
    (src / "align_gapfill_xx_GEN.jsonl").write_text('{"ref": 1}\n')
    (src / "align_gapfill_yy_GEN.jsonl").write_text('{"ref": 1}\n')                 # another edition: not folded here
    for name in ("align_gapfill_xx_GEN.jsonl", "align_gapfill_xx_NAM.jsonl", "align_gapfill_yy_NAM.jsonl", "align_llm_xx_GEN.jsonl"):
        with gzip.open(dst / (name + ".gz"), "wt") as fh:
            fh.write('{"ref": 0}\n')
    n = parts_fold.fold_dir(tmp_path, src, dst, ["GEN", "NAM"], Path("p.db"), Path("w.db"), "xx", only_tag="xx")
    assert n["old files removed"] == 2
    assert sorted(p.name for p in dst.iterdir()) == ["align_gapfill_xx_GEN.jsonl", "align_gapfill_yy_NAM.jsonl.gz", "align_llm_xx_GEN.jsonl.gz"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_readers_print_the_same(tmp_path):
    """read_verse.py and read_verse.mjs (published beside the data) give the same lines, from the published companions."""
    from lexeme_aligner.part_alignments import write_companions
    root = tmp_path / "pa"
    (root / "_index").mkdir(parents=True)
    (root / "_index" / "MAT_parts.json").write_text(json.dumps({"MAT 1:1": VERSE}), encoding="utf-8")
    ed = root / "x" / "xyz" / "xyz_e"
    ed.mkdir(parents=True)
    (ed / "MAT_0000abcd.json").write_text(json.dumps(["0:2 1:1 2:0,3 3:3"]), encoding="utf-8")
    (root / "manifest.json").write_text(json.dumps({"languages": {"xyz": {"editions": {"xyz_e": {"books": {"MAT": "MAT_0000abcd.json"}}}}}}))
    write_companions(root)
    args = [".", "xyz", "xyz_e", "MAT 1:1", "he says to them and"]
    py = subprocess.run(["python3", "-I", "read_verse.py", *args], cwd=root, capture_output=True, text=True, check=True).stdout
    js = subprocess.run(["node", "read_verse.mjs", *args], cwd=root, capture_output=True, text=True, check=True).stdout
    assert py == js
    assert "-> he says" in py and "λέγει" in py


# the same verse aligned against another NT source: namespaced unit ids, its own index folder named by the edition's manifest entry
HVERSE = {
    "units": [["scg:4000100100211", "whole", "וַ", 0], ["scg:4000100100221", "stem", "יֹּאמֶר", 1], ["scg:4000100100311", "whole", "לָהֶם", 2]],
    "tokens": [["scg:400010010021", "hbo:c", 0, 0], ["scg:400010010022", "hbo:0559", 1, 1], ["scg:400010010031", "hbo:l", 0, 2]],
}


def _two_sources(root: Path, with_index_entry: bool = True) -> None:
    for folder, verse in (("_index", VERSE), ("_index-heb_scg", HVERSE)):
        (root / folder).mkdir(parents=True)
        (root / folder / "MAT_parts.json").write_text(json.dumps({"MAT 1:1": verse}), encoding="utf-8")
    eds = {}
    for ed, line, extra in (("xyz_e", "0:2 1:1 2:0,3 3:3", {}), ("xyz-h_e", "0:3 1:0-1 2:2", {"index": "_index-heb_scg", "unit_ids": "scg:"})):
        d = root / "x" / "xyz" / ed
        d.mkdir(parents=True)
        (d / "MAT_0000abcd.json").write_text(json.dumps([line]), encoding="utf-8")
        eds[ed] = {"books": {"MAT": "MAT_0000abcd.json"}, **(extra if with_index_entry else {})}
    (root / "manifest.json").write_text(json.dumps({"languages": {"xyz": {"editions": eds}}}), encoding="utf-8")


def test_edition_of_another_nt_source_reads_its_own_index(tmp_path):
    from lexeme_aligner.part_alignments import write_companions
    root = tmp_path / "pa"
    _two_sources(root)
    assert pa_fold.edition_index(root, "xyz", "xyz-h_e") == ("_index-heb_scg", "scg:")
    assert pa_fold.edition_index(root, "xyz", "xyz_e") == ("_index", "")
    py, js = tmp_path / "py", tmp_path / "js"
    for ed in ("xyz_e", "xyz-h_e"):
        pa_fold.fold_edition(root, root / "x" / "xyz" / ed, py)
    subprocess.run(["node", str(REPO / "pipeline/lexeme_aligner/js/pa_fold.mjs"), "--parts", str(root), "--out", str(js)], check=True)
    assert json.loads((py / "x/xyz/xyz-h_e/MAT_0000abcd.json").read_text()) == ["0:0-1"]      # one content token: יֹּאמֶר
    assert json.loads((py / "x/xyz/xyz_e/MAT_0000abcd.json").read_text()) == ["0:0-1 1:3"]
    for f in ("x/xyz/xyz-h_e/MAT_0000abcd.json", "x/xyz/xyz_e/MAT_0000abcd.json"):
        assert (py / f).read_bytes() == (js / f).read_bytes()
    write_companions(root)
    args = [".", "xyz", "xyz-h_e", "MAT 1:1", "he said to them"]
    out_py = subprocess.run(["python3", "-I", "read_verse.py", *args], cwd=root, capture_output=True, text=True, check=True).stdout
    out_js = subprocess.run(["node", "read_verse.mjs", *args], cwd=root, capture_output=True, text=True, check=True).stdout
    assert out_py == out_js and "scg:4000100100221" in out_py and "-> he said" in out_py


def test_wrong_index_is_refused(tmp_path):
    """The book names and verse keys are the same in every index folder, so an edition read against the other source's units would
    decode without an error. Refused in the fold and in both readers, both ways round."""
    from lexeme_aligner.part_alignments import write_companions
    root = tmp_path / "pa"
    _two_sources(root)
    with pytest.raises(SystemExit, match="another NT source"):
        pa_fold.check_index({"MAT 1:1": VERSE}, "MAT", "xyz-h_e", "scg:")                    # Hebrew-sourced edition, Greek units
    with pytest.raises(SystemExit, match="another NT source"):
        pa_fold.check_index({"MAT 1:1": HVERSE}, "MAT", "xyz_e")                             # Greek-sourced edition, Hebrew units
    pa_fold.check_index({"GEN 1:1": HVERSE}, "GEN", "any")                                   # only NT books have two sources
    man = json.loads((root / "manifest.json").read_text())
    man["languages"]["xyz"]["editions"]["xyz_e"]["index"] = "_index-heb_scg"                 # a Greek-sourced edition sent to the Hebrew index
    del man["languages"]["xyz"]["editions"]["xyz-h_e"]["index"]                              # a Hebrew-sourced one left on the Greek index
    (root / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    write_companions(root)
    for ed in ("xyz_e", "xyz-h_e"):
        args = [".", "xyz", ed, "MAT 1:1", "he says to them and"]
        assert subprocess.run(["python3", "-I", "read_verse.py", *args], cwd=root, capture_output=True, text=True).returncode != 0
        r = subprocess.run(["node", "read_verse.mjs", *args], cwd=root, capture_output=True, text=True)
        assert r.returncode != 0 and "another NT source" in r.stderr
        with pytest.raises(SystemExit, match="another NT source"):
            pa_fold.fold_edition(root, root / "x" / "xyz" / ed, tmp_path / "py")
    r = subprocess.run(["node", str(REPO / "pipeline/lexeme_aligner/js/pa_fold.mjs"), "--parts", str(root), "--out", str(tmp_path / "js")],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "another NT source" in r.stderr


def test_verse_keys_lists_source_verses_under_another_key(tmp_path):
    """verse_keys.tsv of another NT source's index: read from the unit ids, which keep the source edition's own verse."""
    from lexeme_aligner.part_alignments import verse_keys
    d = tmp_path / "_index-heb_scg"
    d.mkdir()
    unit = lambda v, w: [f"scg:48004{v:03d}{w:03d}11", "whole", "x", 0]
    (d / "GAL_parts.json").write_text(json.dumps({
        "GAL 4:26": {"units": [unit(26, 2)], "tokens": []},                       # its own verse: not listed
        "GAL 4:27": {"units": [unit(27, 2), unit(28, 2), unit(28, 3)], "tokens": []},   # Salkinson 4:27 + 4:28
        "GAL 4:28": {"units": [unit(29, 2)], "tokens": []},                       # shifted
        "GAL 4:31": {"units": [], "tokens": []}}), encoding="utf-8")
    assert verse_keys(d, "scg:") == [("GAL", 4, 27, "GAL 4:27", 2), ("GAL", 4, 28, "GAL 4:27", 2), ("GAL", 4, 29, "GAL 4:28", 1)]
