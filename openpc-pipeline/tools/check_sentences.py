#!/usr/bin/env python3
"""Check each charge's maximum term against the punishment language in the statute.

  python3 tools/check_sentences.py            # writes review/sentences.csv, prints a summary

Needs cache/leginfo/reference.json (from `update.py texts`). For every felony
and misdemeanor row with a fixed maximum term, it collects punishment text:
  * the charged section itself
  * sections it points to ("punishable as provided in Section 193.5")
  * known punishment sections (459 -> 461, 487 -> 489, 192.5 -> 193.5, ...)
  * PC 18 / PC 19 defaults when the statute names no punishment
then extracts every maximum term mentioned (prison triads, county jail limits)
and asks whether the row's maximum is among them.

This is a screening tool. "mismatch" means the row's maximum doesn't appear in
the punishment language found, which may be a data error or a punishment set
somewhere this tool didn't look. "consistent" doesn't verify the right
subdivision. Nothing here changes data; confirmed errors go in corrections.json.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import common as C

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "eighteen": 18, "twenty": 20, "twenty-five": 25, "thirty": 30, "forty-five": 45, "sixty": 60, "ninety": 90}
NUM = r"(?:\d+|" + "|".join(sorted(map(re.escape, WORDS), key=len, reverse=True)) + r")"
UNIT = r"(years?|months?|days?)"
DAYS = {"y": 365, "m": 30, "d": 1}

# Charged section -> sections that set its punishment (PC unless prefixed).
PUNISHMENT_SECTIONS = {
    "PEN|187": ["PEN|190"], "PEN|192": ["PEN|193"], "PEN|192.5": ["PEN|193.5"], "PEN|211": ["PEN|213"],
    "PEN|261": ["PEN|264"], "PEN|459": ["PEN|461"], "PEN|460": ["PEN|461"], "PEN|484": ["PEN|489", "PEN|490"],
    "PEN|487": ["PEN|489"], "PEN|488": ["PEN|490"], "PEN|470": ["PEN|473"], "PEN|475": ["PEN|473"],
    "PEN|476": ["PEN|473"], "PEN|503": ["PEN|514", "PEN|489"], "PEN|506": ["PEN|514", "PEN|489"],
    "PEN|508": ["PEN|514", "PEN|489"], "PEN|532": ["PEN|489", "PEN|490"], "PEN|207": ["PEN|208"],
    "PEN|236": ["PEN|237"], "PEN|240": ["PEN|241"], "PEN|242": ["PEN|243"], "PEN|203": ["PEN|204"],
    "PEN|518": ["PEN|520"], "PEN|524": ["PEN|524"], "PEN|415": ["PEN|415"], "PEN|182": ["PEN|182"],
    "PEN|664": ["PEN|664"], "PEN|10851": ["VEH|10851"],
    "VEH|23152": ["VEH|23536", "VEH|23540", "VEH|23546", "VEH|23550", "VEH|23550.5"],
    "VEH|23153": ["VEH|23554", "VEH|23555", "VEH|23560", "VEH|23566"],
}
DEFAULT_FELONY = "PEN|18"
DEFAULT_MISD = "PEN|19"

# Offenses public defenders and defense counsel see most often (checked first). Base sections.
COMMON = """PEN|148 PEN|166 PEN|182 PEN|187 PEN|192 PEN|203 PEN|207 PEN|211 PEN|215 PEN|220 PEN|236 PEN|240 PEN|242
PEN|243 PEN|243.4 PEN|245 PEN|246 PEN|246.3 PEN|261 PEN|261.5 PEN|273.5 PEN|273.6 PEN|273a PEN|273d PEN|278.5
PEN|288 PEN|290 PEN|314 PEN|368 PEN|415 PEN|417 PEN|422 PEN|451 PEN|452 PEN|459 PEN|460 PEN|470 PEN|476a
PEN|484 PEN|487 PEN|488 PEN|490.2 PEN|490.4 PEN|496 PEN|503 PEN|518 PEN|530.5 PEN|594 PEN|597 PEN|602 PEN|646.9
PEN|647 PEN|653m PEN|664 PEN|666 PEN|666.1 PEN|69 PEN|136.1 PEN|186.22 PEN|12022 PEN|25400 PEN|25850 PEN|29800
PEN|29805 PEN|30305 PEN|32625 PEN|33215 PEN|21310 PEN|4573 PEN|4573.6 PEN|1320 PEN|1320.5
VEH|10851 VEH|12500 VEH|14601 VEH|14601.1 VEH|14601.2 VEH|14601.5 VEH|20001 VEH|20002 VEH|23152 VEH|23153
VEH|2800.1 VEH|2800.2 VEH|2800.4 VEH|23103 VEH|31 VEH|4462.5 VEH|10852
HSC|11350 HSC|11351 HSC|11351.5 HSC|11352 HSC|11357 HSC|11359 HSC|11360 HSC|11364 HSC|11366 HSC|11368
HSC|11370.1 HSC|11377 HSC|11378 HSC|11379 HSC|11379.6 HSC|11395 HSC|11550""".split()


def num(s: str) -> int:
    s = s.lower()
    return int(s) if s.isdigit() else WORDS[s]


def unit(s: str) -> str:
    return s[0].lower()


def maxima(text: str) -> dict:
    """{'felony': set(days), 'jail': set(days), 'life': bool} from punishment language."""
    t = " ".join(text.split())
    out = {"felony": set(), "jail": set(), "life": False}
    if re.search(r"\blife\b", t, re.I):
        out["life"] = True
    # Triads and lists: "16 months, or two or three years", "two, three, or four years", "3, 6, or 8 years"
    for m in re.finditer(r"((?:" + NUM + r"\s*(?:months?)?\s*(?:,|or|, or)?\s*){1,4})" + r"\s*" + UNIT, t, re.I):
        nums = re.findall(NUM, m.group(1), re.I)
        if not nums:
            continue
        ctx = t[max(0, m.start() - 160):m.start()].lower()
        val = num(nums[-1]) * DAYS[unit(m.group(2))]
        is_felony = ("state prison" in ctx or "1170" in ctx) and len(nums) >= 2 or ("state prison" in ctx[-80:])
        is_jail = "county jail" in ctx[-120:] and "1170" not in ctx[-60:]
        if is_felony and val >= 365:
            out["felony"].add(val)
        elif is_jail or val <= 365:
            out["jail"].add(min(val, 365) if val > 365 and is_jail else val)
    # "subdivision (h) of Section 1170" with no term named -> 16 months, 2 or 3 years (PC 1170(h)(1))
    for m in re.finditer(r"pursuant to subdivision \(h\) of Section 1170(?![^.;]{0,40}\b(?:years?|months?)\b)", t):
        out["felony"].add(3 * 365)
    # "in the state prison" with no term named -> PC 18 default
    if re.search(r"(?:imprisonment|imprisoned) in (?:the )?state prison(?![^.;]{0,60}\b(?:years?|months?|life)\b)", t, re.I):
        out["felony"].add(3 * 365)
    # county jail with no stated term -> one year in a wobbler clause is usually stated; leave it.
    return out


_REPEAT_WORDS = re.compile(r"\b(?:second or subsequent|prior conviction|previously been convicted|has been previously convicted|has a prior)\b", re.I)
_SENT_SPLIT = re.compile(r"(?<=[.;])\s+")


def sentences(text: str) -> list[str]:
    return _SENT_SPLIT.split(" ".join(text.split()))


class _Repeat:
    """Drops sentences about repeat offenders (they raise the maximum only for some defendants)."""
    @staticmethod
    def sub(_repl: str, text: str) -> str:
        return " ".join(s for s in sentences(text) if not _REPEAT_WORDS.search(s))


REPEAT = _Repeat()


def subdivision_text(text: str, section: str, base: str) -> str:
    """Text of the charged top-level subdivision ('(a)' of '166(a)(1)'), or '' if not found.
    Lines in reference text are paragraphs; a subdivision runs until the next line that
    starts with the following letter."""
    m = re.match(r"\(([a-z])\)", section[len(base):])
    if not m:
        return ""
    letter = m.group(1)
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith(f"({letter})")), None)
    if start is None:
        return ""
    nxt = chr(ord(letter) + 1)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(f"({nxt})")), len(lines))
    return "\n".join(lines[start:end])


def clauses_for_subdivision(text: str, letter: str) -> str:
    """Sentences elsewhere in the section that set the punishment for subdivision (letter)."""
    target = re.compile(r"\b(?:violation of|violates|violating|convicted under|described in|specified in)\s+(?:paragraph \(\d+\) of )?subdivision \(" + letter + r"\)", re.I)
    penalty = re.compile(r"\b(?:punish\w*|imprison\w*|misdemeanor|felony)\b", re.I)
    return " ".join(s for s in sentences(text) if target.search(s) and penalty.search(s))


def refs(text: str) -> list[str]:
    """Sections a statute points to for its punishment."""
    keys = []
    for m in re.finditer(r"(?:punish\w*|penalt\w*|sentenced)[^.;]{0,80}?(?:as (?:provided|prescribed|specified|set forth) in|under|pursuant to) (?:subdivision \([a-z0-9]+\) of )?Section (\d+(?:\.\d+)?[a-z]?)", text, re.I):
        sec = m.group(1)
        if sec != "1170":
            keys.append(f"PEN|{sec}")
    return keys


def main() -> int:
    ref_path = C.CACHE / "leginfo" / "reference.json"
    if not ref_path.exists():
        raise SystemExit(f"{ref_path} missing: run `update.py texts` first")
    ref = C.load_json(ref_path)
    rows = C.load_json(C.OFFENSES_JSON)
    corr = {c["id"]: c for c in C.load_json(C.CORRECTIONS_JSON).get("corrections", [])} if C.CORRECTIONS_JSON.exists() else {}
    common = set(COMMON)
    results = []
    for r in rows:
        if r["severity"] not in ("F", "M") or not r.get("expMax") or r.get("suppress"):
            continue
        key = C.text_key(r)
        if not key:
            continue
        lc = key.split("|")[0]
        own = (ref.get(key) or {}).get("text", "")
        bucket = "felony" if r["severity"] == "F" else "jail"
        # Narrowest punishment language first: the charged subdivision, then clauses aimed at it,
        # then the whole section and the sections it points to. Repeat-offender clauses are dropped.
        sub = subdivision_text(own, r["section"], r["base"]) if own else ""
        letter = (re.match(r"\(([a-z])\)", r["section"][len(r["base"]):]) or [None, None])[1]
        aimed = clauses_for_subdivision(own, letter) if own and letter else ""
        sources, found = [], {"felony": set(), "jail": set(), "life": False}
        # A section that opens "every person who commits any of the following is guilty of ... a
        # misdemeanor" (PC 647) and names no term for the charged subdivision gets the PC 19 default.
        lead = own.split("\n(a)")[0] if own else ""
        if sub and r["severity"] == "M" and not maxima(REPEAT.sub(" ", sub + " " + aimed))["jail"] \
                and re.search(r"\bmisdemeanor\b", lead, re.I) and not maxima(lead)["jail"]:
            sub, aimed = "", ""
            found["jail"] = {180}
            sources = [key, "PEN|19 (default: 6 months)"]
        for label, text in (() if found["jail"] else ((key + " " + r["section"][len(r["base"]):], sub + " " + aimed), (key, own))):
            if not text.strip():
                continue
            f = maxima(REPEAT.sub(" ", text))
            if f[bucket]:
                found, sources = f, [label]
                break
        if not found[bucket]:
            extra = PUNISHMENT_SECTIONS.get(key, []) + [k.replace("PEN|", lc + "|") if lc != "PEN" else k for k in refs(own)]
            texts_ = [ref[k]["text"] for k in extra if k in ref]
            if texts_:
                found = maxima(REPEAT.sub(" ", " ".join(texts_)))
                sources = [k for k in extra if k in ref]
        if not found[bucket]:
            scope = sub or own
            says = "misdemeanor" if re.search(r"guilty of a misdemeanor|is a misdemeanor|punishable as a misdemeanor", scope, re.I) else \
                   "felony" if re.search(r"guilty of a felony|is a felony|punishable as a felony", scope, re.I) else ""
            if r["severity"] == "M" and (says == "misdemeanor" or not says):
                found[bucket] = {180}
                sources.append("PEN|19 (default: 6 months)")
            elif r["severity"] == "F" and (says == "felony" or not says):
                found[bucket] = {3 * 365}
                sources.append("PEN|18 (default: 16 months, 2 or 3 years)")
        if own:
            sources.insert(0, key) if key not in " ".join(sources) else None
        e = r["expMax"]
        have = e["y"] * 365 + e["m"] * 30 + e["d"]
        cands = sorted(found[bucket])
        if not own:
            status = "no statute text"
        elif have in cands or (r["severity"] == "M" and have == 365 and 365 in cands):
            status = "consistent"
        elif not cands:
            status = "no punishment language found"
        else:
            status = "mismatch"
        fmt = lambda d: (f"{d // 365} yr" if d % 365 == 0 else f"{d // 30} mo" if d % 30 == 0 and d < 365 else f"{d} days")
        results.append({
            "priority": "common" if key in common else "",
            "status": status, "id": r["id"], "code": r["code"], "section": r["section"], "type": r["severity"],
            "desc": r["desc"], "sentence": r["sentence"], "app_max": fmt(have),
            "statute_maxima": ", ".join(fmt(d) for d in cands), "sources": " ".join(sources),
            "dojSentence": r.get("_dojSentence", ""), "corrected": "yes" if r["id"] in corr else "",
        })
    order = {"mismatch": 0, "no punishment language found": 1, "no statute text": 2, "consistent": 3}
    results.sort(key=lambda x: (x["priority"] != "common", order[x["status"]], x["code"], x["section"]))
    out = C.PIPELINE / "review" / "sentences.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    from collections import Counter
    allc = Counter(x["status"] for x in results)
    comc = Counter(x["status"] for x in results if x["priority"] == "common")
    print(f"checked {len(results)} rows: " + ", ".join(f"{k} {v}" for k, v in allc.most_common()))
    print(f"common offenses ({sum(comc.values())} rows): " + ", ".join(f"{k} {v}" for k, v in comc.most_common()))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
