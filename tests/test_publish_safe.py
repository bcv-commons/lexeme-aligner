"""publish_safe: the safety properties of a partial publish (merge on the HF manifest, schema guard, staging, preflight)."""
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("publish_safe", Path(__file__).resolve().parents[1] / "pipeline/scripts/publish_safe.py")
ps = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ps)


def _m(langs, schema=("a", "b")):
    return {"schema": list(schema), "languages": langs}


def test_merge_replaces_only_the_selected_languages_and_keeps_the_published_schema():
    hf = _m({"aaa": {"rows": 1}, "bbb": {"rows": 2}, "ccc": {"rows": 3}})
    local = _m({"aaa": {"rows": 10}, "bbb": {"rows": 20}, "ccc": {"rows": 30}, "ddd": {"rows": 4}})
    out = ps.merge_manifest(hf, local, ["bbb", "ddd"])
    assert out["languages"] == {"aaa": {"rows": 1}, "bbb": {"rows": 20}, "ccc": {"rows": 3}, "ddd": {"rows": 4}}
    assert out["schema"] == ["a", "b"]                       # the schema comes from HF, never from the local manifest


def test_merge_never_drops_a_missing_selection_silently():
    with pytest.raises(KeyError):
        ps.merge_manifest(_m({}), _m({"aaa": {}}), ["zzz"])


def test_a_parquet_column_change_is_refused_but_extra_compact_documentation_is_allowed():
    assert ps.schema_conflict(_m({}), _m({})) is None
    assert "schema" in ps.schema_conflict(_m({}), _m({}, schema=("a", "b", "base_text")))                  # parquet: extra column = break
    assert ps.schema_conflict(_m({}), _m({}, schema=("a", "b", "new paragraph")), "compact") is None      # compact: additive docs only
    assert ps.schema_conflict(_m({}), _m({}, schema=("a", "CHANGED")), "compact")                           # a changed paragraph is refused
    assert "tokenizer_version" in ps.schema_conflict({"tokenizer_version": 1}, {"tokenizer_version": 2}, "compact")


def test_merged_top_level_takes_additive_compact_docs_from_local_only():
    hf, loc = _m({}), _m({}, schema=("a", "b", "new"))
    assert ps.merged_top_level(hf, loc, "compact")["schema"] == ["a", "b", "new"]
    assert ps.merged_top_level(hf, loc, "partition")["schema"] == ["a", "b"]


def test_running_isos_picks_up_languages_and_tags_being_processed():
    text = ("/x/.venv/bin/python3 -m lexeme_aligner.full_chain --iso rug --clean-out\n"
            "/x/.venv/bin/python3 -m lexeme_aligner.run_pilot --method eflomal --all --usj-dir u --iso rugwbt --publish-iso rug\n"
            "/usr/bin/python other_tool.py --iso zzz\n")
    assert ps.running_isos(text) == {"rug", "rugwbt"}


def test_staging_contains_only_the_current_selection_and_keeps_the_caches(tmp_path):
    src, stage = tmp_path / "src", tmp_path / "stage"
    for iso in ("aaa", "bbb", "ccc"):
        (src / f"iso={iso}").mkdir(parents=True)
        (src / f"iso={iso}/data.parquet").write_text(iso)
    stage.mkdir()
    (stage / ".publish_state.json").write_text("{}")
    (stage / ".publish_rate.json").write_text("{}")
    ps.stage_links(src, stage, ["iso=aaa/data.parquet", "iso=bbb/data.parquet"])
    ps.stage_links(src, stage, ["iso=ccc/data.parquet"])                      # a later, different selection
    left = sorted(str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file())
    assert left == [".publish_rate.json", ".publish_state.json", "iso=ccc/data.parquet"]
    assert (stage / "iso=ccc/data.parquet").stat().st_ino == (src / "iso=ccc/data.parquet").stat().st_ino   # a hard link, no copy


def _world(tmp_path, monkeypatch, rows=3, manifest_rows=3, books=("GEN",), files=None):
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq
    from lexeme_aligner import text_fingerprint as tf
    monkeypatch.setattr(ps, "REPO", tmp_path)
    usj = tmp_path / "pipeline/work/ingest-cache/usj-ed1/01-GEN.json"           # the edition's text: book files are named by its fingerprint
    usj.parent.mkdir(parents=True)
    usj.write_text(json.dumps({"type": "USJ", "content": [{"type": "chapter", "number": "1"}, {"type": "para", "marker": "p", "content": [
        {"type": "verse", "number": "1"}, "In the beginning"]}]}), encoding="utf-8")
    files = files or (f"GEN_{tf.book_file_hash(usj)}.json",)
    part = tmp_path / "publish/lexeme-alignments/iso=xx"
    part.mkdir(parents=True)
    pq.write_table(pa.table({"a": list(range(rows))}), part / "data.parquet")
    ed = tmp_path / "publish/part-alignments/x/xx/ED1"           # the registry's files (compact-alignments until 2026-12-03)
    ed.mkdir(parents=True)
    for f in files:
        (ed / f).write_text("{}")
    lex = {"languages": {"xx": {"rows": manifest_rows, "base_texts": ["ED1"]}}}
    comp = {"languages": {"xx": {"editions": {"ED1": {"tag": "ed1", "books": list(books)}}}}}
    return lex, comp


def test_preflight_passes_a_complete_current_language(tmp_path, monkeypatch):
    lex, comp = _world(tmp_path, monkeypatch)
    assert ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True) == []


def test_preflight_catches_each_unsafe_condition(tmp_path, monkeypatch):
    lex, comp = _world(tmp_path, monkeypatch, manifest_rows=99)
    why = " | ".join(ps.preflight("xx", {}, {"ed1"}, lex, comp, allow_stale=True))
    assert "3 rows but the manifest says 99" in why and "no pipeline_decisions ledger entry" in why and "running for it right now" in why
    lex, comp = _world(tmp_path / "w2", monkeypatch, books=("GEN", "EXO"))
    assert any("missing book files" in w for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True))
    lex["languages"]["xx"]["base_texts"] = ["ED1", "ED2"]
    assert any("no published edition (part-alignments) for edition" in w for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True))


def test_preflight_matches_a_hyphenated_edition_code_to_its_slugged_tag(tmp_path, monkeypatch):
    lex, comp = _world(tmp_path, monkeypatch)
    lex["languages"]["xx"]["base_texts"] = ["OGCB-GUJ"]                       # the edition code, as the pooled export names it
    comp["languages"]["xx"]["editions"] = {"xx_OGCB-GUJ": {"tag": "ogcb_guj", "books": ["GEN"]}}
    (tmp_path / "publish/part-alignments/x/xx/xx_OGCB-GUJ").mkdir(parents=True)
    assert not any("no published edition" in w for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True))


def test_preflight_leaves_out_a_language_unchanged_since_the_last_publish(tmp_path, monkeypatch):
    import os
    lex, comp = _world(tmp_path, monkeypatch)
    f = tmp_path / "publish/lexeme-alignments/iso=xx/data.parquet"
    os.utime(f, (1_700_000_000, 1_700_000_000))                               # 2023
    assert any("stale" in w for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=False))
    assert not any("stale" in w for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True))


def test_paths_info_batched_batches_and_waits_out_a_429():
    import types
    from huggingface_hub.errors import HfHubHTTPError

    calls, slept = [], []

    import httpx

    def Resp():
        return httpx.Response(429, headers={"Retry-After": "7"}, request=httpx.Request("GET", "https://huggingface.co/api/x"))

    class FakeApi:
        def __init__(self):
            self.failed = False

        def get_paths_info(self, repo, paths, repo_type=None):
            calls.append(list(paths))
            if len(calls) == 2 and not self.failed:        # the second batch is rate limited once
                self.failed = True
                raise HfHubHTTPError("429", response=Resp())
            return [types.SimpleNamespace(path=p) for p in paths if not p.endswith("missing")]

    paths = [f"iso={i:03d}/data.parquet" for i in range(250)] + ["iso=zzz/missing"]
    out = ps.paths_info_batched(FakeApi(), "r/x", paths, batch=100, sleep=slept.append)
    assert [len(c) for c in calls] == [100, 100, 100, 51]       # 3 full-size batches + the remainder, the 429'd one retried
    assert slept == [12.0]                                        # Retry-After 7 + 5
    assert "iso=000/data.parquet" in out and "iso=zzz/missing" not in out and len(out) == 250


def test_ready_report_splits_ready_from_blocked_with_reasons():
    ready, blocked = ps.ready_report(["nolang"], {}, set(), {"languages": {}}, {"languages": {}}, False)
    assert ready == [] and blocked["nolang"] == ["no lexeme-alignments manifest entry"]
    ready2, blocked2 = ps.ready_report([], {}, set(), {"languages": {}}, {"languages": {}}, False)
    assert ready2 == [] and blocked2 == {}


def test_sync_ledger_refreshes_stale_copies_and_skips_missing_roots(tmp_path):
    src = tmp_path / "config_ledger.json"
    src.write_text('{"a": 1, "b": 2}', encoding="utf-8")
    fresh, stale, missing = tmp_path / "fresh", tmp_path / "stale", tmp_path / "missing"
    fresh.mkdir()
    stale.mkdir()
    (fresh / "pipeline_decisions.json").write_text('{"a": 1, "b": 2}', encoding="utf-8")
    (stale / "pipeline_decisions.json").write_text('{"a": 1}', encoding="utf-8")
    updated = ps.sync_ledger([fresh, stale, missing], src)
    assert updated == [stale]                                          # only the stale one was rewritten, the missing root is ignored
    assert (stale / "pipeline_decisions.json").read_text() == '{"a": 1, "b": 2}'
    assert ps.sync_ledger([fresh, stale], src) == []                   # idempotent
    assert ps.sync_ledger([stale], tmp_path / "nope.json") == []       # no source -> nothing to do


def test_forget_pushed_drops_only_the_named_paths_from_the_cache(tmp_path):
    import json
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / ".publish_state.json").write_text(json.dumps({"org/repo": {"a.json": "sha-a", "b.json": {"sha256": "sha-b"}, "c.json": "sha-c"},
                                                           "org/other": {"a.json": "keep"}}), encoding="utf-8")
    assert ps.forget_pushed(stage, "org/repo", ["a.json", "b.json", "missing.json"]) == 2
    st = json.loads((stage / ".publish_state.json").read_text())
    assert st["org/repo"] == {"c.json": "sha-c"} and st["org/other"] == {"a.json": "keep"}
    assert ps.forget_pushed(tmp_path / "nowhere", "org/repo", ["a.json"]) == 0


def test_default_datasets_use_the_ubs_senses_not_the_legacy_ones():
    assert ps.DEFAULT == ["lexeme-alignments", "senses_attested", "part-alignments"]     # compact frozen 2026-11-23
    assert ps.DATASETS["senses_attested"] == ("bcv-commons/senses-attested", "partition")
    assert ps.DATASETS["senses_attested_bhsa"][0] == "bcv-commons/senses-attested-bhsa" and "senses_attested_bhsa" not in ps.DEFAULT          # legacy still reachable, only explicitly
    assert ps.NO_LEDGER == {"senses_attested", "full-alignments-manual", "full-alignments-manual-sa", "full-alignments-llm",
                            "bantu-noun-classes"}


def test_ubs_partition_selection_has_no_ledger_when_the_root_has_none(tmp_path):
    root = tmp_path / "senses_attested"
    (root / "iso=tgl").mkdir(parents=True)
    (root / "iso=tgl/data.parquet").write_bytes(b"x")
    (root / "README.md").write_text("card")
    got = ps.selected_files("senses_attested", "partition", ["tgl", "zzz"], root)
    assert got == ["iso=tgl/data.parquet", "README.md"]          # no pipeline_decisions.json, languages without a partition skipped


def test_schema_change_needs_every_language():
    schema_change_scope = ps.schema_change_scope
    hf = {"languages": {"a": {}, "b": {}}}
    local = {"languages": {"a": {}, "b": {}, "c": {}}}
    assert schema_change_scope(hf, local, ["a", "b", "c"]) is None
    assert "1 language" in schema_change_scope(hf, local, ["a", "b"])
    assert "1 language" in schema_change_scope(hf, local, ["a", "c"])


def test_full_alignment_manual_datasets_are_explicit_only_and_carry_every_layer_file(tmp_path):
    assert ps.DATASETS["full-alignments-manual"] == ("bcv-commons/full-alignments-manual", "fullalign")
    assert ps.DATASETS["full-alignments-manual-sa"] == ("bcv-commons/full-alignments-manual-sa", "fullalign")
    assert not {"full-alignments-manual", "full-alignments-manual-sa"} & set(ps.DEFAULT)
    root = tmp_path / "full-alignments-manual"
    d = root / "e/eng/eng_BSB+manual+clear"
    d.mkdir(parents=True)
    for f in ("GEN_1a2b3.json", "GEN_1a2b3.meta.json", "_layer.json"):
        (d / f).write_text("{}")
    (root / "README.md").write_text("card")
    got = ps.selected_files("full-alignments-manual", "fullalign", ["eng"], root)
    assert got == ["e/eng/eng_BSB+manual+clear/GEN_1a2b3.json", "e/eng/eng_BSB+manual+clear/GEN_1a2b3.meta.json",
                   "e/eng/eng_BSB+manual+clear/_layer.json", "README.md"]           # main + meta + profile table in ONE repo


def test_part_alignments_files_split_and_preflight(tmp_path):
    root = tmp_path / "pa"
    ed = root / "f" / "fra" / "x"
    ed.mkdir(parents=True)
    for n in ("MRK_0000abcd.json", "MRK_0000abcd.meta.json", "MRK_0000abcd.extra.json", "_fingerprints.txt"):
        (ed / n).write_text("[]")
    (root / "_index").mkdir()
    for n in ("MRK_parts.json", "MRK.json", "MRK_units.json"):
        (root / "_index" / n).write_text("{}")
    (root / "fold.py").write_text("")
    files = ps.selected_files("part-alignments", "parts", ["fra"], root)        # the builder's MRK_parts.json stays local
    assert files == ["_index/MRK.json", "_index/MRK_units.json", "f/fra/x/MRK_0000abcd.json", "f/fra/x/_fingerprints.txt", "fold.py"]
    assert ps.layer_files(["fra"], "meta", root, "part-alignments") == ["f/fra/x/MRK_0000abcd.meta.json"]
    comp = {"languages": {"fra": {"editions": {"x": {"books": ["MRK"]}, "y": {"books": ["MRK"]}}}}}
    pa = {"languages": {"fra": {"editions": {"x": {"books": ["MRK", "LUK"]}}}}}
    why = ps.parts_problems("fra", comp, pa, root)
    assert any("LUK" in w for w in why) and any("edition y" in w for w in why)


def test_compact_is_frozen():
    assert "compact-alignments" in ps.FROZEN and "compact-alignments" not in ps.DEFAULT


def test_part_alignments_llm_layers_follow_hold_and_licence(tmp_path):
    local = {"languages": {"heb": {"editions": {"heb_scg": {}, "heb_scg+llm+jev-v4": {}, "HEBM95+llm+jev-v4": {}, "x_ed+llm+jev-v4": {}}}}}
    cfg = {"open_licence": r"public\s*domain", "hold": {"HEBM95+llm+jev-v4": {"reason": "internal"}},
           "text_licences": {"heb_scg": {"licence": "Public Domain"}}}
    held = ps.pa_held_layers(local, cfg, {}, repo=tmp_path)
    assert set(held) == {"HEBM95+llm+jev-v4", "x_ed+llm+jev-v4"}
    assert set(ps.pa_drop_held(local, set(held))["languages"]["heb"]["editions"]) == {"heb_scg", "heb_scg+llm+jev-v4"}
    root = tmp_path / "pa"
    for ed in ("heb_scg+llm+jev-v4", "HEBM95+llm+jev-v4"):
        (root / "h" / "heb" / ed).mkdir(parents=True)
        (root / "h" / "heb" / ed / "MRK_00000000.json").write_text("[]")
    files = ps.selected_files("part-alignments", "parts", ["heb"], root, set(held))
    assert files == ["h/heb/heb_scg+llm+jev-v4/MRK_00000000.json"]


def test_an_editions_own_index_folder_is_published_with_it(tmp_path):
    """An edition aligned against another NT source names its index folder in its manifest entry: that folder goes out with it."""
    root = tmp_path / "pa"
    for ed in ("swh_x", "swh-h_x"):
        (root / "s" / "swh" / ed).mkdir(parents=True)
        (root / "s" / "swh" / ed / "MRK_00000000.json").write_text("[]")
    for folder, names in (("_index", ["MRK_parts.json", "MRK.json", "MRK_units.json"]),
                          ("_index-heb_scg", ["MRK_parts.json", "MRK.json", "MRK_units.json", "_source.json", "verse_keys.tsv"])):
        (root / folder).mkdir()
        for n in names:
            (root / folder / n).write_text("{}")
    man = {"languages": {"swh": {"editions": {"swh_x": {}, "swh-h_x": {"index": "_index-heb_scg"}}}, "fra": {"editions": {"fra_x": {}}}}}
    (root / "manifest.json").write_text(json.dumps(man))
    assert ps.parts_index_folders(root, ["swh"]) == {"_index-heb_scg"} and ps.parts_index_folders(root, ["fra"]) == set()
    assert ps.parts_index_folders(root, ["swh"], {"swh-h_x"}) == set()                    # a held edition brings nothing along
    files = ps.selected_files("part-alignments", "parts", ["swh"], root)
    assert {"_index-heb_scg/MRK.json", "_index-heb_scg/MRK_units.json", "_index-heb_scg/_source.json", "_index-heb_scg/verse_keys.tsv",
            "_index/MRK.json", "_index/MRK_units.json"} <= set(files) and not [f for f in files if f.endswith("_parts.json")]
    assert not [f for f in ps.selected_files("part-alignments", "parts", ["fra"], root) if f.startswith("_index-heb_scg")]


def _tables_root(tmp_path):
    root = tmp_path / "publish" / "bantu-noun-classes"
    for rel in ("swh/swh_ulb/classes.tsv", "swh/swh_ulb/nouns.tsv", "nde/nde_bib/nouns.tsv", "family/rows.tsv",
                "family/bantu/classes.tsv", "editions.tsv", "README.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x")
    (root / "manifest.json").write_text(json.dumps({"schema": "bantu-noun-classes/1", "languages": {"swh": {}, "nde": {}}}))
    return root


def test_bantu_noun_classes_is_explicit_only_and_carries_editions_plus_shared_tables(tmp_path):
    assert ps.DATASETS["bantu-noun-classes"] == ("bcv-commons/bantu-noun-classes", "tables")
    assert "bantu-noun-classes" not in ps.DEFAULT and "bantu-noun-classes" in ps.NO_LEDGER
    got = ps.selected_files("bantu-noun-classes", "tables", ["swh"], _tables_root(tmp_path))
    assert got == ["family/bantu/classes.tsv", "family/rows.tsv", "swh/swh_ulb/classes.tsv", "swh/swh_ulb/nouns.tsv",
                   "README.md", "editions.tsv"]                         # another language's edition files are not selected


def test_bantu_noun_classes_refuses_a_partial_publish(tmp_path, monkeypatch):
    _tables_root(tmp_path)
    monkeypatch.setattr(ps, "REPO", tmp_path)
    with pytest.raises(SystemExit, match="REFUSING a partial publish"):
        ps.publish_dataset("bantu-noun-classes", ["swh"], False, 200, tmp_path / "scratch")


def test_preflight_checks_an_edition_only_part_alignments_has(tmp_path):
    root = tmp_path / "pa"
    ed = root / "s" / "swh" / "swh-h_x"
    ed.mkdir(parents=True)
    (ed / "MRK_0000abcd.json").write_text("[]")
    comp = {"languages": {"swh": {"editions": {}}}}
    ok = {"languages": {"swh": {"editions": {"swh-h_x": {"books": ["MRK"], "index": "_index-heb_scg"}}}}}
    (root / "_index-heb_scg").mkdir()
    assert ps.parts_problems("swh", comp, ok, root) == ["part-alignments edition swh-h_x reads _index-heb_scg, which has no _source.json"]
    (root / "_index-heb_scg" / "_source.json").write_text("{}")
    assert ps.parts_problems("swh", comp, ok, root) == []
    short = {"languages": {"swh": {"editions": {"swh-h_x": {"books": ["MRK", "LUK"], "index": "_index-heb_scg"}}}}}
    assert any("LUK" in w for w in ps.parts_problems("swh", comp, short, root))


def test_carry_entry_keys_adds_the_numbering_to_the_same_build_only():
    local = {"languages": {
        "aaa": {"editions": {"aaa_x": {"tag": "aaa_x", "books": {"GEN": "GEN_1.json"}, "versification": "eng", "verse_map": "_versification_eng.json"}}},
        "bbb": {"editions": {"bbb_x": {"tag": "bbb_x", "books": {"GEN": "GEN_NEW.json"}, "versification": "org", "verse_map": "_versification_org.json"}}},
        "ccc": {"editions": {"ccc_x": {"tag": "ccc_x", "books": {"GEN": "GEN_3.json"}, "versification": "eng", "verse_map": "_versification_eng.json"}}},
        "ddd": {"editions": {"ddd_x": {"tag": "ddd_x", "books": {}, "versification": "eng", "verse_map": "_versification_eng.json"}}}}}
    merged = {"languages": {
        "aaa": {"editions": {"aaa_x": {"tag": "aaa_x", "books": {"GEN": "GEN_1.json"}, "methods": ["m"]}}},        # the same build: carried
        "bbb": {"editions": {"bbb_x": {"tag": "bbb_x", "books": {"GEN": "GEN_OLD.json"}}}},                        # another build: left
        "ccc": {"editions": {"ccc_x": {"tag": "ccc_x", "books": {"GEN": "GEN_3.json"}, "versification": "vul"}}},  # another value: left
        "ddd": {"editions": {"ddd_x": {"tag": "ddd_x", "books": {}}}},                                             # in this publish: not ours
        "eee": {"editions": {"eee_x": {"tag": "eee_x", "books": {}}}}}}                                            # not local: untouched
    got = ps.carry_entry_keys(merged, local, ["ddd"])
    assert got["carried"] == 1 and set(got["left"]) == {"bbb/bbb_x", "ccc/ccc_x"}
    assert merged["languages"]["aaa"]["editions"]["aaa_x"] == {"tag": "aaa_x", "books": {"GEN": "GEN_1.json"}, "methods": ["m"],
                                                                "versification": "eng", "verse_map": "_versification_eng.json"}
    assert "versification" not in merged["languages"]["bbb"]["editions"]["bbb_x"] and "versification" not in merged["languages"]["ddd"]["editions"]["ddd_x"]
    assert merged["languages"]["ccc"]["editions"]["ccc_x"]["versification"] == "vul"
    assert ps.carry_entry_keys(merged, local, ["ddd"])["carried"] == 0                    # a second pass changes nothing


def test_preflight_reads_the_part_alignments_files_and_the_compact_files_only_when_compact_is_published(tmp_path, monkeypatch):
    """Since 2026-12-03 the edition list is the edition registry and the book files checked are part-alignments'; the frozen
    compact-alignments (no longer rebuilt) is checked only when a run publishes it."""
    lex, comp = _world(tmp_path, monkeypatch)
    assert ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True) == []
    (tmp_path / "publish/compact-alignments").mkdir(parents=True)
    (tmp_path / "publish/compact-alignments/manifest.json").write_text(json.dumps(
        {"languages": {"xx": {"editions": {"ED1": {"tag": "ed1", "books": ["GEN"]}}}}}))
    assert any("compact edition ED1 is missing book files" in w
               for w in ps.preflight("xx", {"xx": {}}, set(), lex, comp, allow_stale=True, compact=True))


def test_published_stamps_record_a_push_and_drift_tells_in_step_from_ahead(tmp_path):
    """owner 2026-12-03: what is on HF per language, beside the manifest (published.json, never uploaded)."""
    local = {"languages": {"aa": {"rows": 1}, "bb": {"rows": 2}, "cc": {"rows": 3}}}
    ps.write_stamps(tmp_path, "o/r", "rev1", "2026-12-03", {"aa": local["languages"]["aa"], "bb": local["languages"]["bb"]})
    ps.write_stamps(tmp_path, "o/r-meta", "rev2", "2026-12-03", {"aa": None}, layer="meta")
    local["languages"]["bb"]["rows"] = 5                                     # rebuilt, not pushed
    st = ps.read_stamps(tmp_path)
    assert ps.drift(local, st) == {"in_step": ["aa"], "ahead": ["bb"], "never": ["cc"]}
    assert st["languages"]["aa"]["revision"] == "rev1" and st["layers"]["meta"]["languages"]["aa"] == {"revision": "rev2", "date": "2026-12-03"}
    assert ps.STAMPS_NAME not in ps.selected_files("lexeme-alignments", "partition", ["aa"], tmp_path)


def test_stamps_are_written_one_line_per_language():
    doc = {"format": "published/1", "repo": "o/r", "languages": {"aa": {"revision": "r1"}, "bb": {"revision": "r2"}},
           "layers": {"meta": {"repo": "o/m", "languages": {"aa": {"revision": "q"}}}}}
    text = ps.stamps_text(doc)
    assert json.loads(text) == doc
    assert sum('"aa": {"revision": "r1"}' in line for line in text.splitlines()) == 1


def test_index_pair_written_from_the_builders_index(tmp_path):
    from lexeme_aligner.index_split import join
    root = tmp_path / "pa"; (root / "_index").mkdir(parents=True)
    idx = {"MRK 1:1": {"units": [["410010010011", "stem", "a", 0], ["410010010012", "ending", "b", 0], ["41001001002141001001003 1", "stem", "c", 1]],
                       "tokens": [["41001001001", "746", 1, 0], ["41001001002+41001001003", "2424", 1, 2]]}}
    (root / "_index" / "MRK_parts.json").write_text(json.dumps(idx))
    assert ps.write_index_files(root, {"languages": {}}, []) == 2 and ps.write_index_files(root, {"languages": {}}, []) == 0
    base = json.loads((root / "_index" / "MRK.json").read_text()); units = json.loads((root / "_index" / "MRK_units.json").read_text())
    assert base["MRK 1:1"] == {"tokens": idx["MRK 1:1"]["tokens"], "unit_token": [0, 0, 1]}
    assert units["MRK 1:1"] == [["stem", "a"], ["ending", "b"], ["stem", "c", "41001001002141001001003 1"]] and join(base, units) == idx
