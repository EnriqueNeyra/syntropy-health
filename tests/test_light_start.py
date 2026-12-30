"""What the server loads before anyone opens a page. It runs on small home servers too, and inside the Mac and Windows apps,
where every opening of the app is a start."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Loaded when they're first needed: what it takes to read a scan, a picture or a PDF.
LATER = ("pydicom", "gdcm", "pypdfium2")


def test_the_server_starts_without_what_most_people_never_use():
    said = subprocess.run([sys.executable, "-c", "import sys, app.main; print(' '.join(m for m in sys.argv[1:] if m in sys.modules))", *LATER],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert said.returncode == 0, said.stderr
    assert said.stdout.split() == [], "Loaded at every start again"
