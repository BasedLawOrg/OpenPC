"""Pipeline tests. Standard library only:

  python3 -m unittest discover -s tests -v        (from openpc-pipeline/)

The end-to-end tests copy a slice of the real data into a scratch pipeline,
push simulated DOJ and leginfo refreshes through update.py, rebuild, and check
that every correction and the app code survive.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

PIPE = Path(__file__).resolve().parent.parent
TOOLS = PIPE / "tools"
REAL_HTML = PIPE.parent / "OpenPC.html"
sys.path.insert(0, str(TOOLS))

import common as C          # noqa: E402
import generate as G        # noqa: E402
import listrules as L       # noqa: E402
import punishment_diff as P  # noqa: E402
import update as U          # noqa: E402

APP_STUB = """<!DOCTYPE html><html><body>
<script>/* APP CODE SENTINEL: must survive every rebuild byte for byte */ const x = "</div>";</script>
<script id="opc-data">
/* OPC:DATA:BEGIN */
window.OPC_DATA = {"offenses":[],"texts":{},"meta":{}};

/* OPC:DATA:END */
</script>
<script>/* MORE APP CODE */</script>
</body></html>
"""

# Rows the end-to-end tests use: corrected rows of several kinds, plain rows, a hand-made enhancement.
SAMPLE_IDS = ["pc-168", "pc-170", "pc-265", "pc-272", "pc-2443", "pc-3696", "pc-3695", "pc-2549", "pc-64",
              "pc-82", "pc-85", "pc-97", "pc-210", "pc-211", "pc-314", "pc-329", "pc-4357",
              "vc-2419", "hs-1866", "pc-enh-12022_a_1"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(tool: str, *args, env=None, check=True):
    p = subprocess.run([sys.executable, str(TOOLS / tool), *args], capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        raise AssertionError(f"{tool} {' '.join(args)} exited {p.returncode}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def doj_files(rows, folder: Path):
    """Write rows as DOJ chsoff.csv + macrcode.csv (no header, all caps, macrcode with '245 (A)(4)' spacing)."""
    ch, mc = io.StringIO(), io.StringIO()
    cw, mw = csv.writer(ch, quoting=csv.QUOTE_ALL), csv.writer(mc, quoting=csv.QUOTE_ALL)
    for i, r in enumerate(rows):
        off = r.get("_doj") or f"{10000 + i}"
        sec = r["section"].upper()
        s3, s6 = f"{100 + i % 800}", f"{20000 + i:06d}"
        cw.writerow(["01", off, "01", sec, r["code"], r["desc"], "", r["severity"], "", "", s3, s6, "20120101", "99999999", "*"])
        mw.writerow(["06", s3, s6.lstrip("0"), r["severity"], sec.replace("(", " (", 1), r["code"], r["desc"] + " (LONG FORM)", r["sentence"]])
    (folder / "chsoff.csv").write_text(ch.getvalue(), encoding="utf-8")
    (folder / "macrcode.csv").write_text(mc.getvalue(), encoding="utf-8")


class Scratch:
    """A throwaway pipeline: tools from the repo, a slice of the real data, a stub app page."""

    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="opc-test-"))
        self.root = self.dir / "openpc-pipeline"
        (self.root / "data").mkdir(parents=True)
        self.html = self.dir / "OpenPC.html"
        self.html.write_text(APP_STUB, encoding="utf-8")
        real_rows = C.load_json(PIPE / "data/offenses.json")
        real_add = C.load_json(PIPE / "data/additions.json")["rows"]
        real = {r["id"]: r for r in real_rows + real_add}
        self.rows = [real[i] for i in SAMPLE_IDS]
        texts = C.load_json(PIPE / "data/texts.json")
        keep = {C.text_key(r) for r in self.rows}
        C.save_json(self.root / "data/offenses.json", [r for r in self.rows if "-enh-" not in r["id"]])
        C.save_json(self.root / "data/additions.json", {"rows": [r for r in self.rows if "-enh-" in r["id"]]})
        C.save_json(self.root / "data/texts.json", {k: v for k, v in texts.items() if k in keep})
        C.save_json(self.root / "data/meta.json", {"sources": "test"})
        corr = C.load_json(PIPE / "data/corrections.json")
        corr["corrections"] = [c for c in corr["corrections"] if c["id"] in SAMPLE_IDS]
        self.corrections = corr["corrections"]
        C.save_json(self.root / "data/corrections.json", corr)
        self.env = dict(os.environ, OPC_PIPELINE_ROOT=str(self.root), OPC_APP_HTML=str(self.html))

    def data(self):
        return C.read_embedded(self.html.read_text(encoding="utf-8"))

    def outside(self):
        b, _, a = C.split_html(self.html.read_text(encoding="utf-8"))
        return b, a

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.s = Scratch()
        self.addCleanup(self.s.cleanup)

    def test_rebuild_applies_corrections_and_keeps_app_code(self):
        before = self.s.outside()
        corr_hash = sha(self.s.root / "data/corrections.json")
        run("rebuild.py", env=self.s.env)
        self.assertEqual(self.s.outside(), before, "text outside the data markers changed")
        self.assertEqual(sha(self.s.root / "data/corrections.json"), corr_hash)
        by = {r["id"]: r for r in self.s.data()["offenses"]}
        self.assertEqual((by["pc-168"]["serious"], by["pc-168"]["strike"]), ("C", "C"))      # 245(a)(4)
        self.assertEqual(by["pc-170"]["serious"], "Y")                                         # 245(a)(1) untouched
        self.assertTrue(by["pc-265"]["pc1170h"])                                               # 459 second degree
        self.assertEqual(by["pc-2443"]["sexReg"], "C")                                         # 272
        self.assertEqual((by["pc-3696"]["serious"], by["pc-3696"]["sexReg"], by["pc-3696"]["strike"]), ("N", "Y", "N"))
        self.assertNotIn("cited in list statute", json.dumps(self.s.data()))
        self.assertTrue(all(not k.startswith("_") for r in by.values() for k in r))
        self.assertEqual(run("rebuild.py", "--check", env=self.s.env).returncode, 0)

    def test_doj_refresh_keeps_ids_and_corrections(self):
        corr_hash = sha(self.s.root / "data/corrections.json")
        add_hash = sha(self.s.root / "data/additions.json")
        run("rebuild.py", env=self.s.env)
        before_outside = self.s.outside()
        rows = json.loads(json.dumps(self.s.rows))
        by = {r["id"]: r for r in rows}
        by["pc-168"]["desc"] = "ADW:FORCE LIKELY GBI"         # DOJ revises a corrected row's literal
        by["pc-85"]["sentence"] = "3,4,7 YRS"                 # plain row: new sentence
        by["pc-97"]["desc"] = "BATTERY:PERSON"                # plain row: new literal
        dropped = [by.pop("pc-4357"), by.pop("pc-2443")]       # one plain row, one corrected row vanish
        doj = [r for r in rows if r["id"] in by and "-enh-" not in r["id"]]
        doj += [
            {"code": "PC", "section": "487(z)", "severity": "F", "desc": "GRAND THEFT:TEST ITEM", "sentence": "16 MO,2,3 YRS OR J"},
            {"code": "PC", "section": "136.1(z)", "severity": "F", "desc": "DISSUADE WITNESS:TEST", "sentence": "2,3,4 YRS"},
            {"code": "PC", "section": "245(a)(4)", "severity": "F", "desc": "ADW/FORCE:POSSIBLE GBI:NEW LITERAL", "sentence": "2,3,4 YRS"},
        ]
        doj_files(doj, self.s.dir)
        args = ["doj", "--chsoff", str(self.s.dir / "chsoff.csv"), "--macrcode", str(self.s.dir / "macrcode.csv"), "--as-of", "2026-12-01"]
        out = run("update.py", *args, env=self.s.env).stdout
        self.assertIn("has a correction; kept description", out)
        run("rebuild.py", env=self.s.env)

        self.assertEqual(sha(self.s.root / "data/corrections.json"), corr_hash, "update/rebuild wrote corrections.json")
        self.assertEqual(self.s.outside(), before_outside, "app code changed")
        base = {r["id"]: r for r in C.load_json(self.s.root / "data/offenses.json")}
        app = {r["id"]: r for r in self.s.data()["offenses"]}

        for rid in by:                                          # every surviving id kept
            self.assertIn(rid, app)
        self.assertEqual(app["pc-168"]["desc"], "ADW/FORCE:POSSIBLE GBI")   # fingerprint protected
        self.assertEqual(base["pc-168"]["_dojDesc"], "ADW:FORCE LIKELY GBI")
        self.assertEqual((app["pc-168"]["serious"], app["pc-168"]["strike"]), ("C", "C"))
        self.assertEqual(app["pc-85"]["sentence"], self.s.rows[SAMPLE_IDS.index("pc-85")]["sentence"])   # kept
        self.assertEqual(base["pc-85"]["_dojSentence"], "3,4,7 YRS")
        self.assertIn("sentences where macrcode.csv disagrees: 1", out)
        self.assertEqual(app["pc-97"]["desc"], "BATTERY:PERSON")
        self.assertTrue(app["pc-265"]["pc1170h"])
        self.assertIn("pc-enh-12022_a_1", app)                  # hand-made (additions.json), never in DOJ
        self.assertNotIn("pc-enh-12022_a_1", base)
        self.assertEqual(sha(self.s.root / "data/additions.json"), add_hash, "update/rebuild wrote additions.json")
        for r in dropped:
            self.assertEqual(base[r["id"]]["_dojMissing"], "2026-12-01")
        self.assertEqual(app["pc-2443"]["sexReg"], "C")         # corrected row survives being dropped by DOJ

        new = {r["section"]: r for r in base.values() if r.get("_new")}
        self.assertEqual(set(new), {"487(z)", "136.1(z)", "245(a)(4)"})
        g = new["487(z)"]
        self.assertTrue(g["pc1170h"] and g["wobbler"])          # punished under PC 489(c)
        self.assertEqual(g["expMax"], {"y": 3, "m": 0, "d": 0})
        w = new["136.1(z)"]
        self.assertEqual((w["serious"], w["violent"], w["strike"]), ("Y", "C", "Y"))
        self.assertEqual(new["245(a)(4)"]["serious"], "C")      # clause table, not the old over-broad rule
        max_old = max(int(i.split("-")[-1]) for i in by if i.split("-")[-1].isdigit())
        self.assertTrue(all(int(r["id"].split("-")[-1]) > max_old for r in new.values()))

        # A second identical refresh changes nothing: rows now match by DOJ offense code.
        snapshot = sha(self.s.root / "data/offenses.json")
        out2 = run("update.py", *args, env=self.s.env).stdout
        self.assertIn("new 0;", out2)
        self.assertEqual(sha(self.s.root / "data/offenses.json"), snapshot)

        # Opting in adopts DOJ's sentence and re-derives the maximum term.
        run("update.py", *args, "--take-doj-sentences", env=self.s.env)
        run("rebuild.py", env=self.s.env)
        app = {r["id"]: r for r in self.s.data()["offenses"]}
        self.assertEqual((app["pc-85"]["sentence"], app["pc-85"]["expMax"]), ("3,4,7 YRS", {"y": 7, "m": 0, "d": 0}))
        self.assertEqual(sha(self.s.root / "data/corrections.json"), corr_hash)

    def test_prune_never_removes_corrected_or_handmade_rows(self):
        rows = [r for r in self.s.rows if r["id"] not in ("pc-4357", "pc-2443") and "-enh-" not in r["id"]]
        doj_files(rows, self.s.dir)
        run("update.py", "doj", "--chsoff", str(self.s.dir / "chsoff.csv"), "--macrcode", str(self.s.dir / "macrcode.csv"),
            "--prune", env=self.s.env)
        ids = {r["id"] for r in C.load_json(self.s.root / "data/offenses.json")}
        self.assertNotIn("pc-4357", ids)
        self.assertIn("pc-2443", ids)
        run("rebuild.py", env=self.s.env)
        self.assertIn("pc-enh-12022_a_1", {r["id"] for r in self.s.data()["offenses"]})

    def test_suppress_correction_hides_a_row(self):
        corr = C.load_json(self.s.root / "data/corrections.json")
        r = next(x for x in self.s.rows if x["id"] == "pc-97")
        corr["corrections"].append({"id": "pc-97", "match": {k: r[k] for k in ("code", "section", "severity", "desc")},
                                    "set": {"suppress": True}, "was": {"suppress": None}, "why": "test"})
        C.save_json(self.s.root / "data/corrections.json", corr)
        p = run("rebuild.py", env=self.s.env)
        self.assertIn("suppressed by corrections", p.stdout)
        ids = {x["id"] for x in self.s.data()["offenses"]}
        self.assertNotIn("pc-97", ids)
        self.assertIn("pc-82", ids)

    def test_stale_correction_stops_the_build(self):
        run("rebuild.py", env=self.s.env)
        good = self.s.html.read_bytes()
        rows = C.load_json(self.s.root / "data/offenses.json")
        for r in rows:
            if r["id"] == "pc-168":
                r["section"] = "245(a)(9)"             # fingerprint no longer matches, and nothing else does
        C.save_json(self.s.root / "data/offenses.json", rows)
        p = run("rebuild.py", env=self.s.env, check=False)
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("can't be applied", p.stdout)
        self.assertEqual(self.s.html.read_bytes(), good, "app was written despite the error")

    def test_correction_follows_a_renumbered_row(self):
        rows = C.load_json(self.s.root / "data/offenses.json")
        for r in rows:
            if r["id"] == "pc-168":
                r["id"] = "pc-99999"
        C.save_json(self.s.root / "data/offenses.json", rows)
        p = run("rebuild.py", env=self.s.env)
        self.assertIn("row now has id pc-99999", p.stdout)
        app = {r["id"]: r for r in self.s.data()["offenses"]}
        self.assertEqual(app["pc-99999"]["serious"], "C")

    def test_upstream_change_is_reported_but_correction_wins(self):
        rows = C.load_json(self.s.root / "data/offenses.json")
        for r in rows:
            if r["id"] == "pc-265":
                r["pc1170h"] = None                    # some other upstream value
        C.save_json(self.s.root / "data/offenses.json", rows)
        p = run("rebuild.py", env=self.s.env)
        self.assertIn("since the fix was written", p.stdout)
        self.assertTrue({r["id"]: r for r in self.s.data()["offenses"]}["pc-265"]["pc1170h"])

    def test_leginfo_texts_refresh(self):
        key = C.text_key(next(r for r in self.s.rows if r["id"] == "pc-82"))          # PEN|211
        sec = key.split("|")[1]
        caml = ('<?xml version="1.0" ?><caml:LawSection xmlns:caml="http://lc.ca.gov/legalservices/schemas/caml.1#">'
                f'<caml:Num>{sec}.</caml:Num><caml:LawSectionVersion><caml:Content>'
                '<p>(a)<span class="EnSpace"/>Robbery is the <i>felonious</i> taking   of property.</p>'
                '<p>(b) New paragraph.</p></caml:Content></caml:LawSectionVersion></caml:LawSection>')
        old_caml = caml.replace("New paragraph", "OLD VERSION")
        future = caml.replace("New paragraph", "FUTURE VERSION")

        def rec(i, flg, eff, lob, code="PEN", num=sec + "."):
            vals = [f"id{i}", code, num, "2026", "1", "1", eff, f"v{i}", "", "", "", "", "", "Amended by `Stats.` 2026", lob, flg, "u", "2026-01-01"]
            return "\t".join(f"`{v}`" if "\t" in v or "`" in v else v for v in vals[:13]) + "\t`Amended by Stats. 2026, Ch. 1.`\t" + "\t".join(vals[14:])

        dat = "\n".join([rec(1, "Y", "2026-01-01 00:00:00", "LAW_SECTION_TBL_1.lob"),
                         rec(2, "N", "2020-01-01 00:00:00", "LAW_SECTION_TBL_2.lob"),
                         rec(3, "Y", "2099-01-01 00:00:00", "LAW_SECTION_TBL_3.lob"),
                         rec(4, "Y", "2026-01-01 00:00:00", "LAW_SECTION_TBL_4.lob", code="INS", num="1733.")]) + "\n"
        z = self.s.dir / "pubinfo_test.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("LAW_SECTION_TBL.dat", dat)
            zf.writestr("LAW_SECTION_TBL_1.lob", caml)
            zf.writestr("LAW_SECTION_TBL_2.lob", old_caml)
            zf.writestr("LAW_SECTION_TBL_3.lob", future)
            zf.writestr("LAW_SECTION_TBL_4.lob", caml)
        corr_hash = sha(self.s.root / "data/corrections.json")
        out = run("update.py", "texts", "--pubinfo", str(z), "--as-of", "2026-12-01", env=self.s.env).stdout
        self.assertIn("changed 1", out)
        texts = C.load_json(self.s.root / "data/texts.json")
        self.assertEqual(texts[key], "(a)Robbery is the felonious taking of property.\n(b) New paragraph.")
        self.assertNotIn("INS|1733", texts)            # no INS row in this slice, so not wanted
        self.assertEqual(sha(self.s.root / "data/corrections.json"), corr_hash)
        run("rebuild.py", env=self.s.env)
        self.assertIn("New paragraph", self.s.data()["texts"][key])


class Units(unittest.TestCase):
    def test_version_window_reads_operative_and_repeal_dates(self):
        rec = lambda eff, hist: {"EFFECTIVE_DATE": eff, "HISTORY": hist}
        self.assertEqual(U.version_window(rec("2026-01-01 00:00:00", "Amended by Stats. 2025. Effective January 1, 2026. Repealed as of January 1, 2031, by its own provisions.")),
                         ("20260101", "20310101"))
        self.assertEqual(U.version_window(rec("2026-01-01 00:00:00", "Repealed and added by Stats. 2025. Operative January 1, 2031, by its own provisions.")),
                         ("20310101", "99999999"))
        self.assertEqual(U.version_window(rec("NULL", "Added by Stats. 1957, Ch. 1019.")), ("00000000", "99999999"))

    def test_caml_tables_are_not_duplicated(self):
        x = (b'<caml:Content xmlns:caml="x"><p>Species: <table><tbody><tr><td><p>(a)</p></td><td><p>Class Aves</p></td></tr>'
             b'<tr><td><p>(b)</p></td><td><p>Class Mammalia</p></td></tr></tbody></table></p><p>Next.</p></caml:Content>')
        self.assertEqual(U.caml_to_text(x), "Species:\n(a) Class Aves\n(b) Class Mammalia\nNext.")

    def test_sentence_parser_reproduces_every_existing_maximum(self):
        rows = C.load_json(PIPE / "data/offenses.json") + C.load_json(PIPE / "data/additions.json")["rows"]
        bad = [(r["id"], r["sentence"], r["expMax"]) for r in rows
               if r["severity"] in "FME" and G.parse_sentence(r["sentence"]) != r["expMax"]]
        self.assertEqual(bad, [])

    def test_section_normalizer(self):
        for doj, app in [("245 (A)(4)", "245(a)(4)"), ("266H(B)(1)", "266h(b)(1)"), ("289(A)(1)(A)", "289(a)(1)(A)"),
                         ("14 550(B)(6)(B)", "14 550(b)(6)(B)"), ("667(E)(2)(C)(IV)", "667(e)(2)(C)(iv)"), ("11350", "11350")]:
            self.assertEqual(C.normalize_section(doj), app)
        rows = C.load_json(PIPE / "data/offenses.json")
        misses = sum(C.normalize_section(r["section"].upper()) != r["section"] for r in rows)
        self.assertLessEqual(misses, 4)               # known base-data quirks such as "171F.1"

    def test_caml_text_matches_existing_style(self):
        x = b'<caml:Content xmlns:caml="x"><p>(a)<span class="EnSpace"/>Every  person</p><p>(b) Other</p></caml:Content>'
        self.assertEqual(U.caml_to_text(x), "(a)Every person\n(b) Other")
        self.assertEqual(U.caml_to_text(b"<p>broken <b>xml</p>"), "broken xml")

    def test_strike_rule(self):
        self.assertEqual(L.strike_from("Y", "N"), "Y")
        self.assertEqual(L.strike_from("C", "N"), "C")
        self.assertEqual(L.strike_from("N", "C"), "C")
        self.assertEqual(L.strike_from("N", "N"), "N")


class PunishmentDiff(unittest.TestCase):
    """tools/punishment_diff.py on the real statute texts."""

    @classmethod
    def setUpClass(cls):
        cls.texts = C.load_json(PIPE / "data/texts.json")
        cls.base = {r["id"]: r for r in C.load_json(PIPE / "data/offenses.json")}

    def result(self, rid, **changes):
        return P.compare(dict(self.base[rid], **changes), self.texts)

    def test_catches_wrong_sentences(self):
        for rid, wrong, right in [("pc-3689", "3,4,5 YRS", "5,8,12 YRS"),                   # PC 236.1(a)
                                  ("pc-43", "5,8,11 YRS", "LIFE"),                           # PC 209(b)(1)
                                  ("pc-217", "LIFE", "LIFE W/O PAROLE")]:                    # PC 11418(b)(2)
            self.assertEqual(self.result(rid, sentence=wrong)["result"], "MISMATCH", rid)
            self.assertEqual(self.result(rid, sentence=right)["result"], "match", rid)

    def test_same_maximum_is_not_enough(self):
        # PC 266j is 3, 6 or 8 years. check_sentences.py compares maximums and passes 3, 5 or 8.
        self.assertEqual(self.result("pc-2199", sentence="3,5,8 YRS")["result"], "MISMATCH")
        self.assertEqual(self.result("pc-2199", sentence="3,6,8 YRS")["result"], "match")

    def test_reads_the_flags(self):
        self.assertEqual(self.result("pc-2607")["wobbler_statute"], "yes")                  # PC 136.1(a)(1)
        self.assertEqual(self.result("pc-218")["h_statute"], "no")                          # PC 11418(d): state prison


@unittest.skipUnless(REAL_HTML.exists(), "OpenPC.html not found next to the pipeline")
class RealRepo(unittest.TestCase):
    def test_app_is_built_from_current_data_and_audit_is_clean(self):
        p = run("rebuild.py", "--check", "--strict", check=False)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_no_tool_writes_corrections_or_additions(self):
        for f in TOOLS.glob("*.py"):
            src = f.read_text(encoding="utf-8")
            for name in ("CORRECTIONS_JSON", "ADDITIONS_JSON"):
                self.assertNotRegex(src, r"save_json\(\s*C\." + name, f.name)
                self.assertNotRegex(src, name + r"[^\n]*open\([^)]*['\"]w", f.name)

    def test_contradicted_doj_rows_are_hidden(self):
        app = {r["id"] for r in C.read_embedded(REAL_HTML.read_text(encoding="utf-8"))["offenses"]}
        self.assertNotIn("pc-5786", app)    # PC 273j(a)(1) as a felony: PC 273j(c) makes it a misdemeanor
        self.assertIn("pc-2214", app)


if __name__ == "__main__":
    unittest.main()
