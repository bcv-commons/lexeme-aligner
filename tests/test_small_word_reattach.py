from lexeme_aligner import small_word_reattach as swr

TAB = {"of": {"of"}, "the": {"the"}, "possessive": {"his"}, "to": {"to"}}


def _f(lex, cont=True, kind="stem", state="", case="", verb=False):
    return {"lex": lex, "cont": cont, "kind": kind, "state": state, "case": case, "verb": verb}


def test_of_moves_from_construct_noun_to_next_word():
    # "the house of the king": Hebrew construct noun (word 1) + king (word 2); "of" (2) sits on word 1
    units = [["0100100100111", "stem", "x", 0], ["0100100100211", "stem", "y", 1]]
    tokens = [["010010010011", "1004", 1, 0], ["010010010021", "4428", 1, 1]]
    F = {"01001001001": [_f("hbo:1004", state="construct")], "01001001002": [_f("hbo:4428", state="absolute")]}
    new, moves, origin = swr.reattach("0:1-2 1:4", units, tokens, ["the", "house", "of", "the", "king"], F, TAB)
    assert new == "0:1 1:2,4" and [m[0] for m in moves] == ["of-construct"] and origin == {}


def test_rule_not_listed_does_nothing():
    units = [["0100100100111", "stem", "x", 0], ["0100100100211", "stem", "y", 1]]
    tokens = [["010010010011", "1004", 1, 0], ["010010010021", "4428", 1, 1]]
    F = {"01001001001": [_f("hbo:1004", state="construct")], "01001001002": [_f("hbo:4428")]}
    assert swr.reattach("0:1-2 1:4", units, tokens, ["the", "house", "of", "the", "king"], F, TAB, rules=("the-construct",))[1] == []


def test_possessive_to_unlinked_greek_pronoun_makes_new_item_and_realigns_meta():
    # article (word 1) holds "his"; noun (word 2); unlinked genitive pronoun (word 3)
    units = [["4000100100111", "fused", "o", 0], ["4000100100211", "stem", "n", 1], ["4000100100311", "stem", "a", 2]]
    tokens = [["40001001001", "3588", 0, 0], ["40001001002", "3686", 1, 1], ["40001001003", "846", 0, 2]]
    F = {"40001001001": [_f("grc:3588", cont=False)], "40001001002": [_f("grc:3686", case="nominative")],
         "40001001003": [_f("grc:846", cont=False, case="genitive")]}
    new, moves, origin = swr.reattach("0:0 1:1", units, tokens, ["his", "name"], F, TAB)
    assert new == "1:1 2:0" and origin == {2: 0} and moves[0][0] == "possessive-pronoun"
    vals = swr.realign("0:0 1:1", new, origin, {"method": "eg", "conf": "12", "pairs": "5 7", "dom": "1 0", "low": "0:0"})
    assert vals["method"] == "ge" and vals["conf"] == "21" and vals["pairs"] == "7 0" and vals["dom"] == "0 1"


def test_entry_with_unknown_item_is_left_alone():
    assert swr.reattach("0:_ 1:1", [["a" * 13, "stem", "", 0]] * 2, [], ["x", "y"], {}, TAB)[1] == []


def test_spanish_setting_and_table():
    """Spanish (reattach_spa_v1): the two possessive rules only, with a table of its own; the table equals the measured one's list."""
    import json
    from lexeme_aligner import language_switches as lsw
    cfg = lsw._config()["reattach"]["spa"]
    assert cfg["value"] == ["possessive-suffix", "possessive-pronoun"]
    tab = swr.table(cfg["table"])
    assert set(tab) == {"possessive"} and {"su", "sus", "nuestro"} <= tab["possessive"]
    measured = swr.REPO / "pipeline/work/reattach-other/reattach.spa.json"
    if measured.exists():
        assert tab["possessive"] == set(json.loads(measured.read_text(encoding="utf-8"))["possessive"])


def _son_of_god(giver):
    # "son of God": word 1 (`giver`) holds "son of"; word 2 = genitive noun God, linked after "of"
    units = [["4000100100111", "stem", "n", 0], ["4000100100211", "stem", "g", 1]]
    tokens = [["40001001001", "5207", 1, 0], ["40001001002", "2316", 1, 1]]
    F = {"40001001001": [giver], "40001001002": [_f("grc:2316", case="genitive")]}
    return units, tokens, F


def test_of_genitive_np_moves_from_a_content_word():
    units, tokens, F = _son_of_god(_f("grc:5207", case="nominative"))
    new, moves, _ = swr.reattach("0:0-1 1:2", units, tokens, ["son", "of", "god"], F, TAB, rules=("of-genitive-np",))
    assert new == "0:0 1:1-2" and [m[0] for m in moves] == ["of-genitive-np"]


def test_of_genitive_np_never_moves_from_a_preposition():
    # "out of": a preposition (no content part, not an article) holds "of": of-genitive would move it, of-genitive-np does not
    units, tokens, F = _son_of_god(_f("grc:1537", cont=False, kind="stem"))
    assert swr.reattach("0:0-1 1:2", units, tokens, ["out", "of", "god"], F, TAB, rules=("of-genitive-np",))[1] == []
    assert [m[0] for m in swr.reattach("0:0-1 1:2", units, tokens, ["out", "of", "god"], F, TAB, rules=("of-genitive",))[1]] == ["of-genitive"]


def test_english_setting_has_of_genitive_np_not_of_genitive():
    from lexeme_aligner import language_switches as lsw
    v = lsw._config()["reattach"]["eng"]["value"]
    assert "of-genitive-np" in v and "of-genitive" not in v and "to-article" not in v
