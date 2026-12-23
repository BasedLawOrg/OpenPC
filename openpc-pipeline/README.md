# Open P.C. data pipeline

Builds the data block inside `../OpenPC.html` from three files, and refreshes
those files from the official sources. Rebuilt 2026-11-27. The original
pipeline was lost, so the data embedded in the 2026-11-08 app became the
starting point (`archive/OpenPC-2026-11-08-original.html.gz` is that app,
untouched).

Python 3.10+, standard library only.

```
openpc-pipeline/
  data/offenses.json      DOJ-derived charge rows   written by update.py (and extract.py once)
  data/additions.json     hand-made rows            written by people only (enhancements etc.)
  data/texts.json         statute text in the app   written by update.py (and extract.py once)
  data/meta.json          provenance                written by update.py (and extract.py once)
  data/corrections.json   hand-verified fixes       written by people only; applied last
  tools/rebuild.py        base + additions + corrections -> OpenPC.html (data block only)
  tools/update.py         refresh base data from DOJ / leginfo
  tools/check_sentences.py  screen sentence ranges against statute text -> review/sentences.csv
  tools/punishment_diff.py  compare every felony's full punishment with the statute -> review/punishment_diff.csv
  tools/misdemeanor_diff.py  the same comparison for misdemeanors -> review/misdemeanor_diff.csv
  tools/listrules.py      list-statute clauses (1192.7(c), 667.5(c), 290(c)) used to explain, audit, classify
  tools/generate.py       derives fields for rows that are new in a DOJ refresh
  tools/embed.py          writes the data block and proves nothing else in the page changed
  tools/extract.py        one-time bootstrap from an app file
  cache/                  downloads and cache/leginfo/reference.json (full codes, pipeline only; gitignored)
  review/sentences.csv    output of check_sentences.py
  review/punishment_diff.csv      output of punishment_diff.py
  review/punishment_triage.json   what a reader concluded about each flagged row; written by people
  review/punishment_sections.json punishment sections missing from texts.json, from the leginfo export
  review/punishment_fixes_applied_2026-12-22.csv the 181 corrections applied that day, before and after
  review/misdemeanor_diff.csv, _triage.json, _sections.json  the same three files for misdemeanor_diff.py
  review/misdemeanor_fixes_applied_2026-12-22.csv  the 269 corrections applied that day, before and after
  review/misdemeanor_judgment_calls_2026-12-22.csv  the judgment calls and the attorney's decision on each
  review/infraction_fixes_applied_2026-12-22.csv  the 41 infraction-row fixes applied that day
  review/infraction_judgment_calls_2026-12-22.csv  35 infraction rows and the attorney's decision on each
  tests/                  python3 -m unittest discover -s tests -v
  REVIEW.md               open legal questions for an attorney
```

A correction can also set `"suppress": true` to keep a DOJ row that contradicts
the statute out of the app (the row stays in `offenses.json`, and rebuild lists it).

`update.py texts` picks, for each section, the version operative on the as-of
date, using the operative and repeal dates in leginfo's history line ("Operative
January 1, 2031", "Repealed as of ..."). It lists charged sections with dated
future versions so you can re-run with `--as-of` when they take effect. Laws
taking effect January 1, 2027 weren't in the export yet on 2026-11-27, so
re-run `update.py texts --fetch` in January.

## Everyday commands

Run from `openpc-pipeline/`:

```bash
python3 tools/rebuild.py
```

```bash
python3 tools/rebuild.py --check --strict
```

The first writes the app. The second writes nothing and fails if the app is
stale, a correction no longer fits its row, or a row disagrees with the
list-statute clauses. GitHub Actions runs it and the tests on every push to
`main` and every pull request (`.github/workflows/tests.yml`).

## Refreshing from the sources

DOJ offense code tables (about 1.2 MB, asks before downloading):

```bash
python3 tools/update.py doj --fetch --dry-run
```

```bash
python3 tools/update.py doj --fetch
```

Or with files you downloaded yourself from
<https://oag.ca.gov/law/code-tables>: `--chsoff chsoff.csv --macrcode macrcode.csv`.

Statute text from the Legislature's bulk export (about 1.2 GB, asks first):

```bash
python3 tools/update.py texts --fetch
```

Or `--pubinfo path/to/pubinfo_2025.zip`. Then run `rebuild.py`.
`update.py status` summarizes what's there.

The DOJ publishes no record layout. The column positions in `update.py` were
inferred from the files and checked against the live tables on 2026-11-27: a
dry run matched 5,784 of 5,786 DOJ rows to existing rows with no description
changes. `update.py doj` refuses to write if it parses fewer than half as many
rows as the base has.

**Sentences are kept, not overwritten.** The original data took sentence
ranges from another DOJ source. 626 rows disagree with `macrcode.csv`, and
none of their values appear in macrcode for that section. So an update only
fills blank sentences and gives sentences to new rows. Where macrcode
disagrees, its value goes in `_dojSentence` for review, and
`--take-doj-sentences` adopts them all.

The leginfo reader follows the Legislature's own load script
(`LAW_SECTION_TBL.dat`, tab-separated, backtick-quoted, content in `.lob` XML
files). So far it's tested only against a synthetic export built to that
layout, so read the first `update.py texts --dry-run` report closely.

## Why corrections can't be lost

* **Separate file, applied last.** No tool opens `corrections.json` for
  writing (a test enforces this). `rebuild.py` applies every entry on top of
  the base, every time.
* **Fingerprints.** Each entry records the row's code, section, type and
  description. If the row at that id no longer matches, rebuild finds it by
  fingerprint. If it can't, the build stops and the app is left alone.
* **Stable ids.** `update.py` matches DOJ rows to existing rows (by DOJ offense
  code once known, then code + section + type + literal) and only gives new
  ids to rows that are really new.
* **Protected fingerprints.** An update never changes the code, section, type
  or description of a corrected row. A DOJ revision is parked in `_dojDesc`
  and reported.
* **Drift is reported.** If the base value under a correction changes, rebuild
  warns that the fix needs another look but keeps applying it. If the base now
  agrees with the fix, it says the entry can be retired.
* **The app code is never touched.** `embed.py` replaces only the text between
  `/* OPC:DATA:BEGIN */` and `/* OPC:DATA:END */`. After writing, it reads the
  file back and aborts unless everything else is byte-identical and the data
  round-trips.

## Adding a correction

Add an entry to `data/corrections.json`:

```json
{
  "id": "pc-168",
  "match": {"code": "PC", "section": "245(a)(4)", "severity": "F", "desc": "ADW/FORCE:POSSIBLE GBI"},
  "set": {"serious": "C", "strike": "C", "notes.serious": "Why, in a sentence the app can show."},
  "was": {"serious": "Y", "strike": "Y", "notes.serious": "cited in list statute"},
  "why": "...", "source": "...", "group": "...", "date": "YYYY-MM-DD"
}
```

Then run `rebuild.py`. Keep `strike` consistent: it's "Y" if serious or violent
is "Y", "C" if either is "C", otherwise "N". The audit checks this.

## When a list statute changes

Edit the clause table in `tools/listrules.py`, then run
`rebuild.py --check --strict`. The audit lists every row the new text
disagrees with. Fix those with corrections.
