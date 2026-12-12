"""Old names for modules that moved to lashon (2026-12-11).

`install({"usj_source": "lashon.base.usj_source", ...})` puts a finder first on sys.meta_path: importing
`lexeme_aligner.usj_source` (or a submodule of a moved package) returns the lashon module object itself, never a second
copy, so monkeypatching, private names and pickles behave as before. `python -m lexeme_aligner.<old>` runs the lashon
module's code as __main__.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys

_PREFIX = "lexeme_aligner."


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, target: str):
        self.target = target

    def create_module(self, spec):
        module = importlib.import_module(self.target)
        self._real = {k: module.__dict__.get(k) for k in ("__spec__", "__loader__", "__package__", "__file__", "__path__")
                      if k in module.__dict__}
        return module

    def exec_module(self, module):
        module.__dict__.update(self._real)   # the import machinery may set the alias spec on it: keep the module's own

    def get_code(self, fullname):  # runpy (`python -m`) runs the target's own code
        return importlib.util.find_spec(self.target).loader.get_code(self.target)

    def is_package(self, fullname):
        return importlib.util.find_spec(self.target).submodule_search_locations is not None


class _AliasFinder(importlib.abc.MetaPathFinder):
    def __init__(self, moved: dict[str, str]):
        self.moved = moved

    def _target(self, fullname: str) -> str | None:
        if not fullname.startswith(_PREFIX):
            return None
        rest = fullname[len(_PREFIX):]
        for old, new in self.moved.items():
            if rest == old or rest.startswith(old + "."):
                return new + rest[len(old):]
        return None

    def find_spec(self, fullname, path=None, target=None):
        new = self._target(fullname)
        if new is None:
            return None
        tspec = importlib.util.find_spec(new)
        if tspec is None:
            return None
        spec = importlib.machinery.ModuleSpec(fullname, _AliasLoader(new), origin=tspec.origin,
                                              is_package=tspec.submodule_search_locations is not None)
        if tspec.submodule_search_locations is not None:
            spec.submodule_search_locations = list(tspec.submodule_search_locations)
        return spec


_finder: _AliasFinder | None = None


def install(moved: dict[str, str]) -> None:
    global _finder
    if _finder is None:
        _finder = _AliasFinder({})
        sys.meta_path.insert(0, _finder)
    _finder.moved.update(moved)
