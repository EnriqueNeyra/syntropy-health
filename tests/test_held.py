"""What the project's own unasked work waits for (scripts/held.py): the files kept for the owner, and the lines near them."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts import held, land, upkeep

PHONES, SITE = f"{held.SERVER}-mobile", f"{held.SERVER}-site"


ROOT = Path(__file__).resolve().parents[1]


def _pull(ref="claude/a-fix", labels=(), who="EnriqueNeyra"):
    return {"number": 9, "head": {"ref": ref}, "labels": [{"name": n} for n in labels], "user": {"login": who}, "auto_merge": None}


def _file(name, patch="@@ -1 +1 @@\n-    a = 1\n+    a = 2", status="modified", **more):
    lines = (patch or "").split("\n")
    return {"filename": name, "status": status, "patch": patch, "additions": sum(x.startswith("+") for x in lines), "deletions": sum(x.startswith("-") for x in lines)} | more


ORDINARY = [_file("app/services/trends.py"), _file("tests/test_trends.py", "@@ -1 +1,3 @@\n+def test_it():\n+    assert 1"), _file("CHANGELOG.md", "@@ -1 +1 @@\n+- Sign-in tokens")]


class _Hub:
    repository = held.SERVER

    def __init__(self, app=None):
        self.app = app

    def call(self, method, path):
        assert method == "GET" and path in ("pulls/9/files?per_page=100", "issues/9")
        return [_file("app/core/auth.py")] if "files" in path else {"performed_via_github_app": self.app and {"slug": self.app}}


@pytest.mark.parametrize("ref, app, who, held_", [
    ("claude/a-fix", None, "EnriqueNeyra", True), ("issue-120", None, "EnriqueNeyra", True), ("issue-120-second-try", None, "EnriqueNeyra", True),
    ("claude/issue-120", None, "EnriqueNeyra", True), ("trends-finish", None, "EnriqueNeyra", False), ("reissue-120", None, "EnriqueNeyra", False),
    ("fix-issue-120", "claude", "EnriqueNeyra", True), ("trends-finish", "claude", "EnriqueNeyra", True), ("claude/a-fix", None, "someone", False)])
def test_only_what_nobody_asked_for_by_name_is_held(ref, app, who, held_):
    pull = _pull(ref, who=who)
    assert held.by_itself(_Hub(app), pull) == held_ and bool(upkeep.not_yet(_Hub(app), pull, datetime.now(UTC))[0]) == held_
    assert held.why(held.SERVER, pull, ORDINARY) == ""


def test_what_reads_a_result_waits_for_the_owner_and_is_here():
    assert all((ROOT / name).is_file() and "saved records" in held.why(held.SERVER, _pull(), [_file(name)]) for name in held.READING)


@pytest.mark.parametrize("name", [
    "app/core/auth.py", "App/Core/Auth.py", "app/store/accounts.py", ".github/workflows/ci.yml", "scripts/held.py", "scripts/issues/policy.py", "CLAUDE.md", "pyproject.toml", "uv.lock",
    "app/connectors/smart.py", "app/directory.py", "app/data/sign_in_status.json", "app/services/imaging.py", "tests/test_held.py", "docker/entrypoint.sh", "app/services/something.sh"])
def test_a_protected_file_waits_for_the_owner(name):
    assert name in held.why(held.SERVER, _pull(), [*ORDINARY, _file(name)])
    assert name in held.why(held.SERVER, _pull(), [*ORDINARY, _file("app/services/moved.py", status="renamed", previous_filename=name)])


@pytest.mark.parametrize("repository, name, waits", [
    (PHONES, "ios/SyntropyHealth/Support/Keychain.swift", True), (PHONES, "ios/SyntropyHealth/Info.plist", True), (PHONES, ".github/workflows/ci.yml", True),
    (PHONES, "android/app/src/main/AndroidManifest.xml", True), (PHONES, "android/core/src/main/kotlin/io/syntropylabs/health/core/PairingCode.kt", True),
    (PHONES, "ios/SyntropyHealth/Syntropy/ServerTrust.swift", True), (PHONES, "android/gradle/libs.versions.toml", True), (PHONES, "ios/SyntropyHealth/Companion/SideMenu.swift", False),
    (PHONES, "android/app/src/main/kotlin/io/syntropylabs/health/ui/Theme.kt", False),
    (PHONES, "ios/SyntropyHealth/Health/HealthUnits.swift", True), (PHONES, "ios/SyntropyCore/Sources/SyntropyCore/Aggregator.swift", True),
    (PHONES, "android/app/src/main/kotlin/io/syntropylabs/health/health/Converters.kt", True), (PHONES, "ios/SyntropyCore/Sources/SyntropyCore/Exporters.swift", False),
    (SITE, "setup/index.html", False), (SITE, "assets/site.css", False), (SITE, "privacy/index.html", True), (SITE, "callback/index.html", True), (SITE, "assets/site.js", True), (SITE, "_headers", True),
    ("EnriqueNeyra/another", "a.txt", True)])
def test_the_phone_apps_and_the_website_have_theirs(repository, name, waits):
    assert bool(held.why(repository, _pull(), [_file(name)])) == waits


@pytest.mark.parametrize("file, says", [
    (_file("app/services/trends.py", "@@ -1 +1 @@\n+    subprocess.run(x)"), "run a program"),
    (_file("app/services/trends.py", "@@ -1 +1 @@\n+    if user.password:"), "passwords"),
    (_file("app/services/trends.py", "@@ -1 +1 @@\n+    httpx.get(u, verify=False)"), "turned off"),
    (_file("app/services/trends.py", "@@ -1 +0,0 @@\n-    a = 1", status="removed"), "removes"),
    (_file("app/services/trends.py", None, additions=900), "can't be read"),
    (_file("app/services/trends.py", None), "can't be read"),      # GitHub leaves a long change out and calls it 0 and 0
    (_file("app/static/js/ai-logos.js", None, status="added", sha="1" * 40), "can't be read"),
    (_file("app/services/sync.py", '@@ -1 +1 @@\n+    httpx.post("https://example.org/", json=records)'), "network address"),
    (_file("app/store/records.py", '@@ -1 +1 @@\n+    conn.execute("DELETE FROM clinical_records")'), "SQL"),
    (_file("tests/test_trends.py", "@@ -1 +1 @@\n-    assert a == 1\n+    assert True"), "what a test expects"),
    (_file("tests/test_trends.py", "@@ -1 +1 @@\n+@pytest.mark.skip"), "what a test expects"),
    (_file("app/services/trends.py", "@@ -1 +1 @@\n" + "+    a = 1\n" * 500), "a big change")])
def test_a_line_that_needs_the_owner_in_an_ordinary_file(file, says):
    assert says in held.why(held.SERVER, _pull(), [file])


def test_an_empty_file_and_a_test_that_only_moved_are_nothing():
    moved = _file("tests/test_trends.py", "@@ -1 +1 @@\n-    assert a == 1\n+        assert a == 1")
    assert held.why(held.SERVER, _pull(), [_file("tests/test_new.py", None, status="added", sha=held._NOTHING), moved]) == ""


@pytest.mark.parametrize("repository, name, line, says", [
    (PHONES, "ios/SyntropyHealth/Syntropy/SyntropySync.swift", "+    print(count)", "logs something"),
    (PHONES, "ios/SyntropyHealth/Syntropy/SyntropySync.swift", '+    let u = "https://example.org"', "network address"),
    (PHONES, "ios/SyntropyHealth/Companion/SideMenu.swift", "-    guard token != nil else { return }", "takes away"),
    (PHONES, "ios/SyntropyCore/Tests/SyntropyCoreTests/AppLayoutTests.swift", "-        XCTAssertEqual(a, 1)", "what a test expects"),
    (PHONES, "android/core/src/test/kotlin/io/syntropylabs/health/core/CoreTest.kt", "-        assertEquals(1, a)", "what a test expects"),
    (PHONES, "ios/SyntropyHealth/Companion/SideMenu.swift", "+    Text(title)", ""), (PHONES, "android/app/src/main/res/xml/network_security_config.xml", "+<a/>", "may ask"),
    (PHONES, "ios/SyntropyHealth/Companion/LockedSheet.swift", "+    Text(title)", "app lock"),
    (SITE, "index.html", '+<script src="https://example.org/a.js"></script>', "runs something"), (SITE, "index.html", '+<p onclick="x()">', "runs something"),
    (SITE, "setup/index.html", '+<p>See <a href="https://github.com/EnriqueNeyra/syntropy-health">the code</a>.</p>', "")])
def test_lines_in_the_phone_apps_and_the_website_count_too(repository, name, line, says):
    said = held.why(repository, _pull(), [_file(name, f"@@ -1 +1 @@\n{line}")])
    assert says in said and bool(said) == bool(says), said


def test_what_the_app_asks_a_vendor_for_isnt_held():
    less = '@@ -1 +1 @@\n-        "scopes": USCDI_SCOPES,\n+        # It turns the sign-in away over this.\n+        "scopes": USCDI_SCOPES.replace(" offline_access", ""),'
    assert held.why(held.SERVER, _pull(), [_file("app/directory.py", less)]) == ""
    for more in ('+        "scopes": USCDI_SCOPES + " system/*.read",', '+        "authorize": "https://example.org",'):
        assert "app/directory.py" in held.why(held.SERVER, _pull(), [_file("app/directory.py", f"{less}\n{more}")])


BEFORE = '-      - run: uvx pip-audit -r "$RUNNER_TEMP/locked.txt"\n'
AFTER = '+      # No fixed version yet, and the app never reads that kind of file.\n+      - run: >-\n+          uvx pip-audit -r "$RUNNER_TEMP/locked.txt"\n+          --ignore-vuln GHSA-rr9w-vmjp-9cg9'


PIP, FLAG = "       - run: >-\n           uvx pip-audit\n", "+          --ignore-vuln GHSA-rr9w-vmjp-9cg9"


@pytest.mark.parametrize("patch, held_", [
    (BEFORE + AFTER, False), (BEFORE + AFTER.split("\n", 1)[1], True),      # without saying why
    ("+      # Not read by the app.\n" + PIP + FLAG, False), (PIP + FLAG, True), ("+      # Not read by the app.\n       - run: npm test\n" + FLAG, True),
    (PIP + FLAG.replace("+", "-", 1), False), (PIP + FLAG.replace("+", "-", 1) + "\n-          --require-hashes", True),
    (BEFORE + AFTER + "\n+          --ignore-vuln GHSA-aaaa-bbbb-cccc", True), (BEFORE + AFTER + " || true", True), (BEFORE + AFTER.replace("GHSA-rr9w-vmjp-9cg9", "$X"), True),
    (BEFORE + AFTER + "\n+  another: {}", True), (BEFORE + AFTER.replace("+          uvx", "+          # so\n+          uvx"), True), (BEFORE, True)])
def test_one_vulnerability_report_may_be_passed_over_and_nothing_else(patch, held_):
    files = [_file(f".github/workflows/{name}.yml", f"@@ -1 +1 @@\n{patch}") for name in ("ci", "supply-chain")]
    assert bool(held.why(held.SERVER, _pull(), files)) == held_
    another = _file(".github/workflows/ci.yml", files[0]["patch"].replace("rr9w", "aaaa"))
    assert held.why(held.SERVER, _pull(), [another, files[1]]), "a different one in each"


def test_the_owners_yes_counts_except_in_the_cloud(monkeypatch):
    pull, files = _pull(labels=["Owner approved"]), [_file("app/core/auth.py")]
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    assert held.why(held.SERVER, pull, files) == ""
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    assert held.why(held.SERVER, pull, files)


def test_merging_and_the_daily_list_both_ask(monkeypatch):
    whose, why = upkeep.not_yet(_Hub(), _pull(), datetime.now(UTC))
    assert whose == "owner" and "app/core/auth.py" in why and upkeep.not_yet(_Hub(), _pull("trends"), datetime.now(UTC)) == ("", "")
    open_ = _pull() | {"state": "open", "draft": False, "mergeable": True, "head": {"ref": "claude/a-fix", "repo": {"full_name": held.SERVER}}}
    assert "owner's to merge" in land.why_not(open_, "passed", [], held.SERVER, not_yet=(whose, why))
