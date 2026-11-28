"""Derive app fields for a charge row that's new in a DOJ table refresh.

Rebuilt 2026-11-27 to replace the lost dataset/generate.py. Existing rows keep
the classification they already have; these rules run only for rows the
updater adds, and every such row is marked for review.

  parse_sentence("16 MO,2,3 YRS OR J") -> {"y": 3, "m": 0, "d": 0}
  categorize("POSS F/ARM:FELON")       -> ["Weapons"]
  classify_new(row, texts)             -> row with base/expMax/flags/cats filled in
"""
from __future__ import annotations

import re

import common as C
import listrules as L

# ---------------------------------------------------------------- sentence -> maximum term
_UNIT = {"YR": "y", "YRS": "y", "YEAR": "y", "YEARS": "y", "MO": "m", "MOS": "m", "MONTH": "m", "MONTHS": "m",
         "DA": "d", "DAS": "d", "DAY": "d", "DAYS": "d"}
_DAYS = {"y": 365, "m": 30, "d": 1}
_GROUP = re.compile(r"((?:\d+\s*(?:,|-|OR|TO)?\s*)+?)\s*(YRS?|YEARS?|MOS?|MONTHS?|DAS?|DAYS?)\b")


def parse_sentence(s: str | None) -> dict | None:
    """Maximum fixed term in a DOJ sentence string, or None (life, death, fine only, blank)."""
    if not s:
        return None
    s = s.upper().strip()
    if "LIFE" in s or "DEATH" in s:
        return None
    s = re.sub(r"(\d)(YRS?|MOS?|DA)\b", r"\1 \2", s)          # "1YR" -> "1 YR"
    m = re.match(r"^\+?\s*(\d+)\s*YRS?\s+(\d+)\s*DAS?\b", s)     # "1 YR 1 DA"
    if m:
        return {"y": int(m.group(1)), "m": 0, "d": int(m.group(2))}
    best = None
    for nums, unit in _GROUP.findall(s):
        u = _UNIT[unit]
        n = max(int(x) for x in re.findall(r"\d+", nums))
        if best is None or n * _DAYS[u] > best[0] * _DAYS[best[1]]:
            best = (n, u)
    if best is None:
        return None
    out = {"y": 0, "m": 0, "d": 0}
    out[best[1]] = best[0]
    return out


# ---------------------------------------------------------------- categories
# Ordered: first match wins for the primary category; "Other" when nothing matches.
CATEGORY_RULES = [
    ("Homicide", r"\bMURDER|\bMRDR|\bMANSL|\bHOMICIDE"),
    ("Kidnapping", r"KIDNAP"),
    ("Robbery", r"\bROB(B|BERY)?\b|ROBBERY|CARJACK"),
    ("Burglary", r"\bBURG"),
    ("Arson", r"\bARSON|\bBURN\b|SET FIRE|FIRE:"),
    ("Sex Offenses", r"\bSEX|\bRAPE|SODOMY|\bSDMY|ORAL COP|\bL&L\b|LEWD|OBSC|INDECENT|PROST|PIMP|PANDER|\b290\b|MOLEST"),
    ("Weapons", r"F/ARM|FIREARM|\bWPN|WEAPON|\bGUN\b|KNIFE|DIRK|DAGGER|AMMO|AMMUNITION|EXPLO|DEST(RUCTIVE)? DEV|MACHINEGUN|ASSAULT WEAPON|BRASS KNUCK|SILENCER"),
    ("Drugs", r"C/SUB|CNTL SUB|CONTROLLED SUB|NARC|MARIJ|CANNABIS|\bDRUG|METH|COCAINE|HEROIN|OPIATE|PARAPH|PCP\b"),
    ("DUI & Vehicle", r"\bDUI\b|UNDER INFL|INTOX.*(DRIV|VEH)|\bDRV\b.*ALC|ALCOHOL.*DRIV"),
    ("Domestic & Family", r"SPOUS|COHAB|\bCHILD|\bCHLD|ELDER|DEP(ENDENT)? ADULT|\bMINOR|\bMNR\b|CUSTODY|DATING"),
    ("Assault & Battery", r"\bASSAULT|\bASLT|\bASSLT|\bBATT|\bBAT\b|\bADW\b|MAYHEM"),
    ("Theft & Fraud", r"THEFT|THFT|STOLN|STOLEN|FRAUD|\bFRD\b|DEFRAUD|FORG|EMBEZ|EMBZ|COUNTERFEIT|FALSE PRETENSE|IDENTITY|\bID\b.*OTHER|SHOPLIFT|EXTORT"),
    ("Public Order", r"DISTURB|LOITER|TRESPASS|DRUNK|RIOT|UNLAWFUL ASSEMBLY|PEACE|NOISE|LITTER|CURFEW|GRAFFITI|VANDAL"),
]
_CAT_RX = [(c, re.compile(p)) for c, p in CATEGORY_RULES]


def categorize(desc: str) -> list[str]:
    for cat, rx in _CAT_RX:
        if rx.search(desc.upper()):
            return [cat]
    return ["Other"]


# ---------------------------------------------------------------- new-row classification
def own_text_1170h(row: dict, texts: dict) -> bool:
    k = C.text_key(row)
    return bool(k and "subdivision (h) of Section 1170" in texts.get(k, ""))


def punished_under(row: dict):
    if row["code"] != "PC":
        return None
    for p in L.PUNISHED_UNDER:
        if row["base"] not in p.sections:
            continue
        if p.via == "PC 461(b)" and not ("SECOND" in row["desc"] or row["section"].startswith("460(b)")):
            continue                     # only second-degree burglary is a 1170(h) wobbler
        if p.firearm_exception and re.search(r"F/ARM|FIREARM", row["desc"]):
            continue
        return p
    return None


def classify_new(row: dict, texts: dict) -> dict:
    """Fill derived fields of a brand-new DOJ row. Conservative: flags default to 'N'
    unless a modeled list-statute clause says otherwise."""
    row["base"] = C.base_section(row["section"])
    row["expMax"] = parse_sentence(row.get("sentence")) if row["severity"] in ("F", "M") else None
    p = punished_under(row) if row["severity"] in ("F", "M") else None
    row["pc1170h"] = bool(p.pc1170h) if p else (row["severity"] == "F" and own_text_1170h(row, texts))
    row["wobbler"] = bool(p.wobbler) if p and row["severity"] == "F" else bool(re.search(r"\bOR J\b", row.get("sentence") or "")) and row["severity"] == "F"
    notes = {}
    for flag in ("serious", "violent", "sexReg"):
        exp, clause = L.expected(row, flag)
        row[flag] = exp if exp in ("Y", "C", "N") else "N"
        if clause is not None and exp in ("Y", "C"):
            notes[L.NOTE_KEY[flag]] = clause.explain(exp)
    row["superStrike"] = "N"
    row["strike"] = L.strike_from(row["serious"], row["violent"])
    row["notes"] = notes
    row["cats"] = categorize(row["desc"])
    return row
