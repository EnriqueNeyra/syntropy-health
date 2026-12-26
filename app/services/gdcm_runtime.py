"""Lets Windows find what GDCM needs, before pydicom looks for GDCM (once, when it's first imported).

GDCM reads JPEG Lossless and JPEG-LS scans, and needs Microsoft's C++ runtime, which not every Windows computer has.
python-gdcm brings it, in a folder Windows doesn't look in. The packaged app has it among its own files
(desktop/syntropy-health.spec); this is for a server installed without the app."""

import os
import sys
from importlib.util import find_spec
from pathlib import Path


def find() -> None:
    package = find_spec("gdcm")
    folder = Path(package.origin).parent / "bin" if package and package.origin else None
    if folder and folder.is_dir():
        os.add_dll_directory(str(folder))


if sys.platform == "win32":
    find()
