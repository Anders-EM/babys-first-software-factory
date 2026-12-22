"""Report an opened pull request back to its Jira ticket.

Attaches the PR as a remote link, comments with the link, and moves the ticket
to the review status. Jira credentials stay in the backend.
"""

import logging
import os
from dataclasses import dataclass
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_REVIEW_STATUS = "In Review"
GITHUB_ICON_URL = "https://github.com/favicon.ico"


class JiraError(RuntimeError):
    """A Jira API request failed."""


@dataclass(frozen=True)
class JiraConfig:
    base_url: str  # e.g. https://your-site.atlassian.net
    email: str
    api_token: str
    review_status: str = DEFAULT_REVIEW_STATUS

    @classmethod
    def from_env(cls) -> Optional["JiraConfig"]:
        """Return the config, or None unless the URL, email, and token are all set."""
        base_url = os.environ.get("JIRA_BASE_URL", "").strip().rstrip("/")
        email = os.environ.get("JIRA_EMAIL", "").strip()
        api_token = os.environ.get("JIRA_API_TOKEN", "").strip()
        if not (base_url and email and api_token):
            return None
        review_status = os.environ.get("JIRA_REVIEW_STATUS", "").strip()
        return cls(base_url, email, api_token, review_status or DEFAULT_REVIEW_STATUS)


def issue_url(base_url: str, issue_key: str) -> str:
    return f"{base_url.rstrip('/')}/browse/{issue_key}"


def make_client(
    config: JiraConfig, transport: Optional[httpx.BaseTransport] = None
) -> httpx.Client:
    return httpx.Client(
        base_url=config.base_url,
        auth=(config.email, config.api_token),
        headers={"Accept": "application/json"},
        timeout=30,
        transport=transport,
    )


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> Optional[dict]:
    response = client.request(method, path, **kwargs)
    if response.is_error:
        raise JiraError(f"{method} {path} failed ({response.status_code}): {response.text[:500]}")
    # Transitions return 204 with no body.
    return response.json() if response.content else None


def add_remote_link(client: httpx.Client, issue_key: str, url: str, title: str) -> None:
    """Link url to the issue. The URL is the global ID, so repeating this updates the link."""
    _request(
        client,
        "POST",
        f"/rest/api/3/issue/{issue_key}/remotelink",
        json={
            "globalId": url,
            "application": {"type": "com.github", "name": "GitHub"},
            "relationship": "Pull request",
            "object": {
                "url": url,
                "title": title,
                "icon": {"url16x16": GITHUB_ICON_URL, "title": "GitHub"},
            },
        },
    )


def build_comment(pr_url: str, attempts: Optional[int]) -> dict:
    """Return an Atlassian Document Format comment that links the PR."""
    content = [
        {"type": "text", "text": "Pull request opened: "},
        {"type": "text", "text": pr_url, "marks": [{"type": "link", "attrs": {"href": pr_url}}]},
    ]
    if attempts:
        plural = "s" if attempts != 1 else ""
        content.append(
            {"type": "text", "text": f". Tests passed after {attempts} attempt{plural}."}
        )
    return {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": content}]}


def add_comment(client: httpx.Client, issue_key: str, body: dict) -> None:
    _request(client, "POST", f"/rest/api/3/issue/{issue_key}/comment", json={"body": body})


def find_transition(client: httpx.Client, issue_key: str, status_name: str) -> Optional[str]:
    """Return the ID of a transition available now that leads to status_name."""
    data = _request(client, "GET", f"/rest/api/3/issue/{issue_key}/transitions") or {}
    wanted = status_name.casefold()
    for transition in data.get("transitions", []):
        if (transition.get("to") or {}).get("name", "").casefold() == wanted:
            return transition["id"]
    return None


def transition_issue(client: httpx.Client, issue_key: str, transition_id: str) -> None:
    _request(
        client,
        "POST",
        f"/rest/api/3/issue/{issue_key}/transitions",
        json={"transition": {"id": transition_id}},
    )


def report_pr_opened(
    issue_key: str,
    pr_url: str,
    title: str,
    attempts: Optional[int],
    config: JiraConfig,
    transport: Optional[httpx.BaseTransport] = None,
) -> list[str]:
    """Link the PR, comment, and move the issue to review; return any errors.

    Each step runs even if an earlier one fails.
    """
    errors: list[str] = []
    with make_client(config, transport) as client:
        steps = (
            ("link", lambda: add_remote_link(client, issue_key, pr_url, title)),
            ("comment", lambda: add_comment(client, issue_key, build_comment(pr_url, attempts))),
            ("transition", lambda: _move_to_review(client, issue_key, config.review_status)),
        )
        for name, step in steps:
            try:
                step()
            except (JiraError, httpx.HTTPError) as exc:
                logger.warning("%s: Jira %s failed: %s", issue_key, name, exc)
                errors.append(f"{name}: {exc}")
    if not errors:
        logger.info("%s: linked %s in Jira and moved to %s", issue_key, pr_url, config.review_status)
    return errors


def _move_to_review(client: httpx.Client, issue_key: str, status_name: str) -> None:
    transition_id = find_transition(client, issue_key, status_name)
    if transition_id is None:
        raise JiraError(f"No transition to {status_name!r} is available for {issue_key}")
    transition_issue(client, issue_key, transition_id)
