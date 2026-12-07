"""edition_registry: the published editions per language, read from the part-alignments manifest (the compact manifest until
2026-12-03), one entry per text."""
import json

from lexeme_aligner import edition_registry as R

DOC = {"format": "x", "languages": {
    "swh": {"editions": {
        "swh_ulb": {"tag": "swh_ulb", "books": ["GEN", "MAT"]},
        "swh-hm_ulb": {"tag": "swh_ulb", "books": ["MAT"], "nt_source": {"edition": "heb_scg"}, "index": "_index-heb_scg"},
        "swh_ulb+parts": {"tag": "swh_ulb", "books": ["GEN", "MAT"], "parts": {"link": "parts"}, "parts_of": "swh_ulb"},
        "swh_bib": {"tag": "swh_bib", "books": ["GEN"], "statistics_pool": False}}},
    "heb": {"editions": {"heb_scg+llm+jev-v4": {"tag": "heb_scg", "books": ["GAL"], "cell": "x"}}}}}


def test_the_registry_keeps_one_entry_per_text():
    r = R.load(DOC)
    assert sorted(r["languages"]["swh"]["editions"]) == ["swh_bib", "swh_ulb"]          # not its Hebrew-sourced NT, not its all-parts version
    assert r["languages"]["heb"]["editions"] == {}                                        # an LLM layer is no edition of its own
    assert r["languages"]["swh"]["editions"]["swh_bib"]["statistics_pool"] is False      # flags kept
    assert r["format"] == "x" and DOC["languages"]["swh"]["editions"]["swh-hm_ulb"]       # the input is not changed


def test_the_registry_reads_a_file_and_a_missing_file_is_empty(tmp_path):
    fp = tmp_path / "manifest.json"
    fp.write_text(json.dumps(DOC))
    assert sorted(R.load(fp)["languages"]["swh"]["editions"]) == ["swh_bib", "swh_ulb"]
    assert R.load(tmp_path / "none.json") == {"languages": {}}
