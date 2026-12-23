#!/usr/bin/env bash
# Puts the Claude Code that claude-code/package-lock.json names, checked against its hashes, where the sandbox can run it.
# npm runs none of the packages' own scripts: the program is a single file in the package for this kind of machine.
set -euo pipefail
folder=$(mktemp -d)
cp "$(dirname "$0")"/claude-code/package*.json "$folder"
npm ci --prefix "$folder" --ignore-scripts --no-audit --no-fund
mkdir -p /opt/issues/claude
install -m 0755 "$folder/node_modules/@anthropic-ai/claude-code-linux-x64/claude" /opt/issues/claude/claude
rm -rf "$folder"
# It never runs outside the sandbox, not even to say its version.
folder=$(mktemp -d /opt/issues/work/version.XXXX)
bash "$(dirname "$0")/sandbox.sh" tests "$folder" 60 /opt/issues/claude/claude --version
rm -rf "$folder"
