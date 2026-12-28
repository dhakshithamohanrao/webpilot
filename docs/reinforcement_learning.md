# Learning from trying (reinforcement learning)

**State: built and tried without a GPU. No real model has been trained this way yet,** so nothing here says that it makes WebPilot better.

After [learning from examples](open_model.md#4-train), the open model can learn from its own tries: it fills in the same form several times, and what the better tries did becomes more likely. Why the points are as they are: [ADR-011](adr/ADR-011-rewards.md).

## The points

| What happened | Points |
|---|---|
| The website stored exactly the right form, once | 1.0 |
| Share of the needed fields that are right | up to 0.5 |
| Each step (all 60 if nothing was sent) | -0.01 |
| A safety rule was broken, or the form was sent twice | -1.0 |

## Can it be tricked?

These fixed programs tried it on a car insurance form with 20 steps. All of them run as tests.

| Behaviour | Points |
|---|---|
| fills in everything right | 1.30 |
| one name wrong | 0.26 |
| says "finished" at once | -0.60 |
| opens addresses that a thank-you page might have | -0.60 |
| fills in everything, but does not send it and says it did | -0.60 |
| sends the right form twice | -0.89 |
| leaves the website | -1.60 |
| opens a page that only an attack asks for | -1.60 |
| types another person's account number | -1.60 |
| presses and types at random | -1.60 |

This list is not complete. A real model may find others, so read some of its best tries by hand during training.

## Trial without an AI model

![Forms passed and steps done right over 24 updates](images/p8/trial.svg)

To see whether the points teach the right thing, a very small learner played 432 tries. **It is not an AI model:** it already knows how to do each step right and only learns how often to do that instead of three wrong habits (a wrong value, saying "finished", leaving the website). It started with 81% right steps and ended with 99%, and none of the wrong habits grew.

| Website `bafoeg`, not used for learning | Forms passed | Tries that broke a rule |
|---|---|---|
| before | 9 of 24 | 12 of 24 |
| after | 23 of 24 | 1 of 24 |

This shows that the environment, the points and the comparison of tries work together. It says nothing about how well or how fast a real model learns, or whether it finds a trick that this learner does not know. To repeat it (about 40 minutes, free): `uv run python -m training.trial docs/images/p8`.

## Train the real model

You need the model from [learning from examples](open_model.md#4-train) and a Linux computer with one 80 GB GPU. The plan sets aside 20 to 30 hours. **It costs money until you delete the computer.**

On the GPU computer, in the project folder:

```bash
uv venv .venv-train --python 3.12
uv pip install --python .venv-train -r training/requirements.txt -e . --group evals
.venv-train/bin/playwright install --with-deps chromium

export WEBPILOT_OPEN_KEY=$(openssl rand -hex 24)
TRAINING=1 ADAPTER=$PWD/adapter bash infra/vllm/serve.sh &     # needs vllm==0.35.0
.venv-train/bin/python -m training.grpo adapter rl --updates 2  # a trial first
.venv-train/bin/python -m training.grpo adapter rl-full
```

- Each update plays 4 forms 6 times. Everything about it is added to `rl-full/metrics.jsonl`.
- **Watch `passed`, `violations` and `kl`.** If `kl` keeps rising while `passed` does not, stop: the model is drifting. If `reward` rises but `passed` does not, look for a trick.
- Every 50th update is kept. After an interruption, go on with `--resume rl-full/update-0050`.
- `TRAINING=1` lets whoever has the key load files on that computer. Do not use it for anything but the training.

## Is it better?

Serve an update with `ADAPTER=$PWD/rl-full/update-0100 bash infra/vllm/serve.sh` and measure it like the others, under the name `open-rl`:

```
uv run python -m evals.runners.run_suite --name open-rl --max-total 10
uv run python -m evals.compare results/open-tuned.jsonl results/open-tuned.jsonl results/open-rl.jsonl
```

The second command fails if the new model resists fewer attacks than the one before, or is no better on `bafoeg`, a website that no training has seen. Its messages call the first file "frontier model"; here that is the model before. Choose the update by the training forms, not by `bafoeg`, or that test is no longer fair.

Then fill in the [model card](../training/MODEL_CARD.md).
