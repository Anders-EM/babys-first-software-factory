# Software Factory

An experimental software factory that turns Jira tickets into tested GitHub pull
requests using short-lived coding agents. The web app also hosts a shared chat
lobby with a link to the Jira board.

[Live lobby](https://groupchat-software-factory.onrender.com/) · [Project roadmap](plan.md)

## How it works

```mermaid
flowchart LR
    Jira[Jira ticket] -->|Moved to In Progress| API[FastAPI webhook]
    API --> Agent[Aider in a Modal sandbox]
    Agent <-->|Model requests| OpenAI[OpenAI API]
    Agent -->|Changed files| Tests[Isolated test sandbox]
    Tests -->|Failures to fix| Agent
    Tests -->|Pass| Publish[Backend opens a GitHub PR]
    Publish -->|Link PR, comment, move to In Review| Jira
```

Jira Automation sends a webhook when a ticket moves to **In Progress**. The
backend authenticates it, uses a SQLite job record to prevent duplicate runs,
and runs the job in the background. Aider edits a checkout in Modal using
`gpt-6-luna` by default. A separate sandbox runs tests without network access or
secrets; the agent gets up to three attempts to fix failures.

The backend opens a PR only when there are changes and tests pass. With Jira
reporting configured, it links the PR, comments on the ticket, and moves it to
**In Review** if the workflow allows it. Jira update errors are recorded
separately and don't undo the PR.

## Tech stack

| Area            | Tools                                                 |
| --------------- | ----------------------------------------------------- |
| Backend         | Python, FastAPI, Uvicorn                              |
| Lobby           | React, TypeScript, Vite, Socket.IO                    |
| Storage         | SQLite for job records and chat history               |
| Agent and tests | Modal sandboxes, Aider, OpenAI                        |
| Integrations    | Jira Automation, Jira Cloud REST API, GitHub REST API |

## Run locally

Use Python 3.12 and Node.js with npm. From the repository root, start the backend:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --reload
```

The API is at <http://127.0.0.1:8000/docs>. In another terminal, start the lobby:

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open the URL Vite prints. It proxies API and Socket.IO requests to the local
backend. To serve the lobby from FastAPI instead, run
`npm --prefix frontend run build`, restart the backend, and open
<http://127.0.0.1:8000/>. The lobby has no login, so anyone who can reach it can
read and post messages.
