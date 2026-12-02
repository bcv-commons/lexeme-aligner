"""family-split: a word split per language FAMILY, learned per edition from the word alignment we already have, and the verdict
on a split (experimental; moved here 2026-12-01 from pipeline/work/bantu-research/{splitter,noun-cut}; nothing in the chain
reads it: no default, no config/target_parts.json entry).

    python -m lexeme_aligner family-split <step> --tag TAG --iso ISO [--work DIR] ...      (see cli.py for the steps)

  edition.py      where one edition's files live (--work, default pipeline/work/family-split/)
  words.py        the verse dump (source tokens with grammar, target tokens, links) and the word statistics per edition
  nouncut/        Bantu noun cut: prep -> choose_key -> pairs -> agreement -> patterns -> number -> cut (nouns.tsv, classes.tsv)
  bantu/          Bantu splitter: verbs (grounding), verbs2 (syllable chain), families (roots from translation families), split
  verdict.py      the split verdict, rule split-evidence-2026-12-01 (family-neutral: judges any {word: [parts]})
  spec.py         reader for the language cut specification bcv-override/0.1, the recut, the unsettled list, the held-out check
  inventory.py    what the text alone found, per edition (for the language layer)
  bundle.py       a split as a split-engine bundle (bcv-segfacts/0.1)
  refs.py         boundary score of a split against a reference split file (path given by the caller)
  family_data.py  loader of the family's internal tables (config/family-internal/<family>.json: git-ignored, never published)
"""
