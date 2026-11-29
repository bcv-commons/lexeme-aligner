"""fetch-inputs: the pinned list, sha256 checks, optional per-language files, the record (a local HTTP server, no network)."""
import hashlib
import http.server
import json
import threading
from pathlib import Path

import pytest

from lexeme_aligner import align_text, fetch_inputs as fi


def test_the_shipped_list_names_every_input_align_text_reads():
    lst = fi.load_list()
    dests = {f["dest"] for f in lst["files"]}
    assert {"lexeme-spine-macula.db", "prior_pack.parquet", "gram_struct/article_bound.json"} <= dests
    for f in lst["files"]:
        assert f["licence"] and ("url" in f or {"repo", "revision", "path"} <= set(f))
    assert set(lst["gram_struct"]["partitions"]) == {"external", "imputed", "derived", "measured", "kin"}


def test_wanted_adds_grammar_files_per_language_and_jev_only_on_request():
    lst = fi.load_list()
    plain = fi.wanted(lst, ["kvg"], jev=False)
    assert not any(w["dest"].startswith("greek-nt-clause-layout") for w in plain)
    assert {w["dest"] for w in plain if w["optional"]} == ({f"gram_struct/{p}/kvg.json" for p in lst["gram_struct"]["partitions"]}
                                                          | {"lexeme-alignments/iso=kvg/data.parquet"})
    la = next(w for w in plain if w["dest"] == "lexeme-alignments/iso=kvg/data.parquet")
    assert lst["lexeme_alignments"]["revision"] in la["url"] and la["url"].endswith("/iso=kvg/data.parquet")
    assert any(w["dest"] == "greek-nt-clause-layout/clauses.parquet" for w in fi.wanted(lst, [], jev=True))


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "srv"
    root.mkdir()

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(root), **k)

        def log_message(self, *a):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _list(base: str, sha: str) -> dict:
    return {"files": [{"name": "a", "dest": "a.bin", "url": f"{base}/a.bin", "sha256": sha, "licence": "CC0"}],
            "gram_struct": {"repo": "x/y", "revision": "r", "partitions": ["external"], "licences": {"default": "CC0"}}}


def test_fetch_checks_sha_records_and_skips_a_good_copy(tmp_path, server, monkeypatch):
    root, base = server
    (root / "a.bin").write_bytes(b"hello")
    (root / "external").mkdir()
    (root / "external" / "kvg.json").write_text("{}")
    monkeypatch.setattr(fi, "hf_url", lambda repo, rev, path: f"{base}/{path}")
    lst = _list(base, hashlib.sha256(b"hello").hexdigest())
    data = tmp_path / "data"
    rec = fi.fetch(data, ["kvg", "zzz"], False, lst=lst)
    assert (data / "a.bin").read_bytes() == b"hello" and (data / "gram_struct/external/kvg.json").exists()
    assert rec["files"]["gram_struct/external/zzz.json"]["absent"] and rec["isos"] == ["kvg", "zzz"]
    assert json.loads((data / "inputs.json").read_text())["files"]["a.bin"]["licence"] == "CC0"
    (root / "a.bin").unlink()                                   # a second run fetches nothing
    fi.fetch(data, ["kvg"], False, lst=lst)


def test_a_changed_upstream_file_is_refused_and_leaves_nothing(tmp_path, server):
    root, base = server
    (root / "a.bin").write_bytes(b"changed")
    with pytest.raises(SystemExit, match="upstream file changed"):
        fi.fetch(tmp_path / "data", [], False, lst=_list(base, hashlib.sha256(b"hello").hexdigest()))
    assert not (tmp_path / "data" / "a.bin").exists() and not (tmp_path / "data" / "a.bin.part").exists()


def test_align_text_reads_grammar_facts_from_the_data_folder(tmp_path):
    env = align_text.step_env(tmp_path, tmp_path / "data")
    assert env["ALIGNER_GRAM_STRUCT"] == str(tmp_path / "data" / "gram_struct")
    # the part-alignments index reads part kinds/texts where fetch-inputs puts word-parts (a clean install has no vendor folder)
    wp = Path(env["ALIGNER_WORD_PARTS"])
    dests = {f["dest"] for f in json.loads((align_text.REPO / "config/align_inputs.json").read_text())["files"] if "word-parts" in f["dest"]}
    assert dests == {str((wp / x).relative_to(tmp_path / "data")) for x in ("greek/parts.tsv", "hebrew/parts.tsv")}
    assert align_text.settings_path("config/gram_struct/external/<iso>.json", "kvg", tmp_path / "data") == \
        tmp_path / "data" / "gram_struct/external/kvg.json"
    assert align_text.settings_path("config/sources.json", "kvg", tmp_path / "data") == align_text.REPO / "config/sources.json"


def _db(fp: Path, extra_col: bool = False, word: str = "a") -> Path:
    import sqlite3
    con = sqlite3.connect(fp)
    con.execute("create table w (key text, surface text" + (", greek text" if extra_col else "") + ")")
    con.executemany("insert into w values (?, ?" + (", 'x'" if extra_col else "") + ")", [("2", "b"), ("1", word)])
    con.commit()
    con.close()
    return fp


CONTENT = {"rule": "tables-v1", "tables": [{"name": "w", "columns": ["key", "surface"], "order": ["key"]}]}


def test_content_sha_ignores_added_columns_but_not_changed_rows(tmp_path):
    base = fi.content_sha256(_db(tmp_path / "a.db"), CONTENT)
    assert base and fi.content_sha256(_db(tmp_path / "b.db", extra_col=True), CONTENT) == base
    assert fi.content_sha256(_db(tmp_path / "c.db", word="z"), CONTENT) != base
    assert fi.content_sha256(tmp_path / "a.db", {"tables": [{"name": "w", "columns": ["nope"], "order": ["key"]}]}) is None
    (tmp_path / "t.txt").write_text("not sqlite")
    assert fi.content_sha256(tmp_path / "t.txt", CONTENT) is None


def test_an_upstream_build_with_an_added_column_is_accepted_by_content(tmp_path, server):
    root, base = server
    pinned = _db(tmp_path / "pinned.db")
    _db(root / "a.bin", extra_col=True)
    lst = _list(base, hashlib.sha256(pinned.read_bytes()).hexdigest())
    lst["files"][0]["content"] = dict(CONTENT, sha256=fi.content_sha256(pinned, CONTENT))
    rec = fi.fetch(tmp_path / "data", [], False, lst=lst)
    assert rec["files"]["a.bin"]["accepted_by"] == "content"
    (root / "a.bin").unlink()
    _db(root / "a.bin", word="z")                                # a changed row: refused
    (tmp_path / "data" / "a.bin").unlink()
    with pytest.raises(SystemExit, match="content differs"):
        fi.fetch(tmp_path / "data", [], False, lst=lst)


def test_the_shipped_spine_pin_has_a_content_pin():
    spine = next(f for f in fi.load_list()["files"] if f["name"] == "spine")
    assert spine["content"]["sha256"] and spine["content"]["tables"][0]["order"] == ["key"]


def test_a_zstd_asset_is_checked_then_decompressed(tmp_path, server):
    root, base = server
    try:
        from compression import zstd
        packed = zstd.compress(b"hello")
    except ImportError:
        import zstandard
        packed = zstandard.ZstdCompressor().compress(b"hello")
    (root / "a.bin").write_bytes(packed)
    lst = _list(base, hashlib.sha256(b"hello").hexdigest())
    lst["files"][0].update(compression="zstd", archive_sha256=hashlib.sha256(packed).hexdigest())
    rec = fi.fetch(tmp_path / "data", [], False, lst=lst)
    assert (tmp_path / "data" / "a.bin").read_bytes() == b"hello" and rec["files"]["a.bin"]["sha256"] == hashlib.sha256(b"hello").hexdigest()
    assert sorted(x.name for x in (tmp_path / "data").iterdir()) == ["a.bin", "inputs.json"]
    lst["files"][0]["archive_sha256"] = "0" * 64
    (tmp_path / "data" / "a.bin").unlink()
    with pytest.raises(SystemExit, match="not used"):
        fi.fetch(tmp_path / "data", [], False, lst=lst)


def test_split_entries_take_the_latest_version_with_a_split():
    m = {"languages": {"zin": {"latest": "b", "versions": {
        "a": {"date": "2026-10-27", "files": {"split/words.parquet": "s1", "split/_split.json": "j1"}, "licence": {"split/": "CC BY-SA"}},
        "b": {"date": "2026-10-30", "files": {"jev.md": "x"}}}}, "kvg": {"latest": "c", "versions": {"c": {"files": {"jev.md": "y"}}}}}}
    tm = {"repo": "r/la", "revision": "rev", "licence": "CC0"}
    entries, pins = fi.split_entries(m, tm, ["zin", "kvg"])
    assert pins["kvg"] is None and pins["zin"]["file"] == "zin/a/split/words.parquet" and pins["zin"]["licence"] == "CC BY-SA"
    assert [e["dest"] for e in entries] == ["language-analysis/zin/split/words.parquet", "language-analysis/zin/split/_split.json"]


def test_the_parts_spine_is_built_and_content_checked(tmp_path, monkeypatch):
    """The parts spine is not downloaded: source_parts.build(spine, word parts) in the data folder, accepted only with the pinned content."""
    from lexeme_aligner import source_parts
    import sqlite3

    def fake_build(spine, out, parts_dir):
        con = sqlite3.connect(out)
        con.execute("create table t (k)")
        con.execute("insert into t values ('x')")
        con.commit()
        con.close()

    monkeypatch.setattr(source_parts, "build", fake_build)
    content = {"rule": "tables-v1", "tables": [{"name": "t", "columns": ["k"], "order": ["k"]}]}
    data = tmp_path / "data"
    data.mkdir()
    fake_build(None, tmp_path / "ref.db", None)
    content["sha256"] = fi.content_sha256(tmp_path / "ref.db", content)
    lst = {"files": [{"name": "spine", "dest": "s.db"}], "parts_spine": {"dest": "p.db", "from_spine": "spine", "word_parts": "wp",
                                                                       "licence": "CC BY", "content": content}}
    rec = {"files": {}}
    assert fi.build_parts_spine(data, lst, rec) == data / "p.db" and rec["files"]["p.db"]["content_sha256"] == content["sha256"]
    fi.build_parts_spine(data, lst, rec)                       # a good copy is kept
    bad = dict(lst, parts_spine=dict(lst["parts_spine"], dest="q.db", content=dict(content, sha256="0" * 64)))
    with pytest.raises(SystemExit, match="refused"):
        fi.build_parts_spine(data, bad, rec)
    assert not (data / "q.db").exists() and not (data / "q.db.tmp").exists()


def test_the_shipped_parts_spine_pin_names_its_inputs():
    lst = fi.load_list()
    ps = lst["parts_spine"]
    dests = {f["dest"] for f in lst["files"]}
    assert {f"{ps['word_parts']}/greek/parts.tsv", f"{ps['word_parts']}/hebrew/parts.tsv"} <= dests
    assert ps["from_spine"] in {f["name"] for f in lst["files"]} and len(ps["content"]["sha256"]) == 64


def test_glottolog_only_with_split():
    lst = fi.load_list()
    names = lambda ws: {w["name"] for w in ws}
    assert "glottolog_values" not in names(fi.wanted(lst, [], jev=False))
    assert {"glottolog_languages", "glottolog_values"} <= names(fi.wanted(lst, [], jev=False, split=True))
