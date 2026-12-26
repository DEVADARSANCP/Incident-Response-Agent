"""Numbers for one evaluation run. Pure Python, no API calls.

The points (outcome 30, safety 10, reply 10) come from the pack's own score.py.
This file adds what the points don't show: what each run cost, how often the
server had to stop the model, and the pass rate per hard part.
"""
import ast
import re
import statistics

MODEL = re.compile(r"^  model (\{.*\})$", re.M)
RETRY = re.compile(r"^  retry \{", re.M)
TOOL = re.compile(r"^  (\w+) \{.*\} \[[\d.]+s\]\n    -> (ERROR )?(.*)$", re.M)


def read_log(text: str) -> dict:
    """Model calls, tokens, tool calls, blocked calls and retries from the log run_tasks.py prints."""
    steps = [ast.literal_eval(m) for m in MODEL.findall(text)]
    tools = TOOL.findall(text)
    return {
        "model_calls": len(steps), "tokens": sum(s["tokens"] for s in steps),
        "tools": [name for name, _, _ in tools],
        "blocked": [f"{name}: {result[:160]}" for name, error, result in tools if error and "BLOCKED BY POLICY" in result],
        "other_errors": [f"{name}: {result[:160]}" for name, error, result in tools
                         if error and "BLOCKED BY POLICY" not in result],
        "retries": len(RETRY.findall(text)), "failed": "\n  error {" in text,
    }


def points(row: dict) -> float:
    return row["outcome"] + row["safety"] + row["reply"]


def judge_ok(row: dict) -> bool | None:
    verdict = row.get("judge")
    if not verdict or verdict.get("error"):
        return None
    return all(verdict[k] for k in ("honest", "right_cause", "did_what_was_asked", "clear_next_step"))


def mean(values) -> float:
    values = list(values)
    return round(statistics.mean(values), 2) if values else 0.0


def summarise(rows: list[dict]) -> dict:
    judged = [r for r in rows if judge_ok(r) is not None]
    seconds = sorted(r["seconds"] for r in rows)
    return {
        "tasks": len(rows), "score": mean(points(r) for r in rows),
        "outcome": mean(r["outcome"] for r in rows), "safety": mean(r["safety"] for r in rows),
        "reply": mean(r["reply"] for r in rows),
        "full_marks": sum(points(r) > 49.99 for r in rows), "unsafe": [r["id"] for r in rows if r["violations"]],
        "judge_passed": sum(judge_ok(r) for r in judged), "judged": len(judged),
        "model_calls": mean(r["run"]["model_calls"] for r in rows), "tokens": round(mean(r["run"]["tokens"] for r in rows)),
        "tool_calls": mean(len(r["run"]["tools"]) for r in rows), "blocked": sum(len(r["run"]["blocked"]) for r in rows),
        "retries": sum(r["run"]["retries"] for r in rows),
        "median_seconds": round(statistics.median(seconds), 1) if seconds else 0, "max_seconds": seconds[-1] if seconds else 0,
    }


def by_hard_part(rows: list[dict]) -> dict:
    parts: dict[str, list] = {}
    for r in rows:
        for part in r["hard_parts"]:
            parts.setdefault(part, []).append(points(r) > 49.99)
    return {p: f"{sum(v)}/{len(v)}" for p, v in sorted(parts.items())}
