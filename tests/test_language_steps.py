"""language_steps: the language's steps on a built edition run once, in order, and only for languages the config names."""
import json

from lexeme_aligner import language_steps as ls, language_switches as lsw


def test_at_build_switch(monkeypatch):
    assert ls.at_build()
    monkeypatch.setenv("ALIGNER_AFTER_BUILD", "0")
    assert not ls.at_build()


def test_nothing_for_a_language_without_steps_or_a_layer(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"languages": {
        "deu": {"editions": {"deu_x": {"books": {}}}}, "swh": {"editions": {"swh_x+llm+a": {"source": "llm", "books": {}}}}}}), encoding="utf-8")
    assert ls.after_build(tmp_path, "deu", "deu_x", tmp_path) == {}
    assert ls.after_build(tmp_path, "swh", "swh_x+llm+a", tmp_path) == {}


def test_an_edition_that_carries_the_step_is_left(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"languages": {
        "swh": {"editions": {"swh_x": {"books": {}, "kind_mismatch": "done"}}}}}), encoding="utf-8")
    assert ls.after_build(tmp_path, "swh", "swh_x", tmp_path) == {}


def test_every_switch_names_where_it_was_measured():
    cfg = lsw._config()
    for name in ("grammar_words", "verb_article_drop", "reattach", "verb_complex", "kind_mismatch", "trust_score"):
        for iso, e in cfg[name].items():
            assert lsw.measured_on(name, iso), (name, iso)
            assert "editions" not in e and "mark_editions" not in e, (name, iso)      # no switch is limited to an edition list
            assert lsw.carried_note(name, iso, lsw.measured_on(name, iso)[0]) == "" and "CARRIED" in lsw.carried_note(name, iso, "another")
