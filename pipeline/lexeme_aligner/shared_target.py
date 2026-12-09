"""Low trust for a function word's link to a target word that a content word of the same verse also links (owner 2026-12-09).

Counted once on the published part-alignments of eng_BSB, spa_r09, arb_vdv against alignments made by people (w14_drop_v1,
pipeline/work/w14-function-parts/RESULT.md): such links were wrong in .53-.63 of cases, against .08-.24 for function links as a whole.
Too often right to drop (the registered bar was .80), so they are MARKED, never removed: the meta channel `low` lists them, written
like `parts` (`srcOrd:tok[.part][,tok[.part]]`). A function unit = a unit whose tokens are all function tokens (`content` 0).
Overlap is per target word; where both links name parts of that word (meta `parts`), only a shared part counts.
PER LANGUAGE (owner 2026-12-09: "on where it helps"; config/language_switches.json `shared_target_low`): described in full afterwards
(w14-function-parts/describe.py, prefixes judged through their word), the marked links are wrong .64-.81 where the target writes function words apart
(English, Spanish; Arabic New Testament) but .29 in Arabic's Hebrew Bible (base .22), where "and", "in", "to" are written onto the next word as in
Hebrew: the mark misleads there. So: English and Spanish whole Bible, Arabic New Testament only; off elsewhere. ALIGNER_SHARED_TARGET_LOW=0 turns it
off for a run, =1 turns it on for every language and book (trials). A layer made by a model or by people is left as it is (the caller skips it).
"""
from __future__ import annotations

import os

RULE = "shared-target-low/1 (a function unit's link to a target word or part a content unit of the verse also links)"
CHANNEL = "low"


def enabled(iso: str, book: str | None = None) -> bool:
    """On for `iso` (and `book`, when given: an "nt" setting covers New Testament books only)."""
    env = os.environ.get("ALIGNER_SHARED_TARGET_LOW", "")
    if env in ("0", "1"):
        return env == "1"
    from lexeme_aligner import language_switches
    v = language_switches.setting("shared_target_low", iso)
    if v == "nt" and book is not None:
        from lexeme_aligner.pa_fold import NT_BOOKS
        return book in NT_BOOKS
    return bool(v)


def _tokens(tp: str) -> list[int]:
    out = []
    for y in tp.split(","):
        a, _, b = y.partition("-")
        a = int(a.split(".")[0])
        out += list(range(a, int(b.split(".")[0]) + 1)) if b else [a]
    return out


def _claims(entry: str, parts: str) -> dict[int, dict[int, set[int] | None]]:
    """{srcOrd: {target token: set of parts, or None = the whole token}} of one verse."""
    out: dict[int, dict[int, set[int] | None]] = {}
    for item in entry.split():
        o, _, tp = item.partition(":")
        if not tp or tp == "_":
            continue
        out[int(o)] = {t: None for t in _tokens(tp)}
    for item in parts.split():
        o, _, tp = item.partition(":")
        if int(o) not in out:
            continue
        for x in tp.split(","):
            t, dot, p = x.partition(".")
            if not dot:
                continue                                   # a bare tok = the whole token
            cur = out[int(o)].get(int(t))
            out[int(o)][int(t)] = (cur or set()) | {int(p)}
    return out


def low_entry(entry: str, tokens: list, parts: str = "") -> str:
    """The `low` string of one verse: per function unit, its target items that a content unit also links.

    `entry`: the verse's links ("srcOrd:target ..."); `tokens`: the verse's index tokens ([key, lexeme, content, carrier srcOrd]);
    `parts`: the verse's meta `parts` string ("" when the edition links whole words)."""
    if not entry:
        return ""
    content: dict[int, bool] = {}
    for tk in tokens:
        o = tk[3]
        content[o] = content.get(o, False) or bool(tk[2])
    claims = _claims(entry, parts)
    held: dict[int, list[set[int] | None]] = {}
    for o, toks in claims.items():
        if content.get(o):
            for t, ps in toks.items():
                held.setdefault(t, []).append(ps)
    rows = []
    for o, toks in claims.items():
        if o not in content or content[o]:
            continue
        hit = []
        for t, ps in toks.items():
            if any(c is None or ps is None or c & ps for c in held.get(t, [])):
                hit += [f"{t}.{p}" for p in sorted(ps)] if ps else [str(t)]
        if hit:
            rows.append(f"{o}:{','.join(hit)}")
    return " ".join(rows)
