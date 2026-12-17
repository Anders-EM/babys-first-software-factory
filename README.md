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
return 401, an unset env var returns 500, and accepted requests return 202.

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
