"""Vowel-initial verb roots (bantu/vowel_root.py) and the shape of a number pair's prefixes (nouncut/pairs.py)."""
from lexeme_aligner.family_split.bantu import vowel_root
from lexeme_aligner.family_split.nouncut import pairs


def W_of(words):
    return {w: {"n": 2, "pos": {pos: 2}, "lex": {lex: 2}} for w, (pos, lex) in words.items()}


def verb(*parts):
    labels = ["v.subject"] * (len(parts) - 2) + ["v.root", "v.final"]
    return [[t, l] for t, l in zip(parts, labels)]


def toy():
    cuts, info = {}, {}
    for r, lex in (("sab", "fear"), ("mbes", "cover"), ("hlul", "defeat")):
        for u in ("be", "we", "kwe", "se"):
            w = u + r + "a"; cuts[w] = verb(u, r, "a"); info[w] = ("verb", lex)
    for w, ps, lex in (("kwenza", ("kw", "enz", "a"), "do"), ("bakwenza", ("bakw", "enz", "a"), "do"), ("benza", ("benz", "a"), "do"),
                       ("uletha", ("u", "leth", "a"), "bring"), ("baletha", ("ba", "leth", "a"), "bring"), ("ubona", ("u", "bon", "a"), "see")):
        cuts[w] = verb(*ps); info[w] = ("verb", lex)
    return cuts, W_of(info)


def test_the_vowel_goes_to_the_root_and_the_swallowed_consonant_leaves_it():
    cuts, W = toy()
    new, rep = vowel_root.fix(cuts, W)
    cut = lambda w: "|".join(p[0] for p in new[w])
    assert cut("bembesa") == "b|embes|a" and cut("kwesaba") == "kw|esab|a"
    assert cut("benza") == "b|enz|a"
    assert new["benza"][0][1] == "v.subject"
    assert cut("uletha") == "u|leth|a" and cut("ubona") == "u|bon|a"
    assert all("".join(p[0] for p in ps) == w for w, ps in new.items())


def test_a_noun_look_alike_is_left():
    cuts, W = toy()
    for w in ("besaba", "wesaba", "kwesaba", "sesaba"):
        W[w]["pos"] = {"noun": 2}
    new, _rep = vowel_root.fix(cuts, W)
    assert "|".join(p[0] for p in new["besaba"]) == "be|sab|a"


def test_prefix_shape():
    assert all(map(pairs.shape_ok, ("", "u", "umu", "aba", "izin", "i", "in", "ki", "bu", "ama", "ùmù", "utsh")))
    assert not any(map(pairs.shape_ok, ("indod", "bantw", "ngend", "okwez")))


def test_pairs_that_only_end_alike_give_way_to_the_next_best(monkeypatch):
    V = [{"tgt": [w]} for w in ["indodana"] * 4 + ["bantwana"] * 4 + ["amadodana"] * 3]
    toks = [("son", "sg" if i < 4 else "pl", i, 0, 0) for i in range(len(V))]
    monkeypatch.delenv("FAMILY_SPLIT_PAIR_SHAPE", raising=False)
    assert pairs.find_pairs(V, toks, True)[0][0]["pl"] == "bantwana"
    monkeypatch.setenv("FAMILY_SPLIT_PAIR_SHAPE", "1")
    assert pairs.find_pairs(V, toks, True)[0][0]["pl"] == "amadodana"


def test_a_reflexive_vowel_stays_a_part_when_the_root_also_stands_without_it():
    from lexeme_aligner.family_split.bantu import vowel_root
    def run(extra):
        rows = [([["be", "v.subject"], [r, "v.root"], ["a", "v.final"]], L) for r, L in (("sasuz", "pay"), ("mbesi", "cover"), ("ralik", "worry"))]
        rows += [([[u, "v.subject"], [r, "v.root"], ["a", "v.final"]], L) for u in ("kwe", "ne") for r, L in (("sasuz", "pay"), ("mbesi", "cover"), ("ralik", "worry"))]
        rows += extra
        out = {"".join(t for t, _l in ps): ps for ps, _L in rows}
        W = {"".join(t for t, _l in ps): {"n": 3, "pos": {"verb": 3}, "lex": {L: 3}} for ps, L in rows}
        return vowel_root.fix(out, W)[1]
    plain = [([[u, "v.subject"], ["sasul", "v.root"], ["a", "v.final"]], "pay") for u in ("ba", "tu")]
    assert "esasuz" in run([])["roots_shifted"]
    rep = run(plain)                                        # ba|sasul|a "pay": the root is sasu-, the e is the reflexive's
    assert rep["left_alone_own_root"] == ["sasuz"] and set(rep["roots_shifted"]) == {"embesi", "eralik"}
