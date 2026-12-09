"""publish_safe: the verse-label files (the edition's own verse label per line of the parts index; bibel.wiki 2026-12-09)."""
import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location("publish_safe", Path(__file__).resolve().parents[1] / "pipeline/scripts/publish_safe.py")
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)


def _setup(root: Path) -> dict:
    (root / "_index").mkdir(parents=True)
    (root / "_index" / "_versification_eng.json").write_text(json.dumps(
        {"scheme": "eng", "map": {"GEN 32:1": "GEN 31:55", "GEN 32:2": "GEN 32:1", "PSA 3:1": "PSA 3:title"}}), encoding="utf-8")
    (root / "_index" / "GEN_parts.json").write_text(json.dumps({"GEN 31:54": {}, "GEN 32:1": {}, "GEN 32:2": {}, "GEN 32:3": {}}), encoding="utf-8")
    (root / "_index" / "PSA_parts.json").write_text(json.dumps({"PSA 3:1": {}, "PSA 3:2": {}}), encoding="utf-8")
    return {"languages": {"eng": {"editions": {"a": {"verse_map": "_versification_eng.json"}, "b": {"verse_map": "_versification_eng.json"}}},
                          "xyz": {"editions": {"c": {"verse_map": None}}}}}


def test_labels_follow_the_map_in_index_order(tmp_path):
    local = _setup(tmp_path)
    assert ps.write_verse_labels(tmp_path, local, ["eng"]) == 2
    d = tmp_path / "_index" / "verses" / "_versification_eng"
    assert json.loads((d / "GEN.json").read_text()) == ["31:54", "31:55", "32:1", "32:3"]
    assert json.loads((d / "PSA.json").read_text()) == ["3:title", "3:2"]


def test_shared_by_editions_and_rewritten_only_on_change(tmp_path):
    local = _setup(tmp_path)
    assert ps.write_verse_labels(tmp_path, local, ["eng"]) == 2
    assert ps.write_verse_labels(tmp_path, local, ["eng"]) == 0
    assert ps.write_verse_labels(tmp_path, local, ["xyz"]) == 0      # no map: no file


def test_selected_for_upload(tmp_path, monkeypatch):
    local = _setup(tmp_path)
    (tmp_path / "manifest.json").write_text(json.dumps(local), encoding="utf-8")
    ps.write_verse_labels(tmp_path, local, ["eng"])
    monkeypatch.setattr(ps.compact_layers, "layer_of", lambda f, *a: "main")
    files = ps.selected_files("part-alignments", "parts", ["eng"], tmp_path)
    assert "_index/verses/_versification_eng/GEN.json" in files and "_index/verses/_versification_eng/PSA.json" in files
    assert len(files) == len(set(files))
