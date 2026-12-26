# Veldra Incident Response Agent

An AI agent that helps an on-call engineer find out why production is broken and fix it,
through its own MCP server, without making things worse.

> Veldra is a fictional retailer created for the GenAI Nexus Segment 2 capstone. All people,
> services and numbers come from the course data pack.

**Status:** 50 / 50 on the 10 sample tasks (before the latest changes) and 49.7 / 50 on its own test set of 15
scenarios. Still to come: a full rerun of both sets, the design document and the final README.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and paste your Gemini API key after `GEMINI_API_KEY=` (git-ignored).

Unzip `veldra_ops_pack.zip` and name the folder `data` (git-ignored), so that
`data/backend.py` and `data/ops.db` exist.

## Usage

```bash
python chat.py --user E1063                   # chat as the engineer on call (--debug shows tool results)
python data/score.py                          # run and score the 10 sample tasks
python data/score.py --prepare S03            # set up one sample scenario, then chat with it
python run_tasks.py <tasks.json> <results.json>
python -m pytest                              # offline tests: no API key, no model
```

## Evaluation: `eval/`

```
python eval/evaluate.py                                        # own test set, with the LLM judge
python eval/evaluate.py --tasks data/tasks/sample_tasks.json   # the pack's samples
python eval/evaluate.py --only T04,T09 --repeat 3 --label my-change
```

- `test_set.json`: 15 scenarios the samples don't cover, such as a rejected approval, a traffic surge, a certificate
  rotation, a card provider outage and an approval for the wrong deployment. Written by `build_test_set.py`.
- `evaluate.py` scores with the pack's own `score.py` code and adds an LLM judge, cost and speed. Reports go to `reports/`.
- [`experiments.md`](eval/experiments.md): every change, with numbers before and after.

## The agent: `agent/`

| File | Job |
|---|---|
| `core.py` | `respond(session_id, user, text)`: the think, act, observe loop and the conversation memory |
| `intent.py` | Checks that the person really asked for a change |
| `prompts.py` | How to investigate and report. No facts about any incident |
| `mcp_client.py` | One stdio connection to the MCP server |
| `llm.py`, `config.py` | Gemini client with retries; model and limits |

- **No framework.** The loop is plain Python, so every step can be read and tested.
- **A question never leads to a change.** The first time the model tries a change, a separate model call reads
  only the conversation, not the logs or tool results, and decides whether the person asked for one. Added after
  the agent restarted payments when it was only asked "What's going on?".
- **Limits in code:** model calls and tokens per message. When one is reached, or something fails, the agent says
  what it already did and hands over to a person.
- **The Gemini key never reaches the MCP server**, which gets only the paths and time it needs.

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
