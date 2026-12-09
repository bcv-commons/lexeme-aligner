"""Repeated words in one verse: twins attached in order, a joined token given the second occurrence (repeat_repair)."""
from lexeme_aligner import repeat_repair as rr

# "where you go I will go and where you lodge I will lodge" (positions 0..11)
WORDS = "where you go I will go and where you lodge I will lodge".split()


def tok(key, lexeme, carrier, content=1):
    return [key, lexeme, content, carrier]


def test_twins_take_the_occurrences_in_order():
    tokens = [tok("a", "1980", 0), tok("b", "1980", 1)]
    assert rr.repair_entry("0:5 1:5", tokens, WORDS) == ("0:2 1:5", {"twins": 1, "joined": 0})
    assert rr.repair_entry("0:2 1:2", tokens, WORDS) == ("0:2 1:5", {"twins": 1, "joined": 0})


def test_twins_stay_when_the_word_stands_once_or_too_few_times():
    tokens = [tok("a", "1980", 0), tok("b", "1980", 1)]
    assert rr.repair_entry("0:6 1:6", tokens, WORDS)[0] == "0:6 1:6"              # "and" stands once
    three = tokens + [tok("c", "1980", 2)]
    assert rr.repair_entry("0:5 1:5 2:5", three, WORDS)[0] == "0:5 1:5 2:5"       # three twins, two occurrences


def test_an_occurrence_that_has_its_own_source_word_is_not_taken():
    """The Hebrew has the word three times, the translation twice: the two twins stand rightly on one word."""
    words = "in the field every plant of the field".split()
    tokens = [tok("a", "7704", 0), tok("b", "7704", 1), tok("c", "7704", 2)]
    assert rr.repair_entry("0:2 1:7 2:7", tokens, words) == ("0:2 1:7 2:7", {"twins": 0, "joined": 0})
    assert rr.repair_entry("5:1-2 1:7 2:7", tokens, words)[0] == "5:1-2 1:7 2:7"      # taken through a range
    assert rr.repair_entry("0:2 3:7", [tok("a", "1", 0), tok("b+c", "7704", 3)], words)[0] == "0:2 3:7"   # joined: the other one is taken


def test_twins_stay_when_free_occurrences_are_more_than_twins_or_their_word_has_another_link():
    words = "go and go and go".split()
    tokens = [tok("a", "1980", 0), tok("b", "1980", 1)]
    assert rr.repair_entry("0:4 1:4", tokens, words)[0] == "0:4 1:4"                # three free places for two twins
    words = "go and go".split()
    assert rr.repair_entry("0:2 1:2", tokens, words)[0] == "0:0 1:2"
    assert rr.repair_entry("0:2 1:2 9:2", tokens + [tok("x", "853", 9, content=0)], words)[0] == "0:2 1:2 9:2"


def test_other_lexemes_ranges_function_tokens_and_marks_are_left():
    tokens = [tok("a", "1980", 0), tok("b", "3885", 1), tok("c", "834", 2, content=0), tok("d", "834", 3, content=0)]
    entry = "0:5 1:5 2:0 3:0 4:_ 5:1-2"
    assert rr.repair_entry(entry, tokens, WORDS) == (entry, {"twins": 0, "joined": 0})


def test_case_is_ignored_and_order_of_entries_is_kept():
    words = "Go now and go".split()
    tokens = [tok("a", "1980", 3), tok("b", "1980", 7)]
    assert rr.repair_entry("7:0 3:0", tokens, words)[0] == "7:3 3:0"


def test_joined_token_takes_the_nearest_other_occurrence_within_the_cap():
    tokens = [tok("a+b", "1980", 0)]
    assert rr.repair_entry("0:2", tokens, WORDS) == ("0:2,5", {"twins": 0, "joined": 1})
    assert rr.repair_entry("0:5", tokens, WORDS)[0] == "0:2,5"
    assert rr.repair_entry("0:0", tokens, WORDS)[0] == "0:0"                      # the other "where" is 7 words away
    assert rr.repair_entry("0:0", tokens, "go go home".split())[0] == "0:0-1"     # neighbours are written as a range
    assert rr.repair_entry("0:1", tokens, "x go go go".split())[0] == "0:1-2"     # tie: the later one


def test_joined_token_of_three_words_is_left():
    assert rr.repair_entry("0:2", [tok("a+b+c", "1980", 0)], WORDS)[0] == "0:2"


def test_skip_leaves_links_through_word_parts():
    tokens = [tok("a", "1980", 0), tok("b", "1980", 1)]
    assert rr.repair_entry("0:5 1:5", tokens, WORDS, skip={1})[0] == "0:5 1:5"
    assert rr.repair_entry("0:2", [tok("a+b", "1980", 0)], WORDS, skip={0})[0] == "0:2"


def test_positions_outside_the_text_and_empty_input():
    tokens = [tok("a", "1980", 0), tok("b", "1980", 1)]
    assert rr.repair_entry("0:99 1:99", tokens, WORDS)[0] == "0:99 1:99"
    assert rr.repair_entry("", tokens, WORDS) == ("", {"twins": 0, "joined": 0})
    assert rr.repair_entry("0:5 1:5", tokens, []) == ("0:5 1:5", {"twins": 0, "joined": 0})


def test_switch(monkeypatch):
    assert rr.enabled()
    monkeypatch.setenv("ALIGNER_REPEAT_REPAIR", "0")
    assert not rr.enabled()
