"""The published parts index in two files per book, no field stored twice (owner 2026-12-09: a slim index for display readers, a second
file to add for the full one; immediate cut from `<BOOK>_parts.json`).

  <index folder>/<BOOK>.json        {"BOOK C:V": {"tokens": [[key, lexeme, content, carrier], ...], "unit_token": [tok, ...]}}
  <index folder>/<BOOK>_units.json  {"BOOK C:V": [[kind, text] | [kind, text, id], ...]}   unit n of the verse = entry n

A unit's id is not written where it follows from its token: the token's key + the unit's number within that token (1, 2, ...). Only units of a
token that joins two source words (key "A+B", about 0.4 % of the units) carry their id as a third value. `join` rebuilds the builder's
`<BOOK>_parts.json` exactly ({"units": [[id, kind, text, tok], ...], "tokens": [...]}); the builder keeps writing that file locally, and
publish_safe writes the two published files from it."""
from __future__ import annotations

import collections

SUFFIX_UNITS = "_units.json"


def unit_ids(tokens: list, unit_token: list) -> list:
    """The derived id of every unit (None for a unit whose token joins keys, or without a token)."""
    nth = collections.Counter(); out = []
    for t in unit_token:
        nth[t] += 1
        key = tokens[t][0] if 0 <= t < len(tokens) else None
        out.append(None if key is None or "+" in key else f"{key}{nth[t]}")
    return out


def split(index: dict) -> tuple[dict, dict]:
    base, units = {}, {}
    for ref, v in index.items():
        ut = [u[3] for u in v["units"]]; ids = unit_ids(v["tokens"], ut)
        base[ref] = {"tokens": v["tokens"], "unit_token": ut}
        units[ref] = [[u[1], u[2]] if d == u[0] else [u[1], u[2], u[0]] for u, d in zip(v["units"], ids)]
    return base, units


def join(base: dict, units: dict) -> dict:
    assert list(base) == list(units), "index files of different verses"
    out = {}
    for ref, b in base.items():
        ids = unit_ids(b["tokens"], b["unit_token"]); us = units[ref]
        assert len(us) == len(b["unit_token"]), ref
        out[ref] = {"units": [[u[2] if len(u) > 2 else d, u[0], u[1], t] for u, d, t in zip(us, ids, b["unit_token"])], "tokens": b["tokens"]}
    return out
