import hmac
import logging
import os
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import environments, github_client

logger = logging.getLogger(__name__)

router = APIRouter()

SECRET_ENV_VAR = "JIRA_WEBHOOK_SECRET"
TARGET_REPO_URL = os.environ.get(
    "TARGET_REPO_URL", "https://github.com/Anders-EM/babys-first-software-factory.git"
)
TARGET_BASE_BRANCH = os.environ.get("TARGET_BASE_BRANCH", "main")


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="UTF-8" />
        <title>Software Factory</title>
      </head>
      <body>
        <main>
          <h1>Software Factory</h1>
          <p>This server receives Jira webhooks and creates pull requests automatically.</p>
          <p><a href="/api/health">API Health</a></p>
          <p><a href="/docs">API Docs</a></p>
        </main>
      </body>
    </html>
    """
    return HTMLResponse(content=html_content, status_code=200)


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


def create_environment(issue: JiraIssue, background_tasks: BackgroundTasks) -> None:
    # Repo and base branch come from backend config, never from ticket text.
    job = environments.TicketJob(
        issue_key=issue.key,
        summary=issue.fields.summary,
        description=issue.fields.description,
        repo_url=TARGET_REPO_URL,
        base_branch=TARGET_BASE_BRANCH,
    )
    # The agent takes minutes, so run it after the response is sent to Jira.
    background_tasks.add_task(process_ticket, job)


def process_ticket(job: environments.TicketJob) -> None:
    """Run the agent for a ticket and open a PR. Runs after Jira gets its 202."""
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        logger.error("%s: GITHUB_TOKEN is not set; skipping the agent run", job.issue_key)
        return
    try:
        result = environments.run_ticket(job)
        github_client.open_ticket_pr(job, result, token)
    except Exception:
        logger.exception("%s: ticket processing failed", job.issue_key)


@router.post("/webhooks/jira", status_code=status.HTTP_202_ACCEPTED)
def handle_jira_webhook(
    issue: Annotated[JiraIssue, Depends(validate_jira_webhook)],
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    create_environment(issue, background_tasks)
    return {"status": "accepted", "issue_key": issue.key}
