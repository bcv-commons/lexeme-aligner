"""family_split.verdict (rule split-evidence-2026-12-01) on a toy language: the measures, the placebo and its margin, the three
verdicts, closing one kind of cut, and the held-out run."""
import json

import pytest

from family_split_toy import toy, toy_edition
from lexeme_aligner.family_split import verdict
from lexeme_aligner.family_split.bantu import split


def test_core_is_the_longest_part_and_never_a_final_single_vowel_among_equals():
    assert verdict.core_index(["ta", "mi", "lumeg", "a"]) == 2
    assert verdict.core_index(["ab", "cd", "e"]) == 1          # of equals the last one ...
    assert verdict.core_index(["a", "b"]) == 0                 # ... that is not a final single letter
    assert verdict.core_index(["lumeg"]) == 0


def test_placebo_moves_every_cut_by_one_letter_and_keeps_the_word():
    assert verdict.placebo(["ta", "mi", "lum", "a"]) == ["tam", "il", "u", "ma"]      # the last cut cannot go right: it goes left
    assert verdict.placebo(["ta", "luma"]) == ["tal", "uma"]
    W, S, _L = toy()
    for w, ps in S.items():
        p = verdict.placebo(ps)
        assert "".join(p) == w and len(p) == len(ps) and p != ps


def test_measures_of_the_intended_split():
    W, S, _L = toy()
    m = verdict.measure(S, W)
    assert m["divided"] == m["verb_divided"] == m["noun_divided"] == 1.0
    assert m["reuse"] == m["reuse_divided"] == 1.0             # every root stands in several frames, every noun stem in two
    assert m["coherence"] == pytest.approx(1.0)                # the words of one root render one source word
    assert m["closed"] == 1.0 and m["forms_for_90"] <= 8       # 4 subjects, 1 tense, 2 finals, 2 noun prefixes
    assert 0 < m["economy"] < 1
    g = m["_grounded_forms"]                                   # a subject form predicts the source verb's person on unseen word types
    assert g[("<", "ta")][0] == "p:third.singular" and g[("<", "mi")][0] == "t:past"
    whole = verdict.measure({w: [w] for w in W}, W)
    assert whole["divided"] == 0 and whole["reuse"] == 0 and whole["coherence"] == 0


def test_the_intended_split_passes_on_its_margin_over_the_placebo_and_the_shifted_split_does_not():
    W, S, _L = toy()
    good = verdict.judge(S, W)
    assert good["rule"] == verdict.RULE == "split-evidence-2026-12-01"
    assert good["verdict"] == "parts" and good["why"] == []
    assert good["margin"]["coherence"] >= verdict.PLACE["coherence"] and good["margin"]["closed"] >= verdict.PLACE["closed"]
    assert good["evidence"] == pytest.approx(good["measures"]["reuse"] * (good["margin"]["coherence"] + good["margin"]["closed"]), abs=2e-3)
    assert verdict.evidence(S, W) == pytest.approx(good["evidence"], abs=1e-3)
    shifted = {w: verdict.placebo(ps) for w, ps in S.items()}
    bad = verdict.judge(shifted, W)
    assert bad["verdict"] == "split needs work"
    assert bad["margin"]["coherence"] < verdict.PLACE["coherence"] and bad["evidence"] < 0 < good["evidence"]
    assert any("coherence margin over placebo" in x for x in bad["why"])


def test_too_little_cut_is_thin_and_no_cut_is_never_called_words():
    W, S, _L = toy()
    half = {w: (ps if len(ps) == 2 or w.startswith(("ta", "ko")) else [w]) for w, ps in S.items()}     # half the verbs left whole
    j = verdict.judge(half, W)
    assert j["verdict"] == "parts, thin" and j["why"] == ["verb_divided 0.50 < 0.8"]
    none = verdict.judge({w: [w] for w in W}, W)
    assert none["verdict"] == "split needs work" and "words" not in none["verdict"]
    assert verdict.judge({}, W)["verdict"] == "split needs work"                 # a word the split does not know stays whole


def test_closing_one_kind_of_cut():
    W, _S, L = toy()
    w = "tamilumega"
    assert w in L
    assert verdict.without(L, "v.final")[w] == ["ta", "mi", "lumega"]            # a suffix kind joins its left neighbour
    assert verdict.without(L, "v.subject")[w] == ["tami", "lumeg", "a"]          # a prefix kind joins its right neighbour
    assert verdict.without(L, "v.tam")[w] == ["ta", "milumeg", "a"]
    cuts = verdict.which_cuts(L, W)
    assert set(cuts) == {"v.subject", "v.tam", "v.final", "n.class"} and cuts["v.subject"] > 0
    k = verdict.by_kind(L, W)
    assert k["v.subject"]["tokens"] == 39 * 4 * 2 * 2 * 6       # roots x subjects x tenses x finals x 6 tokens each
    assert k["v.subject"]["forms"] == 4 and k["v.subject"]["top20"] == 1.0 and set(k["v.subject"]["top"]) == {"ta", "ko", "zu", "ni"}


def test_main_reads_the_saved_split_and_writes_the_verdict(tmp_path):
    W, _S, L = toy()
    ed = toy_edition(tmp_path, W)
    split.save(ed, L, {"tag": ed.tag})
    r = verdict.main(ed)
    assert r["verdict"] == "parts" and set(r["which_cuts"]) == {"v.subject", "v.tam", "v.final", "n.class"}
    assert json.load(open(ed.out / "toy_one.verdict.json", encoding="utf-8")) == json.loads(json.dumps(r))
    assert verdict.load_split(ed.out / "toy_one.split.json.gz")["tamilumega"] == [("ta", "v.subject"), ("mi", "v.tam"), ("lumeg", "v.root"), ("a", "v.final")]


def test_heldout_learns_on_one_half_and_judges_on_the_other(tmp_path):
    W, _S, L = toy()
    ed = toy_edition(tmp_path, W)                               # the toy halves hold the same statistics
    split.save(ed, L, {"tag": ed.tag})
    seen = []

    def analyse(WA):
        seen.append(len(WA))
        return L, {}, None
    r = verdict.heldout(ed, analyse)
    assert seen == [len(W), len(W)]
    assert r["in_sample"]["verdict"] == "parts" and [h["verdict"] for h in r["held_out"]] == ["parts", "parts"]
    assert r["held_out"][0]["tokens_of_seen_words"] == 1.0
    assert json.load(open(ed.out / "toy_one.heldout.json", encoding="utf-8"))["tag"] == "toy_one"
