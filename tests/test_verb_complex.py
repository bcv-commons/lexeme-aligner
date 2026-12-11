from lexeme_aligner import verb_complex as vcx

FIN = frozenset({"010010010011"})
AUX = frozenset({"aux1", "aux2"})
TOK = [["010010010011", "1254", 1, 0], ["010010010021", "0430", 1, 1]]   # a finite verb (unit 0) and a noun (unit 1)


def test_verb_takes_following_auxiliaries_and_others_lose_them():
    # words: noun verb aux1 aux2 other; verb linked to word 1, noun to words 0 and 3
    new, k = vcx.widen("0:1 1:0,3", TOK, ["n", "v", "aux1", "aux2", "x"], FIN, AUX)
    assert new == "0:1-3 1:0" and k == 2


def test_tail_stops_at_first_word_not_in_list_and_at_three():
    new, _ = vcx.widen("0:0", TOK, ["v", "aux1", "x", "aux2"], FIN, AUX)
    assert new == "0:0-1"
    new, _ = vcx.widen("0:0", TOK, ["v", "aux1", "aux2", "aux1", "aux2"], FIN, AUX)
    assert new == "0:0-3"


def test_verb_linked_to_two_words_or_not_finite_is_left():
    assert vcx.widen("0:0-1", TOK, ["v", "w", "aux1"], FIN, AUX) == ("0:0-1", 0)
    assert vcx.widen("1:0", TOK, ["n", "aux1"], FIN, AUX) == ("1:0", 0)


def test_item_left_empty_is_removed():
    new, _ = vcx.widen("0:0 1:1", TOK, ["v", "aux1"], FIN, AUX)
    assert new == "0:0-1"


def test_unknown_item_leaves_verse():
    assert vcx.widen("0:0 1:_", TOK, ["v", "aux1"], FIN, AUX) == ("0:0 1:_", 0)


def test_config_names_the_editions_its_list_was_learned_from():
    import json
    from lexeme_aligner import language_switches as lsw
    cfg = json.loads(lsw.CONFIG.read_text(encoding="utf-8"))["verb_complex"]
    assert cfg["hin"]["measured_on"] == ["HINIRV"] and cfg["ben"]["measured_on"] == ["ben_irv"]
    for iso, e in cfg.items():
        assert e["measured_on"] and vcx.table(e["table"])


def test_mark_lists_the_items_the_rule_changes_and_still_stand():
    # verb linked to word 1, noun to words 0 and 3; the rule gives aux1 aux2 (2, 3) to the verb: both items change
    assert vcx.mark_entry("0:1 1:0,3", TOK, ["n", "v", "aux1", "aux2", "x"], FIN, AUX) == "0 1"
    assert vcx.mark_entry("0:1 1:0", TOK, ["n", "v", "x"], FIN, AUX) == ""


def test_config_pooled_lists_and_carried_editions():
    from lexeme_aligner import language_switches as lsw
    c = lsw._config()["verb_complex"]
    # owner 2026-12-11: the rule holds for EVERY edition of the language; `measured_on` says where it was measured, the rest is carried
    assert lsw.measured_on("verb_complex", "hin") == ["HINIRV"] and lsw.measured_on("verb_complex", "ben") == ["ben_irv"]
    assert "editions" not in c["hin"] and "mark_editions" not in c["hin"]
    assert lsw.carried_note("verb_complex", "hin", "HINIRV") == "" and "CARRIED: measured on HINIRV" in lsw.carried_note("verb_complex", "hin", "hin_cvb")
    for iso in ("hin", "ben"):
        assert "POOLED" in __import__("json").loads((vcx.REPO / c[iso]["table"]).read_text(encoding="utf-8"))["_doc"]
