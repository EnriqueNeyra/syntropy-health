#!/bin/sh
# Installs a published release's wheel, with the versions and hashes it was published with, in a virtual environment of its own:
#   sh scripts/install_release.sh v1.2.3 FOLDER      (its files stay in FOLDER/files)
set -eu
tag=$1 folder=$2
gh release download "$tag" --repo EnriqueNeyra/syntropy-health --dir "$folder/files" \
  --pattern '*.whl' --pattern SHA256SUMS --pattern Syntropy-Health-requirements.txt
cd "$folder/files"
sed -n 's|^\([0-9a-f]*\) [ *]\(.*\.whl\)$|./\2 --hash=sha256:\1|p' SHA256SUMS > wheel.txt
[ -s wheel.txt ] || { echo "SHA256SUMS of $tag names no wheel" >&2; exit 1; }
uv venv --quiet --python 3.12 "$folder/venv"
uv pip install --quiet --python "$folder/venv" --require-hashes -r Syntropy-Health-requirements.txt -r wheel.txt
