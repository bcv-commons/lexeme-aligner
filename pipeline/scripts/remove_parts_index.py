"""One-off (owner 2026-12-09: "an immediate cut"): remove the old index files `<index folder>/<BOOK>_parts.json` from the HF repo
bcv-commons/part-alignments, after the two-file index (<BOOK>.json + <BOOK>_units.json) has been pushed and checked there.
publish_safe never deletes on HF by construction, hence this separate step. Dry run unless --push; refuses unless every book whose old
file it would remove has both new files on HF at the revision it reads.

    .venv/bin/python pipeline/scripts/remove_parts_index.py            # dry run: lists what would go
    .venv/bin/python pipeline/scripts/remove_parts_index.py --push     # one commit removing them (needs the owner's confirmation)
"""
import argparse
import sys

from huggingface_hub import CommitOperationDelete, HfApi

REPO = "bcv-commons/part-alignments"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--push", action="store_true")
    a = ap.parse_args(argv)
    api = HfApi(); rev = api.dataset_info(REPO).sha; files = set(api.list_repo_files(REPO, repo_type="dataset", revision=rev))
    old = sorted(f for f in files if f.split("/")[0].startswith("_index") and f.count("/") == 1 and f.endswith("_parts.json"))
    missing = [f for f in old if not {f.replace("_parts.json", ".json"), f.replace("_parts.json", "_units.json")} <= files]
    print(f"{REPO}@{rev[:12]}: {len(old)} old index file(s); {len(old) - len(missing)} have both new files on HF")
    for f in missing[:10]:
        print("  NEW FILES MISSING for", f)
    if missing:
        print("refused: push the two-file index first (publish_safe)"); return 1
    if not a.push:
        print("dry run: nothing removed"); return 0
    c = api.create_commit(REPO, repo_type="dataset", parent_commit=rev, commit_message="Remove the old one-file parts index (now <BOOK>.json + <BOOK>_units.json)",
                          operations=[CommitOperationDelete(path_in_repo=f) for f in old])
    print("removed in", c.oid); return 0


if __name__ == "__main__":
    sys.exit(main())
