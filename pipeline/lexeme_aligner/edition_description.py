"""Plain-language description of a published part-alignments edition (owner 2026-12-11: "add the descriptions"), so a client can tell
editions apart without knowing the id conventions. Written by publish_safe into each edition's manifest entry and `_editions.json` as
`description`; made from the manifest entry itself, the language table and the helloAO catalogue (translation titles), nothing else.

Example: "North Ndebele: Ndebele Bible (Biblica® IBhayibhili ...), from bible.helloao.org. New Testament (27 books), linked to the
Hebrew New Testament of Salkinson-Ginsburg (bcv-commons/hebrew-nt-source, heb_scg), not to the Greek, by word parts (stems only)."
"""
from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TITLES = REPO / "config/dbt_catalog/helloao-translations.json"
PROVIDERS = {"bible.helloao.org": "from bible.helloao.org", "4.dbt.io (Digital Bible Platform / Bible Brain)": "from the Digital Bible Platform (Bible Brain)",
             "cdn.bibel.wiki": "via cdn.bibel.wiki", "cdn.bibel.wiki/openbible": "via cdn.bibel.wiki (openbible)", "cdn.bibel.wiki/ebible":
             "via cdn.bibel.wiki (eBible)", "cdn.bibel.wiki/crosswire": "via cdn.bibel.wiki (CrossWire)", "eBible.org": "from eBible.org"}
NT_SOURCES = {"heb_scg": "the Hebrew New Testament of Salkinson-Ginsburg", "heb_mod": "a modern Hebrew New Testament"}


@lru_cache(maxsize=1)
def _titles() -> dict:
    if not TITLES.exists():
        return {}
    d = json.loads(TITLES.read_text(encoding="utf-8"))
    return {t["id"]: t for t in (d["translations"] if isinstance(d, dict) else d)}


@lru_cache(maxsize=1)
def _languages() -> dict:
    from lexeme_aligner.config import GEZA_LANGUAGES_DB
    try:
        con = sqlite3.connect(f"file:{GEZA_LANGUAGES_DB}?mode=ro", uri=True)
        return {iso: name for iso, name in con.execute("select iso639_3, name from language") if iso and name}
    except sqlite3.Error:
        return {}


def language_name(iso: str, title: dict | None = None) -> str:
    return (title or {}).get("languageEnglishName") or _languages().get(iso) or iso


CARRIED_RULES = {"verb_complex": "the helper-verb rule", "grammar_words": "grammar words joined to their verb",
                 "reattach": "small words moved to the word they belong to", "verb_article_drop": "verb-to-article links removed",
                 "kind_mismatch": "the word-kind check", "trust_score": "the trust score"}


def describe(iso: str, edition: str, entry: dict, measured_on: dict | None = None) -> str:
    """One edition's description. A rule of the language that was not measured on this edition is named as carried, from the entry's
    own rule notes (`measured_on` is no longer read)."""
    src = entry.get("source")
    if isinstance(src, str):                              # a layer made by a model (Jev), never by people
        return (f"{language_name(iso)}: {edition}, an alignment layer made by a language model, not by people; read it as a "
                f"reference of that kind (see the dataset card).")
    src = src or {}
    title = _titles().get(src.get("edition", "")) if src.get("provider") == "bible.helloao.org" else None
    if title:
        name = title.get("englishName") or title.get("name") or edition
        if title.get("name") and title["name"] != name:
            name += f" ({title['name']})"
    else:
        name = f"text {src.get('edition') or edition.removesuffix('+parts')}"
    prov = PROVIDERS.get(src.get("provider", ""), f"from {src['provider']}" if src.get("provider") else
                         "via cdn.bibel.wiki (PKF)" if edition.endswith("pkf") else "")
    from lexeme_aligner.pa_fold import NT_BOOKS
    books = set(entry.get("books", {})); nt, ot = len(books & set(NT_BOOKS)), len(books - set(NT_BOOKS))
    plural = lambda k: f"{k} book{'s' if k != 1 else ''}"
    if nt == 27 and ot == 39:
        scope = "the whole Bible (66 books)"
    elif ot == 0:
        scope = "the New Testament (27 books)" if nt == 27 else f"part of the New Testament ({plural(nt)})"
    elif nt == 0:
        scope = f"part of the Old Testament ({plural(ot)})"
    else:
        scope = f"{plural(ot)} of the Old Testament and {plural(nt)} of the New"
    nts = (entry.get("nt_source") or {}).get("edition")
    if entry.get("index", "_index") != "_index" and nts:
        link = f"linked to {NT_SOURCES.get(nts, nts)} (bcv-commons/hebrew-nt-source, {nts}), not to the Greek"
    else:
        link = "linked to " + " and ".join(x for x, k in (("the Hebrew Bible", ot), ("the Greek New Testament", nt)) if k)
    parts = entry.get("parts")
    if edition.endswith("+parts"):
        unit = (f"by word parts, EVERY part linked (links to prefixes and endings are marked low trust in the meta channel `low`); the "
                f"same text as {edition.removesuffix('+parts')}, which links stems only")
    elif parts:
        unit = "by word parts" + (" (stems only: grammatical prefixes and endings are not linked)" if parts.get("link") == "stems" else "")
    else:
        unit = "by whole words"
    out = f"{language_name(iso, title)}: {name}{', ' + prov if prov else ''}. {scope[0].upper() + scope[1:]}, {link}, {unit}."
    carried = {}                                          # {measured on: [rule names]}: the language's rules not measured on this edition
    for key, name in CARRIED_RULES.items():
        m = re.search(r"CARRIED: measured on ([^;]+?), not on this edition|carried from ([^:;]+):", str(entry.get(key, "")))
        if m:
            carried.setdefault((m.group(1) or m.group(2)).strip(), []).append(name)
    for on, names in carried.items():
        out += (f" Its helper-verb rule is carried: measured on {on}, not on this edition." if names == ["the helper-verb rule"] else
                f" Carried rules (measured on {on}, not on this edition): {', '.join(names)}.")
    return out


def add_descriptions(manifest: dict) -> int:
    """Set `description` on every edition entry of a part-alignments manifest (in place). Returns how many entries changed."""
    measured = None
    n = 0
    for iso, lang in manifest.get("languages", {}).items():
        for ed, e in lang.get("editions", {}).items():
            d = describe(iso, ed, e, measured)
            if e.get("description") != d:
                e["description"] = d; n += 1
    return n
