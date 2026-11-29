"""Hebrew (original) side — spine.db word tokens enriched with hbo.db per-occurrence data.

- shoresh/spine/spine.db `spine_words` is the alignment backbone: one row per UHB token,
  keyed (book, chapter, verse, idx), with surface / strong (bare int) / lemma / morph /
  is_content.
- resources/occurrences/hbo.db `occurrence` carries the per-occurrence BHSA layer:
  lex, stem (binyan), sp, English gloss, disambiguated sense + confidence.

The two tokenize differently (spine fuses prefixes: וַ⁠תֹּ֤אמֶר = conj+verb in ONE spine
token; BHSA splits them), so the join is STRONG-IN-ORDER within the verse — the nth spine
token bearing Strong's S matches the nth hbo row with Strong's S — not positional. This is
the pragmatic id-bridge from advanced-docs/aligner-plan.md §Design gotchas.
"""
from __future__ import annotations

import collections
import os
import sqlite3
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from lexeme_aligner.config import HBO_DB, SPINE_DB
from lexeme_aligner.refs import BOOK_NUMBERS, encode  # vendored — no cross-package import


SYNTAX_SOURCES = ("bhsa", "macula")


def syntax_source(explicit: str | None = None) -> str:
    """Which syntax features the pipeline may read: `macula` (the default since the 2026-10-04 switch, see
    internal-docs/macula-only-migration-plan.md) or `bhsa` (needs a spine that still has the BHSA columns — only the private baseline
    pipeline/lexeme-spine-bhsa-baseline.db — and exists for A/B measurements). `macula` makes HebrewSource IGNORE the
    BHSA-derived spine columns (phrase_id, function, rela, sense, sense_conf, sense_source) and the hbo.db
    sidecar even when the spine still carries them, so a MACULA arm can be measured on the current spine
    and behaves exactly like the stripped spine bcv-query delivers. Set with ALIGNER_SYNTAX_SOURCE."""
    v = (explicit or os.environ.get("ALIGNER_SYNTAX_SOURCE") or "macula").strip().lower()
    if v not in SYNTAX_SOURCES:
        raise ValueError(f"ALIGNER_SYNTAX_SOURCE must be one of {SYNTAX_SOURCES}, got {v!r}")
    return v


def spine_corpus(spine_db: Path = SPINE_DB) -> str:
    """Stable identifier for the ORIGINAL-LANGUAGE text this spine represents — the `source_corpus`
    provenance value carried on every published alignment row.

    Needed because alignments against different source editions are otherwise indistinguishable in the
    output: a Byzantine-anchored row and a Nestle1904-anchored row for the same language both carry
    `lexeme=grc:2316`, and `base_text` names the TARGET edition, not the source. Mirrors the column
    `senses_attested` already publishes under the same name (see its `hebrew_corpus`).

    Prefers spine_meta's explicit `edition` (the new NT spines set it: `grc-rp2018`, `grc-tr`), else
    derives from the MACULA source_greek/source_hebrew strings."""
    import re
    try:
        con = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
        meta = dict(con.execute("SELECT key, value FROM spine_meta").fetchall())
        con.close()
    except sqlite3.Error:
        return "unknown"
    edition = (meta.get("edition") or "").strip()
    if edition:
        return edition.split()[0]                     # 'grc-tr (third, independent…)' -> 'grc-tr'
    heb = re.search(r"\b(WLC|BHSA|BHS)\b", meta.get("source_hebrew", "") or "")
    grk = re.search(r"\b(Nestle1904|NA\d+|SBLGNT|Tischendorf)\b", meta.get("source_greek", "") or "")
    parts = [m.group(1).lower() for m in (heb, grk) if m]
    return "macula-" + "+".join(parts) if parts else "unknown"


def _derive_lexeme(padded_strong: str | None, lemma: str | None) -> str | None:
    """Stand-in lexeme until the lexeme-anchored spine lands: `<padded strong>|<lemma>`, which splits
    the homonyms a bare Strong's conflates (finer than strong, rolls up to it). Replaced verbatim by
    the spine's own `lexeme` column (MACULA lang+augmented-Strong's) when present."""
    if padded_strong and lemma:
        return f"{padded_strong}|{lemma}"
    return padded_strong or lemma


@dataclass
class HebToken:
    idx: int
    surface: str
    strong: str | None          # padded, e.g. H0559 (None: suffix pronouns etc.) — the ROLLUP
    lexeme: str | None          # the lexical ANCHOR: spine `lexeme` col if present, else strong|lemma
    lemma: str | None
    morph: str | None
    is_content: bool
    # from hbo.db (best-effort join):
    lex: str | None = None
    stem: str | None = None
    sp: str | None = None
    gloss_en: str | None = None
    sense: str | None = None
    sense_conf: float | None = None
    # True for Psalm-superscription vocabulary (מִזְמוֹר לְדָוִד, "for the choirmaster", tune/instrument
    # names, ...) — real spine `is_superscription` col if present, else a conservative same-verse
    # leading-run heuristic (see _tag_psalm_superscriptions). Also forces is_content=False: most target
    # editions print the superscription as an unnumbered heading, not verse text, so forcing alignment
    # against it produces wrong pairs — not just for the superscription tokens themselves, but by
    # consuming target positions that belong to the REAL verse-1 content. See internal-docs/
    # bcv-query-wishlist.md #8.
    is_superscription: bool = False
    # BHSA phrase-level syntax (2026-07-25 spine; Hebrew/OT only — no Greek layer, all None for NT):
    # phrase_id groups the tokens of one multi-word syntactic unit (construct chains like "Spirit of
    # God", coordinations, ...) under one shared id; function = the phrase's syntactic role
    # (Subj/Pred/Objc/Time/Loca/Adju/Cmpl/...), 100% phrase coverage; rela = the token's fine relation
    # WITHIN the phrase (NA=head, rec=construct-governed dependent, par=coordination).
    phrase_id: str | None = None
    function: str | None = None
    rela: str | None = None
    # Morphological agreement features (same spine build as phrase syntax; sparsely populated —
    # verbs/nouns/adjectives carry number+gender, particles/conjunctions don't). Track A/Step 4: the
    # SAME Strong's can render as different target surfaces depending on number/gender (a plural vs
    # singular occurrence of one root within a verse) — strong_surfaces' top-k back-off previously had
    # no way to prefer the surface matching THIS occurrence's own features over another occurrence's.
    number: str | None = None
    gender: str | None = None
    # Hebrew construct/absolute STATE (same spine build; OT-only, empty for Greek/NT). Deterministic and
    # 100% filled where present — unlike the compositional gloss's own "of." marker, which MACULA does NOT
    # apply consistently to every construct-chain rectum (confirmed: the identical word in the identical
    # grammatical role glosses as "of.the.covenant" in one verse and plain "the.covenant" in another — a
    # real regression found and fixed in an LLM-alignment prompt this session, see llm_prompt.py's rule 6
    # changelog). `state == "construct"` marks the governed HEAD of a two-word construct phrase (needs a
    # supplied English "the"/possessive per that language's own conventions); the following word (often
    # "absolute" or "determined") is the governing rectum (needs a supplied "of").
    state: str | None = None
    # Greek grammatical CASE (same spine build; NT-only, empty for Hebrew/OT). Directly analogous to
    # `state` above but for Greek: genitive/dative/ablative marking is carried by the word's own case
    # ending, no separate source word, and (unlike the gloss's `of.`/`from.` marker) does not depend on
    # how the gloss happened to be worded.
    case_: str | None = None
    # Greek verb TENSE/VOICE/MOOD (same spine build; NT-only). A hard backup for the gloss's own
    # `will.`/`[is].`/etc. compositional markers (rule 6) — this is structured morphology, not a
    # translator's own wording choice.
    tense: str | None = None
    voice: str | None = None
    mood: str | None = None
    # PERSON (same spine build; both testaments, verbs only). A hard backup for the gloss's own
    # `he.`/`they.`/etc. subject-pronoun markers — combines with the ALREADY-present `number` above for a
    # pro-drop signal (e.g. person=third + number=singular = "the verb's own inflection carries a 3rd
    # person singular subject with no separate source pronoun").
    person: str | None = None
    # Comparative/superlative DEGREE (same spine build; adjectives, sparsely populated — 313/200 rows
    # spine-wide). Small but clean: a target language needing a separate comparative/superlative word
    # (English "more"/"most") has a hard signal instead of inferring it from the gloss.
    degree: str | None = None
    # `construct_group` groups every token of ONE construct chain (2 or more members — Hebrew grammar's
    # own chain can run longer than 2 words, e.g. "ark of the covenant of Jehovah") under a shared id —
    # a SECOND, independent construct signal alongside `state`/`phrase_id`/`rela` (bcv-query's own
    # confirmation, see internal-docs/bcv-query-wishlist.md). Lets the packet show which OTHER listed `h`
    # ids are a token's construct partners directly, instead of the model inferring adjacency from verse
    # position — the fix for a SCATTERED (non-adjacent) construct chain, which `state` alone can't signal.
    construct_group: str | None = None
    # `construct_role` (MACULA-only spine, 2026-10-03): the token's role inside its construct chain from the
    # lowfat NPofNP groups — "regens" (head), "rectum", or "regens+rectum" (a middle link, "custody of / house
    # of / captain of / the guards"). Hebrew rows only. The MACULA replacement for BHSA `rela == "rec"`: covers
    # 84% of those tokens (precision .72; the extras are possessive-suffix tokens and articles inside the
    # rectum phrase — filter on part of speech for nouns only).
    construct_role: str | None = None
    # The spine `key` of EVERY row this token covers (OT: 12 digits = BB CCC VVV WWW P, e.g. '080010010021'; Clear-Bible's OT
    # source ids are 'o' + this key). More than one when adjacent same-lexeme rows were merged into one token (see below).
    # Lets a gold alignment keyed by Clear's source id land on the exact token with no Strong's-count guesswork.
    keys: list = field(default_factory=list)
    # `head_idx` is this token's syntactic head's own spine `idx` (Hebrew/OT only, from MACULA's lowfat
    # treebank — no Greek lowfat distribution exists to build one from); `phrase_role` is the token's
    # phrase-level role (v/s/o/o2/p/pp/adv/...). Both bcv-query deliveries, not yet consumed anywhere in
    # this pipeline before this field (see the wishlist doc's "not yet consumed" section) — a candidate for
    # grounding rule 3/4's span/discontinuity decisions in real syntax rather than word-order guessing.
    head_idx: int | None = None
    phrase_role: str | None = None
    # `role` (roadmap D2, 2026-09-25) — Greek's OWN clause-level role (v/adv/o/s/vc/io/p/aux/o2), NT-only
    # (verified: populated for exactly the 27 NT books, zero OT rows; never co-occurs with `phrase_role`,
    # which is Hebrew/OT-only). NOT the same column as `phrase_role` despite the similar name and value
    # vocabulary — a real naming trap this session caught before building on the wrong field. Lets D2
    # find a finite verb (`role=="v"`, `person` populated) and its clause's subject/object (`role=="s"`/
    # `"o"`) directly, the way `phrase_role`+`function` do for Hebrew via BHSA phrases.
    role: str | None = None
    # filled by the aligner:
    matches: list = field(default_factory=list)


# Conservative, position-gated heuristic used ONLY when the spine lacks a real `is_superscription`
# column (see HebrewSource.__init__). Superscription vocabulary overlaps with ordinary words used
# elsewhere in the text (שִׁיר "song", תְּפִלָּה "prayer" are common outside titles too) — safe ONLY
# because we require a CONSECUTIVE match run starting at the chapter's very first content token, never
# a bare vocabulary lookup anywhere in the text.
_PSALM_SUPERSCRIPTION_LEMMAS = {
    unicodedata.normalize("NFC", w) for w in (
        "מִזְמוֹר", "שִׁיר", "מִכְתָּם", "מַשְׂכִּיל", "תְּפִלָּה", "תְּהִלָּה", "שִׁגָּיוֹן",
        "לַמְנַצֵּחַ", "מְנַצֵּחַ", "נְגִינָה", "נְגִינוֹת", "עֲלָמוֹת", "שְׁמִינִית", "גִּתִּית",
        "מָחֲלַת", "שׁוֹשַׁנִּים", "שׁוּשַׁן", "עֵדוּת", "יוֹנַת", "אֵלֶם", "רְחֹקִים",
        "אַיֶּלֶת", "הַשַּׁחַר", "תַּשְׁחֵת", "נְחִילוֹת", "דָּוִד", "אָסָף", "קֹרַח",
        "יְדוּתוּן", "שְׁלֹמֹה", "מֹשֶׁה", "הֵימָן", "אֵיתָן",
    )
}


def _tag_psalm_superscriptions(toks: list["HebToken"]) -> None:
    """Mark the LEADING RUN of content tokens whose lemma is superscription vocabulary — stops at the
    first content token that doesn't match (e.g. PSA 23:1's מִזְמוֹר/דָוִד get tagged, יְהוָה doesn't
    and ends the run). Mutates in place; call only on a psalm chapter's first verse."""
    for tok in toks:
        if not tok.is_content:
            continue
        if unicodedata.normalize("NFC", tok.lemma or "") not in _PSALM_SUPERSCRIPTION_LEMMAS:
            break
        tok.is_superscription = True
        tok.is_content = False


class HebrewSource:
    def __init__(self, spine_db: Path = SPINE_DB, hbo_db: Path = HBO_DB, syntax: str | None = None):
        self.syntax_source = syntax_source(syntax)
        self.spine = sqlite3.connect(f"file:{spine_db}?mode=ro", uri=True)
        # Forward-compat with the lexeme-anchored spine (advanced-docs/data-contracts.md): use the spine's own
        # `lexeme` column when it lands; until then derive a lexeme from (strong, lemma) so the rest of
        # the pipeline is already lexeme-anchored.
        _spine_cols = {r[1] for r in self.spine.execute("PRAGMA table_info(spine_words)")}

        def _populated(col: str) -> bool:
            """Column EXISTS and actually carries data. Presence alone is not enough: the alternate NT
            spines (rp2018/tr, 2026-08-31) ship the full column set for schema compatibility but leave
            gloss/stem/person/number/gender/case_/tense entirely NULL, so a bare `col in _spine_cols`
            reported has_gloss/has_morph_features TRUE for them and the downstream consumers (gapfill's
            number/gender agreement prior) then ran against empty values. They degrade safely — every
            use is guarded by `if h.number` — but the flag was reporting a capability the spine does not
            have. One LIMIT-1 probe per column, once per HebrewSource."""
            if col not in _spine_cols:
                return False
            row = self.spine.execute(
                f"SELECT 1 FROM spine_words WHERE {col} IS NOT NULL AND {col} != '' LIMIT 1").fetchone()
            return row is not None

        self.has_lexeme = _populated("lexeme")
        # Enriched lexeme-spine carries gloss/stem/sense inline (bridge-joined upstream); read each
        # independently — NOT one bundled flag. A 2026-07-24 spine update dropped `sense`/`sense_conf`/
        # `sense_source` while KEEPING `gloss`/`stem` (verified: both still carry real data) — a single
        # `has_sense` gate on all four would have silently blanked gloss/stem too, though only sense was
        # actually gone. `has_sense` still separately gates whether to skip the hbo.db sense sidecar join
        # (that join is specifically a sense fallback, not a gloss/stem one).
        self.has_gloss = _populated("gloss")
        self.has_stem = _populated("stem")
        self.has_sense = _populated("sense")
        # Same forward-compat pattern for Psalm superscription tagging (see HebToken.is_superscription):
        # use the spine's own column the moment it lands, heuristic only until then.
        self.has_superscription_col = "is_superscription" in _spine_cols  # 0/1 flag — presence is the signal
        # BHSA phrase syntax (phrase_id/function/rela land together — one flag): see HebToken.
        self.has_phrase = _populated("phrase_id")
        if self.syntax_source == "macula":
            # MACULA arm: the BHSA-derived columns do not exist as far as the pipeline is concerned.
            self.has_phrase = False
            self.has_sense = False
        elif not self.has_phrase:
            # a spine without the BHSA columns (the stripped MACULA-only variant) run in bhsa mode: every
            # consumer guards on the field being None, so nothing crashes, but features go quiet. Say so.
            print("[hebrew_source] WARNING: spine has no BHSA phrase columns (phrase_id/function/rela) and "
                  "ALIGNER_SYNTAX_SOURCE=bhsa: gap-fill phrase tier, relation_trigger's rela path, the "
                  "fertility rectum gate and constituent-order profiles are OFF. Set ALIGNER_SYNTAX_SOURCE="
                  "macula to make this deliberate.", file=sys.stderr)
        # Morphological agreement features (number/gender land together — same build as phrase syntax).
        self.has_morph_features = _populated("number")
        # Hebrew construct/absolute state (same build; OT-only, see HebToken.state).
        self.has_state = _populated("state")
        # Greek case (NT-only, see HebToken.case_).
        self.has_case = _populated("case_")
        # Greek verb TAM (tense/voice/mood land together — same build; NT-only, see HebToken).
        self.has_tam = _populated("tense")
        # PERSON (both testaments, verbs only — see HebToken.person).
        self.has_person = _populated("person")
        # Comparative/superlative degree (adjectives, sparsely populated — see HebToken.degree).
        self.has_degree = _populated("degree")
        # construct_group/head_idx/phrase_role land independently (three separate bcv-query deliveries,
        # not one build) — probe each on its own, same reasoning as has_gloss/has_stem/has_sense above.
        self.has_construct_group = _populated("construct_group")
        self.has_construct_role = _populated("construct_role")
        self.has_head_idx = _populated("head_idx")
        self.has_phrase_role = _populated("phrase_role")
        self.has_role = _populated("role")            # Greek clause role (see HebToken.role) — NT-only
        # hbo.db is the optional per-occurrence sense sidecar (sense-mining only).
        # Statistical methods (eflomal/IBM-1) need only spine + target USJ, so a
        # missing hbo.db must not be fatal — connect only when the file is present.
        self.hbo = (sqlite3.connect(f"file:{hbo_db}?mode=ro", uri=True)
                    if Path(hbo_db).exists() and self.syntax_source != "macula" else None)  # hbo.db = BHSA layer

        # `spine_assimilated_articles` — a COMPANION TABLE (book, chapter, verse, after_idx, lemma,
        # gloss, strong), not a spine_words column: a Hebrew preposition can phonologically SWALLOW the
        # definite article (a vowel-pointing change, no separate consonant), so the article never gets
        # its own spine row — `after_idx` names the preposition token it hid inside; the definite noun
        # is `after_idx + 1`. Kept out of `spine_words` deliberately (splicing it in would shift `idx`
        # for every later token in an affected verse, and idx is a published, pinned join key). Loaded
        # once, whole table (6,435 rows spine-wide — trivial), keyed by (book, chapter, verse) since a
        # verse only ever has a handful of these. Table may not exist on an older/alternate spine build
        # (e.g. rp2018) — probed via sqlite_master, not assumed.
        tables = {r[0] for r in self.spine.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.has_assimilated_articles = "spine_assimilated_articles" in tables
        self._assimilated_after: dict[tuple[str, int, int], set[int]] = collections.defaultdict(set)
        if self.has_assimilated_articles:
            for book, ch, v, after_idx in self.spine.execute(
                    "SELECT book, chapter, verse, after_idx FROM spine_assimilated_articles"):
                self._assimilated_after[(book, ch, v)].add(after_idx)

    def assimilated_after_idx(self, book: str, chapter: int, verse: int) -> set[int]:
        """`{after_idx}` for this verse — the definite noun immediately follows each one (idx+1). Empty
        set (not an error) when `has_assimilated_articles` is False or this verse has none."""
        return self._assimilated_after.get((book, chapter, verse), set())

    def chapters(self, book: str) -> list[int]:
        return [r[0] for r in self.spine.execute(
            "SELECT DISTINCT chapter FROM spine_words WHERE book=? ORDER BY chapter", (book,))]

    def verses(self, book: str, chapter: int) -> list[int]:
        # verse 0 = psalm superscription (title); skip — not a content-alignment target,
        # and the encode()/versification handling treats titles separately (V1-gated).
        return [r[0] for r in self.spine.execute(
            "SELECT DISTINCT verse FROM spine_words WHERE book=? AND chapter=? AND verse>=1 "
            "ORDER BY verse", (book, chapter))]

    def verse_tokens(self, book: str, chapter: int, verse: int) -> list[HebToken]:
        toks: list[HebToken] = []
        pfx = "G" if BOOK_NUMBERS.get(book, 0) >= 40 else "H"   # NT=Greek(G), OT=Hebrew(H) strongs
        cur = self.spine.execute(
            "SELECT * FROM spine_words WHERE book=? AND chapter=? AND verse=? ORDER BY idx",
            (book, chapter, verse))
        names = [d[0] for d in cur.description]
        for raw in cur:
            r = dict(zip(names, raw))
            strong = r.get("strong")
            lx = r.get("lexeme") or ""                                # a Hebrew NT spine (hebrew_nt_source.py): hbo lexemes in NT books
            p_ = "H" if lx.startswith("hbo:") else "G" if lx.startswith("grc:") else pfx
            padded = f"{p_}{int(strong):04d}" if strong else None
            lexeme = r.get("lexeme") if self.has_lexeme else _derive_lexeme(padded, r.get("lemma"))
            # Fused multi-token names (בֵּית לֶחֶם = 2 spine tokens, ONE Strong's, one BHSA
            # lexeme): merge consecutive same-strong tokens into one alignment unit — else
            # they inflate the denominator and double-consume target tokens. (Merge on the ROLLUP;
            # a fused name is one Strong's across differing lemmas — but the SAME lexeme; verified
            # against Bethlehem, 1CH 2:51, both rows carry lexeme hbo:1035 and differ only in surface/
            # lemma.) FIXED 2026-09-23: this used to check only `toks[-1].strong == padded`, which also
            # fires whenever two UNRELATED adjacent words happen to collide on a rolled-up bare Strong's
            # despite being different lexemes — measured whole-OT: 2,717 of 4,367 total merges were
            # exactly this, ~99.6% of them a pronoun-suffix morpheme (hbo:2050c, "-him/it") immediately
            # followed by an unrelated vav-conjunction (hbo:2050b, "and") both rolling up to bare H2050 —
            # found diagnosing why Joshua 2:4 (idx 10/11) looked full of errors in an external comparison
            # that tokenizes the same MACULA data without this merge. The lexeme check preserves the
            # intended case and blocks the false-positive one.
            # A parts spine (source_parts.py) puts a word's other parts (endings, prefixes; key "<word key>.<n>") between two
            # such rows; they do not block the merge, so the carrying parts merge exactly as the words do in the word spine.
            sub = "." in (r.get("key") or "")
            prev = len(toks) - 1
            while not sub and prev >= 0 and toks[prev].keys and "." in toks[prev].keys[0]:
                prev -= 1
            if padded and not sub and prev >= 0 and toks[prev].strong == padded and toks[prev].lexeme == lexeme:
                toks[prev].surface += " " + r.get("surface", "")
                if r.get("key"):
                    toks[prev].keys.append(r["key"])
                continue
            tok = HebToken(r.get("idx"), r.get("surface"), padded, lexeme,
                           r.get("lemma"), r.get("morph"), bool(r.get("is_content")))
            if r.get("key"):
                tok.keys.append(r["key"])
            if self.has_superscription_col:          # real spine flag — see HebToken.is_superscription
                tok.is_superscription = bool(r.get("is_superscription"))
                if tok.is_superscription:
                    tok.is_content = False
            if self.has_stem:                        # MACULA binyan (qal/piel/hiphil)
                tok.stem = r.get("stem") or None
            if self.has_gloss:                        # inline English gloss
                tok.gloss_en = r.get("gloss") or None
            if self.has_sense:                        # disambiguated sense — shoresh keys its senses
                tok.sense = r.get("sense") or None     # on (lexeme, stem, sense); anchor is the MACULA
                tok.sense_conf = r.get("sense_conf")   # lexeme (BHSA `lex` dropped; CC-BY-clean key)
            if self.has_phrase:                        # BHSA phrase syntax (OT-only; see HebToken)
                tok.phrase_id = r.get("phrase_id") or None
                tok.function = r.get("function") or None
                tok.rela = r.get("rela") or None
            if self.has_morph_features:                # number/gender agreement (OT-only; see HebToken)
                tok.number = r.get("number") or None
                tok.gender = r.get("gender") or None
            if self.has_state:                         # construct/absolute state (OT-only; see HebToken)
                tok.state = r.get("state") or None
            if self.has_case:                          # Greek case (NT-only; see HebToken.case_)
                tok.case_ = r.get("case_") or None
            if self.has_tam:                            # Greek tense/voice/mood (NT-only; see HebToken)
                tok.tense = r.get("tense") or None
                tok.voice = r.get("voice") or None
                tok.mood = r.get("mood") or None
            if self.has_person:                        # verb person (both testaments; see HebToken)
                tok.person = r.get("person") or None
            if self.has_degree:                        # comparative/superlative (see HebToken.degree)
                tok.degree = r.get("degree") or None
            if self.has_construct_group:               # construct-chain grouping (see HebToken)
                tok.construct_group = r.get("construct_group") or None
            if self.has_construct_role:                # construct-chain role (see HebToken.construct_role)
                tok.construct_role = r.get("construct_role") or None
            if self.has_head_idx:                      # syntactic head idx (OT-only; see HebToken)
                tok.head_idx = r.get("head_idx")
            if self.has_phrase_role:                   # phrase-level role (see HebToken.phrase_role)
                tok.phrase_role = r.get("phrase_role") or None
            if self.has_role:                          # Greek clause role (see HebToken.role) — NT-only
                tok.role = r.get("role") or None
            toks.append(tok)

        if not self.has_superscription_col and book == "PSA" and toks:
            # heuristic fallback (no real spine flag yet) — only applies to a chapter's first verse
            if verse == min(self.verses(book, chapter)):
                _tag_psalm_superscriptions(toks)

        # strong-in-order join to hbo.db — only when the spine lacks inline sense AND the sidecar exists
        if self.has_sense or self.hbo is None:
            return toks
        ref = encode(book, chapter, verse)
        hbo_rows = list(self.hbo.execute(
            "SELECT lex,stem,sp,strong,gloss,sense,sense_conf FROM occurrence "
            "WHERE ref=? ORDER BY node", (ref,)))
        used = [False] * len(hbo_rows)
        for t in toks:
            if not t.strong:
                continue
            for i, (lex, stem, sp, strong, gloss, sense, conf) in enumerate(hbo_rows):
                if used[i] or strong != t.strong:
                    continue
                used[i] = True
                t.lex, t.stem, t.sp = lex, stem or None, sp
                t.gloss_en = gloss or None
                t.sense, t.sense_conf = sense or None, conf
                break
        return toks
