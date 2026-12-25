# Veldra Incident Response Agent

An AI agent that helps an on-call engineer find out why production is broken and fix it,
through its own MCP server, without making things worse.

> Veldra is a fictional retailer created for the GenAI Nexus Segment 2 capstone. All people,
> services and numbers come from the course data pack.

**Status:** the MCP server and its policy checks are done and tested. The agent, the chat and
the evaluation come next.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r requirements.txt
```

Unzip `veldra_ops_pack.zip` and name the folder `data` (git-ignored), so that
`data/backend.py` and `data/ops.db` exist.

```bash
python -m pytest                  # offline tests: no API key, no model
```

## The MCP server: `server/`

| File | Job |
|---|---|
| `ops_server.py` | The 15 tools, over stdio |
| `policy.py` | The change and incident policies as code |
| `evidence.py` | Health, severity, log patterns: all the arithmetic |
| `pack.py` | Finds the data pack and imports its backend |

- **Tools fit the job, not the backend.** `investigate_alert` returns the health of all connected
  services, recent deployments and grouped log lines in one call of about 3,000 to 5,000 characters.
- **Code does the arithmetic.** Averages, SLO ratios, start times and severity are never left to the model.
- **Policy is enforced in code.** The backend does whatever it is asked, so the server checks every
  production change first: who is asking, a granted approval for exactly that change, the change
  freeze, and whether the change fits the cause. A refusal says why and what to do instead.
- **Some things have no tool at all.** Nothing can resolve an incident or decide an approval.
- **After a change**, the note with the approval ID and the `mitigated` status are written by code.
- **`requested_by`** is filled in by the host from the chat session, so the model can't choose who it acts for.
