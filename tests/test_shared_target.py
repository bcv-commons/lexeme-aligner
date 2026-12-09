"""shared_target: low trust for a function unit's link to a target word a content unit of the verse also links."""
from lexeme_aligner import shared_target as st

# index tokens: [key, lexeme, content, carrier srcOrd]
TOKENS = [["k0", "hbo:1886a", 0, 0], ["k1", "hbo:4428", 1, 1], ["k2", "hbo:0853", 0, 2], ["k3", "hbo:1121", 1, 3]]


def test_function_link_on_a_content_word_is_low():
    # srcOrd 0 (function) and 1 (content) both link target word 4; srcOrd 2 (function) links its own word 6
    assert st.low_entry("0:4 1:4 2:6 3:7", TOKENS) == "0:4"


def test_nothing_shared_gives_empty():
    assert st.low_entry("0:3 1:4 2:6 3:7", TOKENS) == ""
    assert st.low_entry("", TOKENS) == ""


def test_spans_and_scattered_targets():
    assert st.low_entry("0:4-6 1:5 3:8,9 2:9", TOKENS) == "0:5 2:9"


def test_none_mark_is_ignored():
    assert st.low_entry("0:_ 1:4", TOKENS) == ""


def test_parts_only_a_shared_part_counts():
    # both link word 4, but to different parts: not low; then the same part: low
    assert st.low_entry("0:4 1:4", TOKENS, "0:4.0 1:4.1") == ""
    assert st.low_entry("0:4 1:4", TOKENS, "0:4.1 1:4.1") == "0:4.1"
    # the content unit links the whole word: any part of it is shared
    assert st.low_entry("0:4 1:4", TOKENS, "0:4.0") == "0:4.0"


def test_a_unit_with_any_content_token_is_content():
    toks = [["k0", "hbo:1", 0, 0], ["k0b", "hbo:2", 1, 0], ["k1", "hbo:3", 1, 1]]
    assert st.low_entry("0:4 1:4", toks) == ""


def test_switch_per_language(monkeypatch):
    monkeypatch.delenv("ALIGNER_SHARED_TARGET_LOW", raising=False)
    assert not st.enabled("xyz", "GEN")                     # off for a language the config does not list
    assert st.enabled("eng", "GEN") and st.enabled("spa", "MAT")
    assert st.enabled("arb", "MAT") and not st.enabled("arb", "GEN")   # Arabic: New Testament only
    monkeypatch.setenv("ALIGNER_SHARED_TARGET_LOW", "0")
    assert not st.enabled("eng", "GEN")
    monkeypatch.setenv("ALIGNER_SHARED_TARGET_LOW", "1")
    assert st.enabled("xyz", "GEN")
