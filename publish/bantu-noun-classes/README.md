---
pretty_name: Bantu noun classes from Bible editions
language:
  - multilingual
tags:
  - bible
  - bantu
  - noun-class
  - morphology
  - agreement
license: other
license_name: cc0-1.0-and-cc-by-4.0
license_details: "Tables made by us: CC0-1.0. family/{slots,rows,tests,switches,sources}.tsv: CC BY 4.0. languages.tsv, grambank_noun_class.tsv, bibliography.tsv: CC BY 4.0 (Glottolog, Grambank). See License."
configs:
  - config_name: nouns
    data_files:
      - split: train
        path: "*/*/nouns.tsv"
  - config_name: classes
    data_files:
      - split: train
        path: "*/*/classes.tsv"
---

# bantu-noun-classes: noun classes found in Bible editions of Bantu languages

For each Bantu Bible edition, the noun classes the edition itself shows: which agreement forms go together, which nouns take them, how
each noun is cut (augment / class prefix / stem) and the class number we give it. 122 editions of 102 languages. Every form in these
files was found in the editions; no class table, agreement form or sound rule is copied from a grammar.

Made by bcv-commons/anaf (formerly lexeme-aligner) from its alignments (bcv-commons/lexeme-alignments). Run of 2026-11-30 (run 6).

## Files

Per edition (`<iso>/<edition>/`):

| file | one row per | holds |
|---|---|---|
| `classes.tsv` | agreement pattern x role x written form | the class table of the edition (not written when the edition shows no agreement pattern) |
| `nouns.tsv` | noun form | the noun's cut (augment / prefix / stem), its class, the source words it renders, the agreement forms seen with it |

For all editions:

| file | one row per | holds |
|---|---|---|
| `editions.tsv` | edition | the source pointer (provider, edition, licence link) and the edition's figures: books, noun forms, patterns, classes found, share of noun words by basis, split-half check |
| `family/bantu/classes.tsv` | class x role x form x edition | every edition's class table in one file |
| `family/bantu/classes_by_language.tsv` | class x role x form x language | the same, joined over a language's editions: in how many editions the form occurs, its tokens, its `share` of all tokens of that class and role, its number-partner class |
| `family/bantu/classes_overview.tsv` | class | in how many languages the class was found, its number-partner classes with counts, how often its noun prefix is separable, the roles it was seen in |
| `family/bantu/nouns_by_source.tsv` | source word x edition | the noun that renders a Hebrew or Greek word in each edition, with its class |
| `family/slots.tsv`, `rows.tsv`, `tests.tsv`, `switches.tsv`, `sources.tsv` | see below | the structure of the family: the places in a word, the meanings the family can mark, Hebrew-side tests for them, the ways the languages differ, and the works cited |
| `languages.tsv` | language | Glottocode, Glottolog classification, our editions, whether Grambank covers it |
| `grambank_noun_class.tsv` | language x feature | Grambank's answers on noun class for the language, with the reference each rests on (45 of 102 languages) |
| `bibliography.tsv` | reference x language | the works behind those answers, plus the comparative works on the family |

### Columns that need a word
- `class`: the class number used in comparative Bantu studies (1-19). It is a label we give; the key of a class in an edition is
  `pattern`. `9/10` (nouns only): a noun written alike in singular and plural; the first number is its class where it is most often
  seen, the second its class in the other number. `2+10` (class tables): our method could not tell two classes apart in this language;
  one set of agreement forms goes with nouns we would expect in both.
- `pattern`: an id, per edition, for one set of agreement forms. Nouns that take the same forms share a pattern. Ids are per run and
  per edition; do not compare them across editions.
- `role`: `noun` (the noun's own prefix), `demonstrative`, `of` (the connective 'of'), `possessive`, `quantifier`, `subject` (the
  verb's subject marker).
- `numbered_by`: what the class number rests on: `pair+agreement`, `agreement`, `pair` (singular/plural pairing only), `none`.
- `p`: our confidence, 0-1.
- `basis` (nouns): what the noun's class rests on: `both` (agreement and prefix), `agreement`, `prefix`, or only candidates
  (`prefix (guess)`, `agreement (tie)`), in which case `class` is empty and `candidates` lists them.
- `animate_agreement` (nouns): `yes` when the noun agrees like a person (class 1/2) while its prefix belongs to another class.
- `locative_of` (nouns): for a class 16-18 form, the noun it is made from (Swahili mikononi -> mikono).
- `lexemes` (nouns): the source words the form renders, as `hbo:<Strong's>` / `grc:<Strong's>` = count.
- `agreement` (nouns): the agreement forms seen with the noun, `role:form=count`.

### The family structure tables (`family/*.tsv`)
- `slots.tsv`: places in a word (verb, noun, concord word), in order, with whether each is obligatory.
- `rows.tsv`: meanings the family can mark (a class, a tense, an extension...), each with its place, its usual shape (from a closed list:
  CV, V, N, ...), whether it can be tone only, its number and number partner, and `source_licence`: `open` (a CC BY 4.0 source
  states it, and only that source is cited), `closed` (cited as a fact from an all-rights-reserved work), `ours`.
- `tests.tsv`: Hebrew-side tests for each row, `<row>#<n>` (ids are never reused; a withdrawn test stays listed). Test values are
  the published codes of geza (formerly bcv-query) (bcv-commons/tanakh-clause-scheme, clause-scheme.toml). The tests are proposals; how often each holds is
  counted elsewhere.
- `switches.tsv`: ways the languages differ (for example whether nouns carry an augment), with the BMV parameter id where one matches.
- `sources.tsv`: the works cited, with page / table / section pointers only.
Every value is from a closed list; no prose and no form from a book is in these tables.

## Method (ours)
1. **Nouns.** A word counts as a noun when it renders a Hebrew or Greek noun in our alignments (lexeme-alignments).
2. **Singular and plural.** For each source noun, the edition's forms in singular and plural verses are paired. The part that
   differs at the front is a candidate prefix pair.
3. **Agreement.** Next to each noun we collect the words that agree with it: demonstratives, 'of', possessives, quantifiers, and the
   verb's subject marker (the verb that has the noun as its subject in the Hebrew or Greek). The front of those words is the
   agreement form. An 'of' form that never pairs with a possessive is set aside when its nouns show that it does not agree
   (Swahili `na` 'and, with' stands with nouns of every class); with too little evidence it is kept.
4. **Patterns.** Nouns are grouped by the agreement forms they take. A group is a pattern. A noun written alike in both numbers is
   read as two entries, singular and plural, when each number has enough evidence (8 'of' / possessive forms) and the two differ.
   Two ways to key the patterns are tried on two halves of the text; an edition keeps its earlier choice unless the other is clearly better.
5. **Class numbers.** A pattern gets a number from the pairings it takes part in (singular pattern <-> plural pattern), its nouns' own
   prefixes, and how its forms compare with the shapes each class number takes across Bantu. Those shapes come from the comparative
   literature; they guide the choice and never appear in the output. Among patterns that fit a class about equally, the largest takes
   it, unless it fits another class clearly better; a pattern whose 'of' and possessive forms differ from the class's own pattern does
   not take that class. A noun is counted singular or plural by its pattern only where the pattern is clearly of one number;
   otherwise by its own number in the source. Where this does not decide, the number is left empty or given as candidates.
6. **Checks without a gold standard.** The text is cut into two halves by verse; a noun should get the same class in both
   (split-half). The same noun form in two editions of one language should get the same class. Per-edition figures are in `editions.tsv`.
7. **Known answers.** For Swahili and Ndebele the result is compared with independent answer keys (counts only; the keys are not published).

No step copies a form from a grammar. Books guided where to look (that the front of a word carries the class, that agreement words
recur on a short list of stems); they are credited in `bibliography.tsv` and `family/sources.tsv`.

## Quality, honestly
- Split-half, nouns whose class rests on both agreement and prefix: median .93 for the 13 whole Bibles, .80 for the 109 New Testaments
  and partial Bibles. Over all nouns with a class: .86 and .77. Same noun form in two editions of a language: same class .84 (18 languages).
- Words with a class: median .78 of noun words (whole Bibles), .68 (New Testaments).
- Known answers (nouns with a class that the key also has): Swahili (swh_ulb) 910 right, 83 wrong (.92); Ndebele (nde_bib) 349 right,
  29 wrong (.92). Person nouns that agree like class 1/2 are counted right.
- The weakest step is 5: the number given to a pattern can change between runs; the pattern itself is more stable.
- Known gaps: animate plurals in ma- with no agreement seen (Swahili mafarisayo) come out as class 6; possessives of kin terms (Swahili mama yangu) follow their
  own rule and are not separated; editions with few verses have few patterns (some none).
- Classes 9/10 often show no separable prefix (the nasal is part of the stem); class 5 is often marked by a change at the start of the
  stem. Both are visible in the `separable` column.

## License
- **Tables made by us** (`<iso>/<edition>/*.tsv`, `editions.tsv`, `family/bantu/*.tsv`): **CC0-1.0**. They are derived, factual,
  type-level data (word forms with counts, class labels, statistics); they do not reproduce the running text of any edition (no verse
  references, no word order).
  Each `surface` and each agreement form is nonetheless a word form from a source translation, and those keep their own licences.
  `editions.tsv` carries a source pointer (provider / edition / licence link) for every edition; follow it for the authoritative
  terms. Pointing to a source does not by itself grant permission to derive from it.
- **Family structure tables** (`family/slots.tsv`, `rows.tsv`, `tests.tsv`, `switches.tsv`, `sources.tsv`): **CC BY 4.0**, credit
  "bcv-commons, Bantu family structure tables". Rows marked `source_licence=open` rest on CC BY 4.0 works, credited in `sources.tsv`.
- **languages.tsv, grambank_noun_class.tsv, bibliography.tsv**: taken from Glottolog 5.4 and Grambank v1.0, **CC BY 4.0**:
  - Glottolog 5.4: Hammarström, Forkel, Haspelmath & Bank, Max Planck Institute for Evolutionary Anthropology.
  - Grambank v1.0: Skirgård et al. 2023, Science Advances 9(16). Each answer carries its own reference.
- The Bible editions: as credited per edition in `editions.tsv`.
