"""Run every task in a tasks file and write the replies.

    python run_tasks.py <tasks.json> <results.json>

Tasks:   [{"id": "S07", "messages": [{"user": "E1071", "text": "..."}]}]   (other fields are ignored)
Results: [{"id": "S07", "replies": ["..."]}]
"""
import json
import sys
from pathlib import Path

from agent.core import on_event, respond


def log(event: str, data: dict) -> None:
    """Every step goes to stdout; score.py keeps it in data/work/runs/<task>/run.log."""
    if event == "tool":
        print(f"  {data['name']} {json.dumps(data['arguments'], ensure_ascii=False)} [{data['seconds']:.1f}s]\n"
              f"    -> {'ERROR ' if data['is_error'] else ''}{data['result'][:400]}", flush=True)
    else:
        print(f"  {event} {data}", flush=True)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tasks = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    on_event(log)
    results = []
    for task in tasks:
        replies = []
        for message in task["messages"]:
            print(f"[{task['id']}] {message['user']}: {message['text']}", flush=True)
            replies.append(respond(task["id"], message["user"], message["text"]))
            print(f"[{task['id']}] reply: {replies[-1]}\n", flush=True)
        results.append({"id": task["id"], "replies": replies})
        # Saved after every task, so an interrupted run keeps what it has done.
        Path(sys.argv[2]).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
