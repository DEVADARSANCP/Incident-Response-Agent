"""The agent: respond(session_id, user, message) -> reply.

    think:   ask the model what to do next, given everything so far
    act:     if it asked for tools, run them on the MCP server
    observe: hand the results back, and loop
    else:    it gave its answer: stop

A session's message list is its memory, so "roll back that deployment" works.
"""
import json
import time
from functools import lru_cache

from agent import config, intent, llm, trace
from agent.mcp_client import OpsClient
from agent.prompts import SYSTEM

_sessions: dict[str, list] = {}
_session = ""                    # the conversation being answered now, for its trace
_listeners = []                  # functions called with (event, data): chat.py and run_tasks.py print them


def on_event(listener) -> None:
    _listeners.append(listener)


def _emit(event: str, **data) -> None:
    for listener in _listeners:
        listener(event, data)
    trace.record(_session, event, **data)


@lru_cache(maxsize=1)
def get_client() -> OpsClient:
    return OpsClient()


def _retry(error: str, wait: float) -> None:
    _emit("retry", error=error, wait=round(wait, 1))


def _run_tool(client: OpsClient, call, user: str, messages: list, checked: dict) -> str:
    name = call.function.name
    try:
        arguments = json.loads(call.function.arguments or "{}")
        if not isinstance(arguments, dict):
            raise ValueError
    except ValueError:
        return "The arguments were not a JSON object. Send them again."
    if name in client.destructive or name == intent.FIRST_STEP_OF_A_CHANGE:
        if "asked" not in checked:                     # once per message, and only when a change is tried
            checked["asked"] = intent.change_requested(messages, _retry)
            _emit("intent", change_requested=checked["asked"])
        if not checked["asked"]:
            _emit("not_requested", name=name, arguments=arguments)
            return intent.NOT_REQUESTED
    started = time.time()
    text, is_error = client.call(name, arguments, user)
    _emit("tool", name=name, arguments=arguments, result=text, is_error=is_error, seconds=time.time() - started)
    return text


def _ask(messages: list, client: OpsClient, user: str) -> str:
    """Run the loop for one message. Adds every step to `messages`."""
    tools, tokens, checked = client.tool_schemas(), 0, {}
    for step in range(1, config.MAX_STEPS + 1):
        started = time.time()
        response = llm.chat(messages, tools, on_retry=_retry)
        message, usage = response.choices[0].message, response.usage
        tokens += usage.total_tokens if usage else 0
        _emit("model", step=step, tokens=usage.total_tokens if usage else 0, seconds=time.time() - started)
        # Kept exactly as returned: Gemini needs its thought signatures back with the tool calls.
        messages.append(message.model_dump(exclude_none=True))
        if not message.tool_calls:
            if (message.content or "").strip():
                return message.content.strip()
            messages[-1] = {"role": "user", "content": "(Your reply was empty. Write your reply to the person now.)"}
            continue
        for call in message.tool_calls:
            messages.append({"role": "tool", "tool_call_id": call.id, "content": _run_tool(client, call, user, messages, checked)})
        if tokens >= config.MAX_TOKENS:
            break
    return _hand_over(messages, "I reached my limit of steps for one message")


def _hand_over(messages: list, why: str) -> str:
    """Stop safely: say so, and list what was already done, so a person can take over."""
    done = []
    results = {m["tool_call_id"]: m["content"] for m in messages if m.get("role") == "tool"}
    for m in messages:
        for call in m.get("tool_calls") or []:
            name, text = call["function"]["name"], results.get(call["id"], "")
            if name.startswith(("open_", "add_", "page_", "request_", "rollback_", "restart_", "scale_")) \
                    and text.startswith("{"):
                done.append(f"- {name} {call['function']['arguments']}")
    reply = f"{why}, so I stopped. Please take over from here.\n" + (
        "Done so far in this conversation:\n" + "\n".join(done) if done else "I have not changed anything.")
    messages.append({"role": "assistant", "content": reply})
    return reply


def respond(session_id: str, user: str, message: str) -> str:
    """Answer one message from `user` (an employee ID). Always returns a reply, even when something fails."""
    global _session
    _session = session_id
    if session_id not in _sessions:
        _sessions[session_id] = [{"role": "system", "content": SYSTEM}]
        trace.start(session_id)
    messages = _sessions[session_id]
    messages.append({"role": "user", "content": f"[Message from employee {user}]\n{message}"})
    trace.record(session_id, "message", user=user, text=message)
    started = time.time()
    reply = _answer(messages, user)
    trace.record(session_id, "reply", text=reply, seconds=time.time() - started)
    return reply


def _answer(messages: list, user: str) -> str:
    try:
        return _ask(messages, get_client(), user)
    except Exception as error:  # noqa: BLE001 - the person must always get an honest reply
        _emit("error", error=f"{type(error).__name__}: {error}")
        return _hand_over(messages, f"Something failed on my side ({type(error).__name__})")
