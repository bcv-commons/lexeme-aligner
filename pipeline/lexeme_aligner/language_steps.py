"""The language's steps on a BUILT edition (owner 2026-12-11: every adopted repair runs in every edition and route of its language, from
then on, without anyone remembering to run it).

Some per-language rules read what exists only once an edition is complete: `kind_mismatch` reads the `runs` channel of the three-run
merge, `trust_score` scores the final links. They were run by hand after a build; this module runs them, in a fixed order, for every
edition of a language `config/language_switches.json` names:

    1. kind_mismatch   (may remove links: first)
    2. trust_score     (scores the links that are left)

`part_alignments` calls `after_build` at the end of a one-run build. A several-run build (`align-text --runs N`) sets
`ALIGNER_AFTER_BUILD=0` for its runs, counts the run agreement, and then runs this module once on run 1:

    python -m lexeme_aligner.language_steps --root OUT/part-alignments --iso swh --edition swh-hm_ulb --usj-dir <usj> [--spine-db DB]

An edition that already carries a step's manifest key is left as it is by that step (so a second call changes nothing). A script that
merges runs itself must do the same: `ALIGNER_AFTER_BUILD=0` for the builds, this module after the merge."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from lexeme_aligner import language_switches as lsw


def at_build() -> bool:
    return os.environ.get("ALIGNER_AFTER_BUILD", "") != "0"


def after_build(root: Path, iso: str, edition: str, usj_dir: Path, spine_db: Path | None = None) -> dict:
    """Run every step the language has on the built edition; {step: its summary}. Writes the edition's files and manifest entry."""
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["languages"][iso]["editions"][edition]
    out = {}
    if man.get("source") == "llm":                       # a layer made by a model or by people is left as it is
        return out
    from lexeme_aligner import kind_mismatch
    if kind_mismatch.enabled(iso) and "kind_mismatch" not in man:
        out["kind_mismatch"] = kind_mismatch.apply_edition(root, iso, edition, usj_dir, write=True, spine_db=spine_db)
    if lsw.setting("trust_score", iso) and "trust_score" not in man and spine_db is not None:
        from lexeme_aligner import trust_score
        st = trust_score.apply_edition(root, iso, edition, usj_dir, spine_db, write=True)
        out["trust_score"] = {k: v for k, v in st.items() if not k.startswith("tenth")}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, required=True); ap.add_argument("--iso", required=True)
    ap.add_argument("--edition", default=None, help="default: the one edition of --iso in the root's manifest")
    ap.add_argument("--usj-dir", type=Path, required=True); ap.add_argument("--spine-db", type=Path, default=None)
    a = ap.parse_args(argv)
    if a.edition is None:
        eds = [e for e, v in json.loads((a.root / "manifest.json").read_text(encoding="utf-8"))["languages"][a.iso]["editions"].items()
               if v.get("source") != "llm"]
        if len(eds) != 1:
            raise SystemExit(f"language_steps: {len(eds)} editions of {a.iso} in {a.root}: name one with --edition")
        a.edition = eds[0]
    if a.spine_db is None:
        from lexeme_aligner.config import SPINE_DB
        a.spine_db = SPINE_DB
    print(json.dumps({"edition": a.edition, **after_build(a.root, a.iso, a.edition, a.usj_dir, a.spine_db)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
