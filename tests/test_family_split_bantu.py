"""family_split.bantu on a toy language: the prefix units and the stem rule of the syllable chain, the roots from translation
families, grounding, the splitter end to end, and what is made from a split (bundle, inventory)."""
import csv
import gzip
import json

from family_split_toy import ROOTS, STEMS, SUBJ, toy, toy_edition
from lexeme_aligner.family_split import bundle, inventory
from lexeme_aligner.family_split.bantu import families, split, verbs, verbs2


def test_units_at_an_open_syllable_a_long_vowel_a_consonant_form_a_syllabic_nasal():
    u = verbs2.units_at
    assert u("tamilumega", 0, set()) == ["ta"] and u("tamilumega", 2, set()) == ["mi"]
    assert u("taaluma", 0, set()) == ["ta", "taa"]                    # a long vowel may be one unit
    assert u("taeluma", 0, set()) == ["ta"]                           # two different vowels are two
    assert u("twaluma", 0, set()) == ["twa"]                          # no consonant form unless the language has that glide form
    assert u("twaluma", 0, {"tw"}) == ["twa", "tw"]                   # ... then both: tw|a... and twa|...
    assert u("baaluma", 0, {"b"}) == ["ba", "b"]                      # a bare consonant form only before a long vowel
    assert u("baluma", 0, {"b"}) == ["ba"]
    assert u("nseka", 0, set()) == ["nse", "n"]                       # a syllabic nasal before a consonant
    assert u("strngka", 0, set()) == []                               # more than three consonants: no syllable
    assert u("tamilumega", 0, set(), banned={"ta"}) == []


def test_stem_ok():
    ok = verbs2.stem_ok
    assert ok("lumega") and ok("fa") and ok("nywa")                   # a one-syllable stem is a stem
    assert not ok("a") and not ok("aa") and not ok("lum")             # needs a consonant and a final vowel
    assert not ok("strngka")                                          # six letters and no other vowel: too long for a one-syllable stem


def test_respell_keeps_marks_with_their_letter():
    assert verbs2.respell("támiluma", ["ta", "mi", "lum", "a"]) == ["tá", "mi", "lum", "a"]
    assert verbs2.respell("Tamiluma", ["ta", "mi", "luma"]) == ["Ta", "mi", "luma"]


def test_verb_types_and_grounding():
    W, _S, _L = toy()
    V = verbs.verb_types(W)
    assert len(V) == len(ROOTS) * 4 * 2 * 2 and not any(w.startswith(("so", "ve")) for w in V)          # the nouns are no verb types
    assert verbs.is_verb({"pos": {"verb": 3, "noun": 3}}) and not verbs.is_verb({"pos": {"verb": 1, "noun": 3}}) and not verbs.is_verb({"pos": {}})
    G = verbs.ground(V)
    assert {s: G[s][0] for s in SUBJ} == {s: "p:" + pn for s, pn in SUBJ.items()}                       # the subject forms, by the source verb's person
    assert set(verbs.minimal(G)) == set(SUBJ)                         # t, tam ... are the same form with less or more


def test_families_and_anchors_on_a_toy_family():
    V = {}
    for L, r in {"x:1": "lum", "x:2": "sek", "x:3": "pon", "x:4": "dak"}.items():
        for pre in ("ta", "ko", "tami", "komi", "zu"):
            for fv in ("a", "e"):
                V[pre + r + fv] = {"lex": {L: 5}}
    V["tamilumo"] = {"lex": {"x:1": 1, "x:9": 9}}                     # mostly another source word: not of the family x:1
    fam = families.families(V)
    assert sorted(fam["x:1"]) == sorted(p + "lum" + f for p in ("ta", "ko", "tami", "komi", "zu") for f in "ae") and fam["x:9"] == ["tamilumo"]
    A, best = families.anchors(V)
    assert A["tamiluma"] == (4, 7) and A["koseke"] == (2, 5)          # (root start, root end): the string before the final vowel the family shares
    assert best["tamiluma"][3:] == ("x:1", "lum")
    assert "tamilumo" not in A                                        # a family of one word gives no root
    assert families.anchors({w: e for w, e in V.items() if "lum" in w and w.startswith("ta")})[0] == {}     # under three words of a family


def test_the_splitter_finds_the_toy_language(tmp_path):
    W, S, L = toy()
    ed = toy_edition(tmp_path, W)
    res = split.main(ed)
    stats = res["stats"]
    assert stats["tag"] == "toy_one" and stats["types"] == len(W) and stats["divided"] == 1.0
    assert set(stats["subject_forms"]) >= set(SUBJ) and stats["tokens_by_kind"] == {"verb": 0.9, "noun": 0.1}
    with gzip.open(ed.out / "toy_one.split.json.gz", "rt", encoding="utf-8") as f:
        saved = json.load(f)
    out = {w: [tuple(x) for x in ps] for w, ps in saved["words"].items()}
    assert out == L                                                   # every word: the intended parts with their labels
    assert out["so" + STEMS[0]] == [("so", "n.class"), (STEMS[0], "n.stem")]                             # nouns by the noun cut's table
    out2, _stats, m = split.analyse(ed, W=W)
    assert out2 == L and m.inf_chain is None
    assert verbs2.split_any(m, "Tamílumega") == ["Ta", "mí", "lumeg", "a"]                               # a written form, by the model
    assert verbs2.split_any(m, "xyz") == ["xyz"]
    assert split.splitter(out)("Tamilumega") == ["Ta", "mi", "lumeg", "a"]
    assert split._merge_ext([("a", "v.subject"), ("lum", "v.root"), ("an", "v.ext"), ("a", "v.final")]) == ["a", "luman", "a"]


def test_without_noun_tables_the_nouns_stay_whole(tmp_path):
    W, _S, L = toy()
    ed = toy_edition(tmp_path, W)
    (ed.tables / "nouns.tsv").unlink()
    out, stats, _m = split.analyse(ed, W=W)
    assert out["so" + STEMS[0]] == [("so" + STEMS[0], "whole")] and out["tamilumega"] == L["tamilumega"]
    assert stats["divided_by_kind"]["verb"] == 1.0


def test_bundle_entries_and_closed_kinds(tmp_path):
    W, _S, L = toy()
    ed = toy_edition(tmp_path, W)
    split.save(ed, L, {"tag": ed.tag})
    r = bundle.main(ed, base=tmp_path / "no-such-bundle.json")
    assert r["words"] == r["with_parts"] == len(W) and r["closed"] == []
    facts = json.load(open(ed.out / "bundles" / "toy_one" / "seg_facts.json", encoding="utf-8"))
    assert facts["spec"] == "bcv-segfacts/0.1" and facts["project"] == "toy_one" and facts["closed_kinds"] == []
    e = next(x for x in facts["words"] if x["form"] == "tamilumega")
    assert [(p["form"], p["slot"]) for p in e["parts"]] == [("ta-", "v.subject"), ("mi-", "v.tam"), ("lumeg", "v.root"), ("-a", "v.final")]
    closed = bundle.close_kinds(L, ["v.final", "v.tam"])
    assert closed["tamilumega"] == [("ta", "v.subject"), ("milumega", "v.root")]                        # the core's label is kept
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"spec": "bcv-segfacts/0.1", "project": "toy_one", "orthography": {"letters": "abc"}, "words": []}), encoding="utf-8")
    bundle.main(ed, close=["v.final"], base=base)
    facts = json.load(open(ed.out / "bundles" / "toy_one" / "seg_facts.json", encoding="utf-8"))
    assert facts["orthography"] == {"letters": "abc"} and facts["closed_kinds"] == ["v.final"] and len(facts["words"]) == len(W)


def test_inventory_lists_the_learned_forms(tmp_path):
    W, _S, _L = toy()
    ed = toy_edition(tmp_path, W)
    summary = inventory.main(ed)
    assert summary["by_kind"] == {"n.class": 2, "v.final": 2, "v.subject": 4, "v.tam": 1} and summary["forms"] == 9
    rows = list(csv.DictReader(open(ed.out / "inventory" / "toy_one.forms.tsv", encoding="utf-8"), delimiter="\t"))
    ta = next(r for r in rows if (r["kind"], r["form"]) == ("v.subject", "ta"))
    assert ta["tokens"] == "936" and ta["cores"] == "39" and ta["predicts"].startswith("p:third.singular")
    assert {p.name for p in (ed.out / "inventory").iterdir()} == {"toy_one.forms.tsv", "toy_one.summary.json", "toy_one.unsettled.tsv"}


def test_a_bundle_declares_the_marks_the_text_is_written_with(tmp_path):
    """The split is keyed on plain words: without `ignore_marks` the engine finds none of a text's marked words."""
    import gzip
    import pickle
    assert bundle.marks_of(["tamíluga", "pó", "zu", "kòmi", "tá"]) == ["U+0301", "U+0300"]
    assert bundle.marks_of(["tamiluga"]) == []
    ed = toy_edition(tmp_path)
    ed.out.mkdir(parents=True, exist_ok=True)
    with gzip.open(ed.out / "toy_one.split.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"words": {"tamiluga": [["ta", "v.subject"], ["mi", "v.tam"], ["lug", "v.root"], ["a", "v.final"]]}}, f)
    ed.raw.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(ed.raw, "wb") as f:
        pickle.dump([{"ref": ("MRK", 1, 1), "src": [], "tgt": ["Tamíluga", "pó"], "links": {}}], f)
    bundle.main(ed, base=tmp_path / "no-such-bundle.json")
    facts = json.load(open(ed.out / "bundles" / "toy_one" / "seg_facts.json", encoding="utf-8"))
    assert facts["orthography"] == {"tone": {"written": "none"}, "ignore_marks": ["U+0301"]}


def _noun_rows():
    """the toy's noun rows (so / ve + stem) plus words for the repair: two nouns of one stem cut with a prefix longer than a
    syllable, one alone, and an augmented noun beside its bare form"""
    from family_split_toy import FAMILY
    W, _S, _L = toy()
    rows = {c + st: {"surface": c + st, "augment": "", "prefix": c, "stem": st, "class": cl} for st in STEMS for c, cl in (("so", "1"), ("ve", "2"))}
    def add(surface, augment, prefix, stem, lex, n=8):
        if prefix:
            rows[surface] = {"surface": surface, "augment": augment, "prefix": prefix, "stem": stem, "class": ""}
        W[surface] = {"n": n, "pos": {"noun": n}, "pn": {}, "neg": 0, "obj": 0, "subj": {}, "tense": {}, "stem": {}, "half": [n // 2, n // 2],
                      "lex": {lex: n}, "prep": {}}
    add("solibo", "", "sol", "ibo", "y:90"); add("vekibo", "", "vek", "ibo", "y:90")      # one stem ibo; so|libo, ve|kibo would part it
    add("solupa", "", "sol", "upa", "y:91")                                                  # alone: nothing to lose
    for k, st in enumerate(("mapa", "mepe", "mipi")):                                        # o|so|mapa beside the bare somapa (no row)
        add("oso" + st, "o", "so", st, f"y:{95 + k}"); add("so" + st, "", "", "", f"y:{95 + k}")
    return rows, W, FAMILY["noun_classes"]


def test_noun_fix_a_prefix_ends_with_its_syllable_unless_the_stem_would_lose_its_other_forms():
    from lexeme_aligner.family_split.bantu import noun_fix
    rows, W, fam = _noun_rows()
    cut = lambda r: (r["augment"], r["prefix"], r["stem"])
    out, report = noun_fix.fix(rows, W, fam=fam)                                             # gated (the default)
    assert cut(out["solupa"]) == ("", "so", "lupa") and out["solupa"]["fix"].startswith("R2")
    assert cut(out["solibo"]) == ("", "sol", "ibo") and cut(out["vekibo"]) == ("", "vek", "ibo")     # they stay together
    assert report["counts"]["R2 not moved, the stem would lose its other forms: rows"] == 2
    assert cut(out["somapa"]) == ("", "so", "mapa") and out["somapa"]["fix"].startswith("R3")         # cut as its augmented form
    assert report["counts"]["R3 as the same noun without its augment: rows"] == 3
    assert cut(out["so" + STEMS[0]]) == ("", "so", STEMS[0]) and "fix" not in out["so" + STEMS[0]]    # an ordinary row is untouched
    assert all(r["augment"] + r["prefix"] + r["stem"] == s for s, r in out.items())
    assert rows["solupa"]["prefix"] == "sol"                                                 # the caller's rows are not changed
    op, report = noun_fix.fix(rows, W, fam=fam, syllable="open")                             # every candidate moves
    assert cut(op["solibo"]) == ("", "so", "libo") and cut(op["vekibo"]) == ("", "ve", "kibo")
    assert "R2 not moved, the stem would lose its other forms: rows" not in report["counts"]
    only, _r = noun_fix.fix(rows, W, fam=fam, rules=("R3",))
    assert cut(only["solupa"]) == ("", "sol", "upa") and cut(only["somapa"]) == ("", "so", "mapa")
    # a vowel letter of the edition's own spelling is a vowel, a mark after a syllabic nasal stays on the prefix
    rows["sɛlupa"] = {"surface": "sɛlupa", "augment": "", "prefix": "sɛ", "stem": "lupa", "class": ""}
    rows["mꞌlupa"] = {"surface": "mꞌlupa", "augment": "", "prefix": "mꞌ", "stem": "lupa", "class": ""}
    out, _r = noun_fix.fix(rows, W, fam=fam, syllable="open")
    assert cut(out["sɛlupa"]) == ("", "sɛ", "lupa") and cut(out["mꞌlupa"]) == ("", "mꞌ", "lupa")


def test_the_noun_repair_is_off_unless_asked_for_and_the_edition_chooses_the_form_of_its_syllable_rule(tmp_path, monkeypatch):
    from family_split_toy import FAMILY
    from lexeme_aligner.family_split import family_data
    fam = tmp_path / "family.json"
    fam.write_text(json.dumps(FAMILY), encoding="utf-8")
    family_data.use(fam)
    try:
        W, S0, _L = toy()
        ed = toy_edition(tmp_path, W)
        monkeypatch.delenv("FAMILY_SPLIT_NOUN_FIX", raising=False)
        out0, stats0, _m = split.analyse(ed, W=W)
        assert "noun_fix" not in stats0 and "noun_fix_syllable_rule" not in stats0
        monkeypatch.setenv("FAMILY_SPLIT_NOUN_FIX", "1")
        out1, stats1, _m = split.analyse(ed, W=W)
        chosen = stats1["noun_fix_syllable_rule"]
        assert chosen["chosen"] == "gated" and chosen["evidence"]["gated"] == chosen["evidence"]["open"]      # a tie: the cautious form
        assert stats1["noun_fix"]["counts"] == {} and out1 == out0                                  # the toy's nouns need no repair
        out2, stats2, _m = split.analyse(ed, W=W, syllable="open")                                  # a named form: one run, no choice
        assert "noun_fix_syllable_rule" not in stats2 and out2 == out0
    finally:
        family_data.use(None)
