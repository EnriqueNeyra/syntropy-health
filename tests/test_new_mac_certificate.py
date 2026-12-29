"""The step that puts a renewed Developer ID certificate in place refuses the ones that would break the next release."""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from scripts import new_mac_certificate as new

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="it's run on a Mac")
NOW = datetime(2026, 12, 29, tzinfo=UTC)
KEY = rsa.generate_private_key(65537, 2048)
LATER = NOW + timedelta(days=365)


def exported(folder: Path, name: str = new.NAME, authority: str = "G2", until: datetime = LATER, key=KEY, password: str = "p w'd", also=()) -> Path:
    def called(common: str, unit: str) -> x509.Name:
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common), x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, unit), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Apple Inc.")])
    certificate = (x509.CertificateBuilder().subject_name(called(name, "RJ2YA2S2C8")).issuer_name(called("Developer ID Certification Authority", authority))
                   .public_key(KEY.public_key()).serial_number(1).not_valid_before(NOW - timedelta(days=1)).not_valid_after(until).sign(KEY, hashes.SHA256()))
    file = folder / "new.p12"
    if key:
        file.write_bytes(pkcs12.serialize_key_and_certificates(b"x", key, certificate, None, serialization.BestAvailableEncryption(password.encode())))
    else:
        file.write_bytes(pkcs12.serialize_key_and_certificates(None, None, None, [certificate], serialization.BestAvailableEncryption(password.encode())))
    return file


def test_the_new_certificate_is_taken(tmp_path):
    assert new.why_not(exported(tmp_path), "p w'd", NOW) == ("", "29 December 2027")


@pytest.mark.parametrize("made, password, says", [
    ({}, "wrong", "couldn't be opened"), ({"authority": "Apple Certification Authority"}, "p w'd", "G2 Sub-CA"),
    ({"until": datetime(2027, 2, 1, tzinfo=UTC)}, "p w'd", "01 February 2027 only"), ({"name": "Apple Development: Someone (644RQ944YS)"}, "p w'd", "It's for Apple Development"),
    ({"key": None}, "p w'd", "")])
def test_one_that_would_break_a_release_isnt(tmp_path, made, password, says):
    problem, until = new.why_not(exported(tmp_path, **made), password, NOW)
    assert problem and says in problem and not until and "PRIVATE" not in problem


def test_nothing_is_saved_when_it_wont_do(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(new.getpass, "getpass", lambda *_: "wrong")
    monkeypatch.setattr(new, "save", lambda *_: pytest.fail("it was saved"))
    assert new.main([str(exported(tmp_path))]) == 1 and new.main([str(tmp_path / "none.p12")]) == 1 and new.main([]) == 2
    assert "Nothing was changed" in capsys.readouterr().out
    saved = {}
    monkeypatch.setattr(new.getpass, "getpass", lambda *_: "p w'd")
    monkeypatch.setattr(new, "save", lambda name, value: saved.update({name: value}) or True)
    assert new.main([str(tmp_path / "new.p12")]) == 0 and set(saved) == {"MACOS_CERT_P12", "MACOS_CERT_PASSWORD"}
    assert "p w'd" not in capsys.readouterr().out
