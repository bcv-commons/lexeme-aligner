"""family_split: the command line (parser, the front door's dispatch, one edition through `run`), the edition's file places,
and the word statistics from a toy verse dump."""
import gzip
import json
import pickle

import pytest

from family_split_toy import FAMILY, STEMS, tok, toy_verses
from lexeme_aligner import cli as front
from lexeme_aligner.family_split import cli, family_data, words
from lexeme_aligner.family_split.edition import PIPELINE, REPO, WORK, Edition


def test_front_door_dispatches_to_the_module():
    cmd = front.plan(["family-split", "split", "--tag", "abc_x", "--iso", "abc"])[0]
    assert cmd[1:] == ["-m", "lexeme_aligner.family_split", "split", "--tag", "abc_x", "--iso", "abc"]
    with pytest.raises(SystemExit) as e:
        front.plan(["no-such-subcommand"])
    assert "family-split" in str(e.value)


def test_parser_steps_and_options():
    ap = cli.parser()
    for step in cli.STEPS:
        extra = ["--spec", "cut.json"] if step == "spec" else []
        a = ap.parse_args([step, "--tag", "abc_x", "--iso", "abc", *extra])
        assert a.step == step and a.tag == "abc_x" and a.iso == "abc" and a.work is None and a.family_data is None
    assert set(cli.STEPS) >= {"dump", "noun-cut", "split", "verdict", "spec", "inventory", "bundle", "run"}
    a = ap.parse_args(["dump", "--tag", "abc_x", "--usj", "U", "--out-dir", "O", "--work", "W"])
    assert (a.usj, a.out_dir, a.work, a.iso) == ("U", "O", "W", None)
    a = ap.parse_args(["noun-cut", "--tag", "abc_x", "--iso", "abc", "--sticky-keys", "k.json", "--key", "fixed", "--halves", "--family-data", "f.json"])
    assert (a.sticky_keys, a.key, a.halves, a.family_data) == ("k.json", "fixed", True, "f.json")
    assert ap.parse_args(["noun-cut", "--tag", "abc_x"]).key == "choose"
    a = ap.parse_args(["verdict", "--tag", "abc_x", "--iso", "abc", "--heldout", "--split", "s.json.gz", "--generic"])
    assert a.heldout and a.split == "s.json.gz" and a.generic
    a = ap.parse_args(["spec", "--tag", "abc_x", "--iso", "abc", "--spec", "hf://owner/repo@v1/abc/cut.json", "--heldout", "--ref", "r.parquet"])
    assert a.spec.startswith("hf://") and a.heldout and a.ref == "r.parquet"
    a = ap.parse_args(["bundle", "--tag", "abc_x", "--close", "v.ext", "v.post", "--base-bundle", "b.json"])
    assert a.close == ["v.ext", "v.post"] and a.base_bundle == "b.json"
    assert ap.parse_args(["run", "--tag", "abc_x", "--iso", "abc", "--redo-dump", "--heldout"]).redo_dump
    for bad in (["split", "--iso", "abc"],                              # --tag is needed
                ["spec", "--tag", "abc_x"],                             # --spec is needed
                ["noun-cut", "--tag", "abc_x", "--key", "other"],
                ["no-such-step", "--tag", "abc_x"], []):
        with pytest.raises(SystemExit):
            ap.parse_args(bad)


def test_edition_places(tmp_path):
    ed = Edition("abc_x", "abc")
    assert ed.work == WORK == PIPELINE / "work" / "family-split" and REPO == PIPELINE.parent
    assert ed.usj == PIPELINE / "work" / "ingest-cache" / "usj-abc_x" and ed.out_dir.is_absolute() and str(ed) == "abc_x"
    ed = Edition("abc_x", "abc", tmp_path / "w", tmp_path / "usj", tmp_path / "align")
    w = (tmp_path / "w").resolve()
    assert ed.raw == w / "data" / "abc_x.raw.pkl.gz" and ed.base == str(w / "data" / "abc_x")
    assert ed.tables == w / "nouncut" / "abc" / "abc_x" and ed.cache == w / "cache" and ed.out == w / "out"
    assert ed.usj == (tmp_path / "usj").resolve() and ed.out_dir == (tmp_path / "align").resolve()
    with pytest.raises(SystemExit) as e:                                # the language is an argument, never guessed from the tag
        Edition("abc_x", work=tmp_path).tables
    assert "--iso" in str(e.value)


def test_dump_refuses_what_it_cannot_read(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as e:                                # a missing dump names the step that makes it
        words.load_dump(Edition("abc_x", "abc", tmp_path))
    assert "dump" in str(e.value)
    monkeypatch.chdir(REPO)
    with pytest.raises(SystemExit) as e:
        words.dump(Edition("abc_x", "abc", tmp_path, usj=tmp_path / "no-usj"), log=None)
    assert "no-usj" in str(e.value)
    monkeypatch.chdir(tmp_path)                                         # the alignment modules read their tables relative to the repository
    with pytest.raises(SystemExit) as e:
        words.dump(Edition("abc_x", "abc", tmp_path), log=None)
    assert "family-split dump" in str(e.value)


def verses():
    noun = "so" + STEMS[0]
    return [
        {"ref": ("GEN", 1, 1), "tgt": ["Talumega", noun, "ne"], "links": {0: [0], 1: [1], 2: [0], 3: [2]},
         "src": [tok(0, "x:1", "verb", person="third", num="singular", tense="past", stem="qal"), tok(1, "y:1", "noun", num="singular", role="s", head=0),
                 tok(2, "hbo:3808", "adv"), tok(3, "x:7", "prep")]},
        {"ref": ("GEN", 1, 2), "tgt": ["talúmega"], "links": {0: [0], 1: [0], 9: [0]},
         "src": [tok(0, "x:1", "verb", person="third", num="plural"), tok(1, "p:1", "pron", role="o")]},
    ]


def write_dump(ed, V):
    ed.data.mkdir(parents=True, exist_ok=True)
    with gzip.open(ed.raw, "wb") as f:
        pickle.dump(V, f)


def test_word_statistics_from_a_dump(tmp_path):
    ed = Edition("toy_one", "toy", tmp_path / "work")
    write_dump(ed, verses())
    ed.tables.mkdir(parents=True)
    (ed.tables / "nouns.tsv").write_text("surface\taugment\tprefix\tstem\tclass\n" + f"so{STEMS[0]}\t\tso\t{STEMS[0]}\t1\n", encoding="utf-8")
    assert words.plain("Talúmega") == "talumega"
    W = words.build(ed)
    assert W["talumega"] == {"n": 2, "pos": {"verb": 2, "adv": 1, "pron": 1}, "pn": {"third.singular": 1, "third.plural": 1}, "neg": 1, "obj": 1,
                             "subj": {"1": 1}, "tense": {"past": 1}, "stem": {"qal": 1}, "half": [1, 1], "lex": {"x:1": 2}, "prep": {}}
    assert W["ne"]["prep"] == {"x:7": 1} and W["so" + STEMS[0]]["pos"] == {"noun": 1}
    even = words.build(ed, only_half=0)                                 # verse 1:2 alone
    assert set(even) == {"talumega"} and even["talumega"]["n"] == 1 and even["talumega"]["obj"] == 1 and even["talumega"]["neg"] == 0
    assert words.words(ed) == W and (ed.cache / "toy_one.words.json.gz").exists()
    assert words.words(ed, 1)["talumega"]["n"] == 1 and (ed.cache / "toy_one.half1.words.json.gz").exists()
    G = words.generic(ed)                                               # the family-neutral statistics: no noun classes, the joined function words
    assert G["talumega"]["pre"] == {"hbo:3808": 1, "p:1": 1} and G["so" + STEMS[0]]["num"] == {"singular": 1} and "subj" not in G["talumega"]
    assert (ed.cache / "toy_one.gwords.json.gz").exists()
    words.forget(ed)
    assert list(ed.cache.iterdir()) == []


def test_one_edition_through_the_steps(tmp_path, capsys):
    work, fam = tmp_path / "work", tmp_path / "toy-family.json"
    fam.write_text(json.dumps(FAMILY), encoding="utf-8")
    write_dump(Edition("toy_one", "toy", work), toy_verses())
    common = ["--tag", "toy_one", "--iso", "toy", "--work", str(work), "--family-data", str(fam)]

    def step(*argv):
        assert cli.main([argv[0], *common, *argv[1:]]) == 0
        return json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    try:
        r = step("run")                                                 # the dump is there: noun cut -> split -> verdict
        assert r["tag"] == "toy_one" and "verses" not in r and r["noun_cut"] == {"nouns": 24, "classes": 6}
        assert r["split"]["types"] == 38 and r["verdict"]["rule"] == "split-evidence-2026-12-01"
        for f in ("nouncut/toy/toy_one/nouns.tsv", "nouncut/toy/toy_one/classes.tsv", "cache/toy_one.words.json.gz", "out/toy_one.split.json.gz",
                  "out/toy_one.verdict.json"):
            assert (work / f).exists(), f
        assert step("words") == {"tag": "toy_one", "types": 38, "tokens": 96 * (3 + 2 + 2)} == step("words", "--generic")
        assert step("noun-cut", "--key", "fixed")["tables"] == str((work / "nouncut" / "toy" / "toy_one").resolve())
        assert step("split")["stats"]["tag"] == "toy_one"
        v = step("verdict", "--heldout")
        assert set(v) == {"verdict", "heldout"} and len(v["heldout"]["held_out"]) == 2 and (work / "out" / "toy_one.heldout.json").exists()
        assert step("bundle", "--close", "v.final")["closed"] == ["v.final"]
        assert step("inventory")["tag"] == "toy_one"
        cut = tmp_path / "cut.json"
        cut.write_text(json.dumps({"format": "bcv-override/0.1", "language": "toy", "names": [], "closed": []}), encoding="utf-8")
        assert step("spec", "--spec", str(cut))["delivery_id"].startswith("toy_one@")
        assert family_data.path() == fam
    finally:
        family_data.use(None)


def test_dump_of_some_books_keeps_only_those_and_needs_its_own_work_folder(tmp_path, monkeypatch):
    def whole(ed, out=None, log=None):
        out.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(out, "wb") as f:
            pickle.dump([{"ref": (b, 1, 1)} for b in ("GEN", "MAT", "MRK", "REV")], f)
    monkeypatch.setattr(words, "dump", whole)
    run = lambda *x: cli.run_step(cli.parser().parse_args(["dump", "--tag", "abc_x", *x]))
    r = run("--work", str(tmp_path), "--books", "NT")
    assert (r["verses"], r["books"]) == (3, ["MAT", "MRK", "REV"])
    assert run("--work", str(tmp_path), "--books", "gen, MRK")["books"] == ["GEN", "MRK"]
    assert [p.name for p in (tmp_path / "data").iterdir()] == ["abc_x.raw.pkl.gz"]          # the whole dump does not stay
    for bad in (["--books", "NT"], ["--work", str(tmp_path), "--books", "MAT,XYZ"], ["--work", str(tmp_path), "--books", "EXO"]):
        with pytest.raises(SystemExit):
            run(*bad)
