"""language_switches: the per-language switches of the part-alignments builder (owner 2026-12-09)."""
from lexeme_aligner import language_switches as ls


def test_settings(monkeypatch):
    monkeypatch.delenv("ALIGNER_GRAMMAR_WORDS", raising=False)
    assert ls.setting("grammar_words", "eng") and ls.setting("verb_article_drop", "eng")
    assert not ls.setting("grammar_words", "spa") and not ls.setting("verb_article_drop", "spa")
    monkeypatch.setenv("ALIGNER_GRAMMAR_WORDS", "0")
    assert not ls.setting("grammar_words", "eng")


def test_positions_round_trip():
    assert ls.positions("3-5,7") == [3, 4, 5, 7]
    assert ls.fmt([7, 3, 4, 5]) == "3-5,7" and ls.fmt([2]) == "2"


def test_grammar_words_widens_the_verb_only():
    words = ["and", "he", "will", "go", "home"]
    toks = [["k1", "x", 0, 0], ["v1", "y", 1, 1], ["n1", "z", 1, 2]]
    word_of = {"k1": "k1", "v1": "v1", "n1": "n1"}
    feat = {"v1": ("grc", {"verb person+number": "3s", "verb form": "future indicative"})}
    ls._table.cache_clear()
    monkey = {("grc", "verb person+number", "3s"): {"he"}, ("grc", "verb form", "future indicative"): {"will"}}
    orig = ls._table
    ls._table = lambda iso: monkey
    try:
        out, n = ls.grammar_words_entry("0:0 1:3 2:4", toks, words, "eng", word_of, feat)
    finally:
        ls._table = orig
    assert out == "0:0 1:1-3 2:4" and n == 1                   # "and" is claimed: the walk stops before it


def test_article_drop_keeps_meta_aligned():
    fin = next(iter(ls.finite_verbs()))
    toks = [[fin, "1961", 1, 0], ["k2", "3117", 1, 1]]
    words = ["the", "days"]
    assert ls.drop_srcords("0:0 1:1", toks, words, {"the"}) == {0}
    entry, vals = ls.remove_links("0:0 1:1", {"method": "eE", "conf": "12", "rend": "5 7", "rule": "0:x:1 1:y:2", "contested": ""}, {0})
    assert entry == "1:1" and vals == {"method": "E", "conf": "2", "rend": "7", "rule": "1:y:2", "contested": ""}


def test_article_words_needs_the_article_majority():
    tok = lambda o, lex: ["k%d" % o, lex, 0, o]
    verses = [("0:0", [tok(0, "1886a")], ["the"])] * 200 + [("0:0", [tok(0, "3117")], ["the"])] * 150
    assert ls.article_words(verses) == {"the"}
    assert ls.article_words(verses[:199]) == set()            # fewer than 200 links from the article
