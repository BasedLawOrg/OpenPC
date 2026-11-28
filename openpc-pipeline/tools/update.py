#!/usr/bin/env python3
"""Refresh the base data from the official sources. Never touches corrections.

  update.py doj   --chsoff chsoff.csv --macrcode macrcode.csv [--dry-run] [--prune]
  update.py doj   --fetch [--dry-run]            # download both files from oag.ca.gov first (~1.2 MB)
  update.py texts --pubinfo pubinfo_2025.zip [--dry-run]
  update.py texts --fetch [--dry-run]            # download the leginfo bulk export first (~1.2 GB)
  update.py status

Writes only data/offenses.json, data/texts.json and data/meta.json. Afterwards
run tools/rebuild.py, which reapplies data/corrections.json on top.

How corrections stay safe:
  * corrections.json is never opened for writing.
  * Row ids are preserved: DOJ rows are matched to existing rows by DOJ offense
    code (stored as _doj after the first refresh), then by
    code + section + severity + description, then by code + section + severity
    when that's unique. Only unmatched DOJ rows get new ids.
  * A corrected row's fingerprint fields (code, section, severity, desc) are
    never changed by an update, so its correction keeps matching. When the DOJ
    revises one, the new value is kept in _dojDesc / _dojSeverity and reported.
  * Rows that vanish from the DOJ table are only marked (_dojMissing). --prune
    deletes them, but never a hand-made enhancement row or a row with a correction.

DOJ files (no header row; layout inferred from the files themselves, since the
DOJ publishes no record layout):
  chsoff.csv   2=offense code 4=section 5=law code 6=literal 8=type F/M/I
               11+12=statistical code 13=effective 14=repeal (99999999 = open)
  macrcode.csv 2+3=statistical code 4=type 5=section 6=law code 7=long literal 8=sentence
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import re
import shutil
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import common as C
import generate as G

DOJ_BASE = "https://oag.ca.gov/sites/all/files/agweb/law-enforcement/code-tables/"
DOJ_FILES = {"chsoff": "chsoff.csv", "macrcode": "macrcode.csv"}
PUBINFO_URL = "https://downloads.leginfo.legislature.ca.gov/pubinfo_{year}.zip"
# Sections kept in texts.json beyond the charged ones: the list statutes the
# clause table and corrections cite, and the punishment sections for the 1170(h) fixes.
EXTRA_SECTIONS = ["PEN|1192.7", "PEN|1192.8", "PEN|667.5", "PEN|667", "PEN|290", "PEN|1170",
                  "PEN|461", "PEN|489", "PEN|514",
                  # enhancement rows in data/additions.json
                  "PEN|12022.1", "PEN|12022.3", "PEN|12022.95", "PEN|667.61", "HSC|11370.4", "VEH|23558", "PEN|1385"]
# Whole codes kept in cache/leginfo/reference.json (pipeline only, never embedded) so
# punishment sections, deadline statutes and cross-references can be checked.
REFERENCE_CODES = {"PEN", "VEH", "HSC", "WIC", "CCP", "BPC"}
REFERENCE_EXTRA = {"GOV|6700"}
FINGERPRINT = ("code", "section", "severity", "desc")


# ============================================================ helpers
def today() -> str:
    return dt.date.today().isoformat()


def confirm_download(url: str, dest: Path, approx: str, assume_yes: bool) -> None:
    if dest.exists():
        print(f"using cached {dest}")
        return
    print(f"Download {url}\n  -> {dest}  (about {approx})")
    if not assume_yes and input("Proceed? [y/N] ").strip().lower() != "y":
        raise SystemExit("cancelled")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "openpc-pipeline/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, length=1 << 20)
    tmp.replace(dest)


def corrected_ids() -> set:
    if not C.CORRECTIONS_JSON.exists():
        return set()
    return {c["id"] for c in C.load_json(C.CORRECTIONS_JSON).get("corrections", [])}


def next_id_counter(rows) -> int:
    n = -1
    for r in rows:
        m = re.fullmatch(r"[a-z]+-(\d+)", r["id"])
        if m:
            n = max(n, int(m.group(1)))
    return n + 1


def is_handmade(row) -> bool:
    return "-enh-" in row["id"]


# ============================================================ DOJ code tables
def read_csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return [r for r in csv.reader(io.StringIO(text)) if r and any(x.strip() for x in r)]


def parse_doj(chsoff: Path, macrcode: Path, codes: set, as_of: str):
    """Join the two DOJ files into app-shaped rows (classification fields left for later)."""
    sentences = defaultdict(list)          # (law, section, sev, stat3, stat6) -> [sentence]
    loose = defaultdict(list)              # (law, section, sev) -> [sentence]
    for r in read_csv(macrcode):
        if len(r) < 8:
            continue
        stat3, stat6, sev, sec, law, sent = r[1].strip(), r[2].strip(), r[3].strip(), r[4], r[5].strip(), r[7].strip()
        sec = C.normalize_section(sec)
        k = (law, sec, sev)
        sentences[k + (stat3, stat6.lstrip("0"))].append(sent)
        loose[k].append(sent)

    out, skipped, seen = [], Counter(), set()
    asof = as_of.replace("-", "")
    for r in read_csv(chsoff):
        if len(r) < 14:
            skipped["short row"] += 1
            continue
        offense, sec, law, desc, sev = r[1].strip(), r[3], r[4].strip(), r[5].strip(), r[7].strip()
        stat3, stat6, eff, rep = r[10].strip(), r[11].strip(), r[12].strip(), r[13].strip()
        if law not in codes:
            skipped["law code not in app"] += 1
            continue
        if sev not in ("F", "M", "I"):
            skipped[f"type {sev or 'blank'}"] += 1
            continue
        if rep and rep != "99999999" and rep < asof:
            skipped["repealed"] += 1
            continue
        if eff and eff > asof:
            skipped["not yet effective"] += 1
            continue
        sec = C.normalize_section(sec)
        k = (law, sec, sev)
        if (law, sec.casefold(), sev, desc) in seen:
            skipped["duplicate"] += 1          # the app keeps one row per code/section/type/literal
            continue
        seen.add((law, sec.casefold(), sev, desc))
        cand = sentences.get(k + (stat3, stat6.lstrip("0"))) or (loose[k] if len(set(loose[k])) == 1 else [])
        out.append({"_doj": offense, "code": law, "section": sec, "severity": sev, "desc": desc,
                    "sentence": cand[0] if cand else ("FINE" if sev == "I" else "")})
    return out, skipped


def merge_doj(rows, doj_rows, texts, *, prune: bool, stamp: str, take_sentences: bool = False):
    """Match DOJ rows onto existing rows (ids preserved). Returns (rows, report lines)."""
    rep = []
    disagree = Counter()
    protected = corrected_ids()
    # Section case isn't significant for matching (the base data has a few quirks like "171F.1");
    # an existing row's section text is never rewritten.
    full = lambda r: (r["code"], r["section"].casefold(), r["severity"], r["desc"])
    loose = lambda r: (r["code"], r["section"].casefold(), r["severity"])
    by_doj = {r["_doj"]: r for r in rows if r.get("_doj")}
    by_full, by_loose = defaultdict(list), defaultdict(list)
    for r in rows:
        by_full[full(r)].append(r)
        by_loose[loose(r)].append(r)

    matched, new_rows, changed = set(), [], Counter()
    for d in doj_rows:
        row = by_doj.get(d["_doj"])
        if row is not None and (row["id"] in matched or loose(row) != loose(d)):
            row = None               # offense code reused for a different statute: don't trust it
        if row is None:
            row = next((r for r in by_full.get(full(d), []) if r["id"] not in matched), None)
        if row is None:
            pool = [r for r in by_loose.get(loose(d), []) if r["id"] not in matched]
            row = pool[0] if len(pool) == 1 else None
        if row is None:
            new_rows.append(d)
            continue
        matched.add(row["id"])
        row["_doj"] = d["_doj"]
        row.pop("_dojMissing", None)
        if d["desc"] != row["desc"]:
            if row["id"] in protected:
                row["_dojDesc"] = d["desc"]
                rep.append(f"{row['id']} has a correction; kept description {row['desc']!r} (DOJ now says {d['desc']!r}). "
                           "To adopt it, update that entry's match.desc in corrections.json and this row's desc.")
            else:
                row["desc"] = d["desc"]
                changed["desc"] += 1
        # The original data took sentences from another DOJ source: on the 2026-11-27 live
        # check, 735 rows disagreed with macrcode.csv and none of their values appear in
        # macrcode for that section. So existing sentences are kept unless asked otherwise,
        # and macrcode's value is parked in _dojSentence for review.
        if d["sentence"] and d["sentence"] != row.get("sentence"):
            if not row.get("sentence") or take_sentences:
                row["sentence"] = d["sentence"]
                row["expMax"] = G.parse_sentence(d["sentence"]) if row["severity"] in ("F", "M") else None
                row.pop("_dojSentence", None)
                changed["sentence"] += 1
            else:
                row["_dojSentence"] = d["sentence"]
                disagree[(row["sentence"], d["sentence"])] += 1
        elif row.get("_dojSentence") and d["sentence"] == row.get("sentence"):
            row.pop("_dojSentence")

    nid = next_id_counter(rows)
    for d in new_rows:
        row = {"id": f"{d['code'].lower()}-{nid}", **{f: d[f] for f in FINGERPRINT}, "sentence": d["sentence"], "_doj": d["_doj"]}
        nid += 1
        G.classify_new(row, texts)
        row["_new"] = stamp
        row["notes"]["general"] = ("Added from the DOJ code table on " + stamp + ". Classification was derived "
                                   "automatically and hasn't been reviewed.")
        rows.append(row)

    missing = [r for r in rows if r["id"] not in matched and not is_handmade(r) and not r.get("_new") == stamp]
    pruned = 0
    for r in missing:
        if prune and r["id"] not in protected:
            rows.remove(r)
            pruned += 1
        else:
            r.setdefault("_dojMissing", stamp)
    rep.insert(0, f"DOJ rows: {len(doj_rows)}; matched {len(matched)}; new {len(new_rows)}; "
                  f"descriptions updated {changed['desc']}; sentences filled or updated {changed['sentence']}; "
                  f"existing rows not in the DOJ table {len(missing)}" + (f" ({pruned} pruned)" if prune else " (marked _dojMissing)"))
    if disagree:
        rep.insert(1, f"sentences where macrcode.csv disagrees: {sum(disagree.values())} (existing kept; DOJ value in _dojSentence; "
                      "--take-doj-sentences adopts them). Most common:")
        for i, ((old, new), n) in enumerate(disagree.most_common(8)):
            rep.insert(2 + i, f"    {n:4}  {old!r} -> {new!r}")
    blank_new = [d for d in new_rows if not d["sentence"]]
    if blank_new:
        rep.append(f"  {len(blank_new)} new rows have no sentence in macrcode.csv (no maximum term until reviewed)")
    for d in new_rows[:50]:
        rep.append(f"  new: {d['code']} {d['section']} {d['severity']} {d['desc']} [{d['sentence']}]")
    if len(new_rows) > 50:
        rep.append(f"  ... and {len(new_rows) - 50} more new rows")
    return rows, rep


def cmd_doj(args) -> int:
    if args.fetch:
        for key, name in DOJ_FILES.items():
            confirm_download(DOJ_BASE + name, C.CACHE / "doj" / name, "0.4-0.8 MB", args.yes)
        args.chsoff = args.chsoff or C.CACHE / "doj" / DOJ_FILES["chsoff"]
        args.macrcode = args.macrcode or C.CACHE / "doj" / DOJ_FILES["macrcode"]
    if not (args.chsoff and args.macrcode):
        raise SystemExit("need --chsoff and --macrcode (or --fetch)")
    rows = C.load_json(C.OFFENSES_JSON)
    texts = C.load_json(C.TEXTS_JSON)
    codes = {r["code"] for r in rows}
    doj_rows, skipped = parse_doj(Path(args.chsoff), Path(args.macrcode), codes, args.as_of or today())
    if not doj_rows:
        raise SystemExit("no usable rows parsed from the DOJ files; check the layout (see this script's docstring)")
    if len(doj_rows) < 0.5 * sum(1 for r in rows if not is_handmade(r)):
        raise SystemExit(f"only {len(doj_rows)} DOJ rows parsed vs {len(rows)} existing; refusing (layout change?)")
    stamp = args.as_of or today()
    rows, rep = merge_doj(rows, doj_rows, texts, prune=args.prune, stamp=stamp, take_sentences=args.take_doj_sentences)
    print("\n".join(rep))
    print("skipped DOJ rows:", dict(skipped))
    if args.dry_run:
        print("\n--dry-run: nothing written")
        return 0
    C.save_json(C.OFFENSES_JSON, rows)
    meta = C.load_json(C.META_JSON) if C.META_JSON.exists() else {}
    meta["doj"] = {"refreshed": stamp, "files": [str(Path(args.chsoff).name), str(Path(args.macrcode).name)]}
    meta["sources"] = sources_line(meta)
    C.save_json(C.META_JSON, meta)
    print(f"\nwrote {C.OFFENSES_JSON}. Next: python3 tools/rebuild.py")
    return 0


# ============================================================ leginfo statute text
LAW_SECTION_COLS = ["ID", "LAW_CODE", "SECTION_NUM", "OP_STATUES", "OP_CHAPTER", "OP_SECTION", "EFFECTIVE_DATE",
                    "LAW_SECTION_VERSION_ID", "DIVISION", "TITLE", "PART", "CHAPTER", "ARTICLE", "HISTORY",
                    "CONTENT_XML", "ACTIVE_FLG", "TRANS_UID", "TRANS_UPDATE"]


class Pubinfo:
    """A leginfo pubinfo export, as the .zip or an extracted folder."""

    def __init__(self, path: Path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if path.is_file() else None
        names = self.zip.namelist() if self.zip else [p.name for p in path.iterdir()]
        self.index = {Path(n).name.upper(): n for n in names}

    def open_text(self, name: str):
        real = self.index.get(name.upper())
        if real is None:
            raise SystemExit(f"{self.path}: no {name} inside (is this a pubinfo export?)")
        fh = self.zip.open(real) if self.zip else open(self.path / real, "rb")
        return io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline="")

    def read_bytes(self, name: str) -> bytes | None:
        real = self.index.get(Path(name.replace("\\", "/")).name.upper())
        if real is None:
            return None
        return self.zip.read(real) if self.zip else (self.path / real).read_bytes()


def law_section_rows(pub: Pubinfo):
    """LAW_SECTION_TBL.dat: tab-separated, fields optionally enclosed in backticks (pubinfo_load law_section_tbl.sql)."""
    csv.field_size_limit(1 << 30)
    reader = csv.reader(pub.open_text("LAW_SECTION_TBL.dat"), delimiter="\t", quotechar="`")
    for rec in reader:
        if len(rec) < len(LAW_SECTION_COLS):
            continue
        yield dict(zip(LAW_SECTION_COLS, rec))


_BLOCK = {"p", "div", "table", "tbody", "thead", "tr", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4"}


def caml_to_text(xml: bytes) -> str:
    """Section XML (CAML) -> plain text, matching the existing texts.json style
    ("(a)Every person who ..."): one line per paragraph, inline markup dropped,
    whitespace inside a paragraph collapsed. A table row becomes one line with its
    cells separated by spaces, and paragraphs nested in cells stay on that line."""
    s = xml.decode("utf-8", errors="replace")
    s = re.sub(r"<\?xml[^>]*\?>", "", s)
    try:
        root = ET.fromstring(s)
    except ET.ParseError:
        body = re.sub(r"</p\s*>|<br\s*/?>|</tr\s*>", "\n", s, flags=re.I)
        return "\n".join(ln for ln in (" ".join(re.sub(r"<[^>]+>", " ", b).split()) for b in body.split("\n")) if ln)

    # Real .lob files hold just <caml:Content>; if a wrapper (LawSection, Num, ...) is present, read only the content.
    root = next((el for el in root.iter() if el.tag.rsplit("}", 1)[-1].lower() == "content"), root)
    lines, buf, cell = [], [], [0]

    def flush():
        line = " ".join("".join(buf).split())
        if line:
            lines.append(line)
        buf.clear()

    def walk(el):
        tag = el.tag.rsplit("}", 1)[-1].lower()
        block = tag in _BLOCK and not (cell[0] and tag in ("p", "div", "br"))
        if block:
            flush()
        if tag in ("td", "th"):
            buf.append(" ")
            cell[0] += 1
        if el.text:
            buf.append(el.text)
        for ch in el:
            walk(ch)
            if ch.tail:
                buf.append(ch.tail)
        if tag in ("td", "th"):
            cell[0] -= 1
            buf.append(" ")
        elif cell[0] and tag == "p":
            buf.append(" ")
        if block:
            flush()

    walk(root)
    flush()
    return "\n".join(lines)


_DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


def _ymd(s: str) -> str:
    return dt.datetime.strptime(s, "%B %d, %Y").strftime("%Y%m%d")


def version_window(rec: dict) -> tuple[str, str]:
    """(starts, ends) as YYYYMMDD for one section version. leginfo keeps several active
    versions when one is repealed on a date and its successor becomes operative then;
    those dates are only in the HISTORY text ("Operative October 1, 2026",
    "Repealed as of January 1, 2031", "Inoperative July 1, 2026")."""
    hist = rec.get("HISTORY", "")
    starts = re.sub(r"\D", "", rec.get("EFFECTIVE_DATE", ""))[:8] or "00000000"
    m = re.search(r"\boperative " + _DATE, hist, re.I)
    if m:
        starts = max(starts, _ymd(m.group(1)))
    ends = "99999999"
    for m in re.finditer(r"(?:Repealed as of|Inoperative) " + _DATE, hist):
        ends = min(ends, _ymd(m.group(1)))
    return starts, ends


def cmd_texts(args) -> int:
    if args.fetch:
        year = args.year or dt.date.today().year - (dt.date.today().year % 2 == 0)   # odd-year session files
        dest = C.CACHE / "leginfo" / f"pubinfo_{year}.zip"
        confirm_download(PUBINFO_URL.format(year=year), dest, "1.2 GB", args.yes)
        args.pubinfo = dest
    if not args.pubinfo:
        raise SystemExit("need --pubinfo PATH (or --fetch)")
    rows = C.load_rows()
    texts = C.load_json(C.TEXTS_JSON)
    wanted = {k for r in rows if (k := C.text_key(r))} | set(EXTRA_SECTIONS)
    law_codes = {k.split("|")[0] for k in wanted} | REFERENCE_CODES | {k.split("|")[0] for k in REFERENCE_EXTRA}
    pub = Pubinfo(Path(args.pubinfo))
    as_of = (args.as_of or today()).replace("-", "")

    best, upcoming = {}, {}
    for rec in law_section_rows(pub):
        if rec["LAW_CODE"] not in law_codes or rec["ACTIVE_FLG"].strip().upper() != "Y":
            continue
        key = f"{rec['LAW_CODE']}|{rec['SECTION_NUM'].strip().rstrip('.')}"
        if key not in wanted and rec["LAW_CODE"] not in REFERENCE_CODES and key not in REFERENCE_EXTRA:
            continue
        starts, ends = version_window(rec)
        eff = starts
        if starts > as_of:
            prev = upcoming.get(key)
            if prev is None or starts < prev[0]:
                upcoming[key] = (starts, rec)
        cur = best.get(key)
        # Prefer the version operative on the as-of date (latest start wins); failing that,
        # the earliest upcoming one; a version already repealed or inoperative ranks last.
        if starts <= as_of < ends:
            rank = (2, int(starts), int(re.sub(r"\D", "", rec["EFFECTIVE_DATE"])[:8] or 0))
        elif starts > as_of:
            rank = (1, -int(starts), 0)
        else:
            rank = (0, int(ends), 0)
        if cur is None or rank > cur[0]:
            best[key] = (rank, rec)

    def read_text(rec):
        blob = pub.read_bytes(rec["CONTENT_XML"]) if rec["CONTENT_XML"] else None
        if blob is None and rec["CONTENT_XML"].lstrip().startswith("<"):
            blob = rec["CONTENT_XML"].encode()
        return caml_to_text(blob) if blob else ""

    new_texts, unreadable, reference = dict(texts), [], {}
    for key, (_, rec) in best.items():
        txt = read_text(rec)
        if key in wanted:
            if txt:
                new_texts[key] = txt
            else:
                unreadable.append(key)
        if txt and (key.split("|")[0] in REFERENCE_CODES or key in REFERENCE_EXTRA or key in wanted):
            reference[key] = {"text": txt, "history": rec["HISTORY"].strip(), "effective": rec["EFFECTIVE_DATE"][:10]}
    # Charged sections with an amendment that takes effect after the as-of date.
    changes_ahead = []
    for key, (eff, rec) in sorted(upcoming.items()):
        if key in wanted and best[key][1] is not rec:
            nxt = read_text(rec)
            if nxt and nxt != new_texts.get(key):
                changes_ahead.append(f"{key} -> {eff[:4]}-{eff[4:6]}-{eff[6:]}: {rec['HISTORY'].strip()[:90]}")
                reference[key + "@next"] = {"text": nxt, "history": rec["HISTORY"].strip(), "effective": rec["EFFECTIVE_DATE"][:10]}
    found = {k for k in wanted if k in best}
    added = sorted(k for k in found if k in new_texts and k not in texts)
    changed = sorted(k for k in found if k in texts and new_texts.get(k) != texts[k])
    still_missing = sorted(k for k in wanted if k not in new_texts)
    print(f"sections wanted {len(wanted)}; found {len(found)}; added {len(added)}; changed {len(changed)}; "
          f"unreadable {len(unreadable)}; still missing {len(still_missing)} (kept as before)")
    ws = lambda t: re.sub(r"\s+", "", t)
    amended = [k for k in changed if ws(new_texts[k]) != ws(texts[k])]
    print(f"  of the {len(changed)} changed, {len(amended)} differ in wording; the rest only in whitespace")
    for label, keys in (("added", added), ("wording changed", amended), ("unreadable", unreadable), ("still missing", still_missing)):
        if keys:
            print(f"  {label}: " + ", ".join(keys[:40]) + (" ..." if len(keys) > 40 else ""))
    if changes_ahead:
        print(f"\n{len(changes_ahead)} charged sections have amendments taking effect after {as_of[:4]}-{as_of[4:6]}-{as_of[6:]} "
              f"(re-run with --as-of on that date to adopt them):")
        for line in changes_ahead:
            print("  " + line)
    ref_path = C.CACHE / "leginfo" / "reference.json"
    if not args.dry_run:
        C.save_json(ref_path, reference, indent=None)
        print(f"\nreference text for {len(reference)} sections -> {ref_path} (pipeline only)")
    if args.dry_run:
        print("\n--dry-run: nothing written")
        return 0
    C.save_json(C.TEXTS_JSON, new_texts, indent=None)
    meta = C.load_json(C.META_JSON) if C.META_JSON.exists() else {}
    meta["leginfo"] = {"refreshed": args.as_of or today(), "file": Path(args.pubinfo).name}
    meta["sources"] = sources_line(meta)
    C.save_json(C.META_JSON, meta)
    print(f"\nwrote {C.TEXTS_JSON}. Next: python3 tools/rebuild.py")
    return 0


def sources_line(meta: dict) -> str:
    doj = meta.get("doj", {}).get("refreshed")
    leg = meta.get("leginfo", {}).get("refreshed")
    old = meta.get("sources", "")
    doj_s = f"CA DOJ Law Enforcement Code Tables (oag.ca.gov, refreshed {doj})" if doj else \
        (re.search(r"CA DOJ[^+]*", old).group(0).strip() if "CA DOJ" in old else "CA DOJ Law Enforcement Code Tables")
    leg_s = f"CA Legislative Information bulk export (leginfo, refreshed {leg})" if leg else \
        (re.search(r"CA Legislative[^+]*", old).group(0).strip() if "CA Legislative" in old else "CA Legislative Information bulk export")
    return f"{doj_s} + {leg_s}"


# ============================================================ status
def cmd_status(args) -> int:
    rows = C.load_json(C.OFFENSES_JSON)
    texts = C.load_json(C.TEXTS_JSON)
    meta = C.load_json(C.META_JSON) if C.META_JSON.exists() else {}
    corr = C.load_json(C.CORRECTIONS_JSON).get("corrections", []) if C.CORRECTIONS_JSON.exists() else []
    print(f"base rows {len(rows)} from DOJ; hand-made rows in additions.json {len(C.load_additions())}; texts {len(texts)}")
    print(f"corrections {len(corr)}: " + ", ".join(f"{g} {n}" for g, n in Counter(c.get('group', '?') for c in corr).most_common()))
    print(f"rows added by an update, unreviewed: {sum(1 for r in rows if r.get('_new'))}")
    print(f"rows missing from the last DOJ table: {sum(1 for r in rows if r.get('_dojMissing'))}")
    print(f"sources: {meta.get('sources', '?')}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doj", help="merge a DOJ offense code table refresh")
    d.add_argument("--chsoff", type=Path)
    d.add_argument("--macrcode", type=Path)
    d.add_argument("--fetch", action="store_true", help="download chsoff.csv and macrcode.csv from oag.ca.gov into cache/")
    d.add_argument("--prune", action="store_true", help="delete rows missing from the DOJ table (never corrected or hand-made rows)")
    d.add_argument("--take-doj-sentences", action="store_true",
                   help="replace existing sentences with macrcode.csv's (default: keep them, note DOJ's in _dojSentence)")
    t = sub.add_parser("texts", help="refresh statute text from a leginfo pubinfo export")
    t.add_argument("--pubinfo", type=Path)
    t.add_argument("--fetch", action="store_true", help="download the pubinfo zip into cache/ (about 1.2 GB)")
    t.add_argument("--year", type=int, help="pubinfo session year for --fetch (odd year, e.g. 2025)")
    for p in (d, t):
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--as-of", help="treat this date (YYYY-MM-DD) as today")
        p.add_argument("-y", "--yes", action="store_true", help="don't ask before downloading")
    sub.add_parser("status", help="summarize base data and corrections")
    args = ap.parse_args()
    return {"doj": cmd_doj, "texts": cmd_texts, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
