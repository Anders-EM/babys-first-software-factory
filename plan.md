# Software Factory Plan

## Goal

Build a basic software factory that turns Jira tickets into pull requests automatically.

## Flow

1. **Jira trigger**: A ticket is moved to **In Progress**.
2. **Jira Automation**: An automation rule sends a POST web request to the webapp's webhook. The request includes the ticket details and a shared-secret header.
3. **Webhook (backend)**: The FastAPI backend verifies the secret, parses the ticket payload, and starts a job.
4. **Sandbox provisioning**: The backend provisions a [Modal](https://modal.com) sandbox environment that:
   - clones the target repository
   - creates a working branch named after the ticket, such as `jira/PROJ-123`
   - runs a coding agent with the ticket summary and description as the task
5. **Agent work**: The agent implements the ticket, commits, and pushes the branch.
6. **PR creation**: The backend opens a pull request from the branch, linking the Jira ticket.

## Stack

- Python + FastAPI backend
- Modal for sandboxed execution
- GitHub API for branches and PRs
- Jira Automation for webhook triggering

## Milestones

- [x] Plan
- [ ] Webhook route that receives the Jira POST
- [ ] Modal sandbox provisioning
- [ ] Agent execution inside the sandbox
- [ ] PR creation and linking back to Jira
- [ ] Optional: post status comments back to the Jira ticket

## Open questions

- Which coding agent runs in the sandbox?
- How is the target repository determined (one fixed repo, or mapped per Jira project)?
- How are job status and failures reported back?
