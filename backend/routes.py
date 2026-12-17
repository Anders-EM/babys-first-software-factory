import hmac
import os
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend import environments

router = APIRouter()

SECRET_ENV_VAR = "JIRA_WEBHOOK_SECRET"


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
    environments.create_environment(ticket_key=issue.key)


@router.post("/webhooks/jira", status_code=status.HTTP_202_ACCEPTED)
def handle_jira_webhook(
    issue: Annotated[JiraIssue, Depends(validate_jira_webhook)],
) -> dict[str, str]:
    create_environment(issue)
    return {"status": "accepted", "issue_key": issue.key}
