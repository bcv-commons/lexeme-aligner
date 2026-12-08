"""family_split.nouncut on a toy corpus (invented words) with a toy family table: the stages end to end, the pattern key choice
with a sticky key, the family data file, and the small pure rules."""
import collections
import csv
import gzip
import io
import json
import os
import pickle

import pytest

from family_split_toy import FAMILY, STEMS, toy_verses
from lexeme_aligner.family_split import family_data, nouncut, words
from lexeme_aligner.family_split.edition import Edition
from lexeme_aligner.family_split.nouncut import number, pairs, patterns, prep


@pytest.fixture
def toy_family(tmp_path):
    p = tmp_path / "toy-family.json"
    p.write_text(json.dumps(FAMILY), encoding="utf-8")
    family_data.use(p)
    yield p
    family_data.use(None)


@pytest.fixture
def ed(tmp_path, toy_family):
    ed = Edition("toy_one", "toy", tmp_path / "work")
    ed.data.mkdir(parents=True)
    with gzip.open(ed.raw, "wb") as f:
        pickle.dump(toy_verses(), f)
    return ed


def test_family_data_file(tmp_path, toy_family, monkeypatch):
    F = family_data.BANTU
    assert F.PROTO[1] == (("s", "o"), ("s", "o"), "sg") and F.PROTO[4] == (("n", ""), ("z", "i"), "pl")
    assert F.PAIRINGS == {(1, 2), (3, 4)} and F.REFLEX_OVERRIDE == {("z", "i"): ["z"]} and F.SUBJECT_FORMS == {1: {"a": 1.0}}
    assert F.PREFIXLESS == (4,) and F.LOCATIVE == (3,) and F.SAME == [frozenset({1, 3})] and F.ONE_FORM_PAIR == (3, 4)
    with pytest.raises(AttributeError):
        F.NO_SUCH_TABLE
    # a missing file is an error that names the file and the ways to give it; nothing falls back to a built-in table
    family_data.use(tmp_path / "nowhere.json")
    with pytest.raises(SystemExit) as e:
        family_data.BANTU.PROTO
    assert "nowhere.json" in str(e.value) and "--family-data" in str(e.value) and family_data.ENV in str(e.value)
    # the environment variable, when --family-data is not given
    family_data.use(None)
    monkeypatch.setenv(family_data.ENV, str(toy_family))
    assert family_data.path() == toy_family and family_data.BANTU.PROTO[2][2] == "pl"
    monkeypatch.delenv(family_data.ENV)
    assert family_data.path() == family_data.DEFAULT and family_data.DEFAULT.parts[-3:] == ("config", "family-internal", "bantu.json")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "something-else"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        family_data.load(bad)


def test_the_noun_cut_end_to_end(ed):
    ed.cache.mkdir(parents=True)
    (ed.cache / "toy_one.words.json.gz").write_bytes(b"stale")               # statistics from before this noun cut
    log = io.StringIO()
    res = nouncut.run(ed, log=log)
    assert res == {"nouns": 24, "classes": 6}
    assert not (ed.cache / "toy_one.words.json.gz").exists()                 # ... are dropped: they hold the nouns' classes
    nouns = list(csv.DictReader(open(ed.tables / "nouns.tsv", encoding="utf-8"), delimiter="\t"))
    assert {r["surface"] for r in nouns} == {p + STEMS[n] for n in range(12) for p in ("so", "ve")}
    for r in nouns:
        assert (r["augment"], r["prefix"], r["stem"]) == ("", r["surface"][:2], r["surface"][2:]) and r["basis"] == "both"
        assert r["class"] == ("1" if r["prefix"] == "so" else "2") and r["number"] == ("sg" if r["prefix"] == "so" else "pl")
        assert r["partner_surface"] == ("ve" if r["prefix"] == "so" else "so") + r["stem"] and r["iso"] == "toy" and r["edition"] == "toy_one"
    classes = list(csv.DictReader(open(ed.tables / "classes.tsv", encoding="utf-8"), delimiter="\t"))
    assert {(r["class"], r["role"], r["form"]) for r in classes} == {("1", "noun", "so-"), ("1", "of", "sa"), ("1", "subject", "so-"),
                                                                     ("2", "noun", "ve-"), ("2", "of", "va"), ("2", "subject", "ve-")}
    assert json.load(open(ed.base + ".lang.json"))["augment"] is False
    assert json.load(open(ed.base + ".key.json"))["rule"] == "of-old" and "pattern key: of-old" in log.getvalue()
    assert [p for p in ed.data.iterdir() if p.is_dir()] == []                # the halves' temporary folders are gone
    # the word statistics now read the noun classes: a verb's subject class is the class of its subject noun
    W = words.words(ed)
    assert W["solumega"]["subj"] == {"1": 12} and W["velumega"]["subj"] == {"2": 12} and W["so" + STEMS[0]]["pos"] == {"noun": 20}
    assert words.table(ed, "nouns")[0]["surface"].startswith(("so", "ve")) and words.table(ed, "no-such-table") == []


def test_pattern_key_sticky_fixed_and_given(ed, tmp_path):
    quiet = io.StringIO()
    sticky = tmp_path / "keys-sticky.json"
    sticky.write_text(json.dumps({"toy_one": "richer"}), encoding="utf-8")
    nouncut.run(ed, sticky=sticky, log=quiet)                               # both rules score alike: the edition keeps the key it had
    key = json.load(open(ed.base + ".key.json"))
    assert key["rule"] == "richer" and key["prior"] == "richer" and key["kept_prior"] is True
    assert key["tested"]["of-old"]["score"] == key["tested"]["richer"]["score"] == 24.0
    nouncut.run(ed, key="fixed", log=quiet)                                 # the key file is left as it is
    assert json.load(open(ed.base + ".key.json")) == key
    nouncut.run(ed, key="of-old", log=quiet)
    assert json.load(open(ed.base + ".key.json"))["rule"] == "of-old"
    (ed.work / "keys-sticky.json").write_text(json.dumps({"toy_one": "richer"}), encoding="utf-8")       # the default place of the sticky keys
    nouncut.run(ed, log=quiet)
    assert json.load(open(ed.base + ".key.json"))["kept_prior"] is True
    os.remove(ed.base + ".key.json")
    with pytest.raises(SystemExit):
        nouncut.run(ed, key="fixed", log=quiet)
    os.remove(ed.raw)                                                       # no dump: the error names the step that makes it
    with pytest.raises(SystemExit) as e:
        nouncut.run(ed, log=quiet)
    assert "dump" in str(e.value)


def test_halves_report(ed):
    res = nouncut.run(ed, halves_report=True, log=io.StringIO())
    assert res["halves"]["both+agreement+prefix"] == {"in_both_halves": 24, "same_class": 1.0}
    assert json.load(open(ed.base + ".halves.json")) == res["halves"]


def test_pairs_and_prefix_pairs():
    assert pairs.common_suffix("sokibo", "vekibo") == 4 and pairs.common_suffix("abc", "xyz") == 0
    V = toy_verses(n_nouns=5, times=2)
    toks, freq = pairs.noun_tokens(V)
    assert freq["so" + STEMS[0]] > 0 and all(num in ("sg", "pl") for _lex, num, _vi, _si, _ti in toks)
    found, _by, vowel_first = pairs.find_pairs(V, toks)
    assert vowel_first is False and {(p["a"], p["b"]) for p in found} == {("so", "ve")}
    assert {(p["sg"], p["pl"], p["stem"]) for p in found} == {("so" + STEMS[n], "ve" + STEMS[n], STEMS[n]) for n in range(5)}


def test_small_rules(toy_family):
    assert prep.one_syllable("le") and prep.one_syllable("kw") and prep.one_syllable("nga") and not prep.one_syllable("ale") and not prep.one_syllable("a")
    assert patterns.subject_marker("solumega") == "so" and patterns.subject_marker("alumega") == "a" and patterns.subject_marker("") is None
    assert patterns.best_ending({"sake": 10, "vake": 10, "kake": 10}) == "ake" and patterns.best_ending({"sake": 10, "vake": 10}) is None
    assert number.split_cv("cha") == ("ch", "a") and number.split_cv("a") == ("", "a") and number.split_cv("vy") == ("vy", "")
    assert number.plain("ŋámɛ") == "ngame"
    assert number.reflexes(("s", "o")) == ["s", "z", ""] and number.reflexes(("z", "i")) == ["z"]       # a shape with its own reflex set
    assert number.fit("so", ("s", "o")) == 1.0 and number.fit("zo", ("s", "o")) == pytest.approx(0.88) and number.fit("ko", ("s", "o")) == pytest.approx(0.4)
    assert number.fit(None, ("s", "o")) is None
    assert number.agreement_score({"subj": "a"}, 1) == pytest.approx(1.2)    # the class's subject form outside the regular fit (the family table)
    assert number.agreement_score({"subj": "a"}, 2) == pytest.approx(0.0) and number.agreement_score({}, 1) is None


def test_class_fix_is_off_unless_asked_for_and_takes_one_fault_at_a_time(monkeypatch):
    from lexeme_aligner.family_split.nouncut import pairs
    monkeypatch.delenv("FAMILY_SPLIT_CLASS_FIX", raising=False)
    assert not pairs.class_fix("glide")
    monkeypatch.setenv("FAMILY_SPLIT_CLASS_FIX", "glide,cap")
    assert pairs.class_fix("glide") and pairs.class_fix("cap") and not pairs.class_fix("pair")
    monkeypatch.setenv("FAMILY_SPLIT_CLASS_FIX", "1")
    assert all(map(pairs.class_fix, ("glide", "pair", "lone", "cap")))


def test_a_glide_between_a_consonant_prefix_and_the_shared_part_is_the_prefixs():
    from lexeme_aligner.family_split.nouncut.pairs import own_glide
    def cut(a, b, stem):
        p = {"a": a, "b": b, "stem": stem}
        own_glide(p)
        return p["a"], p["b"], p["stem"]
    assert cut("m", "", "wanalu") == ("mw", "w", "analu")
    assert cut("m", "wa", "limu") == ("m", "wa", "limu")          # both sides have a prefix
    assert cut("m", "", "telu") == ("m", "", "telu")              # no glide
    assert cut("", "ma", "wele") == ("", "ma", "wele")            # the prefix has its own vowel


def test_the_opening_of_a_noun_and_the_initial_vowel_an_edition_writes(toy_family):
    assert [number.open_of(w) for w in ("obulungi", "okwagala", "kitabu", "ente", "oba")] == ["obu", "okw", None, None, None]
    assert number.augment_vowels(["obulungi", "omuntalu"])["o"] == "u"                       # o-mu-: o copies u
    assert number.augment_vowels(["ubulungi", "umuntalu"]) == number.FAM.AUGMENT_VOWEL      # u-mu-: the family's table


def test_the_vowel_after_a_prefix_cut_before_it_tells_the_class(monkeypatch):
    monkeypatch.setattr(number, "fit", lambda form, proto: 1.0 if form == proto[0] + proto[1] else 0.6 if form[:1] == proto[0] else 0.0)
    monkeypatch.setattr(number, "reflexes", lambda proto: [proto[0], "ch"])
    monkeypatch.setattr(number, "FAM", type("F", (), {"VREFLEX": {"i": ["i"], "u": ["u"], "a": ["a"]}}))
    f = number.fit_next
    assert f("b", "igambo", ("b", "i")) == 1.0 and f("b", "igambo", ("b", "u")) == 0.3      # bi-, not bu-
    assert f("b", "yambalo", ("b", "i")) == 1.0                                             # the glide of i
    assert f("ch", "umba", ("k", "u")) == 0.0 and f("b", "lala", ("b", "u")) == 0.6         # a changed consonant, no vowel: nothing is added


def test_fill_is_not_part_of_1(monkeypatch):
    monkeypatch.setenv("FAMILY_SPLIT_CLASS_FIX", "1")
    assert pairs.class_fix("vowel") and not pairs.class_fix("fill")


def test_weak_pair_drops_words_that_only_end_alike():
    C = collections.Counter
    row = lambda sg, pl, score: {"sg": sg, "pl": pl, "score": score}
    # 'heaven' stands for the singular far more often than the word taken for its singular
    assert pairs.weak_pair(row("olugulu", "igulu", 0.02), {"sg": C(olugulu=4, igulu=143), "pl": C(igulu=82)})
    # 'face' and 'eyes' share two letters
    assert pairs.weak_pair(row("obuso", "méeso", 0.18), {"sg": C(obuso=16, méeso=15), "pl": C(méeso=4)})
    # a true pair: the tone mark does not shorten the shared ending
    assert not pairs.weak_pair(row("omukóno", "emikono", 0.13), {"sg": C(omukóno=20, emikono=3), "pl": C(emikono=9)})
    # two letters, but the usual forms of the word
    assert not pairs.weak_pair(row("elíiso", "améeso", 0.39), {"sg": C(elíiso=22), "pl": C(améeso=37)})


def test_weak_is_not_part_of_the_general_switch(monkeypatch):
    monkeypatch.setenv("FAMILY_SPLIT_CLASS_FIX", "1")
    assert not pairs.class_fix("weak")
    monkeypatch.setenv("FAMILY_SPLIT_CLASS_FIX", "weak")
    assert pairs.class_fix("weak")
