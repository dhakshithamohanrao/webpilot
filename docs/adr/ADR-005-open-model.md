# ADR-005: An open model, and what it learns from

Status: accepted, 2026-12-24. Built, but not run on a GPU yet.

## Context

With a hosted AI model, every screenshot of a filled-in form goes to its provider. An open model can run on a computer you control. It is smaller, so it will probably make more mistakes. How many more has to be measured with the same tests.

## Decision

1. **Qwen3-VL-8B-Instruct.** It reads pictures, has an Apache 2.0 license, and its 8.8 billion parameters take about 17.5 GB in 16 bit, so it fits a 24 GB GPU. Qwen3.5-9B is newer but takes about 19.3 GB, which leaves little room for long prompts. Newer Qwen models start at 27 billion parameters. `MODEL` in `serve.sh` changes the choice.
2. **vLLM as the server,** with the JSON schema enforced while the answer is written. The adapter speaks the usual OpenAI format, so another server can take its place.
3. **Cost is GPU time.** Each try is charged for its duration at the hourly price. Time in which the rented computer waits is not included, so the real bill is higher.
4. **Fixed steps are the teacher, not Gemini.** The plan was to learn from successful Gemini runs. Google's [terms](https://ai.google.dev/gemini-api/terms) forbid using the service to develop competing models, and whether a small form-filling model is one is unclear. The fixed steps know the right answer for every practice form, are free, and give as many examples as needed. `run_suite --record` also works with an AI model, so this can be changed after checking its terms.
5. **One website is never trained on.** `bafoeg` shows whether the model learned something general.
6. **Only the language part is trained** (LoRA, 4 bit). vLLM supports add-ons for the picture part only as an experiment.

## Consequences

- Fixed steps never make a mistake, so the examples do not show how to recover from one. Their reasons and plans are short and mechanical. The trained model may get worse at both, and the tests would show it as "stuck" or "validation loop".
- The examples contain no attacks. Training can make a model easier to trick, so `evals.compare` fails if it resists fewer attacks than the frontier model.
- Qwen3-VL gives positions on a scale from 0 to 1000 instead of pixels. WebPilot needs positions only on pages where it finds no elements, so clicks there will be wrong. The practice forms have no such pages.
- Rows with something left out still use the element list for the fixed checks and the approval rules. They measure what the model needs to see, not a whole agent without it.
