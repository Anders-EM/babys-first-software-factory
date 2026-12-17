import hmac
import os
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict

router = APIRouter()

SECRET_ENV_VAR = "JIRA_WEBHOOK_SECRET"


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


class JiraIssueFields(BaseModel):
    model_config = ConfigDict(extra="allow")

    summary: str
    description: Optional[str] = None


class JiraIssue(BaseModel):
    model_config = ConfigDict(extra="allow")

    key: str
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


@router.post(
    "/webhooks/jira",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_secret)],
)
def receive_jira_webhook(payload: JiraWebhookPayload) -> dict:
    issue = payload.issue
    # TODO: trigger Modal sandbox provisioning for this issue (clone repo,
    # create branch jira/<issue key>, run coding agent with summary/description).

    return {"status": "accepted", "issue_key": issue.key}
