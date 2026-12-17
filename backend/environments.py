"""Create and tear down ephemeral Modal sandboxes for ticket work."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Optional, Union

import modal

APP_NAME = "software-factory"
WORKDIR = "/workspace"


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
    ticket_key: Optional[str] = None,
    config: Optional[EnvironmentConfig] = None,
    setup_commands: Sequence[Sequence[str]] = (),
) -> modal.Sandbox:
    """Start a CPU-only sandbox and run optional setup commands in it.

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
        tags={"ticket": ticket_key} if ticket_key else None,
    )

    try:
        # TODO: clone the target repo, create branch jira/<ticket_key>,
        # and run the coding agent with the ticket summary/description.
        for command in setup_commands:
            run_command(sandbox, command)
    except BaseException:
        terminate_environment(sandbox)
        raise

    return sandbox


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
