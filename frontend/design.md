# Software Factory Design

This document describes the design and data flows within the Software Factory server.

## Overview

The Software Factory backend is a FastAPI application that receives Jira webhooks and automates the creation of pull requests based on ticket details.

## Data Flow

1. **Jira Ticket**: When a Jira ticket is moved to "In Progress", a webhook is sent to the backend.

2. **Webhook Handling**: The backend verifies the webhook secret, validates the ticket payload, and starts a background job to process the ticket.

3. **Sandbox Provisioning**: Using Modal, the backend provisions an ephemeral sandbox environment where the repository is cloned, and a branch for the ticket is created.

4. **Agent Execution**: An AI agent (Aider) runs inside the sandbox, reads the ticket instructions, and makes code changes accordingly.

5. **Testing**: The changes are tested in a separate sandbox without network access. If tests fail, the agent is given the test output to fix the issues, up to three attempts.

6. **Pull Request Creation**: Once tests pass and changes are validated, the backend commits the changes, creates a branch on GitHub, and opens a pull request linked to the Jira ticket.

## Components

- **FastAPI Backend**: Handles webhook requests, job orchestration, and GitHub interactions.

- **Modal Sandboxes**: Provide isolated environments for running the agent and tests.

- **GitHub Client**: Uses GitHub API to create commits, branches, and pull requests.

- **Agent (Aider)**: AI-powered assistant that implements ticket requirements.

## Security

- Webhook requests require a shared secret header.

- GitHub credentials are stored only in the backend and never exposed to sandboxes.

- Sandboxes have restricted resources and network access as appropriate.

## Configuration

- Environment variables configure secrets, target repository URL, and base branch.

- Modal secrets store API keys for AI models.

## Testing

- Unit tests cover webhook handling, environment provisioning, agent execution, and GitHub interactions.

- Tests run in isolated sandboxes to ensure reproducibility.

## Summary

This design enables automated, secure, and isolated processing of Jira tickets into pull requests, leveraging AI assistance and sandboxed environments.
