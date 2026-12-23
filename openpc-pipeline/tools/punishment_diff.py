#!/usr/bin/env python3
"""Compare every felony's sentence with the punishment in the statute text.

  python3 tools/punishment_diff.py              # writes review/punishment_diff.csv, prints a summary
  python3 tools/punishment_diff.py --id pc-43   # explain one row (repeatable)
  python3 tools/punishment_diff.py --base       # compare the raw DOJ-derived rows, before corrections

Reads data/texts.json (plus cache/leginfo/reference.json, the full codes, when
update.py has built it). For each felony it finds the narrowest punishment
language that applies: the charged subdivision, then the text it sits under,
then sentences elsewhere in the section aimed at it, then the whole section,
then the section that sets the punishment. It compares:

  term      the whole list (3, 5 or 7 years), not just the maximum
  life      life, life without parole, death, and "N years to life"
  wobbler   county jail offered as an alternative in the same punishment clause ("fine only": a fine is
            the only alternative to prison)
  1170(h)   county-jail felony or state prison

check_sentences.py compares only maximums and skips life terms; this doesn't.

Results (the `result` column):
  match       the row's punishment is the one the statute gives
  MISMATCH    the statute gives something else
  one of      the text in scope sets several punishments and the row shows one
              (or some) of them; read the row to see whether it needs the others
  elsewhere   the section doesn't set the punishment, and the section that does
              isn't in texts.json
  no text     no statute text for the section
  no sentence the DOJ string is blank or N/A

A mismatch is a reason to read the statute, not proof of an error. Readings are
kept in review/punishment_triage.json and copied into the CSV. This tool never
writes that file, or anything in data/.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter

import common as C
import rebuild as R
from check_sentences import PUNISHMENT_SECTIONS, WORDS

TRIAGE_JSON = C.PIPELINE / "review" / "punishment_triage.json"
OUT_CSV = C.PIPELINE / "review" / "punishment_diff.csv"
DEFAULT = (16, 24, 36)                     # PC 18(a), PC 1170(h)(1)
EXTRA_JSON = C.PIPELINE / "review" / "punishment_sections.json"
# Charged section -> punishment section, beyond check_sentences.py's table.
PUNISHED_IN = {f"PEN|{s}": [f"PEN|{p}"] for p, secs in {
    "473": "471 472 484f", "126": "118 118a 127 129", "206.1": "206", "520": "522 523", "514": "504",
    "489": "484 484.1 484c 484e 484g 484h 485 487a 487e 487h 487i 487k 487m 502.5 504a 505 507 503 506 508 530 332 538 642 496c",
    "290.018": "290.002 290.006 290.010 290.011 290.012 290.013 290.014 290.015",
}.items() for s in secs.split()} | {"INS|1733": ["PEN|489"], "BPC|22753": ["PEN|489"], "HSC|44059": ["PEN|126"],
    "WIC|11054": ["PEN|126"], "PEN|334": ["PEN|489"], "PEN|337.4": ["PEN|489"]} | {f"{p.split('|')[0]}|{s}": [p] for p, secs in {
    "BPC|11023": "11010 11018.2 11019 11022",
    "BPC|17511.9": "17511.12 17511.3",
    "BPC|17550.19": "17550.14",
    "BPC|4336": "4060",
    "BPC|585": "580 581",
    "BPC|7739": "7737",
    "CORP|14024": "14022 14023",
    "CORP|25540": "25110 25230 25232.2 25235 25400 25401 25404",
    "CORP|31410": "31110 31119 31125 31200 31201 31202 31203 31204",
    "CIV|1695.8": "1695.6",
    "CIV|1812.125": "1812.116",
    "CIV|2945.7": "2945.4",
    "FAC|17701": "17551",
    "FAC|18932": "18848",
    "GOV|1097": "1090",
    "GOV|66499.31": "66499.30",
    "HNC|668": "655 656.2 656.3",
    "HSC|109370": "109290 109300 109365",
    "HSC|11374": "11152 11157 11166",
    "HSC|11371": "11154 11155 11156",
    "HSC|11371.1": "11173 11174",
    "HSC|12700": "12677",
    "HSC|25191": "25160 25163",
    "INS|1814": "1800 1800.7 1800.75",
    "LAB|3218": "3215",
    "UIC|2122": "2101 2102 2106 2107 2108 2109 2110 2110.5 2114 2116 2121",
    "PEN|25110": "25100",
    "PEN|27590": "27500 27505 27510 27515 27520 27545 27585",
    "PEN|29700": "29610 29650",
    "PEN|30725": "30720",
    "PEN|313.4": "313.1",
    "PEN|33": "32",
    "PEN|33215": "33210",
    "PEN|283": "281",
    "PEN|423.3": "423.2",
    "PEN|478": "477",
    "PEN|570": "571",
    "PEN|639": "641",
    "PEN|337.7": "337.8",
    "VEH|23550": "23152",
    "VEH|23554": "23153",
    "VEH|2478": "2470 2472 2474 2476",
    "WIC|10980": "11483",
}.items() for s in secs.split()}

NUM = r"(?:\d+|" + "|".join(sorted(map(re.escape, WORDS), key=len, reverse=True)) + r")\b"
_UNIT = r"(?:years?|months?)"
# "16 months, or two or three years" / "3, 6, or 8 years" / "two years, three years, or four years"
TERM_LIST = re.compile(rf"\b({NUM}(?:\s*{_UNIT})?(?:\s*(?:,\s*or|,|or)\s*(?:for\s+)?(?:a term of\s+)?{NUM}(?:\s*{_UNIT})?)*\s*{_UNIT}|{NUM}\s*{_UNIT}(?:\s*(?:,\s*or|,|or)\s*(?:for\s+)?{NUM}\s*{_UNIT})*)\b", re.I)
YEAR_AND_DAY = re.compile(r"\b(?:one|1) year and (?:one|1) day\b", re.I)
TO_LIFE = re.compile(rf"\b({NUM})[\s-]*years?[\s-]*to[\s-]*life\b", re.I)
LWOP = re.compile(r"\blife(?: imprisonment)?,? without (?:the )?possibility of parole|life without parole", re.I)
LIFE = re.compile(r"\b(?:for (?:a term of )?life\b|life imprisonment|imprisonment for life|term of life|life with the possibility of parole)", re.I)
DEATH = re.compile(r"\b(?:punish(?:able|ed) (?:by|with) death|shall (?:be|suffer) death|penalty of death|death or (?:life )?imprisonment)", re.I)
H1170 = re.compile(r"subdivision \(h\) of (?:Penal Code )?Section 1170\b", re.I)
PRISON = re.compile(r"\bstate prison\b", re.I)
JAIL = re.compile(r"\b(?:county|city|local) jail\b|\bcounty jail\b|\bjail\b", re.I)
IMPRISON = re.compile(r"\bimprison|\bconfine|\bpunish|\bsentence|\bterm\b", re.I)
ADDITIONAL = re.compile(r"\b(?:additional (?:and consecutive )?term|additional (?:punishment|imprisonment|period)|additional and consecutive|in addition and consecutive|in addition to (?:any other|the) (?:punishment|sentence|penalt)|sentence enhancement)", re.I)
# "a felony punishable by death" describes some other crime.
OTHER_CRIME = re.compile(r"(?<!is a )(?<!guilty of a )(?<!be a )\b(?:felony|offense|crime|charge)s?(?: that (?:is|was)| is| was)? punish(?:able|ed) (?:by|with) (?:death|(?:imprisonment in the state prison for )?life)[^,.;]*", re.I)
# Prison is mentioned, but not as this offense's punishment.
NOT_PUNISHMENT = re.compile(r"\b(?:probation|parole period|released on parole|eligible for (?:release|parole)|confined in (?:the |a |any )?(?:state prison|county jail)|(?:prisoner|inmate) (?:in|of|confined)|person confined)", re.I)
# ...unless the sentence also states a punishment outright.
STATED = re.compile(r"\bimprison(?:ment|ed) (?:pursuant to|under|in accordance with|as provided in) (?:subdivision \(h\)|another)|\b(?:by |either )imprisonment in (?:the|a) (?:state prison|county jail)|\bor in the state prison|imprisoned in the state prison", re.I)
REPEAT = re.compile(r"\b(?:second or (?:any )?subsequent|subsequent (?:conviction|violation|offense)|prior (?:conviction|violation|felony)|previous(?:ly)? (?:been )?convict|been (?:previously )?convicted|previous conviction|one or more (?:prior|times))", re.I)
PRIOR_DESC = re.compile(r"PRIOR|\bPRI?\b|W/PR|SUBS|\b2ND\b|\bREPEAT", re.I)
MISD = re.compile(r"[^.;:]*\b(?:guilty of|is|as) a misdemeanor[^.;]*", re.I)
FELONY = re.compile(r"\b(?:is|are|be|guilty of|punish(?:ed|able) as) (?:either )?(?:a )?(?:misdemeanor or )?(?:a )?felony\b", re.I)
# "...county jail for not more than one year, and by a fine; or by imprisonment in the state prison" is one clause.
SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z(“\"]|or\b|and\b)(?!or (?:by|in|for|a term)\b)")


def number(s: str) -> int:
    s = s.lower()
    return int(s) if s.isdigit() else WORDS[s]


# ------------------------------------------------------------------ statute text -> subdivisions
def kind_of(label: str, stack: list) -> int:
    """0 = (a), 1 = (1), 2 = (A), 3 = (i)."""
    if label.isdigit() or re.fullmatch(r"\d+\.\d+", label):
        return 1
    if label.isupper():
        return 2
    if re.fullmatch(r"[ivx]+", label) and stack and stack[-1][0] in (2, 3):
        return 3
    return 0 if len(label) == 1 else (3 if re.fullmatch(r"[ivx]+", label) else 0)


def outline(text: str) -> list[tuple[tuple, str]]:
    """[(path, text)] for each paragraph; an unlabeled paragraph belongs to the top-level subdivision above it."""
    out, stack = [], []
    for line in text.split("\n"):
        labels = []
        rest = line
        while m := re.match(r"\s*\(([A-Za-z]{1,4}|\d+(?:\.\d+)?)\)", rest):
            labels.append(m.group(1))
            rest = rest[m.end():]
        if labels:
            for lab in labels:
                k = kind_of(lab, stack)
                stack = [s for s in stack if s[0] < k] + [(k, lab)]
            path = tuple(s[1] for s in stack)
        else:
            path = tuple(s[1] for s in stack[:1])
        if rest.strip():
            out.append((path, " ".join(rest.split())))
    return out


def row_path(row: dict) -> tuple:
    return tuple(re.findall(r"\(([^)]+)\)", row["section"][len(row["base"]):]))


# ------------------------------------------------------------------ punishment language -> options
class Opt:
    """One punishment: a term (tuple of months, or a life kind), 1170(h)?, county-jail alternative?"""
    __slots__ = ("term", "h", "jail", "quote", "repeat", "path", "fine")

    def __init__(self, term, h, jail, quote, repeat, path):
        self.term, self.h, self.jail, self.quote, self.repeat, self.path = term, h, jail, quote, repeat, path
        # "by a fine or by imprisonment", with no county-jail alternative: PC 17(b) reaches a fine too.
        self.fine = not jail and bool(re.search(r"\bfined?\b[^.;]*?\bor (?:by |be )?(?:imprison|both)|imprison[^.;]*?\bor (?:by |be punished by |to )?(?:a )?fine", quote, re.I))


def months(m: str) -> tuple:
    """'16 months, or two or three years' -> (16, 24, 36)"""
    toks = re.findall(rf"({NUM})|(years?|months?)", m, re.I)
    out, pending = [], []
    for n, u in toks:
        if n:
            pending.append(number(n))
        elif pending:
            k = 12 if u.lower().startswith("y") else 1
            out += [p * k for p in pending]
            pending = []
    return tuple(out)


def options(sentence: str, path: tuple) -> list[Opt]:
    s = OTHER_CRIME.sub("another crime", sentence)
    has_h, has_prison = bool(H1170.search(s)), bool(PRISON.search(s))
    lifeish = LWOP.search(s) or TO_LIFE.search(s) or LIFE.search(s) or DEATH.search(s)
    # "guilty of a felony and ... imprisonment for two, three or four years": prison goes without saying.
    plain = bool(FELONY.search(s)) and any(len(months(m.group(1))) >= 3 for m in TERM_LIST.finditer(s))
    if not (has_h or has_prison or lifeish or plain) or not IMPRISON.search(s) or ADDITIONAL.search(s):
        return []
    rep = bool(REPEAT.search(s))
    bare = H1170.sub(" ", s)
    jail = bool(re.search(r"imprison(?:ment|ed) in (?:the|a|any) (?:county|city) jail", bare, re.I)
                or JAIL.search(bare) and not re.search(r"\bprobation\b", s, re.I))
    mk = lambda term: Opt(term, has_h and not (has_prison and not has_h), jail, s, rep, path)
    found = []
    for m in TO_LIFE.finditer(s):
        found.append(mk(f"{number(m.group(1))}-LIFE"))
    rest = TO_LIFE.sub(" ", s)
    if LWOP.search(rest):
        found.append(mk("LWOP"))
        rest = LWOP.sub(" ", rest)
    if DEATH.search(rest):
        found.append(mk("DEATH"))
    if LIFE.search(rest):
        found.append(mk("LIFE"))
    if YEAR_AND_DAY.search(rest) and (has_prison or has_h):
        found.append(mk((12.1,)))
        rest = YEAR_AND_DAY.sub(" ", rest)
    for m in TERM_LIST.finditer(rest):
        t = months(m.group(1))
        before = rest[max(0, m.start() - 110):m.start()].lower()
        after = rest[m.end():m.end() + 70].lower()
        if not t or re.search(r"\bfine|\bage\b|\bwithin\b|\bchild (?:is|of|was)\b", before[-25:]) or re.match(r"\s*(?:of age|or (?:older|younger)|old)", after):
            continue
        if len(t) == 1:
            # A single term counts only when it's tied to prison: "in the state prison not exceeding five years".
            tail = re.split(r"jail", before)[-1]
            if t[0] <= 12 or not (re.search(r"state prison|section 1170", tail[-70:]) or re.match(r"\s*in the state prison", after)):
                continue
        found.append(mk(t))
    if not found and (has_h or has_prison) and (STATED.search(s) or not NOT_PUNISHMENT.search(s)):
        found.append(mk(DEFAULT))
    return found


def paragraphs(text: str) -> list[tuple[tuple, str]]:
    """outline() split into sentences. A paragraph under "...imprisonment in the state prison as follows:"
    is read together with that lead-in."""
    paras = outline(text)
    lead = {}
    for p, body in paras:
        if body.rstrip().endswith(":") and (PRISON.search(body) or H1170.search(body)):
            last = SENT.split(body)[-1]
            if (PRISON.search(last) or H1170.search(last)) and re.search(r"as follows:|following(?: terms| periods)?:$", last) and not any(options(last, p)[:1] and o.term != DEFAULT for o in options(last, p)):
                lead[p] = last
    has_terms = lambda s: TERM_LIST.search(s) or TO_LIFE.search(s)
    lead = {k: v for k, v in lead.items() if any(p[:len(k)] == k and p != k and has_terms(b) for p, b in paras)}
    out = []
    for p, body in paras:
        if p in lead:
            head = SENT.split(body)[:-1]
            out += [(p, s) for s in head]
            continue
        parent = next((p[:i] for i in range(len(p) - 1, -1, -1) if p[:i] in lead), None)
        for s in SENT.split(body):
            out.append((p, f"{lead[parent]} {s}" if parent is not None and has_terms(s) else s))
    return out


def in_scope(par_path, path):
    return par_path[:len(path)] == path


def cites(sentence: str, path: tuple, base: str | None = None) -> bool:
    """Does the sentence name this subdivision ('paragraph (1) of subdivision (c)', 'subdivision (c)')?"""
    if not path:
        return False
    subs = set()
    for m in re.finditer(r"subdivisions? ((?:\([a-z]+\)(?:\(\d+\))?(?:\s*(?:,|or|and|to|,\s*or|,\s*and|inclusive)\s*)*)+)", sentence, re.I):
        subs |= set(re.findall(r"\(([a-z]+)\)", m.group(1)))
    if path[0] not in subs:
        return False
    paras = re.findall(r"paragraphs? ((?:\(\d+\)(?:\s*(?:,|or|and|to|,\s*or|,\s*and)\s*)*)+)\s*(?:,\s*inclusive,\s*)?of subdivision \(" + re.escape(path[0]) + r"\)", sentence, re.I)
    if paras and len(path) > 1:
        return any(path[1] in re.findall(r"\((\d+)\)", p) for p in paras)
    return not paras or len(path) == 1


def uniq(opts: list[Opt]) -> list[Opt]:
    seen, out = set(), []
    for o in opts:
        k = (o.term, o.h, o.jail)
        if k not in seen:
            seen.add(k)
            out.append(o)
    return out


def read_section(text: str, path: tuple, prior: bool, external_base: str | None = None):
    """(scope, options) from the narrowest text that sets a punishment for the charged subdivision."""
    paras = paragraphs(text)
    known = {p for p, _ in outline(text)}
    while path and not external_base and not any(in_scope(p, path) for p in known):
        path = path[:-1]                                  # DOJ cites a subdivision the current text doesn't have
    aimed = [(p, s) for p, s in paras if cites(s, path) and not (not external_base and in_scope(p, path))]
    if external_base:
        scopes = [("cited", aimed), ("section", paras)] if path else [("section", paras)]
    else:
        scopes = [("subdivision", [(p, s) for p, s in paras if in_scope(p, path)])]
        if path:
            scopes += [("subdivision+", [(p, s) for p, s in paras if len(p) < len(path) and p == path[:len(p)] and p]),
                       ("aimed", aimed),
                       ("intro", [(p, s) for p, s in paras if p == ()]),
                       ("section", paras)]
    for name, scope in scopes:
        if name in ("intro", "section") and not external_base:
            # "is guilty of a felony", nothing more: PC 18 supplies the term.
            own = [s for p, s in paras if path and in_scope(p, path)]
            bare = [s for s in own if FELONY.search(s) and not REPEAT.search(s)]
            if bare and not any(re.search(r"punish\w* (?:as|pursuant|under|in accordance)", s, re.I) for s in own):
                jail = any(JAIL.search(H1170.sub(" ", s)) or re.search("misdemeanor", s, re.I) for s in own)
                return "PC 18 default", [Opt(DEFAULT, False, None if jail else False, bare[0], False, path)]
        opts = [o for p, s in scope for o in options(s, p)]
        if name in ("intro", "section") and not external_base:
            # Punishment for some *other* subdivision, stated inside this scope.
            opts = [o for o in opts if not (path and re.search(r"subdivision \([a-z]\)", o.quote) and not cites(o.quote, path)
                                            and re.search(r"(?:violat\w+|described in|convicted (?:of|under)|specified in) (?:paragraph \(\d+\) of )?subdivision \(", o.quote, re.I))]
        if not opts:
            continue
        wanted = [o for o in opts if o.repeat == prior]
        return name, uniq(wanted or opts)
    return None, []


# ------------------------------------------------------------------ DOJ string -> options
def parse_doj(s: str | None):
    """('16 MO,2,3 YRS OR J') -> ({(16, 24, 36)}, jail=True)"""
    u = re.sub(r"\([^)]*\)", " ", (s or "").upper()).strip()
    if not u or u == "N/A":
        return set(), False
    jail = bool(re.search(r"\bOR J\b", u)) or bool(re.search(r"\bJAIL\b", u))
    terms = set()
    if "DEATH" in u:
        terms.add("DEATH")
    for m in re.finditer(r"(\d+)\s*YRS?\s*TO\s*LIFE", u):
        terms.add(f"{m.group(1)}-LIFE")
    u2 = re.sub(r"\d+\s*YRS?\s*TO\s*LIFE", " ", u)
    if re.search(r"LIFE W/O PAROLE", u2):
        terms.add("LWOP")
        u2 = u2.replace("LIFE W/O PAROLE", " ")
    if "LIFE" in u2:
        terms.add("LIFE")
    if re.search(r"1 YR 1 DA", u2):
        terms.add((12.1,))
        return terms, jail
    for m in re.finditer(r"((?:\d+\s*MO\s*,\s*)?\d+(?:\s*[,-]\s*\d+)*)\s*(YRS?|MOS?)\b", u2):
        body, unit = m.groups()
        k = 12 if unit.startswith("Y") else 1
        lead = re.match(r"(\d+)\s*MO\s*,\s*(.*)", body)
        t = ([int(lead.group(1))] if lead else []) + [int(x) * k for x in re.findall(r"\d+", lead.group(2) if lead else body)]
        terms.add(tuple(t))
    return terms, jail


def term_label(t) -> str:
    if isinstance(t, str):
        return {"LIFE": "life", "LWOP": "life without parole", "DEATH": "death"}.get(t, t.replace("-LIFE", " years to life"))
    if t == (12.1,):
        return "1 year and 1 day"
    if all(x % 12 == 0 for x in t):
        return ", ".join(str(x // 12) for x in t) + " yrs"
    if t[0] == 16 and all(x % 12 == 0 for x in t[1:]):
        return "16 mo, " + ", ".join(str(x // 12) for x in t[1:]) + " yrs"
    return ", ".join(str(x) for x in t) + " mo"


def opt_label(o: Opt) -> str:
    return term_label(o.term) + (" [1170(h)]" if o.h else "") + (" or county jail" if o.jail else "")


def same_terms(app: set, statute: set) -> bool:
    if app == statute:
        return True
    # DOJ's "DEATH OR LIFE" is its shorthand for "death or life without parole".
    return "DEATH" in app and "DEATH" in statute and app <= {"DEATH", "LIFE"} and all(isinstance(t, str) for t in statute)


# ------------------------------------------------------------------ one row
def referenced(text: str, lc: str, base: str) -> list[str]:
    keys = []
    pat = (r"(?:punish\w*|penalt\w*|sentenced|imprison\w*)[^.;]{0,120}?(?:provided|prescribed|specified|set forth|described|in accordance with|pursuant to|under|by)\s+(?:in |by |for in |to )?"
           r"(?:paragraph \(\d+\) of )?(?:subdivision \([a-z0-9]+\) of )?Section (\d+(?:\.\d+)?[a-z]?)( of the Penal Code)?")
    for m in re.finditer(pat, text, re.I):
        if m.group(1) not in ("1170", base):
            keys.append(("PEN" if m.group(2) else lc) + "|" + m.group(1))
    return list(dict.fromkeys(keys))


def compare(row: dict, texts: dict) -> dict:
    key = C.text_key(row)
    text = texts.get(key or "", "")
    path = row_path(row)
    prior = bool(PRIOR_DESC.search(row["desc"]))
    app, app_jail = parse_doj(row["sentence"])
    out = {"result": "", "scope": "", "source": key or "", "statute": "", "quote": "", "wobbler_statute": "", "h_statute": ""}
    if not text:
        out["result"] = "no text"
        return out
    scope, opts = read_section(text, path, prior)
    if not opts:
        lc, base = key.split("|")
        wants = list(dict.fromkeys(PUNISHED_IN.get(key, PUNISHMENT_SECTIONS.get(key, [])) + referenced(text, lc, base)))
        wants = [w for w in wants if w != key]
        misd = MISD.search(" ".join(s for p, s in paragraphs(text) if in_scope(p, path) or p == ()))
        for w in wants:
            if w in texts:
                scope, opts = read_section(texts[w], path, prior, external_base=base)
                if w == "PEN|489" and not re.search(r"F/ARM|FIREARM|GUN", row["desc"]):
                    opts = [o for o in opts if "firearm" not in o.quote]       # 489(a) is firearm theft only
                if opts:
                    out["source"], scope = w, "via " + scope
                    break
                if FELONY.search(texts[w]) and not MISD.search(texts[w]):   # "is guilty of a felony", nothing more
                    out["source"], scope, opts = f"{w} + PC 18", "PC 18 default", [Opt(DEFAULT, None, False, "felony, no punishment stated", False, ())]
                    break
        if not opts:
            if misd and not FELONY.search(text):
                out.update(result="MISMATCH", scope="section", statute="misdemeanor; no felony punishment in the section", quote=misd.group(0))
                return out
            if [w for w in wants if w not in texts]:
                out.update(result="elsewhere", scope="needs " + ", ".join(w for w in wants if w not in texts))
                return out
            if FELONY.search(text):
                opts, scope = [Opt(DEFAULT, None, False, "felony, no punishment stated", False, ())], "PC 18 default"
                out["source"] = f"{key} + PC 18"
            else:
                out.update(result="elsewhere", scope="no punishment language in the section")
                return out
    terms = {o.term for o in opts}
    out["scope"] = scope
    out["statute"] = "; ".join(opt_label(o) for o in opts)
    pick = [o for o in opts if o.term in app] or opts
    out["quote"] = " / ".join(dict.fromkeys(o.quote for o in pick))[:700]
    flags = lambda vals: "" if None in vals else "yes" if vals == {True} else "no" if vals == {False} else "varies"
    out["wobbler_statute"] = flags({o.jail for o in pick}) if scope != "PC 18 default" else ""
    if out["wobbler_statute"] == "no" and any(o.fine for o in pick):
        out["wobbler_statute"] = "fine only"               # not counted as a difference either way
    out["h_statute"] = flags({o.h for o in pick})
    if not app:
        out["result"] = "no sentence"
    elif same_terms(app, terms):
        out["result"] = "match"
    elif app <= terms:
        out["result"] = "one of"
    else:
        out["result"] = "MISMATCH"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id", action="append", help="explain this row instead of writing the CSV")
    ap.add_argument("--base", action="store_true", help="compare the rows as they are before corrections")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    texts = dict(C.load_json(C.TEXTS_JSON))
    ref = C.CACHE / "leginfo" / "reference.json"
    if ref.exists():
        for k, v in C.load_json(ref).items():
            texts.setdefault(k, v["text"])
    extra = C.load_json(EXTRA_JSON) if EXTRA_JSON.exists() else {"sections": {}}
    secondary = {k for k in extra["sections"] if k not in texts}
    texts.update({k: extra["sections"][k] for k in secondary})
    base = {r["id"]: r for r in C.load_rows()}
    rows = C.load_rows() if args.base else R.build(R.Report())["offenses"]
    rows = [r for r in rows if r["severity"] == "F"]
    triage = C.load_json(TRIAGE_JSON).get("rows", {}) if TRIAGE_JSON.exists() else {}

    results = []
    for r in rows:
        c = compare(r, texts)
        wob_diff = c["wobbler_statute"] in ("yes", "no") and (c["wobbler_statute"] == "yes") != bool(r["wobbler"])
        h_diff = c["h_statute"] in ("yes", "no") and (c["h_statute"] == "yes") != bool(r["pc1170h"])
        t = triage.get(r["id"], {})
        if t.get("reading") == "fix" and c["result"] == "match" and not wob_diff and not h_diff:
            t = {}                                         # corrected since it was read
        if c["source"] in secondary:
            c["source"] += f" ({extra['source']})"
        results.append({
            "result": c["result"], "wobbler_diff": "DIFF" if wob_diff else "", "h_diff": "DIFF" if h_diff else "",
            "id": r["id"], "code": r["code"], "section": r["section"], "desc": r["desc"],
            "doj_sentence": base.get(r["id"], {}).get("sentence", ""), "app_sentence": r["sentence"],
            "statute_says": c["statute"],
            "wobbler_app": "yes" if r["wobbler"] else "no", "wobbler_statute": c["wobbler_statute"],
            "h_app": "yes" if r["pc1170h"] else "no", "h_statute": c["h_statute"],
            "scope": c["scope"], "source": c["source"],
            "newer_doj_sentence": base.get(r["id"], {}).get("_dojSentence", ""),
            "reading": t.get("reading", ""), "reading_note": t.get("note", ""), "quote": c["quote"],
        })
    if args.id:
        for x in results:
            if x["id"] in args.id:
                print("\n".join(f"{k:18} {v}" for k, v in x.items()) + "\n")
        return 0

    order = {"MISMATCH": 0, "one of": 1, "elsewhere": 2, "no text": 3, "no sentence": 4, "match": 5}
    results.sort(key=lambda x: (order[x["result"]], not (x["wobbler_diff"] or x["h_diff"]), x["code"], x["section"]))
    out = C.Path(args.out) if args.out else OUT_CSV
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    print(f"checked {len(results)} felonies: " + ", ".join(f"{k} {v}" for k, v in Counter(x["result"] for x in results).most_common()))
    print(f"flag differences: wobbler {sum(bool(x['wobbler_diff']) for x in results)}, 1170(h) {sum(bool(x['h_diff']) for x in results)}")
    read = Counter(x["reading"] for x in results if x["reading"])
    if read:
        print("readings on file: " + ", ".join(f"{k} {v}" for k, v in read.most_common()))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
