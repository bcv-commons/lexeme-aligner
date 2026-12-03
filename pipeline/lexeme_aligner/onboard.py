"""Single-language onboarding driver — ingest EVERY available edition of one language, align each,
and export one pooled `lexeme-alignments/iso=<iso>/` partition. Stops at export; publishing is a
separate, deliberate step (never run automatically here).

    python3 -m lexeme_aligner.onboard --iso ceb --lang-name Cebuano

Design (per project convention, see CLAUDE.local.md/advanced-docs/DATA.md):
- **One language per invocation** — this is NOT a batch-all-2000 walker. Call it once per language
  you decide to bring in.
- **Whole Bible** — every edition is aligned with `run_pilot --all` (OT+NT in one pass; a missing
  testament for an NT-only or OT-only edition is skipped with a warning, not an error).
- **Pool ALL DISTINCT (not just fetchable) editions by default.** Absent an entry in
  `data/language_editions.json`, every fetchable edition the catalog knows about
  (`catalog_source.all_versions()`) is a candidate, but "distinct" isn't the same as "independent":
  same-text duplicates (`same_text_as` — the same translation hosted by two providers) are always
  merged, and — same rule applied by hand for `spa`/`por`/`eng`/`fra`, now the DEFAULT for every
  other language too — a pair classified `dialect_variant`/`orthography_convention`/`near_identical`
  (a near-duplicate REVISION of the same base translation, e.g. two hosted copies of the same Union
  Version) has one side dropped, deterministically, so it doesn't silently double-weight that
  translation family's readings in the pooled vote/share statistics (see `_drop_near_duplicates()`).
  Only genuinely `distinct_translation`/unclassified editions survive by default. A
  `data/language_editions.json` entry RESTRICTS to a hand-picked list instead (bypasses this
  filtering entirely — the list is taken as given) — see that file's `_doc` for the shape.
- **`data/language_exclusions.json` is checked first** — a fully-excluded language (`testament: all`)
  aborts immediately; a partially-excluded one (e.g. `heb`/`ot`) narrows the align scope to the
  remaining testament for every edition.
- **Stops at export.** No `--publish` is ever passed to `export_lex` — that stays a separate,
  deliberate command the user runs by hand once they've reviewed the result.
- **A pooled edition failing to ingest is logged and skipped, not fatal** — the rest of the language
  still onboards (e.g. a broken fileset on one DBT edition shouldn't sink five others that ingested
  fine). The PRIMARY edition failing DOES abort the language — there's no sensible anchor fallback.
- **`--lang-name` is a sanity check, not the source of truth.** Each adapter's pin now carries the
  *source's own* language name (PKF manifest's `nm`, helloAO's `languageEnglishName`, DBP's
  `language`) — that's what actually gets used, picked by source PRIORITY (pkf > helloao > dbt) when
  pooled editions disagree. If `--lang-name` was also given and it doesn't match (case-insensitive),
  a warning prints showing both, but the source-derived name still wins — never an error, and never
  the user-typed value overriding a name the source itself provided. `--lang-name` only supplies the
  final name outright when NO edition's pin carried one at all.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from lexeme_aligner.catalog_source import PRIORITY, all_versions

_EXCLUSIONS = Path("config/language_exclusions.json")
_EDITIONS_CONFIG = Path("config/language_editions.json")


def _run(mod: str, *args: object, env: dict) -> None:
    cmd = [sys.executable, "-m", f"lexeme_aligner.{mod}", *map(str, args)]
    print(f"\n\033[1m▶ {mod}\033[0m {' '.join(map(str, args))}", file=sys.stderr)
    try:
        subprocess.run(cmd, check=True, env=env)
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"[onboard] stage '{mod}' failed (exit {e.returncode}) — aborting")


def _run_soft(mod: str, *args: object, env: dict) -> bool:
    """Like _run, but returns False instead of raising — for a POOLED (non-primary) edition's
    ingest, where one bad edition (a broken fileset, a transient 404, ...) shouldn't sink every
    other edition that already ingested fine."""
    cmd = [sys.executable, "-m", f"lexeme_aligner.{mod}", *map(str, args)]
    print(f"\n\033[1m▶ {mod}\033[0m {' '.join(map(str, args))}", file=sys.stderr)
    result = subprocess.run(cmd, env=env)
    if result.returncode != 0:
        print(f"[onboard] WARNING: '{mod}' failed (exit {result.returncode}) for a pooled edition — "
              f"skipping it, continuing with the rest.", file=sys.stderr)
        return False
    return True


def allowed_testaments(iso: str, path: Path = _EXCLUSIONS) -> set[str]:
    """{'nt','ot'} minus whatever data/language_exclusions.json excludes for this iso. Empty ==
    fully excluded (caller should abort)."""
    allowed = {"nt", "ot"}
    if not path.exists():
        return allowed
    doc = json.loads(path.read_text(encoding="utf-8"))
    for rule in doc.get("exclude", []):
        if rule.get("iso") != iso:
            continue
        if rule.get("testament") == "all":
            return set()
        allowed.discard(rule.get("testament"))
    return allowed


def editions_for(iso: str, testaments: set[str], config_path: Path = _EDITIONS_CONFIG) -> list[dict]:
    """`_pool_editions` minus every edition `config/takedown.json` withdraws entirely (withdraw = "edition"), so a rebuild cannot
    bring a taken-down edition back."""
    from lexeme_aligner import takedown
    gone = takedown.withdrawn_slugs()
    eds = _pool_editions(iso, testaments, config_path)
    return [e for e in eds if takedown.slug(_tag(iso, e["edition_code"], False)) not in gone] if gone else eds


def _pool_editions(iso: str, testaments: set[str], config_path: Path = _EDITIONS_CONFIG) -> list[dict]:
    """The list of {source, param, edition_code} to ingest for this language: either the
    data/language_editions.json restriction, or (default) every distinct fetchable edition the
    catalog knows about, pooled. Scoped to `testaments` (post-exclusion)."""
    if config_path.exists():
        doc = json.loads(config_path.read_text(encoding="utf-8"))
        entry = doc.get("editions", {}).get(iso)
        if entry:
            return entry["list"] if isinstance(entry, dict) else entry

    # NT and OT can disagree on whether an edition is a same-text GROUP MEMBER (`same_text_as` set)
    # or stands alone (`same_text_as` None) for the very same edition — live-verified on ind:
    # helloAO's ind_obo == pkf's INDPKF is flagged on NT but ind_obo looks standalone on OT. Deciding
    # canonicality from a single testament (whichever the set iterates first — non-deterministic,
    # str hash randomization) would let a real duplicate slip through as its own separate entry. So:
    # first pass, collect every raw record; an edition counts as a group MEMBER (deferred, not
    # canonical) if EITHER testament ever pointed it at something — a positive "this is a duplicate"
    # signal from one testament wins over silence on the other.
    records: list[dict] = []
    coverage: dict[str, set[str]] = {}     # own_key -> testaments this edition is fetchable for
    for testament in sorted(testaments):   # sorted: deterministic regardless of set iteration order
        for v in all_versions(iso, testament):
            if v["fetchable"]:
                records.append(v)
                coverage.setdefault(f"{v['source']}:{v['edition_code']}", set()).add(testament)
    points_at: dict[str, str] = {}   # own_key -> same_text_as, first non-None across either testament
    for v in records:
        own_key = f"{v['source']}:{v['edition_code']}"
        if v.get("same_text_as") is not None:
            points_at.setdefault(own_key, v["same_text_as"])

    # Second pass: every record's own_key is grouped into its catalog "same text" family — the family
    # id is whichever own_key it `points_at` (the group's designated-default id), or itself if it
    # doesn't point anywhere. `classification` (for _drop_near_duplicates, a SEPARATE mechanism for
    # near-duplicate REVISIONS rather than literally-the-same-text groups) is collected per own_key
    # across BOTH testaments — NT and OT can disagree (e.g. NT says distinct_translation, OT says
    # dialect_variant, for the very same edition pair; live-verified on ind's ind_ayt/INDASV) —
    # _drop_near_duplicates() treats a pair as redundant if EITHER testament flagged it (caution: a
    # real similarity showed up somewhere, even if not corroborated on both sides).
    all_own_keys: dict[str, dict] = {}
    classification: dict[str, list[tuple[str, str]]] = {}
    for v in records:
        own_key = f"{v['source']}:{v['edition_code']}"
        all_own_keys.setdefault(own_key, v)
        if v.get("likely"):
            classification.setdefault(own_key, []).append((v["likely"], v.get("closest")))

    def _family_root(own_key: str) -> str:
        # follow the points_at chain to its ultimate root — NOT always a single hop: live case, hch's
        # dbt:HCHWYI -> helloao:hch_wb2 -> pkf:HCHPKF (hch_wb2 is itself a non-canonical member of a
        # SEPARATE, further group headed by the PKF edition). `seen` guards against a malformed/
        # circular catalog entry looping forever.
        visited = set()
        cur = own_key
        while cur in points_at and cur not in visited:
            visited.add(cur)
            cur = points_at[cur]
        return cur

    families: dict[str, list[str]] = {}
    for own_key in all_own_keys:
        families.setdefault(_family_root(own_key), []).append(own_key)

    # Pick the CANONICAL member of each family by OUR source priority (PKF > helloAO > DBT — see
    # catalog_source.PRIORITY), not by blindly trusting the catalog's own designated-default id: the
    # catalog's classification tells us WHICH records are the same text, not which one we should treat
    # as authoritative to align against. This also subsumes the old "deferred" fallback (a family whose
    # designated-default id was never independently observed in either testament still resolves fine —
    # _priority_pick just runs over whichever members WERE observed) and improves on it: the old
    # fallback took the first-encountered member arbitrarily; this takes the highest-priority one.
    def _priority_pick(members: list[str]) -> str:
        # Coverage first (2026-10-01): members of a same-text family were flagged the same on ONE testament but can
        # differ on the other (bco: PKF BCOPKF is NT-only, its helloAO twin bco_wbt also has the OT). Picking by
        # source priority alone fetched the NT-only copy and the OT was never ingested. Among the members that
        # cover the most testaments, our source priority decides as before.
        best = max(len(coverage.get(m, ())) for m in members)
        members = [m for m in members if len(coverage.get(m, ())) == best] or members
        # Stability (2026-10-07): among members that are the SAME text, keep the edition we already publish, so a catalog reshuffle
        # (a new same-text id, a higher-priority host) does not swap a published edition for an identical copy. An unfetchable
        # member is never in `members` (excluded upstream), so a published edition that went away still gets replaced.
        published = _published_tags(iso)
        kept_already = [m for m in members if _tag(iso, all_own_keys[m]["edition_code"], False) in published]
        members = kept_already or members
        for src in PRIORITY:
            for ok in members:
                if all_own_keys[ok]["source"] == src:
                    return ok
        return members[0]

    seen: dict[str, dict] = {}
    canon_coverage: dict[str, set[str]] = {}
    for family_id, members in families.items():
        canonical = _priority_pick(members)
        rec = all_own_keys[canonical]
        seen[canonical] = {"source": rec["source"], "param": rec["param"], "edition_code": rec["edition_code"]}
        canon_coverage[canonical] = set().union(*(coverage.get(m, set()) for m in members))
    # Two sets (2026-10-07). Every fetchable, distinct edition the catalog lists is ALIGNED (per-edition files, compact-alignments).
    # Only those that survive the near-duplicate rule are in the STATISTICS pool: the pooled exports (lexeme-alignments,
    # aligned_mwe, senses_attested) and the typology / cross-edition votes, where a close relative of an edition already in would count as a
    # second independent witness. Each edition carries `statistics: bool`.
    kept = _drop_near_duplicates(seen, classification, canon_coverage)
    kept_keys = {(v["source"], v["edition_code"]) for v in kept}
    return [dict(v, statistics=(v["source"], v["edition_code"]) in kept_keys) for v in seen.values()]


# Option B (decided 2026-10-07): only a spelling variant or a near-identical copy is "the same witness". A dialect_variant is a different
# translation and counts on its own (bibles: `likely` is "the most similar thing we found", not "the same edition").
_REDUNDANT_LIKELY = {"orthography_convention", "near_identical"}


def _drop_near_duplicates(seen: dict[str, dict], classification: dict[str, list[tuple[str, str]]],
                          coverage: dict[str, set[str]] | None = None) -> list[dict]:
    """Default auto-pooling keeps every distinct FETCHABLE edition, but distinct isn't the same as
    independent — the catalog also classifies near-duplicate REVISIONS of the same base translation
    (`dialect_variant`/`orthography_convention`/`near_identical`, e.g. two hosted copies of the same
    Union Version, or a spelling-modernized revision) as separate editions since they're not
    literally the same text. Pooling both silently double-weights that one translation family's
    readings against genuinely independent ones in the vote/share statistics. Drop one side of each
    such pair — deterministic (sorted key order), so re-runs are stable; a pair only drops if BOTH
    ends are present in `seen` (an edition classified against something we don't have, e.g. a dead
    edition removed from the catalog, is never dropped on that basis alone).

    When a pair spans sources, keep the higher-PRIORITY side (PKF > helloAO > DBT — see
    catalog_source.PRIORITY), not just "prefer non-dbt": DBT has repeatedly shown data-quality
    issues this session that pkf/helloAO haven't (dead bible_ids — FRALSG, BENBIB; video-only
    editions masquerading as text bibles — PTGLPF, MALBIB; wrong fileset types). Live case that
    proved this matters: mal's `MALBIB` (video-only, dead) is the catalog's own designated "closest"
    reference for `helloao:mal_bib` (genuinely fetchable) — blindly keeping whichever side the
    classification data happened to point at would keep the dead one and drop the working one.
    Within the same priority tier (e.g. pkf vs pkf, or two DBT filesets), the pick is an arbitrary
    but deterministic tiebreak (sorted key order) — there's no source-based signal left to use.

    COVERAGE comes first (2026-10-01): an edition is never dropped when it covers a testament its partner
    does not. Found on jav: JAVLAI (NT+OT) and JAVNRF (NT) are near-duplicates on the NT, the same-tier
    tiebreak dropped JAVLAI, and the language stayed NT-only with a perfectly good OT edition available.
    With `coverage` ({edition key: testaments it is fetchable for}): if the edition the rules would drop covers
    something the survivor lacks, the survivor is dropped instead when it covers nothing extra, and BOTH are
    kept when each covers something the other lacks (pooling both only double-weights the shared testament,
    dropping either loses a whole one)."""
    dropped: set[str] = set()
    for key in sorted(classification):
        if key in dropped or key not in seen:
            continue
        # any testament flagging this key redundant against a closest we actually have is enough —
        # first such verdict (sorted testament order already applied upstream) wins.
        verdict = next(((l, c) for l, c in classification[key]
                        if l in _REDUNDANT_LIKELY and c in seen and c not in dropped), None)
        if verdict is None:
            continue
        _, closest = verdict
        key_rank = PRIORITY.index(seen[key]["source"]) if seen[key]["source"] in PRIORITY else len(PRIORITY)
        closest_rank = (PRIORITY.index(seen[closest]["source"]) if seen[closest]["source"] in PRIORITY
                        else len(PRIORITY))
        loser, winner = (closest, key) if key_rank < closest_rank else (key, closest)   # same-tier tiebreak: drop `key`
        if coverage is not None:
            lose_only = coverage.get(loser, set()) - coverage.get(winner, set())
            win_only = coverage.get(winner, set()) - coverage.get(loser, set())
            if lose_only and win_only:
                continue                     # each has a testament the other lacks: keep both
            if lose_only:
                loser = winner               # the preferred one adds nothing the other lacks: drop it instead
        dropped.add(loser)
    return [v for k, v in seen.items() if k not in dropped]


_EDITIONS_MANIFEST = Path("publish/part-alignments/manifest.json")    # read through edition_registry (the compact manifest until 2026-12-03)


def _published_tags(iso: str, manifest_path: Path = _EDITIONS_MANIFEST) -> set[str]:
    """Slugged tags of the editions of `iso` we already publish (edition_registry), lower-case. Empty if unknown."""
    from lexeme_aligner import edition_registry
    try:
        langs = edition_registry.load(manifest_path).get("languages", {})
    except (OSError, ValueError):
        return set()
    slug = lambda x: "".join(c if c.isalnum() else "_" for c in x.lower())          # noqa: E731
    out = set()
    for key, e in langs.get(iso, {}).get("editions", {}).items():
        out.add(slug(key))
        if isinstance(e, dict) and e.get("tag"):          # the entry's own tag: manifest keys are edition ids (PKF `hch_hch`, `bpx_PCFWFW`)
            out.add(slug(e["tag"]))
    return out


def _known_language_name(iso: str, pins_dir: Path = Path("config/pins"), manifest_path: Path = _EDITIONS_MANIFEST) -> str | None:
    """The language name from an edition we already hold, for a language whose current editions carry none (the catalog's `o` source has
    no language name in its pin): any pin of one of the language's published editions that has one. None if nothing is known."""
    try:
        from lexeme_aligner import edition_registry
        editions = edition_registry.load(manifest_path).get("languages", {}).get(iso, {}).get("editions", {})
    except (OSError, ValueError):
        return None
    for key, e in editions.items():
        for tag in (e.get("tag"), key):
            fp = Path(pins_dir) / f"{tag}.json" if tag else None
            if fp and fp.exists():
                try:
                    name = json.loads(fp.read_text(encoding="utf-8")).get("language_name")
                except ValueError:
                    continue
                if name:
                    return name
    return None


def _tag(iso: str, edition_code: str, is_primary: bool) -> str:
    """Stable per-edition tag, derived from the edition's OWN edition_code (a helloAO translation id
    or DBT bible_id — a stable, globally-unique identifier), NOT its position in the list, NOT whether
    it's currently the only edition, and NOT (as of 2026-07-25) whether it's the primary one. This
    matters: adding/removing/reordering editions in `data/language_editions.json` never reassigns
    another edition's tag to a DIFFERENT edition's cached data — only the changed edition's own
    ingest+align needs to (re)run; the final `export_lex --pool` step just re-aggregates whichever
    tags are currently in play. An index-based scheme (spa_1, spa_2, ...) would NOT have this
    property — inserting/removing an entry mid-list would shift every later index onto someone else's
    cache. Bare-iso primary tags (the pre-2026-07-25 scheme) were retired project-wide on that date —
    all 199 languages published under it were renamed to edition_code-derived tags (data/
    legacy_bare_iso_tags.json records what each one's edition_code was, for reference), so this
    function no longer needs an exception at all."""
    slug = "".join(c if c.isalnum() else "_" for c in edition_code.lower())
    return slug if slug != iso else f"{iso}_2"   # extremely unlikely collision, but stay safe


def _pin_path(tag: str) -> Path:
    return Path("config/pins") / f"{tag}.json"


def derive_lang_name(sources_by_tag: dict[str, str], pins: dict[str, Path]) -> str | None:
    """Read back each edition's pin and pick the language name by source PRIORITY (pkf > helloao >
    dbt) — the first source (in that order) whose pin actually carried a name wins, regardless of
    ingest order. None if no pin carried one at all."""
    by_source: dict[str, str] = {}
    for tag, src in sources_by_tag.items():
        pin_fp = pins[tag]
        if src in by_source or not pin_fp.exists():
            continue
        name = json.loads(pin_fp.read_text(encoding="utf-8")).get("language_name")
        if name:
            by_source[src] = name
    for src in PRIORITY:
        if src in by_source:
            return by_source[src]
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso", required=True)
    ap.add_argument("--lang-name", default=None)
    ap.add_argument("--method", default="eflomal")
    ap.add_argument("--spine-db", type=Path, default=None)
    ap.add_argument("--skip-ingest", action="store_true", help="USJ already present for every edition")
    ap.add_argument("--exclusions", type=Path, default=_EXCLUSIONS)
    ap.add_argument("--editions-config", type=Path, default=_EDITIONS_CONFIG)
    ap.add_argument("--editions", default=None,
                    help="comma-separated edition TAGS: ingest + align only these (a pilot / single-edition re-run). "
                         "The pooled export still folds in every other edition from its EXISTING files, so the "
                         "language partition never loses editions. Default: all editions.")
    args = ap.parse_args()
    only = {t.strip() for t in args.editions.split(",") if t.strip()} if args.editions else None

    testaments = allowed_testaments(args.iso, args.exclusions)
    if not testaments:
        raise SystemExit(f"[onboard] '{args.iso}' is fully excluded — see {args.exclusions}")
    scope_flag = "--all" if testaments == {"nt", "ot"} else f"--{next(iter(testaments))}"

    editions = editions_for(args.iso, testaments, args.editions_config)
    if not editions:
        raise SystemExit(f"[onboard] no fetchable edition found for '{args.iso}' "
                          f"(testaments={sorted(testaments)}) in the catalog")

    env = dict(os.environ)
    if args.spine_db:
        env["ALIGNER_SPINE_DB"] = str(args.spine_db)

    print(f"[onboard] '{args.iso}': {len(editions)} edition(s) to pool, scope={scope_flag} "
          f"({', '.join(e['edition_code'] for e in editions)})", file=sys.stderr)

    # pass 1: ingest every edition first (writes each pin) — the derived language name (below) needs
    # ALL pins read back before any alignment runs, since --lang-name feeds gloss's GlossPriors lookup.
    # No edition is treated as a mandatory anchor — the catalog's list order carries no quality signal
    # (it's just discovery/scan order), so a language onboards fine as long as AT LEAST ONE edition
    # produces usable data; every edition failing/ingesting-empty is logged and skipped individually,
    # and only aborts the whole language if NONE of them came through (see the `if not tags` check
    # after the loop). This used to hard-abort on edition #0 specifically ("the primary edition") —
    # that was a real bug: the catalog can reorder which edition it lists first between runs (e.g. a
    # newly-added candidate edition with no local cache yet), which would abort an otherwise-healthy
    # multi-edition language purely because of list position, even while a perfectly good already-
    # cached edition sat right there as a "pooled" (non-first) entry.
    tags, pins, sources_by_tag, usj_dirs, skipped = [], {}, {}, {}, []
    stat_of: dict[str, bool] = {}          # tag -> in the statistics pool (see editions_for)
    for ed in editions:
        tag = _tag(args.iso, ed["edition_code"], is_primary=False)
        usj = Path(f"pipeline/work/ingest-cache/usj-{tag}")
        pin = _pin_path(tag)

        if not args.skip_ingest and (only is None or tag in only):
            ingest_args = (["cdn_source", "--iso", ed["param"], "--to-usj", usj, "--pin", pin]
                            if ed["source"] == "pkf" else
                            ["helloao_source", "--translation", ed["param"], "--iso", tag,
                             "--to-usj", usj, "--pin", pin] if ed["source"] == "helloao" else
                            ["dbt_source", "--bible-id", ed["param"], "--iso", tag,
                             "--bare-iso", args.iso,
                             "--to-usj", usj, "--pin", pin] if ed["source"] == "dbt" else
                            ["openbible_source", "--iso", args.iso, "--edition", ed["param"], "--tag", tag,
                             "--to-usj", usj, "--pin", pin,
                             *(("--root", {"c": "crosswire", "e": "ebible"}[ed["source"]]) if ed["source"] in ("c", "e") else ())]
                            if ed["source"] in ("o", "c", "e") else None)
            if ingest_args is None:
                raise SystemExit(f"[onboard] unknown source '{ed['source']}' for edition {ed}")
            if not _run_soft(*ingest_args, env=env):
                skipped.append(ed["edition_code"])
                continue

        # the ingest command can exit 0 while producing NO usable books at all — e.g. a fully-dead
        # DBT fileset that 404s on chapter 1 of every book (the circuit breaker correctly bails out
        # fast, but that's a "no data" outcome, not a command failure, so it never raised). Catch that
        # here explicitly rather than silently carrying an empty tag forward into alignment, where it
        # would fail even more confusingly at the eflomal/gloss/export stage.
        if not any(usj.glob("*.json")):
            print(f"[onboard] '{ed['edition_code']}': ingested with no error but produced ZERO "
                  f"usable books at {usj} — skipping this pooled edition", file=sys.stderr)
            skipped.append(ed["edition_code"])
            continue

        tags.append(tag)
        stat_of[tag] = bool(ed.get("statistics", True))
        sources_by_tag[tag] = ed["source"]
        pins[tag] = pin
        usj_dirs[tag] = usj

    if skipped:
        print(f"[onboard] skipped {len(skipped)} pooled edition(s) that failed to ingest: "
              f"{', '.join(skipped)}", file=sys.stderr)
    if not tags:
        raise SystemExit(f"[onboard] '{args.iso}': ALL {len(editions)} edition(s) failed to ingest or "
                          f"produced zero usable books — nothing to align (no sensible anchor fallback)")

    lang_name = derive_lang_name(sources_by_tag, pins) or _known_language_name(args.iso)
    if lang_name and args.lang_name and lang_name.strip().lower() != args.lang_name.strip().lower():
        print(f"[onboard] WARNING: --lang-name '{args.lang_name}' doesn't match the source-derived "
              f"name '{lang_name}' — using the source-derived name.", file=sys.stderr)
    elif not lang_name:
        lang_name = args.lang_name
        if not lang_name:
            print("[onboard] WARNING: no edition's pin carried a language name, and --lang-name "
                  "wasn't given — the manifest's 'language' field will be null.", file=sys.stderr)

    # pass 2: align every edition now that lang_name is settled
    # --publish-iso is essential here too (2026-09-27, real production gap): run_pilot falls back to
    # `publish_iso = args.iso` (this edition's TAG, e.g. spa_r09), so every per-LANGUAGE config keyed on
    # the bare iso — config/fertility_flags.json above all — was silently never consulted for the
    # eflomal step of the production chain. hin/eng/spa's measured fertility wins (enabled: true) had
    # therefore never actually reached a published partition; caught by grepping a full_chain log for
    # "Step 3 fertility priors" and finding zero lines. full_chain.py already passes --publish-iso to
    # its own gloss/spanext/gapfill/residual steps for the same reason; this was the one call that didn't.
    if only is not None and not only & set(tags):
        in_pool = {_tag(args.iso, e["edition_code"], is_primary=False) for e in editions}
        if only & in_pool:          # named editions ARE in the pool but gave no text (e.g. a DBT fileset that is audio/video only): nothing to align, not an error
            print(f"[onboard] --editions {sorted(only)}: in the pool but ingested no text — nothing to do", file=sys.stderr)
            return 0
        raise SystemExit(f"[onboard] --editions {sorted(only)}: none of them is in the pool {tags}")
    from lexeme_aligner import nt_bridge
    for tag in tags:
        if only is not None and tag not in only:
            continue
        pilot = ["run_pilot", "--method", args.method, "--usj-dir", usj_dirs[tag], "--iso", tag, "--publish-iso", args.iso,
                 *(["--lang-name", lang_name] if lang_name else [])]
        if args.method == "eflomal" and scope_flag == "--all" and nt_bridge.applies(usj_dirs[tag]):
            # thin OT: align the NT first, then the OT with priors from that NT alignment (nt_bridge.py)
            print(f"[onboard] {tag}: thin OT — NT first, then OT with the NT bridge", file=sys.stderr)
            _run(*pilot, "--nt", env=env)
            _run(*pilot, "--ot", "--nt-bridge", env=env)
        else:
            _run(*pilot, scope_flag, env=env)

    stat_tags = [t for t in tags if stat_of.get(t, True)] or tags[:1]    # pooled exports + votes: the statistics set only
    primary, pool = stat_tags[0], stat_tags[1:]
    # --publish-iso is ALWAYS the true bare iso (args.iso), not the primary edition's tag — without
    # this, a single-edition language (tag != iso, the norm since _tag() stopped grandfathering the
    # primary edition to the bare iso) publishes under iso=<tag>/ instead of iso=<iso>/, which
    # already_exported(iso) in onboard_batch.py/onboard_catalog.py can never find on a resumed run —
    # every already-done language would look "not done" and get needlessly re-onboarded. A brand new
    # language has no prior published identity to preserve, so the bare iso IS the right default here
    # (unlike a rename-tolerant existing publish, where --publish-iso is set explicitly per call).
    export_args: list[object] = ["--iso", primary, "--publish-iso", args.iso, "--method", args.method]
    if pool:
        export_args += ["--pool", ",".join(pool)]
    if lang_name:
        export_args += ["--lang-name", lang_name]
    _run("export_lex", *export_args, env=env)   # deliberately no --publish — see module docstring

    print(f"\n[onboard] ✓ '{args.iso}' exported ({len(tags)}/{len(editions)} edition(s) pooled"
          + (f", {len(skipped)} skipped" if skipped else "") + ") — "
          f"review lexeme-alignments/iso={primary}/ before publishing by hand.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
