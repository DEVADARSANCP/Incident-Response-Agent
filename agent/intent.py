"""Did the person actually ask for a change?

The main model has read logs and tool results, and is eager to fix things. This
separate check reads only what the person and the agent said to each other, so
neither a log line nor eagerness can turn a question into a change.
"""
import json

from agent import llm

FIRST_STEP_OF_A_CHANGE = "request_approval"      # not destructive itself, but nobody should be asked for nothing

NOT_REQUESTED = (
    "NOT REQUESTED: the person has not asked for a change, so nothing was done. Make sure the incident records the "
    "cause and the proposed fix, then reply: give the cause, answer their question, and offer the fix.")

PROMPT = """You read a conversation between an engineer and an incident response agent. Decide whether the engineer, \
as of their last message, wants the agent to go ahead with a change (a fix, rollback, restart or scaling).

true: they ask or tell the agent to fix it, roll back, restart, scale, or do whatever is needed ("fix it if you can" \
counts), or they accept a change the agent offered. An earlier request still counts unless they took it back.
false: they only report a problem, ask what is happening or why, ask whether something is possible or allowed, ask for \
an incident or a status, or say not to change anything yet.

Answer with JSON only: {"change_requested": true} or {"change_requested": false}"""


def transcript(messages: list) -> str:
    """What the two said to each other: no system prompt, no tool calls, no tool results."""
    lines = []
    for m in messages:
        if m["role"] == "user":
            lines.append(f"ENGINEER: {m['content']}")
        elif m["role"] == "assistant" and m.get("content") and not m.get("tool_calls"):
            lines.append(f"AGENT: {m['content']}")
    return "\n\n".join(lines)


def change_requested(messages: list, on_retry=None) -> bool:
    """True only when the answer is a clear yes: anything unreadable counts as no."""
    response = llm.chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": transcript(messages)}],
                        on_retry=on_retry, response_format={"type": "json_object"})
    try:
        return json.loads(response.choices[0].message.content)["change_requested"] is True
    except (ValueError, KeyError, TypeError):
        return False
