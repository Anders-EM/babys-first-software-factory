import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import environments, github_client, routes
from backend.main import app


class JiraWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict(
            os.environ, {"JIRA_WEBHOOK_SECRET": "test-secret", "GITHUB_TOKEN": "gh-token"}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        provisioner = mock.patch.object(environments, "run_ticket")
        self.run_ticket = provisioner.start()
        self.addCleanup(provisioner.stop)
        pr_patcher = mock.patch.object(github_client, "open_ticket_pr")
        self.open_ticket_pr = pr_patcher.start()
        self.addCleanup(pr_patcher.stop)
        self.client = TestClient(app)

    def post(self, json=None, headers=None):
        return self.client.post("/webhooks/jira", json=json or {
            "issue": {
                "key": "PROJ-123",
                "fields": {"summary": "Add login", "description": "Details", "priority": "High"},
            },
            "extra": "ignored",
        }, headers=headers or {})

    def test_valid_secret_accepted(self) -> None:
        response = self.post(headers={"X-Webhook-Secret": "test-secret"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["issue_key"], "PROJ-123")
        job = environments.TicketJob(
            issue_key="PROJ-123",
            summary="Add login",
            description="Details",
            repo_url=routes.TARGET_REPO_URL,
            base_branch=routes.TARGET_BASE_BRANCH,
        )
        self.run_ticket.assert_called_once_with(job)
        self.open_ticket_pr.assert_called_once_with(job, self.run_ticket.return_value, "gh-token")

    def test_missing_github_token_skips_agent_run(self) -> None:
        del os.environ["GITHUB_TOKEN"]
        with self.assertLogs("backend.routes", "ERROR"):
            response = self.post(headers={"X-Webhook-Secret": "test-secret"})
        self.assertEqual(response.status_code, 202)
        self.run_ticket.assert_not_called()

    def test_agent_failure_is_logged_and_no_pr_is_opened(self) -> None:
        self.run_ticket.side_effect = environments.SetupError("boom")
        with self.assertLogs("backend.routes", "ERROR") as logs:
            response = self.post(headers={"X-Webhook-Secret": "test-secret"})
        self.assertEqual(response.status_code, 202)
        self.assertIn("boom", "\n".join(logs.output))
        self.open_ticket_pr.assert_not_called()

    def test_missing_or_wrong_secret_rejected(self) -> None:
        for headers in ({}, {"X-Webhook-Secret": "wrong"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post(headers=headers).status_code, 401)
        self.run_ticket.assert_not_called()

    def test_unset_secret_env_returns_500(self) -> None:
        del os.environ["JIRA_WEBHOOK_SECRET"]
        response = self.post(headers={"X-Webhook-Secret": "test-secret"})
        self.assertEqual(response.status_code, 500)

    def test_invalid_payload_rejected(self) -> None:
        response = self.post(
            json={"issue": {"fields": {}}}, headers={"X-Webhook-Secret": "test-secret"}
        )
        self.assertEqual(response.status_code, 422)
        self.run_ticket.assert_not_called()

    def test_invalid_ticket_content_is_rejected_without_provisioning(self) -> None:
        for key, summary in (("../PROJ-123", "Add login"), ("PROJ-123", " \t ")):
            with self.subTest(key=key, summary=summary):
                response = self.post(
                    json={"issue": {"key": key, "fields": {"summary": summary}}},
                    headers={"X-Webhook-Secret": "test-secret"},
                )
                self.assertEqual(response.status_code, 422)
        self.run_ticket.assert_not_called()

    def test_invalid_payload_without_secret_is_unauthorized(self) -> None:
        self.assertEqual(self.post(json={}, headers=None).status_code, 401)
        self.run_ticket.assert_not_called()


class HomePageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_home_returns_200_and_html(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("Software Factory", response.text)


if __name__ == "__main__":
    unittest.main()
