import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import db
from backend.factory import github_client, jira_client, jobs, routes, sandbox
from backend.main import app

SECRET = "test-secret"
PR_URL = "https://github.com/o/r/pull/1"
PAYLOAD = {
    "issue": {
        "key": "PROJ-123",
        "fields": {"summary": "Add login", "description": "Details", "priority": "High"},
    },
    "extra": "ignored",
}


class JiraWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(
            os.environ,
            {
                "JIRA_WEBHOOK_SECRET": SECRET,
                "GITHUB_TOKEN": "gh-token",
                "JIRA_BASE_URL": "https://acme.atlassian.net",
                "JIRA_EMAIL": "bot@acme.test",
                "JIRA_API_TOKEN": "jira-token",
                db.DB_PATH_ENV_VAR: os.path.join(tmp.name, "jobs.db"),
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        provisioner = mock.patch.object(sandbox, "run_ticket")
        self.run_ticket = provisioner.start()
        self.run_ticket.return_value = mock.Mock(attempts=2)
        self.addCleanup(provisioner.stop)
        pr_patcher = mock.patch.object(github_client, "open_ticket_pr")
        self.open_ticket_pr = pr_patcher.start()
        self.open_ticket_pr.return_value = PR_URL
        self.addCleanup(pr_patcher.stop)
        jira_patcher = mock.patch.object(jira_client, "report_pr_opened", return_value=[])
        self.report_pr_opened = jira_patcher.start()
        self.addCleanup(jira_patcher.stop)
        self.client = TestClient(app)

    def post(self, json=PAYLOAD, headers=None):
        return self.client.post("/webhooks/jira", json=json, headers=headers or {})

    def test_valid_secret_accepted(self) -> None:
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["issue_key"], "PROJ-123")
        job = sandbox.TicketJob(
            issue_key="PROJ-123",
            summary="Add login",
            description="Details",
            repo_url=routes.TARGET_REPO_URL,
            base_branch=routes.TARGET_BASE_BRANCH,
            issue_url="https://acme.atlassian.net/browse/PROJ-123",
        )
        self.run_ticket.assert_called_once_with(job)
        self.open_ticket_pr.assert_called_once_with(job, self.run_ticket.return_value, "gh-token")
        args = self.report_pr_opened.call_args.args
        self.assertEqual(args[:4], ("PROJ-123", PR_URL, "PROJ-123: Add login", 2))
        self.assertEqual(args[4].review_status, "In Review")

    def test_jira_failure_keeps_job_succeeded_and_records_error(self) -> None:
        self.report_pr_opened.return_value = ["transition: no transition to 'In Review'"]
        self.post(headers={"X-Webhook-Secret": SECRET})
        job = jobs.latest("PROJ-123")
        self.assertEqual((job["status"], job["pr_url"]), (jobs.SUCCEEDED, PR_URL))
        self.assertIn("In Review", job["jira_error"])

    def test_jira_exception_keeps_job_succeeded(self) -> None:
        self.report_pr_opened.side_effect = RuntimeError("network down")
        with self.assertLogs("backend.factory.routes", "ERROR"):
            self.post(headers={"X-Webhook-Secret": SECRET})
        job = jobs.latest("PROJ-123")
        self.assertEqual(job["status"], jobs.SUCCEEDED)
        self.assertIn("network down", job["jira_error"])

    def test_unconfigured_jira_is_skipped_and_recorded(self) -> None:
        del os.environ["JIRA_API_TOKEN"]
        with self.assertLogs("backend.factory.routes", "WARNING"):
            self.post(headers={"X-Webhook-Secret": SECRET})
        self.report_pr_opened.assert_not_called()
        job = jobs.latest("PROJ-123")
        self.assertEqual(job["status"], jobs.SUCCEEDED)
        self.assertIn("not configured", job["jira_error"])

    def test_missing_github_token_skips_agent_run(self) -> None:
        del os.environ["GITHUB_TOKEN"]
        with self.assertLogs("backend.factory.routes", "ERROR"):
            response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 202)
        self.run_ticket.assert_not_called()

    def test_agent_failure_is_logged_and_no_pr_is_opened(self) -> None:
        self.run_ticket.side_effect = sandbox.SetupError("boom")
        with self.assertLogs("backend.factory.routes", "ERROR") as logs:
            response = self.post(headers={"X-Webhook-Secret": SECRET})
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
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 500)

    def test_invalid_payload_rejected(self) -> None:
        response = self.post(
            json={"issue": {"fields": {}}}, headers={"X-Webhook-Secret": SECRET}
        )
        self.assertEqual(response.status_code, 422)
        self.run_ticket.assert_not_called()

    def test_invalid_ticket_content_is_rejected_without_provisioning(self) -> None:
        for key, summary in (("../PROJ-123", "Add login"), ("PROJ-123", " \t ")):
            with self.subTest(key=key, summary=summary):
                response = self.post(
                    json={"issue": {"key": key, "fields": {"summary": summary}}},
                    headers={"X-Webhook-Secret": SECRET},
                )
                self.assertEqual(response.status_code, 422)
        self.run_ticket.assert_not_called()

    def test_invalid_payload_without_secret_is_unauthorized(self) -> None:
        self.assertEqual(self.post(json={}).status_code, 401)
        self.run_ticket.assert_not_called()

    def test_job_outcome_is_recorded(self) -> None:
        self.post(headers={"X-Webhook-Secret": SECRET})
        response = self.client.get("/jobs/PROJ-123", headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 200)
        job = response.json()
        self.assertEqual(
            (job["status"], job["attempts"], job["pr_url"]), (jobs.SUCCEEDED, 2, PR_URL)
        )

    def test_database_from_before_jira_reporting_gets_jira_error_column(self) -> None:
        with sqlite3.connect(os.environ[db.DB_PATH_ENV_VAR]) as conn:
            conn.execute(
                "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, issue_key TEXT NOT NULL,"
                " repo_url TEXT NOT NULL, base_branch TEXT NOT NULL, status TEXT NOT NULL,"
                " attempts INTEGER, pr_url TEXT, error TEXT, created_at TEXT NOT NULL,"
                " updated_at TEXT NOT NULL)"
            )
        self.post(headers={"X-Webhook-Secret": SECRET})
        job = jobs.latest("PROJ-123")
        self.assertEqual(job["status"], jobs.SUCCEEDED)
        self.assertIn("jira_error", job)

    def test_job_status_requires_secret(self) -> None:
        self.assertEqual(self.client.get("/jobs/PROJ-123").status_code, 401)

    def test_duplicate_while_running_does_not_start_another_job(self) -> None:
        jobs.claim("PROJ-123", routes.TARGET_REPO_URL, routes.TARGET_BASE_BRANCH)
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "duplicate")
        self.assertEqual(response.json()["job_status"], jobs.RUNNING)
        self.run_ticket.assert_not_called()

    def test_ticket_with_opened_pr_is_not_rerun(self) -> None:
        self.post(headers={"X-Webhook-Secret": SECRET})
        response = self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["pr_url"], PR_URL)
        self.run_ticket.assert_called_once()

    def test_failed_or_empty_job_can_be_rerun(self) -> None:
        self.run_ticket.side_effect = sandbox.SetupError("boom")
        with self.assertLogs("backend.factory.routes", "ERROR"):
            self.post(headers={"X-Webhook-Secret": SECRET})
        self.assertEqual(jobs.latest("PROJ-123")["status"], jobs.FAILED)
        self.assertIn("boom", jobs.latest("PROJ-123")["error"])

        self.run_ticket.side_effect = None
        self.open_ticket_pr.return_value = None
        self.assertEqual(self.post(headers={"X-Webhook-Secret": SECRET}).status_code, 202)
        self.assertEqual(jobs.latest("PROJ-123")["status"], jobs.NO_CHANGES)
        self.report_pr_opened.assert_not_called()
        self.assertEqual(self.post(headers={"X-Webhook-Secret": SECRET}).status_code, 202)
        self.assertEqual(self.run_ticket.call_count, 3)

    def test_job_cut_off_by_restart_can_be_rerun(self) -> None:
        jobs.claim("PROJ-123", routes.TARGET_REPO_URL, routes.TARGET_BASE_BRANCH)
        with self.assertLogs("backend.factory.jobs", "WARNING"):
            self.assertEqual(jobs.recover_interrupted(), 1)
        self.assertEqual(self.post(headers={"X-Webhook-Secret": SECRET}).status_code, 202)
        self.run_ticket.assert_called_once()


if __name__ == "__main__":
    unittest.main()
