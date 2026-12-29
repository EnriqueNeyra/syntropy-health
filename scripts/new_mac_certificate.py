"""Puts a new Developer ID certificate where the release workflow finds it, once it's exported from Keychain Access.

    python3 scripts/new_mac_certificate.py ~/Desktop/syntropy.p12

Run it yourself, signed in to GitHub with `gh`. It asks for the password chosen when exporting, looks at whether this is the
certificate a release needs, and only then saves it as the MACOS_CERT_P12 and MACOS_CERT_PASSWORD secrets of the repository's
`release` environment. Neither the key nor the password is shown, or written anywhere else.
"""
from __future__ import annotations

import base64
import getpass
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

PLACE = ["--repo", "EnriqueNeyra/syntropy-health", "--env", "release"]
NAME = "Developer ID Application: Enrique Neyra (RJ2YA2S2C8)"      # MACOS_SIGN_ID, and the team the installed apps check updates for
OPENSSL = "/usr/bin/openssl"                                        # the Mac's own, which reads what Keychain Access writes


def openssl(*args: str, given: bytes = b"", password: str = "") -> bytes:
    # The password goes in the environment of this one command: an argument could be read by any program here.
    done = subprocess.run([OPENSSL, *args], input=given, capture_output=True, env={"PATH": "/usr/bin:/bin", "P12": password})
    return done.stdout if done.returncode == 0 else b""


def why_not(file: Path, password: str, now: datetime) -> tuple[str, str]:
    """Why this file won't do, or nothing, and until when it's good."""
    if not file.is_file():
        return f"There's no file at {file}.", ""
    certificate = openssl("pkcs12", "-in", str(file), "-clcerts", "-nokeys", "-passin", "env:P12", password=password)
    if b"BEGIN CERTIFICATE" not in certificate:
        return "It couldn't be opened. The password is the one you chose when exporting it.", ""
    if certificate.count(b"BEGIN CERTIFICATE") > 1:
        return "There's more than one certificate in it. Export only the new one.", ""
    said = openssl("x509", "-noout", "-subject", "-issuer", "-enddate", "-nameopt", "multiline,utf8", given=certificate).decode(errors="replace")
    subject, _, issuer = said.partition("issuer=")
    name = re.search(r"commonName\s*= (.+)", subject)
    if not name or name[1].strip() != NAME:
        return f"It's for {name[1].strip() if name else 'something else'}. A release needs {NAME}.", ""
    until = datetime.strptime(re.search(r"notAfter=(.+) GMT", said)[1], "%b %d %H:%M:%S %Y").replace(tzinfo=UTC)
    if not re.search(r"organizationalUnitName\s*= G2\b", issuer) or until < now + timedelta(days=90):
        return (f"This one is good until {until:%d %B %Y} only. If that's 1 February 2027, it's the old one, or a new one from the old "
                "authority: choose \"G2 Sub-CA\" when making it."), ""
    key = openssl("pkcs12", "-in", str(file), "-nocerts", "-nodes", "-passin", "env:P12", password=password)
    public = openssl("pkey", "-pubout", given=key)
    if not public or public != openssl("x509", "-noout", "-pubkey", given=certificate):
        return "Its private key isn't in it. In Keychain Access, export it from \"My Certificates\", where it has an arrow beside it.", ""
    return "", f"{until:%d %B %Y}"


def save(name: str, value: str) -> bool:
    return subprocess.run(["gh", "secret", "set", name, *PLACE], input=value.encode()).returncode == 0


def main(args: list[str]) -> int:
    if len(args) != 1:
        print(__doc__)
        return 2
    file = Path(args[0]).expanduser()
    password = getpass.getpass("The password you chose when exporting it: ")
    problem, until = why_not(file, password, datetime.now(UTC))
    if problem:
        print(f"Nothing was changed. {problem}")
        return 1
    # Both or a release can't open it, so what to do after a half is said.
    if not (save("MACOS_CERT_P12", base64.b64encode(file.read_bytes()).decode()) and save("MACOS_CERT_PASSWORD", password)):
        print("GitHub didn't take it. Run this again before the next release.")
        return 1
    print(f"\nDone. Releases are signed with the new certificate, which is good until {until}.\n"
          f"Now delete {file}: the certificate stays in your keychain.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
