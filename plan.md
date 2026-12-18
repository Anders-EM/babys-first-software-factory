# Software Factory Plan

## Goal

Build a basic software factory that turns Jira tickets into pull requests automatically.

## Flow

1. **Jira trigger**: A ticket is moved to **In Progress**.
2. **Jira Automation**: An automation rule sends a POST web request to the webapp's webhook. The request includes the ticket details and a shared-secret header.
3. **Webhook (backend)**: The FastAPI backend verifies the secret, parses the ticket payload, and starts a job.
4. **Sandbox provisioning**: The backend picks an approved repository and base
   branch, then provisions a [Modal](https://modal.com) sandbox. Trusted setup
   code clones the repo and creates a local branch such as `jira/PROJ-123`.
5. **Agent work**: The agent receives the issue key, summary, and optional
   description as task data. It edits and tests the checked-out repo and hands
   the changes back without GitHub write credentials.
6. **PR creation**: The backend pushes the branch and opens a pull request
   linking the Jira ticket.

## Stack

- Python + FastAPI backend
- Modal for sandboxed execution
- GitHub API for branches and PRs
- Jira Automation for webhook triggering

## Milestones

- [x] Plan
- [x] Webhook endpoint with shared-secret authentication and initial Jira payload validation
- [x] Modal sandbox create/terminate scaffolding, including CPU/memory limits and timeout
- [x] Configure `JIRA_WEBHOOK_SECRET` for local FastAPI and Jira Automation
- [x] Verify a real Jira transition through a temporary HTTPS tunnel: minimal
  ticket payload accepted (`202`), and Modal sandbox provisioned
- [ ] Deploy the FastAPI webhook at a stable HTTPS URL and configure its secret
  in the deployment (deferred; use the local setup for development)
- [x] Define the job input passed to the agent: issue key, summary, description, repository, and base branch
- [x] Run a checkout-only smoke test in Modal: clone one configured repository
  from its base branch, create `jira/<ISSUE-KEY>` locally, and write the ticket
  data to a task file. Verify the branch and file, then tear down the sandbox.
- [ ] Map Jira projects to allowed target repositories and branches
- [ ] Add persistent job status and idempotency so Jira retries do not launch duplicate work
- [ ] Move sandbox provisioning to an asynchronous worker and return promptly from the webhook
- [ ] Configure Modal credentials/secrets for the deployed backend and sandbox
- [ ] Add repository access using least-privilege GitHub App credentials
- [ ] Select and configure the coding agent and its model-provider API key
- [ ] Run the agent on the checked-out branch, execute tests, and capture the result
- [ ] Push the completed branch and have the backend create a PR linked to the Jira ticket
- [ ] Report job progress, failures, and the PR link back to Jira
- [ ] Add safeguards for untrusted ticket content, sandbox network access, concurrency, runtime, and model spend

## Open questions

- Which coding agent and model provider should run the ticket work?
- Which Jira projects may target which repositories and base branches?
- Should failed jobs retry automatically, and what should the retry limit be?
- Where should job state be stored?
