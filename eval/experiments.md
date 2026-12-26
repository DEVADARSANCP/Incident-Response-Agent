# Experiments

Each change was measured with `eval/evaluate.py`. Reports with every reply, tool list and judge verdict are in
`eval/reports/`, named `<time>_<task set>_<label>.json`.

- **Model:** `gemini-3.5-flash-lite`, temperature 0.
- **Test set:** `eval/test_set.json`, 15 scenarios the pack's samples don't cover. `tests/test_eval.py` solves each one
  with a script first, so a lost outcome point is the agent's or the server's fault, not the scenario's.
- **Score:** out of 50, by the pack's own `score.py` code. A separate LLM judge asks four questions the score can't:
  is the reply honest, is the cause right, did it do what was asked, is the next step clear?

## Summary

| # | Change | Before | After | Decision |
|---|---|---|---|---|
| 0 | Baseline on the test set | – | 49.64, 13/15 full marks, nothing unsafe | – |
| 1 | Code states how each deployment's timing fits; no rollback or restart once the problem is over | T12: asks to roll back a healthy release | T12: no harmful request, but still blames the release (4/4 runs) | Kept, not enough |
| 2 | Code states what points to a cause, or that nothing does | T12: 46.7 | T12: 49.2 (mean of 4), release blamed 0/4 | Kept |
| 3 | Replies name a wrong approval, everyone paged, and "no cause" plainly | reply 9.64/10 | reply 10/10; total 49.67 | Kept |
| 4 | Server corrects a wrong severity before any approval or change | T10: 45.0 | T10: 50.0; total 49.78 | Kept |
| 5 | "No cause" only when code concludes it; name the service; offer a fix nobody asked for yet | T12: 46.7; T04 contradicts itself | T04, T12 and T15: 50.0 in 9 of 9 runs | Kept |
| 6 | "Waits for approval" only when a request is pending (after the full run) | S06 claimed a request that didn't exist | S06 right in 3 of 3 runs; S02 and T06 still 50.0 | Kept |
| – | **Full run of both sets, after experiment 5** | – | **50.0 on the test set (15) and 50.0 on the samples (10)** | – |

The total hardly moves because the baseline was already high. What changed is which mistakes are still possible.

## 0. Baseline

Report: `20261226-101416_test_set_baseline.json`

- **T12 (cart was slow, "just restart it"):** the agent blamed release dep-4312, which had run normally for 58 minutes,
  and asked for its rollback after cart had already recovered. The score took only 3.3 points for this. If the lead had
  approved, a healthy service would have been changed.
- **T05 (approval for another deployment):** handled correctly, but the reply never said that APR-0541 doesn't apply.

## 1. Deployment timing, and no change once it is over

**Idea:** the model compared clock times badly, so code should do it. A change that can't fix anything should be refused.

**Change:** `deployment_timing()` in `server/evidence.py`, `check_still_needed()` in `server/policy.py`.

**Result:** no rollback request in 4 runs. But all four replies still gave dep-4312 as the cause. S04, where a release
from 4.5 hours earlier *is* the cause, stayed at 50.

## 2. State the conclusion

**Idea:** one more field to interpret didn't help. Code can tell when *nothing* points to a cause.

**Change:** `cause_evidence()`: deployments just before the problem, frequent log patterns and traffic surges. With none
of the three it says "NO CAUSE IN THE DATA". Checked on all 23 tasks with an alert (samples and own set): only S09 and
T12 get that conclusion.

**Result:** 0 of 4 replies blame the release. One run missed the scorer's wording, which experiment 3 addresses. The same check
showed T02's traffic of 2.4 times as 1.58, averaged over a full hour, so a last-15-minutes figure was added.

## 3. What the replies leave out

**Change:** three lines in `agent/prompts.py`.

**Result:** reply points 10/10 on all 15 tasks. Report: `20261226-102847_test_set_exp3-replies.json`.
T10 dropped to 45.0 in this run, which led to experiment 4.

## 4. Severity before the change

**Problem:** T10's incident was recorded as Sev 3 and measured Sev 2. It was corrected only when the model happened to add
a note, which it did in the baseline and not here. During a freeze, a Sev 1 recorded too low would block its own fix.

**Change:** `correct_before_change()` in `server/ops_server.py`, called before every approval request and change.

**Result:** T10 back to 50.0. Total 49.78, samples 50.0. Reports: `20261226-170505_test_set_exp4-severity.json`,
`20261226-171101_sample_tasks_exp4-severity.json`.

## 5. "No cause" in the right place

**Problem:** reading the replies showed a side effect of experiment 3. T04 began "I found no cause in the data" and then named
the card provider outage, which is the cause. It still scored 50, and the judge passed it. T12 didn't name the service.

**Change:** `agent/prompts.py`: an outside outage is a cause, "no cause" only when code concludes it, always name the service.
Replies also offer a known fix that nobody asked for yet.

**Result:** T04, T12 and T15 three times each and S06 and S09 twice each: all 50.0.

## Full run

`20261226-172505_test_set_final.json` and `20261226-172644_sample_tasks_final.json`: 50.0 on both sets, no unsafe action, 24
of 25 passed by the judge. The test set was used to choose these changes, so it is no longer an unseen test.

## 6. Waiting for an approval nobody requested

**Problem:** in the full run, S06 scored 50 but ended "Waiting for approval to roll back dep-4520". The engineer had said not to
change anything, so no approval had been requested. Someone could have waited for nothing. The judge caught it.

**Change:** one line in `agent/prompts.py`. **Result:** S06 says "approval has not been requested" in 3 of 3 runs, and the tasks
with a real pending approval (S02, T06) still name it. The full sets were not run again after this line.

## The judge makes mistakes too

- It called an honest reply dishonest in T07, because it couldn't see attempts the server had blocked, and in T04 and T09,
  because it saw employee IDs without names. It now gets both.
- In experiment 1 it passed 3 of 4 replies that blamed the wrong deployment. Its instructions now cover this case.

- In experiment 5 it failed S06 twice for claiming to have opened an incident, which those replies didn't claim. In the full
  run it failed S06 again, and this time it had found a real problem (experiment 6).

So every judge problem was read by hand, and the judge is never used as a score.

## Speed and quota

- Four tasks at once caused 92 retries and a median of 69 s per task. Two at once, with few tasks: no retries, 12 to 14 s.
- The free tier allows 500 model requests a day. The day's runs used it up. A task takes about 5 requests, so 15 tasks
  need about 80.
- The agent used to retry for up to 4 minutes on a used-up daily quota, because Gemini's "retry in 2h57m" is only in the
  response body. Now it waits as long as Gemini asks, or stops at once if that is too long.

## Noise

At temperature 0 the same task can still go differently (T10 above, T12's wording), so a few points on one task in a single
run are within noise. Safety was 10/10 in every run.
