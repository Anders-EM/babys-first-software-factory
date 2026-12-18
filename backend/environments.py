"""Create and tear down ephemeral Modal sandboxes for ticket work."""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Optional, Union

import modal

APP_NAME = "software-factory"
WORKDIR = "/workspace"
REPO_DIR = f"{WORKDIR}/repo"
# Kept outside the checkout so it never shows up in the agent's diff.
TASK_FILE = f"{WORKDIR}/task.json"


@dataclass(frozen=True)
class TicketJob:
    """Everything the sandbox needs to work on one ticket."""

    issue_key: str
    summary: str
    description: Optional[str]
    repo_url: str
    base_branch: str

    @property
    def branch(self) -> str:
        return f"jira/{self.issue_key}"


@dataclass(frozen=True)
class EnvironmentConfig:
    """Resources for one sandbox. CPU is cores, memory is MiB, timeout is seconds."""

    cpu: tuple[float, float] = (0.25, 1.0)  # (request, limit)
    memory: tuple[int, int] = (256, 1024)  # (request, limit)
    timeout: int = 600
    python_version: str = "3.12"
    apt_packages: tuple[str, ...] = ("git",)
    env: dict[str, str] = field(default_factory=dict)


class SetupError(RuntimeError):
    """A setup command failed inside the sandbox."""


def build_image(config: EnvironmentConfig) -> modal.Image:
    image = modal.Image.debian_slim(python_version=config.python_version)
    if config.apt_packages:
        image = image.apt_install(*config.apt_packages)
    # TODO: install the coding agent (e.g. pip_install("aider-chat")).
    return image


def create_environment(
    job: Optional[TicketJob] = None,
    config: Optional[EnvironmentConfig] = None,
    setup_commands: Sequence[Sequence[str]] = (),
) -> modal.Sandbox:
    """Start a CPU-only sandbox, check out the job's branch, and run setup commands.

    With a job, the repo is cloned to REPO_DIR at its base branch, a local
    jira/<ISSUE-KEY> branch is created, and the ticket is written to TASK_FILE.

    Each setup command is an argv list, e.g. ["git", "clone", url, "."].
    If any command fails, the sandbox is terminated and SetupError is raised.
    """
    config = config or EnvironmentConfig()
    app = modal.App.lookup(APP_NAME, create_if_missing=True)
    sandbox = modal.Sandbox.create(
        app=app,
        image=build_image(config),
        cpu=config.cpu,
        memory=config.memory,
        timeout=config.timeout,
        workdir=WORKDIR,
        env=config.env or None,
        tags={"ticket": job.issue_key} if job else None,
    )

    try:
        if job:
            checkout_branch(sandbox, job)
            write_file(sandbox, TASK_FILE, json.dumps(asdict(job), indent=2))
        # TODO: run the coding agent in REPO_DIR using TASK_FILE.
        for command in setup_commands:
            run_command(sandbox, command)
    except BaseException:
        terminate_environment(sandbox)
        raise

    return sandbox


def checkout_branch(sandbox: modal.Sandbox, job: TicketJob) -> None:
    """Clone the base branch and create the ticket's working branch locally."""
    run_command(
        sandbox,
        ["git", "clone", "--depth", "1", "--branch", job.base_branch, job.repo_url, REPO_DIR],
    )
    run_command(sandbox, ["git", "-C", REPO_DIR, "checkout", "-b", job.branch])


def write_file(sandbox: modal.Sandbox, path: str, content: str) -> None:
    """Write content via stdin so untrusted text never becomes a command argument."""
    process = sandbox.exec("tee", path)
    process.stdin.write(content.encode())
    process.stdin.write_eof()
    process.stdin.drain()
    process.stdout.read()
    returncode = process.wait()
    if returncode != 0:
        raise SetupError(f"writing {path} exited {returncode}: {process.stderr.read()}")


def run_command(sandbox: modal.Sandbox, command: Sequence[str]) -> str:
    """Run one command in the sandbox and return stdout; raise on non-zero exit."""
    process = sandbox.exec(*command)
    stdout = process.stdout.read()
    returncode = process.wait()
    if returncode != 0:
        raise SetupError(
            f"{' '.join(command)!r} exited {returncode}: {process.stderr.read()}"
        )
    return stdout


def terminate_environment(sandbox: Union[modal.Sandbox, str]) -> None:
    """Terminate a sandbox, given the object or its ID. Safe to call twice."""
    if isinstance(sandbox, str):
        sandbox = modal.Sandbox.from_id(sandbox)
    sandbox.terminate()
