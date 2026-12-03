"""full_chain has no privileged edition: compact-alignments (word route, or --compact) runs once per edition and aligned_mwe pools them all."""
import sys
from pathlib import Path

import pytest

from lexeme_aligner import full_chain as fc


def _run_chain(monkeypatch, tmp_path, editions, extra=()):
    calls = []

    def fake_run(mod, *args, **kw):
        calls.append((mod, [str(a) for a in args]))
        return True

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", fake_run)
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt", "ot"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [{"edition_code": e} for e in editions])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest", "--no-source-parts", *extra])
    tags = [fc._tag("xyz", e, is_primary=(i == 0)) for i, e in enumerate(editions)]
    for t in tags[:3]:
        d = tmp_path / "pipeline/work/ingest-cache" / f"usj-{t}"
        d.mkdir(parents=True)
        (d / "01-GEN.json").write_text("{}")                    # an edition with ingested text (an empty folder is skipped, see the WLOWTG test)
    assert fc.main() == 0
    return calls, tags


def _arg(args, flag):
    return args[args.index(flag) + 1]


def test_compact_alignments_runs_once_per_edition(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB", "CCC"])
    compact = [a for m, a in calls if m == "compact_align"]
    assert [_arg(a, "--iso") for a in compact] == tags
    for a in compact:
        assert _arg(a, "--usj-dir").endswith(f"usj-{_arg(a, '--iso')}")
        assert _arg(a, "--publish-iso") == "xyz"


def test_aligned_mwe_pools_every_other_edition(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB", "CCC"])
    (mwe,) = [a for m, a in calls if m == "export_mwe"]
    assert _arg(mwe, "--iso") == tags[0]
    assert _arg(mwe, "--pool").split(",") == tags[1:]


def test_single_edition_language_has_no_pool_flag(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA"])
    (mwe,) = [a for m, a in calls if m == "export_mwe"]
    assert "--pool" not in mwe
    assert len([1 for m, _ in calls if m == "compact_align"]) == 1


def test_ledger_entry_is_the_last_chain_step_with_every_edition(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB", "CCC"])
    assert calls[-1][0] == "pipeline_decisions"                    # after compact_align + fullalign_build, nothing runs behind it
    args = calls[-1][1]
    assert [args[i + 1] for i, a in enumerate(args) if a == "--tag"] == tags
    assert [Path(args[i + 1]).name for i, a in enumerate(args) if a == "--usj-dir"] == [f"usj-{t}" for t in tags]
    assert _arg(args, "--publish-iso") == "xyz" and "--no-publish" in args       # dataset-root copies are publish_safe's job


def test_no_ledger_flag_skips_the_step(monkeypatch, tmp_path):
    calls, _ = _run_chain(monkeypatch, tmp_path, ["AAA"], extra=("--no-ledger",))
    assert "pipeline_decisions" not in [m for m, _ in calls]


def test_only_the_ubs_senses_scheme_runs_in_the_chain(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB"])
    (senses,) = [a for m, a in calls if m == "senses_attested"]      # exactly one call: the legacy (BHSA-numbered) scheme is gone
    assert _arg(senses, "--scheme") == "ubs" and _arg(senses, "--iso") == tags[0]
    assert _arg(senses, "--pool").split(",") == tags[1:]


def test_an_edition_whose_text_folder_is_empty_is_not_run(monkeypatch, tmp_path):
    """WLOWTG case: the folder exists but holds no book file -> no compact run, not pooled, not in the ledger tags."""
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", lambda mod, *a, **k: (calls.append((mod, [str(v) for v in a])), True)[1])
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt", "ot"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [{"edition_code": "AAA"}, {"edition_code": "BBB"}])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest", "--no-source-parts"])
    a, b = fc._tag("xyz", "AAA", is_primary=True), fc._tag("xyz", "BBB", is_primary=False)
    (tmp_path / "pipeline/work/ingest-cache" / f"usj-{a}").mkdir(parents=True)
    (tmp_path / "pipeline/work/ingest-cache" / f"usj-{a}" / "01-GEN.json").write_text("{}")
    (tmp_path / "pipeline/work/ingest-cache" / f"usj-{b}").mkdir(parents=True)           # empty folder
    assert fc.main() == 0
    assert [_arg(args, "--iso") for m, args in calls if m == "compact_align"] == [a]
    assert fc._has_text(tmp_path / "pipeline/work/ingest-cache" / f"usj-{b}") is False


def test_editions_option_limits_per_edition_steps_but_pooled_steps_keep_every_edition(monkeypatch, tmp_path):
    tags = [fc._tag("xyz", e, is_primary=(i == 0)) for i, e in enumerate(["AAA", "BBB", "CCC"])]
    calls, _ = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB", "CCC"], extra=("--editions", tags[1]))
    for step in ("compact_align", "span_extension", "gapfill", "residual_align"):
        assert [_arg(a, "--iso") for m, a in calls if m == step] == [tags[1]], step
    assert [_arg(a, "--iso") for m, a in calls if m == "run_pilot"] == [tags[1]]          # gloss
    (onboard,) = [a for m, a in calls if m == "onboard"]
    assert _arg(onboard, "--editions") == tags[1]
    (mwe,) = [a for m, a in calls if m == "export_mwe"]
    assert [_arg(mwe, "--iso"), *_arg(mwe, "--pool").split(",")] == tags                  # pooled: all three
    (lex,) = [a for m, a in calls if m == "export_lex"]
    assert [_arg(lex, "--iso"), *_arg(lex, "--pool").split(",")] == tags


def test_full_align_build_runs_once_per_edition_right_after_compact(monkeypatch, tmp_path):
    calls, tags = _run_chain(monkeypatch, tmp_path, ["AAA", "BBB", "CCC"])
    mods = [m for m, _ in calls]
    fa = [a for m, a in calls if m == "fullalign_build"]
    assert [_arg(a, "--iso") for a in fa] == tags and all(_arg(a, "--publish-iso") == "xyz" for a in fa)
    assert [Path(_arg(a, "--usj-dir")).name for a in fa] == [f"usj-{t}" for t in tags]
    last_compact = max(i for i, m in enumerate(mods) if m == "compact_align")
    first_fa = mods.index("fullalign_build")
    assert last_compact < first_fa < mods.index("pipeline_decisions")


def _parts_chain(monkeypatch, tmp_path, bridge: bool):
    from lexeme_aligner import nt_bridge, target_parts
    monkeypatch.setattr(target_parts, "for_edition", lambda tag: ("analysis", {}))
    for name in ("write_view", "load_parts"):
        monkeypatch.setattr(target_parts, name, lambda *a, **k: None)
    monkeypatch.setattr(target_parts, "content_priors", lambda *a, **k: {})
    monkeypatch.setattr(target_parts, "fold", lambda *a, **k: {})
    monkeypatch.setattr(nt_bridge, "applies", lambda usj_dir, cfg=None: bridge)
    calls, _ = _run_chain(monkeypatch, tmp_path, ["AAA"])
    return [a for m, a in calls if m == "run_pilot" and _arg(a, "--method") == "eflomal"]


def test_parts_route_uses_the_nt_bridge_for_a_thin_ot(monkeypatch, tmp_path):
    """kvg_wbt (NT + Ruth + Jonah): the parts view is aligned NT first, then the OT with --nt-bridge, as onboard.py does for words."""
    ef = _parts_chain(monkeypatch, tmp_path, bridge=True)
    assert [[f for f in ("--all", "--nt", "--ot", "--nt-bridge") if f in a] for a in ef] == [["--nt"], ["--ot", "--nt-bridge"]]
    assert all("parts-view" in _arg(a, "--usj-dir") for a in ef)


def test_parts_route_without_a_thin_ot_runs_eflomal_once(monkeypatch, tmp_path):
    ef = _parts_chain(monkeypatch, tmp_path, bridge=False)
    assert len(ef) == 1 and "--all" in ef[0] and "--nt-bridge" not in ef[0]


def _source_parts_chain(monkeypatch, tmp_path, extra=(), editions=("AAA", "BBB"), stat=None):
    spine = tmp_path / "parts.db"
    spine.write_bytes(b"")
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", lambda mod, *a, env, **k: (calls.append((mod, [str(v) for v in a], env)), True)[1])
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt", "ot"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [
        {"edition_code": e, **({"statistics": stat[i]} if stat else {})} for i, e in enumerate(editions)])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest", "--source-parts", str(spine), *extra])
    tags = [fc._tag("xyz", e, is_primary=(i == 0)) for i, e in enumerate(editions)]
    for t in tags:
        d = tmp_path / "pipeline/work/ingest-cache" / f"usj-{t}"
        d.mkdir(parents=True)
        (d / "01-GEN.json").write_text("{}")
    assert fc.main() == 0
    return calls, tags, spine


def test_source_parts_route(monkeypatch, tmp_path):
    """--source-parts: steps 2-5b on the parts spine into PARTS_OUT, folded per edition into OUT before the word-level steps, and
    part-alignments written per edition from the parts run. compact-alignments is NOT rebuilt (owner 2026-12-03: frozen)."""
    from lexeme_aligner.config import OUT, PARTS_OUT
    calls, tags, spine = _source_parts_chain(monkeypatch, tmp_path)
    mods = [m for m, _, _ in calls]
    parts_env = {"onboard", "run_pilot", "span_extension", "gapfill", "residual_align", "function_rule", "part_alignments"}
    for m, _, env in calls:
        on_parts = env.get("ALIGNER_SPINE_DB") == str(spine.resolve())
        assert on_parts == (m in parts_env), m
        if on_parts:
            assert env["ALIGNER_OUT"] == str(PARTS_OUT.resolve())
    folds = [a for m, a, _ in calls if m == "parts_fold"]
    assert [_arg(a, "--tag") for a in folds] == tags
    assert all(_arg(a, "--in") == str(PARTS_OUT) and _arg(a, "--out") == str(OUT) for a in folds)
    assert max(i for i, m in enumerate(mods) if m == "residual_align") < mods.index("parts_fold") < mods.index("export_lex")
    pa = [a for m, a, _ in calls if m == "part_alignments"]
    assert [_arg(a, "--iso") for a in pa] == tags and all(_arg(a, "--out-dir") == str(PARTS_OUT) for a in pa)
    assert "compact_align" not in mods


def test_compact_is_rebuilt_only_when_asked_for(monkeypatch, tmp_path):
    calls, tags, _ = _source_parts_chain(monkeypatch, tmp_path, extra=("--compact",))
    mods = [m for m, _, _ in calls]
    compact = [a for m, a, _ in calls if m == "compact_align"]
    assert [_arg(a, "--iso") for a in compact] == tags
    assert all(_arg(a, "--from-parts") == str(fc.PART_ALIGNMENTS_ROOT) for a in compact)
    assert max(i for i, m in enumerate(mods) if m == "part_alignments") < mods.index("compact_align")


def test_an_edition_outside_the_statistics_pool_is_marked_in_part_alignments(monkeypatch, tmp_path):
    calls, tags, _ = _source_parts_chain(monkeypatch, tmp_path, stat=(True, False))
    pa = {_arg(a, "--iso"): a for m, a, _ in calls if m == "part_alignments"}
    assert "--not-in-statistics-pool" not in pa[tags[0]] and "--not-in-statistics-pool" in pa[tags[1]]


def test_from_fold_skips_ingest_and_alignment(monkeypatch, tmp_path):
    spine = tmp_path / "parts.db"
    spine.write_bytes(b"")
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", lambda mod, *a, env, **k: (calls.append(mod), True)[1])
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt", "ot"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [{"edition_code": "AAA"}])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest", "--source-parts", str(spine), "--from-fold"])
    d = tmp_path / "pipeline/work/ingest-cache" / f"usj-{fc._tag('xyz', 'AAA', is_primary=True)}"
    d.mkdir(parents=True)
    (d / "01-GEN.json").write_text("{}")
    assert fc.main() == 0
    assert not {"onboard", "run_pilot", "span_extension", "gapfill", "residual_align"} & set(calls)
    assert calls[0] == "parts_fold" and "part_alignments" in calls and "compact_align" not in calls


def test_source_parts_is_the_default(monkeypatch, tmp_path):
    from lexeme_aligner import config
    spine = tmp_path / "default-parts.db"
    spine.write_bytes(b"")
    monkeypatch.setattr(config, "PARTS_SPINE_DB", spine)
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", lambda mod, *a, env, **k: (calls.append((mod, env)), True)[1])
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt", "ot"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [{"edition_code": "AAA"}])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest"])
    d = tmp_path / "pipeline/work/ingest-cache" / f"usj-{fc._tag('xyz', 'AAA', is_primary=True)}"
    d.mkdir(parents=True)
    (d / "01-GEN.json").write_text("{}")
    assert fc.main() == 0
    assert dict(calls)["onboard"]["ALIGNER_SPINE_DB"] == str(spine.resolve()) and "parts_fold" in dict(calls)


def test_a_missing_default_parts_spine_stops_the_chain(monkeypatch, tmp_path):
    from lexeme_aligner import config
    monkeypatch.setattr(config, "PARTS_SPINE_DB", tmp_path / "absent.db")
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest"])
    with pytest.raises(SystemExit, match="no parts spine"):
        fc.main()


def test_target_parts_edition_on_source_parts(monkeypatch, tmp_path):
    """heb_scg-like: the view's chain runs on the parts spine, its target fold lands in PARTS_OUT, and the edition is source-folded and gets
    part-alignments like any other (Greek part -> Hebrew part)."""
    from lexeme_aligner import target_parts
    from lexeme_aligner.config import PARTS_OUT
    spine = tmp_path / "parts.db"
    spine.write_bytes(b"")
    folds = []
    the_tag = fc._tag("xyz", "AAA", is_primary=True)
    monkeypatch.setattr(target_parts, "for_edition", lambda tag: (tmp_path / "a.parquet", {}) if tag == the_tag else None)
    monkeypatch.setattr(target_parts, "write_view", lambda *a, **k: {})
    monkeypatch.setattr(target_parts, "load_parts", lambda *a, **k: {})
    monkeypatch.setattr(target_parts, "content_priors", lambda *a, **k: {})
    monkeypatch.setattr(target_parts, "fold", lambda tag, vout, dest, view, usj: (folds.append(dest), {})[1])
    calls = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(fc, "_run", lambda mod, *a, env, **k: (calls.append((mod, [str(v) for v in a], env)), True)[1])
    monkeypatch.setattr(fc, "allowed_testaments", lambda iso, exclusions: {"nt"})
    monkeypatch.setattr(fc, "editions_for", lambda iso, testaments, cfg: [{"edition_code": "AAA"}])
    monkeypatch.setattr(sys, "argv", ["full_chain", "--iso", "xyz", "--skip-ingest", "--source-parts", str(spine)])
    tag = fc._tag("xyz", "AAA", is_primary=True)
    d = tmp_path / "pipeline/work/ingest-cache" / f"usj-{tag}"
    d.mkdir(parents=True)
    (d / "40-MAT.json").write_text("{}")
    assert fc.main() == 0
    assert folds == [PARTS_OUT]
    view_steps = [(m, e) for m, a, e in calls if m in ("run_pilot", "span_extension", "gapfill", "residual_align")]
    assert view_steps and all(e["ALIGNER_SPINE_DB"] == str(spine.resolve()) and "parts-view" in e["ALIGNER_OUT"] for _, e in view_steps)
    assert [_arg(a, "--tag") for m, a, _ in calls if m == "parts_fold"] == [tag]
    assert [_arg(a, "--iso") for m, a, _ in calls if m == "part_alignments"] == [tag]
