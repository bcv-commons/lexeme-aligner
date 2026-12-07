"""family_split.spec: the `where` conditions, the specification's forms / closed kinds / sound rules / roots, the typed template
parse, and the recut of a toy edition."""
import csv
import gzip
import json

import pytest

from family_split_toy import toy, toy_edition
from lexeme_aligner.family_split import spec


def test_where_ok():
    w = "tamilumega"
    for where in (None, "", "any"):
        assert spec.where_ok(where, w, 2, "mi") is True
    assert spec.where_ok("word start", w, 0, "ta") is True and spec.where_ok("word start", w, 2, "mi") is False
    assert spec.where_ok("word end", w, 9, "a") is True and spec.where_ok("word end", w, 2, "mi") is False
    assert spec.where_ok("before vowel", w, 4, "l") is True and spec.where_ok("before vowel", w, 2, "mi") is False
    assert spec.where_ok("before consonant", w, 2, "mi") is True and spec.where_ok("before consonant", w, 4, "l") is False
    assert spec.where_ok("before vowel", w, 9, "a") is False and spec.where_ok("before consonant", w, 9, "a") is False     # nothing follows
    assert spec.where_ok("after vowel", w, 2, "mi") is True and spec.where_ok("after consonant", w, 3, "i") is True
    assert spec.where_ok("after vowel", w, 0, "ta") is False and spec.where_ok("after consonant", w, 0, "ta") is False      # nothing before
    assert spec.where_ok("before l, s", w, 2, "mi") is True and spec.where_ok("before g, s", w, 2, "mi") is False
    assert spec.where_ok("after m", w, 3, "i") is True and spec.where_ok("after ta", w, 2, "mi") is True
    assert spec.where_ok("in relative clauses", w, 2, "mi") is None             # a condition this reader cannot read


SPEC = {"format": "bcv-override/0.1", "language": "toy", "version": "t1",
        "names": [{"kind": "v.subject", "form": "ta-"}, {"kind": "v.subject", "form": "ko-"}, {"kind": "v.subject", "form": "zu"},
                  {"kind": "v.tam", "form": "-mi-"}, {"kind": "v.inf", "form": "gu-"}, {"kind": "v.tam", "form": "pó", "tone": "high"}],
        "closed": [{"kind": "v.subject"}, {"kind": "v.tam", "complete": True}, {"kind": "v.object", "complete": False}],
        "sound_rules": [{"surface": "se-", "parts": [{"kind": "v.neg", "form": "si"}, {"kind": "v.subject", "form": "ta"}], "where": "word start"},
                        {"surface": "-ize", "parts": [{"kind": "v.root"}, {"kind": "v.final"}]},
                        {"surface": "gw-", "parts": [{"kind": "v.inf", "form": "gu"}], "where": "before vowel"}],
        "roots": [{"root": "zim", "alternates": ["zin-"]}, {"root": "-l-", "keeps_ku": True}],
        "not_a_form": [{"kind": "v.subject", "form": "zw"}], "whole_words": ["Tamiso"]}


def full(s):
    s = json.loads(json.dumps(s))
    for k in ("names", "not_a_form", "must_cut", "must_not_cut", "whole_words", "roots", "sound_rules", "joins", "closed"):
        s.setdefault(k, [])
    return s


class Model:
    """what the template parse asks of the free model: the learned units (none here), the stem's cut and the roots' frame counts"""
    glides, sm, banned = set(), set(), set()
    root = {"lumeg": 3}

    def cut_stem(self, st):
        return st[:-1], st[-1]


def test_specification_forms_closed_kinds_sound_rules_and_roots():
    S = spec.Spec(full(SPEC))
    assert S.closed == {"v.subject", "v.tam"}                                    # "complete": false is not closed
    assert {f: st for f, (_wh, st) in S.forms["v.subject"].items()} == {
        "ta": "named", "ko": "named", "zu": "named",
        "t": "family rule", "k": "family rule", "kw": "family rule", "z": "family rule", "zw": "family rule"}     # before a vowel
    assert S.forms["v.subject"]["kw"][0] == {"before vowel"} and S.forms["v.subject"]["ta"][0] == {"any"}
    assert set(S.forms["v.tam"]) == {"mi", "my"}                                 # the toned form is not read; no bare consonant outside concords
    assert {f: st for f, (_wh, st) in S.forms["v.inf"].items()} == {"gu": "named", "gw": "sound rule"}   # its own rule before a vowel: no family rule
    assert dict(S.fused) == {("se", ("v.neg", "v.subject")): {"word start"}}     # one surface, two kinds
    assert S.fused_end == {"ize"}                                                # root + final in one
    assert S.roots == {"zim", "zin", "l"} and S.keeps == {"l"} and S.whole == {"tamiso"}     # a root's alternates are roots too
    assert S.banned == {("v.subject", "zw")}
    assert (S.rel_first, S.rel_mid, S.rel_end) == (False, True, True) and S.tpl["finite"][-1] == ("v.inf", 1, "keeps")
    assert [k for k, *_ in S.tpl["finite"]] == ["v.neg", "v.subject", "v.neg", "v.tam", "v.rel", "v.object", "v.inf"]
    first = full(SPEC)
    first["names"].append({"kind": "v.rel", "form": "e-", "where": "word start"})
    first["roots"] = []
    T = spec.Spec(first)
    assert T.rel_first and T.tpl["finite"][0] == ("v.rel", 1) and all(len(t) == 2 for t in T.tpl["finite"])
    assert (T.rel_mid, T.rel_end) == (False, False) and [k for k, _n in T.tpl["finite"]].count("v.rel") == 1
    # the places of the relative said outright (`places`): they are read in place of the "word start" row
    U = spec.Spec(full({"names": [{"kind": "v.rel", "form": "ye", "where": "word start"}], "places": {"v.rel": ["before subject", "after tense", "word end"]}}))
    assert (U.rel_first, U.rel_mid, U.rel_end) == (True, True, True) and [k for k, _n in U.tpl["finite"]].count("v.rel") == 2
    V = spec.Spec(full({"names": [{"kind": "v.rel", "form": "ye", "where": "word start"}], "places": {"v.rel": ["word end"]}}))
    assert (V.rel_first, V.rel_mid, V.rel_end) == (False, False, True) and "v.rel" not in [k for k, _n in V.tpl["finite"]]


def test_typed_template_parse_with_a_closed_kind_a_fused_sound_rule_and_a_roots_row():
    S, m = spec.Spec(full(SPEC)), Model()
    P = lambda w: set(S.parses(w, m))
    assert ((("ta", "v.subject"), ("mi", "v.tam")), "lumega") in P("tamilumega")
    # closed kind: `ni` is no subject form of the specification; at the places that are not closed the open syllable still may stand
    ni = P("nilumega")
    assert ni and not any(k == "v.subject" for us, _st in ni for _f, k in us)
    assert ((("ni", "v.neg"),), "lumega") in ni
    assert not any(("lu", "v.tam") in us for us, _st in P("talulumega"))         # v.tam is closed too: only `mi`
    # the fused sound rule: one surface for two places, at the word start only
    assert ((("se", "v.neg+v.subject"),), "lumega") in P("selumega")
    assert not any(k == "v.neg+v.subject" for us, _st in P("taselumega") for _f, k in us)
    # the family rule's form before a vowel, and a form the specification refuses
    assert ((("kw", "v.subject"),), "akiba") in P("kwakiba")
    assert not any(("zw", "v.subject") in us for us, _st in P("zwakiba"))
    # a roots row: a root that is no stem by the free rule (no final vowel) is one all the same
    assert ((("ta", "v.subject"),), "zim") in P("tazim") and ((("ta", "v.subject"),), "zin") in P("tazin")
    # no prefix at all (the bare stem): only onto a root of the specification or one seen in two frames
    assert ((), "lumega") in P("lumega") and ((), "zim") in P("zim") and ((), "la") in P("la")
    assert not any(us == () for us, _st in P("tamilumega")) and not any(us == () for us, _st in P("kibosa"))
    no_roots = full(SPEC); no_roots["roots"] = []
    assert not any(st == "zim" for _us, st in spec.Spec(no_roots).parses("tazim", m))
    # ... and a root flagged to keep the infinitive form before it: only that root
    assert ((("ta", "v.subject"), ("mi", "v.tam"), ("gu", "v.inf")), "la") in P("tamigula")
    assert not any(("gu", "v.inf") in us for us, _st in P("tamigulumega"))


def test_an_unreadable_where_is_taken_as_any_and_reported():
    s = full({"names": [{"kind": "v.subject", "form": "ta", "where": "in relative clauses"}], "closed": [{"kind": "v.subject"}]})
    S = spec.Spec(s)
    assert ((("ta", "v.subject"),), "lumega") in S.parses("talumega", Model()) and S.unread == {"in relative clauses"}


def test_load_fills_the_missing_lists(tmp_path):
    p = tmp_path / "cut.json"
    p.write_text(json.dumps({"format": "bcv-override/0.1", "names": [{"kind": "v.tam", "form": "mi"}]}), encoding="utf-8")
    s = spec.load(p)
    assert s["names"] == [{"kind": "v.tam", "form": "mi"}] and s["closed"] == [] and s["roots"] == [] and s["sound_rules"] == []


def test_recut_of_a_toy_edition(tmp_path):
    W, S0, _L = toy()
    ed = toy_edition(tmp_path, W)
    s = full({"language": "toy", "version": "t1",
              "names": [{"kind": "v.subject", "form": "ta-"}, {"kind": "v.subject", "form": "ko-"}, {"kind": "v.subject", "form": "zu-"},
                        {"kind": "v.tam", "form": "-mi-"}, {"kind": "v.final", "form": "-a"}, {"kind": "v.final", "form": "-e"}],
              "closed": [{"kind": "v.subject"}, {"kind": "v.tam"}],
              "whole_words": ["talumega"],
              "must_cut": [{"word": "kolumega", "parts": [{"form": "kol", "kind": "v.subject"}, {"form": "umega", "kind": "v.stem"}]}]})
    out, report, free, extra = spec.apply(ed, s, W=W)
    assert {w: [t for t, _l in ps] for w, ps in free.items()} == S0             # the free split finds the toy's parts
    assert report["tag"] == "toy_one" and report["specification"] == {"language": "toy", "version": "t1", "closed": ["v.subject", "v.tam"]}
    assert all("".join(t for t, _l in ps) == w for w, ps in out.items())
    labels = {(t, l) for ps in out.values() for t, l in ps}
    assert ("ni", "v.subject") not in labels and ("ta", "v.subject") in labels  # the refused form is no subject any more
    assert ("v.subject", "ni") in extra["refused"] and report["refused_forms"] == 1
    assert report["cut_by_a_roots_row"] == report["cut_by_links_and_shape"] == {"types": 0, "tokens": 0}     # no whole verb to recover here
    assert out["talumega"] == [("talumega", "whole")] and out["kolumega"] == [("kol", "v.subject"), ("umega", "v.stem")]
    assert out[next(w for w in out if w.startswith("so"))][0][1] == "n.class"   # nouns are the free split's
    rows, summary = spec.unsettled(out, free, extra)
    assert isinstance(rows, list) and isinstance(summary, dict)


def test_main_writes_both_states_the_report_and_the_delivery(tmp_path):
    W, _S0, _L = toy()
    ed = toy_edition(tmp_path, W)
    p = tmp_path / "cut.json"
    p.write_text(json.dumps({"format": "bcv-override/0.1", "language": "toy", "version": "t1",
                             "names": [{"kind": "v.subject", "form": x} for x in ("ta", "ko", "zu", "ni")], "closed": [{"kind": "v.subject"}]}), encoding="utf-8")
    d = ed.out / "spec"
    d.mkdir(parents=True)
    for x in spec.SOMETIMES:                                                     # left by an earlier run: not part of this delivery
        (d / f"toy_one.{x}.tsv").write_text("old\n", encoding="utf-8")
    report = spec.main(ed, p, log=None)
    assert {f.name for f in d.iterdir()} == {f"toy_one.{x}" for x in ("split.json.gz", "open.split.json.gz", "refused.tsv", "forms.tsv", "report.json",
                                                                       "unsettled.tsv", "delivery.json", "cut_without_links.tsv")}
    assert (d / "toy_one.cut_without_links.tsv").read_text(encoding="utf-8").count("\n") == 1     # no roots row has the key: the header alone
    assert report["verdict free"]["verdict"] == report["verdict with specification"]["verdict"] == "parts"
    assert report["fate_tokens"]["same"] == 1.0                                 # the specification names what the text found: nothing is recut
    delivery = json.load(open(d / "toy_one.delivery.json", encoding="utf-8"))
    assert delivery["id"] == report["delivery_id"] and delivery["id"].startswith("toy_one@") and len(delivery["id"]) == len("toy_one@") + 12
    assert json.load(open(d / "toy_one.report.json", encoding="utf-8"))["delivery_id"] == delivery["id"]
    with gzip.open(d / "toy_one.open.split.json.gz", "rt", encoding="utf-8") as f:
        assert json.load(f)["words"]["tamilumega"] == [["ta", "v.subject"], ["mi", "v.tam"], ["lumeg", "v.root"], ["a", "v.final"]]
    forms = list(csv.DictReader(open(d / "toy_one.forms.tsv", encoding="utf-8"), delimiter="\t"))
    assert {"kind": "v.subject", "form": "ta", "status": "named", "where": "any", "tokens": "936", "word_types": "156"}.items() <= next(r for r in forms if r["form"] == "ta").items()
    assert next(r for r in forms if r["form"] == "ta")["predicts"].startswith("p:third.singular x")     # what the form goes with in the source
    assert list(forms[0]) == ["kind", "form", "status", "where", "tokens", "word_types", "predicts"]


def test_a_roots_row_takes_a_final_unless_it_says_none():
    """`final: "none"` (specification v0.4): a root that takes no final. Without the key anywhere, every row with a vowel is one
    (the reading before the key existed)."""
    S = spec.Spec(full({**SPEC, "roots": [{"root": "li", "note": "copula", "final": "none"}, {"root": "ja"}, {"root": "j"}]}))
    assert S.nofinal == {"li"} and {"li", "ja", "j"} <= S.roots
    old = spec.Spec(full({**SPEC, "roots": [{"root": "li"}, {"root": "ja"}, {"root": "j"}]}))
    assert old.nofinal == {"li", "ja"}


def test_parses_come_in_one_order():
    """The parses were a set's order once: the cut moved with the hash seed (37 word types of one edition, 2026-12-01)."""
    S = spec.Spec(full(SPEC))
    for w in ("tamilumega", "komilumega", "zulumega", "selumega", "gulumega"):
        p = S.parses(w, Model())
        assert p == sorted(p)


def test_function_words_are_whole_or_cut_as_their_rows_say_and_turn_the_content_only_class_on():
    rows = [{"word": "Zua", "kind": "of form", "cut": True, "parts": [{"form": "zu-", "kind": "c.concord"}, {"form": "a", "kind": "c.stem"}],
             "confirmed": "text", "seen": {"tokens": 9}},
            {"word": "zua", "kind": "pronoun"},                                          # one string, two words: the row that cuts it wins
            {"word": "kopó", "kind": "conjunction"},
            {"word": "tamiso", "kind": "possessive", "cut": True, "parts": [{"form": "ta", "kind": "c.concord"}, {"form": "miso", "kind": "c.stem"}]},
            {"word": "bad", "kind": "of form", "cut": True, "parts": [{"form": "b", "kind": "c.concord"}, {"form": "e", "kind": "c.stem"}]}]
    S = spec.Spec(full({**SPEC, "function_words": rows}))
    assert S.fwords["zua"] == [("zu", "c.concord"), ("a", "c.stem")] and S.fwords["kopo"] == [("kopo", "whole")]
    assert S.fwords["tamiso"] == [("tamiso", "whole")]                                   # also in whole_words: whole
    assert S.fwords["bad"] == [("bad", "whole")] and S.fword_conflicts == [{"word": "bad", "why": "the parts do not rebuild the word"}]
    assert S.content_class is True and spec.Spec(full(SPEC)).content_class is False


def test_the_delivery_id_reads_the_specifications_content_not_its_address_or_bookkeeping():
    a = full({**SPEC, "function_words": [{"word": "kopo", "kind": "conjunction", "confirmed": "text", "seen": {"tokens": 3}}]})
    b = json.loads(json.dumps(a))
    b.update({"version": "t2", "built_on": "toy@1", "phase": "beta", "attribution": "x", "generated_by": "y", "confirmed_against": "z"})
    b["function_words"][0].update({"confirmed": "grammar", "seen": {"tokens": 99}})
    assert spec.spec_sha(a) == spec.spec_sha(b)
    b["function_words"][0]["word"] = "kopa"
    assert spec.spec_sha(a) != spec.spec_sha(b)


def test_a_roots_row_may_ask_to_be_cut_without_links_and_the_perfect_section_is_read():
    s = full({**SPEC, "roots": [{"root": "li", "kind": "v.root", "final": "none", "cut_without_links": True, "alternates": ["ri"]},
                                {"root": "b", "kind": "v.root", "cut_without_links": True}, {"root": "manyi", "kind": "v.root", "final": "none"},
                                {"root": "f", "kind": "v.root"}],
              "perfect": {"rules": [{"stem_ends": "ye", "after": "a consonant", "root": [""]}, {"stem_ends": "dde", "root": ["l", "r"]},
                                    {"stem_ends": "zze", "root": ["zz"]}],
                          "irregular": [{"stem": "wadde", "root": "w"}, {"stem": "zze", "root": "jj", "also": "dd"},
                                        {"stem": "manyi", "root": "many"}]}})
    S = spec.Spec(s)
    assert S.nolinks == {"li", "ri", "b"} and "f" not in S.nolinks
    assert [r[0] for r in S.perfect_rules] == ["dde", "zze", "ye"]                      # the longest ending first
    assert S.perfect_rules[-1] == ("ye", "a consonant", [""])
    assert S.perfect_irr == {"wadde": ["w"], "zze": ["jj", "dd"]}                        # manyi is a row that takes no final: the row stands
    assert "wadde" not in S.roots                                                         # an irregular stem is no row of its own
    T = spec.Spec(full(SPEC))
    assert T.nolinks == set() and T.perfect_rules == [] and T.perfect_irr == {}
    assert spec.spec_sha(s) != spec.spec_sha(full(SPEC))                                  # both sections are content


def test_the_subject_place_is_a_family_rule_a_specification_may_switch_off(tmp_path):
    assert spec.Spec(full(SPEC)).subject_must is True                                     # absent = on
    assert spec.Spec(full({**SPEC, "places": {"v.subject": {"obligatory": False}}})).subject_must is False
    N = spec.Spec(full({**SPEC, "names": SPEC["names"] + [{"kind": "v.subject", "form": "n-"}]}))
    assert N.forms["v.subject"]["ŋ"] == [{"before ŋ"}, "family rule"]                     # the first person n before the velar nasal
    assert "ŋ" not in spec.Spec(full(SPEC)).forms["v.subject"]
    # every subject form is named as an object form too: the lone prefix before the root is the subject all the same
    W, _S0, _L = toy()
    ed = toy_edition(tmp_path, W)
    s = full({"language": "toy", "version": "t1",
              "names": [{"kind": k, "form": f} for k in ("v.subject", "v.object") for f in ("ta-", "ko-", "zu-", "ni-")] +
                       [{"kind": "v.tam", "form": "-mi-"}, {"kind": "v.final", "form": "-a"}, {"kind": "v.final", "form": "-e"}],
              "closed": [{"kind": "v.subject"}, {"kind": "v.tam"}, {"kind": "v.object"}]})
    out, report, free, _extra = spec.apply(ed, s, W=W)
    assert report["subject_place"]["rule"] is True
    verbs = [ps for ps in out.values() if len(ps) > 1 and any(l == "v.root" for _t, l in ps) and ps[0][1] != "v.root"]
    assert len(verbs) > 100
    assert all(ps[0][1] == "v.subject" for ps in verbs)       # never object or tense first, also before a stem in e (v0.5.4)
    assert report["after_the_learning"] == {"named_form_joined": {}, "fused_rule_at_the_word_start": {}, "unit": "tokens"}
    assert {w: [t for t, _l in ps] for w, ps in out.items()} == {w: [t for t, _l in ps] for w, ps in free.items()}     # labels only: no cut moved
    out2, report2, _f, _x = spec.apply(ed, {**s, "places": {"v.subject": {"obligatory": False}}}, W=W)
    assert report2["subject_place"] == {"rule": False, "word_types_relabelled": 0, "tokens_relabelled": 0}
    assert report["sound_changes_after_the_first_person_nasal"] == {"rules": [], "types": 0, "tokens": 0}     # the toy has no such nasal


def test_a_stem_whose_first_sound_changes_after_the_nasal_is_cut_and_its_root_is_in_the_table(tmp_path, monkeypatch):
    from family_split_toy import ROOTS
    monkeypatch.setattr(spec, "SOUND_MIN", 4)                                             # the toy has three roots in l-, six stems
    W, _S0, _L = toy()
    for k, r in enumerate(ROOTS):
        if r[0] == "l":                                                                   # n + l is written nd: n|dumeg|a for lumeg
            for fv in ("a", "e"):
                W["nd" + r[1:] + fv] = {"n": 6, "pos": {"verb": 6}, "pn": {"first.plural": 6}, "neg": 0, "obj": 0, "subj": {}, "tense": {"present": 6},
                                        "stem": {}, "half": [3, 3], "lex": {f"x:{k}": 6}, "prep": {}}
    ed = toy_edition(tmp_path, W)
    p = tmp_path / "cut.json"
    p.write_text(json.dumps({"format": "bcv-override/0.1", "language": "toy", "version": "t1",
                             "names": [{"kind": "v.subject", "form": x} for x in ("ta", "ko", "zu", "ni", "n")] + [{"kind": "v.tam", "form": "mi"}],
                             "closed": [{"kind": "v.subject"}, {"kind": "v.tam"}]}), encoding="utf-8")
    report = spec.main(ed, p, log=None)
    assert report["sound_changes_after_the_first_person_nasal"] == {
        "rules": [{"after": "n", "written": "d", "stands_for": "l", "stems": 6, "of_stems_written_so_and_not_seen_elsewhere": 6}], "types": 6, "tokens": 36}
    d = ed.out / "spec"
    with gzip.open(d / "toy_one.split.json.gz", "rt", encoding="utf-8") as f:
        assert json.load(f)["words"]["ndumega"] == [["n", "v.subject"], ["dumeg", "v.root"], ["a", "v.final"]]     # the part keeps its letters
    rows = list(csv.DictReader(open(d / "toy_one.sound_changes.tsv", encoding="utf-8"), delimiter="\t"))
    assert list(rows[0]) == ["word", "tokens", "cut", "part", "stands_for", "kind", "rule"] and len(rows) == 6
    assert {"word": "ndumega", "tokens": "6", "cut": "n|dumeg|a", "part": "dumeg", "stands_for": "lumeg", "kind": "v.root", "rule": "after n: d = l"} in rows
    assert "toy_one.sound_changes.tsv" in json.load(open(d / "toy_one.delivery.json", encoding="utf-8"))["files"]


def test_a_form_may_be_named_with_the_place_it_follows():
    # Ganda's negative ta stands after the subject (ba|ta|manyi), never at the word start
    assert spec.where_ok("after subject", "batamanyi", 2, "ta", "v.subject") is True
    assert spec.where_ok("after subject", "batamanyi", 2, "ta", "v.neg+v.subject") is True      # after a fused part that holds it
    assert spec.where_ok("after subject", "tamanyi", 0, "ta", None) is False
    assert spec.where_ok("after subject", "abatamanyi", 3, "ta", "v.rel") is False
    assert spec.where_ok("after nothing we know", "x", 0, "x", "v.subject") is None             # still reported as unread
    S = spec.Spec(full({**SPEC, "names": SPEC["names"] + [{"kind": "v.neg", "form": "-ta-", "where": "after subject"}]}))
    assert "after subject" in S.forms["v.neg"]["ta"][0] and not S.unread


def test_the_tense_place_is_filled_once_where_the_specification_says_so(tmp_path):
    # reader round 3 (v0.5.5): places.v.tam = {"repeat": false}. A second tense form right after a tense is, in this order, part of
    # a tense the specification NAMES in one piece (Swahili taka, ngeli: joined), the object where the form is an object form
    # (a|ka|ku|jibu), or reported. A step on the learned cut: without the switch nothing moves.
    from family_split_toy import ROOTS, SUBJ
    assert spec.Spec(full(SPEC)).tam_repeat is True                                       # absent = a tense may follow a tense
    assert spec.Spec(full({**SPEC, "places": {"v.tam": {"repeat": False}}})).tam_repeat is False
    W, _S0, _L = toy()
    for k, r in enumerate(ROOTS):
        for s_, pn in SUBJ.items():
            W[s_ + "mizu" + r + "a"] = {"n": 4, "pos": {"verb": 4}, "pn": {pn: 4}, "neg": 0, "obj": 0, "subj": {}, "tense": {"past": 4}, "stem": {},
                                        "half": [2, 2], "lex": {f"x:{k}": 4}, "prep": {}}
    ed = toy_edition(tmp_path, W)
    names = [{"kind": "v.subject", "form": f + "-"} for f in SUBJ] + [{"kind": "v.tam", "form": "-mi-"}, {"kind": "v.tam", "form": "-zu-"},
                                                                      {"kind": "v.final", "form": "-a"}, {"kind": "v.final", "form": "-e"}]
    s = full({"language": "toy", "version": "t1", "names": names, "closed": [{"kind": "v.subject"}, {"kind": "v.tam"}, {"kind": "v.object"}]})
    two = [("ta", "v.subject"), ("mi", "v.tam"), ("zu", "v.tam")]
    n = 4 * len(ROOTS) * len(SUBJ)
    out, report, _f, _x = spec.apply(ed, s, W=W)
    assert out["tamizu" + ROOTS[0] + "a"][:3] == two
    assert report["tense_place"] == {"repeat": True, "unit": "tokens", "two_forms_joined_as_one_named_tense": {},
                                     "second_tense_relabelled_object": {}, "second_tense_not_an_object_form": {}}
    assert report["second_negative_read_as_the_stem_start"] == {"types": 0, "tokens": 0}
    off = {"places": {"v.tam": {"repeat": False}}}
    out, report, _f, _x = spec.apply(ed, {**s, **off}, W=W)                               # no object form zu, no tense mizu: reported
    assert out["tamizu" + ROOTS[0] + "a"][:3] == two
    assert report["tense_place"]["second_tense_not_an_object_form"] == {"mi+zu": n}
    obj = {**s, **off, "names": names + [{"kind": "v.object", "form": "-zu-"}]}
    out, report, _f, _x = spec.apply(ed, obj, W=W)                                        # zu is an object form: the object
    assert out["tamizu" + ROOTS[0] + "a"][:3] == two[:2] + [("zu", "v.object")]
    # mi + zu named as ONE tense: joined (asked before the object; a part the learning itself made the object is left alone)
    out, report, _f, _x = spec.apply(ed, {**s, **off, "names": names + [{"kind": "v.tam", "form": "-mizu-"}]}, W=W)
    assert out["tamizu" + ROOTS[0] + "a"][:2] == [("ta", "v.subject"), ("mizu", "v.tam")]
    assert report["tense_place"]["two_forms_joined_as_one_named_tense"] == {"mizu": n}
    assert report["tense_place"]["second_tense_relabelled_object"] == {}
    assert all("".join(t for t, _l in ps) == w for w, ps in out.items())
