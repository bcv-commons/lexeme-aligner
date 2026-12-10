from lexeme_aligner import trust_score as T

M = {"signals": ["pos", "method"], "intercept": 0.0, "weights": {"pos=alone": 2.0, "pos=edge": -2.0, "method=e": 0.5}}


def test_score_is_logistic_of_known_weights_and_ignores_unknown_values():
    assert T.score(M, {"pos": "alone", "method": "e"}) == round(1 / (1 + 2.718281828459045 ** -2.5), 3)
    assert T.score(M, {"pos": "never seen", "method": "?"}) == 0.5


def test_verse_pairs_one_row_per_linked_word_in_entry_order():
    # source word A (units 0, 1) holds target words 0-1; source word B (unit 2) holds word 3
    units = [["4000100100111", "stem", "", 0], ["4000100100112", "ending", "", 0], ["4000100100211", "stem", "", 1]]
    tokens = [["40001001001", "1", 1, 0], ["40001001002", "2", 1, 2]]
    meta = {"method": "eeg", "conf": "123", "pairs": "3 0 25", "dom": "1 0 1"}
    pr = T.verse_pairs("0:0-1 1:1 2:3", units, tokens, ["the", "word", "of", "god"], meta, {}, {}, {}, {"the", "of"})
    assert [(i, q) for i, q, _ in pr] == [(0, 0), (0, 1), (1, 1), (2, 3)]
    s = {(i, q): x for i, q, x in pr}
    assert s[0, 0]["pos"] == "edge" and s[0, 0]["ntw"] == "2" and s[0, 0]["cell"] == "? ? -> small" and s[0, 0]["pairs"] == "2-4"
    assert s[1, 1] == s[0, 1]          # the same pair through two units: the content-carrying unit's values
    assert s[2, 3]["pos"] == "alone" and s[2, 3]["method"] == "g" and s[2, 3]["pairs"] == "20+"


def test_verse_beyond_its_text_is_skipped():
    units = [["4000100100111", "stem", "", 0]]
    assert T.verse_pairs("0:5", units, [["40001001001", "1", 1, 0]], ["a"], {}, {}, {}, {}, set()) is None
