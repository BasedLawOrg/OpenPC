#!/usr/bin/env python3
"""Bootstrap: pull the data embedded in OpenPC.html back out into data/*.json.

The original pipeline's source files were lost, so the data block inside the
app (generated 2026-11-08) became the starting point. Run this only to
recreate data/offenses.json, texts.json and meta.json from an app file; it
refuses to overwrite existing files unless --force is given. It never touches
data/corrections.json.

  python3 tools/extract.py [--html PATH] [--force]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import common as C


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html", type=Path, default=C.APP_HTML)
    ap.add_argument("--force", action="store_true", help="overwrite existing base files")
    args = ap.parse_args()

    targets = [C.OFFENSES_JSON, C.TEXTS_JSON, C.META_JSON]
    existing = [p for p in targets if p.exists()]
    if existing and not args.force:
        raise SystemExit("refusing to overwrite " + ", ".join(p.name for p in existing) + " (use --force)")

    data = C.read_embedded(args.html.read_text(encoding="utf-8"))
    rows = data["offenses"]
    C.save_json(C.OFFENSES_JSON, rows)
    C.save_json(C.TEXTS_JSON, data["texts"], indent=None)
    meta = dict(data.get("meta") or {})
    meta.pop("counts", None)          # recomputed by rebuild.py
    meta["bootstrap"] = f"extracted from {args.html.name} data block (generated {meta.get('generated', '?')})"
    C.save_json(C.META_JSON, meta)
    print(f"extracted {len(rows)} offenses, {len(data['texts'])} texts -> {C.DATA}")


if __name__ == "__main__":
    main()
