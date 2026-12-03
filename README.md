# aitchwhy-ple: Pi with Gemini 4's real limits, a deliverable gate and a self-check round

An entry for Google's Physical-Engineering's Last Exam harness competition on Kaggle, built on the competition's Pi submission template (Apache-2.0). It is submitted on `google-cloud/gemini-4-neon`.

## What changed from the template

All changes are in `harness.py`. Each has an environment switch (default on) so the ablations run the same code.

| Change | Switch | What it does |
|---|---|---|
| A0 model limits | `PLE_MODEL_LIMITS`, `PLE_CONTEXT` | Pi 1.1.0's catalog does not list the Gemini 4 models, so the template ran them on its unknown-model defaults (text only, 128K window, 16K output). A0 declares image input, a 256K working window and 64K output, and tells the model that `read` shows images and that PDF drawings should be rendered to PNG first. |
| A1 deliverable gate | `PLE_GATE` | When Pi stops, checks the files the instruction names that did not exist at the start (including files listed inside a requested zip) and resumes the same Pi session with the missing ones, up to 4 rounds. |
| A2 plan keeper | `PLE_PLAN_KEEPER` | After each compaction, puts the verbatim task statement and deliverable list back in front of the summary. |
| A3 self-check round | `PLE_REVIEW` | Once the deliverables exist, one more turn in the same session: list every requirement the instruction states, check each with code, fix failures. Skipped with under 15 minutes left; the gate runs again after it. |

None of these reads a grader, a rubric or an expected answer.

## Dev results (one trial per task; judged tasks graded by Gemini 4 Argon)

| Configuration | 12 checks tasks | All 29 tasks | Model cost per task |
|---|---|---|---|
| Template, Hydrogen | 0.041 | not run | $4.30 (12 tasks) |
| A0, Hydrogen | 0.275 | 0.415 | $1.92 |
| A0 to A3, Hydrogen | 0.392 | 0.490 | $2.79 |
| A0 to A3, Neon (submitted) | 0.501 | 0.543 | $7.08 |

`artifacts/` holds the Neon run. Trajectories, unchanged copies of task inputs and the bundled apps' data dumps are left out because the PLE dataset terms do not allow redistributing task data; the four app tasks keep their deliverable and the grader's database diff. The writeup on Kaggle explains the method and the numbers.

## Run it

```bash
git clone https://github.com/google-research/ple && git clone https://github.com/aitchwhy/ple-harness
cd ple && uv run python -m kit check ../ple-harness && uv run python eval/run.py ../ple-harness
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
