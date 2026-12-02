"""A toy language for the family_split tests (invented: no edition data, no real language).

    verb   subject (ta / ko / zu / ni) + tense (mi or none) + root (CVCVC) + final (a / e)       ta|mi|lumeg|a
    noun   class prefix (so singular / ve plural) + stem (CVCV)                                   so|kibo
Every root / stem has its own source word (x:<n> / y:<n>); the subject form goes with one person.number of the source verb.
The roots share their middle (ume, aki ...), so a cut moved by one letter gives cores that many unrelated words share.
"""
import csv
import gzip
import json

CONS, VOW, MID = "lspdfgbknrtvz", "aeiou", ("ume", "aki", "oro", "esa", "ito")
SUBJ = {"ta": "third.singular", "ko": "third.plural", "zu": "first.singular", "ni": "second.singular"}
ROOTS = [CONS[i % 13] + MID[i % 5] + CONS[(i * 7 + 5) % 13] for i in range(39)]
STEMS = [CONS[(i * 3 + 1) % 13] + VOW[(i + 2) % 5] + CONS[(i * 4 + 2) % 13] + VOW[(i * 3) % 5] for i in range(26)]


def toy():
    """(word statistics in the shape of words.words, the intended split {word: [parts]}, the same with labels)"""
    W, S, L = {}, {}, {}
    for k, r in enumerate(ROOTS):
        for s, pn in SUBJ.items():
            for t in ("", "mi"):
                for fv in ("a", "e"):
                    w = s + t + r + fv
                    W[w] = {"n": 6, "pos": {"verb": 6}, "pn": {pn: 6}, "neg": 0, "obj": 0, "subj": {}, "tense": {"past" if t else "present": 6},
                            "stem": {}, "half": [3, 3], "lex": {f"x:{k}": 6}, "prep": {}}
                    L[w] = [(s, "v.subject")] + ([(t, "v.tam")] if t else []) + [(r, "v.root"), (fv, "v.final")]
    for k, st in enumerate(STEMS):
        for c in ("so", "ve"):
            W[c + st] = {"n": 8, "pos": {"noun": 8}, "pn": {}, "neg": 0, "obj": 0, "subj": {}, "tense": {}, "stem": {}, "half": [4, 4],
                         "lex": {f"y:{k}": 8}, "prep": {}}
            L[c + st] = [(c, "n.class"), (st, "n.stem")]
    S = {w: [t for t, _l in ps] for w, ps in L.items()}
    return W, S, L


def toy_edition(tmp_path, W=None, tag="toy_one", iso="toy"):
    """an Edition in a temporary work folder with the toy noun tables and (when W is given) its cached word statistics, so no
    verse dump and no alignment files are needed"""
    from lexeme_aligner.family_split.edition import Edition
    ed = Edition(tag, iso, tmp_path / "work")
    ed.tables.mkdir(parents=True)
    with open(ed.tables / "nouns.tsv", "w", newline="", encoding="utf-8") as f:
        w_ = csv.writer(f, delimiter="\t")
        w_.writerow(["surface", "augment", "prefix", "stem", "class"])
        for st in STEMS:
            for c, cl in (("so", "1"), ("ve", "2")):
                w_.writerow([c + st, "", c, st, cl])
    with open(ed.tables / "classes.tsv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f, delimiter="\t").writerow(["role", "form"])
    if W is not None:
        ed.cache.mkdir(parents=True)
        for name in (f"{tag}.words.json.gz", f"{tag}.half0.words.json.gz", f"{tag}.half1.words.json.gz"):
            with gzip.open(ed.cache / name, "wt", encoding="utf-8") as f:
                json.dump(W, f)
    return ed


# a toy family table in the shape of config/family-internal/<family>.json (invented shapes: four classes)
FAMILY = {"format": "family-internal/0.1", "family": "toy", "noun_classes": {
    "proto": {"1": {"noun": ["s", "o"], "agreement": ["s", "o"], "number": "sg"}, "2": {"noun": ["v", "e"], "agreement": ["v", "e"], "number": "pl"},
              "3": {"noun": ["k", "i"], "agreement": ["k", "i"], "number": "sg"}, "4": {"noun": ["n", ""], "agreement": ["z", "i"], "number": "pl"}},
    "reflex": {"s": ["s", "z", ""], "v": ["v", "f"], "k": ["k", "g"], "n": ["n", "m", ""], "z": ["z", "s"]},
    "vowel_reflex": {"o": ["o", "u"], "e": ["e", "i"], "i": ["i", "e"], "": [""]},
    "reflex_override": [{"proto": ["z", "i"], "reflexes": ["z"]}],
    "pairings": [[1, 2], [3, 4]], "subject_forms": {"1": {"a": 1.0}},
    "prefixless_classes": [4], "locative_classes": [3], "same_class_sets": [[1, 3]], "one_form_pair": [3, 4],
    "augment_vowel": {"o": "o", "e": "e"}, "augment_vowel_of_bare_class": "i", "of_coalescence": {"a": "a", "i": "e"}, "syllabic_prefix": {"k": {"i": 0.8, "other": 0.3}}}}


def tok(i, lex, pos, **kw):
    """one source token of the verse dump (words.dump): every field, None unless given"""
    t = {"i": i, "lex": lex, "pos": pos, "content": pos in ("noun", "verb", "adj"), "num": None, "gen": None, "state": None, "case": None, "person": None,
         "head": None, "role": None, "cgroup": None, "crole": None, "key": None, "surface": "", "tense": None, "stem": None}
    t.update(kw)
    return t


def toy_verses(n_nouns=12, times=4):
    """a toy verse dump for the noun cut: nouns so-STEM (singular) / ve-STEM (plural); the word 'of' (sa / va), the possessive
    (sake / vake) and the verb (so- / ve-) agree with the noun. Hebrew-shaped source: construct pairs, a suffixed pronoun, a verb
    with its subject."""
    V, k = [], 0
    for _ in range(times):
        for n in range(n_nouns):
            for num, pre, c in (("singular", "so", "s"), ("plural", "ve", "v")):
                noun, other, lex = pre + STEMS[n], "so" + STEMS[(n + 1) % n_nouns], f"hbo:n{n}"
                verses = [
                    # noun 'of' noun
                    ([tok(0, lex, "noun", num=num, crole="regens", cgroup=1), tok(1, f"hbo:n{(n + 1) % n_nouns}", "noun", num="singular", crole="rectum", cgroup=1)],
                     [noun, c + "a", other], {0: [0], 1: [2]}),
                    # noun + possessive
                    ([tok(0, lex, "noun", num=num, crole="regens", cgroup=1), tok(1, "hbo:p3", "pron", person="third", num="singular", crole="rectum", cgroup=1)],
                     [noun, c + "ake"], {0: [0], 1: [1]}),
                    # verb + its subject noun
                    ([tok(0, f"hbo:v{n % 5}", "verb", person="third", num=num, tense="past"), tok(1, lex, "noun", num=num, head=0, role="s")],
                     [pre + ROOTS[n % 5] + "a", noun], {0: [0], 1: [1]}),
                ]
                for src, tgt, links in verses:
                    k += 1
                    V.append({"ref": ("GEN", 1 + k // 30, 1 + k % 30), "src": src, "tgt": tgt, "links": links})
    return V
