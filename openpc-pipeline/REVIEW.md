# Open questions for attorney review

Questions from the 2026-11-27 audits that weren't changed because they turn on
judgment or need a source the pipeline doesn't have. Every change that *was*
made is in `data/corrections.json` (1,316 entries) or `data/additions.json`, with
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
* PC 290 failure to register (punished under 290.018)

HS 11351.5 was on this list as 3, 4 or 5 years. That was wrong: the current text
says 2, 3 or 4 years. Fixed on 2026-12-22 (`hs-1896`).

Start with rows marked `common` in the CSV, then the rest by code. Unresolved
common rows: PC 518(a) as a misdemeanor (PC 520 makes extortion a felony; no
misdemeanor form found), PC 186.22(b)(1) as a charge row, PC 30305(b)(1).

### Punishment diff (`review/punishment_diff.csv`)

`tools/punishment_diff.py` compares each felony's full term list, life terms,
wobbler flag and 1170(h) flag with the statute, not just the maximum. It covers
all 1,357 felony rows the app shows. Punishment sections missing from `texts.json` are
in `review/punishment_sections.json`, copied from the official leginfo export
(`pubinfo_2025.zip`, 2026-11-30). A dry run of `update.py texts` against that export on
2026-12-22 found all 2,901 embedded texts unchanged.

The `reading` column says what was concluded for each flagged row: `fix` (not yet
applied), `fixed`, `attorney` or `ok`. On 2026-12-22, 164 rows were corrected from the
statute text and 206 more by attorney decision, including 31 rows hidden because the
cited section doesn't support them (24 are PC 602 felonies). PC 18, 126, 193, 193.5,
311.9 and 520, first read on FindLaw, were confirmed on leginfo.

Later the same day, 181 more rows (125 felony, 56 misdemeanor) were corrected from the
official export: wobbler flags, 1170(h) flags and three misdemeanor terms
(`review/punishment_fixes_applied_2026-12-22.csv`). Then, by attorney decision, three felony
rows with no felony in the statute were hidden (CI 1812.116(a), HS 11157, HS 11166), two
were relabeled misdemeanors (HS 11152, PC 529.5(b)), and three misdemeanor rows were fixed.
The firearm-transfer rows PC 27510(a), 27520 and 27545 now show the usual punishment under
PC 27590, with notes on the exceptions.
PC 337.8 is marked 1170(h), inferred from PC 337.7, with a note.
Twenty rows citing sections no longer in the code (17 felony, 3 misdemeanor) are kept with a
note naming the replacement, if any. DOJ's "PC 314.1" is now PC 314(1), sex registration Yes.

"FC" is the Financial Code. The app and `tools/common.py` had it as the Family Code, so five
escrow rows showed child-support law; both now say `FIN`, and `texts.json` has FIN 2152, 17200
and 17414 (export of 2026-11-30) in place of FAM 17200 and 17414.

The four escrow misdemeanor rows (`fc-1345`, `fc-1347`, `fc-1392`, `fc-1477`) are marked as
wobblers under Financial Code 17700, with a note that it takes a willful violation.

No rows from the punishment diff are waiting for a decision.

### Misdemeanor diff (`review/misdemeanor_diff.csv`)

`tools/misdemeanor_diff.py` does the same for all 3,019 misdemeanor rows, against the export
of 2026-11-30, and also reports where the row says only a fine. On 2026-12-22 it was read and,
with the attorney's approval, the first group below was applied:

* 269 corrections, applied (200 sentences, 69 wobbler or 1170(h) flags only) in
  `review/misdemeanor_fixes_applied_2026-12-22.csv`.
* All 122 judgment calls are decided. They are in `review/misdemeanor_judgment_calls_2026-12-22.csv`,
  with the ruling in the `decision` column.
* Infraction rows: all 1,393 checked on 2026-12-22 and all questions decided. 41 fixes applied: 30 rows
  relabeled as misdemeanors, 7 corrected (penalty, mark or section) and 4 hidden because the statute allows
  no infraction. List: `review/infraction_fixes_applied_2026-12-22.csv`. The attorney's ruling on each of 35
  more rows is in the `decision` column of `review/infraction_judgment_calls_2026-12-22.csv`.
* Decided: 17 infraction rows carry a note saying what makes them a misdemeanor: 15 overweight rows
  (VC 40000.23(c)), VC 5753(c)(1) and HNC 655(a). VC 35655.6(a) stays as it was.
* Decided: VC 34520(c), (f) and (g) are misdemeanors if willful (34520(i)). The infraction row for (b) is
  hidden; the misdemeanor row for (b)(1) covers it.
* Decided: a fine-only offense the statute never calls an infraction is a misdemeanor (PC 17(a); Tracy v.
  Municipal Court (1978) 22 Cal.3d 760, 766). Applied to 8 rows: BP 650.01(c), PC 597.7(a), 597.9(a) and (b),
  653aa(b), 22625(a), 30605(a), 30610(a). PC 22610(c)(1) and 25145(a) stay infractions with a note, because
  those statutes call only a later violation a misdemeanor.
* Decided: the infraction row for VC 34501.3(a)(2) is hidden (VC 40000.21(g)); the misdemeanor row stays.
* Decided: HS 104559.5(b)(1) carries a "no criminal penalty found" note (civil penalties only), and EC 48900
  is hidden because it lists grounds for suspending a pupil.
* Not checked: charges missing from the app. One was noticed: BP 25658(c).
* Decided: ten election rows (ELEC 18201, 18203, 18204, 18400, 18568(c)-(h)) keep FINE. The
  sections name no county-jail term; PC 18(b) would arguably allow up to one year.
* Decided: where a statute sets jail with no maximum, the app shows one year (PC 19.2). Applied to
  PC 172b, 172d, 243.9(a), VC 10851.5, WI 1768.85(a) and 14107(b)(1).
* Decided: 44 misdemeanor rows that are a felony only at a higher value, with a prior, or with
  some other added fact are no longer marked as wobblers.
  The same pass corrected the terms of PC 647(b)(3), 29610(a) and 27510(a) (misdemeanor rows).
* Decided: the six security guard rows (BP 7583.3, 7583.12) show up to one year or a fine, under
  BPC 7587.13. The fines in 7587.9 are administrative.
* Decided: the PC 484e(a) and (b) misdemeanor rows show petty theft (PC 490.2): six months, not a
  wobbler. The felony rows cover grand theft.
* Decided: 16 Vehicle Code misdemeanor rows are relabeled as infractions (VEH 40000.1): they are not on
  the misdemeanor lists and carry no jail term. Five permit rows stay misdemeanors (VEH 35784(f), 35784.5).
* Decided: 19 rows with a wrong section, penalty or label (question 7 in the CSV). Four of them are hidden:
  HS 11594, HS 11362.3(a)(7), VC 28150(a) and VC 11515(c) (misdemeanor rows).
* Decided: ten rows whose own section states no penalty (question 8 in the CSV). Four are right as shown,
  PC 30363, SH 225.5(a) and WI 6603.5 carry a "no criminal penalty found" note, and PC 727, PC 978.5
  (misdemeanor row) and WI 777(a)(2) are hidden because they are procedures.
* 122 rows had no statute text to compare (101 cite the California Code of Regulations).

Rows the tool matched were not each read by a person.

## 4. Individual rows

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
