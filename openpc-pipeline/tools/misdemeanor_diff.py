#!/usr/bin/env python3
"""Compare every misdemeanor's jail term with the punishment in the statute text.

  python3 tools/misdemeanor_diff.py              # writes review/misdemeanor_diff.csv, prints a summary
  python3 tools/misdemeanor_diff.py --id pc-140  # explain one row (repeatable)

The companion of punishment_diff.py. For each misdemeanor it finds the narrowest
jail language that applies (the charged subdivision, the text it sits under,
sentences elsewhere aimed at it, the whole section, then the section that sets
the punishment) and compares:

  maximum   the longest jail term
  minimum   only when the statute states one
  wobbler   whether the same clause also allows a felony

A section that says only "misdemeanor" gets the six-month default (PC 19; the
other codes' general penalties are the same length unless review/
misdemeanor_sections.json says otherwise).

Results: match, MAX (maximum differs), MIN (only the minimum differs), FINE
(the statute allows no jail, or the row shows none), one of (the text in scope
sets several terms and the row shows one of them), elsewhere (no punishment
found), no text, no sentence. A difference is a reason to read the statute, not
proof of an error. Readings are kept in review/misdemeanor_triage.json. This tool
never writes that file, or anything in data/.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter

import common as C
import punishment_diff as P
import rebuild as R

SECTIONS_JSON = C.PIPELINE / "review" / "misdemeanor_sections.json"
TRIAGE_JSON = C.PIPELINE / "review" / "misdemeanor_triage.json"
OUT_CSV = C.PIPELINE / "review" / "misdemeanor_diff.csv"

N = P.NUM
Q = rf"(?:a (?:period|term) of |a (?:maximum|total) of )?(?P<n>{N})(?:\s*\(\d+\))?[\s-]*(?P<u>years?|months?|days?|hours?)"
UPTO = re.compile(r"(?:not (?:to )?exceed(?:ing)?|not to exceed|exceed(?:ing)?|(?:not|nor|no|or) (?:for )?(?:more|longer|greater) than|(?:not|nor|no|or) (?:for )?(?:a (?:period|term) (?:of )?)?(?:more|longer|greater|exceeding)(?: than)?|up to|maximum (?:of|term of)|within) " + Q, re.I)
FROM = re.compile(r"(?:not (?:for )?less than|no less than|at least|minimum (?:of|term of)|(?:of|for) (?:from )?(?=\w+ (?:days?|months?) to )) ?" + Q, re.I)
# "not less than 15 nor more than 180 days": the unit is stated once
FROM_SHARED = re.compile(rf"not less than (?P<n>{N}) (?:nor|and|or|to|but) (?:not )?(?:more than|exceeding|to exceed) (?:{N})[\s-]*(?P<u>years?|months?|days?)", re.I)
FLAT = re.compile(r"(?:jail|imprison(?:ment|ed)|confine(?:ment|d))(?: in (?:the|a) (?:county|city) jail)?(?: for)?(?: a (?:period|term) of)? " + Q.replace("(?:a (?:period|term) of |a (?:maximum|total) of )?", ""), re.I)
LOCKUP = re.compile(r"\b(?:jail|imprison\w*|confine\w*|incarcerat\w*)\b", re.I)
MISD = re.compile(r"\bmisdemeanor\b", re.I)
# The sentence makes this conduct a misdemeanor, rather than mentioning some other one.
MADE_MISD = re.compile(r"(?:guilty of|\bis|\bas|\bbe|\bare|\bconstitutes?|\bcommits|\bdeemed) (?:either )?(?:an infraction or |a felony or |a public offense,? )?(?:a |an )?(?:separate )?misdemeanor|misdemeanor or (?:a )?felony", re.I)
REPEAT = re.compile(P.REPEAT.pattern + r"|previously (?:been )?convicted|prior (?:conviction|violation)|(?:second|third|subsequent) (?:or \w+ )?(?:conviction|violation|offense)|within (?:\w+ ){1,3}(?:years?|months) of (?:a|the|one|two|three)\b|previous\w* (?:conviction|violation)|separate violations", re.I)
GENERAL = re.compile(r"\b(?:unless|except as|where not)[^.;]{0,60}(?:otherwise )?(?:provided|prescribed)|any (?:other )?(?:provisions?|violation) of|violat\w+ (?:of )?(?:any (?:of the )?(?:other )?(?:provisions?|requirements?) of )?this (?:article|chapter|part|title|division|code|act)|no other penalty", re.I)
INFRACTION = re.compile(r"\binfraction\b", re.I)
# A sentence in another subdivision that can speak for the whole section.
WHOLE = re.compile(r"\b(?:this section|these sections|violat\w+|convict\w+|(?:the|this|such|an) offense|punishable (?:as follows|under)|incitement|theft)\b", re.I)
PROBATION = re.compile(r"\b(?:probation|suspend\w* (?:of )?(?:the )?(?:sentence|execution|imposition)|minimum (?:period|time) (?:of confinement )?before)\b", re.I)
NOT_THIS = re.compile(r"\b(?:is|was|were|been|are) (?:confined|imprisoned|incarcerated)\b|\b(?:prisoner|inmate)s? (?:in|of|confined)\b", re.I)
STATUTE_FINE = re.compile(r"\bfined?\b", re.I)
SPLIT = re.compile(r"(?<=[.;])\s+(?=[A-Z(“\"]|or\b|and\b)(?!or (?:by|in|for|a term|both)\b)(?!and (?:by|a fine)\b)")
# A felony alternative in the same clause.
FEL_ALT = re.compile(r"state prison|subdivision \(h\) of (?:Penal Code )?Section 1170|\b(?:misdemeanor or (?:a )?felony|felony or (?:a )?misdemeanor)\b", re.I)
WAIVER = re.compile(r"\b(?:enhancement|in addition to any|additional (?:term|punishment))\b", re.I)


def days(n: str, u: str) -> int:
    v, k = P.number(n), u[0].lower()
    if u.lower().startswith("hour"):
        return max(1, v // 24)
    return v * {"y": 365, "m": 30, "d": 1}[k] if not (k == "m" and v == 12) else 365


class Jail:
    __slots__ = ("lo", "hi", "fel", "fine", "quote", "repeat", "why")

    def __init__(self, lo, hi, fel, fine, quote, repeat, why=""):
        self.lo, self.hi, self.fel, self.fine, self.quote, self.repeat, self.why = lo, hi, fel, fine, quote, repeat, why


def jail_terms(s: str) -> list[Jail]:
    """Jail ranges in one sentence. Prison-only and probation sentences give none."""
    if not LOCKUP.search(s) or NOT_THIS.search(s) and not re.search(r"\bpunish|\bguilty|by imprisonment", s, re.I):
        return []
    if PROBATION.search(s) and not re.search(r"\bpunish(?:able|ed) by|shall be (?:punished|imprisoned|fined)|\bguilty of", s, re.I):
        return []
    if re.search(r"convicted of a felony for", s, re.I):
        return []
    fel, rep = bool(FEL_ALT.search(s)), bool(REPEAT.search(s))
    fine = bool(STATUTE_FINE.search(s)) and bool(re.search(r"\bor (?:by |be )?(?:imprison|confine|both|a fine|fine|in (?:the|a) county|incarcerat)|\bor by both|either", s, re.I))
    out, lo = [], 1
    m = FROM.search(s) or FROM_SHARED.search(s)
    spans = []
    for x in UPTO.finditer(s):
        before, after = s[max(0, x.start() - 130):x.start()], s[x.end():x.end() + 60]
        if re.match(r"\s*(?:of age|old|(?:from|after|of|prior|before)\b(?! (?:imprison|the date of sentenc)))", after, re.I):
            continue
        near = re.split(r"[;]|\bfine\b(?=[^;]*\$)", before)[-1] + x.group(0) + after
        if not LOCKUP.search(near):
            continue
        # tied to prison, not jail: "in the state prison for not more than five years"
        lock = [k.group(0).lower() for k in re.finditer(r"state prison|section 1170|(?:county|city|local) jail|jail", before, re.I)]
        if lock and lock[-1] in ("state prison", "section 1170"):
            continue
        if re.search(r"\bwithin\s*$|probation (?:for|of|not)|license", before[-40:], re.I):
            continue
        spans.append(days(x.group("n"), x.group("u")))
    if m and LOCKUP.search(s[max(0, m.start() - 130):m.end() + 80]):
        tail = s[m.end():m.end() + 60]
        if not re.match(r"\s*(?:of age|old)", tail) and not re.search(r"state prison[^,;]{0,40}$", s[:m.start()], re.I):
            lo = days(m.group("n"), m.group("u"))
    if not spans:
        for x in FLAT.finditer(s):
            if not re.search(r"state prison", s[max(0, x.start() - 40):x.end()], re.I):
                spans.append(days(x.group("n"), x.group("u")))
    for hi in dict.fromkeys(spans):
        out.append(Jail(lo if lo <= hi else 1, hi, fel, fine, s, rep))
    if not out and re.search(r"(?:county|city) jail", s, re.I) and re.search(r"punish|imprison", s, re.I):
        if lo > 1:
            out.append(Jail(lo, 365 if fel else 180, fel, fine, s, rep, "no maximum stated"))
        else:
            out.append(Jail(1, 365 if fel else 180, fel, fine, s, rep, "no term stated"))
    return out


def sents(text: str) -> list[tuple[tuple, str]]:
    """Sentences by subdivision; a paragraph under "...in the county jail as follows:" is read with its lead-in."""
    paras = P.outline(text)
    lead = {p: SPLIT.split(b)[-1] for p, b in paras if b.rstrip().endswith((":", "—")) and (LOCKUP.search(b) or MISD.search(b) or re.search("punish", b, re.I))}
    out = []
    for p, b in paras:
        parent = next((p[:i] for i in range(len(p) - 1, -1, -1) if p[:i] in lead and p[:i] != p), None)
        for s in SPLIT.split(b):
            out.append((p, s, lead.get(parent, "") if parent is not None else ""))
    return out


def scan(scope) -> tuple[list[Jail], list, list]:
    """(jail ranges, sentences that say only "misdemeanor", sentences that set only a fine)"""
    jails, bare, fines = [], [], []
    for p, s, lead in scope:
        j = jail_terms(s)
        if j:
            jails += j
        elif MADE_MISD.search(s):
            bare.append(s)
        elif STATUTE_FINE.search(s) and re.search(r"punish|\bshall be fined|subject to a (?:criminal )?fine", s, re.I) and not LOCKUP.search(s):
            fines.append(s)
    return jails, bare, fines


def pick(jails: list[Jail], prior: bool) -> list[Jail]:
    want = [j for j in jails if j.repeat == prior] or jails
    seen, out = set(), []
    for j in want:
        if (j.lo, j.hi) not in seen:
            seen.add((j.lo, j.hi))
            out.append(j)
    return out


def read(text: str, path: tuple, prior: bool, base: str | None = None):
    """(scope, ranges). base is set when `text` is another section's: look for the sentence that names it."""
    ss = sents(text)
    if base:
        num = re.compile(r"(?<![\d.])" + re.escape(base) + r"(?![\d]|\.\d)")
        # "(b) The punishment for any of the following is...: (1) Section 1059."
        named = [(p, s if not lead or LOCKUP.search(s) or MISD.search(s) else f"{lead} {s}", lead) for p, s, lead in ss if num.search(s)]
        if path and named:
            exact = [x for x in named if P.cites(x[1], path)]
            named = exact or named
        # paragraphs under a sentence that names the section
        general = [x for x in ss if GENERAL.search(x[1])]
        scopes = [("cited", named), ("general", general), ("section", ss)]
    else:
        known = {p for p, _, _ in ss}
        while path and not any(P.in_scope(p, path) for p in known):
            path = path[:-1]
        aimed = [x for x in ss if P.cites(x[1], path) and not P.in_scope(x[0], path)]
        scopes = [("subdivision", [x for x in ss if P.in_scope(x[0], path)])]
        if path:
            scopes += [("subdivision+", [x for x in ss if len(x[0]) < len(path) and x[0] == path[:len(x[0])] and x[0]]),
                       ("aimed", aimed), ("intro", [x for x in ss if x[0] == ()]),
                       ("section", [x for x in ss if x[0] == () or WHOLE.search(f"{x[2]} {x[1]}")]), ("section, any subdivision", ss)]
            if aimed and scan(aimed)[0]:
                scopes.insert(0, scopes.pop(2))
    fallback = None
    for name, scope in scopes:
        if name == "section, any subdivision" and fallback:
            break  # the charged subdivision says "misdemeanor", and nothing speaks for the whole section
        jails, bare, fines = scan(scope)
        if name.split(",")[0] in ("intro", "section") and path and not base:
            jails = [j for j in jails if not (re.search(r"(?:violat\w+|described in|convicted (?:of|under)|specified in|pursuant to|under) (?:paragraph \(\d+\) of )?subdivision \(", P.H1170.sub("", j.quote), re.I)
                                            and not P.cites(j.quote, path))]
        if jails and not prior and all(j.repeat for j in jails):
            # only repeat offenses have a stated term: the first one has the default, if it is a misdemeanor at all
            fallback = fallback or (name + ", repeat terms only", pick(jails, prior))
            if not bare:
                continue
            jails = []
            if "repeat" in fallback[0]:
                fallback = None
        if jails:
            return name, pick(jails, prior)
        if bare and not fallback:
            punished = any(re.search(r"punish\w*|fine", s, re.I) for s in bare)
            fallback = (name + ", PC 19 default", [Jail(1, 180, bool(FEL_ALT.search(bare[0])), True, bare[0], False, "default")])
            if name == "subdivision" and not base and not punished:
                # the section may still set the term for all its subdivisions: "...is punishable by..."
                continue
        if fines and not bare and not fallback:
            fallback = (name + ", fine only", [Jail(0, 0, False, True, fines[0], False, "fine")])
    return fallback or (None, [])


def parse_row(s: str | None):
    """(lo, hi) in days; (0, 0) for a fine; None if blank."""
    u = (s or "").upper()
    if m := re.search(r"(\d+)(?:-(\d+))? DA JAIL", u):
        return (int(m.group(1)), int(m.group(2) or m.group(1)))
    if re.fullmatch(r"\s*FINE\s*", u):
        return (0, 0)
    if "NOT EXC 1 YR" in u:
        return (1, 365)
    return None


def compare(row: dict, texts: dict, links: dict) -> dict:
    key = C.text_key(row) or ""
    text = texts.get(key, "")
    path, prior = P.row_path(row), bool(P.PRIOR_DESC.search(row["desc"]))
    out = {"result": "", "statute_says": "", "scope": "", "source": key, "wobbler_statute": "", "quote": ""}
    app = parse_row(row["sentence"])
    if not text:
        return {**out, "result": "no text"}
    scope, opts = read(text, path, prior)
    weak = not opts or opts[0].why == "default"
    if weak:
        lc, base = key.split("|")
        dotted = base + "".join(f"({p})" for p in path)
        wants = links.get(f"{key.split('|')[0]}|{dotted}") or links.get(key) or P.PUNISHMENT_SECTIONS.get(key, []) + P.referenced(text, lc, base)
        for w in wants:
            if w in texts and w != key and w != "PEN|29805":
                s2, o2 = read(texts[w], path, prior, base)
                if o2 and not (opts and o2[0].why == "default"):
                    scope, opts, out["source"] = "via " + s2, o2, w
                    break
    if not opts:
        return {**out, "result": "elsewhere"}
    label = lambda j: "fine only" if j.hi == 0 else f"{j.lo}-{j.hi} days" + (" or a felony" if j.fel else "") + (f" ({j.why})" if j.why else "")
    out.update(scope=scope, statute_says="; ".join(label(j) for j in opts), quote=" / ".join(dict.fromkeys(j.quote for j in opts))[:600])
    out["wobbler_statute"] = "yes" if all(j.fel for j in opts) else "no" if not any(j.fel for j in opts) else "varies"
    if app is None:
        return {**out, "result": "no sentence"}
    lo, hi = app
    same = [j for j in opts if j.hi == hi or (j.hi in (180, 183, 184) and hi == 180) or (j.hi >= 360 and hi in (364, 365) and j.hi <= 366)]
    if same:
        low_ok = any(j.lo == lo or (j.lo == 30 and lo == 30) for j in same)
        out["result"] = ("match" if low_ok else "MIN") if len(opts) == 1 or len(same) == len(opts) else ("one of" if low_ok else "MIN")
    elif hi == 0 or all(j.hi == 0 for j in opts):
        out["result"] = "FINE"
    else:
        out["result"] = "MAX"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id", action="append", help="explain this row instead of writing the CSV")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    texts = dict(C.load_json(C.TEXTS_JSON))
    links = {}
    for p in (P.EXTRA_JSON, SECTIONS_JSON):
        if p.exists():
            d = C.load_json(p)
            for k, v in d["sections"].items():
                texts.setdefault(k, v)
            links.update(d.get("punished_in", {}))
    triage = C.load_json(TRIAGE_JSON).get("rows", {}) if TRIAGE_JSON.exists() else {}
    results = []
    for r in R.build(R.Report())["offenses"]:
        if r["severity"] != "M":
            continue
        c = compare(r, texts, links)
        wob = c["wobbler_statute"] in ("yes", "no") and (c["wobbler_statute"] == "yes") != bool(r["wobbler"])
        t = triage.get(r["id"], {})
        if t.get("reading") == "fix" and c["result"] == "match" and not wob:
            t = {}
        results.append({"result": c["result"], "wobbler_diff": "DIFF" if wob else "", "id": r["id"], "code": r["code"], "section": r["section"],
                        "desc": r["desc"], "app_sentence": r["sentence"], "statute_says": c["statute_says"],
                        "wobbler_app": "yes" if r["wobbler"] else "no", "wobbler_statute": c["wobbler_statute"], "scope": c["scope"], "source": c["source"],
                        "reading": t.get("reading", ""), "reading_note": t.get("note", ""), "quote": c["quote"]})
    if args.id:
        for x in results:
            if x["id"] in args.id:
                print("\n".join(f"{k:16} {v}" for k, v in x.items()) + "\n")
        return 0
    order = {k: i for i, k in enumerate(("MAX", "MIN", "FINE", "one of", "elsewhere", "no text", "no sentence", "match"))}
    results.sort(key=lambda x: (order[x["result"]], not x["wobbler_diff"], x["code"], x["section"]))
    out = C.Path(args.out) if args.out else OUT_CSV
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    print(f"checked {len(results)} misdemeanors: " + ", ".join(f"{k} {v}" for k, v in Counter(x["result"] for x in results).most_common()))
    print(f"wobbler differences: {sum(bool(x['wobbler_diff']) for x in results)}")
    rd = Counter(x["reading"] for x in results if x["reading"])
    if rd:
        print("readings on file: " + ", ".join(f"{k} {v}" for k, v in rd.most_common()))
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
