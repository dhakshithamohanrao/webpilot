# Running WebPilot on an open model

**State: built, not run yet.** No GPU has been rented and no model has been trained, so there are no scores for an open model. What was tested without a GPU: the adapter against a fake server, and the training script on a tiny test model that cannot do anything useful.

Why this model and this way of training: [ADR-005](adr/ADR-005-open-model.md).

## What you need

A Linux computer with one NVIDIA GPU with 24 GB of memory, rented by the hour or your own. A rented one costs money until you delete it, also when nothing runs on it. The project plan sets aside about 40 EUR for everything on this page.

## 1. Serve the model

On the GPU computer, with the files from [infra/vllm](../infra/vllm):

```bash
pip install vllm==0.35.0
export WEBPILOT_OPEN_KEY=$(openssl rand -hex 24); echo "$WEBPILOT_OPEN_KEY"
bash serve.sh
```

With Docker instead: `docker build -t webpilot-vllm infra/vllm`, then `docker run --gpus all --ipc=host -p 127.0.0.1:8000:8000 -e HOST=0.0.0.0 -e WEBPILOT_OPEN_KEY webpilot-vllm`.

The server only listens on the GPU computer itself. On your own computer, open a tunnel to it and leave it running:

```
ssh -N -L 8000:localhost:8000 user@gpu-computer
```

Then set these in `.env`:

```
WEBPILOT_PROVIDER=open
WEBPILOT_OPEN_URL=http://localhost:8000/v1
WEBPILOT_OPEN_KEY=the key from above
WEBPILOT_GPU_USD_PER_HOUR=0.89
```

The last value is an example. Use the price you really pay, because the cost limits depend on it. WebPilot refuses addresses that are neither on this computer nor `https`, because screenshots show what was typed into the form.

To see whether the model gives valid answers, ask it about ten recorded pages. In PowerShell: `$env:WEBPILOT_LIVE=1; uv run pytest tests/contract`.

## 2. Measure it as it is

```
uv run python -m evals.runners.run_suite --name open-base --max-total 10
```

## 3. Make training examples

```
uv run python -m evals.runners.run_suite --name train --scripted --suites forms --first-repeat 100 --repeats 3 --max-total 0 --record runs/recordings --out runs/train --runs runs/train
uv run python -m training.export_trajectories runs/recordings runs/training
```

This is free: fixed steps fill in the forms, and every step becomes one example (picture, page, goal and steps so far; the right action). Three rules keep the later test fair:

- The website `bafoeg` is left out completely.
- Layouts from number 100 on are for training, those below for tests.
- Failed steps, failed runs and attacked pages are left out.

The other four websites use the same tasks for training and testing, only with other layouts. A better score on them can come from memory. **Only the score on `bafoeg` shows whether the model learned to fill in forms.**

On 24 December 2026 this gave 3,228 examples from 144 runs, all of which filled in the form correctly. They take up 130 MB and are not in the repository; the two commands make them again in about half an hour.

## 4. Train

Copy `runs/training` and the project to the GPU computer, stop the server to free its memory, and run:

```bash
uv venv .venv-train --python 3.12
uv pip install --python .venv-train -r training/requirements.txt
.venv-train/bin/python -m training.lora_finetune runs/training/train.jsonl adapter
```

Try `--max-steps 5` first. The training log goes to MLflow in the same folder. Afterwards serve the result with `ADAPTER=$PWD/adapter bash serve.sh`, set `WEBPILOT_MODEL=webpilot` in `.env`, and measure again with `--name open-tuned`.

## 5. Compare

```
uv run python -m evals.compare results/frontier.jsonl results/open-base.jsonl results/open-tuned.jsonl
uv run python -m evals.report
```

The first command fails if the trained model resists fewer attacks than the frontier model, or is no better than before on `bafoeg`. The second adds a table to [results.md](results.md) with all setups, counted only on the tries they share. The run with the frontier model also costs money.

To see what each part of the agent contributes, leave one out, each under its own name:

| Option for `run_suite` | What is left out |
|---|---|
| `--sees image` | the list of elements and the page text |
| `--sees text` | the screenshot |
| `--no-check` | the check after every step |

## 6. Let it learn from trying

Optional, needs a larger GPU: [Learning from trying](reinforcement_learning.md).

## Before publishing the trained model

Fill in [training/MODEL_CARD.md](../training/MODEL_CARD.md) with real numbers. Then **delete the rented computer**.
