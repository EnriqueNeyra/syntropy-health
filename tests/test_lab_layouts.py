"""The ways labs lay a report out, each read into the same rows and filed under the same tests.

Every layout here is one a lab or a portal prints. A report that reads wrong becomes a case here."""

import pytest

from app.services import lab_report
from app.services.ocr import Line
from app.store import lab_catalog

# (what's printed for the test, value or words, unit, range low, range high, flag, the test it's filed under)
LAYOUTS = {
    "quest: in range and out of range columns, the unit after the range": ("""
Test Name                         In Range     Out Of Range     Reference Range        Lab
GLUCOSE                                         105 H           65-99 mg/dL            EN
UREA NITROGEN (BUN)               14                            7-25 mg/dL             EN
EGFR                              98                            > OR = 60 mL/min/1.73m2  EN
HEMOGLOBIN A1c                    5.4                           <5.7 % of total Hgb    EN
TSH                               2.31                          0.40-4.50 mIU/L        EN
HEPATITIS C ANTIBODY              NON-REACTIVE                  NON-REACTIVE           EN
""", [("GLUCOSE", 105, "mg/dL", 65, 99, "H", "Glucose"), ("UREA NITROGEN (BUN)", 14, "mg/dL", 7, 25, None, "Urea nitrogen (BUN)"),
      ("EGFR", 98, "mL/min/1.73m2", 60, None, None, "eGFR"), ("HEMOGLOBIN A1c", 5.4, "%", None, 5.7, None, "Hemoglobin A1c"),
      ("TSH", 2.31, "mIU/L", 0.4, 4.5, None, "TSH"), ("HEPATITIS C ANTIBODY", "Non-reactive", None, None, None, None, None)]),

    "labcorp: a column for the previous result and its date": ("""
Test                         Current Result and Flag    Previous Result and Date    Units       Reference Interval
Glucose 01                        83                       90     01/02/2024       mg/dL        70-99
Hematocrit 01                     51.2    High             49.0   01/02/2024       %            37.5-51.0
LDL Chol Calc (NIH) 01            77                       102    01/02/2024       mg/dL        0-99
Neutrophils 01                    45                       50     01/02/2024       %            Not Estab.
""", [("Glucose", 83, "mg/dL", 70, 99, None, "Glucose"), ("Hematocrit", 51.2, "%", 37.5, 51.0, "H", "Hematocrit"),
      ("LDL Chol Calc (NIH)", 77, "mg/dL", 0, 99, None, "LDL cholesterol (calculated)"), ("Neutrophils", 45, "%", None, None, None, "Neutrophils %")]),

    "a portal's table: the unit with the value and again with the range": ("""
Component                 Your Value            Standard Range          Flag
Sodium                    139 mmol/L            136 - 145 mmol/L
Potassium                 5.4 mmol/L            3.5 - 5.1 mmol/L        H
Creatinine                0.91 mg/dL            0.70 - 1.30 mg/dL
eGFR                      >60 mL/min/1.73m2     >60 mL/min/1.73m2
Hemoglobin A1c            5.4 %                 <=5.6 %
WBC                       5.8 K/uL              4.0 - 11.0 K/uL
""", [("Sodium", 139, "mmol/L", 136, 145, None, "Sodium"), ("Potassium", 5.4, "mmol/L", 3.5, 5.1, None, "Potassium"),
      ("Creatinine", 0.91, "mg/dL", 0.7, 1.3, None, "Creatinine"), ("eGFR", ">60", "mL/min/1.73m2", 60, None, None, "eGFR"),
      ("Hemoglobin A1c", 5.4, "%", None, 5.6, None, "Hemoglobin A1c"), ("WBC", 5.8, "K/uL", 4.0, 11.0, None, "White blood cells")]),

    "a portal's printout: the name, a 'Normal range' line, the value alone on the next": ("""
Sodium
Normal range: 136 - 145 mmol/L
139
Potassium
Normal range: 3.5 - 5.1 mmol/L
5.4  High
Hemoglobin A1c
Normal range: below 5.7 %
5.4
""", [("Sodium", 139, "mmol/L", 136, 145, None, "Sodium"), ("Potassium", 5.4, "mmol/L", 3.5, 5.1, "H", "Potassium"),
      ("Hemoglobin A1c", 5.4, "%", None, 5.7, None, "Hemoglobin A1c")]),

    "a portal's printout: 'Your value is', and the value once more": ("""
Glucose
Your value is 95 mg/dL
Normal value: 70 - 99 mg/dL
Value 95
""", [("Glucose", 95, "mg/dL", 70, 99, None, "Glucose")]),

    "the range printed before the result": ("""
Test                 Reference Range      Units      Result
Glucose              70-99                mg/dL      95
Creatinine           0.76-1.27            mg/dL      0.91
Hemoglobin           13.0-17.7            g/dL       16.8
""", [("Glucose", 95, "mg/dL", 70, 99, None, "Glucose"), ("Creatinine", 0.91, "mg/dL", 0.76, 1.27, None, "Creatinine"),
      ("Hemoglobin", 16.8, "g/dL", 13.0, 17.7, None, "Hemoglobin")]),

    "the range in brackets, a unit stuck to its value, 'Level' after the name": ("""
WBC             5.8 K/uL        [4.0-11.0]
Hemoglobin      16.8 g/dL       (13.0 - 17.7)
Platelet Count  170 K/uL        (150-450)
Glucose Level   95mg/dL         (70 - 99)
Sodium Level    139 mmol/L      (136-145)
""", [("WBC", 5.8, "K/uL", 4.0, 11.0, None, "White blood cells"), ("Hemoglobin", 16.8, "g/dL", 13.0, 17.7, None, "Hemoglobin"),
      ("Platelet Count", 170, "K/uL", 150, 450, None, "Platelets"), ("Glucose Level", 95, "mg/dL", 70, 99, None, "Glucose"),
      ("Sodium Level", 139, "mmol/L", 136, 145, None, "Sodium")]),

    "british spellings and SI units": ("""
Haemoglobin                 145 g/L          (130 - 170)
White cell count            5.8 x10^9/L      (4.0 - 11.0)
Platelet count              250 x10^9/L      (150 - 400)
Serum sodium                140 mmol/L       (133 - 146)
Serum creatinine            80 umol/L        (59 - 104)
Serum cholesterol           4.9 mmol/L
HbA1c (IFCC)                36 mmol/mol      (20 - 41)
""", [("Haemoglobin", 145, "g/L", 130, 170, None, "Hemoglobin"), ("White cell count", 5.8, "x10^9/L", 4.0, 11.0, None, "White blood cells"),
      ("Platelet count", 250, "x10^9/L", 150, 400, None, "Platelets"), ("Serum sodium", 140, "mmol/L", 133, 146, None, "Sodium"),
      ("Serum creatinine", 80, "umol/L", 59, 104, None, "Creatinine"), ("Serum cholesterol", 4.9, "mmol/L", None, None, None, "Cholesterol, total"),
      ("HbA1c (IFCC)", 36, "mmol/mol", 20, 41, None, None)]),

    "a comma for the decimal point": ("""
Glucose            5,4      mmol/L      3,9 - 5,5
Haemoglobin        14,5     g/dL        13,0 - 17,0
""", [("Glucose", 5.4, "mmol/L", 3.9, 5.5, None, "Glucose"), ("Haemoglobin", 14.5, "g/dL", 13.0, 17.0, None, "Hemoglobin")]),

    "flags written five ways": ("""
Glucose           105 (H)      mg/dL     70-99
Potassium         3.2 L        mmol/L    3.5-5.2
Calcium           10.9 HIGH    mg/dL     8.7-10.2
ALT               75 *         U/L       0-44
Ferritin          410 ↑        ng/mL     30-400
""", [("Glucose", 105, "mg/dL", 70, 99, "H", "Glucose"), ("Potassium", 3.2, "mmol/L", 3.5, 5.2, "L", "Potassium"),
      ("Calcium", 10.9, "mg/dL", 8.7, 10.2, "H", "Calcium"), ("ALT", 75, "U/L", 0, 44, None, "ALT"), ("Ferritin", 410, "ng/mL", 30, 400, "H", "Ferritin")]),

    "a word for how the result stands, between the value and the range": ("""
Glucose               95 mg/dL        In Range          65 - 99
LDL Cholesterol       131 mg/dL       Out of Range      < 100
Vitamin D             37 ng/mL        Optimal           30 - 100
""", [("Glucose", 95, "mg/dL", 65, 99, None, "Glucose"), ("LDL Cholesterol", 131, "mg/dL", None, 100, None, "LDL cholesterol (calculated)"),
      ("Vitamin D", 37, "ng/mL", 30, 100, None, "Vitamin D, 25-hydroxy")]),

    "copied text with no columns left": ("""
Glucose 95 mg/dL 70-99
Hemoglobin A1c 5.4 % 4.8-5.6
Vitamin B12 421 pg/mL 232-1245
LDL Chol Calc (NIH) 77 mg/dL 0-99
""", [("Glucose", 95, "mg/dL", 70, 99, None, "Glucose"), ("Hemoglobin A1c", 5.4, "%", 4.8, 5.6, None, "Hemoglobin A1c"),
      ("Vitamin B12", 421, "pg/mL", 232, 1245, None, "Vitamin B12"), ("LDL Chol Calc (NIH)", 77, "mg/dL", 0, 99, None, "LDL cholesterol (calculated)")]),

    "results in words, a titer, a blood group": ("""
ANA Screen, IFA            Positive  A              Negative
ANA Titer                  1:80                     <1:40
ABO Group                  O
Rh Type                    Positive
HIV 1/2 Ag/Ab              Non Reactive             Non Reactive
Urine Culture              No growth
""", [("ANA Screen, IFA", "Positive", None, None, None, None, None), ("ANA Titer", "1:80", None, None, None, None, None),
      ("ABO Group", "O", None, None, None, None, None), ("Rh Type", "Positive", None, None, None, None, None),
      ("HIV 1/2 Ag/Ab", "Non reactive", None, None, None, None, None), ("Urine Culture", "No growth", None, None, None, None, None)]),

    "a name wrapped onto two lines": ("""
Thyroid Stimulating
Hormone (TSH)              2.31        mIU/L       0.40-4.50
""", [("Thyroid Stimulating Hormone (TSH)", 2.31, "mIU/L", 0.4, 4.5, None, "TSH")]),
}


def read(row: dict) -> tuple:
    worded = row["value"] is None and bool(row["value_text"]) and row["value_text"][:1] not in "<>"
    test = lab_catalog.test_for_result(row["test"], row["unit"], worded)
    return (row["test"], row["value"] if row["value"] is not None else row["value_text"], row["unit"], row["ref_low"], row["ref_high"], row["flag"],
            test["name"] if test else None)


@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_layout_is_read_into_the_same_rows(layout):
    text, rows = LAYOUTS[layout]
    assert [read(r) for r in lab_report.parse_text(text)["results"]] == rows


def page(text: str, ocr: bool = False) -> list[Line]:
    return [Line(t, 0, i * 0.02, i * 0.02 + 0.016, frozenset(), ocr) for i, t in enumerate(text.strip("\n").splitlines())]


# A report written for the patient: each value large, the month it's from under it, the name beside one or the other.
VALUE_OVER_ITS_MONTH = """
                                      80          Vitamin D ng/mL       37
    A   LDL-Cholesterol mg/dL       Oct'26                            Oct'26
                                      92          Ferritin ng/mL        131
    A   Fasting glucose mg/dL       Oct'26                            Oct'26
        Sex Hormone Binding Globulin (SHBG) nmol/L   41
                                                    Oct'26
"""


def test_a_value_printed_over_its_month_is_read_with_the_name_beside_it():
    out = lab_report.parse_lines(page(VALUE_OVER_ITS_MONTH))
    assert [(r["test"], r["value"], r["unit"]) for r in out["results"]] == [
        ("LDL-Cholesterol", 80, "mg/dL"), ("Vitamin D", 37, "ng/mL"), ("Fasting glucose", 92, "mg/dL"), ("Ferritin", 131, "ng/mL"),
        ("Sex Hormone Binding Globulin (SHBG)", 41, "nmol/L")]
    assert all(r["where"]["bottom"] > r["where"]["top"] for r in out["results"])      # each still points at its place on the page


def test_a_report_that_gives_only_the_month_says_so_and_no_day_is_made_up():
    out = lab_report.parse_lines(page(VALUE_OVER_ITS_MONTH))
    assert out["collected"] is None and out["month"] == "2026-10"


def test_a_month_isnt_offered_when_the_report_says_the_day():
    out = lab_report.parse_lines(page("Date Collected: 10/06/2026\n" + VALUE_OVER_ITS_MONTH))
    assert out["collected"] == "2026-10-06" and out["month"] is None


def test_two_month_marks_arent_taken_for_that_layout():
    out = lab_report.parse_text("Glucose    95    mg/dL    70-99\nReported Oct'26   Printed Oct'26")
    assert out["month"] is None and [r["test"] for r in out["results"]] == ["Glucose"]


PHOTOGRAPHED = """
Test                 Result     Units        Reference Interval
WBC                  5.8        x10E3/uL     3.4-10.8
Basos                           %            Not Estab.
Immature Granulocytes   O       %            Not Estab.
Eos                  1          %            Not Estab.
"""


def test_a_row_whose_value_a_photo_lost_is_kept_empty_and_marked():
    rows = {r["test"]: r for r in lab_report.parse_lines(page(PHOTOGRAPHED, ocr=True))["results"]}
    assert list(rows) == ["WBC", "Basos", "Immature Granulocytes", "Eos"]
    assert rows["Basos"]["value"] is None and rows["Basos"]["unit"] == "%" and rows["Basos"]["unsure"] == ["value"]
    assert rows["WBC"]["unsure"] == [] and rows["Eos"]["unsure"] == []


def test_a_zero_a_photo_read_as_the_letter_o_is_a_zero_and_marked():
    rows = {r["test"]: r for r in lab_report.parse_lines(page(PHOTOGRAPHED, ocr=True))["results"]}
    assert rows["Immature Granulocytes"]["value"] == 0 and "value" in rows["Immature Granulocytes"]["unsure"]


def test_a_text_layer_is_taken_as_printed():
    """Only a photo loses a value or turns a zero into a letter: printed text with neither isn't guessed at."""
    assert [r["test"] for r in lab_report.parse_lines(page(PHOTOGRAPHED))["results"]] == ["WBC", "Eos"]


@pytest.mark.parametrize("name", ["Fasting glucose", "Fasting insulin", "Sex Hormone Binding Globulin (SHBG)"])
def test_a_test_whose_name_starts_like_a_heading_is_still_a_test(name):
    assert [r["test"] for r in lab_report.parse_text(f"{name}      41     nmol/L     10-57")["results"]] == [name]


@pytest.mark.parametrize("line", ["Height    180    cm", "Weight    75    kg", "BMI    23.1    kg/m2", "Blood pressure    118/76    mmHg"])
def test_body_measurements_on_a_report_arent_lab_results(line):
    assert lab_report.parse_text(line)["results"] == []
