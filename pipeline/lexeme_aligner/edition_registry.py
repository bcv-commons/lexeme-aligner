"""The editions we publish, per language: the part-alignments manifest without its LLM layers, its
all-parts versions and its Hebrew-sourced NT editions.

Until 2026-12-03 the compact-alignments manifest played this part. compact-alignments is frozen (2026-11-23) and the chain no
longer rebuilds it (owner 2026-12-03), so its manifest stops following new builds; part-alignments holds every compact edition
with the same books and tags, plus extra editions that are not editions of their own text:
  * `<edition>+llm+<layer>`  an LLM layer over an edition (cell, links_from)
  * `<edition>+parts`  the same text with every word part linked, beside a main edition that links stems only (owner 2026-12-07)
  * an NT aligned against a Hebrew NT (`nt_source`; its own `index` folder, e.g. `_index-heb_scg`): the edition's text again
All are left out here, so a reader gets one entry per text, in the shape the compact manifest had:
    {"languages": {iso: {"editions": {edition id: {"tag", "books", ...}}}}}"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "publish" / "part-alignments"
MANIFEST = ROOT / "manifest.json"


def is_main(edition: str, info: dict) -> bool:
    """True for an edition of its own text (not a `+llm+` layer, not a `+parts` version, not an NT aligned against another NT source)."""
    return "+" not in edition and not info.get("nt_source") and info.get("index", "_index") == "_index"


def main_editions(doc: dict) -> dict:
    """A copy of a manifest with only the main editions under each language (other keys kept as they are)."""
    out = {k: v for k, v in doc.items() if k != "languages"}
    out["languages"] = {}
    for iso, e in doc.get("languages", {}).items():
        lang = {k: v for k, v in e.items() if k != "editions"}
        lang["editions"] = {ed: info for ed, info in e.get("editions", {}).items() if is_main(ed, info)}
        out["languages"][iso] = lang
    return out


def load(manifest: Path | str | dict | None = None) -> dict:
    """The registry: `manifest` (a path or an already loaded manifest; default the part-alignments manifest) with the main editions
    only. A missing file gives an empty registry."""
    if isinstance(manifest, dict):
        return main_editions(manifest)
    p = Path(manifest) if manifest is not None else MANIFEST
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"languages": {}}
    return main_editions(doc)
