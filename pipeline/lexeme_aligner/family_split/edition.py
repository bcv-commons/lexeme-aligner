"""Where one edition's files live. Everything this tool writes is under ONE work folder (--work; default
pipeline/work/family-split/, git-ignored); what it reads from the chain comes by argument, with the package's defaults.

    <work>/data/<tag>.raw.pkl.gz               the verse dump (words.dump)
    <work>/data/<tag>.pkl.gz, .lang.json, .key.json, .pairs.json, .agree*.pkl.gz, .patterns.json, .nouns.json     noun cut stages
    <work>/nouncut/<iso>/<tag>/nouns.tsv, classes.tsv                                                          noun cut tables
    <work>/cache/<tag>.words.json.gz           word statistics (words.words); .half0 / .half1 for the held-out verdict
    <work>/out/<tag>.split.json.gz ...         splits, verdicts, out/spec/, out/inventory/, out/bundles/
"""
from pathlib import Path

PIPELINE = Path(__file__).resolve().parents[2]
REPO = PIPELINE.parent
WORK = PIPELINE / "work" / "family-split"


class Edition:
    def __init__(self, tag, iso=None, work=None, usj=None, out_dir=None):
        from lexeme_aligner import config
        self.tag, self._iso = tag, iso
        self.work = Path(work).resolve() if work else WORK
        self.usj = Path(usj).resolve() if usj else PIPELINE / "work" / "ingest-cache" / f"usj-{tag}"      # the edition's USJ
        self.out_dir = Path(out_dir).resolve() if out_dir else Path(config.OUT).resolve()               # word-view alignment files

    @property
    def iso(self):
        if not self._iso:
            raise SystemExit(f"family-split: --iso is needed for {self.tag} (the noun cut's tables are kept per language)")
        return self._iso

    @property
    def data(self):
        return self.work / "data"

    @property
    def base(self):
        """the noun cut's file stem: <base>.pkl.gz, <base>.pairs.json ..."""
        return str(self.data / self.tag)

    @property
    def raw(self):
        return self.data / f"{self.tag}.raw.pkl.gz"

    @property
    def tables(self):
        return self.work / "nouncut" / self.iso / self.tag

    @property
    def cache(self):
        return self.work / "cache"

    @property
    def out(self):
        return self.work / "out"

    def __str__(self):
        return self.tag
