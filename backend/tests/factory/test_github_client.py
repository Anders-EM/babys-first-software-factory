import base64
import dataclasses
import json
import unittest

import httpx

from backend.factory import github_client
from backend.factory.sandbox import AgentResult, ChangedFile, FileChange, TicketJob

JOB = TicketJob(
    "PROJ-1",
    "Add login",
    "Line one\nLine two",
    "https://github.com/acme/widgets.git",
    "main",
)
FILES = [
    ChangedFile("app.py", "100644", b"print('hi')\n"),
    ChangedFile("run.sh", "100755", b"\x00binary"),
    ChangedFile("old.py", None, None),
]


def result(files=FILES):
    return AgentResult("base123", [], list(files), " app.py | 1 +\n", "", "")


class FakeGitHub:
    """Records requests and answers them like the GitHub REST API."""

    def __init__(self, branch_exists=False):
        self.requests = []
        self.branch_exists = branch_exists
        self.blobs = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        path = request.url.path
        if path.endswith("/git/commits/base123"):
            return httpx.Response(200, json={"tree": {"sha": "basetree"}})
        if path.endswith("/git/blobs"):
            self.blobs += 1
            return httpx.Response(201, json={"sha": f"blob{self.blobs}"})
        if path.endswith("/git/trees"):
            return httpx.Response(201, json={"sha": "newtree"})
        if path.endswith("/git/commits"):
            return httpx.Response(201, json={"sha": "newcommit"})
        if path.endswith("/git/refs"):
            if self.branch_exists:
                return httpx.Response(422, json={"message": "Reference already exists"})
            return httpx.Response(201, json={})
        if path.endswith("/pulls"):
            return httpx.Response(201, json={"html_url": "https://github.com/acme/widgets/pull/7"})
        return httpx.Response(404, json={"message": "Not Found"})

    def body(self, method, suffix):
        return next(b for m, p, b in self.requests if m == method and p.endswith(suffix))


class PrBodyTests(unittest.TestCase):
    def test_links_jira_ticket_when_url_is_known(self):
        job = dataclasses.replace(JOB, issue_url="https://acme.atlassian.net/browse/PROJ-1")
        body = github_client.build_pr_body(job, result())
        self.assertIn("[PROJ-1](https://acme.atlassian.net/browse/PROJ-1)", body)
        self.assertNotIn("](", github_client.build_pr_body(JOB, result()))

    def test_reports_tests_and_flags_edited_existing_tests(self):
        agent = dataclasses.replace(
            result(),
            changes=[
                FileChange("M", "backend/test_routes.py"),
                FileChange("A", "backend/test_new.py"),
                FileChange("M", "backend/routes.py"),
            ],
            tests_passed=True,
            attempts=2,
        )

        body = github_client.build_pr_body(JOB, agent)

        self.assertIn("passed in an isolated sandbox after 2 attempts", body)
        self.assertIn("[!WARNING]", body)
        self.assertIn("`backend/test_routes.py`", body)
        self.assertNotIn("`backend/test_new.py`", body)


class ParseRepoTests(unittest.TestCase):
    def test_parses_github_urls_and_rejects_others(self):
        self.assertEqual(github_client.parse_repo("https://github.com/acme/widgets.git"), ("acme", "widgets"))
        self.assertEqual(github_client.parse_repo("https://github.com/acme/widgets"), ("acme", "widgets"))
        for url in ("https://evil.com/acme/widgets", "git@github.com:acme/widgets.git"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                github_client.parse_repo(url)


class OpenTicketPrTests(unittest.TestCase):
    def test_commits_changes_creates_branch_and_opens_pr(self):
        github = FakeGitHub()

        url = github_client.open_ticket_pr(JOB, result(), "tok", httpx.MockTransport(github))

        self.assertEqual(url, "https://github.com/acme/widgets/pull/7")
        blobs = [b for m, p, b in github.requests if p.endswith("/git/blobs")]
        self.assertEqual(
            [base64.b64decode(b["content"]) for b in blobs], [b"print('hi')\n", b"\x00binary"]
        )
        self.assertEqual(
            github.body("POST", "/git/trees"),
            {
                "base_tree": "basetree",
                "tree": [
                    {"path": "app.py", "mode": "100644", "type": "blob", "sha": "blob1"},
                    {"path": "run.sh", "mode": "100755", "type": "blob", "sha": "blob2"},
                    {"path": "old.py", "mode": "100644", "type": "blob", "sha": None},
                ],
            },
        )
        commit = github.body("POST", "/git/commits")
        self.assertEqual(commit["parents"], ["base123"])
        self.assertEqual(commit["tree"], "newtree")
        self.assertEqual(
            github.body("POST", "/git/refs"),
            {"ref": "refs/heads/jira/PROJ-1", "sha": "newcommit"},
        )
        pull = github.body("POST", "/pulls")
        self.assertEqual((pull["head"], pull["base"]), ("jira/PROJ-1", "main"))
        self.assertEqual(pull["title"], "PROJ-1: Add login")
        self.assertIn("> Line one\n> Line two", pull["body"])

    def test_existing_branch_is_not_overwritten_and_no_pr_is_opened(self):
        github = FakeGitHub(branch_exists=True)

        with self.assertRaises(github_client.BranchExistsError):
            github_client.open_ticket_pr(JOB, result(), "tok", httpx.MockTransport(github))

        self.assertFalse(any(p.endswith("/pulls") for _, p, _ in github.requests))
        self.assertFalse(any(m == "PATCH" for m, _, _ in github.requests))

    def test_no_changes_skips_github(self):
        github = FakeGitHub()

        self.assertIsNone(
            github_client.open_ticket_pr(JOB, result(files=[]), "tok", httpx.MockTransport(github))
        )
        self.assertEqual(github.requests, [])

    def test_api_errors_raise_without_leaking_the_token(self):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(401, json={"message": "Bad credentials"})
        )

        with self.assertRaisesRegex(github_client.GitHubError, "Bad credentials") as caught:
            github_client.open_ticket_pr(JOB, result(), "secret-token", transport)
        self.assertNotIn("secret-token", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
