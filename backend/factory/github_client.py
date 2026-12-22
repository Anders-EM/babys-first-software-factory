"""Turn an agent's validated changes into a branch and pull request on GitHub.

GitHub credentials stay in the backend; the sandbox never sees them.
"""

import base64
import logging
import re
from collections.abc import Sequence
from typing import Optional

import httpx

from backend.factory.sandbox import (
    TEST_COMMAND,
    AgentResult,
    ChangedFile,
    TicketJob,
    changed_existing_tests,
)

logger = logging.getLogger(__name__)

API_URL = "https://api.github.com"
_REPO_URL = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


class GitHubError(RuntimeError):
    """A GitHub API request failed."""


class BranchExistsError(GitHubError):
    """The ticket's branch already exists on GitHub."""


def parse_repo(repo_url: str) -> tuple[str, str]:
    """Return (owner, repo) from an https://github.com/owner/repo(.git) URL."""
    match = _REPO_URL.match(repo_url)
    if not match:
        raise ValueError(f"Not a GitHub repository URL: {repo_url!r}")
    return match.group(1), match.group(2)


def make_client(token: str, transport: Optional[httpx.BaseTransport] = None) -> httpx.Client:
    return httpx.Client(
        base_url=API_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
        transport=transport,
    )


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> dict:
    response = client.request(method, path, **kwargs)
    if response.is_error:
        try:
            message = response.json().get("message", response.text)
        except ValueError:
            message = response.text
        raise GitHubError(f"{method} {path} failed ({response.status_code}): {message}")
    return response.json()


def create_commit(
    client: httpx.Client,
    owner: str,
    repo: str,
    base_sha: str,
    files: Sequence[ChangedFile],
    message: str,
) -> str:
    """Create a commit on top of base_sha with the given file changes; return its SHA.

    The commit is not on any branch until create_branch points one at it.
    """
    repo_path = f"/repos/{owner}/{repo}"
    base_tree = _request(client, "GET", f"{repo_path}/git/commits/{base_sha}")["tree"]["sha"]

    entries = []
    for file in files:
        if file.content is None:
            # A null SHA removes the path from the new tree.
            entries.append({"path": file.path, "mode": "100644", "type": "blob", "sha": None})
            continue
        blob = _request(
            client,
            "POST",
            f"{repo_path}/git/blobs",
            json={"content": base64.b64encode(file.content).decode(), "encoding": "base64"},
        )
        entries.append({"path": file.path, "mode": file.mode, "type": "blob", "sha": blob["sha"]})

    tree = _request(
        client, "POST", f"{repo_path}/git/trees", json={"base_tree": base_tree, "tree": entries}
    )
    commit = _request(
        client,
        "POST",
        f"{repo_path}/git/commits",
        json={"message": message, "tree": tree["sha"], "parents": [base_sha]},
    )
    return commit["sha"]


def create_branch(client: httpx.Client, owner: str, repo: str, branch: str, sha: str) -> None:
    """Create a branch at sha. Never moves an existing branch."""
    response = client.post(
        f"/repos/{owner}/{repo}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha}
    )
    if response.status_code == 422 and "already exists" in response.text:
        raise BranchExistsError(f"Branch {branch!r} already exists")
    if response.is_error:
        raise GitHubError(
            f"Creating branch {branch!r} failed ({response.status_code}): {response.text}"
        )


def create_pull_request(
    client: httpx.Client,
    owner: str,
    repo: str,
    head: str,
    base: str,
    title: str,
    body: str,
) -> str:
    """Open a pull request from head into base; return its URL."""
    pull = _request(
        client,
        "POST",
        f"/repos/{owner}/{repo}/pulls",
        json={"title": title, "head": head, "base": base, "body": body},
    )
    return pull["html_url"]


def _one_line(text: str, limit: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 3] + "..."


def pr_title(job: TicketJob) -> str:
    return _one_line(f"{job.issue_key}: {job.summary}", 120)


def build_pr_body(job: TicketJob, result: AgentResult) -> str:
    description = job.description or "(no description)"
    quoted = "\n".join(f"> {line}" for line in description.splitlines()) or "> "
    tests = ""
    if result.tests_passed:
        tests = (
            f"### Tests\n\n`{' '.join(TEST_COMMAND)}` passed in an isolated sandbox "
            f"after {result.attempts} attempt{'s' if result.attempts != 1 else ''}.\n\n"
        )
    edited_tests = changed_existing_tests(result.changes)
    if edited_tests:
        listed = "\n".join(f"> - `{path}`" for path in edited_tests)
        tests += (
            "> [!WARNING]\n"
            "> The agent modified or deleted existing tests. Check that it didn't "
            "weaken them to make them pass:\n"
            f"{listed}\n\n"
        )
    ticket = f"[{job.issue_key}]({job.issue_url})" if job.issue_url else job.issue_key
    return (
        f"Automated change for Jira ticket **{ticket}**: "
        f"{_one_line(job.summary, 200)}\n\n"
        f"### Ticket description\n\n{quoted}\n\n"
        f"### Changes\n\n```\n{result.diff_stat.strip()}\n```\n\n"
        f"{tests}"
        "Generated by an AI agent in an ephemeral sandbox. Review carefully before merging."
    )


def open_ticket_pr(
    job: TicketJob,
    result: AgentResult,
    token: str,
    transport: Optional[httpx.BaseTransport] = None,
) -> Optional[str]:
    """Commit the agent's changes to jira/<KEY> and open a PR; return its URL.

    Returns None without touching GitHub when the agent changed nothing.
    """
    if not result.files:
        logger.info("%s: agent made no changes; skipping PR", job.issue_key)
        return None

    owner, repo = parse_repo(job.repo_url)
    title = pr_title(job)
    with make_client(token, transport) as client:
        sha = create_commit(client, owner, repo, result.base_sha, result.files, title)
        create_branch(client, owner, repo, job.branch, sha)
        url = create_pull_request(
            client, owner, repo, job.branch, job.base_branch, title, build_pr_body(job, result)
        )
    logger.info("%s: opened %s", job.issue_key, url)
    return url
