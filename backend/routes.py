import hmac
import os
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import environments

router = APIRouter()

SECRET_ENV_VAR = "JIRA_WEBHOOK_SECRET"
TARGET_REPO_URL = os.environ.get(
    "TARGET_REPO_URL", "https://github.com/Anders-EM/babys-first-software-factory.git"
)
TARGET_BASE_BRANCH = os.environ.get("TARGET_BASE_BRANCH", "main")


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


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


def create_environment(issue: JiraIssue) -> None:
    # Repo and base branch come from backend config, never from ticket text.
    job = environments.TicketJob(
        issue_key=issue.key,
        summary=issue.fields.summary,
        description=issue.fields.description,
        repo_url=TARGET_REPO_URL,
        base_branch=TARGET_BASE_BRANCH,
    )
    environments.create_environment(job)


@router.post("/webhooks/jira", status_code=status.HTTP_202_ACCEPTED)
def handle_jira_webhook(
    issue: Annotated[JiraIssue, Depends(validate_jira_webhook)],
) -> dict[str, str]:
    create_environment(issue)

    # Implement KAN-7: create proof.md with timestamp and note
    import datetime
    proof_content = f"# Proof of change\n\nModal made the change at {datetime.datetime.utcnow().isoformat()}Z\n"
    with open("proof.md", "w", encoding="utf-8") as f:
        f.write(proof_content)

    return {"status": "accepted", "issue_key": issue.key}
