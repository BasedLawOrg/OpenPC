"""Shared paths and helpers for the Open P.C. data pipeline.

Layout (relative to the pipeline root, openpc-pipeline/):
  data/offenses.json     base charge rows. Written only by extract.py and update.py.
  data/texts.json        statute text keyed "LAWCODE|section". Written only by extract.py and update.py.
  data/meta.json         provenance (sources, dates). Written only by extract.py and update.py.
  data/corrections.json  hand-verified fixes. NEVER written by any tool; applied last by rebuild.py.
  ../OpenPC.html         the app. rebuild.py replaces only the text between the data markers.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

# OPC_PIPELINE_ROOT / OPC_APP_HTML let the tests run the tools against a scratch copy.
PIPELINE = Path(os.environ.get("OPC_PIPELINE_ROOT") or Path(__file__).resolve().parent.parent)
DATA = PIPELINE / "data"
CACHE = PIPELINE / "cache"
APP_HTML = Path(os.environ.get("OPC_APP_HTML") or PIPELINE.parent / "OpenPC.html")

OFFENSES_JSON = DATA / "offenses.json"
ADDITIONS_JSON = DATA / "additions.json"
TEXTS_JSON = DATA / "texts.json"
META_JSON = DATA / "meta.json"
CORRECTIONS_JSON = DATA / "corrections.json"

BEGIN_MARK = "/* OPC:DATA:BEGIN */"
END_MARK = "/* OPC:DATA:END */"
ASSIGN = "window.OPC_DATA = "

# Fields a charge row carries, in the order the app's data block uses.
ROW_FIELDS = ["id", "code", "section", "base", "severity", "wobbler", "desc", "sentence",
              "expMax", "pc1170h", "strike", "serious", "violent", "superStrike", "sexReg",
              "notes", "cats", "hasText"]
FLAG_FIELDS = ["strike", "serious", "violent", "superStrike", "sexReg"]   # 'Y' | 'N' | 'C'

# DOJ law-code abbreviation -> leginfo law code (mirrors TEXT_CODE_MAP in OpenPC.html).
TEXT_CODE_MAP = {
    "PC": "PEN", "HS": "HSC", "VC": "VEH", "BP": "BPC", "WI": "WIC", "FG": "FGC", "EL": "ELEC",
    "CC": "CORP", "CI": "CIV", "HN": "HNC", "PR": "PRC", "GC": "GOV", "RT": "RTC", "IN": "INS",
    "LC": "LAB", "FA": "FAC", "UI": "UIC", "FC": "FAM", "ED": "EDC", "MV": "MVC", "PU": "PUC",
    "SH": "SHC", "CP": "CCP", "CO": "COM", "FI": "FIN", "GO": "GOV", "MC": "MIL", "WC": "WAT",
    "CV": "CIV", "IC": "INS", "EC": "EDC",
}


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj, *, indent: int | None = 1) -> None:
    """Atomic write so an interrupted run never leaves half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=indent)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_additions() -> list:
    """Hand-made rows (enhancements and anything else not in the DOJ table). People edit
    data/additions.json; no tool writes it."""
    return load_json(ADDITIONS_JSON).get("rows", []) if ADDITIONS_JSON.exists() else []


def load_rows() -> list:
    """Every row the app gets: DOJ-derived base rows plus hand-made additions."""
    return load_json(OFFENSES_JSON) + load_additions()


def text_key(row: dict) -> str | None:
    lc = TEXT_CODE_MAP.get(row["code"])
    return f"{lc}|{row['base']}" if lc else None


def split_html(html: str) -> tuple[str, str, str]:
    """Return (before, data_block, after) around the OPC data markers."""
    b = html.find(BEGIN_MARK)
    e = html.find(END_MARK)
    if b < 0 or e < 0 or e < b or html.count(BEGIN_MARK) != 1 or html.count(END_MARK) != 1:
        raise SystemExit(f"{APP_HTML.name}: expected exactly one {BEGIN_MARK} ... {END_MARK} pair")
    b += len(BEGIN_MARK)
    return html[:b], html[b:e], html[e:]


def read_embedded(html: str) -> dict:
    _, block, _ = split_html(html)
    m = re.search(re.escape(ASSIGN) + r"(.*);\s*$", block.strip(), re.S)
    if not m:
        raise SystemExit("data block does not look like `window.OPC_DATA = {...};`")
    return json.loads(m.group(1))


def normalize_section(s: str) -> str:
    """DOJ's all-caps sections -> the app's statute-style form.

    '245 (A)(4)' -> '245(a)(4)'    '266H(B)(1)' -> '266h(b)(1)'    '289(A)(1)(A)' -> '289(a)(1)(A)'
    '14 550(B)(6)(B)' -> '14 550(b)(6)(B)' (Code of Regulations: title, space, section)
    Subdivisions (a) are lowercase, paragraphs (1) numeric, subparagraphs (A) uppercase,
    clauses (i) lowercase, as in the codes.
    """
    s = re.sub(r"\s+", " ", s.strip())
    s = re.sub(r"\s*\(\s*", "(", s)
    s = re.sub(r"\s*\)", ")", s)
    i = s.find("(")
    base, rest = (s, "") if i < 0 else (s[:i], s[i:])
    out, prev = [base.lower()], None
    for g in re.findall(r"\(([^)]*)\)", rest):
        if g.isdigit():
            kind = "num"
        elif prev == "num":
            g, kind = g.upper(), "sub"          # (1)(A): subparagraph
        else:
            g, kind = g.lower(), "low"          # (a) subdivision, or (i) clause after (A)
        out.append(f"({g})")
        prev = kind
    return "".join(out)


def base_section(section: str) -> str:
    """'245(a)(4)' -> '245'; '664/187(a)' -> '664/187'; '11350' -> '11350'."""
    return section.split("(", 1)[0]
