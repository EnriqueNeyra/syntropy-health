"""Notes from any source as readable text: paragraphs, headings, lists and tables, whatever they came as."""
from __future__ import annotations

import base64
import json

import pytest

from app.connectors import fhir_normalize as fn
from app.connectors import note_text
from app.services import ccda, renormalize, sync

CDA = """<?xml version="1.0"?><ClinicalDocument xmlns="urn:hl7-org:v3"><id root="1.2.3"/><code code="34133-9"/><title>Encounter Summary</title>
<recordTarget><patientRole><addr><city>Springfield</city><state>CA</state></addr></patientRole></recordTarget>
<component><structuredBody>{}</structuredBody></component></ClinicalDocument>"""


def _section(title: str, text: str) -> str:
    return f"<component><section><title>{title}</title><text>{text}</text></section></component>"


def _cda(*sections: str) -> str:
    return fn.decode_body(CDA.format("".join(sections)).encode(), "application/xml")


def test_line_breaks_in_the_file_arent_the_notes():
    html = "<div>Here for\n   follow up of\n knee pain.</div><div>&nbsp;</div><div><b>Plan</b></div><div>Ice and\nrest.</div>"
    assert note_text.html_to_text(html) == "Here for follow up of knee pain.\n\n## Plan\nIce and rest."


def test_lists_keep_their_levels_and_a_bullet_stays_with_its_words():
    assert note_text.html_to_text("<ul><li>Diet<ul><li>Less salt</li></ul></li><li>Walk</li></ul>") == "• Diet\n  • Less salt\n• Walk"
    assert note_text.html_to_text("<ol><li>One<li>Two</ol>") == "1. One\n2. Two"
    laid_out = "<table><tr><td>•</td><td>Rest and\n ice</td></tr><tr><td>&bull;</td><td>Follow up</td></tr></table>"
    assert note_text.html_to_text(laid_out) == "• Rest and ice\n• Follow up"
    assert note_text.tidy("Plan\n•\n\nRest\n· Ice") == "Plan\n• Rest\n• Ice"


def test_a_table_keeps_its_columns_without_the_empty_ones():
    html = "<table><tr><th>Test</th><th></th><th>Value</th></tr><tr><td>Sodium</td><td></td><td>140</td></tr></table>"
    assert note_text.html_to_text(html) == "Test\tValue\nSodium\t140"


def test_bold_is_a_heading_only_where_it_stands_out():
    assert note_text.html_to_text("<p><b>All of this</b></p><p><b>is in bold</b></p>") == "All of this\n\nis in bold"
    assert note_text.html_to_text("<p><b>Pain: 4/10</b></p><p>Text</p><p>More</p>").startswith("Pain: 4/10")


def test_preformatted_text_keeps_its_columns():
    assert note_text.html_to_text("<pre>A     1\nBB    2</pre>") == "A     1\nBB    2"


def test_broken_markup_is_still_read():
    assert note_text.html_to_text("<div><p>One<p>Two</b></div></table>Three") == "One\n\nTwo\n\nThree"
    assert len(note_text.html_to_text("<div>" * 5000 + "deep")) == 4


def test_a_summary_document_is_its_sections_not_its_codes():
    text = _cda(_section("Allergies", "Allergies<br/><table><thead><tr><th>Allergen</th><th>Reactions</th></tr></thead><tbody><tr><td>Latex</td>"
                                      "<td><list><item>Hives</item><item>Rash</item></list></td></tr></tbody></table>"),
                _section("Progress notes", "<list><item><caption>Jo Smith, MD - 12/03/2025</caption><paragraph>Seen for cough.</paragraph>"
                                           "<paragraph>Rest.</paragraph></item></list>"), _section("Empty", ""))
    assert text == ("## Allergies\nAllergen\tReactions\nLatex\tHives; Rash\n\n## Progress notes\n## Jo Smith, MD - 12/03/2025\n\n"
                    "Seen for cough.\n\nRest.")
    assert "Springfield" not in text and "34133" not in text


def _wrapped(media: str, data: bytes) -> bytes:
    return (f'<ClinicalDocument xmlns="urn:hl7-org:v3"><component><nonXMLBody><text mediaType="{media}" representation="B64">'
            f"{base64.b64encode(data).decode()}</text></nonXMLBody></component></ClinicalDocument>").encode()


def test_a_document_that_only_carries_another_is_the_one_it_carries():
    assert fn.decode_body(_wrapped("text/html", b"<p>One</p><p>Two</p>"), "text/xml") == "One\n\nTwo"
    assert ccda.wrapped_file(_wrapped("application/pdf", b"%PDF-1.4")) == ("application/pdf", b"%PDF-1.4")
    assert ccda.wrapped_file(b"<p>nonXMLBody</p>") is None


def test_markup_sent_as_plain_text_is_read_as_markup_and_other_xml_still_gives_its_words():
    assert fn.decode_body(b"<html><body><p>Hello</p></body></html>", "text/plain") == "Hello"
    assert "Hello" in fn.decode_body(b"<note><line>Hello</line></note>", "application/xml")
    assert fn.decode_body(b"Pain < 4 today", "text/plain") == "Pain < 4 today"


def test_text_kept_by_the_old_reader_gets_its_paragraphs_back():
    assert note_text.repair("Here for follow up\nof knee pain.\n\n\xa0\n\nPlan\n\nRest") == "Here for follow up\nof knee pain.\n\nPlan\nRest"
    assert note_text.unmarked("## Plan\nRest ## not this") == "Plan\nRest ## not this"


@pytest.mark.parametrize("value,document", [("Negative", False), ("No growth\nafter 5 days", False), ("word " * 60, True), ("a\nb\nc\nd", True)])
def test_a_result_thats_a_page_of_writing_is_text_and_not_a_value(value, document):
    rec = fn.normalize_observation({"resourceType": "Observation", "id": "1", "status": "final", "code": {"text": "Culture"}, "valueString": value,
                                    "category": [{"coding": [{"code": "laboratory"}]}]})
    assert (rec["value_text"] is None) == document == bool(rec["details"].get("document")) == bool(rec["narrative"])


def _stored(**details) -> dict:
    return {"details": {"attachments": [{"content_type": "text/html", "url": "Binary/1"}], **details}}


def test_notes_read_by_an_earlier_reader_are_fetched_again_once():
    assert sync._read_by_an_earlier_reader(_stored())
    assert not sync._read_by_an_earlier_reader(_stored(body_reader=note_text.READER))
    assert not sync._read_by_an_earlier_reader({"details": {"attachments": [{"content_type": "text/rtf", "url": "Binary/1"}]}})


def test_rereading_a_stored_note_keeps_text_that_came_through_a_link_and_puts_it_right():
    note = {"resourceType": "DocumentReference", "id": "n", "status": "current", "type": {"text": "Progress Notes"},
            "content": [{"attachment": {"contentType": "text/html", "url": "Binary/1"}}]}
    row = {"raw_json": json.dumps(note), "title": "Progress Notes", "narrative": "One\n\xa0\nTwo\n\nthree",
           "details_json": json.dumps({"body_fingerprint": "x"})}
    assert renormalize.reread(row, None)["narrative"] == "One\n\nTwo\nthree"
    row["details_json"] = json.dumps({"body_fingerprint": "x", "body_reader": note_text.READER})
    assert renormalize.reread(row, None)["narrative"] == row["narrative"]
