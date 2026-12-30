"""The few things the issue automation asks of GitHub, through the gh command that's on GitHub's machines."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.parse
from datetime import datetime


LOST = re.compile(rb"timeout|connection reset|no such host|EOF|HTTP 50[234]", re.I)
ANSWER_IN = 60      # seconds: gh itself waits for as long as GitHub leaves a line open


class Problem(RuntimeError):
    pass


def when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def who(item: dict) -> str:
    """Who wrote an issue or a comment. GitHub may name nobody once an account is gone."""
    return (item.get("user") or {}).get("login") or "ghost"


class GitHub:
    def __init__(self, repository: str, token: str | None = None):
        self.repository = repository
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None) -> object:
        """A REST call. The body goes in on standard input, so nothing in it is ever part of a command."""
        env = {**os.environ, **({"GH_TOKEN": self.token} if self.token else {})}
        where = path.lstrip("/") if path == "graphql" or path.startswith("/") else f"repos/{self.repository}/{path}"
        for wait in (2, 8, None):
            command = ["gh", "api", "--method", method, where, *(["--input", "-"] if body is not None else [])]
            try:
                done = subprocess.run(command, input=json.dumps(body).encode() if body is not None else None, env=env, capture_output=True, timeout=ANSWER_IN)
            except subprocess.TimeoutExpired:
                done = subprocess.CompletedProcess(command, 1, b"", b"timeout: GitHub didn't answer")
            # A question that got lost on the way is asked again. Anything that changes something isn't: it may have worked.
            if not done.returncode or method != "GET" or wait is None or not LOST.search(done.stderr):
                break
            time.sleep(wait)
        if done.returncode:
            raise Problem(f"{method} {where.split('?')[0]}: {done.stderr.decode('utf-8', 'replace').strip()[:300]}")
        return json.loads(done.stdout) if done.stdout.strip() else None

    def graphql(self, query: str, **variables: object) -> dict:
        answer = self.call("POST", "graphql", {"query": query, "variables": variables})
        if answer.get("errors"):
            raise Problem(str(answer["errors"][0].get("message"))[:300])
        return answer["data"]

    def lately(self, path: str, since: datetime, most: int = 5) -> tuple[list[dict], bool]:
        """What was made since then in a list that's newest first, and whether that's all of it. GitHub gives 100 at a time,
        and whoever sends more than that would otherwise not be counted."""
        found: dict[int, dict] = {}
        for page in range(1, most + 1):
            got = self.call("GET", f"{path}&per_page=100&page={page}")
            got = got["workflow_runs"] if isinstance(got, dict) else got
            fresh = [i for i in got if when(i["created_at"]) > since]
            found |= {i["id"]: i for i in fresh}
            if len(got) < 100 or len(fresh) < len(got):
                return list(found.values()), True
        return list(found.values()), False

    # Issues
    def issue(self, number: int) -> dict:
        return self.call("GET", f"issues/{int(number)}")

    def comments(self, number: int) -> list[dict]:
        """All of them, up to a thousand, oldest first."""
        return self._all(f"issues/{int(number)}/comments")

    def events(self, number: int) -> list[dict]:
        """What was done to an issue, such as a label put on it, up to a thousand, oldest first."""
        return self._all(f"issues/{int(number)}/events")

    def _all(self, path: str) -> list[dict]:
        found: list[dict] = []
        for page in range(1, 11):
            got = self.call("GET", f"{path}?per_page=100&page={page}")
            found += got
            if len(got) < 100:
                break
        return found

    def issues(self, **query: str) -> list[dict]:
        """Issues and not pull requests, which GitHub lists together."""
        found = self.call("GET", "issues?" + urllib.parse.urlencode({"per_page": "100", **query}))
        return [i for i in found if "pull_request" not in i]

    def comment(self, number: int, body: str) -> None:
        self.call("POST", f"issues/{int(number)}/comments", {"body": body})

    def delete_comment(self, comment: int) -> None:
        try:
            self.call("DELETE", f"issues/comments/{int(comment)}")
        except Problem as problem:
            if "(HTTP 404)" not in str(problem):      # its writer was quicker
                raise

    def edit(self, number: int, **fields: object) -> None:
        self.call("PATCH", f"issues/{int(number)}", fields)

    def label(self, number: int, *names: str) -> None:
        if names:
            self.call("POST", f"issues/{int(number)}/labels", {"labels": list(names)})

    def unlabel(self, number: int, name: str) -> None:
        try:
            self.call("DELETE", f"issues/{int(number)}/labels/{urllib.parse.quote(name)}")
        except Problem:
            pass      # it wasn't there

    def assign(self, number: int, login: str) -> None:
        self.call("POST", f"issues/{int(number)}/assignees", {"assignees": [login]})

    def person(self, login: str) -> dict:
        return self.call("GET", f"/users/{urllib.parse.quote(login)}")
