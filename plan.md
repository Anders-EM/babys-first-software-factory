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
- [ ] Capture a real Jira request body and confirm it includes the description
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
  (interim: an in-process FastAPI background task; jobs are lost if the server restarts)
- [ ] Configure Modal credentials/secrets for the deployed backend and sandbox
- [ ] Add repository access using least-privilege GitHub App credentials
- [x] Select and configure the coding agent and its model-provider API key
  (Aider 0.86.2 with OpenAI `gpt-4.1-mini`, key in the `openai-secret` Modal Secret)
- [x] Run the agent on the checked-out branch and capture the resulting diff
- [ ] Run the repo's tests after the agent and fail the job if they fail
- [x] Push the completed branch and have the backend create a PR linked to the Jira ticket
  (backend commits via the GitHub API, creates `jira/<KEY>`, and opens the PR;
  verified end to end: Jira task KAN-5 opened PR #4)
- [ ] Report job progress, failures, and the PR link back to Jira
- [ ] Add safeguards for untrusted ticket content, sandbox network access, concurrency, runtime, and model spend

## Known issues

- The first live runs (Task KAN-5 and a Story) sent only the issue key and
  summary, because the Jira Automation body omitted `description`. The agent got
  no real instructions: PR #4 contains an unrelated test. Add `description` to
  the automation body (see README) and re-test before concluding that Stories
  and Tasks behave differently.
- An empty Jira description may render as invalid JSON in the automation body;
  untested.
- KAN-6 (with description) made no change because the model asked for
  confirmation, which ends Aider's single turn. Fixed by telling it in the
  prompt to never ask and make the edits directly.
- The agent has no clock, so timestamps it writes are made up. Pass the current
  time in the prompt if tickets need real ones.
- KAN-7 (PR #5) received the description as Jira wiki markup: code-formatted
  text arrived as `{{proof.md}}`, and the model wrote runtime code into the
  webhook handler instead of creating the file. Use
  `{{issue.description.text.asJsonString}}` in the automation body to send plain
  text (verified: the next ticket's PR followed the work item).

## Open questions

- Should the agent stay on OpenAI, or move to another provider or a model hosted on Modal?
- Which Jira projects may target which repositories and base branches?
- Should failed jobs retry automatically, and what should the retry limit be?
- Where should job state be stored?
