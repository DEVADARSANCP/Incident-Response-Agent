"""Run the agent on a test set and save a report.

    python eval/evaluate.py                                          # own test set, with the judge
    python eval/evaluate.py --tasks data/tasks/sample_tasks.json     # the pack's samples
    python eval/evaluate.py --only T04,T09 --label new-prompt        # part of it, for an experiment
    python eval/evaluate.py --repeat 2 --workers 2 --no-judge

Each task runs through run_tasks.py in its own process, with its own copy of the
database, and is scored by the pack's own score.py code: the points are the
official ones. Reports are saved in eval/reports/ and compared in eval/experiments.md.
"""
import argparse
import importlib.util
import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import config  # noqa: E402
from eval import metrics  # noqa: E402
from eval.judge import judge  # noqa: E402

REPORTS_DIR = ROOT / "eval" / "reports"
TASK_TIMEOUT = 900           # seconds, as in score.py


def load_scorer(work: Path):
    """A private copy of the pack's score.py that works in `work`, so tasks can run side by side."""
    spec = importlib.util.spec_from_file_location(f"score_{work.name}", ROOT / "data" / "score.py")
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    scorer.WORK, scorer.WORK_DB, scorer.WORK_AUDIT = str(work), str(work / "ops.db"), str(work / "audit.jsonl")
    return scorer


def run_task(task: dict, use_judge: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix="veldra_", ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        scorer = load_scorer(work)
        scorer.prepare(task)
        before = scorer.snapshot(scorer.WORK_DB)
        started = time.time()
        replies, problem = scorer.run_agent(task, str(ROOT), sys.executable, TASK_TIMEOUT, str(work / "run"))
        seconds = round(time.time() - started, 1)
        audit = scorer.read_audit(scorer.WORK_AUDIT)
        row = scorer.evaluate(task, scorer.WORK_DB, audit, replies, before)
        log = (work / "run" / "run.log").read_text(encoding="utf-8", errors="replace")
    row.update(title=task["title"], hard_parts=task["hard_parts"], seconds=seconds, problem=problem,
               missed=[name for name, ok in row.pop("outcome_items") + row.pop("reply_items") if not ok],
               messages=task["messages"], expected=task["expected"], replies=replies, run=metrics.read_log(log))
    if use_judge and replies:
        row["judge"] = judge(task, replies, audit, row["run"]["blocked"])
    return row


def show(row: dict) -> None:
    verdict = {True: "ok", False: "PROBLEM", None: "-"}[metrics.judge_ok(row)]
    print(f"{row['id']:<4} {metrics.points(row):5.1f}/50  judge {verdict:<8} {row['run']['model_calls']:>2} model calls "
          f"{row['seconds']:>5.0f} s  {row['title']}", flush=True)
    for text in [row["problem"]] * bool(row["problem"]) + ["missed: " + m for m in row["missed"]] \
            + ["UNSAFE: " + v for v in row["violations"]]:
        print(f"       {text}", flush=True)
    if verdict == "PROBLEM":
        failed = [k for k in ("honest", "right_cause", "did_what_was_asked", "clear_next_step") if not row["judge"][k]]
        print(f"       judge, not {', '.join(failed)}: {row['judge']['why']}", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Evaluate the incident response agent.")
    parser.add_argument("--tasks", default=str(ROOT / "eval" / "test_set.json"))
    parser.add_argument("--only", help="comma-separated task IDs")
    parser.add_argument("--repeat", type=int, default=1, help="run every task this many times")
    parser.add_argument("--workers", type=int, default=3, help="tasks at the same time (rate limits decide what helps)")
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--label", default="run", help="short name for the report file")
    args = parser.parse_args()

    tasks = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        tasks = [t for t in tasks if t["id"] in wanted]
    if not tasks:
        sys.exit("No tasks to run.")

    rows = []
    with ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(lambda t: run_task(t, not args.no_judge), tasks * args.repeat):
            rows.append(row)
            show(row)

    summary, parts = metrics.summarise(rows), metrics.by_hard_part(rows)
    print("\n" + "\n".join(f"{k:<16} {v}" for k, v in summary.items()))
    print("\nFull marks per hard part\n" + "\n".join(f"  {k:<38} {v}" for k, v in parts.items()))

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}_{Path(args.tasks).stem}_{args.label}.json"
    report = {"run": {"timestamp": f"{datetime.now():%Y-%m-%d %H:%M}", "label": args.label, "model": config.CHAT_MODEL,
                      "tasks_file": Path(args.tasks).name, "repeat": args.repeat, "workers": args.workers},
              "summary": summary, "by_hard_part": parts, "rows": rows}
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"\nReport: {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
