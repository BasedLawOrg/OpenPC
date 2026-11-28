#!/usr/bin/env python3
"""Build the app's data block: base data + corrections -> OpenPC.html.

  1. load data/offenses.json, texts.json, meta.json (the base)
  2. apply data/corrections.json. Each entry must still match its row's
     fingerprint, or the build stops.
  3. explain list-statute flags: any leftover "cited in list statute" note is
     replaced with the clause it rests on (tools/listrules.py)
  4. recompute derived fields (hasText) and audit every row against the
     list-statute clauses
  5. embed into OpenPC.html. Only the text between the data markers changes;
     the app code is verified untouched.

  python3 tools/rebuild.py            # build and write
  python3 tools/rebuild.py --check    # build, report, write nothing; exit 1 if the app is out of date
  python3 tools/rebuild.py --strict   # also exit 1 on audit mismatches or stale corrections

Nothing here writes data/*.json. Corrections survive every update and rebuild
because they live in their own file and are applied last, every time.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import sys
from collections import Counter
from pathlib import Path

import common as C
import embed
import listrules as L


class Report:
    def __init__(self):
        self.errors, self.warnings, self.info = [], [], []

    def error(self, m): self.errors.append(m)
    def warn(self, m): self.warnings.append(m)
    def note(self, m): self.info.append(m)

    def print(self, out=sys.stdout):
        for title, items in (("ERRORS", self.errors), ("WARNINGS", self.warnings), ("NOTES", self.info)):
            if items:
                print(f"\n{title} ({len(items)})", file=out)
                for m in items:
                    print("  - " + m, file=out)


def get_field(row, path):
    if path.startswith("notes."):
        return (row.get("notes") or {}).get(path[6:])
    return row.get(path)


def set_field(row, path, value):
    if path.startswith("notes."):
        notes = row.setdefault("notes", {})
        if value is None:
            notes.pop(path[6:], None)
        else:
            notes[path[6:]] = value
    else:
        row[path] = value


def fingerprint_ok(row, match):
    return all(row.get(k) == v for k, v in match.items())


def validate_base(rows, rep):
    ids = Counter(r.get("id") for r in rows)
    for i, n in ids.items():
        if n > 1:
            rep.error(f"duplicate id {i!r} ({n} rows)")
    for r in rows:
        missing = [f for f in C.ROW_FIELDS if f not in r and f not in ("notes", "hasText")]
        if missing:
            rep.error(f"{r.get('id')}: missing fields {missing}")
        for f in C.FLAG_FIELDS:
            if r.get(f) not in ("Y", "N", "C"):
                rep.error(f"{r.get('id')}: {f}={r.get(f)!r} (expected Y/N/C)")
        if r.get("severity") not in ("F", "M", "I", "E"):
            rep.error(f"{r.get('id')}: severity={r.get('severity')!r}")


def apply_corrections(rows, corrections, rep):
    by_id = {r["id"]: r for r in rows}
    applied = 0
    for c in corrections:
        cid, match = c.get("id"), c.get("match") or {}
        row = by_id.get(cid)
        if row is None or not fingerprint_ok(row, match):
            # The row may have been renumbered by an update: look it up by fingerprint instead.
            hits = [r for r in rows if fingerprint_ok(r, match)]
            if len(hits) == 1:
                rep.warn(f"correction {cid}: row now has id {hits[0]['id']} (matched by fingerprint {match}); update the entry's id")
                row = hits[0]
            else:
                why = "no row has this id" if row is None else f"row {cid} is now {({k: row.get(k) for k in match})}"
                rep.error(f"correction {cid} can't be applied: {why}; {len(hits)} rows match its fingerprint {match}")
                continue
        for field, new in (c.get("set") or {}).items():
            cur = get_field(row, field)
            was = (c.get("was") or {}).get(field, cur)
            if cur == new:
                rep.note(f"correction {cid} {field}: base data already says {new!r} (upstream may have fixed it; entry can be retired)")
            elif cur != was:
                rep.warn(f"correction {cid} {field}: base data changed from {was!r} to {cur!r} since the fix was written; still forcing {new!r}. Re-check this one.")
            set_field(row, field, new)
        applied += 1
    return applied


def explain_list_notes(rows):
    replaced = removed = 0
    for r in rows:
        notes = r.get("notes") or {}
        for flag, key in L.NOTE_KEY.items():
            if notes.get(key) != L.OLD_PLACEHOLDER:
                continue
            exp, clause = L.expected(r, flag) if flag in ("serious", "violent", "sexReg") else (None, None)
            if clause is not None and exp != "review":
                notes[key] = clause.explain(r[flag])
                replaced += 1
            else:
                # No modeled clause: drop the placeholder so the app shows its standard explanation.
                notes.pop(key)
                removed += 1
    return replaced, removed


def audit(rows, rep):
    review = []
    for r in rows:
        if r["severity"] == "E":
            continue
        for flag in ("serious", "violent", "sexReg"):
            exp, clause = L.expected(r, flag)
            if exp is None:
                continue
            if exp == "review":
                review.append(f"{r['id']} PC {r['section']} {flag}={r[flag]} ({clause.cite})")
            elif r[flag] != exp:
                rep.warn(f"audit: {r['id']} PC {r['section']} {r['desc']}: {flag}={r[flag]!r}, but {clause.cite if clause else 'no clause covers this subdivision'} implies {exp!r}")
        s = L.strike_from(r["serious"], r["violent"])
        if r["strike"] != s:
            rep.warn(f"audit: {r['id']} {r['code']} {r['section']}: strike={r['strike']!r} but serious={r['serious']!r}, violent={r['violent']!r} imply {s!r}")
    if review:
        rep.note(f"{len(review)} list-statute flags need an attorney's reading (see REVIEW.md): " + "; ".join(review))


def build(rep: Report, *, today: str | None = None):
    rows = C.load_rows()                      # offenses.json + additions.json
    texts = C.load_json(C.TEXTS_JSON)
    meta = C.load_json(C.META_JSON) if C.META_JSON.exists() else {}
    corr_doc = C.load_json(C.CORRECTIONS_JSON) if C.CORRECTIONS_JSON.exists() else {"corrections": []}
    corrections = corr_doc.get("corrections", [])

    validate_base(rows, rep)
    rows = copy.deepcopy(rows)
    applied = apply_corrections(rows, corrections, rep)
    # A correction can set "suppress": true to keep a DOJ row that contradicts the statute out of the app.
    suppressed = [r for r in rows if r.get("suppress") is True]
    if suppressed:
        rows = [r for r in rows if r.get("suppress") is not True]
        rep.note(f"{len(suppressed)} rows suppressed by corrections (kept in the base data, not shown in the app): "
                 + ", ".join(f"{r['id']} {r['code']} {r['section']} {r['severity']}" for r in suppressed))
    replaced, removed = explain_list_notes(rows)

    for r in rows:
        k = C.text_key(r)
        r["hasText"] = bool(k and texts.get(k))
        r.setdefault("notes", {})
        if r.get("_dojMissing"):
            # Kept, not deleted (update.py --prune deletes); tell the reader why it may be stale.
            gone = f"No longer in the DOJ offense code table as of {r['_dojMissing']}; kept until reviewed."
            g = r["notes"].get("general")
            r["notes"]["general"] = f"{g} {gone}" if g else gone
    audit(rows, rep)

    # Fields starting with "_" (_doj, _new, _dojMissing, ...) are pipeline bookkeeping; the app never sees them.
    ordered = [{f: r[f] for f in C.ROW_FIELDS if f in r} |
               {k: v for k, v in r.items() if k not in C.ROW_FIELDS and not k.startswith("_")} for r in rows]
    new_unreviewed = [r["id"] for r in rows if r.get("_new")]
    if new_unreviewed:
        rep.note(f"{len(new_unreviewed)} rows added by update.py have auto-derived classification and need review: "
                 + ", ".join(new_unreviewed[:30]) + (" ..." if len(new_unreviewed) > 30 else ""))
    out_meta = {
        "generated": today or dt.date.today().isoformat(),
        "counts": {"offenses": len(ordered), "texts": len(texts), "corrections": applied},
        "sources": meta.get("sources", ""),
    }
    rep.note(f"{applied}/{len(corrections)} corrections applied; {replaced} list notes explained from statute clauses, {removed} placeholder notes dropped")
    return {"offenses": ordered, "texts": texts, "meta": out_meta}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html", type=Path, default=C.APP_HTML)
    ap.add_argument("--check", action="store_true", help="don't write; exit 1 if OpenPC.html is out of date")
    ap.add_argument("--strict", action="store_true", help="exit 1 on any warning (stale corrections, audit mismatches)")
    ap.add_argument("--date", help="override the build date (YYYY-MM-DD), for reproducible builds")
    args = ap.parse_args()

    rep = Report()
    data = build(rep, today=args.date)
    if rep.errors:
        rep.print()
        print("\nnot written: fix the errors above", file=sys.stderr)
        return 2

    if args.check:
        # The build date alone shouldn't count as "out of date".
        cur = C.read_embedded(args.html.read_text(encoding="utf-8"))
        data["meta"]["generated"] = cur.get("meta", {}).get("generated", data["meta"]["generated"])
        changed = embed.embed(args.html, data, write=False)
        rep.print()
        print(f"\n{args.html.name}: {'OUT OF DATE, run rebuild.py' if changed else 'up to date'}")
        return 1 if changed or (args.strict and rep.warnings) else 0

    changed = embed.embed(args.html, data)
    rep.print()
    m = data["meta"]["counts"]
    print(f"\n{args.html.name}: {'updated' if changed else 'already up to date'} "
          f"({m['offenses']} offenses, {m['texts']} texts, {m['corrections']} corrections)")
    return 1 if args.strict and rep.warnings else 0


if __name__ == "__main__":
    sys.exit(main())
