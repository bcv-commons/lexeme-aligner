"""Publish the #2 unsupervised morphology models as a STANDALONE resource — independent of any alignment.

Each `data/morph/<iso>.json` (from target_morph._learn) is a per-language unsupervised morphological
segmentation model: productive suffixes + prefixes + the stem lexicon, learned MDL-free from that
language's own Bible text — no labels, no download, no alignment. It has value on its own (a reusable
morphology resource for any downstream NLP), so it ships as its own CC0 HF dataset, not buried in the
aligner. Mirrors export_lex: writes a deterministic committed `manifest.json` (per-lang stats +
content_sha256) + a card, and optionally pushes the models to a HF dataset.

    # build all cached models + manifest, then push (credentialed):
    python3 -m lexeme_aligner.export_morph --publish bcv-commons/target-morphology --create
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from lexeme_aligner.config import HF_CHUNK_SIZE
from lexeme_aligner.hf_bulk_publish import publish_chunked

_MORPH_DIR = Path("publish/target-morphology")

_CARD = """---
license: cc0-1.0
task_categories:
- token-classification
tags:
- morphology
- unsupervised
- multilingual
- bible
---

# target-morphology

Per-language **unsupervised morphology models** — productive suffixes, prefixes, and a stem lexicon,
each learned MDL-free ("Linguistica"-style: a suffix is productive if it attaches to many paradigm stems)
from that language's own Bible text. No labels, no pretrained model, no download — so it runs on any
language with a translation, including those with zero LLM/encoder coverage.

`stem(word)` strips one productive affix when the remainder is a known stem; inflected variants collapse to
a shared stem (e.g. Hindi बोला/बोलता → बोल). Built for our aligner (github.com/bcv-commons/anaf, formerly lexeme-aligner; it fills gloss's normalizer and
optionally stems eflomal's input), but published standalone because unsupervised segmentation is reusable.

**CC0-1.0** — models are derived statistics (affix inventories + stem lists), no source text redistributed.
See `manifest.json` for per-language stats + content hashes.

## How good is it? (measured 2026-10-09)

Scored against the SIGMORPHON 2022 word-segmentation dev sets (Batsuren et al. 2022; CC BY-SA 3.0, used for scoring only, nothing
of it is redistributed here). For each test word, the model's one-suffix / one-prefix split is a predicted morpheme boundary; it is
correct when the gold segmentation has a boundary at the same character position (words whose gold morphemes do not spell the surface
form, i.e. allomorphy, are skipped).

| language | words scored | boundaries predicted | precision | share of gold boundaries found |
|---|---|---|---|---|
| ces | 4,000 | 1,779 | 0.82 | 0.14 |
| hun | 56,530 | 6,176 | 0.66 | 0.04 |
| eng | 35,903 | 6,056 | 0.57 | 0.08 |
| rus | 8,549 | 1,074 | 0.55 | 0.06 |
| lat | 86,245 | 3,219 | 0.44 | 0.01 |
| fra | 5,766 | 1,051 | 0.39 | 0.07 |
| ita | 2,986 | 663 | 0.21 | 0.08 |

Read this as a lower bound for dictionary words: the stem lexicon is learned from one Bible translation and most test words never
occur in it, and the model strips at most one affix per side by design (it exists to merge inflected variants for alignment, not to
segment fully). Do not use it as a general-purpose segmenter.
"""


def _entry(model: dict) -> dict:
    payload = json.dumps({k: model[k] for k in ("suffixes", "prefixes")}, sort_keys=True, ensure_ascii=False)
    return {
        "n_types": model.get("n_types"),
        "n_suffixes": len(model.get("suffixes", [])),
        "n_prefixes": len(model.get("prefixes", [])),
        "n_stems": len(model.get("stems", [])),
        "content_sha256": hashlib.sha256(payload.encode()).hexdigest(),
    }


def build_manifest(morph_dir: Path = _MORPH_DIR) -> dict:
    langs = {}
    for fp in sorted(morph_dir.glob("*.json")):
        if fp.name == "manifest.json" or fp.name.startswith("."):
            continue
        langs[fp.stem] = _entry(json.loads(fp.read_text(encoding="utf-8")))
    return {"schema": {"suffixes": "productive suffixes (longest-first)",
                       "prefixes": "productive prefixes", "stems": "stem lexicon"},
            "languages": langs}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--morph-dir", type=Path, default=_MORPH_DIR)
    ap.add_argument("--publish", metavar="REPO_ID", default=None, help="HF dataset repo to push to")
    ap.add_argument("--create", action="store_true", help="create the HF dataset repo if missing")
    ap.add_argument("--chunk-size", type=int, default=HF_CHUNK_SIZE,
                    help="files per HF commit, with --publish (default from ALIGNER_HF_CHUNK_SIZE)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    manifest = build_manifest(args.morph_dir)
    (args.morph_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.morph_dir / "README.md").write_text(_CARD, encoding="utf-8")
    print(f"[export_morph] {len(manifest['languages'])} language models → {args.morph_dir}/manifest.json\n"
          f"  {', '.join(f'{k}({v['n_suffixes']}suf/{v['n_prefixes']}pre)' for k, v in manifest['languages'].items())}",
          file=sys.stderr)

    if args.publish:
        # `*.json` also matches `.publish_state.json`, this dataset's own LOCAL push cache — it was
        # being uploaded to the public repo, and since its content changes on every push it re-uploaded
        # itself every time. Skip dotfiles; detect_deletions removes the already-published copy.
        files = ["manifest.json", "README.md"] + [fp.name for fp in sorted(args.morph_dir.glob("*.json"))
                                                  if fp.name != "manifest.json"
                                                  and not fp.name.startswith(".")]
        # chunked, not one upload_file() commit per file — HF caps commits at 128/hour/repo, and this
        # dataset alone can have 700+ files, so a naive per-file loop hits that wall almost immediately.
        publish_chunked(args.morph_dir, args.publish, files, args.create, args.dry_run,
                        args.chunk_size, label="target-morphology")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
