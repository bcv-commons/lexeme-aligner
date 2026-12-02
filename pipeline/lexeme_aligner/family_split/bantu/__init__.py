"""The Bantu splitter (experimental, family-general; no word list of any one language).

  verbs.py     verb types, grounding of verb-initial forms on source features (person / number, subject class, negation); analyser v1
  verbs2.py    analyser v2: a verb = a chain of one-syllable prefixes + a stem (hard EM over the verb types)
  families.py  stems from translation families (the target words linked to one source verb share a root)
  split.py     every word type of an edition -> labelled parts (verbs, nouns by the noun cut, concord words, joined particles)
"""
