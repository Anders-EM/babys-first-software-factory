# Software Factory Plan

Turn Jira tickets into tested GitHub pull requests and send the results back to
Jira. See the [README](README.md) for the workflow, setup, and deployment.

## Milestones

- [x] **Jira intake and job tracking:** Accept authenticated webhooks, record
      job outcomes, and prevent duplicate runs.
- [x] **Sandboxed coding and test gate:** Run Aider in Modal and retry failed
      changes against tests in a separate, isolated sandbox.
- [x] **PR delivery and Jira handoff:** Open a GitHub PR after tests pass. With
      Jira reporting configured, link the PR and move the ticket to **In Review**.
- [x] **Hosted lobby and webhook:** Serve the realtime lobby and Jira webhook
      from a single FastAPI service on Render.
- [ ] **Reliable background execution:** Move jobs out of the web process so
      deployments and restarts don't interrupt them.
- [ ] **Controlled repository access:** Map Jira projects to allowed repos and
      branches, and use least-privilege GitHub App credentials.
- [ ] **Jira job visibility:** Report progress and failures on the ticket, not
      just successful PRs.
- [ ] **Operational safeguards:** Limit agent network access, concurrency,
      runtime, and spend; handle untrusted ticket input and define lobby access.

## Open questions

- How should we handle conflicting changes from multiple agents?
- Moving to Postgres when moving off a host with persistent memory.
- How to handle retries and failures in background execution.
- How to create a permissions scheme to give other developers access to the Jira project and secure access to the repository/website.
