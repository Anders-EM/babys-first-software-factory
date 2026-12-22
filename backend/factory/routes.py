import hmac
import logging
import os
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.factory import github_client, jira_client, jobs, sandbox

logger = logging.getLogger(__name__)

router = APIRouter()

SECRET_ENV_VAR = "JIRA_WEBHOOK_SECRET"
TARGET_REPO_URL = os.environ.get(
    "TARGET_REPO_URL", "https://github.com/Anders-EM/babys-first-software-factory.git"
)
TARGET_BASE_BRANCH = os.environ.get("TARGET_BASE_BRANCH", "main")


class JiraIssueFields(BaseModel):
    model_config = ConfigDict(extra="allow")

    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    description: Optional[str] = None


class JiraIssue(BaseModel):
    model_config = ConfigDict(extra="allow")

    key: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*-[1-9][0-9]*$")]
    fields: JiraIssueFields


class JiraWebhookPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    issue: JiraIssue


def verify_secret(
    x_webhook_secret: Optional[str] = Header(default=None),
) -> None:
    expected = os.environ.get(SECRET_ENV_VAR)
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook secret is not configured",
        )
    if x_webhook_secret is None or not hmac.compare_digest(
        x_webhook_secret.encode(), expected.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook secret",
        )


def validate_jira_webhook(
    payload: JiraWebhookPayload,
    _verified_secret: Annotated[None, Depends(verify_secret)],
) -> JiraIssue:
    return payload.issue


def build_job(issue: JiraIssue) -> sandbox.TicketJob:
    # Repo and base branch come from backend config, never from ticket text.
    jira = jira_client.JiraConfig.from_env()
    return sandbox.TicketJob(
        issue_key=issue.key,
        summary=issue.fields.summary,
        description=issue.fields.description,
        repo_url=TARGET_REPO_URL,
        base_branch=TARGET_BASE_BRANCH,
        issue_url=jira_client.issue_url(jira.base_url, issue.key) if jira else None,
    )


def report_to_jira(job: sandbox.TicketJob, pr_url: str, attempts: Optional[int]) -> Optional[str]:
    """Link the PR in Jira and move the ticket to review; return an error summary, if any.

    Never raises: the PR is already open, so a Jira problem doesn't fail the job.
    """
    config = jira_client.JiraConfig.from_env()
    if config is None:
        logger.warning("%s: Jira credentials are not set; not updating the ticket", job.issue_key)
        return "Jira is not configured (JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN)"
    try:
        errors = jira_client.report_pr_opened(
            job.issue_key, pr_url, github_client.pr_title(job), attempts, config
        )
    except Exception as exc:
        logger.exception("%s: reporting the PR to Jira failed", job.issue_key)
        errors = [f"{type(exc).__name__}: {exc}"]
    return "; ".join(errors)[:2000] or None


def process_ticket(job: sandbox.TicketJob, job_id: int) -> None:
    """Run the agent for a ticket, open a PR, and record the outcome.

    Runs after Jira gets its 202.
    """
    outcome: dict = {"status": jobs.FAILED, "error": "Job ended unexpectedly"}
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            logger.error("%s: GITHUB_TOKEN is not set; skipping the agent run", job.issue_key)
            outcome["error"] = "GITHUB_TOKEN is not set"
            return
        result = sandbox.run_ticket(job)
        url = github_client.open_ticket_pr(job, result, token)
        outcome = {
            "status": jobs.SUCCEEDED if url else jobs.NO_CHANGES,
            "attempts": result.attempts,
            "pr_url": url,
        }
        if url:
            outcome["jira_error"] = report_to_jira(job, url, result.attempts)
    except Exception as exc:
        logger.exception("%s: ticket processing failed", job.issue_key)
        outcome["error"] = f"{type(exc).__name__}: {exc}"[:2000]
    finally:
        jobs.finish(job_id, **outcome)


@router.post("/webhooks/jira", status_code=status.HTTP_202_ACCEPTED)
def handle_jira_webhook(
    issue: Annotated[JiraIssue, Depends(validate_jira_webhook)],
    background_tasks: BackgroundTasks,
    response: Response,
) -> dict:
    job = build_job(issue)
    job_id = jobs.claim(job.issue_key, job.repo_url, job.base_branch)
    if job_id is None:
        # 200, not an error, so Jira Automation doesn't retry.
        existing = jobs.latest(job.issue_key) or {}
        logger.info("%s: duplicate request; job is %s", job.issue_key, existing.get("status"))
        response.status_code = status.HTTP_200_OK
        return {
            "status": "duplicate",
            "issue_key": issue.key,
            "job_status": existing.get("status"),
            "pr_url": existing.get("pr_url"),
        }
    # The agent takes minutes, so run it after the response is sent to Jira.
    background_tasks.add_task(process_ticket, job, job_id)
    return {"status": "accepted", "issue_key": issue.key, "job_id": job_id}


@router.get("/jobs/{issue_key}", dependencies=[Depends(verify_secret)])
def get_job(issue_key: str) -> dict:
    job = jobs.latest(issue_key)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job for this issue")
    return job
