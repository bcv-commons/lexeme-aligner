"""Reader for the language cut specification (bcv-override/0.1, written by the language layer) and the recut it asks for.

With closed kinds the verb's prefix chain is parsed as a TYPED TEMPLATE (family configuration: the order of places); at a closed
place only the specification's forms may stand (its `names`, its `sound_rules` surfaces, and the family sound rule's forms of them
before a vowel: Cu -> Cw, Ci -> Cy, concord CV -> C); at a place that is not closed the learned open-syllable units still may.
The stem side is the free model's (root from translation families, root + learned ending). A word with no template parse is not
forced: it stays whole and is reported.

    load(path | "hf://<dataset repo>@<revision>/<file>")       -> specification dict (hf:// downloads; a local path reads no network)
    apply(ed, spec, W=None)                                     -> (out {word: [(text, kind)]}, report, free_out, extra)
    main(ed, path, ref=None, heldout=False)                     -> <work>/out/spec/<tag>.split.json.gz, .refused.tsv, .forms.tsv,
                                                                 .open.split.json.gz (the free split, always beside it),
                                                                 .report.json, .unsettled.tsv, .delivery.json
Reads: the specification file, the word statistics (words.words) and the noun cut tables, as the free split does.

    python -m lexeme_aligner family-split spec --tag TAG --iso ISO --spec FILE|hf://... [--ref REFERENCE.parquet] [--heldout]
"""
import os
import collections, csv, datetime, gzip, hashlib, json, math, sys
from pathlib import Path

from . import verdict, words as data
from .bantu import split as bsplit, verbs2

HERE = Path(__file__).resolve().parent
# the modules the delivery id is taken over (the work-folder list was data, verbs, verbs2, families, bsplit, spec, verdict)
CODE = ("words.py", "bantu/verbs.py", "bantu/verbs2.py", "bantu/families.py", "bantu/split.py", "spec.py", "verdict.py", "bantu/noun_rows.py", "bantu/vowel_root.py")
VOW = set("aeiou")
PCHAR = 1 / 28
NASALS = ("n", "m", "ŋ")
SOUND = os.environ.get("SPEC_SOUND", "1") == "1"       # the learned sound change after the first person nasal (2026-12-02)
PEEL_MIN = int(os.environ.get("SPEC_PEEL_MIN", "1"))
ONE_NEG = os.environ.get("SPEC_ONE_NEG", "1") == "1"         # a verb word has one negative: te|mu|si|simul|a was two (reader round 3;
                                                             # a step on the learned cut: inside the learning it moved unrelated words)
AFTER = os.environ.get("SPEC_AFTER", "1") == "1"             # the two steps after the learning that a v0.5.4 row asks for
DEBUG = [x for x in os.environ.get("SPEC_DEBUG", "").split(",") if x]
SOUND_MIN = int(os.environ.get("SPEC_SOUND_MIN", "12"))
# family configuration (Bantu): the order of the places before the stem; (kind, how many at most)
# options the specification switches on: the relative BEFORE the subject (a v.rel row with where "word start": Ganda) in place of
# the relative after the tense (Swahili); v.inf directly before a root flagged keeps_ku (Swahili a|li|ku|l|a)
CONTENT_POS = ("verb", "noun", "adj", "adv", "name", "num")
# experiment (owner's function-word principle, 2026-12-01): a word's class counted over the links of source content words only.
# Off without a `function_words` list in the specification (see the note in apply()); on with one (v0.5: the list is the witness
# for "this is a function word" that the function links used to be). SPEC_CONTENT_CLASS=1 / =0 forces it.
CONTENT_CLASS = os.environ.get("SPEC_CONTENT_CLASS")
# keys of a specification that cannot change a cut: left out of the delivery id's hash (make-tanakh-research 2026-12-01)
NOT_IN_ID = ("version", "built_on", "confirmed_against", "phase", "attribution", "generated_by")


def spec_sha(s):
    """the specification's CONTENT: the same for a local file and for the published one, and unchanged by the keys in NOT_IN_ID
    and by a row's `confirmed` / `seen`"""
    import hashlib
    def clean(x, top=False):
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items() if not (top and k in NOT_IN_ID) and k not in ("confirmed", "seen")}
        return [clean(v) for v in x] if isinstance(x, list) else x
    return hashlib.sha256(json.dumps(clean(s, True), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def templates(S):
    fin = ([("v.rel", 1)] if S.rel_first else []) + [("v.neg", 1), ("v.subject", 1), ("v.neg", 1), ("v.tam", 2)] + \
          ([("v.rel", 1)] if S.rel_mid else []) + [("v.object", 1)] + ([("v.inf", 1, "keeps")] if S.keeps else [])
    if S.pre:                                          # reader round 4 (2026-12-05, Zinza): a non-negative pre-initial place before all
        fin = [("v.pre", 1)] + fin                     # (ni progressive, ki conditional, ka temporal, relative augment)
    return {"finite": fin, "infinitive": [("v.inf", 1), ("v.neg", 1), ("v.tam", 1), ("v.object", 1)]}


KINDS = ("v.rel", "v.neg", "v.subject", "v.tam", "v.object", "v.inf")
CONCORD_KINDS = ("v.subject", "v.object")        # the family sound rule's bare-consonant form applies to concords only


PLACE_WORDS = {"subject": "v.subject", "tense": "v.tam", "negative": "v.neg", "object": "v.object", "relative": "v.rel", "infinitive": "v.inf"}


def where_ok(where, w, i, f, prev=None):
    """True / False; None = a `where` this reader cannot read (taken as "any" and reported). `prev` = the kind of the part
    before, for "after subject" and its like (v0.5.4: the negative ta stands after the subject, ba|ta|manyi)"""
    j = i + len(f)
    if where in (None, "", "any"):
        return True
    if where.startswith("after ") and where[6:].strip() in PLACE_WORDS:
        return prev is not None and PLACE_WORDS[where[6:].strip()] in prev.split("+")
    if where == "word start":
        return i == 0
    if where == "word end":
        return j == len(w)
    for side, ch in (("before ", w[j] if j < len(w) else ""), ("after ", w[i - 1] if i else "")):
        if where.startswith(side):
            x = where[len(side):].strip()
            if x in ("a nasal", "nasal"):                # v0.2 Zinza (reader round 4): m, n, ŋ (a prenasalized consonant or the nasal object)
                return ch in ("m", "n", "ŋ")
            if x == "vowel":
                return ch in VOW and ch != ""
            if x == "consonant":
                return ch != "" and ch not in VOW
            letters = [y.strip() for y in x.split(",")]
            if all(y.isalpha() and len(y) <= 2 for y in letters):
                return ch != "" and any((w[j:j + len(y)] if side == "before " else w[max(i - len(y), 0):i]) == y for y in letters)
    return None


def load(path):
    path = str(path)
    if path.startswith("hf://"):
        from huggingface_hub import hf_hub_download
        repo, _, file = path[5:].partition("/")
        if "@" not in repo:                       # hf://owner/name@rev/file
            owner, _, rest = file.partition("/")
            repo, file = repo + "/" + owner, rest
        repo, _, rev = repo.partition("@")
        path = hf_hub_download(repo, file, revision=rev or None, repo_type="dataset")
    s = json.load(open(path, encoding="utf-8"))
    for k in ("names", "not_a_form", "must_cut", "must_not_cut", "whole_words", "roots", "sound_rules", "joins", "closed"):
        s.setdefault(k, [])
    return s


class Spec:
    def __init__(self, s):
        self.s = s
        self.closed = {c["kind"] for c in s["closed"] if c.get("complete", True)}
        self.forms = collections.defaultdict(dict)            # kind -> {surface: [set of where, status]}
        self.fused = collections.defaultdict(set)             # (surface, kinds) -> set of where
        self.fused_end = set()                                # stem ends that are root + final in one (Ganda perfect)
        self.unread = set()
        def add(kind, f, where, status):
            e = self.forms[kind].setdefault(f, [set(), status])
            e[0].add(where or "any")
        for r in s["names"]:
            f = data.plain(r["form"].strip("- "))
            if f.isalpha() and not r.get("tone"):
                add(r["kind"], f, r.get("where"), "named")
        vowel_rule = set()
        for r in s["sound_rules"]:
            f = data.plain(r["surface"].strip("- "))
            kinds = tuple(p["kind"] for p in r["parts"])
            if kinds == ("v.root", "v.final"):
                self.fused_end.add(f)
            elif len(kinds) == 1:
                add(kinds[0], f, r.get("where"), "sound rule")
                if r.get("where") == "before vowel":
                    vowel_rule.add(kinds[0])
            else:
                self.fused[(f, kinds)].add(r.get("where") or "any")
        for kind in list(self.forms):                          # family sound rule before a vowel, where the specification gives none
            if kind not in KINDS or kind in vowel_rule or kind == "v.rel":
                continue
            for f, (wh, st) in list(self.forms[kind].items()):
                if st != "named" or wh != {"any"} or f[-1] not in VOW:
                    continue
                c, v = f[:-1], f[-1]
                new = ([c + "w"] if v in "uo" else []) + ([c + "y"] if v in "ie" else []) + ([c] if c and kind in CONCORD_KINDS else [])
                for x in new:
                    if x and x not in self.forms[kind]:
                        self.forms[kind][x] = [{"before vowel"}, "family rule"]
        for kind in CONCORD_KINDS:                             # the first person n before the velar nasal is written ŋ (ŋ|ŋamb|a)
            if "n" in self.forms.get(kind, {}) and "ŋ" not in self.forms[kind]:
                self.forms[kind]["ŋ"] = [{"before ŋ"}, "family rule"]
        self.banned = {(r["kind"], data.plain(r["form"].strip("- "))) for r in s["not_a_form"]}
        self.roots = {data.plain(x.strip("- ")) for r in s["roots"] for x in [r["root"]] + list(r.get("alternates", []))}
        self.keeps = {data.plain(r["root"].strip("- ")) for r in s["roots"] if r.get("keeps_ku")}
        keyed = any("final" in r for r in s["roots"])            # `final: "none"` (v0.4): a root that takes no final (li, na, jibu)
        self.nofinal = {data.plain(x.strip("- ")) for r in s["roots"] for x in [r["root"]] + list(r.get("alternates", []))
                        if (r.get("final") == "none" if keyed else set(data.plain(x)) & VOW)}
        # `cut_without_links` on a roots row (v0.5.3): a function verb ("to be", "to have"). Hebrew often writes no verb where
        # it stands, so few of its occurrences carry a content link: its forms are cut on the template alone
        self.nolinks = {data.plain(x.strip("- ")) for r in s["roots"] if r.get("cut_without_links")
                        for x in [r["root"]] + list(r.get("alternates", []))}
        # `perfect` (v0.5.3): the perfect stem is the root fused with its ending; rules by the stem's ending, and irregular
        # stems
        pf = s.get("perfect") or {}
        self.perfect_rules = sorted(((data.plain(r["stem_ends"]), r.get("after"), [data.plain(c) for c in r["root"]])
                                     for r in pf.get("rules", [])), key=lambda r: -len(r[0]))
        self.perfect_irr = {data.plain(r["stem"]): [data.plain(r["root"])] + ([data.plain(r["also"])] if r.get("also") else [])
                            for r in pf.get("irregular", []) if data.plain(r["stem"]) not in self.nofinal}
        # places.v.subject = {"obligatory": false} switches the family rule off (2026-12-02): a finite verb has its subject
        # place filled
        ps_ = (s.get("places") or {}).get("v.subject")
        self.subject_must = not (isinstance(ps_, dict) and ps_.get("obligatory") is False) and os.environ.get("SPEC_SUBJECT", "1") == "1"
        # places.v.tam = {"repeat": false} (2026-12-02, Swahili): the tense place is filled once; a second tense form right after a
        # tense is the object where the form is an object form (a|ka|ku|jibu, a|ta|li|fany|a). Labels only, after the learning.
        pt_ = (s.get("places") or {}).get("v.tam")
        self.tam_repeat = not ((isinstance(pt_, dict) and pt_.get("repeat") is False) or os.environ.get("SPEC_TAM_REPEAT") == "0")
        self.spec_stems = set()                                # set by apply(): a roots row + a named enclitic or relative
        pl = (s.get("places") or {}).get("v.rel")              # explicit since v0.2; before: inferred from a "word start" row
        self.rel_first = ("before subject" in pl) if pl else any(r["kind"] == "v.rel" and r.get("where") == "word start" for r in s["names"])
        self.rel_mid = ("after tense" in pl) if pl else not self.rel_first
        self.rel_end = ("word end" in pl) if pl else not self.rel_first
        self.whole = {data.plain(x if isinstance(x, str) else x.get("word", "")) for x in s["whole_words"] + s["must_not_cut"]}
        self.must = {data.plain(r["word"]): [(data.plain(p["form"]), p["kind"]) for p in r["parts"]] for r in s["must_cut"] if "word" in r}
        # function_words (v0.5): the language's closed list. A listed word is a function word: whole, or cut as its row says
        # (`cut` + `parts`: concord + stem of an "of" form or a possessive); it takes no part in the class test. A word that is
        # also in whole_words is whole. Two rows for one word (one string, two words): a row that cuts it wins.
        self.fwords, self.fword_conflicts = {}, []
        for r in s.get("function_words", []):
            w = data.plain(r["word"])
            ps = [(data.plain(p["form"]).strip("- "), p.get("kind", "c.stem")) for p in r.get("parts", [])] if r.get("cut") else []
            if ps and "".join(t for t, _l in ps) != w:
                self.fword_conflicts.append({"word": w, "why": "the parts do not rebuild the word"}); ps = []
            new = ps if ps and w not in self.whole else [(w, "whole")]
            if w in self.fwords and self.fwords[w] != new and len(self.fwords[w]) > 1 and len(new) > 1:
                self.fword_conflicts.append({"word": w, "why": "two rows cut it differently"})
            if w not in self.fwords or len(new) > 1:
                self.fwords[w] = new
        # v.pre named by the specification (v0.1 Zinza): its own place at the word start; else the free run's v.pre is the negative
        self.pre = bool(self.forms.get("v.pre"))
        self.content_class = CONTENT_CLASS == "1" if CONTENT_CLASS in ("0", "1") else bool(self.fwords)
        self.tpl = templates(self)

    def ok(self, wheres, w, i, f, prev=None):
        for wh in wheres:
            r = where_ok(wh, w, i, f, prev)
            if r is None:
                self.unread.add(wh); r = True
            if r:
                return True
        return False

    def at(self, kind, w, i, m, prev=None):
        out = [f for f, (wh, _st) in self.forms.get(kind, {}).items() if w.startswith(f, i) and self.ok(wh, w, i, f, prev)]
        if kind not in self.closed and kind not in ("v.inf", "v.rel"):
            out += [u for u in verbs2.units_at(w, i, m.glides, m.sm, m.banned if i else frozenset()) if u not in out]
        return [f for f in out if (kind, f) not in self.banned]

    def parses(self, w, m):
        out = set()
        for tpl in self.tpl.values():
            def go(i, j, used, acc, keeps):
                st = w[i:]
                if (verbs2.stem_ok(st) or st in self.roots or st in self.spec_stems) and (not keeps or m.cut_stem(st)[0] in self.keeps or st[:-1] in self.keeps) \
                        and (acc or st in self.roots or m.cut_stem(st)[0] in self.roots or m.root.get(m.cut_stem(st)[0], 0) >= 2):
                    out.add((tuple(acc), st))                   # no prefix at all = the bare stem (imperative): a known root only
                if len(acc) >= verbs2.MAXU or len(w) - i <= 2:
                    return
                for jj in range(j, len(tpl)):
                    kind, mx = tpl[jj][0], tpl[jj][1]
                    kp = len(tpl[jj]) > 2
                    u0 = used if jj == j else 0
                    if u0 < mx:
                        for f in self.at(kind, w, i, m, acc[-1][1] if acc else None):
                            if len(w) - i - len(f) >= (1 if kp else 2):
                                go(i + len(f), jj, u0 + 1, acc + [(f, kind)], kp)
                    if u0:
                        continue
                    for (f, kinds), wh in self.fused.items():
                        if kinds[0] != kind or not w.startswith(f, i) or len(w) - i - len(f) < 2 or not self.ok(wh, w, i, f, acc[-1][1] if acc else None):
                            continue
                        k = jj
                        for nk in kinds[1:]:
                            k = next((x for x in range(k + 1, len(tpl)) if tpl[x][0] == nk), None)
                            if k is None:
                                break
                        if k is not None:
                            go(i + len(f), k, 1, acc + [(f, "+".join(kinds))], False)
            go(0, 0, 0, [], False)
        return sorted(out)                                     # a set: its order moved with the hash seed, and ties in the score with it


def apply(ed, s, W=None, log=None, iters=5, min_stems=5):
    S = s if isinstance(s, Spec) else Spec(s)
    W = W if W is not None else data.words(ed)
    free, stats, m = bsplit.analyse(ed, W=W)
    verbs = [w for w, ps in free.items() if any(l.startswith("v.") for _t, l in ps) and w not in S.fwords]
    CONTENT_CLASS = S.content_class
    # a `roots` row is evidence the text could not give: a word the free run left whole, linked to verbs, with a template parse
    # onto such a root, is cut (Ganda a|ka|b|a, ba|li; Swahili ku|w|a)
    # a roots row before a named enclitic or relative is a stem the text rarely shows often enough (a|li|ye, te|wa|a|li|wo,
    # wa|b|aa|wo). Only with the tail: the bare root as a stem is left to the text (ta|ka for tak|a was the cost of that)
    tail_forms = [x for x in S.forms.get("v.post", {})] + ([x for x in S.forms.get("v.rel", {})] if S.rel_end else [])
    spec_stems = {r + x for r in S.nofinal for x in tail_forms} \
        | {r + F + x for r in S.roots - S.nofinal for F in S.forms.get("v.final", {}) for x in tail_forms}
    S.spec_stems = spec_stems                                  # a no-final row before a relative ending is a stem too (wa|amini|o)
    key_stems = {r + x for r in S.nolinks & S.nofinal for x in tail_forms} \
        | {r + F + x for r in S.nolinks - S.nofinal for F in S.forms.get("v.final", {}) for x in tail_forms}
    key_free = S.nolinks & S.nofinal
    key_rel = {r + x for r in key_free for x in S.forms.get("v.rel", {})} if S.rel_end else set()
    by_root, by_shape, strong, ku_only, as_inf, as_key = set(), set(), {}, {}, set(), set()
    final1 = {f for f in S.forms.get("v.final", {}) if len(f) == 1} if "v.final" in S.closed else VOW

    def rel_ok(us):
        # a relative marker stands after the subject or the tense unless the language puts it first: o|na ("see", on|a) was the
        # relative o before the root na with nothing in front of it
        return S.rel_first or not any(k == "v.rel" and not any(k2 in ("v.subject", "v.tam", "v.neg") for _f, k2 in us[:i])
                                      for i, (_f, k) in enumerate(us))

    # Family rule, learned per edition (2026-12-02): after the first person nasal (a subject or object written with one nasal
    # letter) a stem's first sound changes (Ganda n + l = nd, n + w = mp, n + y = nj, n + g = ŋŋ, n + l..nasal = nn). A pair
    # (written, stands for) holds where at least SOUND_MIN stems written so after the nasal are seen elsewhere with the other
    # sound and never with the written one. The part keeps the written letters (n|dab|a); the root it stands for is in the
    # delivery's table (<tag>.sound_changes.tsv).
    nasal1 = {(f, k) for k in CONCORD_KINDS for f in S.forms.get(k, {}) if f in NASALS}
    nasalf = {f for f, _k in nasal1}                           # by its form: the change is one of sound, whatever the place is called
    sound, plain_frames = {}, collections.defaultdict(set)
    # a stem that may itself be nasal + changed stem is no witness (ndaba); ny, nw, mw before a vowel are plain onsets (nyaga)
    nc = lambda st: st[:1] in NASALS and st[1:2] not in VOW and st[1:2] not in ("y", "w")
    AL = {}                                                    # (word, prefixes, stem) -> alias(), set in each round of the loop
    plain = lambda st: 0 if nc(st) else len(plain_frames.get(st, ()))

    def alias(us, st):
        """(the stem st stands for, written onset, its onset) after the first person nasal, or None"""
        if not sound or not us or us[-1][0] not in nasalf or plain(st):
            return None
        got = None
        for k in (1, 2):
            c, rest = st[:k], st[k:]
            for c2 in sound.get((us[-1][0], c), ()):
                a = c2 + rest
                if plain(a) >= 2 and (got is None or plain(a) > plain(got[0])):
                    got = (a, c, c2)
        return got

    def set_aliases(P):
        """only for a word with no reading on a stem seen elsewhere (te|ki|nna|tuuk|a is no te|ki|n|natuuk|a)"""
        AL.clear()
        for w, ps in P.items():
            if any(us and us[-1][0] not in nasalf and plain(st) >= 2 for us, st in ps):
                continue
            for us, st in ps:
                a = alias(us, st)
                if a:
                    AL[(w, us, st)] = a

    def learn_sound(P, best):
        plain_frames.clear()
        for w, (us, st) in best.items():
            if us and us[-1][0] not in nasalf:
                plain_frames[st].add(tuple(f for f, _k in us))
        onsets = collections.defaultdict(set)                  # rest of a stem -> the onsets it is seen with
        for st in plain_frames:
            if plain(st) >= 2:
                for k in (0, 1, 2):
                    if not set(st[:k]) & VOW and len(st) - k >= 2:
                        onsets[st[k:]].add(st[:k])
        pairs, unknown = collections.defaultdict(set), collections.defaultdict(set)
        for w, ps in P.items():
            if any(us and us[-1][0] not in nasalf and plain(st) >= 2 for us, st in ps):
                continue                                       # the word has a reading on a stem seen elsewhere
            for us, st in ps:
                if us and us[-1][0] in nasalf and not plain(st):
                    for k in (1, 2):
                        c, rest = st[:k], st[k:]
                        if set(c) & VOW or len(rest) < 2:
                            continue
                        unknown[(us[-1][0], c)].add(rest)
                        for c2 in onsets.get(rest, ()):
                            if c2 != c:
                                pairs[(us[-1][0], c, c2)].add(rest)
        top_ = collections.Counter()
        for (n_, c, c2), rs in pairs.items():
            top_[(n_, c)] = max(top_[(n_, c)], len(rs))
        new = collections.defaultdict(list)
        for (n_, c, c2), rs in sorted(pairs.items(), key=lambda kv: (len(kv[0][1]), -len(kv[1]), kv[0])):
            if len(c) == 2 and (n_, c[0]) in new:              # one changed letter first: n + d has its rule, n + dy is no second one
                continue
            if len(rs) >= SOUND_MIN and len(rs) >= 0.5 * top_[(n_, c)]:
                new[(n_, c)].append(c2)
        sound.clear(); sound.update(new)
        return {k: (len(v), len(unknown[k[:2]])) for k, v in pairs.items() if k[2] in new.get(k[:2], ())}

    def subject_ok(p):
        """Family rule (make-tanakh-research 2026-12-02): a finite verb has its subject place filled. A lone prefix before the
        root is the subject (a|gamb|a, ba|gamb|a: not tense, not object); a word-initial tense or object with no subject before
        it is none. Free of the rule: the bare stem, the infinitive, and an object alone before a stem in e whose form is no
        subject form (the imperative with its object). Where the form is both (mu|gend|e "that you go", mu|gamb|e also "tell
        him"), the word is read as subject + stem: which one an occurrence is, the clause decides, not the cut (v0.5.4)"""
        us, st = p
        if not us or us[0][1] == "v.inf" or any("v.subject" in k for _f, k in us):
            return True
        # ... a stem in e that is no perfect stem (ba|yimir|idde, ba|jjudde are subject + perfect)
        pe = S.fused_end | {r[0] for r in S.perfect_rules} | {f for f in S.forms.get("v.final", {}) if len(f) > 1}
        return all(k == "v.object" for _f, k in us) and len(us) == 1 and st[-1:] == "e" and st not in S.perfect_irr \
            and not any(st.endswith(x) for x in pe) and us[0][0] not in S.forms.get("v.subject", {})

    def key_gate(w, prs):
        """`cut_without_links`: 2 = verbs lead the word's content links outright (Swahili hali, kasi are nouns), or the word has
        no content link at all and no parse offers a root seen elsewhere (ha|pa|tak|iw|i is no ha|pa|ta|ki|w|i); 1 = a tie
        (taken only for subject + root + relative: i|li|yo); 0 = another class leads"""
        cc = {k: n_ for k, n_ in W[w]["pos"].items() if k in CONTENT_POS}
        if cc:
            other = max((n_ for k, n_ in cc.items() if k != "verb"), default=0)
            return 2 if cc.get("verb", 0) > other else 1 if cc.get("verb", 0) == other else 0
        return 2 * (not any(set(r) & VOW and r not in S.nolinks and m.root.get(r, 0) >= 3 for r in (m.cut_stem(st)[0] for _us, st in prs)))

    def on_row(us, st, sure):
        """a parse onto a roots row that may be believed. A content word by its links: any such parse. A word with few content
        links (the copula and its like, but also function words: Ganda bwe, awo; Swahili chini, ule gave b|w|e, a|wo, ch|in|i,
        u|l|e when this was not asked) needs the shape to speak: a root without a final or a row + enclitic after a prefix, or
        two prefixes or more before any row (wa|li|ku|w|a)."""
        row = st in S.roots or st in spec_stems or m.cut_stem(st)[0] in S.roots
        if row and not rel_ok(us):
            return False
        if not row or sure:
            return row
        return (len(us) >= 1 and (st in S.nofinal or st in spec_stems)) or len(us) >= 2

    for w, ps in free.items():
        # also a word the noun table holds as one piece: its links decide (Ganda balaba, oyagala were prefixless "nouns")
        if not any(l.startswith("v.") for _t, l in ps) and w.isalpha() and len(w) >= 3 and w not in S.whole and w not in S.fwords:
            # a verb by its links: counted over the links of source CONTENT words only (owner 2026-12-01: function links carry
            # little trust; abali had 38 verb links of 127 because pronouns and determiners link to it too). Two tests: the verb
            # has the majority of the content links, and the word has content links at all (per occurrence: verbs ~.85, function
            # words ~.2; measured on swh_ulb and lug_bib). The template parse stays the gate after both.
            # NOT the default (2026-12-01, three runs kept in out/spec-v04-*): it brings in the copula forms (walikuwa, abaali,
            # tuli) but loses awe, ndiye, kufa, leka and cuts yale, lile, bava; agreement with the Swahili reference stays .939.
            e = W[w]
            if CONTENT_CLASS:
                cpos = {k: n_ for k, n_ in e["pos"].items() if k in CONTENT_POS}
                tot = sum(cpos.values()); vb = cpos.get("verb", 0)
                verbish = vb >= max(5, 0.5 * tot) and tot >= 0.15 * e["n"] and max(cpos, key=cpos.get) != "name"
                # a content word by its links (verbs: about .85 per occurrence); or the specification lists the function words
                # and this word is not among them (the list is then the witness the shape test stood in for)
                strong[w] = tot >= 0.5 * e["n"] or (bool(S.fwords) and os.environ.get("SPEC_GATE") != "shape")
            else:                                              # all links: 30% verb for a word left whole, half for a divided "noun"
                tot = sum(e["pos"].values()); vb = e["pos"].get("verb", 0)
                verbish = vb >= max(5, (0.3 if len(ps) == 1 else 0.5) * tot) and max(e["pos"], key=e["pos"].get) != "name"
                strong[w] = True
            # family rule (make-tanakh-research 2026-12-01): a word that parses completely on the verb template as subject + tense
            # (+ relative) + ku + a keeps_ku root + final is a verb, whatever the noun table made of it (wa|li|ku|w|a, not wa|likuwa)
            full_ku = [(us, st) for us, st in S.parses(w, m)
                       if us and us[-1][1] == "v.inf" and {"v.subject", "v.tam"} <= {k for _f, k in us}
                       and st[-1:] in final1 and st[:-1] in S.keeps] \
                if e["pos"].get("verb", 0) >= max(5, max((n_ for k, n_ in e["pos"].items() if k in CONTENT_POS), default=0)) else []
            # ... and verbs lead its content links: chakula ("food", ch|a|ku|l|a by shape) is a noun by them
            # an infinitive is a verbal noun: its content links may be nouns ("death" for ku|f|a, "fall" for oku|gw|a). With the
            # content-only class such a word is no verb by its links; the infinitive prefix alone before a roots row + final says it
            inf = [(us, st) for us, st in S.parses(w, m)
                   if len(us) == 1 and us[0][1] == "v.inf" and st[-1:] in final1 and st[:-1] in S.roots - S.nofinal] \
                if CONTENT_CLASS and not verbish and tot >= max(5, 0.15 * e["n"]) and max(cpos, key=cpos.get) in ("verb", "noun") else []
            # `cut_without_links` (v0.5.3): a complete template parse onto such a row is cut without the gates on the amount of
            # links (few, none, verbs under half). The gate "another class leads the content links" stays (Swahili mali, akili)
            key = []
            if S.nolinks and not verbish and not (full_ku or inf):
                prs_ = S.parses(w, m)
                lv = key_gate(w, prs_)                     # 1 = a tie: only subject + root + relative (Swahili i|li|yo), the shape speaks
                if lv:
                    # "to be" takes no object: ba|ku|b|e, o|li|m|b|a are kub, limb with their own links
                    key = [(us, st) for us, st in prs_ if us and rel_ok(us) and not any("v.object" in k for _f, k in us) and (
                        (st in S.nolinks and st in S.nofinal) or (st[-1:] in final1 and st[:-1] in S.nolinks - S.nofinal) or st in key_stems)
                           and (lv == 2 or st in key_rel)]
            if key:
                by_root.add(w); strong[w] = True; ku_only[w] = set(key); as_key.add(w)
            elif full_ku or inf:
                by_root.add(w); strong[w] = True; ku_only[w] = set(full_ku or inf)
                if inf and not full_ku:
                    as_inf.add(w)
            elif verbish:
                prs = S.parses(w, m)
                if S.roots and any(on_row(us, st, strong[w]) for us, st in prs):
                    by_root.add(w)
                elif (strong[w] if CONTENT_CLASS else vb >= 0.5 * tot) and any(us and m.root.get(m.cut_stem(st)[0], 0) >= 3 and set(m.cut_stem(st)[0]) & VOW for us, st in prs):
                    by_shape.add(w)                            # a verb by its links AND its shape: a template parse onto a root seen elsewhere
    verbs += sorted(by_root | by_shape)
    vroots = sorted((r for r in S.roots if set(r) & VOW and len(r) >= 2), key=len, reverse=True)
    learned_cut = m.cut_stem
    def cut_stem(st):
        for r in vroots:
            e = st[len(r):]
            if st.startswith(r) and e and (e in VOW or e in m.endings):
                return (r, e)
        return learned_cut(st)
    m.cut_stem = cut_stem
    kinds = sorted({t[0] for tpl in S.tpl.values() for t in tpl})
    # a learned "enclitic" that is a root + final ending of the specification is that ending (Ganda fu|dde is f + udde, no enclitic)
    m.post = {f for f in m.post if not any(f == x or x.endswith(f) for x in S.fused_end)} | {f for f in S.forms.get("v.post", {})}
    cnt, nk = collections.Counter(), collections.Counter()
    for w in verbs:                                            # start: the free run's labels where the specification allows the form
        for t, l in free[w]:
            l = "v.neg" if l == "v.pre" and not S.pre else l
            if l in kinds and (l not in S.closed or t in S.forms.get(l, {})):
                cnt[(l, t)] += 1; nk[l] += 1
    fill = {k: collections.Counter() for k in kinds}

    def kcount(us):
        c = collections.Counter()
        for _f, k in us:
            for x in k.split("+"):
                c[x] += 1
        return c

    def score(w, p, cur):
        us, st = p
        sc = 0.0
        for f, k in us:
            sc += math.log((cnt[(k, f)] + 0.5 * PCHAR ** len(f)) / (nk[k] + 0.5))
        kc = kcount(us)
        for k in kinds:
            sc += math.log((fill[k][kc[k]] + 1.0) / (sum(fill[k].values()) + 3.0))
        al = AL.get((w, us, st))
        if al:                                                 # judged as the stem it stands for
            sc += m.bonus
            cur = None if cur is None else (cur[0], (AL.get((w,) + tuple(cur)) or (cur[1],))[0])
            st = al[0]
        sc += m.lp_stem(st, 1 if cur is not None and cur[1] == st else 0)
        if st in spec_stems:                                   # a roots row, alone or before a named enclitic / relative (a|li|ye, te|wa|a|li|wo)
            sc += 2 * m.bonus
        a = m.anchor.get(w)
        if a is not None and len(w) - len(st) == a:
            sc += m.bonus
        fr = m.famroots.get(w)
        if fr and m.cut_stem(st)[0] in fr:
            sc += m.bonus
        return sc

    def backed(w, ps):
        fr = m.famroots.get(w, ())
        ok = lambda r: bool(set(r) & VOW) or r in fr or r in S.roots
        keep = [p for p in ps if ok(m.cut_stem((AL.get((w,) + p) or (p[1],))[0])[0]) or p[1] in S.roots]
        return keep or [max(ps, key=lambda p: len(p[1]))]

    best, dropped = {}, set()
    for it in range(iters + 1):
        P = {w: S.parses(w, m) for w in verbs}
        set_aliases(P)
        for w in by_root:
            P[w] = [p for p in P[w] if (p in ku_only[w] if w in ku_only else on_row(p[0], (AL.get((w,) + p) or (p[1],))[0], strong.get(w, True)))]
        for w in by_shape:
            P[w] = [p for p in P[w] if p[0] and (lambda r: set(r) & VOW and m.root.get(r, 0) >= 2)(m.cut_stem((AL.get((w,) + p) or (p[1],))[0])[0])]
        if key_free:
            # a word the free run read as a verb on a stem that ends in no final (kyal|i, twal|i), with a complete parse onto a
            # no-final function verb (ky|a|li, tw|a|li): that parse, under the same gate as in the class test
            for w in verbs:
                if w in ku_only or not P.get(w):
                    continue
                kp = [q for q in P[w] if q[0] and q[1] in key_free and rel_ok(q[0]) and not any("v.object" in k for _f, k in q[0])]
                if kp and len(kp) < len(P[w]) and all(q[1][-1:] not in final1 for q in P[w] if q not in kp) and key_gate(w, P[w]) == 2:
                    P[w] = kp; as_key.add(w)
        best = {w: max(backed(w, ps), key=lambda p, c=best.get(w): score(w, p, c)) for w, ps in P.items() if ps}
        for w in DEBUG:
            if w in P and log:
                print(f"debug {it} {w}: best {best.get(w)}; root of its stem {m.cut_stem(best[w][1]) if w in best else None}; " +
                      " ; ".join(f"{'|'.join(f for f, _k in us)}|{st} {round(score(w, (us, st), best.get(w)), 1)}" for us, st in P[w][:12]), file=log)
        cnt, nk = collections.Counter(), collections.Counter()
        fill = {k: collections.Counter() for k in kinds}
        frames, before = collections.defaultdict(set), collections.defaultdict(set)
        for w, (us, st) in best.items():
            for f, k in us:
                cnt[(k, f)] += 1; nk[k] += 1
            kc = kcount(us)
            for k in kinds:
                fill[k][kc[k]] += 1
            st = (AL.get((w, us, st)) or (st,))[0]             # the root model learns the stem a changed stem stands for
            if w not in as_key:                                # a word cut on the key alone is no evidence for a root (b|eer|a for beer|a)
                frames[st].add(tuple(f for f, _k in us))
            if us:
                before[us[-1]].add(st)
        m.stem = collections.Counter({st: len(fr) for st, fr in frames.items()})
        m.nstem = sum(m.stem.values())
        m.roots_from(frames)
        sound_pairs = learn_sound(P, best) if nasal1 and SOUND else {}
        if it == iters - 1:                                    # a family-rule form must be productive, as every learned prefix form
            for kind, fs in S.forms.items():
                for f, (wh, st) in list(fs.items()):
                    same_ = (lambda kk: kk == kind) if kind not in CONCORD_KINDS else (lambda kk: kk in CONCORD_KINDS)
                    if st == "family rule" and len({s_ for (ff, kk), sts in before.items() if ff == f and same_(kk) for s_ in sts}) < min_stems \
                            and sum(1 for w, (us, _s) in best.items() if any(ff == f and same_(kk) for ff, kk in us)) < min_stems:
                        del fs[f]; dropped.add((kind, f))
        if log:
            print(f"spec iter {it}: parsed {len(best)} of {len(verbs)}; stems {len(m.stem)}; sound changes {dict(sound)}", file=log)
    # The subject place (family rule, see subject_ok): a step after the learning that changes LABELS only. The learning above
    # reads a lone prefix as tense or object where the form is also one (Ganda a, ba, mu, tu: 12,500 of 32,600 divided verb
    # tokens of the NT); inside the learning the rule moved 2,000 cuts (2026-12-02), so the cuts stay as learned and each word
    # takes, among the readings with its own boundaries, one whose subject place is filled; the form counts are then taken
    # again from the new labels, three rounds.
    relabelled, learned_us = 0, {}
    if S.subject_must:
        same = {}
        for w, (us, st) in best.items():
            if not us or subject_ok((us, st)):
                continue
            fs = tuple(f for f, _k in us)
            alt = [q for q in S.parses(w, m) if q[1] == st and tuple(f for f, _k in q[0]) == fs and subject_ok(q) and rel_ok(q[0])]
            if alt:
                same[w] = alt
        for _round in range(3):
            def lab(us):
                kc = kcount(us)
                return sum(math.log((cnt[(k, f)] + 0.5 * PCHAR ** len(f)) / (nk[k] + 0.5)) for f, k in us) + \
                    sum(math.log((fill[k][kc[k]] + 1.0) / (sum(fill[k].values()) + 3.0)) for k in kinds)
            # the infinitive form alone (or with an object) before the stem is the infinitive, not a subject of its class
            # (Swahili ku|sem|a, ku|mw|ambi|a; ku|na and ku|li|kuw|a keep the subject: no final, or a tense)
            inf1 = lambda q: q[0][0][1] == "v.inf" and not any("v.tam" in k for _f, k in q[0]) and q[1] not in S.nofinal
            new = {w: max(alt, key=lambda q: (inf1(q), lab(q[0]), q)) for w, alt in same.items()}
            for w, q in new.items():
                learned_us.setdefault(w, best[w][0])
                a_ = AL.pop((w,) + best[w], None)              # the sound change's stem stays with the word
                if a_:
                    AL[(w,) + q] = a_
                best[w] = q
            cnt, nk = collections.Counter(), collections.Counter()
            fill = {k: collections.Counter() for k in kinds}
            for w, (us, st) in best.items():
                for f, k in us:
                    cnt[(k, f)] += 1; nk[k] += 1
                kc = kcount(us)
                for k in kinds:
                    fill[k][kc[k]] += 1
        relabelled = len(same)
    finals = S.forms.get("v.final", {})
    final1 = {f for f in finals if len(f) == 1} if "v.final" in S.closed else VOW
    finalN = sorted((f for f in finals if len(f) > 1), key=len, reverse=True)
    tails = sorted([(x, "v.rel") for x in S.forms.get("v.rel", {}) if S.rel_end] + [(x, "v.post") for x in S.forms.get("v.post", {})], key=lambda y: -len(y[0]))
    ext_names = sorted(S.forms.get("v.ext", {}), key=len, reverse=True)

    def chain_of(t):
        """t as a chain of two or more named extensions (iki = ik + i), or None"""
        def go(r, acc):
            if not r:
                return acc if len(acc) >= 2 else None
            for x in ext_names:
                if r.startswith(x):
                    got = go(r[len(x):], acc + [x])
                    if got:
                        return got
            return None
        return go(t, [])

    def known(st):
        r = m.cut_stem(st)[0]
        return st in S.roots or r in S.roots or m.stem.get(st, 0) >= 1 or (m.root.get(r, 0) >= 3 and bool(set(r) & VOW))

    def core_parts(w, st, off):
        """the stem without what stands after the final; an enclitic whose `where` fails here is not offered (am|i|ni)"""
        blocked = {x for x, (wh, _s) in S.forms.get("v.post", {}).items() if st.endswith(x) and not S.ok(wh, w, off + len(st) - len(x), x)}
        if not blocked:
            return _core_parts(w, st, off)
        keep = m.post
        m.post = set(keep) - blocked
        try:
            return _core_parts(w, st, off)
        finally:
            m.post = keep

    def perfect_of(st):
        """the perfect stem by the specification's `perfect` section: root | ending where the root is written whole in the stem
        (gamb|ye, w|adde), else one part root + final with the root it stands for in the table (sigadde: sigal)"""
        if st in S.perfect_irr:
            r = S.perfect_irr[st][0]
            if st.startswith(r) and len(st) > len(r):
                return [(r, "v.root"), (st[len(r):], "v.final")]
            perfect_roots[st] = {"stem": r, "rule": "irregular", "seen": True, "also": S.perfect_irr[st][1:]}
            return [(st, "v.root+v.final")]
        seen = lambda r: r in S.roots or (r + "a") in m.stem or (r + "e") in m.stem or m.root.get(r, 0) >= 2
        for end, after, cands in S.perfect_rules:
            base = st[:-len(end)]
            if not st.endswith(end) or len(base) < 2 or (after == "a consonant" and base[-1] in VOW):
                continue
            if (st[:-1] + "a") in m.stem or m.root.get(st[:-1], 0) >= 3:     # a plain root + e (the subjunctive), no perfect
                return None
            cs = [base + c for c in cands]
            ok = [c for c in cs if seen(c)]
            if not ok:                                         # no candidate seen: an object before an irregular stem (ku|w|adde)?
                for u in sorted(S.forms.get("v.object", {}), key=len, reverse=True):
                    if st.startswith(u) and st[len(u):] in S.perfect_irr:
                        return [(u, "v.object")] + perfect_of(st[len(u):])
                perfect_roots[st] = {"stem": "", "rule": f"-{end}: {' '.join(cs)} not seen elsewhere", "seen": False, "also": cs}
                return [(st, "v.root+v.final")]
            r = max(ok, key=lambda c: m.stem.get(c + "a", 0))
            if r == base:                                      # the root is written whole: cut it
                q = bsplit._stem_labels(((), base + "a"), m, [])
                if q and q[-1][1] == "v.final" and q[-1][0] == "a" and len(q) > 1:
                    return q[:-1] + [(end, "v.final")]
                return [(base, "v.root"), (end, "v.final")]
            perfect_roots[st] = {"stem": r, "rule": f"-{end}: {r[len(base):]}", "seen": True, "also": [c for c in ok if c != r]}
            return [(st, "v.root+v.final")]
        return None

    def _core_parts(w, st, off):
        if st in S.nofinal:                                    # a root that takes no final (the copulas li, na, ndi)
            return [(st, "v.root")]
        pf = perfect_of(st) if (S.perfect_rules or S.perfect_irr) else None
        if pf:
            o = []
            for t, l in pf:                                    # the root's own extensions, as everywhere
                if l == "v.ext" and ("v.ext", t) in S.banned and o:
                    o[-1] = (o[-1][0] + t, o[-1][1])
                elif l == "v.ext" and t not in S.forms.get("v.ext", {}) and chain_of(t):
                    o += [(x, "v.ext") for x in chain_of(t)]
                else:
                    o.append((t, l))
            return o
        for F in sorted(finals, key=len, reverse=True):        # a roots row + a named final: j|a (not the row ja), f|udde
            r0 = st[:-len(F)]
            if st.endswith(F) and r0 in S.roots and r0 not in S.nofinal and S.ok(finals[F][0], w, off + len(r0), F) \
                    and (len(F) > 1 or not set(r0) & VOW):
                return [(r0, "v.root"), (F, "v.final")]
        if st in S.roots:
            return [(st, "v.root")]
        if any(st.endswith(x) and len(st) > len(x) for x in S.fused_end) and (st[:-1] + "a") not in m.stem and m.root.get(st[:-1], 0) < 3:
            return [(st, "v.root+v.final")]                    # root + final in one (Ganda perfect koze, tudde), not where st minus e is a root
        ps = None
        for F in finalN:                                       # a final written with more than one letter (Ganda aa before an enclitic)
            if st.endswith(F) and len(st) > len(F) and S.ok(finals[F][0], w, off + len(st) - len(F), F):
                q = bsplit._stem_labels(((), st[:-len(F)] + F[0]), m, [])
                if q and q[-1][1] == "v.final":
                    ps = q[:-1] + [(F, "v.final")]
                    break
        if ps is None:
            ps = bsplit._stem_labels(((), st), m, [])
        if "v.final" in S.closed:                              # an ending vowel that is not a final belongs to the stem (sahau, jibu)
            k = next((i for i, (_t, l) in enumerate(ps) if l == "v.final"), None)
            if k is not None and ps[k][0] not in finals:
                ps = [("".join(t for t, _l in ps[:k + 1]), "v.stem")] + ps[k + 1:]
        o = []
        for t, l in ps:
            if l == "v.ext" and ("v.ext", t) in S.banned and o:
                o[-1] = (o[-1][0] + t, o[-1][1])
            elif l == "v.ext" and t not in S.forms.get("v.ext", {}) and chain_of(t):
                o += [(x, "v.ext") for x in chain_of(t)]
            elif l == "v.post" and t in S.forms.get("v.rel", {}) and S.rel_end:
                o.append((t, "v.rel"))
            else:
                o.append((t, l))
        return o

    def stem_parts(w, us, st):
        off = len(w) - len(st)
        def one_tail(st, end):
            if st in S.nofinal:
                return None
            for x, kind in tails:
                if not S.ok(S.forms[kind][x][0], w, end - len(x), x):      # the form's own `where` (ni only after e)
                    continue                              # a named relative or enclitic after the final (wa|end|a|o, wa|b|aa|wo)
                rest = st[:-len(x)]
                long = next((F for F in finalN if rest.endswith(F) and len(rest) > len(F)), None)     # b|aa before wo: judge b|a
                base = rest[:-len(long)] + long[0] if long else rest
                if st.endswith(x) and rest and (rest in S.roots or (rest[-1:] in final1 and rest[:-1] in S.roots - S.nofinal)
                                                or (len(base) >= 2 and verbs2.stem_ok(base) and known(base) and (
                        rest[-1] in final1 or long or any(rest.endswith(F) for F in S.fused_end)))) \
                        and (kind == "v.rel" or st[-1] not in final1 or m.stem.get(base, 0) >= 1 or rest in S.roots or m.cut_stem(base)[0] in S.roots):
                    r0 = m.cut_stem(base)[0]                   # a one-consonant root before the enclitic: root + final and no more
                    R = m.cut_stem(st)[0]
                    if not set(r0) & VOW and rest not in S.roots and len(base) != len(r0) + 1 and set(R) & VOW and m.root.get(R, 0) >= 3:
                        continue                               # (oku|faanan|a is no oku|f|aan|a|na)
                    return (x, kind), rest
            return None
        tl = []
        t1 = one_tail(st, len(w))
        if t1:
            tl, st = [t1[0]], t1[1]
        elif st not in S.nofinal:                              # two enclitics after the final (Ganda o|ly|a|nga|ko)
            for x, kind in tails:
                if kind == "v.post" and st.endswith(x) and len(st) > len(x) + 2 and S.ok(S.forms[kind][x][0], w, len(w) - len(x), x):
                    t2 = one_tail(st[:-len(x)], len(w) - len(x))
                    if t2 and t2[0][1] == "v.post" and not (set(m.cut_stem(st)[0]) & VOW and m.root.get(m.cut_stem(st)[0], 0) >= 3) and (t2[1] in S.roots or m.cut_stem(t2[1])[0] in S.roots):
                        tl, st = [t2[0], (x, kind)], t2[1]
                        break
        o = core_parts(w, st, off)
        # a named object at the start of the root, the rest being a root seen elsewhere: that is the object (ku|wa|fukuz|a);
        # before a keeps_ku root it is the infinitive (u|ta|kw|end|a)
        if o and o[0][1] == "v.root" and not (us and us[-1][1].split("+")[-1] in ("v.object", "v.inf")):
            root = o[0][0]
            for u, (wh, _s) in sorted(list(S.forms.get("v.object", {}).items()) + list(S.forms.get("v.inf", {}).items()), key=lambda y: -len(y[0])):
                rest = root[len(u):]
                if root.startswith(u) and len(u) >= PEEL_MIN and len(rest) >= 2 and S.ok(wh, root, 0, u) and root not in S.roots \
                        and (rest in S.keeps or (m.root.get(rest, 0) >= 5 and m.root.get(root, 0) <= m.root.get(rest, 0))):
                    kind = "v.inf" if rest in S.keeps and u in S.forms.get("v.inf", {}) else "v.object"
                    if kind == "v.object" and u not in S.forms.get("v.object", {}):
                        continue
                    o[0:1] = [(u, kind), (rest, "v.root")]
                    break
        return o + tl

    out = dict(free)
    fate = {}
    perfect_roots, sound_forms = {}, {}
    joined_named, fused_start = collections.Counter(), collections.Counter()
    tam_object, tam_unsettled, tam_joined, second_neg = collections.Counter(), collections.Counter(), collections.Counter(), {}
    for w in verbs:
        p = best.get(w)
        if p is None:
            out[w] = [(w, "whole")]; fate[w] = "whole"
            continue
        us, st = p
        al = AL.get((w, us, st))
        sp = None
        if al:                                                 # cut as the stem it stands for, written with its own first sound
            a, c, c2 = al
            q = stem_parts(w[:len(w) - len(st)] + a, learned_us.get(w, us), a)
            t0 = q[0][0] if q else ""
            if q and t0.startswith(c2) and (len(t0) > len(c2) or not c2):
                sp = [(c + t0[len(c2):], q[0][1])] + q[1:]
                sound_forms[w] = {"part": sp[0][0], "stands_for": t0, "kind": q[0][1], "after": us[-1][0], "written": c, "for": c2}
                if t0 in perfect_roots and sp[0][0] not in perfect_roots:
                    perfect_roots[sp[0][0]] = dict(perfect_roots[t0], stem=perfect_roots[t0]["stem"] or "", via=t0)
        o = list(us) + (sp or stem_parts(w, learned_us.get(w, us), st))    # the cut as learned: the new labels open no new object cut
        if S.subject_must and not us and len(o) > 1 and o[0][1] == "v.object" and o[1][1] in ("v.root", "v.stem", "v.root+v.final") \
                and o[0][0] in S.forms.get("v.subject", {}) and not subject_ok((((o[0][0], "v.object"),), "".join(t for t, _l in o[1:]))):
            o[0] = (o[0][0], "v.subject")                      # a lone prefix cut off the bare stem (ki|tiibw|a): the subject
        if AFTER:
            # a form named with the place it follows (Ganda: the negative ta after the subject) is that form, not its variant
            # before a vowel + the next part: ba|t|a|manyi (te + the tense a) is ba|ta|manyi. Done here, on the learned cut:
            # inside the learning the same choice moved 899 word types, most of them unrelated (2026-12-02)
            k = 1
            while k < len(o) - 1:
                (f1, k1), (f2, k2) = o[k], o[k + 1]
                e1, e = S.forms.get(k1, {}).get(f1), S.forms.get(k1, {}).get(f1 + f2)
                if e1 and e and e1[1] != "named" and e[1] == "named" and k2 in KINDS and k2 != k1 \
                        and any(x.startswith("after ") and where_ok(x, w, 0, f1 + f2, o[k - 1][1]) for x in e[0]):
                    o[k:k + 2] = [(f1 + f2, k1)]; joined_named[(k1, f1 + f2)] += W[w]["n"]
                k += 1
            # a fused rule at the word start that holds the subject (Ganda bee = subject ba + the reflexive ee) names the start of
            # a word that came out with no subject: be|ewuuny|a (relative + root) is bee|wuuny|a, as y|ee|wuuny|a in the other
            # persons. Only where the first part is a prefix and what is left of the root is a root of two letters or more
            if len(o) > 1 and o[0][1] in KINDS and o[1][1] in ("v.root", "v.stem") and not any("v.subject" in l or l == "v.inf" for _t, l in o):
                for (F, kinds_), wh in sorted(S.fused.items()):
                    rest = (o[0][0] + o[1][0])[len(F):]
                    if "word start" in wh and "v.subject" in kinds_ and len(o[0][0]) < len(F) and (o[0][0] + o[1][0]).startswith(F) \
                            and len(rest) >= 2 and rest[0] not in VOW:
                        o[:2] = [(F, "+".join(kinds_)), (rest, o[1][1])]; fused_start[F] += W[w]["n"]
                        break
        for k in range(len(o) - 1):                            # ku before a keeps_ku root is the infinitive, not a tense, unless it
            if o[k][1] == "v.tam" and o[k][0] in S.forms.get("v.inf", {}) and o[k + 1][1] == "v.root" and o[k + 1][0] in S.keeps \
                    and (k == 0 or o[k - 1][1] == "v.tam"):    # follows the negative or the subject alone (si|ku|j|a: the negative past)
                o[k] = (o[k][0], "v.inf")
        if ONE_NEG:
            negs = [k for k, (_t, l) in enumerate(o) if "v.neg" in l.split("+")]
            if len(negs) > 1 and any(l in ("v.root", "v.stem", "v.root+v.final") for _t, l in o[negs[1]:]):
                k = negs[1]                                    # the second one begins the stem (te|mu|sisimul|a)
                o = o[:k] + stem_parts(w, tuple(o[:k]), "".join(t for t, _l in o[k:]))
                second_neg[w] = W[w]["n"]
        if not S.tam_repeat:
            objf, tamf = S.forms.get("v.object", {}), S.forms.get("v.tam", {})
            k = 1
            while k < len(o) - 1:
                if o[k][1] != "v.tam":
                    k += 1
                    continue
                before, nxt = o[k - 1][1], o[k + 1][1]
                if before.split("+")[-1] == "v.tam":           # a second tense form
                    both = tamf.get(o[k - 1][0] + o[k][0]) if before == "v.tam" else None
                    here = both and both[1] == "named" and any(
                        x == "any" or (x.startswith("before ") and PLACE_WORDS.get(x[7:].strip()) == nxt.split("+")[0]) for x in both[0])
                    if here:                                   # the two are one named tense (ngeli; taka before a relative)
                        tam_joined[o[k - 1][0] + o[k][0]] += W[w]["n"]
                        o[k - 1:k + 1] = [(o[k - 1][0] + o[k][0], "v.tam")]
                        continue
                    if o[k][0] in objf:                        # the object where the form is one (a|ka|ku|jibu, a|ta|li|fany|a)
                        o[k] = (o[k][0], "v.object"); tam_object[(o[k - 1][0], o[k][0])] += W[w]["n"]
                    else:
                        tam_unsettled[(o[k - 1][0], o[k][0])] += W[w]["n"]
                elif before == "v.subject" and o[k][0] in objf and o[k][0] in S.forms.get("v.inf", {}) and w[-1] != "a" \
                        and not any("v.neg" in l for _t, l in o[:k]) and sum(l == "v.tam" for _t, l in o) == 1:
                    # ku right after an affirmative subject, no other tense, the word not in -a (a|ku|ach|e): the object
                    o[k] = (o[k][0], "v.object"); tam_object[("(subject)", o[k][0])] += W[w]["n"]
                k += 1
        out[w] = o
        fate[w] = "same" if [t for t, _l in o] == [t for t, _l in free[w]] else "recut"
    merged_aug = 0
    if "n.augment" in S.closed:                                # an augment the specification does not have is no augment
        for w, ps in out.items():
            if len(ps) > 1 and ps[0][1] == "n.augment" and ps[0][0] not in S.forms.get("n.augment", {}):
                out[w] = [(ps[0][0] + ps[1][0], ps[1][1])] + ps[2:]; merged_aug += W[w]["n"]
    for w in S.whole:
        if w in out:
            out[w] = [(w, "whole")]; fate[w] = "whole (specification)"
    for w, ps in S.fwords.items():
        if w in out:
            out[w] = list(ps); fate[w] = "function word (specification)"
    for w, ps in S.must.items():
        if w in out and "".join(t for t, _l in ps) == w:
            out[w] = ps; fate[w] = "cut (specification)"
    for w, ps in out.items():
        assert "".join(t for t, _l in ps) == w, (w, ps)
    # the refused forms: learned by the free run at a kind the specification closes, and not among its forms
    ref = collections.defaultdict(lambda: {"tokens": 0, "types": 0, "recut": 0, "whole": 0, "same": 0, "ex": []})
    for w in verbs:
        for t, l in free[w]:
            l2 = "v.neg" if l == "v.pre" and not S.pre else l
            if l2 in S.closed and t not in S.forms.get(l2, {}):
                if l2 == "v.final" and fate.get(w) == "same":
                    continue
                # placed by the specification as a fused form that holds this kind (wa = subject + tense): not refused
                if any(t_ == t and l2 in l_.split("+") and "+" in l_ for t_, l_ in out.get(w, [])):
                    continue
                r = ref[(l, t)]
                r["tokens"] += W[w]["n"]; r["types"] += 1; r[fate.get(w, "same").split(" ")[0] if fate.get(w, "same").split(" ")[0] in ("recut", "whole", "same") else "recut"] += W[w]["n"]
                if len(r["ex"]) < 3:
                    r["ex"].append("|".join(t_ for t_, _l in free[w]) + " -> " + "|".join(t_ for t_, _l in out[w]))
    N = sum(e["n"] for e in W.values())
    vt = sum(W[w]["n"] for w in verbs) or 1
    used = collections.defaultdict(lambda: [0, 0])
    for w, ps in out.items():
        for t, l in ps:
            if l != "whole" and len(ps) > 1:
                used[(l, t)][0] += W[w]["n"]; used[(l, t)][1] += 1
    report = {"tag": ed.tag, "specification": {"language": s.get("language") if isinstance(s, dict) else S.s.get("language"), "version": S.s.get("version"),
                                            "closed": sorted(S.closed)},
              "verb_types": len(verbs), "verb_tokens": round(vt / N, 3),
              "fate_tokens": {k: round(sum(W[w]["n"] for w in verbs if fate.get(w, "").startswith(k)) / vt, 3) for k in ("same", "recut", "whole")},
              "family_rule_forms_dropped": sorted(f"{k}:{f}" for k, f in dropped), "where_not_read": sorted(S.unread),
              "forms_by_kind": {k: len({t for (kk, t) in used if kk == k}) for k in sorted({kk for kk, _t in used}) if k.startswith("v.") and k not in ("v.root", "v.stem", "v.root+v.final")},
              "forms_by_kind_free": {k: len({t for w in verbs for t, l in free[w] if l == k}) for k in ("v.pre", "v.neg", "v.subject", "v.tam", "v.object", "v.ext", "v.final", "v.post")},
              "fused_root_final_tokens": sum(W[w]["n"] for w in verbs if any(l == "v.root+v.final" for _t, l in out[w])),
              "augment_tokens_merged": merged_aug,
              "cut_by_a_roots_row": {"types": sum(1 for w in by_root if len(out[w]) > 1), "tokens": sum(W[w]["n"] for w in by_root if len(out[w]) > 1)},
              "content_class": S.content_class,
              "function_words": {"listed": len(S.fwords), "in_the_text": sum(1 for w in S.fwords if w in out),
                                 "tokens": sum(W[w]["n"] for w in S.fwords if w in out),
                                 "cut_as_the_row_says": sum(1 for w, ps in S.fwords.items() if w in out and len(ps) > 1 and out[w] == list(ps)),
                                 "not_as_the_row_says": sorted(w for w, ps in S.fwords.items() if w in out and out[w] != list(ps)),
                                 "rows_in_conflict": S.fword_conflicts},
              "cut_by_the_ku_rule": {"types": sum(1 for w in ku_only if w not in as_inf | as_key and len(out[w]) > 1),
                                     "tokens": sum(W[w]["n"] for w in ku_only if w not in as_inf | as_key and len(out[w]) > 1)},
              "cut_without_links": {"rows": sorted(S.nolinks), "types": sum(1 for w in as_key if len(out[w]) > 1),
                                    "tokens": sum(W[w]["n"] for w in as_key if len(out[w]) > 1)},
              "perfect_stems": {"fused_types": sum(1 for w in verbs if any(l == "v.root+v.final" for _t, l in out[w])),
                                "fused_types_with_the_root_in_the_table": sum(1 for w in verbs if any(
                                    l == "v.root+v.final" and perfect_roots.get(t, {}).get("stem") for t, l in out[w])),
                                "cut_root_and_ending_types": sum(1 for w in verbs if any(
                                    l == "v.final" and any(t == e_ for e_, _a, cs_ in S.perfect_rules if "" in cs_) for t, l in out[w]))},
              "sound_changes_after_the_first_person_nasal": {
                  "rules": [{"after": n_, "written": c, "stands_for": c2 or "(no consonant)", "stems": k_[0],
                             "of_stems_written_so_and_not_seen_elsewhere": k_[1]} for (n_, c, c2), k_ in
                            sorted(sound_pairs.items(), key=lambda kv: (-kv[1][0], kv[0]))],
                  "types": len(sound_forms), "tokens": sum(W[w]["n"] for w in sound_forms)},
              "after_the_learning": {"named_form_joined": {f"{k} {f}": n for (k, f), n in sorted(joined_named.items())},
                                     "fused_rule_at_the_word_start": dict(sorted(fused_start.items())), "unit": "tokens"},
              "second_negative_read_as_the_stem_start": {"types": len(second_neg), "tokens": sum(second_neg.values())},
              "tense_place": {"repeat": S.tam_repeat, "unit": "tokens",
                              "two_forms_joined_as_one_named_tense": dict(tam_joined.most_common()),
                              "second_tense_relabelled_object": {f"{a}+{b}": n for (a, b), n in tam_object.most_common()},
                              "second_tense_not_an_object_form": {f"{a}+{b}": n for (a, b), n in tam_unsettled.most_common()}},
              "subject_place": {"rule": S.subject_must, "word_types_relabelled": relabelled,
                                "tokens_relabelled": sum(W[w]["n"] for w in (same if S.subject_must else ()))},
              "cut_as_an_infinitive_on_a_roots_row": {"types": sum(1 for w in as_inf if len(out[w]) > 1), "tokens": sum(W[w]["n"] for w in as_inf if len(out[w]) > 1),
                                                      "words": sorted((w for w in as_inf if len(out[w]) > 1), key=lambda w: -W[w]["n"])[:20]},
              "cut_by_links_and_shape": {"types": sum(1 for w in by_shape if len(out[w]) > 1), "tokens": sum(W[w]["n"] for w in by_shape if len(out[w]) > 1)},
              "refused_forms": len(ref), "refused_tokens": sum(r["tokens"] for r in ref.values())}
    return out, report, free, {"refused": ref, "used": used, "S": S, "m": m, "fate": fate, "verbs": verbs, "W": W, "best": best,
                               "as_key": as_key, "perfect_roots": perfect_roots, "sound_forms": sound_forms,
                               "predicts": predicts(out, W)}


def predicts(out, W):
    """per (kind, form): the source features its words carry more often than divided words do (lift >= 1.5 on each half of the
    word types, halves by a hash of the word), so a form's named value can be checked against the text"""
    half = lambda w: hashlib.md5(w.encode()).digest()[0] & 1
    div = {w: ps for w, ps in out.items() if len(ps) > 1}
    feats = {w: (verdict._feats(W[w]), sum(W[w]["pos"].values())) for w in div}
    base, nb = [collections.Counter(), collections.Counter()], [0, 0]
    for w in div:
        h = half(w); base[h].update(feats[w][0]); nb[h] += feats[w][1]
    F = collections.defaultdict(lambda: {"f": [collections.Counter(), collections.Counter()], "n": [0, 0]})
    for w, ps in div.items():
        for t, l in ps:
            r = F[(l, t)]; h = half(w)
            r["f"][h].update(feats[w][0]); r["n"][h] += feats[w][1]
    res = {}
    for k, r in F.items():
        pr = []
        if r["n"][0] >= 10 and r["n"][1] >= 10:
            for f, n in r["f"][0].items():
                if n >= 5 and base[0][f] and base[1][f]:
                    la = (n / r["n"][0]) / (base[0][f] / nb[0]); lb = (r["f"][1][f] / r["n"][1]) / (base[1][f] / nb[1])
                    if la >= 1.5 and lb >= 1.5:
                        pr.append((min(la, lb), f))
        res[k] = "; ".join(f"{f} x{v:.1f}" for v, f in sorted(pr, reverse=True)[:4])
    return res


def unsettled(out, free, x, keep=50, top=30):
    """the work list AFTER the specification: one item per form or pattern, each with the row that would settle it"""
    S, m, W, fate, verbs = x["S"], x["m"], x["W"], x["fate"], set(x["verbs"])
    CONTENT_CLASS = S.content_class
    I = collections.defaultdict(lambda: {"tokens": 0, "types": 0, "ex": []})
    def item(cls, key, w, settle, ex=None):
        r = I[(cls, key, settle)]
        r["tokens"] += W[w]["n"]; r["types"] += 1
        if len(r["ex"]) < 3:
            r["ex"].append(ex or "|".join(t for t, _l in out[w]))
    maj = lambda e: max(e["pos"], key=e["pos"].get) if e["pos"] else None
    row = lambda **kw: json.dumps(kw, ensure_ascii=False)
    for w, ps in out.items():
        e = W[w]
        if not w.isalpha() or len(w) < 3 or w in S.whole or w in S.fwords:
            continue
        if len(ps) == 1:
            if w in S.roots:
                continue
            if w in verbs and fate.get(w) == "whole":
                pre = (lambda l: "v.neg" if l == "v.pre" and not S.pre else l)
                blk = next(((l, t) for t, l in free[w] if pre(l) in S.closed and l != "v.final"
                            and t not in S.forms.get(pre(l), {})), None)
                if blk:
                    item("verb left whole: its form is not in the closed list", f"{blk[0]} {blk[1]}", w,
                         row(names={"kind": blk[0] if blk[0] != "v.pre" or S.pre else "?", "form": blk[1]}) + " or " + row(whole_words=["..."]), "|".join(t for t, _l in free[w]))
                else:
                    item("verb left whole: no parse in the template", w, w, row(must_cut={"word": w, "parts": "..."}) + " or " + row(whole_words=[w]), "|".join(t for t, _l in free[w]))
                continue
            # a verb by its links: the majority of the links of source content words, and content links on 15% or more of its
            # occurrences (as in apply): frequent function words with a few verb links are no candidates
            if CONTENT_CLASS:
                cpos = {k: n_ for k, n_ in e["pos"].items() if k in CONTENT_POS}
                ctot = sum(cpos.values())
                verbish = half = cpos.get("verb", 0) >= max(5, 0.5 * ctot) and ctot >= 0.15 * e["n"] and max(cpos, key=cpos.get) != "name"
            else:
                verbish = e["pos"].get("verb", 0) >= max(5, 0.3 * sum(e["pos"].values())) and maj(e) != "name"
                half = e["pos"].get("verb", 0) >= 0.5 * sum(e["pos"].values())
            pp = [p for p in S.parses(w, m) if m.root.get(m.cut_stem(p[1])[0], 0) >= 3] if verbish else []
            mono = [p for p in pp if not (set(m.cut_stem(p[1])[0]) & VOW) and p[0]] if half else []
            if mono:
                p = max(mono, key=lambda p: m.lp_stem(p[1]))
                r = m.cut_stem(p[1])[0]
                item("one-consonant root the text cannot back", r, w, row(roots={"root": r, "kind": "v.root"}), "|".join(f for f, _k in p[0]) + "|" + r + "|" + p[1][len(r):])
            elif maj(e) == "verb" and e["n"] >= 5 and any(m.root.get(m.cut_stem(p[1])[0], 0) >= 2 for p in S.parses(w, m)):
                # only a word with a verb's shape: some template parse onto a root seen in two frames (habari, nje are no verbs)
                item("verb by its links, no cut", w, w, row(must_cut={"word": w, "parts": "..."}) + " or " + row(whole_words=[w]), w)
            elif maj(e) == "noun" and e["n"] >= 20:
                item("noun by its links, no noun-cut row", w, w, row(must_cut={"word": w, "parts": "..."}) + " or " + row(whole_words=[w]), w)
            continue
        if ps[0][1].startswith("v.") or any(l in ("v.root", "v.stem") for _t, l in ps):
            for t, l in ps:
                if l in ("v.ext", "v.post") and t not in S.forms.get(l, {}):
                    item(f"learned {l} form without a name", f"{l} {t}", w, row(names={"kind": l, "form": t, "value": "?"}) + " or " + row(not_a_form={"kind": l, "form": t}))
                if l == "v.root+v.final" and not x.get("perfect_roots", {}).get(t, {}).get("stem"):   # no root for it in the table
                    end = max((x_ for x_ in S.fused_end | {r_[0] for r_ in S.perfect_rules} if t.endswith(x_)), key=len, default=t[-2:])
                    item("stem end read as root + final in one", f"-{end}", w, row(must_cut={"word": "...", "parts": "..."}) + " where it is a plain root + e")
                if l == "v.stem" and len(ps) > 1 and t[-1] in VOW and "v.final" in S.closed:
                    item("stem with no final part", f"-{t[-1]}", w, "nothing, if these are stems that take no final")
    by = collections.defaultdict(list)
    for (cls, key, settle), r in I.items():
        by[cls].append((r["tokens"], key, r["types"], r["ex"], settle))
    rows, summary = [], {}
    for cls, items in sorted(by.items()):
        items.sort(reverse=True)
        kept = [it for k, it in enumerate(items) if it[0] >= keep or k < top]
        tail = items[len(kept):]
        for tok, key, types, ex, settle in kept:
            rows.append([cls, key, tok, types, " ; ".join(ex), settle])
        if tail:
            rows.append([cls, f"(tail: {len(tail)} more items)", sum(t[0] for t in tail), sum(t[2] for t in tail), "", ""])
        summary[cls] = {"items": len(items), "items_50_tokens_or_more": sum(1 for it in items if it[0] >= keep), "tokens": sum(it[0] for it in items)}
    return rows, summary


ALL_WORDS = ", listed function words judged too"


def judged_words(S, W):
    """the words the verdict judges when the specification lists the function words: the content words by their links (verb,
    noun, adjective) that are NOT listed. Without the list the class by links is all there is, and function words whose links
    are mostly nouns or verbs (Swahili ya, ni, la; Ganda nti, buli: 48 and 60 listed words, 49,125 and 26,928 tokens) are judged
    as content words: whole, they count as verbs left whole; cut as concord + stem, as nouns with the core "a"."""
    if not S.fwords:
        return None
    maj = lambda e: max(e["pos"], key=e["pos"].get) if e["pos"] else None
    return [w for w in W if maj(W[w]) in verdict.CONTENT and w.isalpha() and w not in S.fwords]


def heldout(ed, s):
    """split learned on one half of the verses (free, and with the specification), judged on the other half's statistics"""
    res = []
    S = s if isinstance(s, Spec) else Spec(s)
    for a in (0, 1):
        WA, WB = data.words(ed, a), data.words(ed, 1 - a)
        out, _r, free, _x = apply(ed, s, W=WA)
        r = {}
        ws = judged_words(S, WB)
        for name, o in (("free", free), ("with specification", out)):
            for nm, w_ in ((name, ws),) + (((name + ALL_WORDS, None),) if ws is not None else ()):
                j = verdict.judge({w: [t for t, _l in ps] for w, ps in o.items()}, WB, w_)
                r[nm] = {"verdict": j["verdict"], "evidence": j["evidence"], "coherence_margin": j["margin"]["coherence"],
                         "closed_margin": j["margin"]["closed"], "verb_divided": j["measures"]["verb_divided"]}
        res.append(r)
    return res


SOMETIMES = ("sound_changes", "perfect_roots", "cut_by_noun_rows")      # files a run writes only when it has rows for them


def write(ed, out, report, extra, free=None):
    tag, d = ed.tag, ed.out / "spec"
    d.mkdir(parents=True, exist_ok=True)
    for x in SOMETIMES:                                        # an earlier run's file would be hashed into this delivery
        (d / f"{tag}.{x}.tsv").unlink(missing_ok=True)
    with gzip.open(d / f"{tag}.split.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"stats": report, "words": out}, f, ensure_ascii=False, sort_keys=True)
    if free is not None:                                       # the open state, always delivered beside the specified one (recourse)
        with gzip.GzipFile(d / f"{tag}.open.split.json.gz", "wb", mtime=0) as f:
            f.write(json.dumps({"words": free}, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    with open(d / f"{tag}.refused.tsv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["kind_in_free_run", "form", "tokens", "word_types", "tokens_recut", "tokens_left_whole", "tokens_same_cut", "examples (free -> with specification)"])
        for (k, t), r in sorted(extra["refused"].items(), key=lambda x: -x[1]["tokens"]):
            w.writerow([k, t, r["tokens"], r["types"], r["recut"], r["whole"], r["same"], " ; ".join(r["ex"])])
    S = extra["S"]
    with open(d / f"{tag}.forms.tsv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["kind", "form", "status", "where", "tokens", "word_types", "predicts"])
        seen = set()
        pred = extra["predicts"]
        for kind, fs in sorted(S.forms.items()):
            for form, (wh, st) in sorted(fs.items()):
                u = extra["used"].get((kind, form), [0, 0]); seen.add((kind, form))
                w.writerow([kind, form, st, " / ".join(sorted(wh)), u[0], u[1], pred.get((kind, form), "")])
        for (form, kinds), wh in S.fused.items():
            u = extra["used"].get(("+".join(kinds), form), [0, 0]); seen.add(("+".join(kinds), form))
            w.writerow(["+".join(kinds), form, "sound rule", " / ".join(sorted(wh)), u[0], u[1], pred.get(("+".join(kinds), form), "")])
        for (kind, form), u in sorted(extra["used"].items(), key=lambda x: (x[0][0], -x[1][0])):
            if (kind, form) not in seen and kind in ("v.ext", "v.post", "v.final", "v.neg", "v.subject", "v.tam", "v.object", "v.rel", "v.inf", "n.augment", "n.particle"):
                w.writerow([kind, form, "learned", "", u[0], u[1], pred.get((kind, form), "")])
    W = extra["W"]
    with open(d / f"{tag}.cut_without_links.tsv", "w", newline="", encoding="utf-8") as f:    # for the language layer: a noun here becomes a whole_words row
        w = csv.writer(f, delimiter="\t")
        w.writerow(["word", "tokens", "cut", "kinds", "content_links_led_by", "content_links_by_class", "content_links_per_occurrence"])
        for x in sorted(extra["as_key"], key=lambda x: -W[x]["n"]):
            c = {k: n for k, n in W[x]["pos"].items() if k in CONTENT_POS}
            if len(out[x]) > 1:
                w.writerow([x, W[x]["n"], "|".join(t for t, _l in out[x]), " ".join(l for _t, l in out[x]), max(c, key=c.get) if c else "(none)",
                            " ".join(f"{k}:{n}" for k, n in sorted(c.items(), key=lambda y: -y[1])), round(sum(c.values()) / W[x]["n"], 2)])
    pr = extra["perfect_roots"]
    if pr or S.perfect_rules:
        use = collections.defaultdict(lambda: [0, 0, ""])
        for x, ps in out.items():
            for t, l in ps:
                if l == "v.root+v.final":
                    u = use[t]; u[0] += W[x]["n"]; u[1] += 1; u[2] = u[2] or "|".join(t_ for t_, _l in ps)
        with open(d / f"{tag}.perfect_roots.tsv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["part", "stem_it_stands_for", "rule", "seen_elsewhere", "other_candidates", "tokens", "word_types", "example"])
            for t, u in sorted(use.items(), key=lambda y: -y[1][0]):
                r = pr.get(t, {"stem": "", "rule": "no rule (an ending of the sound rules)", "seen": "", "also": []})
                w.writerow([t, r["stem"], r["rule"], r["seen"], " ".join(r["also"]), u[0], u[1], u[2]])
    sf = extra.get("sound_forms") or {}
    if sf:        # a part written with a changed first sound, and the root or stem it stands for
        with open(d / f"{tag}.sound_changes.tsv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["word", "tokens", "cut", "part", "stands_for", "kind", "rule"])
            for x, r in sorted(sf.items(), key=lambda y: (-W[y[0]]["n"], y[0])):
                w.writerow([x, W[x]["n"], "|".join(t for t, _l in out[x]), r["part"], r["stands_for"], r["kind"],
                            f"after {r['after']}: {r['written']} = {r['for'] or '(no consonant)'}"])
    with open(d / f"{tag}.report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)


def main(ed, path, ref=None, held=False, log=sys.stderr):
    """apply a specification file to one edition and write the recut, its report and the unsettled list; `ref`: a reference split
    file (refs.load) to score against"""
    s = load(path)
    out, report, free, extra = apply(ed, s, log=log)
    W = extra["W"]
    from .bantu import noun_rows                             # reader round 5: the specification's n.class rows fill the learned table's gaps
    if noun_rows.rows_of(s):
        out, nr = noun_rows.apply(out, s, ed.tables / "classes.tsv", extra["verbs"], extra["S"].whole, extra["S"].fwords)
        nr["tokens"] = sum(W[c["word"]]["n"] for c in nr["cuts"] if c["word"] in W)
        extra["noun_rows"] = nr.pop("cuts"); report["cut_by_noun_rows"] = nr
    ws = judged_words(extra["S"], W)
    for name, o in (("free", free), ("with specification", out)):
      for nm, w_ in ((name, ws),) + (((name + ALL_WORDS, None),) if ws is not None else ()):
        j = verdict.judge({w: [t for t, _l in ps] for w, ps in o.items()}, W, w_)
        report[f"verdict {nm}"] = {"verdict": j["verdict"], "why": j["why"], "evidence": j["evidence"], "coherence_margin": j["margin"]["coherence"],
                                   "closed_margin": j["margin"]["closed"], "verb_divided": j["measures"]["verb_divided"],
                                   "noun_divided": j["measures"]["noun_divided"], "reuse_divided": j["measures"]["reuse_divided"]}
    if ref:
        from . import refs
        for name, o in (("free", free), ("with specification", out)):
            merged = lambda w, o=o: (lambda ps: verbs2.respell(w, bsplit._merge_ext(ps)) if ps else [w])(o.get(data.plain(w)))
            report[f"reference {name}"] = {"strict": refs.score(bsplit.splitter(o), ref), "extensions in root": refs.score(merged, ref),
                                           "syllable-boundary": refs.score(merged, ref, neutral=True)}
    rows, report["unsettled"] = unsettled(out, free, extra)
    report["unsettled_items_50_tokens_or_more"] = sum(v["items_50_tokens_or_more"] for v in report["unsettled"].values())
    if held:
        report["held_out"] = heldout(ed, s)
    tag, path, d = ed.tag, str(path), ed.out / "spec"
    write(ed, out, report, extra, free)
    if extra.get("noun_rows") is not None:                   # traceable per row: every noun the specification's rows cut
        with open(d / f"{tag}.cut_by_noun_rows.tsv", "w", newline="", encoding="utf-8") as f:
            keys = ["word", "augment", "prefix", "stem", "row_class", "where", "classes_of_the_form", "as", "evidence"]
            w_ = csv.writer(f, delimiter="\t"); w_.writerow(keys + ["tokens"])
            w_.writerows([[c[k] for k in keys] + [W[c["word"]]["n"] if c["word"] in W else 0] for c in extra["noun_rows"]])
    with open(d / f"{tag}.unsettled.tsv", "w", newline="", encoding="utf-8") as f:
        w_ = csv.writer(f, delimiter="\t"); w_.writerow(["class", "form_or_pattern", "tokens", "word_types", "examples", "settled_by"]); w_.writerows(rows)
    # one delivery id over both states: the words of the open and the specified cut, the specification file, this code
    sha = lambda b: hashlib.sha256(b).hexdigest()
    words_sha = lambda o: sha(json.dumps(o, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    parts_ = {"open_cut_words": words_sha(free), "specified_cut_words": words_sha(out), "specification": spec_sha(s),
              "code": sha(b"".join((HERE / f).read_bytes() for f in CODE))}
    delivery = {"id": f"{tag}@{sha(json.dumps(parts_, sort_keys=True).encode())[:12]}", "edition": tag, "date": datetime.date.today().isoformat(),
                "inputs": parts_, "files": {f.name: sha(f.read_bytes()) for f in sorted(d.glob(f"{tag}.*")) if not f.name.endswith(("delivery.json", "report.json", ".split.json.gz"))},
                "states": {"open": f"{tag}.open.split.json.gz (no specification: always delivered, the state to fall back on)",
                           "specified": f"{tag}.split.json.gz (with the specification)"},
                "note": "a closing that lowers the held-out verdict is not kept; every refused form is in refused.tsv"}
    with open(d / f"{tag}.delivery.json", "w", encoding="utf-8") as f:
        json.dump(delivery, f, ensure_ascii=False, indent=1)
    report["delivery_id"] = delivery["id"]
    with open(d / f"{tag}.report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    return report
