# Open questions for attorney review

Questions from the 2026-11-27 audits that weren't changed because they turn on
judgment or need a source the pipeline doesn't have. Every change that *was*
made is in `data/corrections.json` (214 entries) or `data/additions.json`, with
its reason and the statute language it rests on.

## Resolved on 2026-11-27 (for the record)

* The 27 PC 1170(h) fixes that rested on PC 461(b), 489(c) and 514 were checked
  against the statute text: all correct.
* PC 273j: PC 273j(c) makes both offenses misdemeanors. DOJ's new felony rows
  are suppressed, and the misdemeanor rows say why.
* 116 wobbler flags were confirmed from the punishment clause and corrected, plus
  6 PC 1170(h) flags.
* Sentence errors corrected from statute text: PC 288(b)(1) and (b)(2) (5, 8 or
  10 years, not 3, 6 or 8); PC 597(b) misdemeanor (up to one year). VC 20001(a)
  now notes the 2-, 3- or 4-year term for death or permanent, serious injury.
* Statute text was refreshed to the 2026-11-22 export. The old text showed future
  versions of PC 451.5 (operative 2029) and VC 22352 (operative 2031); current
  versions are now shown.

## 1. Serious-felony readings: decided by attorney review, 2026-11-27

Encoded in `tools/listrules.py` (notes say "attorney review") and applied in
`corrections.json`, so audits now enforce them:

* **Serious "Yes":** PC 289(a)(2) and 289(j) (kept); 286(c)(1) and 287(c)(1) (victim
  under 14 and 10+ years younger); 286(c)(3), 287(c)(3), 287(d)(1)(B) (threat to
  retaliate, as duress or menace); 287(d)(1)(C) (in concert, incapable victim);
  286(k), 287(k), 289(g) (threat of official action); 245.5(c) (stun gun or taser
  assault on a school employee, within 1192.7(c)(32)).
* **Serious "No":** the 286, 287 and 289 forms for a victim under 18, a victim under
  16 with a defendant 21+, confinement, incapacity from a mental disorder or
  disability, an unconscious or unaware victim, intoxication, and impersonation.
  None is violent, so none is a strike.
* **"Cond.":** the generic PC 286(a) row.

## 2. Remaining wobbler candidates (129 rows)

Of the 263 felony rows whose DOJ sentence ends "OR J" without a wobbler flag,
18 were fixed with the theft and forgery 1170(h) corrections and 116 were
confirmed from the statute text. The statute didn't settle these 129 at the
clause level:

* 28 where the charged subdivision's punishment clause doesn't offer county jail
  in the same sentence (e.g. PC 459.5(a) with priors; PC 502(c) computer crimes)
* 24 where the section mixes wobbler and straight-felony clauses
* 71 with no wobbler language in the section or its punishment sections
  (punishment may be elsewhere, or DOJ's "OR J" is wrong)
* 6 with no statute text (repealed or renumbered sections)

## 3. Sentence ranges (`review/sentences.csv`)

`tools/check_sentences.py` screened 4,145 rows against the statute text:
3,406 consistent, 671 flagged, 68 with no text or no punishment language
found. The screen is noisy. Patterns already checked by hand and found
**correct in the app**:

* misdemeanors punished under the PC 19 default (6 months) whose section has a
  one-year term for repeat offenders or another subdivision (PC 166(a), 261.5(b),
  368(c), 484/490 petty theft, 503, 647, 1320(a))
* felonies under PC 18's 16 months, 2 or 3 years where the statute says "county
  jail ... or in the state prison" with no term (PC 136.1(a)/(b), HS 11550(e),
  VC 20001(b)(1), 166(c)(4) under 1170(h))
* DUI with injury minimum terms (VC 23153 misdemeanor: 90 days to 1 year)
* PC 290 failure to register (punished under 290.018), HS 11351.5 (3, 4 or 5 years)

Start with rows marked `common` in the CSV, then the rest by code. Unresolved
common rows: PC 518(a) as a misdemeanor (PC 520 makes extortion a felony; no
misdemeanor form found), PC 186.22(b)(1) as a charge row, PC 30305(b)(1).

## 4. Individual rows

* `pc-373` PC 484(a) "THEFT OF PROP AFTER PRIOR": petty theft with a prior is
  PC 666 ("county jail ... or in the state prison"). Left non-1170(h). Is the
  484(a) citation right?
* `pc-1127` PC 504, embezzlement by a public officer: left non-1170(h); PC 514
  sends public-funds embezzlement to state prison.
* `pc-3695` PC 236.1(c): serious "Yes" kept; 1192.7(c)(42) excepts 236.1(c)(1)
  where the defendant was a trafficking victim at the time.
* PC 132.5 has two parallel active versions in leginfo (2004 and 2016); the app
  now shows the 2016 one.

## 5. DOJ refresh (applied 2026-11-27)

* 626 rows have a different sentence in `macrcode.csv` than the app; the app's
  sentences were kept and DOJ's value is in `_dojSentence` in `data/offenses.json`.
  Spot checks favor the app (e.g. PC 192.5(b): PC 193.5(b) says 16 months, 2 or 4
  years; DOJ says 16 months, 2 or 3).

## 6. Court holidays (app code)

* **Farmworkers Day 2027.** Gov. Code 6700 sets March 31 and CCP 135 makes it a
  judicial holiday; CCP 135 lets the Judicial Council choose another day only
  for holidays falling on a weekend. March 31, 2027 is a Wednesday, yet the
  Council's calendar closes courts Friday, April 9. The app follows the court
  calendar and warns on both dates. Ask the Judicial Council which governs.
* **Dec. 31, 2027.** Observing Saturday Jan. 1, 2028 on the Friday before is the
  Council's call under CCP 135; its 2027 schedule doesn't list it yet.
* **Years before 2026** use today's holiday list (the app warns).
