# Software Factory Plan

## Goal

Build a basic software factory that turns Jira tickets into pull requests automatically.

## Flow

1. **Jira trigger**: A ticket is moved to **In Progress**.
2. **Jira Automation**: An automation rule sends a POST web request to the webapp's webhook. The request includes the ticket details and a shared-secret header.
3. **Webhook (backend)**: The FastAPI backend verifies the secret, parses the ticket payload, and starts a job.
4. **Sandbox provisioning**: The backend picks an approved repository and base
   branch, then provisions a [Modal](https://modal.com) agent sandbox. Trusted
   setup code clones the repo and creates a local branch such as `jira/PROJ-123`.
5. **Agent work**: Aider sends the ticket and repository context to the model API,
   applies the returned edits locally, and hands the changes back to the backend
   without GitHub write credentials.
6. **Test gate**: The backend applies the changes to the same base commit in a
   separate sandbox with no network or secrets. If tests fail, it sends the
   failure output back to Aider for up to three fixes, retesting each revision.
7. **PR creation**: If there are changes and they pass tests, the backend commits
   them, creates the branch, and opens a pull request linked to the Jira ticket.

## Stack

- Python + FastAPI backend
- Modal for sandboxed execution
- GitHub API for branches and PRs
- Jira Automation for webhook triggering
- React + Vite frontend, with Python Socket.IO for the realtime lobby

## Lobby home page

The server's home page is a live chat lobby (see the README's Lobby section).
FastAPI stays the only server: python-socketio wraps it, and Node.js is only
used to build the frontend.

- [x] Add React to the Vite frontend, serve the build from FastAPI at `/`, and
  proxy `/socket.io` (including WebSockets) through Vite in development
- [x] One shared room with random per-connection names
- [x] Chat over Socket.IO with acknowledgements (no POST endpoint), saved in a
  SQLite `chat_messages` table; the latest 100 messages load on join
- [x] Validation (1–500 characters) and a rate limit (5 messages per 5 seconds)
- [x] Delete messages older than 7 days at startup and every hour
- [x] Reorganize the code. Backend: grouped by feature into `factory/` and
  `lobby/`, a shared `db.py`, `scripts/` for standalone scripts, and tests in
  `backend/tests/` mirroring those folders. Frontend: `pages/`, `components/`,
  `hooks/`, `lib/`, and `styles/`
- [ ] Cursor presence (deferred): share each user's pointer position in the lobby
  as throttled, volatile Socket.IO events with normalized 0–1 coordinates. The
  server validates and rate-limits them, relays them to other users, and never
  stores them. Remote cursors hide on pointer exit, disconnect, or inactivity.
- [ ] Decide whether the open, unauthenticated lobby is acceptable before
  exposing the server publicly (anyone with the URL can read and post)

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
- [x] Add persistent job status and idempotency so Jira retries do not launch duplicate work
  (SQLite `jobs` table; one running or PR-opened job per issue, repo, and base
  branch; failed, empty, and interrupted jobs can rerun. Single instance only)
- [ ] Move sandbox provisioning to an asynchronous worker and return promptly from the webhook
  (interim: an in-process FastAPI background task; jobs are lost if the server
  restarts and are marked `interrupted` on the next startup)
- [ ] Configure Modal credentials/secrets for the deployed backend and sandbox
- [ ] Add repository access using least-privilege GitHub App credentials
- [x] Select and configure the coding agent and its model-provider API key
  (Aider 0.86.2 with OpenAI `gpt-4.1-mini`, key in the `openai-secret` Modal Secret)
- [x] Run the agent on the checked-out branch and capture the resulting diff
- [x] Give Aider eligible file contents for small repositories, with a repo-map
  fallback for larger ones (verified live: SMOKE-14 passed after a fix)
- [x] Run the repo's tests after the agent and fail the job if they fail
  (separate sandbox with no secrets or network; failures go back to Aider for
  up to 3 fixes; verified live: SMOKE-13 failed, then passed on attempt 2)
- [x] Include the test result and attempt count in the PR and flag changes to
  existing tests
- [x] Push the completed branch and have the backend create a PR linked to the Jira ticket
  (backend commits via the GitHub API, creates `jira/<KEY>`, and opens the PR;
  verified end to end: Jira task KAN-5 opened PR #4)
- [ ] Verify the full test-and-fix loop from a real Jira transition through PR creation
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
- When a ticket doesn't name the file to edit, Aider often applied nothing
  (SMOKE-10 to SMOKE-12): the model proposed an edit to a file that wasn't open
  in Aider, and didn't resend it after Aider opened the file. Fixed for small
  repos by opening every tracked text file up front (SMOKE-14 passed). Repos over
  250 KB of text still fall back to Aider's repo map and can hit this again.
- The test image installs dependencies from the base commit, so a ticket that
  adds a dependency fails its tests in the offline test sandbox.

## Open questions

- Should the agent stay on OpenAI, or move to another provider or a model hosted on Modal?
- Which Jira projects may target which repositories and base branches?
- Should failed jobs retry automatically, and what should the retry limit be?
- Where should job state be stored? SQLite for now; move to Postgres if the
  backend needs more than one instance or the host has no persistent disk.
