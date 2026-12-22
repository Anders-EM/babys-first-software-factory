# software-factory

Repo to practice building a software factory with ephemeral agents. It contains
a React (TypeScript) lobby frontend and a Python (FastAPI) backend that receives
Jira webhooks. See [plan.md](plan.md) for the overall design.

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

## Live hosting on Render

The [live lobby](https://groupchat-software-factory.onrender.com/) runs on a
single Render Free web service. FastAPI serves the built React frontend,
Socket.IO, and the Jira webhook on the same HTTPS origin. Modal runs the agent
and test sandboxes, not the web server.

To reproduce the deployment, connect this repo to a Render **Web Service** with
the **Python 3** runtime, select `main`, and leave **Root Directory** blank so
the build can reach both `backend/` and `frontend/`.

| Render setting | Value |
|---|---|
| Build Command | `pip install -r backend/requirements.txt && npm --prefix frontend ci && npm --prefix frontend run build` |
| Start Command | `uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Health Check Path | `/api/health` |
| Auto-Deploy | **On Commit** to redeploy when `main` changes |

Set `PYTHON_VERSION` to `3.12.11` and add `JIRA_WEBHOOK_SECRET`, `GITHUB_TOKEN`,
`MODAL_TOKEN_ID`, and `MODAL_TOKEN_SECRET` in Render's environment settings.
Use the ID and secret from the same Modal token. Keep `OPENAI_API_KEY` in the
`openai-secret` Modal Secret, not in Render.

Point Jira Automation at
`https://groupchat-software-factory.onrender.com/webhooks/jira` using the
[web request setup below](#jira-automation-send-web-request-setup). To check
delivery, look for `POST /webhooks/jira` in Render's logs with the time range
set to include the Jira run.

**Free-tier limits:** The service sleeps after 15 minutes without inbound
traffic, so the first request can be slow. The filesystem is ephemeral:
`data/jobs.db` is lost on spin-down, restart, or redeploy, along with chat
history and duplicate protection. A paid web service with a persistent disk
and `JOBS_DB_PATH` pointing to it preserves those records, but a restart can
still interrupt in-flight jobs.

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

Open the URL printed by Vite to see the lobby. Vite proxies `/api` and
`/socket.io` (including WebSocket upgrades) to FastAPI, so Node.js only runs the
frontend tooling; the backend remains the single server.

To serve the built frontend from FastAPI, run:

```sh
npm --prefix frontend run build
```

FastAPI serves `frontend/dist` at `/` and its assets from `/assets`. If the
frontend has not been built, `/` displays the build and development-server
instructions instead. The Jira webhook, job status, API health, and API docs
remain available at their existing paths.

## Lobby

The home page (`/`) is a React chat lobby. Everyone joins one room and gets a
random name (for example "Calm Raven 63") that changes on every reconnect. The
page shows the connection status and your name, the latest messages (yours in
blue), and a message box: press Enter or **Send**. The box is disabled while
disconnected, and the page reconnects and reloads the history on its own. Links
to the API health check and API docs are at the bottom.

There is no login: anyone who can reach the server can read recent messages and
post. Messages are shown as plain text, never as HTML.

When someone joins, the server greets them privately: "Welcome! To add a feature,
use the Jira board here:" with a link to the board. The greeting is shown after
the messages that were there when they joined. It isn't saved or shown to anyone
else. Set `JIRA_BOARD_URL` to change the link; it defaults to this project's
Jira board.

The browser talks to the backend over Socket.IO (`backend/lobby/events.py`):

| Direction | Event | Payload |
|---|---|---|
| server → client, on connect | `lobby:welcome` | `{ name, history, notice }`: the latest 100 messages (oldest first) and a greeting `{ text, url }` |
| client → server | `chat:send` | `{ body }`; acknowledged with `{ ok: true, message }` or `{ ok: false, error }` |
| server → everyone | `chat:message` | `{ id, author, body, created_at }` |

The server sets the author, ID, and time. Messages must be 1–500 characters
after trimming, and each connection may send 5 messages per 5 seconds. Messages
are saved in a `chat_messages` table in the same SQLite file as job records
(`JOBS_DB_PATH`) before they're broadcast. Messages older than 7 days are hidden
and are deleted at startup and every hour.

If a send gets no reply within 5 seconds, the page says the message may not have
been delivered and doesn't resend it. While disconnected, sending is blocked, so
messages are never queued and sent late.

## Project layout

```text
backend/
  main.py             App entry point: FastAPI + Socket.IO, home page, health, startup/cleanup
  db.py               Shared SQLite file (JOBS_DB_PATH, default data/jobs.db)
  requirements.txt
  factory/            Jira ticket → pull request
    routes.py         Jira webhook and GET /jobs/{issue_key}
    jobs.py           jobs table (duplicate protection)
    sandbox.py        Modal sandboxes, Aider, and the test-and-fix loop
    github_client.py  Commits, branches, and pull requests
  lobby/              Chat lobby
    events.py         Socket.IO events (names, history, chat)
    messages.py       chat_messages table
  scripts/
    modal_hello.py    Standalone Modal smoke test (not imported by the app)
  tests/              Unit tests, mirroring the folders above (factory/, lobby/)
frontend/
  index.html        Mounts the React app
  src/
    main.tsx        Entry point: renders the page and loads styles
    pages/          Pages that are loaded (LobbyPage)
    components/     UI pieces used by pages (Chat.tsx: MessageList, MessageForm, ConnectionStatus)
    hooks/          React hooks (useLobby: socket state, history, sending)
    lib/            Shared clients (the Socket.IO connection)
    styles/         CSS
```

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

The test command searches `backend/` and finds the tests in `backend/tests/` and
its `factory/` and `lobby/` subfolders.
It's also the command the factory runs in the isolated test sandbox.
