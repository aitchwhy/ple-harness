# aitchwhy-ple: Pi with Gemini 4's real limits, a deliverable gate and a self-check round

An entry for Google's Physical-Engineering's Last Exam harness competition on Kaggle, built on the competition's Pi submission template (Apache-2.0). It is submitted on `google-cloud/gemini-4-neon`.

## What changed from the template

All changes are in `harness.py`. Each has an environment switch (default on) so the ablations run the same code.

| Change | Switch | What it does |
|---|---|---|
| A0 model limits | `PLE_MODEL_LIMITS`, `PLE_CONTEXT` | Pi 1.1.0's catalog does not list the Gemini 4 models, so the template ran them on its unknown-model defaults (text only, 128K window, 16K output). A0 declares image input, a 256K working window and 64K output, and tells the model that `read` shows images and that PDF drawings should be rendered to PNG first. |
| A1 deliverable gate | `PLE_GATE` | When Pi stops, checks the files the instruction names that did not exist at the start (including files listed inside a requested zip) and resumes the same Pi session with the missing ones, up to 4 rounds, and again after the self-check. If the zip is still missing but its files exist, the harness packs it. If anything is still missing at the end, the final message opens by saying so. |
| A2 plan keeper | `PLE_PLAN_KEEPER` | After each compaction, puts the verbatim task statement and deliverable list back in front of the summary. |
| A3 self-check round | `PLE_REVIEW` | Once the deliverables exist, one more turn in the same session: list every requirement the instruction states, check each with code, fix failures. Skipped with under 15 minutes left; the gate runs again after it. |

None of these reads a grader, a rubric or an expected answer.

## Dev results (one trial per task; judged tasks graded by Gemini 4 Argon, not the contest's judge)

| Run | 12 code-graded tasks | All tasks run | Model cost per task |
|---|---|---|---|
| Template configuration, Hydrogen, December 1 to 3 | 0.041 | not run | $4.30 (12 tasks) |
| A0, Hydrogen, December 1 to 3 | 0.275 | 0.415 (29 tasks) | $1.92 |
| A0 to A3, Hydrogen, December 1 to 3 | 0.392 | 0.490 (29 tasks) | $2.79 |
| A0 to A3, Neon, December 1 to 3 | 0.501 | 0.543 (29 tasks) | $7.08 |
| Repaired A0 to A3, Neon, December 25 (submitted) | 0.454 | 0.540 (25 tasks) | $8.22 |

The December Neon run scored 0.519 on the same 25 tasks, too close to call with one trial per task. Two of its trials were cut short by quota errors and run again alone; counting the first attempts instead, it scored 0.513 on 29 tasks. We looked at the scores of all 29 dev tasks while building, so none of them is an unseen test.

## Artifacts

`artifacts/` holds 25 of the 29 dev tasks, run on December 25, 2026 (24 tasks in one run, `landscape-sheet-revision` in a second), and copied in with `kit artifacts --from`. `manifest.json` names the harness commit `1adb299`; the first commit of this repository holds the same files, and only README.md and `artifacts/` changed after it. Earlier history was removed, because the December artifacts in it held dataset records. `manifest.json` and the deliverables are as the kit wrote them; only the optional `trajectory.json` files are removed, because they quote task inputs.

Four tasks are left out: `backfeed-energization-reply`, `permission-to-operate-memo`, `pre-application-capacity-response` and `solar-witness-test-package`. Their raw exports contain files of the dataset, which its terms do not allow us to publish.

## Run it

```bash
git clone https://github.com/google-research/ple && git clone https://github.com/aitchwhy/ple-harness
cd ple && git checkout 40357c9
uv run python -m kit check ../ple-harness
JUDGE_MODEL=google-cloud/gemini-4-argon uv run python eval/run.py ../ple-harness
```

Ablations: add the switches under `env:` in `submission.yaml`, for example `PLE_REVIEW: "0"`.

## Files

| File | Purpose |
|---|---|
| `submission.yaml` | The model, and the install and start commands |
| `serve.py` | The WebSocket endpoint: hands each task to `harness.solve` |
| `harness.py` | Runs Pi on each task, with A0 to A3 |
| `task-tools.ts` | Points Pi's `read`, `write`, `edit` and `bash` tools at the task container |
| `taskbridge.py` | The competition protocol |
| `package.json`, `package-lock.json` | Pi 1.1.0 and its packages, pinned |
| `artifacts/` | The dev-set artifacts the portal grades |
| `AGENTS.md` | The competition's rules for a coding agent working on the entry |
