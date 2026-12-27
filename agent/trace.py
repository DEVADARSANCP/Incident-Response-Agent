"""One JSON file per conversation in traces/: every message, model call, tool call and reply, with times.

The file is rewritten after every step, so it is complete up to the last step even if the program stops.
"""
import json
import re
from datetime import datetime

from agent import config

_traces: dict[str, dict] = {}


def start(session_id: str) -> None:
    now = datetime.now()
    name = re.sub(r"[^\w-]", "_", session_id)
    _traces[session_id] = {
        "path": config.TRACES_DIR / f"{now:%Y%m%d-%H%M%S-%f}_{name}.json",
        "content": {"session_id": session_id, "started_at": f"{now:%Y-%m-%d %H:%M:%S}", "model": config.CHAT_MODEL,
                    "steps": []}}


def record(session_id: str, event: str, **data) -> None:
    trace = _traces.get(session_id)
    if not trace:
        return
    if event == "tool":
        try:
            data["result"] = json.loads(data["result"])         # easier to read than JSON inside a string
        except ValueError:
            pass
    if "seconds" in data:
        data["seconds"] = round(data["seconds"], 2)
    trace["content"]["steps"].append({"time": f"{datetime.now():%H:%M:%S}", "event": event, **data})
    try:
        config.TRACES_DIR.mkdir(exist_ok=True)
        trace["path"].write_text(json.dumps(trace["content"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
                                 newline="\n")
    except OSError:
        pass                                                    # a full disk must not stop an incident from being fixed
