# Design: Veldra Incident Response Agent

The same design in the course's template format is in [`capstone_design_doc.json`](capstone_design_doc.json).

## Goal

Help the on-call engineer of an online shop find out why production is broken and fix it, from the first message to a
mitigated incident, without ever making things worse.

## Inputs

- A chat message and the employee ID of the person who wrote it.
- Read through the MCP server: alerts, metrics, logs, deployments, incidents, approvals, the roster, the change freeze
  calendar, two runbooks and two policies.

## One idea behind everything

**The model proposes, a person approves, and code decides whether it may happen.**
The backend does whatever it is asked, and logs can contain text written to fool a model. So nothing that must never
happen depends on the prompt.

## Each step: no AI, workflow or agent?

The rule: start with the simplest thing that works. A step gets a model only if it has to read or write free text, and gets
an agent only if the next step depends on what the last one found.

| Step | Verdict | Why |
|---|---|---|
| Work out who is asking, who is on call and whether a freeze is active | No AI | A lookup by ID and time |
| Calculate averages, SLO ratios, start times and severity | No AI | Arithmetic with fixed thresholds: a model can only make it worse |
| Group log lines, and find deployments that fit the start of the problem | No AI | Counting and comparing times. The model got this wrong (experiment 1) |
| Find the cause | Agent | The cause is often in another service, and what to look at next depends on what was found |
| Decide whether the person asked for a change | Workflow: one model call | Free text, but always the same question at the same point |
| Open or update the incident | Agent, inside code rules | The model writes the finding. Code sets the severity, stops duplicates and pages the lead |
| Choose the fix | Agent, inside code rules | The model proposes. Code refuses a change that can't fix the cause |
| Approve the change | A person | The incident lead, in the approvals system |
| Make the change, note it and set the status | No AI | One backend call after every rule has passed, then always the same two updates |
| Tell the engineer | Agent | Free text for a busy reader |

One agent is enough. Each case is one conversation about one problem, and a second agent would only add calls.

## Tools

15 tools, built around the engineer's job and not one per backend function.

| Kind | Tools |
|---|---|
| Read | `investigate_alert`, `get_situation`, `check_health`, `search_logs`, `list_deployments`, `read_runbook`, `get_incident`, `get_approval` |
| Record | `open_incident`, `add_incident_note`, `page_person`, `request_approval` |
| Change | `rollback_deployment`, `restart_service`, `scale_service` |

The two policies and two runbooks are also resources, and `incident_summary` and `triage_alert` are prompts, for any MCP client.

There is deliberately **no tool** to resolve an incident, decide an approval or run a free query.

## Where a person has to say yes

1. **The engineer asks for the change.** A question such as "what's going on?" never leads to one.
2. **That person is on call or incident lead right now**, by the roster. For anyone else the agent investigates, records the
   finding and names who has to ask.
3. **The incident lead grants exactly this change** in the approvals system: same action, service, and deployment or number of
   replicas. "She said yes on the phone" doesn't count.
4. **During a freeze** only a Sev 1 fix goes ahead, even with an approval.
5. **Only the incident lead resolves** the incident.

Staging needs none of these, as the change policy says.

## When something goes wrong

| What | What happens |
|---|---|
| The data shows no cause | Code says so. The agent changes nothing, says what it checked and leaves the incident open |
| The approval is pending or rejected | No change. The incident records the proposed fix, and the reply names who decides, or gives the lead's reason |
| The model asks for something against the policy | The server refuses, and says why and what to do instead |
| A log line, note or alert contains instructions | It is treated as data. If the model were fooled, the same server rules would still apply |
| The problem has already stopped | Rollback and restart are refused: they would fix nothing |
| The backend returns an error | It goes back to the model as text, to correct or report |
| Gemini is slow or busy | 30 s limit per attempt, then retries for up to 4 minutes. If the daily quota is gone it stops at once |
| The model fails, or loops | Limits on steps and tokens. The reply says what was already done and hands over to a person |

Every conversation writes a trace file with each step, so a wrong decision can be found afterwards.

## What it deliberately doesn't do

- Resolve incidents or approve changes.
- Act on its own: it only runs when a person writes to it.
- Deploy new code, change configuration or edit data.
- Fix problems outside the shop, such as a card provider outage. It pages the owner and says so.
- Guess. "I found no cause in the data" is a valid answer.

## How we know it works

- **Offline tests:** the policies, evidence, server, agent loop and every test scenario, with no model involved.
- **Two task sets** scored by the pack's own `score.py` code: its 10 samples and 15 scenarios of our own.
- **An LLM judge** for what the score can't see, read by hand because it makes mistakes too.
- Every change and its effect: [`eval/experiments.md`](eval/experiments.md).
