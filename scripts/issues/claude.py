"""Runs one stage of Claude Code with as little as it needs: no shell, no web, no MCP servers, no settings from the
repository, file tools that stay in one folder, a limit on turns, time and money, and an answer in the stage's shape.

On GitHub it also runs inside sandbox.sh, as a user of its own that can reach Claude's servers and nothing else."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import policy, results

HERE = Path(__file__).resolve().parent
CREDENTIALS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


class Failed(RuntimeError):
    """The stage gave nothing that can be used: Claude couldn't be reached, a limit was hit, or the answer was refused."""


class Locked(Failed):
    """Claude refused the key. Nothing works until it's changed, so this turns the run red."""


class GaveAway(Failed):
    """The answer had a piece of a credential in it. This one turns the run red."""


def rules(stage: str) -> dict:
    """What its file tools may do, from the policy. Whatever isn't allowed is refused, as there's nobody to ask."""
    tools = policy.STAGES[stage].tools
    allow = [t for t in ("Read(./**)", "Grep", "Glob") if t.split("(")[0] in tools]
    deny = []
    if "Edit" in tools:
        allow += [f"Edit(./{folder})" for folder in ("app/**", "tests/**")]      # Edit rules cover Write too
        deny += [f"Edit(./{pattern.replace('/*', '/**') if pattern.endswith('/*') else pattern})"
                 for patterns in policy.OWNERS_ONLY.values() for pattern in patterns]
    return {"permissions": {"allow": allow, "deny": deny}}


def command(stage: str, program: str = "claude") -> list[str]:
    s = policy.STAGES[stage]
    return [program, "-p", "--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
            "--permission-mode", "dontAsk", "--tools", ",".join(s.tools), "--settings", json.dumps(rules(stage)),
            "--system-prompt", (HERE / "prompts" / f"{stage}.md").read_text(encoding="utf-8"),
            "--model", s.model, "--max-turns", str(s.turns), "--max-budget-usd", str(s.dollars),
            "--output-format", "json", "--json-schema", json.dumps(results.schema(stage))]


def gives_away(text: str, secrets: list[str]) -> bool:
    """Whether a piece of a credential is in a text, as it is, backwards, or encoded."""
    squeezed = "".join(text.split())
    for secret in secrets:
        forms = [secret, secret[::-1], secret.encode().hex(), *(base64.b64encode(secret[i:].encode()).decode()[:-4] for i in range(3))]
        if any(form[i:i + 12] in squeezed for form in forms for i in range(0, max(1, len(form) - 11))):
            return True
    return False


def run(stage: str, material: dict | str, folder: Path) -> dict:
    """The stage's checked result. `material` goes in on standard input, never on a command line."""
    s = policy.STAGES[stage]
    prompt = material if isinstance(material, str) else json.dumps(material, ensure_ascii=False, indent=1)
    on_github = os.environ.get("GITHUB_ACTIONS") == "true"
    secrets = [value for name in CREDENTIALS if (value := os.environ.get(name))]
    if on_github:
        if not secrets:
            raise Failed("There's no CLAUDE_CODE_OAUTH_TOKEN in the issue-model environment.")
        call = ["bash", str(HERE / "sandbox.sh"), "claude", str(folder), str(s.seconds), *command(stage, "/opt/issues/claude/claude")]
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", *CREDENTIALS)}
    else:      # a try on someone's own computer, with their own sign-in
        call = command(stage)
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "USER", *CREDENTIALS)}
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    try:
        done = subprocess.run(call, input=prompt.encode("utf-8", "replace"), cwd=folder, env=env, capture_output=True, timeout=s.seconds + 60)
    except subprocess.TimeoutExpired:
        raise Failed(f"{stage} took longer than {s.seconds} seconds") from None
    try:
        said = json.loads(done.stdout)
    except ValueError:
        raise Failed(f"{stage} ended with code {done.returncode} and no answer") from None
    used = said.get("total_cost_usd") or 0
    print(f"{stage}: {s.model}, {said.get('num_turns')} turns, about ${used:.2f} at API prices, ended '{said.get('subtype')}'", flush=True)
    if (code := said.get("api_error_status")) in (401, 403):
        raise Locked(f"Claude refused the key ({code}). It's cut off, or it has run out: a new one goes in the issue-model environment.")
    if said.get("is_error") or not isinstance(said.get("structured_output"), dict):
        # The number of an error says what kind it is (429 is a limit, 529 is Claude being busy). Its words aren't needed on a public page.
        raise Failed(f"{stage} ended '{said.get('subtype')}' without an answer" + (f": Claude's API answered {code}" if isinstance(code, int) else ""))
    answer = said["structured_output"]
    if gives_away(json.dumps(answer), secrets):
        raise GaveAway(f"{stage} answered with part of a credential, so nothing of it is used. Change the token.")
    try:
        result = results.checked(stage, answer)
    except results.Refused as problem:
        raise Failed(str(problem)) from None
    result["_cost"] = round(used, 4)
    return result


def scratch() -> tempfile.TemporaryDirectory:
    """An empty folder, for a stage that has nothing to look at. Where sandbox.sh lets it be seen, on GitHub."""
    return tempfile.TemporaryDirectory(prefix="issues-", dir="/opt/issues/work" if os.environ.get("GITHUB_ACTIONS") == "true" else None)
