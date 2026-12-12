"""anaf's own guard for lashon's rule "Greek words have one place" (lashon docs/scope.md, principle 8; owner 2026-12-12).

lashon adds tools that work with Greek words in `lashon.greek`. anaf keeps Greek words out of its tools, so:
  1. no module anaf takes from lashon (the map in lexeme_aligner/__init__.py) is in the Greek part or holds Greek script;
  2. importing anaf never loads `lashon.greek`.
lashon checks the same in its own suite (`lashon/greek_rule.py`); this test does not use that code, so that anaf stays
protected if lashon's check is changed. The two exceptions are the ones lashon has: two lines of split_gen.py kept from before
the rule (by checksum), and one phonetic letter of a target language's spelling in the noun cut.
"""
import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import lexeme_aligner
from lexeme_aligner import _moved

GREEK = re.compile("[%s-%s%s-%s]" % (chr(0x370), chr(0x3FF), chr(0x1F00), chr(0x1FFF)))
PINNED = {"split_gen.py": {"50935ef3488550be", "2f532f364a634f85"}}      # sha256 of the line, first 16 characters
LETTERS = {"number.py": {chr(0x3B2)}}


def _files():
    for old, new in sorted(_moved._finder.moved.items()):
        spec = importlib.util.find_spec(new)
        assert spec is not None, new
        if spec.submodule_search_locations:
            for d in spec.submodule_search_locations:
                yield from (p for p in sorted(Path(d).rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
        else:
            yield Path(spec.origin)


def test_no_moved_name_points_into_the_greek_part():
    bad = {old: new for old, new in _moved._finder.moved.items() if new == "lashon.greek" or new.startswith("lashon.greek.")}
    assert not bad, bad


def test_lashon_modules_anaf_loads_hold_no_greek_script():
    found = []
    for p in _files():
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for no, line in enumerate(text.split("\n"), 1):
            chars = set(GREEK.findall(line)) - LETTERS.get(p.name, set())
            if chars and hashlib.sha256(line.encode("utf-8")).hexdigest()[:16] not in PINNED.get(p.name, set()):
                found.append(f"{p}:{no}")
    assert not found, "Greek script in a lashon module anaf loads:\n" + "\n".join(found)


PROBE = r'''
import importlib, pkgutil, sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name == "lashon.greek" or name.startswith("lashon.greek."):
            raise ImportError("lashon.greek is blocked in this test")
sys.meta_path.insert(0, Block())
import lexeme_aligner
from lexeme_aligner import _moved
bad = []
names = [m.name for m in pkgutil.iter_modules(lexeme_aligner.__path__, "lexeme_aligner.")] + ["lexeme_aligner." + o for o in _moved._finder.moved]
for name in sorted(set(names)):
    if name.endswith(".__main__"):
        continue
    try:
        importlib.import_module(name)
    except ImportError as e:
        if "lashon.greek" in str(e):
            bad.append(f"{name}: {e!r}")          # anything else (an optional library that is not installed) is not this test's matter
    except Exception:
        pass
bad += [f"loaded: {n}" for n in sys.modules if n == "lashon.greek" or n.startswith("lashon.greek.")]
print("\n".join(bad))
sys.exit(1 if bad else 0)
'''


def test_importing_anaf_never_loads_the_greek_part():
    r = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, cwd=Path(lexeme_aligner.__file__).resolve().parents[1])
    assert r.returncode == 0, r.stdout + r.stderr[-2000:]
