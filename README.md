# software-factory

Repo to practice building a software factory with ephemeral agents. It contains
a TypeScript frontend and a Python (FastAPI) backend that receives Jira webhooks.
See [plan.md](plan.md) for the overall design.

## System flow

```mermaid
flowchart LR
    Jira[Jira ticket] -->|Webhook| Backend
    Backend --> Agent[Agent sandbox]
    Agent <-->|Model requests| Model[OpenAI API]
    Agent --> Tests[Isolated test sandbox]
    Tests -->|Failures: fix and retry| Agent
    Tests -->|Pass| Backend
    Backend -->|Create| PR[GitHub pull request]
```

## Run locally

Start the backend from the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload
```

The backend loads local secrets from `.env/.env.example` (gitignored) at startup.
Variables already set in your shell take precedence. It needs:

```sh
JIRA_WEBHOOK_SECRET=<shared secret also set in the Jira Automation rule>
GITHUB_TOKEN=<fine-grained token: Contents and Pull requests read/write on the target repo>
```

In another terminal, start the frontend:

```sh
npm --prefix frontend install
npm --prefix frontend run dev
```

Open the URL printed by Vite. The frontend calls the backend's `/api/health`
endpoint through the development proxy.

## Jira webhook

The Jira webhook endpoint is `POST /webhooks/jira`. Requests must include an
`X-Webhook-Secret` header matching `JIRA_WEBHOOK_SECRET`. Missing or wrong secrets
return 401, and an unset env var returns 500. The payload must include an issue
key such as `PROJ-123` and a non-blank summary. The description is optional and,
if supplied, must be a string or `null`. Invalid ticket data returns 422.

The backend needs [Modal credentials](https://modal.com/docs/guide/developing-with-modal).
After validation, the webhook returns 202 right away and runs the job in a
background task in the same server process. The job starts a CPU-only sandbox
tagged with the issue key, clones `TARGET_REPO_URL` (default: this repo) at
`TARGET_BASE_BRANCH` (default: `main`) into `/workspace/repo`, creates a local
`jira/<ISSUE-KEY>` branch, and writes the ticket to `/workspace/task.json`. It then
runs [Aider](https://aider.chat) with the ticket as its instructions and checks and
reads the changed files. Every tracked text file is opened in Aider so the model
sees the whole repo, skipping lockfiles, binaries, and files over 100 KB. If that
totals more than 250 KB, Aider gets only its repo map, a summary of the code.

Next, the backend tests those changes in a separate sandbox with no secrets and
no network. That sandbox's image has the repo at the cloned commit and its
`backend/requirements.txt` dependencies preinstalled, so a ticket that adds a
dependency will fail its tests. The backend writes the changed files into it and
runs `python -m unittest discover -s backend`. If the tests fail, it sends the
end of the test output back to Aider, which keeps its earlier context, and tests
again. Aider gets up to 3 fix attempts. If the tests still fail, or the agent
reverts all its changes, the job fails and no PR is opened. Both sandboxes are
always terminated.

When the tests pass, the backend uses `GITHUB_TOKEN` to commit the files on top
of the cloned commit, create the `jira/<ISSUE-KEY>` branch (never overwriting an
existing one), and open a PR into the base branch. The PR description says how
many attempts it took, and warns if the agent modified or deleted existing tests.
If the agent changed nothing, no PR is opened. Because Jira has already received
its 202, the PR link or any failure appears in the server log.

### Duplicate protection and job status

Each accepted ticket gets a row in a SQLite `jobs` table at `data/jobs.db`
(gitignored; set `JOBS_DB_PATH` to move it). The row records the status
(`running`, `succeeded`, `no_changes`, `failed`, or `interrupted`), attempt
count, PR URL, and error. The webhook claims the row before it returns 202. If
the same issue, repo, and base branch already has a `running` or `succeeded` job,
it returns `200 {"status": "duplicate", ...}` and starts nothing, so Jira retries
and repeated transitions don't launch duplicate agents. Moving a ticket to In
Progress again reruns it only if the last job failed, made no changes, or was
interrupted. On startup, jobs still marked `running` are marked `interrupted`,
because their background tasks died with the previous process. SQLite needs a
single server instance with a persistent disk.

`GET /jobs/<ISSUE-KEY>` returns the latest job for an issue. It requires the same
`X-Webhook-Secret` header as the webhook.

Aider uses the `openai-secret` Modal Secret, which must contain `OPENAI_API_KEY`:

```sh
modal secret create openai-secret OPENAI_API_KEY=<your key>
```

The model defaults to `gpt-4.1-mini`; set `AIDER_MODEL` to change it.

### Jira Automation "Send web request" setup

- Method: `POST`, URL: `https://<your-host>/webhooks/jira`
- Header: `X-Webhook-Secret: <your secret>`
- Web request body (custom data). Don't put quotes around the smart values;
  `asJsonString` adds them and escapes quotes and line breaks in the ticket text:

```json
{
  "issue": {
    "key": {{issue.key.asJsonString}},
    "fields": {
      "summary": {{issue.summary.asJsonString}},
      "description": {{issue.description.text.asJsonString}}
    }
  }
}
```

The agent only sees what this body sends. Without `description`, it gets just the
summary and will guess at the work. `.text` strips Jira's wiki markup; otherwise
code formatting arrives as `{{like this}}`, which the model can mistake for a
template placeholder.

## Test and build

```sh
python -m unittest discover -s backend
npm --prefix frontend run build
```
