"""Common lab tests with LOINC codes and the names people and lab reports use for them (HbA1c, LDL, "Lymphs (Absolute)"...),
and which codes are one test."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Optional

from app.core import config

LOINC = "http://loinc.org"

# Codes that are one test to a person reading their history: a method's variant, or the same analyte by mass and by moles.
# Reviewed by hand against LOINC's long names. Serum and whole-blood results stay apart, and so do tests that measure something
# else: 14635-7 is vitamin D3 alone where 62292-8 is D2 + D3, and high-sensitivity CRP isn't CRP. The first code names the group.
TEST_GROUPS = (
    # Labs
    ("4548-4", "17856-6", "59261-8"),                          # hemoglobin A1c, any method, % and mmol/mol
    ("13457-7", "18262-6", "2089-1", "22748-8", "39469-2"),    # LDL cholesterol: calculated, direct, by mass and by moles
    ("2093-3", "14647-2"),                                     # total cholesterol
    ("2085-9", "14646-4"),                                     # HDL cholesterol
    ("2571-8", "14927-8"),                                     # triglycerides
    ("2345-7", "14749-6"),                                     # glucose, serum or plasma
    ("2339-0", "15074-8"),                                     # glucose, blood
    ("2160-0", "14682-9"),                                     # creatinine
    ("1989-3", "14635-7"),                                     # 25-hydroxyvitamin D3
    ("2132-9", "14685-2"),                                     # vitamin B12
    ("2284-8", "14732-2"),                                     # folate
    ("17861-6", "2000-8"),                                     # calcium
    ("46099-8", "29265-6"),                                    # calcium corrected for albumin
    ("1975-2", "14631-6"),                                     # bilirubin, total
    ("1968-7", "14629-0"),                                     # bilirubin, direct
    ("3084-1", "14933-6"),                                     # uric acid
    ("3094-0", "14937-7"),                                     # urea nitrogen
    ("2498-4", "14798-3"),                                     # iron
    ("2986-8", "14913-8"),                                     # testosterone
    ("2143-6", "14675-3"),                                     # cortisol
    ("3024-7", "14920-3"),                                     # free T4
    ("3051-0", "14928-6"),                                     # free T3
    ("3016-3", "11580-8"),                                     # TSH
    ("2276-4", "20567-4"),                                     # ferritin
    ("1742-6", "1743-4", "1744-2"),                            # ALT
    ("1920-8", "30239-8"),                                     # AST
    ("1751-7", "61151-7"),                                     # albumin
    ("19123-9", "2601-3"),                                     # magnesium
    ("2777-1", "14879-1"),                                     # phosphate
    ("4544-3", "20570-8", "4545-0"),                           # hematocrit: counted, calculated, spun
    ("718-7", "20509-6"),                                      # hemoglobin
    ("6690-2", "26464-8"),                                     # white blood cells: counted by machine, or however
    ("789-8", "26453-1"),                                      # red blood cells
    ("777-3", "26515-7"),                                      # platelets
    ("787-2", "30428-7"),                                      # MCV
    ("785-6", "28539-5"),                                      # MCH
    ("786-4", "28540-3"),                                      # MCHC
    ("788-0", "30385-9"),                                      # RDW
    ("32623-1", "28542-9"),                                    # MPV
    # Each white cell as a share of them all, and as a count: by machine, by eye, or however. A share and a count stay apart.
    ("770-8", "26511-6", "23761-0"), ("751-8", "26499-4", "753-4"),        # neutrophils
    ("736-9", "26478-8", "737-7"), ("731-0", "26474-7", "732-8"),          # lymphocytes
    ("5905-5", "26485-3", "744-3"), ("742-7", "26484-6", "743-5"),         # monocytes
    ("713-8", "26450-7", "714-6"), ("711-2", "26449-9", "712-0"),          # eosinophils
    ("706-2", "30180-4", "707-0"), ("704-7", "26444-0", "705-4"),          # basophils
    ("71695-1", "38518-7"), ("53115-2", "51584-1"),                        # immature granulocytes
    ("4537-7", "30341-2"),                                     # sedimentation rate
    ("25428-4", "5792-7"),                                     # urine glucose, by test strip: present or not, or how much
    ("20454-5", "5804-0"),                                     # urine protein, by test strip
    ("2514-8", "5797-6"),                                      # urine ketones, by test strip
    ("32167-9", "5767-9"),                                     # how clear urine is
    ("98979-8", "62238-1", "33914-3", "77147-7", "69405-9"),  # eGFR, by any formula that gives one estimate
    # Until 2021 labs gave two estimates of each eGFR, for Black patients and for everyone else, from the same blood. One
    # history held both, so a single draw showed as a change between them, and which one was "latest" was a tie. Each is its own.
    ("88294-4", "48642-3"),                                    # eGFR if not Black (CKD-EPI, MDRD)
    ("88293-6", "48643-1"),                                    # eGFR if Black (CKD-EPI, MDRD)
    # Vitals
    ("29463-7", "3141-9"),                                     # weight
    ("8302-2", "8306-3"),                                      # height
    ("2708-6", "59408-5"),                                     # oxygen saturation
    # Blood pressure: the panel US Core uses, the one DSTU2 portals and Apple Health Records send, and "85354-6", a code this app
    # once used by mistake (no such LOINC code exists), which older simulated data still carries.
    ("85354-9", "55284-4", "85354-6"),
)
_GROUP_OF = {code: group[0] for group in TEST_GROUPS for code in group}
_MEMBERS = {group[0]: group for group in TEST_GROUPS}

# Tests labs also run on urine or other fluids, under the same bare name: a urinalysis' "Glucose", a 24-hour "Creatinine", a microscopy's
# "WBC". A name alone can't file a result under these tests' blood history, where a urine "Negative" would become the latest glucose and
# clear a high one. It has to say so. Kept apart, the worst case is a second entry for one test.
OTHER_SPECIMENS = {"718-7", "6690-2", "789-8", "2345-7", "3094-0", "3091-6", "2160-0", "2951-2", "2823-3", "2075-0", "17861-6", "2885-2", "1751-7",
                   "1975-2", "3084-1", "19123-9", "2143-6"}
_SAYS_BLOOD = re.compile(r"\b(?:serum|plasma|blood(?! cell)|bun)\b", re.I)


@lru_cache(maxsize=1)
def common_labs() -> list[dict]:
    return json.loads((config.APP_DIR / "data" / "common_labs.json").read_text())


# ---------------------------------------------------------------------------
# Which test a name means
# ---------------------------------------------------------------------------

# How reports shorten a word or write it another way: Labcorp's "Lymphs (Absolute)", "Immature Grans (Abs)", "LDL Chol Calc".
SHORT = {
    "abs": "absolute", "lymph": "lymphocytes", "lymphs": "lymphocytes", "lymphocyte": "lymphocytes", "eos": "eosinophils",
    "eosinophil": "eosinophils", "baso": "basophils", "basos": "basophils", "basophil": "basophils", "neut": "neutrophils",
    "neuts": "neutrophils", "neutrophil": "neutrophils", "mono": "monocytes", "monos": "monocytes", "monocyte": "monocytes",
    "gran": "granulocytes", "grans": "granulocytes", "granulocyte": "granulocytes", "immat": "immature", "retic": "reticulocytes",
    "reticulocyte": "reticulocytes", "chol": "cholesterol", "trig": "triglycerides", "trigs": "triglycerides",
    "triglyceride": "triglycerides", "platelet": "platelets", "plt": "platelets", "hgb": "hemoglobin", "hct": "hematocrit",
    "bili": "bilirubin", "creat": "creatinine", "pct": "percent", "vit": "vitamin", "sat": "saturation", "oh": "hydroxy",
    "ua": "urine", "colour": "color", "haemoglobin": "hemoglobin", "hb": "hemoglobin", "haematocrit": "hematocrit", "oestradiol": "estradiol",
    "leucocytes": "leukocytes", "leucocyte": "leukocyte", "cast": "casts", "antibody": "antibodies", "ab": "antibodies", "wbcs": "wbc", "rbcs": "rbc",
}
# Notes a report adds to a test's name on how it was measured, which don't make it another test: "VITAMIN D,25-OH,TOTAL,IA",
# "PLATELETS, AUTOMATED COUNT", "LDL Chol Calc (NIH)". "direct" does when the name is Bilirubin or LDL, so it isn't here.
NOISE = {"total", "ia", "lcmsms", "calc", "cal", "calculated", "auto", "automated", "count", "ct", "random", "nih", "ms", "lc",
         "by", "microscopy", "mass", "spectrometry", "equilibrium", "dialysis", "level", "levels", "lvl"}
# Except "calculated" said of osmolality: worked out from sodium, glucose and BUN, it's another test from the one measured. Labs report
# the two side by side, and the gap between them is read on its own.
_CALCULATED = {"calc", "cal", "calculated"}
_CALCULATED_IS_ANOTHER_TEST = {"osmolality", "osmolarity"}
# What it was measured in. Not said of a test that's also run on something else: "Blood, urine" is a test of its own.
_SPECIMEN = {"serum", "plasma", "blood", "whole"}
_ELSEWHERE = {"urine", "stool", "fecal", "occult", "csf", "saliva"}
_WHOLE_WORDS = ((re.compile(r"\bwhite (?:blood )?cells?\b"), "wbc"), (re.compile(r"\bred (?:blood )?cells?\b"), "rbc"))
# A unit in brackets after the name: "Lipoprotein(a) (nmol/L)", "Urine hyaline casts (per LPF)".
# "(mg/dL)", "(per 100 WBC)", "(%)". Nothing before the first "/" can be another "/": a name of many "/" took far too long.
_UNIT_IN_BRACKETS = re.compile(r"\((?:[^()/]*/[^()]*|per [^()]*|%)\)", re.I)
_BRACKETS = re.compile(r"\(([^()]*)\)")     # with no bracket inside: "[^)]*" could also take the "(", which made a name of many "(" take minutes


def _words(name: str) -> list[str]:
    """A name's words the way the catalog compares them: shortened words written out, and without notes on the method."""
    text = name.lower().replace("%", " percent ").replace("#", " absolute ")
    text = re.sub(r"'s\b", "", text)
    for pattern, word in _WHOLE_WORDS:
        text = pattern.sub(word, text)
    words = [SHORT.get(w, w) for w in re.split(r"[^a-z0-9]+", text) if w]
    drop = NOISE if _ELSEWHERE & set(words) else NOISE | _SPECIMEN
    if _CALCULATED_IS_ANOTHER_TEST & set(words):
        drop = drop - _CALCULATED
        words = ["calculated" if w in _CALCULATED else w for w in words]
    return [w for w in words if w not in drop]


def _key(words: list[str]) -> str:
    return " ".join(sorted(set(words)))


def _kind(unit: Optional[str]) -> Optional[str]:
    """Whether a unit is a share or an amount: all that tells "Neutrophils 45 %" from "Neutrophils 2.6 x10E3/uL"."""
    unit = (unit or "").strip().lower()
    if not unit:
        return None
    return "percent" if "%" in unit or unit in ("percent", "pct") else "amount"


@lru_cache(maxsize=1)
def _index() -> tuple[dict[str, list[str]], dict[str, list[dict]]]:
    """Every name to its tests' codes, and the names that mean one test or another by the unit."""
    exact: dict[str, list[str]] = {}
    by_unit: dict[str, list[dict]] = {}
    for t in common_labs():
        for key in {_key(_words(n)) for n in (t["name"], *t.get("aliases", []))}:
            exact.setdefault(key, []).append(t["loinc"])
        for key in {_key(_words(n)) for n in t.get("by_unit", [])}:
            by_unit.setdefault(key, []).append(t)
    return exact, by_unit


@lru_cache(maxsize=1)
def _by_code() -> dict[str, dict]:
    return {t["loinc"]: t for t in common_labs()}


def _look(words: list[str], unit: Optional[str]) -> tuple[str, ...]:
    exact, by_unit = _index()
    if found := exact.get(_key(words)):
        return tuple(found)
    said = "percent" if "percent" in words else "amount" if "absolute" in words else _kind(unit)
    bare = _key([w for w in words if w not in ("percent", "absolute")])
    if said and bare in by_unit:
        return tuple(t["loinc"] for t in by_unit[bare] if _kind(t.get("unit") or "1") == said)
    if said == "percent":       # "HGBA1C%", "Hematocrit %": the unit, said again in the name
        return tuple(c for c in exact.get(bare, ()) if _by_code()[c].get("unit") == "%")
    return ()


@lru_cache(maxsize=4096)
def _codes_for(name: str, unit: Optional[str] = None) -> tuple[str, ...]:
    name = _UNIT_IN_BRACKETS.sub(" ", name)
    if found := _look(_words(name), unit):
        return found
    inside = _BRACKETS.findall(name)
    outside = _look(_words(_BRACKETS.sub(" ", name)), unit) if inside else ()
    # What's in brackets has to be another name for the same test ("MCV (Mean corpuscular volume)", "AST (SGOT)") or a note on
    # the method. Anything else may make it another test: "Calcium (ionized)".
    for said in inside if outside else ():
        words = _words(said)
        if words and not set(_look(words, unit)) & set(outside):
            return ()
    return outside


def loinc_codes(name: str, unit: Optional[str] = None) -> list[str]:
    """LOINC codes of the common tests this name or abbreviation refers to ("LDL" is both the calculated and the
    directly measured test), most specific first. A name that's a share or an amount by its unit ("Neutrophils") needs the unit."""
    return list(_codes_for(name, (unit or "").strip() or None))


def matched_test(name: str, unit: Optional[str] = None) -> Optional[dict]:
    """The common test a name was matched to, for showing that match to the person before it's saved."""
    codes = loinc_codes(name, unit)
    return _by_code()[codes[0]] if codes else None


def known(name: str) -> bool:
    """Whether a common test goes by this name, with any unit."""
    if _codes_for(name):
        return True
    words = [w for w in _words(_BRACKETS.sub(" ", _UNIT_IN_BRACKETS.sub(" ", name))) if w not in ("percent", "absolute")]
    return _key(words) in _index()[1]


def same_name(a: str, b: str) -> bool:
    """Whether two names are one name written two ways: "LDL-Cholesterol" and "LDL CHOLESTEROL"."""
    key = _key(_words(a))
    return bool(key) and key == _key(_words(b))


@lru_cache(maxsize=1)
def codes() -> frozenset[str]:
    """Every code this catalog knows: the common tests', and the codes other labs use for them."""
    return frozenset(_by_code()) | frozenset(_GROUP_OF)


def test_of_code(code: str) -> Optional[dict]:
    """The common test a code is one of the codes for."""
    return _by_code().get(code) or next((_by_code()[c] for c in _MEMBERS.get(_GROUP_OF.get(code, ""), ()) if c in _by_code()), None)


_PER_FIELD = re.compile(r"/\s*\[?[hl]pf", re.I)


def test_for_result(name: str, unit: Optional[str] = None, worded: bool = False) -> Optional[dict]:
    """The common test a result read from a report is filed under, or None to leave it under the name printed. A blood test's
    bare name with words for a result ("Glucose: Negative") or counted per field of a microscope is a urinalysis' row."""
    test = matched_test(name, unit)
    if not test or test.get("panel") == "Urinalysis":
        return test
    if (worded and test["loinc"] in OTHER_SPECIMENS and not _SAYS_BLOOD.search(name)) or _PER_FIELD.search(unit or ""):
        return None
    return test


def same_test(code: str) -> str:
    """The code a test's equivalents share: one result coded two ways by two sources is the same result."""
    return _GROUP_OF.get(code, code)


def equivalent_codes() -> list[str]:
    """Every code that shares its test with another."""
    return sorted(_GROUP_OF)


def series_key(code: Optional[str], code_system: Optional[str], title: Optional[str]) -> str:
    """What makes results one test's history. A standard code, grouped with its equivalents; for an institution's own code or none,
    the common test its name means, if the name can only mean that one; otherwise that code, or that name, on its own."""
    if code in _GROUP_OF:
        return _GROUP_OF[code]
    if code and code_system == LOINC:
        return code
    codes = _codes_for(title) if title else ()
    if codes and (codes[0] not in OTHER_SPECIMENS or _SAYS_BLOOD.search(title or "")):
        return _GROUP_OF.get(codes[0], codes[0])
    return code or (title or "").lower()


def group_codes(key: str) -> tuple[str, ...]:
    """The standard codes a test's history can be filed under."""
    return _MEMBERS.get(key, (key,))
