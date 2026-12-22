"""The few things the issue automation asks of GitHub, through the gh command that's on GitHub's machines."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.parse


class Problem(RuntimeError):
    pass


class GitHub:
    def __init__(self, repository: str, token: str | None = None):
        self.repository = repository
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None) -> object:
        """A REST call. The body goes in on standard input, so nothing in it is ever part of a command."""
        env = {**os.environ, **({"GH_TOKEN": self.token} if self.token else {})}
        where = path.lstrip("/") if path == "graphql" or path.startswith("/") else f"repos/{self.repository}/{path}"
        done = subprocess.run(["gh", "api", "--method", method, where, *(["--input", "-"] if body is not None else [])],
                              input=json.dumps(body).encode() if body is not None else None, env=env, capture_output=True)
        if done.returncode:
            raise Problem(f"{method} {where.split('?')[0]}: {done.stderr.decode('utf-8', 'replace').strip()[:300]}")
        return json.loads(done.stdout) if done.stdout.strip() else None

    def graphql(self, query: str, **variables: object) -> dict:
        answer = self.call("POST", "graphql", {"query": query, "variables": variables})
        if answer.get("errors"):
            raise Problem(str(answer["errors"][0].get("message"))[:300])
        return answer["data"]

    # Issues
    def issue(self, number: int) -> dict:
        return self.call("GET", f"issues/{int(number)}")

    def comments(self, number: int) -> list[dict]:
        return self.call("GET", f"issues/{int(number)}/comments?per_page=100")

    def issues(self, **query: str) -> list[dict]:
        """Issues and not pull requests, which GitHub lists together."""
        found = self.call("GET", "issues?" + urllib.parse.urlencode({"per_page": "100", **query}))
        return [i for i in found if "pull_request" not in i]

    def comment(self, number: int, body: str) -> None:
        self.call("POST", f"issues/{int(number)}/comments", {"body": body})

    def delete_comment(self, comment: int) -> None:
        self.call("DELETE", f"issues/comments/{int(comment)}")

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
