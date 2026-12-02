"""
This server's own identity on the network: a P-256 key, and a certificate it signs itself.

Nothing a phone or browser trusts vouches for it, so the devices that use it don't check it the usual way. They pin its
key: pairing (a scanned code carries it; a typed code proves it, see POST /api/devices/pair/hello) tells a device the
SHA-256 of the key's SubjectPublicKeyInfo, and from then on it talks to the server holding that key and no other, by
whatever address it reaches it at. The certificate is renewed over the same key well before it runs out, so renewing
changes nothing a device keeps.

Kept in the database, the key encrypted on top of the database's own encryption, so a backup restored on another computer
is the same server to the devices paired with it, as its server id is (app.core.settings.server_id).
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import secrets
import ssl
import tempfile
import threading
from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.core import config, settings

KEY_SETTING = "tls.key"        # encrypted at rest: listed in settings.SECRET_KEYS
CERT_SETTING = "tls.cert"
# Apple's checks refuse a server certificate good for longer (the phone apps don't run them, as the pin decides, but
# nothing gains from being refused by them). Renewed a month before the end.
VALID_DAYS = 397
RENEW_DAYS = 30
NAME = "Syntropy Health"

_lock = threading.Lock()


class Unreadable(RuntimeError):
    """This server's own key is stored but can't be read."""

    def __init__(self) -> None:
        super().__init__("This server's key for other devices is stored but can't be read, so they can't connect. If the "
                         "encryption key was replaced, pair your devices again after running: syntropy-health key new-door")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _certificate(key: ec.EllipticCurvePrivateKey) -> x509.Certificate:
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAME)])
    now = _now()
    return (x509.CertificateBuilder()
            .subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(hours=1))
            .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            # The names a browser shown this certificate can at least match. Devices that pin the key ignore them.
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("syntropyhealth.local"), x509.DNSName("localhost")]),
                           critical=False)
            .sign(key, hashes.SHA256()))


def _same_key(cert: x509.Certificate, key: ec.EllipticCurvePrivateKey) -> bool:
    return _spki(cert.public_key()) == _spki(key.public_key())


def _spki(public_key) -> bytes:
    return public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def identity() -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    """The key and a current certificate for it, made the first time and renewed when it's near its end."""
    with _lock:
        key_pem = settings.get(KEY_SETTING)
        key: Optional[ec.EllipticCurvePrivateKey] = None
        if isinstance(key_pem, str):
            try:
                loaded = serialization.load_pem_private_key(key_pem.encode(), password=None)
            except ValueError as exc:
                raise Unreadable() from exc
            key = loaded if isinstance(loaded, ec.EllipticCurvePrivateKey) else None
            if key is None:
                raise Unreadable()
        elif settings.stored(KEY_SETTING):
            # There is one, and it can't be opened (the database's encryption key changed under it, say). Making another
            # would turn this into a different server to every device paired with it, with nothing said.
            raise Unreadable()
        if key is None:
            key = ec.generate_private_key(ec.SECP256R1())
            settings.set(KEY_SETTING, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                        serialization.NoEncryption()).decode())
            settings.set(CERT_SETTING, None)
        cert_pem = settings.get(CERT_SETTING)
        cert = x509.load_pem_x509_certificate(cert_pem.encode()) if isinstance(cert_pem, str) else None
        if (cert is None or not _same_key(cert, key)
                or cert.not_valid_after_utc - _now() < datetime.timedelta(days=RENEW_DAYS)):
            cert = _certificate(key)
            settings.set(CERT_SETTING, cert.public_bytes(serialization.Encoding.PEM).decode())
        return key, cert


def renewal_due() -> bool:
    """Whether the certificate being served should be swapped for a new one (identity() makes it)."""
    cert_pem = settings.get(CERT_SETTING)
    if not isinstance(cert_pem, str):
        return True
    cert = x509.load_pem_x509_certificate(cert_pem.encode())
    return cert.not_valid_after_utc - _now() < datetime.timedelta(days=RENEW_DAYS)


def forget() -> None:
    """Throws the key away, for one that can't be read any more. The next start makes a new one, and every paired
    device has to pair again: to them it's a different server."""
    with _lock:
        settings.set(KEY_SETTING, None)
        settings.set(CERT_SETTING, None)


def pin_of(cert: x509.Certificate) -> str:
    """What devices pin: the SHA-256 of the key's SubjectPublicKeyInfo, base64url without padding."""
    return base64.urlsafe_b64encode(hashlib.sha256(_spki(cert.public_key())).digest()).rstrip(b"=").decode()


def pin() -> str:
    return pin_of(identity()[1])


def ssl_context() -> ssl.SSLContext:
    """For the network door's listener (app.services.door). TLS 1.2 at least, as Apple's checks want.

    Python's ssl module only loads a key from a file, so the key passes through one for as long as loading takes: in a
    folder of its own inside the data folder, encrypted with a password that is never written down."""
    key, cert = identity()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    password = secrets.token_bytes(32)
    with tempfile.TemporaryDirectory(prefix=".tls-", dir=config.data_dir()) as folder:
        cert_file, key_file = Path(folder) / "server.crt", Path(folder) / "server.key"
        cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.BestAvailableEncryption(password)))
        ctx.load_cert_chain(cert_file, key_file, password=password)
    return ctx
