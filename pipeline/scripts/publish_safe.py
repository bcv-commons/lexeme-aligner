"""Publish a SUBSET of languages to Hugging Face without making the dataset lie or losing anything (2026-10-01).

Why this exists. The stock publishers are made for "publish everything": `publish_lang.py`/`export_lex.publish_to_hf` upload the LOCAL
manifest.json whole, and the local manifest already describes languages whose new data is not on Hugging Face yet — a partial publish
would leave the HF manifest claiming rows/hashes that the HF partitions do not have. `publish_all_to_hf` detects "deleted" files from
a local cache and, pointed at a subset, would delete the languages left out. This wrapper avoids both BY CONSTRUCTION:

  * MERGE-ON-HF-MANIFEST: it downloads the manifest that is on Hugging Face NOW and replaces ONLY the selected languages' entries with the
    local ones. Every other language's entry stays exactly as published.
  * a persistent STAGING root per dataset holds hard links to just the selected files + the merged manifest, so only those are pushed;
  * `detect_deletions=False` always: nothing on HF is ever removed;
  * PREFLIGHT per language (a failing language is left out and reported): not mid-rewrite by a running chain, partition rows == manifest
    rows, ledger entry present, every edition has compact-alignments with all its book files, not stale (unchanged since the last publish),
    and the dataset schema equals the one on HF (a schema change must go out for ALL languages at once);
  * DRY-RUN unless `--push`; after a push it VERIFIES: HF manifest entries == local for the pushed languages and unchanged for all others,
    and each pushed partition's SHA-256 on HF == the local file.
  * aligned_mwe is excluded unless `--include-mwe` (its base_text schema is not on HF yet: the schema guard would refuse anyway).
  * STAMPS (2026-12-03): after a verified push, publish/<dataset>/published.json (tracked in git, never uploaded) records per language
    the HF revision and the sha256 of the entry as pushed (sidecar repos under `layers`); `--drift` shows offline which local builds
    are ahead of HF. The edition list is edition_registry (the part-alignments manifest; compact-alignments, frozen, until then).

    .venv/bin/python pipeline/scripts/publish_safe.py --iso tgl,ind                       # dry run: shows exactly what would happen
    .venv/bin/python pipeline/scripts/publish_safe.py --iso tgl,ind --push                # publish (needs `hf auth login` / HF_TOKEN)
    .venv/bin/python pipeline/scripts/publish_safe.py --ready-file pipeline/work/logs/publish_ready_latest.json --push
    .venv/bin/python pipeline/scripts/publish_safe.py --drift                              # what is on HF, per dataset
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "pipeline"))
from lexeme_aligner import compact_layers, edition_registry  # noqa: E402
from lexeme_aligner import text_fingerprint as tf  # noqa: E402

DATASETS = {                                   # local dir name -> (HF repo, kind)
    "lexeme-alignments": ("bcv-commons/lexeme-alignments", "partition"),
    "senses_attested": ("bcv-commons/senses-attested", "partition"),           # keyed on UBS sense ids, CC BY-SA 4.0 (local folder renamed from senses_attested_ubs 2026-10-05)
    "senses_attested_bhsa": ("bcv-commons/senses-attested-bhsa", "partition"), # LEGACY, frozen (BHSA-derived sense numbers, retired 2026-10-03): explicit --datasets only
    "compact-alignments": ("bcv-commons/compact-alignments", "compact"),             # FROZEN 2026-11-23 (see FROZEN)
    "part-alignments": ("bcv-commons/part-alignments", "parts"),                      # main repo; sidecars in -meta / -extra (compact_layers)
    "aligned_mwe": ("bcv-commons/aligned-mwe", "partition"),
    # manual (gold) full alignments in the compact container format, one layer dir per gold source (fullalign_build.py; 2026-10-09).
    # Explicit --datasets only. The statistical full-align channels are NOT here: they live in compact's meta files (compact-alignments-meta).
    "full-alignments-manual": ("bcv-commons/full-alignments-manual", "fullalign"),         # Clear / HELFI (CC BY 4.0), ChiUns (PD), BSB tables (CC0)
    "full-alignments-manual-sa": ("bcv-commons/full-alignments-manual-sa", "fullalign"),   # Door43 (CC BY-SA 4.0)
    "full-alignments-llm": ("bcv-commons/full-alignments-llm", "fullalign"),               # LLM-checked layers (fullalign_build --llm-cell; 2026-10-21)
    # Bantu noun classes (owner 2026-11-30): plain tsv tables, built by pipeline/work/bantu-research/publish-drafts/build_release.py.
    # Explicit --datasets only. Shared files hold every language's rows, so a publish must cover ALL its languages (see publish_dataset).
    "bantu-noun-classes": ("bcv-commons/bantu-noun-classes", "tables"),
}
TABLES_SHARED = ["README.md", "editions.tsv", "languages.tsv", "grambank_noun_class.tsv", "bibliography.tsv"]   # + family/**/*.tsv
DEFAULT = ["lexeme-alignments", "senses_attested", "part-alignments"]
# owner 2026-11-23: compact-alignments is frozen (no further publishes); part-alignments replaces it, published once after the parts fleet re-run, (owner 2026-12-07: compact stays online until further notice), and
# fold.py / fold.mjs make the compact files from it. A frozen dataset is refused unless --allow-frozen names it.
FROZEN = {"compact-alignments": "frozen 2026-11-23 (stays online until further notice): publish part-alignments instead"}
PARTS_COMPANIONS = ("README.md", "fold.py", "fold.mjs", "read_verse.py", "read_verse.mjs", "bcv_tokenize.py", "tokenize.js",
                    "pipeline_decisions.json")
NO_LEDGER = {"senses_attested", "full-alignments-manual", "full-alignments-manual-sa", "full-alignments-llm", "bantu-noun-classes"}   # repos that carry no pipeline_decisions.json; do not add one
STAGING = REPO / "pipeline/work/publish-staging"
FA_PUBLISH = REPO / "config/fullalign_publish.json"            # which full-align layers may be published (open text licence, hold list)
STALE_BEFORE = time.mktime(time.strptime("2026-09-28", "%Y-%m-%d"))


# ---- pure helpers (unit-tested) -------------------------------------------------------------------------------------------------
def merge_manifest(hf: dict, local: dict, isos: list[str]) -> dict:
    """HF's manifest with ONLY `isos` replaced by the local entries; top-level keys other than `languages` come from `hf` (so the
    published schema stays exactly as published). A selected language missing locally is an error, never silently dropped."""
    out = {k: v for k, v in hf.items() if k != "languages"}
    langs = dict(hf.get("languages", {}))
    for iso in isos:
        if iso not in local.get("languages", {}):
            raise KeyError(f"{iso}: no local manifest entry")
        langs[iso] = local["languages"][iso]
    out["languages"] = dict(sorted(langs.items()))
    return out


NUMBERING_KEYS = ("versification", "versification_nt", "versification_ot", "verse_map")


def carry_entry_keys(merged: dict, local: dict, isos: list[str], keys=NUMBERING_KEYS) -> dict:
    """Additive keys of an edition entry for the languages that are NOT in this publish: where the entry on Hugging Face describes the
    same text as the local one (same `tag`, same `books`: a book file's name carries the text's fingerprint) and holds none of `keys`
    with another value, it gets the local entry's `keys`. Nothing else of the entry changes, and no file is involved. -> {"carried": editions, "left": {edition: why}}; `merged`
    is changed in place. (2026-12-02: the verse numbering, which the part-alignments builder did not write before.)"""
    carried, left = 0, {}
    for iso, lang in merged.get("languages", {}).items():
        if iso in isos:
            continue
        loc = local.get("languages", {}).get(iso, {}).get("editions", {})
        for ed, e in lang.get("editions", {}).items():
            new = {k: loc[ed][k] for k in keys if k in loc.get(ed, {})}
            if not new or all(e.get(k) == v for k, v in new.items()):
                continue
            if e.get("tag") != loc[ed].get("tag") or e.get("books") != loc[ed].get("books"):
                left[f"{iso}/{ed}"] = "the entry on Hugging Face is of another text than the local one"
            elif any(k in e and e[k] != v for k, v in new.items()):
                left[f"{iso}/{ed}"] = "the entry on Hugging Face holds another value"
            else:
                lang["editions"][ed] = {**e, **new}
                carried += 1
    return {"carried": carried, "left": left}


def schema_conflict(hf: dict, local: dict, kind: str = "partition") -> str | None:
    """None when a partial publish cannot mix schemas; else a description.
    `partition` datasets (parquet): the column list must be IDENTICAL — an extra column changes the file schema, so it goes out for ALL
    languages at once. `compact` datasets: `schema` is a list of documentation paragraphs about the sidecar channels, so a purely ADDITIVE
    change (every paragraph on HF still present unchanged) is allowed; `tokenizer_version` must always match (it changes decoding)."""
    if hf.get("tokenizer_version") != local.get("tokenizer_version"):
        return "tokenizer_version differs between Hugging Face and local (it changes how positions decode)"
    a, b = hf.get("schema"), local.get("schema")
    if a == b:
        return None
    if kind in ("compact", "parts") and isinstance(a, list) and isinstance(b, list) and all(x in b for x in a):
        return None
    return "schema differs between Hugging Face and local"


def schema_change_scope(hf: dict, local: dict, isos: list[str]) -> str | None:
    """None when `isos` covers EVERY language of both the HF and the local manifest (the only scope in which a schema change may go out:
    afterwards no partition on HF has the old column list); else what is missing."""
    want = set(hf.get("languages", {})) | set(local.get("languages", {}))
    missing = sorted(want - set(isos))
    if missing:
        return f"{len(missing)} language(s) on HF or local are not in this publish (e.g. {missing[:8]})"
    return None


def merged_top_level(hf: dict, local: dict, kind: str) -> dict:
    """Top-level (non-language) keys for the merged manifest: HF's, except a purely additive compact documentation change, which is local's."""
    top = {k: v for k, v in hf.items() if k != "languages"}
    if kind in ("compact", "parts") and top.get("schema") != local.get("schema"):
        top["schema"] = local["schema"]
    return top


def running_isos(ps_text: str) -> set[str]:
    """Language isos / edition tags that a running aligner process is working on (--iso X, --publish-iso X)."""
    return set(re.findall(r"lexeme_aligner\.\w+ .*?--(?:publish-)?iso ([A-Za-z0-9_]+)", ps_text)) | \
        set(re.findall(r"--publish-iso ([A-Za-z0-9_]+)", ps_text))


def stage_links(src_root: Path, staging: Path, rel_paths: list[str]) -> None:
    """Hard-link `rel_paths` (relative to src_root) into `staging`; stale links from an earlier selection are removed first."""
    if staging.exists():
        for p in sorted(staging.rglob("*"), reverse=True):
            if p.name.startswith(".publish_"):                 # keep the sha cache and the commit-rate memory
                continue
            (p.unlink() if p.is_file() or p.is_symlink() else None)
        for d in sorted((p for p in staging.rglob("*") if p.is_dir()), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
    for rel in rel_paths:
        dst = staging / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.link(src_root / rel, dst)


def sha256_file(fp: Path) -> str:
    h = hashlib.sha256()
    with open(fp, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- preflight ----------------------------------------------------------------------------------------------------------------
def parts_problems(iso: str, comp: dict, pa: dict, root: Path | None = None) -> list[str]:
    """part-alignments must hold every compact edition of the language, with the same books and their files present."""
    root = root or REPO / "publish/part-alignments"
    why = []
    have = pa.get("languages", {}).get(iso, {}).get("editions", {})
    for ed, info in comp.get("languages", {}).get(iso, {}).get("editions", {}).items():
        if not info.get("books"):
            continue
        p = have.get(ed)
        if p is None:
            why.append(f"no part-alignments for edition {ed}")
            continue
        d = root / iso[0] / iso / ed
        got = {f.name.split("_")[0] for f in d.glob("*.json") if not f.name.endswith((".meta.json", ".extra.json"))} if d.is_dir() else set()
        if set(p.get("books", [])) - got:
            why.append(f"part-alignments edition {ed} is missing book files {sorted(set(p['books']) - got)[:3]}")
    # an edition only part-alignments has (an NT aligned against a Hebrew NT, mark `h`: no compact edition): its files and its index
    comp_eds = set(comp.get("languages", {}).get(iso, {}).get("editions", {}))
    for ed, p in have.items():
        if ed in comp_eds or "+llm+" in ed:
            continue
        d = root / iso[0] / iso / ed
        got = {f.name.split("_")[0] for f in d.glob("*.json") if not f.name.endswith((".meta.json", ".extra.json"))} if d.is_dir() else set()
        if not p.get("books") or set(p["books"]) - got:
            why.append(f"part-alignments edition {ed} is missing book files {sorted(set(p.get('books') or ['all']) - got)[:3]}")
        idx = p.get("index")
        if idx and not (root / idx / "_source.json").exists():
            why.append(f"part-alignments edition {ed} reads {idx}, which has no _source.json")
    return why


def edition_file_problems(iso: str, eds: dict, root: Path, label: str) -> list[str]:
    """Every edition of the registry has its book files under `root` (part-alignments; compact-alignments only when that frozen
    dataset is published), named with the fingerprint of the edition's current text."""
    why = []
    for ed, info in eds.items():
        if not info.get("books"):
            why.append(f"{label} edition {ed} has 0 books")
            continue
        d = root / iso[0] / iso / ed
        got = {p.name.split("_")[0] for p in d.glob("*.json")} if d.is_dir() else set()
        if set(info["books"]) - got:
            why.append(f"{label} edition {ed} is missing book files {sorted(set(info['books']) - got)[:3]}")
    if eds and not why:
        cache_fp = REPO / "pipeline/work/fp-cache.json"                   # 'path|size|mtime|versions' -> file hash; a re-run reads no unchanged book
        cache = json.loads(cache_fp.read_text()) if cache_fp.exists() else {}
        n = len(cache)
        why += fingerprint_problems(iso, eds, cache, root, label)
        if len(cache) != n:
            cache_fp.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_fp.with_name(f".{cache_fp.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(cache), encoding="utf-8")
            os.replace(tmp, cache_fp)
    return why


def preflight(iso: str, ledger: dict, busy: set[str], lex: dict, comp: dict, allow_stale: bool, pa: dict | None = None,
              compact: bool = False) -> list[str]:
    """Reasons this language must NOT be published now (empty = fine). `comp`: the edition registry (edition_registry.load(): the
    part-alignments manifest's main editions; the compact manifest until 2026-12-03). `pa`: the local part-alignments manifest, when it
    is published. `compact`: the frozen compact-alignments is published too, so its files are checked as well."""
    why = []
    e = lex.get("languages", {}).get(iso)
    if not e:
        return ["no lexeme-alignments manifest entry"]
    f = REPO / f"publish/lexeme-alignments/iso={iso}/data.parquet"
    if not f.exists():
        return ["partition file missing"]
    tags = {t.lower() for t in e.get("base_texts", [])}
    if iso in busy or tags & {b.lower() for b in busy}:
        why.append("a chain is running for it right now (its files are being rewritten)")
    try:
        import pyarrow.parquet as pq
        rows = pq.ParquetFile(f).metadata.num_rows
        if rows != e["rows"]:
            why.append(f"partition has {rows} rows but the manifest says {e['rows']}")
    except Exception as ex:                                                  # noqa: BLE001
        why.append(f"partition unreadable ({ex!r})")
    if iso not in ledger:
        why.append("no pipeline_decisions ledger entry")
    eds = comp.get("languages", {}).get(iso, {}).get("editions", {})
    norm = lambda t: "".join(c if c.isalnum() else "_" for c in t.lower())      # noqa: E731  'OGCB-GUJ' (edition code) == 'ogcb_guj' (tag)
    have = {norm(x.get("tag", "")) for x in eds.values()} | {norm(k) for k in eds}
    miss = [t for t in e.get("base_texts", []) if norm(t) not in have]
    if miss:
        why.append(f"no published edition (part-alignments) for edition(s) {miss}")
    why += edition_file_problems(iso, eds, REPO / "publish/part-alignments", "part-alignments")
    if compact and not why:
        ceds = json.loads((REPO / "publish/compact-alignments/manifest.json").read_text(encoding="utf-8")).get("languages", {}) \
            .get(iso, {}).get("editions", {})
        why += edition_file_problems(iso, ceds, REPO / "publish/compact-alignments", "compact")
    if pa is not None:
        why += parts_problems(iso, comp, pa)
    if not allow_stale and f.stat().st_mtime < STALE_BEFORE:
        why.append("stale (unchanged since the 14 Sept publish and about to be rewritten by the fleet refresh)")
    return why


# ---- what is on Hugging Face: the published stamps (owner 2026-12-03) ----------------------------------------------------------
# publish/<dataset>/published.json, beside the manifest, tracked in git and never uploaded (selected_files names root files
# explicitly): per language the HF revision, the date and the sha256 of the manifest entry as pushed; a sidecar layer (-meta,
# -extra) per language its repo's revision. The manifest itself records the LOCAL build; an entry whose sha differs from its stamp
# is ahead of Hugging Face (built, not pushed). `--drift` lists that offline; `--seed-stamps` stamps, once, the entries that equal
# the HF manifest now.
STAMPS_NAME = "published.json"


def entry_sha(entry: dict) -> str:
    """sha256 of a manifest entry (sorted keys); part-alignments' edition `description` is left out: it is made at every publish
    (lexeme_aligner.edition_description), never stored in the local manifest"""
    if isinstance(entry, dict) and isinstance(entry.get("editions"), dict):
        entry = {**entry, "editions": {ed: ({k: v for k, v in e.items() if k != "description"} if isinstance(e, dict) else e)
                                       for ed, e in entry["editions"].items()}}
    return hashlib.sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def read_stamps(local_root: Path) -> dict:
    fp = local_root / STAMPS_NAME
    return json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}


def write_stamps(local_root: Path, repo: str, revision: str, date: str, entries: dict[str, dict | None], layer: str | None = None,
                 seeded: bool = False) -> dict:
    """Record a verified push (or, `seeded`, an entry found equal on HF) for the languages in `entries` ({iso: manifest entry as
    pushed; None for a sidecar layer, which has no manifest of its own}). Returns the new stamps document."""
    doc = read_stamps(local_root) or {"format": "published/1", "repo": repo, "languages": {},
                                      "_doc": "what is on Hugging Face per language (publish_safe writes it after a verified push): "
                                              "revision, date, entry_sha256 = sha256 of the manifest entry as pushed (sorted keys); "
                                              "`layers`: the sidecar repos' revisions. Not uploaded."}
    if layer:
        box = doc.setdefault("layers", {}).setdefault(layer, {"repo": repo, "languages": {}})
        box["repo"] = repo
        langs = box["languages"]
    else:
        doc["repo"] = repo
        langs = doc.setdefault("languages", {})
    for iso, entry in entries.items():
        langs[iso] = {"revision": revision, "date": date, **({"entry_sha256": entry_sha(entry)} if entry is not None else {}),
                      **({"seeded": True} if seeded else {})}
    fp = local_root / STAMPS_NAME
    tmp = fp.with_name(f".{fp.name}.{os.getpid()}.tmp")
    tmp.write_text(stamps_text(doc), encoding="utf-8")
    os.replace(tmp, fp)
    return doc


def stamps_text(doc: dict) -> str:
    """JSON with one line per language (a push changes the lines of the pushed languages only)."""
    one = lambda o: json.dumps(o, sort_keys=True, ensure_ascii=False)                    # noqa: E731
    def langs(d: dict, pad: str) -> str:
        return "{\n" + ",\n".join(f'{pad}  {one(k)}: {one(v)}' for k, v in sorted(d.items())) + f"\n{pad}}}" if d else "{}"
    parts = []
    for k in sorted(doc):
        if k == "languages":
            parts.append(f'  "languages": {langs(doc[k], "  ")}')
        elif k == "layers":
            inner = ",\n".join(f'    {one(name)}: {{"languages": {langs(box.get("languages", {}), "    ")}, "repo": {one(box.get("repo"))}}}'
                                for name, box in sorted(doc[k].items()))
            parts.append('  "layers": {\n' + inner + "\n  }")
        else:
            parts.append(f"  {one(k)}: {one(doc[k])}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def drift(local: dict, stamps: dict) -> dict[str, list[str]]:
    """{"in_step": [...], "ahead": [...], "never": [...]}: languages of a (publishable) local manifest whose entry equals what was
    stamped as pushed, differs from it (a local build not on HF), or was never stamped."""
    out = {"in_step": [], "ahead": [], "never": []}
    st = stamps.get("languages", {})
    for iso, entry in sorted(local.get("languages", {}).items()):
        s = st.get(iso)
        out["never" if s is None else "in_step" if s.get("entry_sha256") == entry_sha(entry) else "ahead"].append(iso)
    return out


def publishable(name: str, local_root: Path, local: dict) -> tuple[dict, dict[str, str]]:
    """(the local manifest as a push would send it, {held layer: why}): full-alignment and part-alignments LLM layers that must stay
    local are dropped, the same rules as publish_dataset."""
    kind = DATASETS[name][1]
    if kind == "fullalign":
        cfg = json.loads(FA_PUBLISH.read_text(encoding="utf-8"))
        comp = edition_registry.load(REPO / "publish/part-alignments/manifest.json")["languages"]
        tag_of = {ed: info.get("tag", ed) for e in comp.values() for ed, info in e.get("editions", {}).items()}
        why = unpublishable_layers(local, cfg, tag_of)
        return drop_held(local, set(why)), why
    if kind == "parts":
        why = _parts_held(local_root)
        return pa_drop_held(local, set(why)), why
    return local, {}


def hf_revision(repo: str) -> str:
    from huggingface_hub import HfApi
    return HfApi().dataset_info(repo).sha


# ---- publishing ---------------------------------------------------------------------------------------------------------------
def hf_manifest(repo: str, dest: Path) -> dict:
    from huggingface_hub import hf_hub_download
    dest.mkdir(parents=True, exist_ok=True)
    return json.loads(Path(hf_hub_download(repo, "manifest.json", repo_type="dataset", local_dir=str(dest),
                                           force_download=True)).read_text(encoding="utf-8"))


def text_licence(edition: str, cfg: dict, tag_of: dict, repo: Path = REPO) -> str:
    """The licence line of a full-aligned edition's TEXT: config `text_licences`, else the pin's `license`, else eBible's licence line
    (edition_struct) — "" when none is recorded. A pin's `copyright` is never used (it names no licence)."""
    from lexeme_aligner.compact_align import unmarked_edition
    edition = unmarked_edition(edition)                  # a marked edition (kvg-m_wbt) is the same text as its edition
    if edition in cfg.get("text_licences", {}):
        return cfg["text_licences"][edition]["licence"]
    tag = tag_of.get(edition, edition)
    pin = repo / "config/pins" / f"{tag}.json"
    if pin.exists() and json.loads(pin.read_text(encoding="utf-8")).get("license"):
        return json.loads(pin.read_text(encoding="utf-8"))["license"]
    es = repo / "config/edition_struct" / f"{tag}.json"
    if es.exists():
        eb = (json.loads(es.read_text(encoding="utf-8")).get("derived") or {}).get("ebible") or {}
        if re.search(r"public\s*domain", eb.get("license") or "", re.I):
            return eb["license"]
    return ""


def unpublishable_layers(local: dict, cfg: dict, tag_of: dict, repo: Path = REPO) -> dict[str, str]:
    """{layer id: why} for every layer of a full-align manifest that must stay local: on the hold list, or no open text licence."""
    pat = re.compile(cfg.get("open_licence", r"$^"), re.I)
    out = {}
    for e in local.get("languages", {}).values():
        for lid, info in e.get("layers", {}).items():
            if lid in cfg.get("hold", {}):
                out[lid] = "hold: " + cfg["hold"][lid].get("reason", "")
                continue
            ed = info.get("edition") or lid.split("+")[0]
            lic = text_licence(ed, cfg, tag_of, repo)
            if not pat.search(lic):
                out[lid] = f"no open text licence recorded for {ed} ({lic or 'none'})"
    return out


def pa_held_layers(local: dict, cfg: dict, tag_of: dict, repo: Path = REPO) -> dict[str, str]:
    """{edition id: why} for every LLM layer of a part-alignments manifest (`<edition>+llm+<name>`) that must stay local: the same rules as
    the full-alignments layers (hold list, open text licence), so a layer moved into part-alignments is never published unchecked."""
    pat = re.compile(cfg.get("open_licence", r"$^"), re.I)
    out = {}
    for e in local.get("languages", {}).values():
        for ed in e.get("editions", {}):
            if "+llm+" not in ed:
                continue
            if ed in cfg.get("hold", {}):
                out[ed] = "hold: " + cfg["hold"][ed].get("reason", "")
                continue
            base = ed.split("+")[0]
            lic = text_licence(base, cfg, tag_of, repo)
            if not pat.search(lic):
                out[ed] = f"no open text licence recorded for {base} ({lic or 'none'})"
    return out


def pa_drop_held(local: dict, held: set[str]) -> dict:
    out = {k: v for k, v in local.items() if k != "languages"}
    out["languages"] = {iso: {**e, "editions": {ed: v for ed, v in e.get("editions", {}).items() if ed not in held}}
                        for iso, e in local.get("languages", {}).items()}
    return out


def _parts_held(local_root: Path) -> dict[str, str]:
    cfg = json.loads(FA_PUBLISH.read_text(encoding="utf-8"))
    comp = edition_registry.load(REPO / "publish/part-alignments/manifest.json")["languages"]
    tag_of = {ed: info.get("tag", ed) for e in comp.values() for ed, info in e.get("editions", {}).items()}
    return pa_held_layers(json.loads((local_root / "manifest.json").read_text(encoding="utf-8")), cfg, tag_of)


def drop_held(local: dict, held: set[str]) -> dict:
    """A copy of a full-align manifest without the held layers; a language left with no layer is removed."""
    out = {k: v for k, v in local.items() if k != "languages"}
    langs = {}
    for iso, e in local.get("languages", {}).items():
        layers = {lid: v for lid, v in e.get("layers", {}).items() if lid not in held}
        if layers:
            langs[iso] = {**e, "layers": layers}
    out["languages"] = langs
    return out


def parts_index_folders(local_root: Path, isos: list[str], held: set[str] = frozenset()) -> set[str]:
    """The index folders other than `_index` that the selected languages' part-alignments editions name (manifest entry `index`:
    e.g. `_index-heb_scg` for an edition aligned against the Hebrew NT). Each is published whole with the first edition that needs it."""
    fp = local_root / "manifest.json"
    man = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}
    return {e["index"] for i in isos for ed, e in man.get("languages", {}).get(i, {}).get("editions", {}).items()
            if e.get("index") and e["index"] != "_index" and ed not in held and (local_root / e["index"]).is_dir()}


def selected_files(name: str, kind: str, isos: list[str], local_root: Path, held: set[str] = frozenset()) -> list[str]:
    from lexeme_aligner.export_lex import _COMPANION_RESOURCES
    if kind == "partition":
        return [f"iso={i}/{n}" for i in isos for n in ("data.parquet", "top.json") if (local_root / f"iso={i}/{n}").exists()] + \
               [f for f in ["README.md", *_COMPANION_RESOURCES] if (local_root / f).exists()]
    if kind == "tables":                                                    # <iso>/<edition>/*.tsv + the shared files
        files = [str(p.relative_to(local_root)) for i in isos for p in (local_root / i).rglob("*.tsv")]
        files += [str(p.relative_to(local_root)) for p in (local_root / "family").rglob("*.tsv")]
        return sorted(files) + [f for f in TABLES_SHARED if (local_root / f).exists()]
    files = [str(p.relative_to(local_root)) for i in isos for p in (local_root / i[0] / i).rglob("*.json")]
    if kind == "parts":                                                     # sidecars go to part-alignments-meta / -extra (publish_layer)
        files = [f for f in files if compact_layers.layer_of(f, "part-alignments") == "main" and Path(f).parts[2] not in held]
        files += [str(p.relative_to(local_root)) for i in isos for p in (local_root / i[0] / i).rglob("_fingerprints.txt")
                  if p.relative_to(local_root).parts[2] not in held]
        # <iso[0]>/<iso>/_editions.json comes with the *.json sweep above (layer "main")
        # the index as published: <BOOK>.json + <BOOK>_units.json (write_index_files); the builder's <BOOK>_parts.json stays local
        files += [str(p.relative_to(local_root)) for p in (local_root / "_index").glob("*.json") if not p.name.endswith(PARTS_SUFFIX)]
        files += [str(p.relative_to(local_root)) for p in (local_root / "_index" / VERSES_DIR).rglob("*.json")]   # verse labels
        for folder in sorted(parts_index_folders(local_root, isos, held)):     # an edition aligned against another NT source
            files += [str(p.relative_to(local_root)) for p in (local_root / folder).iterdir()
                      if p.suffix in (".json", ".tsv") and not p.name.endswith(PARTS_SUFFIX)]
            files += [str(p.relative_to(local_root)) for p in (local_root / folder / VERSES_DIR).rglob("*.json")]
        return sorted(files) + [f for f in PARTS_COMPANIONS if (local_root / f).exists()]
    if kind == "fullalign":                                                 # one repo holds a layer's main + meta + _layer.json
        files += [str(p.relative_to(local_root)) for i in isos for p in (local_root / i[0] / i).glob(f"*/{tf.MAP_NAME}")]   # a layer's own map
        files = [f for f in files if Path(f).parts[2] not in held]          # <iso[0]>/<iso>/<layer id>/...
        return sorted(files) + [f for f in ("README.md",) if (local_root / f).exists()]
    files = [f for f in files if compact_layers.layer_of(f) == "main"]      # sidecars go to their own repos (publish_layer)
    files += [str(p.relative_to(local_root)) for p in (local_root / "_index").glob("*.json")]
    files += [f for f in ("README.md", "tokenize.js", "text_fingerprint.mjs", "tokenizer_sensitive_languages.json", "pipeline_decisions.json",
                          "layers.json")                            # registry of layers published in other repos (if any)
              if (local_root / f).exists()]
    return files


def paths_info_batched(api, repo: str, paths: list[str], batch: int = 100, retries: int = 8, sleep=time.sleep) -> dict:
    """{path: info} for every path that exists on HF. One API call per `batch` paths (2026-10-02: the per-language loop made 1,068
    calls and hit HF's 1,000-requests-per-5-minutes limit AFTER a successful push). A 429 waits out the server's Retry-After and retries."""
    from huggingface_hub.errors import HfHubHTTPError
    found: dict = {}
    for k in range(0, len(paths), batch):
        chunk = paths[k:k + batch]
        for attempt in range(retries):
            try:
                for info in api.get_paths_info(repo, chunk, repo_type="dataset"):
                    found[info.path] = info
                break
            except HfHubHTTPError as e:
                resp = getattr(e, "response", None)
                if getattr(resp, "status_code", None) == 429 and attempt < retries - 1:
                    try:
                        wait = float(resp.headers.get("Retry-After", 30))
                    except (TypeError, ValueError):
                        wait = 30.0
                    print(f"[publish_safe] HF rate limit — waiting {wait + 5:.0f}s ({attempt + 1}/{retries - 1})", file=sys.stderr)
                    sleep(wait + 5)
                    continue
                raise
    return found


LEDGER_SRC = REPO / "config" / "pipeline_decisions.json"


def sync_ledger(roots: list[Path], src: Path = LEDGER_SRC) -> list[Path]:
    """The ledger the datasets ship (`<dataset root>/pipeline_decisions.json`) is a COPY of config/pipeline_decisions.json. The batch runner and the old
    fleet scripts refresh only the config file, so the copies silently go stale (2026-10-03: 1,695 entries published-side vs 1,727 in config). Refresh every
    existing root's copy from the config file before anything is staged; returns the roots that were updated."""
    if not src.exists():
        return []
    data = src.read_bytes()
    updated = []
    for root in roots:
        if not Path(root).is_dir():
            continue
        dst = Path(root) / "pipeline_decisions.json"
        if not dst.exists() or dst.read_bytes() != data:
            dst.write_bytes(data)
            updated.append(Path(root))
    return updated


JS_SRC = REPO / "pipeline" / "vendor" / "bibles" / "js"
JS_FILES = ("tokenize.js", "text_fingerprint.mjs")


def sync_js(root: Path = REPO / "publish" / "compact-alignments", src: Path = JS_SRC) -> list[str]:
    """tokenize.js and text_fingerprint.mjs ship beside the compact data as COPIES of bcv-commons/bibles' verse-text JS (vendored, pinned in
    config/PROVENANCE.txt) — the same code clients need to find a file by its fingerprint. Refresh the copies before staging; returns the
    names that changed."""
    changed = []
    for name in JS_FILES:
        data = (src / name).read_bytes()
        dst = Path(root) / name
        if not dst.exists() or dst.read_bytes() != data:
            dst.write_bytes(data)
            changed.append(name)
    return changed


def fingerprint_problems(iso: str, eds: dict, cache: dict, root: Path | None = None, label: str = "compact") -> list[str]:
    """Every book file (part-alignments or compact) must be named with the fingerprint of the edition's CURRENT ingested text, and there must be exactly one per
    book: a stale name would publish an alignment no client text can reach (2026-10-21, text fingerprint v1). `cache` maps
    'path|size|mtime|tokenizer.fingerprint versions' -> file hash so a re-run does not re-read unchanged books."""
    from lexeme_aligner import text_fingerprint as tf
    why = []
    root = root or REPO / "publish/compact-alignments"
    for ed, info in eds.items():
        d = root / iso[0] / iso / ed
        usj = REPO / "pipeline/work/ingest-cache" / f"usj-{info.get('tag', ed)}"
        mains: dict[str, list[str]] = {}
        for p in d.glob("*.json") if d.is_dir() else ():
            if p.name.count(".") == 1 and not p.name.startswith("_"):
                mains.setdefault(p.stem.split("_")[0], []).append(p.stem.split("_", 1)[1])
        bad, many = [], [b for b, hs in mains.items() if len(hs) > 1]
        for book, hs in mains.items():
            src = next(iter(usj.glob(f"*-{book}.json")), None)
            if src is None:
                bad.append(f"{book} (no ingested text)")
                continue
            st = src.stat()
            key = f"{src}|{st.st_size}|{st.st_mtime_ns}|t{tf.TOKENIZER_VERSION}.f{tf.TEXT_FP_VERSION}"   # same file, new tokenizer = new hash
            if key not in cache:
                cache[key] = tf.book_file_hash(src)
            if cache[key] not in hs:
                bad.append(f"{book}_{hs[0]} (text says {cache[key]})")
        if many:
            why.append(f"{label} edition {ed} has several files for {sorted(many)[:3]}")
        if bad:
            why.append(f"{label} edition {ed} has book files not named with their text fingerprint: {bad[:3]}")
    return why


def ready_report(isos: list[str], ledger: dict, busy: set[str], lex: dict, comp: dict, allow_stale: bool) -> tuple[list[str], dict[str, list[str]]]:
    """(ready languages, {language: reasons}) from the same preflight a push uses — one definition of "safe to publish"."""
    ready, blocked = [], {}
    for iso in isos:
        why = preflight(iso, ledger, busy, lex, comp, allow_stale)
        (blocked.__setitem__(iso, why) if why else ready.append(iso))
    return ready, blocked


def language_map_layers(iso: str, repo: Path = REPO, target: str = "compact-alignments") -> dict[str, Path]:
    """{"<dataset>/<layer id>": layer folder} for the full-align layers of `iso` whose edition has NO edition folder in `target`
    (compact-alignments or part-alignments) and that pass the publish gate (fullalign_publish.json): the extra lines of the target's
    language map (text_fingerprint.update_language_map). part-alignments since 2026-12-09 (bibel.wiki: drop compact entirely)."""
    comp_root = repo / "publish" / target
    comp = json.loads((comp_root / "manifest.json").read_text(encoding="utf-8"))["languages"]
    tag_of = {ed: info.get("tag", ed) for e in comp.values() for ed, info in e.get("editions", {}).items()}
    cfg = json.loads((repo / FA_PUBLISH.relative_to(REPO)).read_text(encoding="utf-8"))
    out = {}
    for name, (hf_repo, kind) in DATASETS.items():
        mf = repo / "publish" / name / "manifest.json"
        if kind != "fullalign" or not mf.exists():
            continue
        local = json.loads(mf.read_text(encoding="utf-8"))
        held = unpublishable_layers(local, cfg, tag_of, repo)
        for lid, info in local.get("languages", {}).get(iso, {}).get("layers", {}).items():
            ldir = repo / "publish" / name / iso[0] / iso / lid
            if lid not in held and not (comp_root / iso[0] / iso / (info.get("edition") or lid.split("+")[0])).is_dir() \
                    and (ldir / tf.MAP_NAME).is_file():
                out[f"{hf_repo.split('/', 1)[1]}/{lid}"] = ldir
    return out


def refresh_language_maps(isos: list[str], repo: Path = REPO, target: str = "compact-alignments") -> int:
    """Rewrite the target's (compact-alignments or part-alignments) per-language _fingerprints.txt for `isos` with exactly the
    layer-only editions that may be published now (a layer that becomes held disappears from the map). Returns the number of layer
    lines written."""
    n = 0
    for iso in isos:
        lang_dir = repo / "publish" / target / iso[0] / iso
        if lang_dir.is_dir():
            layers = language_map_layers(iso, repo, target)
            tf.update_language_map(lang_dir, layers)
            n += sum(len(tf.read_map(d)) for d in layers.values())
    return n


EDITIONS_NAME = "_editions.json"


def editions_file(entry: dict) -> dict:
    """{edition: {verse_map, tokenizer_version, index, description}} of one part-alignments language entry: what a client needs to read an edition
    without the whole manifest (bibel.wiki 2026-12-09). index = the folder of the edition's parts index (`_index` unless the entry names
    another, e.g. `_index-heb_scg`); verse_map None when the edition has none."""
    return {ed: {"verse_map": v.get("verse_map"), "tokenizer_version": v.get("tokenizer_version"), "index": v.get("index", "_index"),
                 **({"description": v["description"]} if v.get("description") else {})}
            for ed, v in sorted(entry.get("editions", {}).items())}


def write_editions_files(local_root: Path, local: dict, isos: list[str]) -> int:
    """Write <i>/<iso>/_editions.json for `isos` from `local` (the manifest as it will be published, held editions dropped); only when
    the content changes (the push cache then skips it). Returns the number of files written."""
    n = 0
    for iso in isos:
        e = local.get("languages", {}).get(iso)
        d = local_root / iso[0] / iso
        if not e or not d.is_dir():
            continue
        text = json.dumps(editions_file(e), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        f = d / EDITIONS_NAME
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            tmp = d / f".{EDITIONS_NAME}.{os.getpid()}.tmp"
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, f)
            n += 1
    return n


VERSES_DIR = "verses"
PARTS_SUFFIX = "_parts.json"


def write_index_files(local_root: Path, local: dict, isos: list[str]) -> int:
    """Write, for every index folder the `isos`' editions use, each book's published index pair from the builder's <BOOK>_parts.json
    (lexeme_aligner.index_split: <BOOK>.json = tokens + each unit's token; <BOOK>_units.json = each unit's kind, text and, for a joined
    token only, its id). Only files whose content changed are written. Returns the number written."""
    from lexeme_aligner.index_split import SUFFIX_UNITS, join, split
    folders = {"_index"} | {v.get("index", "_index") for i in isos for v in local.get("languages", {}).get(i, {}).get("editions", {}).values()}
    n = 0
    for folder in sorted(folders):
        for ip in sorted((local_root / folder).glob(f"*{PARTS_SUFFIX}")):
            index = json.loads(ip.read_text(encoding="utf-8")); base, units = split(index)
            assert join(base, units) == index, ip
            book = ip.name.removesuffix(PARTS_SUFFIX)
            for f, doc in ((ip.with_name(f"{book}.json"), base), (ip.with_name(f"{book}{SUFFIX_UNITS}"), units)):
                text = json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"
                if not f.exists() or f.read_text(encoding="utf-8") != text:
                    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp"); tmp.write_text(text, encoding="utf-8"); os.replace(tmp, f); n += 1
    return n


def verse_label_files(local_root: Path, local: dict, isos: list[str]) -> dict[Path, str]:
    """{path: text} of the verse-label files the `isos`' editions use (bibel.wiki 2026-12-09, owner's yes): for each pair (index folder,
    verse map) of an edition, <index folder>/verses/<verse map without .json>/<BOOK>.json = the edition's own verse label ("C:V", or
    "C:title" for a Psalm superscription the edition leaves unnumbered) of every line of that book's parts index, in the index's order.
    A reader keys the links by the edition's own verses without applying the map. Shared by every edition with the same map."""
    pairs = {(v.get("index", "_index"), v["verse_map"]) for i in isos for v in local.get("languages", {}).get(i, {}).get("editions", {}).values()
             if v.get("verse_map")}
    out: dict[Path, str] = {}
    for folder, vm_name in sorted(pairs):
        vm_file, idx_dir = local_root / "_index" / vm_name, local_root / folder
        if not vm_file.is_file() or not idx_dir.is_dir():
            continue
        vm = json.loads(vm_file.read_text(encoding="utf-8"))["map"]
        for ip in sorted(idx_dir.glob("*_parts.json")):
            keys = list(json.loads(ip.read_text(encoding="utf-8")))
            labels = [vm.get(k, k).split(" ", 1)[1] for k in keys]
            out[idx_dir / VERSES_DIR / vm_name.removesuffix(".json") / f"{ip.name.removesuffix('_parts.json')}.json"] = \
                json.dumps(labels, ensure_ascii=False, separators=(",", ":")) + "\n"
    return out


def write_verse_labels(local_root: Path, local: dict, isos: list[str]) -> int:
    """Write the verse-label files (verse_label_files) whose content changed. Returns the number written."""
    n = 0
    for f, text in verse_label_files(local_root, local, isos).items():
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, f)
            n += 1
    return n


def publish_dataset(name: str, isos: list[str], push: bool, chunk: int, scratch: Path, schema_change: bool = False,
                    carry_numbering: bool = False) -> dict:
    from lexeme_aligner.hf_bulk_publish import publish_chunked
    repo, kind = DATASETS[name]
    if kind == "compact":
        print(f"[publish_safe] {name}: language maps refreshed ({refresh_language_maps(isos)} full-alignment-only line(s))", file=sys.stderr)
    if kind == "parts":
        print(f"[publish_safe] {name}: language maps refreshed ({refresh_language_maps(isos, target=name)} full-alignment-only line(s))",
              file=sys.stderr)
    local_root = REPO / "publish" / name
    local = json.loads((local_root / "manifest.json").read_text(encoding="utf-8"))
    local, why = publishable(name, local_root, local)          # full-align / part-alignments LLM layers that must stay local
    for lid, w in sorted(why.items()):
        print(f"[publish_safe] {name}: NOT published {lid} — {w} ({FA_PUBLISH.name})", file=sys.stderr)
    held = set(why)
    isos = [i for i in isos if i in local.get("languages", {})]
    if kind == "parts":                                        # a plain-language description per edition (owner 2026-12-11)
        from lexeme_aligner.edition_description import add_descriptions
        print(f"[publish_safe] {name}: {add_descriptions(local)} edition description(s) set", file=sys.stderr)
        print(f"[publish_safe] {name}: {write_editions_files(local_root, local, isos)} {EDITIONS_NAME} file(s) written", file=sys.stderr)
        print(f"[publish_safe] {name}: {write_verse_labels(local_root, local, isos)} verse-label file(s) written", file=sys.stderr)
        print(f"[publish_safe] {name}: {write_index_files(local_root, local, isos)} index file(s) written", file=sys.stderr)
    if not isos:
        print(f"[publish_safe] {name}: none of the selected languages has a local entry — nothing to do", file=sys.stderr)
        return {"dataset": name, "pushed": []}
    if kind == "tables" and (left := sorted(set(local["languages"]) - set(isos))):
        raise SystemExit(f"[publish_safe] {name}: REFUSING a partial publish — its shared files (editions.tsv, family/) hold every "
                         f"language's rows; {len(left)} local language(s) are not in this publish or did not pass preflight (e.g. {left[:8]})")
    create = False
    if kind in ("fullalign", "parts", "tables"):
        from huggingface_hub import HfApi
        api = HfApi()                                          # a repo created empty beforehand (to set it public) has no manifest yet
        create = not api.repo_exists(repo, repo_type="dataset") or not api.file_exists(repo, "manifest.json", repo_type="dataset")
    if create:                                                 # a dataset that does not exist yet: the first publish
        hf = {"languages": {}}
        print(f"[publish_safe] {name}: {repo} does not exist yet — first publish{' (the repo is created)' if push else ''}", file=sys.stderr)
    else:
        hf = hf_manifest(repo, scratch / name)
    conflict = schema_conflict(hf, local, kind) if hf.get("languages") else None
    scope = schema_change_scope(hf, local, isos) if conflict and schema_change else None
    if conflict and (not schema_change or scope):
        raise SystemExit(f"[publish_safe] {name}: REFUSING a partial publish — {conflict}. A schema change must go out for ALL languages "
                         f"at once (--schema-change {name}, every language ready){': ' + scope if scope else ''}.")
    merged = merge_manifest(hf, local, isos)
    merged.update(merged_top_level(hf, local, kind))
    if kind == "tables":                                       # whole-dataset publishes only: the top level is local's
        merged.update({k: v for k, v in local.items() if k != "languages"})
    if conflict:                                               # whole-dataset schema change: the top level is local's
        merged.update({k: v for k, v in local.items() if k != "languages"})
        print(f"[publish_safe] {name}: SCHEMA CHANGE — {conflict}; all {len(isos)} languages go out together", file=sys.stderr)
    if carry_numbering and kind == "parts":                    # the verse numbering of the languages that are not in this publish
        got = carry_entry_keys(merged, local, isos)
        print(f"[publish_safe] {name}: verse numbering carried to {got['carried']} edition entr(ies) of other languages; "
              f"{len(got['left'])} left as they are {dict(list(got['left'].items())[:5])}", file=sys.stderr)
    stage = STAGING / name
    rel = selected_files(name, kind, isos, local_root, held)
    stage_links(local_root, stage, rel)
    (stage / "manifest.json").write_text(json.dumps(merged, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    files = sorted(set(rel) | {"manifest.json"})
    new = [i for i in isos if i not in hf.get("languages", {})]
    print(f"[publish_safe] {name} -> {repo}: {len(isos)} language(s) ({len(new)} new to HF), {len(files)} file(s); the HF manifest keeps "
          f"{len(hf['languages']) - len(isos) + len(new)} other entries untouched", file=sys.stderr)
    publish_chunked(stage, repo, files, create=create, dry_run=not push, chunk_size=chunk, label=name, detect_deletions=False)
    result = {"dataset": name, "pushed": isos if push else [], "files": len(files)}
    if push:
        after = hf_manifest(repo, scratch / f"{name}-after")
        bad = [i for i in isos if after["languages"].get(i) != local["languages"][i]]
        moved = [i for i in hf["languages"] if i not in isos and after["languages"].get(i) != merged["languages"][i]]
        if kind == "partition":
            from huggingface_hub import HfApi
            infos = paths_info_batched(HfApi(), repo, [f"iso={i}/data.parquet" for i in isos])
            for i in isos:
                info = infos.get(f"iso={i}/data.parquet")
                if info is None:
                    bad.append(f"{i} (partition missing on HF)")
                    continue
                sha = getattr(getattr(info, "lfs", None), "sha256", None)
                if sha and sha != sha256_file(local_root / f"iso={i}/data.parquet"):
                    bad.append(f"{i} (partition sha differs on HF)")
        if kind in ("fullalign", "parts", "tables"):           # every pushed file present with the local byte size
            from huggingface_hub import HfApi
            infos = paths_info_batched(HfApi(), repo, [f for f in files if f != "manifest.json"], batch=200)
            bad += [f for f in files if f != "manifest.json" and (f not in infos or getattr(infos[f], "size", None) != (stage / f).stat().st_size)]
        result.update(verified=not bad and not moved, entry_mismatch=bad, other_entries_changed=moved)
        print(f"[publish_safe] {name}: VERIFY {'OK' if not bad and not moved else 'FAILED'} — mismatching {bad[:5]}, other entries changed {moved[:5]}",
              file=sys.stderr)
        if result["verified"]:                                 # what HF now holds, per language (published.json, not uploaded)
            rev = hf_revision(repo)
            write_stamps(local_root, repo, rev, time.strftime("%Y-%m-%d"), {i: local["languages"][i] for i in isos})
            result["revision"] = rev
            print(f"[publish_safe] {name}: stamped {len(isos)} language(s) at {rev[:12]} ({local_root.name}/{STAMPS_NAME})", file=sys.stderr)
    return result


def layer_files(isos: list[str], layer: str, local_root: Path, dataset: str = "compact-alignments") -> list[str]:
    """Every `<BOOK>_<hash>.<layer>.json` of the selected languages, plus the layer's per-edition files (`names`: the meta repo's _layer.json and
    _fingerprints.txt), relative to the dataset root."""
    spec = compact_layers.LAYERS_OF[dataset][layer]
    pats = [f"*{spec['suffix']}", *spec.get("names", ())]
    return sorted({str(p.relative_to(local_root)) for i in isos for pat in pats for p in (local_root / i[0] / i).rglob(pat)})


def forget_pushed(stage: Path, repo: str, paths: list[str]) -> int:
    """Drop `paths` from the push cache (`.publish_state.json`) of a staging root, so the next run uploads them again. Needed when HF turns out to hold
    something other than what the cache believes (e.g. a file restored out of band, 2026-10-03): without this the cache keeps saying "already pushed"
    and a re-run would skip the very files that failed verification."""
    sf = Path(stage) / ".publish_state.json"
    if not sf.exists():
        return 0
    state = json.loads(sf.read_text(encoding="utf-8"))
    entries = state.get(repo, {})
    n = sum(1 for p in paths if entries.pop(p, None) is not None)
    if n:
        tmp = sf.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, sf)
    return n


def publish_layer(layer: str, isos: list[str], push: bool, chunk: int, dataset: str = "compact-alignments") -> dict:
    """Push one sidecar layer of the selected languages to its own repo (same relative paths as the main repo). No manifest to merge: the repo
    holds only the sidecars plus its README. Verify = every pushed file exists on HF with the local byte size (batched, rate-limit safe)."""
    from lexeme_aligner.hf_bulk_publish import publish_chunked
    repo = compact_layers.LAYERS_OF[dataset][layer]["repo"]
    local_root = REPO / "publish" / dataset
    rel = layer_files(isos, layer, local_root, dataset)
    if dataset == "part-alignments":
        held = set(_parts_held(local_root))
        rel = [f for f in rel if Path(f).parts[2] not in held]
    name = f"{dataset}-{layer}"
    if not rel:
        print(f"[publish_safe] {name}: no {layer} files for the selected languages", file=sys.stderr)
        return {"dataset": name, "pushed": [], "files": 0, "verified": True, "entry_mismatch": [], "other_entries_changed": []}
    stage, files = compact_layers.stage_layer(local_root, layer, rel, dataset=dataset)
    print(f"[publish_safe] {name} -> {repo}: {len(isos)} language(s), {len(files)} file(s)", file=sys.stderr)
    publish_chunked(stage, repo, files, create=True, dry_run=not push, chunk_size=chunk, label=name, detect_deletions=False)
    result = {"dataset": name, "pushed": isos if push else [], "files": len(files)}
    if push:
        from huggingface_hub import HfApi
        infos = paths_info_batched(HfApi(), repo, files, batch=200)
        bad = [f for f in files if f not in infos or getattr(infos[f], "size", None) != (stage / f).stat().st_size]
        if bad:
            forget = forget_pushed(stage, repo, bad)
            print(f"[publish_safe] {name}: {len(bad)} file(s) failed verification — forgot {forget} cache entr(ies); re-run the same command to upload them",
                  file=sys.stderr)
        result.update(verified=not bad, entry_mismatch=bad[:50], mismatch_count=len(bad), other_entries_changed=[])
        if not bad:                                            # the sidecar repo's revision, beside the main dataset's stamps
            rev = hf_revision(repo)
            write_stamps(local_root, repo, rev, time.strftime("%Y-%m-%d"), {i: None for i in isos}, layer=layer)
            result["revision"] = rev
        print(f"[publish_safe] {name}: VERIFY {'OK' if not bad else 'FAILED'} — {len(files) - len(bad)}/{len(files)} files present with the right size"
              f"{'; first problems ' + str(bad[:5]) if bad else ''}", file=sys.stderr)
    return result


def tag_repo(repo: str, tag: str, push: bool, ok_: bool = True) -> dict:
    """Tag the repo's current state (clients pin a tag, not a commit). Only after a verified push; an existing tag is never moved
    (2026-10-26, the same rule as alignments_by_id.publish)."""
    if not push:
        print(f"[publish_safe] dry run: would tag {repo} as {tag}", file=sys.stderr)
        return {"tag": tag, "repo": repo, "tagged": False}
    if not ok_:
        print(f"[publish_safe] {repo}: verification failed, NOT tagged", file=sys.stderr)
        return {"tag": tag, "repo": repo, "tagged": False, "verified": False}
    from huggingface_hub import HfApi
    api = HfApi()
    if tag in {t.name for t in api.list_repo_refs(repo, repo_type="dataset").tags}:
        print(f"[publish_safe] {repo}: tag {tag} already exists; tags are never moved, choose a new one", file=sys.stderr)
        return {"tag": tag, "repo": repo, "tagged": False, "verified": False}
    api.create_tag(repo, tag=tag, repo_type="dataset", tag_message=f"{repo.split('/')[-1]} {tag}")
    print(f"[publish_safe] tagged {repo} {tag}", file=sys.stderr)
    return {"tag": tag, "repo": repo, "tagged": True}


def print_drift(names: list[str] | None = None) -> int:
    for name in names or list(DATASETS):
        local_root = REPO / "publish" / name
        fp = local_root / "manifest.json"
        if not fp.exists():
            continue
        local, _held = publishable(name, local_root, json.loads(fp.read_text(encoding="utf-8")))
        stamps = read_stamps(local_root)
        d = drift(local, stamps)
        frozen = f"  [{FROZEN[name].split(',')[0]}]" if name in FROZEN else ""
        print(f"{name:26} in step {len(d['in_step']):5d}  ahead {len(d['ahead']):5d}  never stamped {len(d['never']):5d}{frozen}")
        if d["ahead"]:
            print(f"{'':26} ahead: {' '.join(d['ahead'][:20])}{' ...' if len(d['ahead']) > 20 else ''}")
        for layer, box in sorted(stamps.get("layers", {}).items()):
            revs = sorted({v["revision"][:12] for v in box.get("languages", {}).values()})
            print(f"{'':26} layer {layer}: {len(box.get('languages', {}))} language(s) stamped, revisions {revs[-3:]}")
    return 0


def seed_stamps(names: list[str]) -> int:
    scratch = REPO / "pipeline/work/publish-scratch"
    for name in names:
        repo, _kind = DATASETS[name]
        local_root = REPO / "publish" / name
        local, _held = publishable(name, local_root, json.loads((local_root / "manifest.json").read_text(encoding="utf-8")))
        hf = hf_manifest(repo, scratch / f"{name}-seed")
        rev = hf_revision(repo)
        same = {i: e for i, e in local.get("languages", {}).items() if hf.get("languages", {}).get(i) == e}
        if same:
            write_stamps(local_root, repo, rev, time.strftime("%Y-%m-%d"), same, seeded=True)
        print(f"[publish_safe] {name}: {len(same)} of {len(local.get('languages', {}))} local entries equal HF at {rev[:12]} -> stamped "
              f"(seeded); {len(local.get('languages', {})) - len(same)} differ or are not on HF", file=sys.stderr)
    return 0


def push_descriptions(push: bool, chunk: int) -> int:
    """--descriptions-only: HF's own part-alignments manifest + `description` per edition, and <i>/<iso>/_editions.json for every language
    from it. Every edition entry must stay equal to HF's but for `description` (checked); a fresh staging folder each time."""
    import copy, time
    from lexeme_aligner.edition_description import add_descriptions
    from lexeme_aligner.hf_bulk_publish import publish_chunked
    repo = DATASETS["part-alignments"][0]
    hf = hf_manifest(repo, REPO / "pipeline/work/publish-scratch/descriptions")
    new = copy.deepcopy(hf); n = add_descriptions(new)
    for iso, lang in hf["languages"].items():                   # nothing but the description may differ
        for ed, e in lang["editions"].items():
            assert {k: v for k, v in new["languages"][iso]["editions"][ed].items() if k != "description"} == \
                   {k: v for k, v in e.items() if k != "description"}, (iso, ed)
        assert set(new["languages"][iso]) == set(lang), iso
    stage = STAGING / f"part-alignments-descriptions-{time.strftime('%Y%m%d-%H%M%S')}"
    stage.mkdir(parents=True, exist_ok=False)
    (stage / "manifest.json").write_text(json.dumps(new, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    files = ["manifest.json"]
    for iso, e in sorted(new["languages"].items()):
        d = stage / iso[0] / iso; d.mkdir(parents=True, exist_ok=True)
        (d / EDITIONS_NAME).write_text(json.dumps(editions_file(e), indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        files.append(f"{iso[0]}/{iso}/{EDITIONS_NAME}")
    print(f"[publish_safe] descriptions: {n} edition description(s) set on HF's manifest; {len(files)} file(s) staged in {stage}",
          file=sys.stderr)
    publish_chunked(stage, repo, files, create=False, dry_run=not push, chunk_size=chunk, label="part-alignments descriptions",
                    detect_deletions=False)
    print(f"[publish_safe] descriptions: {'PUSHED' if push else 'dry run only — nothing pushed (add --push)'}", file=sys.stderr)
    return 0


def main() -> int:
    from lexeme_aligner.hf_bulk_publish import install_timeout
    install_timeout()                       # every HF call of this run (manifest download, preflight, verify), not only the commits
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso", default="", help="comma-separated languages")
    ap.add_argument("--ready-file", type=Path, help="JSON list of languages (e.g. pipeline/work/logs/publish_ready_latest.json)")
    ap.add_argument("--datasets", default=",".join(DEFAULT))
    ap.add_argument("--include-mwe", action="store_true", help="also publish aligned_mwe (schema guard still applies)")
    ap.add_argument("--carry-numbering", action="store_true",
                    help="part-alignments: also give the edition entries of the languages NOT in this publish their verse numbering keys "
                         "(versification, versification_nt, versification_ot, verse_map) from the local manifest, where the entry on "
                         "Hugging Face is of the same text (same tag and book files); additive, no file of those languages is touched")
    ap.add_argument("--schema-change", default="", metavar="DATASET",
                    help="allow a schema change for this one dataset; refused unless every language on HF and local is in the publish")
    ap.add_argument("--allow-stale", action="store_true", help="also publish languages unchanged since 14 Sept")
    ap.add_argument("--push", action="store_true", help="actually publish (default is a dry run)")
    ap.add_argument("--allow-frozen", default="", metavar="DATASET", help="publish this FROZEN dataset anyway (see FROZEN)")
    ap.add_argument("--tag", help="after a verified push, tag each pushed dataset's repo (e.g. v1.0); an existing tag is never moved")
    ap.add_argument("--list-ready", action="store_true",
                    help="no publishing: run the preflight over EVERY language in the local manifest, print why the others are blocked and "
                         "write the ready list to --ready-out")
    ap.add_argument("--ready-out", type=Path, default=REPO / "pipeline/work/logs/publish_ready_latest.json")
    ap.add_argument("--chunk-size", type=int, default=int(os.environ.get("ALIGNER_HF_CHUNK_SIZE", "200")))
    ap.add_argument("--drift", action="store_true",
                    help="no publishing, no network: per dataset with a local manifest, which languages are in step with what was "
                         "pushed (published.json), ahead of it (built, not pushed) or never stamped")
    ap.add_argument("--seed-stamps", action="store_true",
                    help="no publishing: read each --datasets repo's manifest on HF and stamp (published.json, `seeded`) the languages "
                         "whose local entry equals it; for datasets pushed before the stamps existed")
    ap.add_argument("--descriptions-only", action="store_true",
                    help="part-alignments only: take the manifest ON HUGGING FACE, set every edition's plain-language `description` "
                         "(lexeme_aligner.edition_description) and upload that manifest and every language's _editions.json made from it; "
                         "no other file, no entry changed otherwise (owner 2026-12-11). Dry run unless --push")
    args = ap.parse_args()
    if args.descriptions_only:
        return push_descriptions(args.push, args.chunk_size)
    if args.drift:
        return print_drift()
    if args.seed_stamps:
        return seed_stamps([n.strip() for n in args.datasets.split(",") if n.strip()])
    if args.list_ready:
        ledger = json.loads((REPO / "config/pipeline_decisions.json").read_text())
        busy = running_isos(subprocess.run(["ps", "-eo", "cmd"], capture_output=True, text=True).stdout)
        lex = json.loads((REPO / "publish/lexeme-alignments/manifest.json").read_text())
        comp = edition_registry.load(REPO / "publish/part-alignments/manifest.json")
        ready, blocked = ready_report(sorted(lex.get("languages", {})), ledger, busy, lex, comp, args.allow_stale)
        args.ready_out.parent.mkdir(parents=True, exist_ok=True)
        args.ready_out.write_text(json.dumps(ready), encoding="utf-8")
        reasons: dict[str, list[str]] = {}
        for iso, why in blocked.items():
            reasons.setdefault(why[0].split(" for edition")[0].split(" but the manifest")[0][:60], []).append(iso)
        print(f"[publish_safe] {len(ready)} of {len(lex.get('languages', {}))} languages are ready -> {args.ready_out}", file=sys.stderr)
        for why, who in sorted(reasons.items(), key=lambda kv: -len(kv[1])):
            print(f"   {len(who):5d}  {why}  {who[:6]}{' ...' if len(who) > 6 else ''}", file=sys.stderr)
        return 0
    isos = [i.strip() for i in args.iso.split(",") if i.strip()]
    if args.ready_file:
        isos += json.loads(args.ready_file.read_text())
    isos = sorted(set(isos))
    names = [n.strip() for n in args.datasets.split(",") if n.strip()]
    if args.include_mwe and "aligned_mwe" not in names:
        names.append("aligned_mwe")
    unknown = [n for n in names if n not in DATASETS]
    if unknown or not isos:
        ap.error(f"unknown dataset(s) {unknown}" if unknown else "no languages selected")
    frozen = [n for n in names if n in FROZEN and n != args.allow_frozen]
    if frozen:
        ap.error("; ".join(f"{n} is {FROZEN[n]}" for n in frozen) + " (or --allow-frozen DATASET)")

    ledger = json.loads((REPO / "config/pipeline_decisions.json").read_text())
    busy = running_isos(subprocess.run(["ps", "-eo", "cmd"], capture_output=True, text=True).stdout)
    lex = json.loads((REPO / "publish/lexeme-alignments/manifest.json").read_text())
    comp = edition_registry.load(REPO / "publish/part-alignments/manifest.json")    # the published editions (compact until 2026-12-03)
    pa_fp = REPO / "publish/part-alignments/manifest.json"
    pa = json.loads(pa_fp.read_text()) if "part-alignments" in names and pa_fp.exists() else None
    ok, skipped = [], {}
    for iso in isos:
        why = preflight(iso, ledger, busy, lex, comp, args.allow_stale, pa, compact="compact-alignments" in names)
        (skipped.__setitem__(iso, why) if why else ok.append(iso))
    print(f"[publish_safe] {len(isos)} requested -> {len(ok)} pass preflight, {len(skipped)} left out", file=sys.stderr)
    for iso, why in list(skipped.items())[:15]:
        print(f"   left out {iso}: {'; '.join(why)}", file=sys.stderr)
    if len(skipped) > 15:
        print(f"   ... and {len(skipped) - 15} more (see the log file)", file=sys.stderr)
    if not ok:
        return 1
    scratch = REPO / "pipeline/work/publish-scratch"
    synced = sync_ledger([REPO / "publish" / n for n in names if n not in NO_LEDGER])
    if synced:
        print(f"[publish_safe] refreshed the shipped ledger copy from config/pipeline_decisions.json in: {[p.name for p in synced]}", file=sys.stderr)
    if "compact-alignments" in names and (js := sync_js()):
        print(f"[publish_safe] refreshed {js} from the vendored bibles verse-text JS", file=sys.stderr)
    results = [publish_dataset(n, ok, args.push, args.chunk_size, scratch, schema_change=(n == args.schema_change),
                               carry_numbering=args.carry_numbering) for n in names]
    for ds in ("compact-alignments", "part-alignments"):       # the two optional sidecar layers live in their own repos
        if ds in names:
            results += [publish_layer(layer, ok, args.push, args.chunk_size, ds) for layer in compact_layers.LAYERS_OF[ds]]
    if args.tag:
        results += [tag_repo(DATASETS[r["dataset"]][0], args.tag, args.push, ok_=r.get("verified", True)) for r in results
                    if r.get("dataset") in DATASETS]
    log = REPO / f"pipeline/work/logs/publish_safe_{time.strftime('%Y%m%d_%H%M%S')}.json"
    log.write_text(json.dumps({"pushed": args.push, "languages": ok, "left_out": skipped, "results": results}, indent=1), encoding="utf-8")
    print(f"[publish_safe] {'PUSHED' if args.push else 'dry run only — nothing pushed (add --push)'}; log {log.relative_to(REPO)}", file=sys.stderr)
    return 0 if all(r.get("verified", True) for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
