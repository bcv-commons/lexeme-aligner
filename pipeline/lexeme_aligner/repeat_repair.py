"""Repeated words in one verse: a repair of the published links (owner 2026-12-09; measured in pipeline/work/twin-repair).

Two faults, both seen at Ruth 1:16 ("where you go I will go ... your people my people"):

  twins    two or more source content tokens of one verse, same lexeme, each its own token, are linked to the SAME single target
           word although the target verse has that word's form again, FREE (no link of the verse points to it). Repair: in
           order. The k-th twin (source order) takes the k-th of these occurrences (target order), when they are exactly as
           many as the twins and nothing else is linked to the twins' word. An occurrence that has its own source word is
           never taken: the Hebrew often has a word three times where the translation has it twice.
  joined   a token that holds TWO source words (the spine merges consecutive words of one lexeme: right for a doubled verb,
           wrong for "you go / I will go") has one target word. The index is shared by all editions, so the token is not split;
           it takes a SECOND target word, the nearest other FREE occurrence of the form, when one stands within `CAP` words
           (ties: the later one).
Measured against alignments made by people: pipeline/work/twin-repair (PLAN.md addendum 2, RESULT.md).

Only links to one whole target word are touched (no ranges, and no link that goes through a target word part: `skip`); no
link is added or removed, so every meta channel keeps its place, and the channels keep describing the link as it was built
(the repair only moves a link to, or adds, another occurrence of the SAME form). Forms are compared in lower case.
An LLM layer is not repaired. Switch: `ALIGNER_REPEAT_REPAIR=0` turns the repair off; the manifest entry of an edition built
with it carries `repeat_repair` = `RULE`.
"""
from __future__ import annotations

import collections
import os

CAP = 3                                     # joined tokens: the second occurrence must stand within this many words
RULE = "repeat-repair/1 (twins in order onto free occurrences; joined token + nearest free occurrence within 3 words)"


def enabled() -> bool:
    return os.environ.get("ALIGNER_REPEAT_REPAIR", "1") != "0"


def _positions(tp: str) -> list[int]:
    """Whole-word positions of one published target ("3", "3-5", "3,7"; "_" = none)."""
    out = []
    for y in tp.split(","):
        a, _, b = y.partition("-")
        if a.isdigit():
            out += list(range(int(a), int(b) + 1)) if b.isdigit() else [int(a)]
    return out


def repair_entry(entry: str, tokens: list, words: list[str], skip=()) -> tuple[str, dict]:
    """(the repaired entry, {"twins": n, "joined": n}) for one verse.

    `entry`: the verse's links as published ("srcOrd:target ..."; target "_" = marked as none); `tokens`: the verse's index
    tokens ([key(s), lexeme, content, carrier srcOrd]); `words`: the target verse's tokens; `skip`: carrier srcOrds left as they are
    (links that go through a target word part)."""
    stats = {"twins": 0, "joined": 0}
    if not entry or not words:
        return entry, stats
    items = [z.partition(":") for z in entry.split()]
    low = [w.lower() for w in words]
    held = collections.Counter()                               # target position -> links of the verse that point to it
    for _o, _, tp in items:
        for p in _positions(tp):
            held[p] += 1
    at = {}                                                    # carrier srcOrd -> position in `items`, for one-word links
    for n, (o, _, tp) in enumerate(items):
        if o.isdigit() and tp.isdigit() and int(tp) < len(low) and int(o) not in skip:
            at[int(o)] = n
    occ = collections.defaultdict(list)
    for i, w in enumerate(low):
        occ[w].append(i)
    groups = collections.defaultdict(list)
    for tk in tokens:
        key, lexeme, content, carrier = str(tk[0]), tk[1], tk[2], tk[3]
        if not content or not lexeme or carrier not in at:
            continue
        cur = int(items[at[carrier]][2])
        if "+" not in key:
            groups[lexeme, cur].append(carrier)
        elif key.count("+") == 1:                              # a joined token of two source words
            other = [i for i in occ[low[cur]] if i != cur and not held[i]]       # a word that has its own source word is not taken
            if other:
                p = min(other, key=lambda i: (abs(i - cur), -i))
                if abs(p - cur) <= CAP:
                    a, b = sorted((cur, p))
                    items[at[carrier]] = (items[at[carrier]][0], ":", f"{a}-{b}" if b == a + 1 else f"{a},{b}")
                    stats["joined"] += 1
    for (_lexeme, cur), carriers in groups.items():
        if len(carriers) < 2:
            continue
        cand = [i for i in occ[low[cur]] if i == cur or not held[i]]             # free occurrences, and the one the twins stand on
        if len(cand) != len(carriers) or held[cur] != len(carriers):             # as many as twins; nothing else linked to their word
            continue
        for j, carrier in enumerate(sorted(carriers)):
            if cand[j] != cur:
                items[at[carrier]] = (items[at[carrier]][0], ":", str(cand[j]))
                stats["twins"] += 1
    return " ".join("".join(z) for z in items), stats
