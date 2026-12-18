# software-factory

Repo to practice building a software factory with ephemeral agents. It contains
a TypeScript frontend and a Python (FastAPI) backend that receives Jira webhooks.
See [plan.md](plan.md) for the overall design.

## Run locally

Start the backend from the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
export JIRA_WEBHOOK_SECRET=change-me
uvicorn backend.main:app --reload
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
After validation, it starts a CPU-only sandbox tagged with the issue key, clones
`TARGET_REPO_URL` (default: this repo) at `TARGET_BASE_BRANCH` (default: `main`)
into `/workspace/repo`, creates a local `jira/<ISSUE-KEY>` branch, and writes the
ticket to `/workspace/task.json`. It then returns 202. The sandbox expires after
10 minutes by default. It does not yet run an agent, push, or open a PR.

### Jira Automation "Send web request" setup

- Method: `POST`, URL: `https://<your-host>/webhooks/jira`
- Header: `X-Webhook-Secret: <your secret>`
- Web request body (custom data):

```json
{"issue": {"key": "{{issue.key}}", "fields": {"summary": "{{issue.summary}}", "description": "{{issue.description}}"}}}
```

## Test and build

```sh
python -m unittest discover -s backend
npm --prefix frontend run build
```
