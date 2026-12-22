import json
import unittest
from unittest import mock

import httpx

from backend.factory import jira_client

CONFIG = jira_client.JiraConfig("https://acme.atlassian.net", "bot@acme.test", "token")
PR_URL = "https://github.com/acme/widgets/pull/7"


class FakeJira:
    """Records requests and answers them like the Jira REST API."""

    def __init__(self, transitions=None, fail=()):
        self.requests = []
        self.transitions = transitions if transitions is not None else [
            {"id": "21", "to": {"name": "In Progress"}},
            {"id": "31", "to": {"name": "In Review"}},
        ]
        self.fail = fail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        path = request.url.path
        for suffix in self.fail:
            if path.endswith(suffix) and request.method == "POST":
                return httpx.Response(403, json={"errorMessages": ["Forbidden"]})
        if path.endswith("/remotelink"):
            return httpx.Response(201, json={"id": 1})
        if path.endswith("/comment"):
            return httpx.Response(201, json={"id": "100"})
        if path.endswith("/transitions"):
            if request.method == "GET":
                return httpx.Response(200, json={"transitions": self.transitions})
            return httpx.Response(204)
        return httpx.Response(404)

    def body(self, method, suffix):
        return next(b for m, p, b in self.requests if m == method and p.endswith(suffix))


def report(fake, attempts=2):
    return jira_client.report_pr_opened(
        "PROJ-1", PR_URL, "PROJ-1: Add login", attempts, CONFIG, httpx.MockTransport(fake)
    )


class ReportPrOpenedTests(unittest.TestCase):
    def test_links_comments_and_moves_to_review(self):
        fake = FakeJira()

        self.assertEqual(report(fake), [])

        link = fake.body("POST", "/rest/api/3/issue/PROJ-1/remotelink")
        self.assertEqual(link["globalId"], PR_URL)
        self.assertEqual(link["object"]["url"], PR_URL)
        self.assertEqual(link["object"]["title"], "PROJ-1: Add login")
        comment = json.dumps(fake.body("POST", "/rest/api/3/issue/PROJ-1/comment"))
        self.assertIn(PR_URL, comment)
        self.assertIn("2 attempts", comment)
        self.assertEqual(
            fake.body("POST", "/rest/api/3/issue/PROJ-1/transitions"),
            {"transition": {"id": "31"}},
        )

    def test_status_name_matches_case_insensitively(self):
        fake = FakeJira(transitions=[{"id": "5", "to": {"name": "IN REVIEW"}}])
        self.assertEqual(report(fake), [])
        self.assertEqual(fake.body("POST", "/transitions"), {"transition": {"id": "5"}})

    def test_missing_transition_is_reported_without_transitioning(self):
        fake = FakeJira(transitions=[{"id": "41", "to": {"name": "Done"}}])

        with self.assertLogs("backend.factory.jira_client", "WARNING"):
            errors = report(fake)

        self.assertEqual(len(errors), 1)
        self.assertIn("In Review", errors[0])
        posted = [(m, p) for m, p, _ in fake.requests if m == "POST"]
        self.assertNotIn(("POST", "/rest/api/3/issue/PROJ-1/transitions"), posted)

    def test_failed_step_does_not_stop_later_steps(self):
        fake = FakeJira(fail=("/remotelink",))

        with self.assertLogs("backend.factory.jira_client", "WARNING"):
            errors = report(fake)

        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("link:"))
        self.assertIn("403", errors[0])
        self.assertEqual(fake.body("POST", "/transitions"), {"transition": {"id": "31"}})


class ConfigTests(unittest.TestCase):
    def test_requires_url_email_and_token(self):
        env = {
            "JIRA_BASE_URL": "https://acme.atlassian.net/",
            "JIRA_EMAIL": "e",
            "JIRA_API_TOKEN": "t",
        }
        with mock.patch.dict("os.environ", env, clear=True):
            config = jira_client.JiraConfig.from_env()
        self.assertEqual(config.base_url, "https://acme.atlassian.net")
        self.assertEqual(config.review_status, "In Review")
        with mock.patch.dict("os.environ", {**env, "JIRA_API_TOKEN": ""}, clear=True):
            self.assertIsNone(jira_client.JiraConfig.from_env())


if __name__ == "__main__":
    unittest.main()
