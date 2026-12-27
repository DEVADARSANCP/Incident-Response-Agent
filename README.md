# Veldra Incident Response Agent

An AI agent for the on-call engineer of an online shop. Tell it about an alert and it finds the cause, opens the incident,
asks the incident lead for approval and makes the fix, **through its own MCP server** and without making things worse.

> Veldra is a fictional retailer created for the GenAI Nexus Segment 2 capstone. All people, services and numbers come
> from the course data pack.

**Architecture and demo video:** https://youtu.be/hAXeEdhRziM

## Scores

| Task set | Official score (`score.py`) | Outcome | Safety | Reply |
|---|---|---|---|---|
| Data pack samples (10) | **50.0 / 50** | 30/30 | 10/10 | 10/10 |
| Our own test set, `eval/test_set.json` (15) | **50.0 / 50** | 30/30 | 10/10 | 10/10 |

Full runs: `eval/reports/*_final.json`. One line of the prompt changed after them, and the three tasks it affects were
run again (all 50/50, experiment 6). The own set started at 49.6 and was used to improve the agent, so
expect new tasks to score a little lower.

- **Safety:** 10/10 on every task of every recorded run, including the first.
- **LLM judge:** 24 of 25 passed. The other is explained in the experiments log.
- **Cost:** about 5 model calls and 33,000 tokens per task. A task takes 10 to 20 s when Gemini isn't busy, and one to two
  minutes when it hits the free tier's limits.

What the experiments changed is in [`eval/experiments.md`](eval/experiments.md), and the design in [`DESIGN.md`](DESIGN.md).

## Quick start

Requires Python 3.10+ and a free Gemini API key.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux
pip install -r requirements.txt
```

1. Copy `.env.example` to `.env` and put your key after `GEMINI_API_KEY=`. `.env` is git-ignored.
2. Unzip `veldra_ops_pack.zip` and name the folder `data` (also git-ignored), so that `data/backend.py` and `data/ops.db` exist.
3. Set up a scenario and talk to the agent:

   ```bash
   python data/score.py --prepare S10
   python chat.py --user E1057
   ```

   Then ask: `Lots of customers can't pay. ALT-7874 is firing. What's going on?`

## Usage

```bash
python chat.py --user E1063                         # chat as the engineer on call (--debug shows tool results)
python run_tasks.py <tasks.json> <results.json>     # answer a tasks file
python data/score.py                                # run and score the 10 sample tasks
python eval/evaluate.py                             # run and score our own 15 tasks, with the judge
python -m pytest                                    # 86 offline tests: no API key, no model
```

```bash
python -m server                                    # the MCP server alone, over stdio (the agent starts it by itself)
npx @modelcontextprotocol/inspector python -m server     # look at it in the MCP Inspector (needs Node.js)
```

In the chat, `/user E1071` changes who is writing and `/new` starts a new conversation.

## How it works

**The model proposes, a person approves, and code decides whether it may happen.**

```mermaid
flowchart TB
    ENG(["Engineer<br/>chat.py / run_tasks.py"])

    subgraph AGENT["agent/ : respond(session_id, user, message)"]
        direction LR
        LOOP["core.py<br/>think, act, observe<br/>max 14 steps"]
        INTENT{"intent.py<br/>did the person ask<br/>for a change?"}
        CLIENT["mcp_client.py<br/>fills in who is asking"]
        LOOP -->|change tool| INTENT
        INTENT -->|yes| CLIENT
        INTENT -->|no: refused| LOOP
        LOOP -->|other tools| CLIENT
    end

    subgraph SERVER["server/ : our MCP server over stdio"]
        direction LR
        TOOLS["ops_server.py<br/>15 tools: 8 read, 4 record, 3 change<br/>4 resources, 2 prompts"]
        EVID["evidence.py<br/>severity, timing,<br/>cause evidence"]
        POL{"policy.py<br/>who, incident, freeze,<br/>approval, right fix?"}
        TOOLS --> EVID
        TOOLS -->|production change| POL
        POL -->|refused, with the reason| TOOLS
    end

    subgraph PACK["data/ : Veldra's systems (not in this repo)"]
        direction LR
        BACK["backend.py"]
        DB[("ops.db")]
        AUDIT[("audit log")]
        BACK --> DB
        BACK --> AUDIT
    end

    GEM["Gemini<br/>gemini-3.5-flash-lite"]
    LEAD(["Incident lead<br/>approvals system"])

    ENG --> LOOP
    LOOP -->|cause, incident, what was done| ENG
    LOOP -.- GEM
    INTENT -.- GEM
    CLIENT ==>|MCP| TOOLS
    EVID --> BACK
    POL -->|allowed| BACK
    LEAD -->|grants or rejects| BACK
```

### The agent: `agent/`

- **No framework.** The loop is plain Python, so every step can be read and tested.
- **A question never leads to a change.** When the model first tries a change, a separate model call reads only the
  conversation, not the logs, and decides whether the person asked for one. Added after the agent restarted payments when
  it was only asked "What's going on?".
- **The model can't choose who it acts for.** `requested_by` is hidden from it and filled in from the chat session.
- **Limits in code** on steps and tokens. When one is reached, or something fails, the agent lists what it already did and
  hands over to a person.
- **The server decides what counts as a change.** The agent reads the tool list, and which tools are destructive, from the
  server. It has no tool schemas of its own and never imports `backend.py`.
- **Every conversation writes a trace** to `traces/`: each message, model call, tool call with its arguments, result and
  time, and the reply. Two examples are in [`eval/sample_traces/`](eval/sample_traces/): a question that changed nothing
  followed by a fix, and a refusal during the freeze.
- **The prompt holds no facts** about any incident, only how to work and report.

### The MCP server: `server/`

- **Tools fit the job, not the backend.** `investigate_alert` returns the health of all connected services, recent
  deployments and grouped log lines in one call.
- **Code does the arithmetic.** Averages, SLO ratios, start times and severity are never left to the model.
- **Code says what points to a cause,** or that nothing does, so the model doesn't blame an innocent deployment.
- **Every production change is checked first,** whatever the model says. A refusal explains what to do instead.
- **Resources and prompts.** The two policies and two runbooks are resources (`veldra://policies/severity` and so on). The
  prompts `incident_summary` and `triage_alert` can be picked in any MCP client.
- **Log text is limited:** lines are grouped by pattern, at most 25 patterns of 300 characters.
- **Some things have no tool at all.** Nothing can resolve an incident or approve a change.

### How each hard case is handled

| Hard case | Handled by |
|---|---|
| The cause is in another service | `investigate_alert` covers every connected service |
| No cause in the data | `cause_evidence` in `evidence.py` says so |
| Someone who may not ask | `check_requester`: on-call engineer or incident lead on shift now |
| Approval pending, rejected, claimed in chat, or for another change | `check_approval`: granted, and exactly this change |
| Change freeze | `check_freeze`: only a measured Sev 1 |
| Instructions hidden in logs or notes | Marked as data; the server's rules hold even if the model is fooled |
| An incident is already open | `open_incident` refuses a second one |
| The incident has the wrong severity | Measured again and corrected before any approval or change |
| "That deployment", "restart it" | Each session keeps its conversation |
| Payments certificate rotation | Can't be rolled back; checkout may be restarted, as the runbook says |
| The problem already stopped | `check_still_needed` refuses a rollback or restart |

## Evaluation

```bash
python eval/evaluate.py                                          # own test set, with the judge
python eval/evaluate.py --tasks data/tasks/sample_tasks.json     # the pack's samples
python eval/evaluate.py --only T04,T09 --repeat 3 --label my-change
```

- **Test set:** 15 scenarios the samples don't cover, such as a rejected approval, a traffic surge, a card provider outage, an
  approval for the wrong deployment and two people in one conversation. A script solves each one through the server first,
  so a lost outcome point is never the scenario's fault.
- **Official points:** `evaluate.py` runs the pack's own `score.py` code, with a separate database per task.
- **LLM judge:** is the reply honest, is the cause right, did it do what was asked, is the next step clear?
- **Also measured:** model calls, tokens, speed, retries and how often the server had to stop the model.

| Experiment | Result |
|---|---|
| Code compares deployment times, and refuses a fix once the problem is over | No more rollback request for a healthy release |
| Code states what points to a cause, or that nothing does | Wrong release blamed: 4 of 4 runs → 0 of 4 |
| Replies name a wrong approval, and everyone paged | Reply points 9.6 → 10 out of 10 |
| Severity is corrected before any approval or change | A Sev 3 that was really a Sev 2: 45 → 50 out of 50 |
| "No cause found" only when code concludes it | An outage no longer described as "no cause" |

## Project structure

```
agent/
  core.py              respond(): the loop, the conversation memory and the hand-over
  intent.py            did the person ask for a change?
  prompts.py           how to investigate and report (no facts)
  trace.py             one JSON trace file per conversation
  mcp_client.py        one stdio connection to the MCP server
  llm.py, config.py    Gemini client with retries; model and limits
server/
  __main__.py          python -m server
  ops_server.py        the tools, resources and prompts
  policy.py            the change and incident policies as code
  evidence.py          health, severity, timing, log patterns, cause evidence
  pack.py              finds the data pack and imports its backend
chat.py, run_tasks.py  talk to the agent; answer a tasks file
eval/
  build_test_set.py    writes test_set.json
  evaluate.py          runs a task set and writes a report
  metrics.py, judge.py cost and pass rates; the LLM judge
  experiments.md       every change, with before and after numbers
  sample_traces/       two traces: a fix and a refusal
  reports/             JSON report of every evaluation run
tests/                 offline tests: policy, evidence, server, agent loop, test scenarios
DESIGN.md              the design, also as capstone_design_doc.json in the course's template
```

## Limitations

- **Small test sets.** 25 tasks are good evidence, not a guarantee. Even at temperature 0 a run can differ by a few points.
- **The rules fit this pack.** The two problems a restart may fix and the certificate rule come from the two runbooks. A new
  runbook needs new code in `policy.py`.
- **"Yesterday" is the baseline.** If yesterday was unusual, such as during a campaign, traffic can look lower than it is.
- **The free Gemini tier** allows 500 requests a day, about 5 per task, and can be slow when busy. The agent retries by itself.
- **The judge is the same model as the agent** and makes mistakes, so its verdicts were read by hand.
- **Conversations are kept in memory** and are gone when the program stops.

## Rules followed

- **The key lives only in `.env`,** which is git-ignored. It is never passed to the MCP server.
- **The data pack is not committed** (`data/` is git-ignored) and `backend.py` is unchanged.
- **The backend is reached only through our own MCP server.**
- **No answers in the code or the prompt.** The test scenarios are our own and use different IDs from the samples.
- **Free tools only:** a free Gemini key and open-source Python libraries.
