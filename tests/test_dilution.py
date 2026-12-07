"""dilution: edition against edition on the same source clauses."""
from lexeme_aligner import dilution as D

C1, C2 = ("MAT", 1, 1, 1), ("MAT", 1, 1, 2)
W2C = {"a": C1, "b": C1, "c": C2, "d": C2}


def at(**kw):
    return {w: {(1, 1, p) for p in ps} for w, ps in kw.items()}


def test_positions_grammar():
    assert D.positions("3") == {3} and D.positions("3-5") == {3, 4, 5} and D.positions("3,7-8") == {3, 7, 8}


def test_a_clause_kept_together_is_literal_and_a_split_one_is_not():
    together = D.measure(at(a=[0], b=[1], c=[2], d=[3]), list("abcd"), W2C)
    assert together == {C1: (1, 0.0, 1.0), C2: (1, 0.0, 1.0)}
    split = D.measure(at(a=[0], b=[3], c=[1], d=[2]), list("abcd"), W2C)
    assert split[C1] == (2, 0.5, 0.0) and split[C2] == (1, 0.0, 1.0)


def test_only_words_linked_in_both_editions_count():
    r = D.pair(at(a=[0], b=[3], c=[1], d=[2]), at(a=[0], b=[1], c=[2]), W2C)
    assert r["words"] == 3 and r["clauses"] == 1                          # clause 2 has one shared word left: not measured
    assert r["pieces"] == [2.0, 1.0] and r["literal"] == [0.0, 1.0] and r["books_a_higher"] == 1


def test_no_shared_clause_gives_no_figures():
    assert D.pair(at(a=[0]), at(b=[0]), W2C) == {"clauses": 0, "words": 0}


def test_hebrew_sourced_or_partial_editions_are_left_out(tmp_path):
    assert D.links({"index": "_index-heb_scg", "books": {"MAT": "x"}}, tmp_path, tmp_path, W2C) is None
    assert D.links({"books": {}}, tmp_path, tmp_path, W2C) is None
