"""Makes the key that signs each release's SHA256SUMS, for the apps' updater to check (desktop/updater.py).

    python scripts/new_release_key.py

Run it once, signed in to GitHub with `gh`. The private key never shows: it goes straight into the RELEASE_SIGNING_KEY
secret of the repository's `release` environment, and into one file in your home folder for your password manager. What's
printed is the public key, for RELEASE_PUBLIC_KEY in app/services/updates.py. From then on the release workflow signs, and
it refuses to publish without a signature once the public key is in the code. Apps with the public key built in won't
install an unsigned release, and there's no way to change the key in apps already out there without the old key's signature
on the release that brings the new one. So keep the private key safe, and this won't make another while there's one.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

CODE = Path(__file__).resolve().parent.parent / "app" / "services" / "updates.py"
NAME = "RELEASE_SIGNING_KEY"
PLACE = ["--repo", "EnriqueNeyra/syntropy-health", "--env", "release"]
LIST = f"gh secret list {' '.join(PLACE)}"
FILE = "syntropy-release-signing-key.pem"


def line(key: Ed25519PrivateKey) -> str:
    """The key's public half, as it's put in the code."""
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return f'RELEASE_PUBLIC_KEY = "{base64.b64encode(public).decode()}"'


def line_of(file: Path) -> str:
    """The same for a key that's in a file, or nothing when there's none in it."""
    try:
        return line(serialization.load_pem_private_key(file.read_bytes(), None))
    except (OSError, ValueError, TypeError, AttributeError):
        return ""


def why_not(file: Path) -> str:
    """Why a key isn't made now, or nothing. A second one would lock out every app that has the first."""
    built_in = re.search(r'^RELEASE_PUBLIC_KEY = "([^"]*)"$', CODE.read_text(encoding="utf-8"), re.M)
    if not built_in:
        return f"RELEASE_PUBLIC_KEY isn't where it's expected in {CODE}."
    if built_in[1]:
        return "There's a public key in app/services/updates.py already, and the apps that have it trust only that one."
    if file.exists() or file.is_symlink():
        return (f"{file} is there already, from an earlier run. If `{LIST}` shows {NAME}, it's that key: put it in your "
                "password manager and delete the file. If not, nothing uses it: delete it, and run this again."
                + (f"\n\nThat key's line for app/services/updates.py:\n\n{public}" if (public := line_of(file)) else ""))
    try:
        asked = subprocess.run(["gh", "secret", "list", *PLACE, "--json", "name"], capture_output=True, text=True)
        if asked.returncode:
            return f"GitHub didn't say which secrets there are: {asked.stderr.strip()[:300]}"
        names = [one["name"] for one in json.loads(asked.stdout)]
    except (OSError, ValueError, TypeError, KeyError) as problem:
        return f"GitHub couldn't be asked which secrets there are ({type(problem).__name__}). This needs `gh`, signed in."
    return (f"{NAME} exists already, in the `release` environment, and its key should be in your password manager. If nobody has it, it "
            "can't be got back, but no app trusts it yet either, since there's no public key in the code: "
            f"`gh secret delete {NAME} {' '.join(PLACE)}`, and run this again.") if NAME in names else ""


def main() -> None:
    file = Path.home() / FILE
    if why := why_not(file):
        sys.exit(f"No key was made. {why}")
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    # The file first: GitHub never shows a secret again, so a key that's only there couldn't be kept.
    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as copy:
        copy.write(private)
    try:
        # On standard input: a command's arguments can be seen by everything that runs on this computer.
        done = subprocess.run(["gh", "secret", "set", NAME, *PLACE], input=private, capture_output=True)
        stored, said = done.returncode == 0, done.stderr.decode(errors="replace").strip()[:300]
    except (KeyboardInterrupt, OSError):
        stored, said = False, "it was interrupted"
    if not stored and re.search(r"\bHTTP 4(?!08)\d\d\b", said):
        file.unlink()
        sys.exit(f"No key was kept: GitHub refused it ({said}).")
    if not stored:      # GitHub may have it, and then this file is the only copy
        sys.exit(f"""It isn't known whether GitHub has the key ({said}). It's in this file, so nothing is lost:

    {file}

Look with `{LIST}`. If that shows {NAME}, this is its key: put the file in your password manager, delete it, and
put this in app/services/updates.py:

{line(key)}

If it doesn't, delete the file and run this again.""")
    print(f"""The private key is in GitHub, as {NAME} in the `release` environment, and in one file:

    {file}

Put that file in your password manager, then delete it. GitHub won't show the key again, and without it no app that trusts
it can ever be given another.

In app/services/updates.py:

{line(key)}""")


if __name__ == "__main__":
    main()
