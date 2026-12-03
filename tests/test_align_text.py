import pytest

from lexeme_aligner import align_text, cli


def _names(steps):
    return [n for n, _ in steps]


def test_plan_bridge_and_order(tmp_path):
    steps = align_text.plan(tmp_path / "usj", "kvg_draft", "kvg", tmp_path / "out", "--all", True, "Kuni")
    assert _names(steps) == ["eflomal-nt", "eflomal-ot", "export", "gloss", "spanext", "gapfill", "residual", "function-rule", "compact"]
    d = dict(steps)
    assert d["eflomal-ot"][-2:] == ["--ot", "--nt-bridge"] and d["eflomal-nt"][-1] == "--nt"
    assert all(["--publish-iso", "kvg"] == c[c.index("--publish-iso"):c.index("--publish-iso") + 2] for _, c in steps)
    assert d["export"][d["export"].index("--root") + 1] == str(tmp_path / "out" / "lexroot")
    assert d["compact"][d["compact"].index("--publish") + 1] == str(tmp_path / "out" / "compact")


def test_plan_without_bridge_uses_scope(tmp_path):
    steps = align_text.plan(tmp_path, "x", "eng", tmp_path / "o", "--nt", False, None)
    assert _names(steps)[0] == "eflomal" and steps[0][1][-1] == "--nt"
    assert "--lang-name" not in steps[0][1]


def test_scope_of():
    assert align_text.scope_of({"RUT", "MAT"}) == "--all"
    assert align_text.scope_of({"MAT"}) == "--nt"
    assert align_text.scope_of({"GEN"}) == "--ot"
    with pytest.raises(SystemExit):
        align_text.scope_of({"XYZ"})


def test_step_env_points_every_write_setting_into_out(tmp_path):
    env = align_text.step_env(tmp_path, None)
    for k in ("ALIGNER_OUT", "ALIGNER_LEX_ROOT", "ALIGNER_LLM_CACHE", "ALIGNER_DNS_CACHE", "ALIGNER_STOPWORDS_CACHE", "ALIGNER_MORPH_CACHE"):
        assert env[k].startswith(str(tmp_path))
    assert "ALIGNER_SPINE_DB" not in env or env["ALIGNER_SPINE_DB"] == __import__("os").environ.get("ALIGNER_SPINE_DB")
    env = align_text.step_env(tmp_path, tmp_path / "data")
    assert env["ALIGNER_SPINE_DB"] == str(tmp_path / "data" / "lexeme-spine-macula.db")


def test_text_digest_depends_on_names_and_content(tmp_path):
    (tmp_path / "08-RUT.json").write_text("a")
    d1, books = align_text.text_digest(tmp_path)
    assert books == ["RUT"]
    (tmp_path / "08-RUT.json").write_text("b")
    assert align_text.text_digest(tmp_path)[0] != d1


def test_output_inside_checkout_refused(tmp_path):
    with pytest.raises(SystemExit, match="outside the checkout"):
        align_text.main(["--usj", str(tmp_path), "--edition", "x", "--iso", "eng", "--out", str(align_text.REPO / "publish")])


def test_cli_dispatch():
    cmd = cli.plan(["align-text", "--usj", "u", "--edition", "e", "--iso", "eng", "--out", "o"])[0]
    assert cmd[1:4] == ["-m", "lexeme_aligner.align_text", "--usj"]


def test_jev_plan_asks_book_by_book_with_modules_and_the_fixed_variant(tmp_path):
    plan = align_text.jev_plan("engweb_sample", "eng", tmp_path, ["RUT", "PHM"], 4)
    assert [b for b, _ in plan] == ["RUT", "PHM"]
    cmd = plan[0][1]
    assert cmd[0] == "lexeme_aligner.eval.jev_clauses" and "--dry-run" not in cmd and "--max-usd" not in cmd
    assert cmd[cmd.index("--conventions") + 1] == "modules" and cmd[cmd.index("--variant") + 1] == align_text.JEV_VARIANT


def test_plan_parts_runs_the_view_route_then_folds_and_compacts_morphed(tmp_path):
    steps = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "--nt", False, None, tmp_path / "words.parquet")
    names = [s[0] for s in steps]
    assert names == ["parts-view", "eflomal", "part-priors", "gloss", "spanext", "gapfill", "residual", "function-rule", "fold", "compact"]
    env = dict((s[0], s[2]) for s in steps)
    assert env["eflomal"]["ALIGNER_OUT"] == str(tmp_path / "parts" / "out")
    assert env["gloss"]["ALIGNER_LEX_ROOT"] == str(tmp_path / "parts" / "priors")
    compact = steps[-1][1]
    assert "--morphed" in compact and compact[compact.index("--usj-dir") + 1] == str(tmp_path / "usj")
    assert "--parts" in align_text.jev_plan("zin_wbt", "zin", tmp_path, ["PHM"], 2, tmp_path / "w.parquet")[0][1]


def test_resolve_split_refuses_a_split_made_from_another_text(tmp_path):
    import json
    usj = tmp_path / "usj"
    usj.mkdir()
    (usj / "57-PHM.json").write_text(json.dumps({"type": "USJ", "content": [{"type": "book", "code": "PHM"}, {"type": "chapter", "number": "1"},
                                                  {"type": "para", "content": [{"type": "verse", "number": "1"}, "Paulo"]}]}))
    split = tmp_path / "words.parquet"
    split.write_bytes(b"x")
    (tmp_path / "_split.json").write_text(json.dumps({"text_fp": {"PHM": "00000000", "MAT": "11111111"}}))
    with pytest.raises(SystemExit, match="another text for PHM"):
        align_text.resolve_split(str(split), "zin", None, usj)
    from lexeme_aligner.text_fingerprint import book_file_hash
    (tmp_path / "_split.json").write_text(json.dumps({"text_fp": {"PHM": book_file_hash(usj / "57-PHM.json")}}))
    fp, pin = align_text.resolve_split(str(split), "zin", None, usj)
    assert fp == split and pin["format"] == "bcv-split" and pin["file"] == "words.parquet"


def test_compact_writes_its_index_into_out_and_extra_runs_share_run_1s(tmp_path):
    steps = align_text.plan(tmp_path / "usj", "x", "eng", tmp_path / "o", "--nt", False, None)
    c = dict((s[0], s[1]) for s in steps)["compact"]
    assert c[c.index("--index-root") + 1] == str(tmp_path / "o" / "compact" / "_index")
    shared = tmp_path / "o" / "compact" / "_index"
    run2 = align_text.plan(tmp_path / "usj", "x", "eng", tmp_path / "o" / "runs" / "run2", "--nt", False, None, None, shared)
    c2 = dict((s[0], s[1]) for s in run2)["compact"]
    assert c2[c2.index("--index-root") + 1] == str(shared)
    parts = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path / "o", "--nt", False, None, tmp_path / "w.parquet")
    cp = dict((s[0], s[1]) for s in parts)["compact"]
    assert cp[cp.index("--index-root") + 1] == str(tmp_path / "o" / "compact" / "_index")


def test_compact_deprecation_note_names_the_replacement():
    from lexeme_aligner import align_text as at
    assert "deprecated" in at.COMPACT_DEPRECATION and "part-alignments" in at.COMPACT_DEPRECATION and "fold.py" in at.COMPACT_DEPRECATION


def test_plan_parts_on_source_parts_is_part_to_part(tmp_path):
    steps = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "--nt", False, None, tmp_path / "w.parquet",
                                  word_spine=tmp_path / "word.db")
    names = [s[0] for s in steps]
    assert names[-4:] == ["fold", "parts-fold", "part-alignments", "compact"]
    pa = dict((s[0], s) for s in steps)["part-alignments"][1]
    assert pa[pa.index("--edition") + 1] == "zin-m_wbt" and pa[pa.index("--out-dir") + 1] == str(tmp_path)
    assert "--entry-extra" in pa
    cname, ccmd, cenv = steps[-1]
    assert ccmd[ccmd.index("--from-parts") + 1] == str(tmp_path / align_text.PART_ALIGNMENTS)
    assert ccmd[ccmd.index("--out-dir") + 1] == str(tmp_path / align_text.WORDS) and cenv == {"ALIGNER_SPINE_DB": str(tmp_path / "word.db")}
    # without source parts: unchanged (fold, then compact on OUT)
    plain = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "--nt", False, None, tmp_path / "w.parquet")
    assert [s[0] for s in plain][-2:] == ["fold", "compact"] and "--from-parts" not in plain[-1][1]


def test_split_detect_without_a_family_template_keeps_whole_words(tmp_path, monkeypatch):
    import argparse
    from lexeme_aligner import split_detect
    monkeypatch.setattr(split_detect, "check_text", lambda *a, **k: {"status": "no family template", "lineage": ["indo1319"]})
    args = argparse.Namespace(iso="eng", edition="eng_web", data=None, detect_books=None, no_source_parts=False)
    det, split = align_text.detect_split(args, tmp_path, tmp_path, None)
    assert split is None and det["record"] == {"status": "no family template", "lineage": ["indo1319"], "used": False}


def test_plan_parts_prior_file_reaches_every_eflomal_step(tmp_path):
    pf = tmp_path / "prior.tsv"
    plain = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "--nt", False, None, tmp_path / "w.parquet")
    assert not any("--eflomal-prior-file" in c for _n, c, *_ in plain)
    steps = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "--nt", False, None, tmp_path / "w.parquet",
                                  prior_file=pf)
    efl = [c for n, c, *_ in steps if n.startswith("eflomal")]
    assert efl and all(c[c.index("--eflomal-prior-file") + 1] == str(pf) for c in efl)
    assert sum("--eflomal-prior-file" in c for _n, c, *_ in steps) == len(efl)
    bridged = align_text.plan_parts(tmp_path / "usj", "zin_wbt", "zin", tmp_path, "", True, None, tmp_path / "w.parquet", prior_file=pf)
    assert sum("--eflomal-prior-file" in c for _n, c, *_ in bridged) == 2
