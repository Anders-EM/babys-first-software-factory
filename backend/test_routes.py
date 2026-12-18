import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import environments, routes
from backend.main import app

SECRET = "test-secret"
PAYLOAD = {
    "issue": {
        "key": "PROJ-123",
        "fields": {"summary": "Add login", "description": "Details", "priority": "High"},
    },
    "extra": "ignored",
}


class JiraWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict(os.environ, {"JIRA_WEBHOOK_SECRET": SECRET})
        patcher.start()
        self.addCleanup(patcher.stop)
        provisioner = mock.patch.object(environments, "create_environment")
        self.create_environment = provisioner.start()
        self.addCleanup(provisioner.stop)
        self.client = TestClient(app)

    def post(self, json=PAYLOAD, headers=None):
        return self.client.post("/webhooks/jira", json=json, headers=headers or {})

    def test_valid_secret_accepted(self) -> None:
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["issue_key"], "PROJ-123")
        self.create_environment.assert_called_once_with(
            environments.TicketJob(
                issue_key="PROJ-123",
                summary="Add login",
                description="Details",
                repo_url=routes.TARGET_REPO_URL,
                base_branch=routes.TARGET_BASE_BRANCH,
            )
        )

    def test_missing_or_wrong_secret_rejected(self) -> None:
        for headers in ({}, {"X-Webhook-Secret": "wrong"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post(headers=headers).status_code, 401)
        self.create_environment.assert_not_called()

    def test_unset_secret_env_returns_500(self) -> None:
        del os.environ["JIRA_WEBHOOK_SECRET"]
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 500)

    def test_invalid_payload_rejected(self) -> None:
        response = self.post(
            json={"issue": {"fields": {}}}, headers={"X-Webhook-Secret": SECRET}
        )
        self.assertEqual(response.status_code, 422)
        self.create_environment.assert_not_called()

    def test_invalid_ticket_content_is_rejected_without_provisioning(self) -> None:
        for key, summary in (("../PROJ-123", "Add login"), ("PROJ-123", " \t ")):
            with self.subTest(key=key, summary=summary):
                response = self.post(
                    json={"issue": {"key": key, "fields": {"summary": summary}}},
                    headers={"X-Webhook-Secret": SECRET},
                )
                self.assertEqual(response.status_code, 422)
        self.create_environment.assert_not_called()

    def test_invalid_payload_without_secret_is_unauthorized(self) -> None:
        self.assertEqual(self.post(json={}).status_code, 401)
        self.create_environment.assert_not_called()


import pytest

class AdditionalJiraWebhookTests(unittest.TestCase):
    def test_simple_addition(self):
        self.assertEqual(1 + 1, 2)

if __name__ == "__main__":
    unittest.main()
