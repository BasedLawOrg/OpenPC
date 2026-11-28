"""Section-cited clauses of California's list statutes, transcribed by hand
from the statute text in data/texts.json (leginfo export of 2026-04-07) on
2026-11-27:

  serious  PC 1192.7(c)      violent  PC 667.5(c)      sexReg  PC 290(c)(1)

Only clauses that name a Penal Code section are modeled. Descriptive clauses
("robbery", "kidnapping", "any felony punishable by life") are not; rows that
qualify through those keep whatever the base data says and aren't audited.

Each clause says what a row of a cited section should carry:
  'Y'       listed outright
  'C'       listed only when an extra fact is charged and proved
  'N'       the section is cited, but this form isn't listed
  'review'  depends on how the statute is read; reported, never enforced

Used by:
  rebuild.py  explains list flags (replaces the old generator's bare
              "cited in list statute" notes) and audits every row against
              these clauses after corrections are applied.
  update.py   classifies rows that are new in a DOJ table refresh.

If a list statute is amended, edit this file, then run rebuild.py and read
its audit report.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Which notes key the app reads for each flag (STATUS_INFO in OpenPC.html).
NOTE_KEY = {"serious": "serious", "violent": "violent", "sexReg": "sexreg", "superStrike": "super"}
OLD_PLACEHOLDER = "cited in list statute"


@dataclass(frozen=True)
class Clause:
    flag: str                 # 'serious' | 'violent' | 'sexReg'
    cite: str
    summary: str
    sections: tuple           # Penal Code base sections, e.g. ('245',)
    subdivs: tuple | None     # leading subdivisions it covers, e.g. ('(a)(1)', '(b)'); None = whole section
    value: str                # 'Y' | 'C' | 'N' | 'review'
    felony_only: bool = True
    note: str | None = None   # explanation shown in the app; defaults to a sentence built from cite+summary

    def covers(self, row: dict) -> bool:
        if row["code"] != "PC" or row["base"] not in self.sections:
            return False
        if self.subdivs is None:
            return True
        rest = row["section"][len(row["base"]):]
        return any(rest.startswith(s) for s in self.subdivs)

    def expected(self, row: dict) -> str:
        if self.felony_only and row["severity"] != "F":
            return "N"
        return self.value

    def explain(self, value: str) -> str:
        if self.note:
            return self.note
        if value == "Y":
            return f"Listed in {self.cite}: {self.summary}."
        if value == "C":
            return f"Conditional. {self.cite}: {self.summary}."
        if value == "N":
            return f"Not listed. {self.summary} ({self.cite})."
        return f"{self.cite}: {self.summary}."


S, V, R = "serious", "violent", "sexReg"
FORCE = "by force, violence, duress, menace, threat of great bodily injury, or fear of immediate and unlawful bodily injury on the victim or another person"

CLAUSES: list[Clause] = [
    # ---------------- PC 1192.7(c): serious felonies ----------------
    Clause(S, "PC 1192.7(c)(4)", "sodomy " + FORCE, ("286",), ("(c)(2)", "(d)(2)", "(d)(3)"), "Y"),
    Clause(S, "PC 1192.7(c)(4)", "sodomy " + FORCE + "; 286(d)(1) also covers a threat to retaliate, which (c)(4) doesn't",
           ("286",), ("(d)(1)",), "C"),
    Clause(S, "PC 1192.7(c)(5)", "oral copulation " + FORCE, ("287",), ("(c)(2)", "(d)(1)(A)", "(d)(2)", "(d)(3)"), "Y"),
    # ---- Attorney rulings on the other 286/287/289 forms, 2026-11-27 (REVIEW.md) ----
    Clause(S, "attorney review", "", ("286", "287"), ("(c)(1)",), "Y",
           note="Serious on attorney review (2026-11-27), consistent with 289(j): the victim is under 14 and more than 10 years younger. Also violent under PC 667.5(c)(4)/(5), so a strike either way."),
    Clause(S, "PC 1192.7(c)(4)/(5)", "", ("286", "287"), ("(c)(3)", "(d)(1)(B)"), "Y",
           note="Serious under PC 1192.7(c)(4)/(5): a threat to retaliate is treated as duress or menace (attorney review, 2026-11-27). Also violent under 667.5(c)(4)/(5)."),
    Clause(S, "attorney review", "", ("287",), ("(d)(1)(C)",), "Y",
           note="Serious on attorney review (2026-11-27): oral copulation in concert with a victim incapable of consent. Also violent under PC 667.5(c)(5)."),
    Clause(S, "PC 1192.7(c)(4)/(5)/(25)", "", ("286", "287", "289"), ("(k)",), "Y",
           note="Serious under PC 1192.7(c)(4)/(5)/(25): a threat to use a public official's authority to arrest, jail or deport is treated as duress or menace (attorney review, 2026-11-27)."),
    Clause(S, "PC 1192.7(c)(25)", "", ("289",), ("(g)",), "Y",
           note="Serious under PC 1192.7(c)(25): a threat to use a public official's authority to arrest, jail or deport is treated as duress or menace (attorney review, 2026-11-27)."),
    Clause(S, "attorney review", "", ("286", "287"), ("(b)", "(e)", "(f)", "(g)", "(h)", "(i)", "(j)"), "N",
           note="Not a serious felony: no PC 1192.7(c) clause describes this form (attorney review, 2026-11-27). It can still be serious on other facts, such as personal use of a deadly weapon (1192.7(c)(23)) or personal infliction of great bodily injury ((c)(8))."),
    Clause(S, "attorney review", "", ("289",), ("(b)", "(c)", "(d)", "(e)", "(f)", "(h)", "(i)"), "N",
           note="Not a serious felony: no PC 1192.7(c) clause describes this form (attorney review, 2026-11-27). It can still be serious on other facts, such as personal use of a deadly weapon (1192.7(c)(23)) or personal infliction of great bodily injury ((c)(8))."),
    Clause(S, "attorney review", "", ("286",), ("(a)",), "C",
           note="Conditional: 286(a) only defines sodomy, so the form isn't known from this charge code. Serious when the charged form is forcible (1192.7(c)(4)) or another form ruled serious (attorney review, 2026-11-27)."),
    Clause(S, "PC 1192.7(c)(25)", "a violation of 289(a) accomplished against the victim's will by force, violence, duress, menace, or fear of immediate and unlawful bodily injury",
           ("289",), ("(a)(1)",), "Y"),
    # Attorney rulings, 2026-11-27 (see REVIEW.md).
    Clause(S, "PC 1192.7(c)(25)", "", ("289",), ("(a)(2)",), "Y",
           note="Serious under PC 1192.7(c)(25): a sexual penetration accomplished by a threat to retaliate is treated as accomplished by duress or menace (attorney review, 2026-11-27). Also violent under 667.5(c)(11)."),
    Clause(S, "attorney review", "", ("289",), ("(j)",), "Y",
           note="Marked serious on attorney review (2026-11-27); no 1192.7(c) clause names 289(j) by section. Also violent under PC 667.5(c)(11), so a strike either way."),
    Clause(S, "PC 1192.7(c)(28)", "any felony offense that would also constitute a felony violation of Section 186.22", ("186.22",), None, "Y"),
    Clause(S, "PC 1192.7(c)(29)", "assault with the intent to commit mayhem, rape, sodomy, or oral copulation, in violation of Section 220", ("220",), None, "Y"),
    Clause(S, "PC 1192.7(c)(30)", "throwing acid or flammable substances, in violation of Section 244", ("244",), None, "Y"),
    Clause(S, "PC 1192.7(c)(31)", "assault with a deadly weapon, firearm, machinegun, assault weapon, or semiautomatic firearm or assault on a peace officer or firefighter, in violation of Section 245",
           ("245",), ("(a)(1)", "(a)(2)", "(a)(3)", "(b)", "(c)", "(d)"), "Y"),
    Clause(S, "PC 1192.7(c)(31)", "", ("245",), ("(a)(4)",), "C",
           note="Force likely to produce great bodily injury isn't in PC 1192.7(c)(31), which covers assault with a deadly weapon, firearm, machinegun, assault weapon, or semiautomatic firearm, or on a peace officer or firefighter. Serious only if the defendant personally inflicted great bodily injury (1192.7(c)(8)) or personally used a deadly weapon (1192.7(c)(23))."),
    # 245.2, 245.3 and 245.5(a) each cover a deadly weapon OR force likely to
    # produce GBI; (c)(32) lists only assault "with a deadly weapon".
    Clause(S, "PC 1192.7(c)(32)", "", ("245.2", "245.3"), None, "C",
           note="Serious only for an assault with a deadly weapon (PC 1192.7(c)(32)). This section also covers force likely to produce great bodily injury, which (c)(32) doesn't list unless the defendant personally inflicted great bodily injury (1192.7(c)(8))."),
    Clause(S, "PC 1192.7(c)(32)", "", ("245.5",), ("(a)",), "C",
           note="Serious only for an assault with a deadly weapon (PC 1192.7(c)(32)). 245.5(a) also covers force likely to produce great bodily injury, which (c)(32) doesn't list unless the defendant personally inflicted great bodily injury (1192.7(c)(8))."),
    Clause(S, "PC 1192.7(c)(32)", "assault with a deadly weapon (here, a firearm) against a school employee, in violation of Section 245.5", ("245.5",), ("(b)",), "Y"),
    Clause(S, "PC 1192.7(c)(32)", "", ("245.5",), ("(c)",), "Y",
           note="Serious under PC 1192.7(c)(32), which lists assault on a school employee in violation of Section 245.5; a stun gun or taser assault under 245.5(c) is treated as within it (attorney review, 2026-11-27)."),
    Clause(S, "PC 1192.7(c)(33)", "discharge of a firearm at an inhabited dwelling, vehicle, or aircraft, in violation of Section 246", ("246",), None, "Y"),
    Clause(S, "PC 1192.7(c)(34)", "rape or sexual penetration in concert, in violation of Section 264.1", ("264.1",), None, "Y"),
    Clause(S, "PC 1192.7(c)(35)", "continuous sexual abuse of a child, in violation of Section 288.5", ("288.5",), None, "Y"),
    Clause(S, "PC 1192.7(c)(36)", "shooting from a vehicle, in violation of subdivision (c) or (d) of Section 26100", ("26100",), ("(c)", "(d)"), "Y"),
    Clause(S, "PC 1192.7(c)(37)", "intimidation of victims or witnesses, in violation of Section 136.1", ("136.1",), None, "Y"),
    Clause(S, "PC 1192.7(c)(38)", "criminal threats, in violation of Section 422", ("422",), None, "Y"),
    Clause(S, "PC 1192.7(c)(40)", "any violation of Section 12022.53", ("12022.53",), None, "Y"),
    Clause(S, "PC 1192.7(c)(41)", "a violation of subdivision (b) or (c) of Section 11418", ("11418",), ("(b)", "(c)"), "Y"),
    Clause(S, "PC 1192.7(c)(42)", "human trafficking of a minor under 236.1(c), except under 236.1(c)(1) where the defendant was a trafficking victim at the time",
           ("236.1",), ("(c)",), "Y"),

    # ---------------- PC 667.5(c): violent felonies ----------------
    Clause(V, "PC 667.5(c)(3)", "rape as defined in paragraph (2) or (6) of subdivision (a) of Section 261", ("261",), ("(a)(2)", "(a)(6)"), "Y"),
    Clause(V, "PC 667.5(c)(24)", "rape under 261(a)(3) where it is pleaded and proved that the defendant caused the intoxication by giving the victim a controlled substance without consent, intending to sexually assault (667.5(c)(3) covers only 261(a)(2) and (a)(6))",
           ("261",), ("(a)(3)",), "C"),
    Clause(V, "PC 667.5(c)(4)", "sodomy as defined in subdivision (c) or (d) of Section 286", ("286",), ("(c)", "(d)"), "Y"),
    Clause(V, "PC 667.5(c)(5)", "oral copulation as defined in subdivision (c) or (d) of Section 287 or former Section 288a", ("287", "288a"), ("(c)", "(d)"), "Y"),
    Clause(V, "PC 667.5(c)(6)", "lewd or lascivious act as defined in subdivision (a) or (b) of Section 288", ("288",), ("(a)", "(b)"), "Y"),
    Clause(V, "PC 667.5(c)(10)", "arson in violation of subdivision (a) or (b) of Section 451", ("451",), ("(a)", "(b)"), "Y"),
    Clause(V, "PC 667.5(c)(11)", "sexual penetration as defined in subdivision (a) or (j) of Section 289", ("289",), ("(a)", "(j)"), "Y"),
    Clause(V, "PC 667.5(c)(13)", "a violation of Section 18745, 18750, or 18755", ("18745", "18750", "18755"), None, "Y"),
    Clause(V, "PC 667.5(c)(15)", "assault with the intent to commit a specified felony, in violation of Section 220", ("220",), None, "Y"),
    Clause(V, "PC 667.5(c)(16)", "continuous sexual abuse of a child, in violation of Section 288.5", ("288.5",), None, "Y"),
    Clause(V, "PC 667.5(c)(17)", "carjacking, as defined in subdivision (a) of Section 215", ("215",), ("(a)",), "Y"),
    Clause(V, "PC 667.5(c)(18)", "rape or sexual penetration, in concert, in violation of Section 264.1", ("264.1",), None, "Y"),
    Clause(V, "PC 667.5(c)(19)", "violent only when the extortion would also be a felony violation of Section 186.22 (gang)", ("518",), None, "C"),
    Clause(V, "PC 667.5(c)(20)", "violent only when the threat would also be a felony violation of Section 186.22 (gang)", ("136.1",), None, "C"),
    Clause(V, "PC 667.5(c)(21)", "first-degree burglary under 460(a) where it is charged and proved that someone other than an accomplice was present", ("460",), ("(a)",), "C"),
    Clause(V, "PC 667.5(c)(22)", "any violation of Section 12022.53", ("12022.53",), None, "Y"),
    Clause(V, "PC 667.5(c)(23)", "a violation of subdivision (b) or (c) of Section 11418", ("11418",), ("(b)", "(c)"), "Y"),
    Clause(V, "PC 667.5(c)(19)-(20)", "", ("186.22",), ("(a)", "(d)"), "N",
           note="Not listed. PC 186.22 appears in 667.5(c) only as the gang condition for extortion (c)(19) and witness threats (c)(20); this offense isn't itself a violent felony."),
    Clause(V, "PC 667.5(c)", "", ("186.22",), ("(b)",), "C",
           note="Violent only if the underlying felony is itself a violent felony under PC 667.5(c) (compare the 10-year term in 186.22(b)(1)(C)). The gang allegation alone doesn't make it violent."),

    # ---------------- PC 290(c)(1): sex-offender registration ----------------
    Clause(R, "PC 290(c)(1)", "Section 187 committed in the perpetration, or an attempt to perpetrate, rape or an act punishable under Section 286, 287, 288, or 289", ("187",), None, "C", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 207 or 209 committed with intent to violate Section 261, 286, 287, 288, or 289", ("207", "209"), None, "C", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision (c) or (d) of Section 261.5, only if the offense occurred on or after January 1, 2026", ("261.5",), ("(c)", "(d)"), "C", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 220, except assault to commit mayhem", ("220",), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision (b) or (c) of Section 236.1", ("236.1",), ("(b)", "(c)"), "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 243.4", ("243.4",), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 261", ("261",), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 264.1, 266, or 266c", ("264.1", "266", "266c"), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision (b) of Section 266h or 266i", ("266h", "266i"), ("(b)",), "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 266j, 267, 269, 285, 286, 287, 288, 288.3, 288.4, 288.5, 288.7, 289, or 311.1, or former Section 288a",
           ("266j", "267", "269", "285", "286", "287", "288", "288.3", "288.4", "288.5", "288.7", "289", "311.1", "288a"), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision (b), (c), or (d) of Section 311.2", ("311.2",), ("(b)", "(c)", "(d)"), "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "Section 311.3, 311.4, 311.10, 311.11, or 647.6, or former Section 647a",
           ("311.3", "311.4", "311.10", "311.11", "647.6", "647a"), None, "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision (c) of Section 653f", ("653f",), ("(c)",), "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "subdivision 1 or 2 of Section 314", ("314",), ("(1)", "(2)"), "Y", felony_only=False),
    Clause(R, "PC 290(c)(1)", "only an offense involving lewd or lascivious conduct under Section 272", ("272",), None, "C", felony_only=False),
    Clause(R, "PC 290(c)(1)", "any felony violation of Section 288.2", ("288.2",), None, "Y", felony_only=True,
           note=None),
    Clause(R, "PC 290.006", "", ("290.006",), None, "C", felony_only=False,
           note="Not listed in PC 290(c). Registration under PC 290.006 is discretionary: the court must find the offense was committed as a result of sexual compulsion or for purposes of sexual gratification, and state its reasons."),
]

RANK = {"Y": 3, "C": 2, "review": 1, "N": 0}


def clauses_for(row: dict, flag: str) -> list[Clause]:
    return [c for c in CLAUSES if c.flag == flag and c.covers(row)]


def section_is_cited(row: dict, flag: str) -> bool:
    return any(c.flag == flag and row["code"] == "PC" and row["base"] in c.sections for c in CLAUSES)


def expected(row: dict, flag: str) -> tuple[str | None, Clause | None]:
    """(expected value, deciding clause). (None, None) when the row's section isn't cited for this flag.
    A cited section whose subdivision no clause covers is expected to be 'N'."""
    if row.get("severity") == "E" or not section_is_cited(row, flag):
        return None, None
    best, best_c = "N", None
    for c in clauses_for(row, flag):
        v = c.expected(row)
        if best_c is None or RANK[v] > RANK[best]:
            best, best_c = v, c
    return best, best_c


def strike_from(serious: str, violent: str) -> str:
    """A strike prior is a serious or violent felony (PC 667(d), 1170.12(b))."""
    if "Y" in (serious, violent):
        return "Y"
    if "C" in (serious, violent):
        return "C"
    return "N"


# ---------------------------------------------------------------------------
# Felonies whose punishment is set out in another section. The old generator
# read 1170(h) eligibility only from a row's own section, so these all came out
# False. Used by update.py for new rows; existing rows are fixed in
# corrections.json. firearm_exception: 489 sends grand theft of a firearm to
# state prison.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PunishedUnder:
    sections: tuple
    via: str
    pc1170h: bool
    wobbler: bool
    in_app_text: bool
    why: str
    firearm_exception: bool = False


PUNISHED_UNDER = [
    PunishedUnder(("470", "475", "476"), "PC 473(a)", True, True, True,
                  "these sections define forgery (\"is guilty of forgery\"); PC 473(a): forgery is punishable by county jail up to one year or under subdivision (h) of Section 1170"),
    PunishedUnder(("484", "487", "532"), "PC 489(c)", True, True, False,
                  "felony theft is grand theft, punished under PC 489: county jail up to one year or under PC 1170(h), except grand theft of a firearm (state prison)",
                  firearm_exception=True),
    PunishedUnder(("503", "506", "508"), "PC 514 / 489(c)", True, True, False,
                  "PC 514 punishes embezzlement as theft of property of the same value or kind (public funds excepted), so felony embezzlement follows PC 489(c)"),
    PunishedUnder(("459", "460"), "PC 461(b)", True, True, False,
                  "PC 461(b): second-degree burglary is punishable by county jail up to one year or under PC 1170(h)"),
]
