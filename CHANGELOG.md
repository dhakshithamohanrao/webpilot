# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.10.0] - 2026-12-28

### Added

- Three more practice websites: moving house with the broadcasting fee, registering as a job seeker, and a household insurance claim. There are now 200 tasks, 152 of them frozen as the test. Not run with an AI model yet.
- The package `deforms` 2.0.0rc1 lets any program take the test with one command. It is not on PyPI.
- A server for tasks with hidden answers. It is not online.
- A results page made from raw result files, and a program without AI for comparison (0 of 152).
- A draft paper in which every measured number comes from stored results, and a datasheet.

## [0.9.0] - 2026-12-28

### Added

- A practice environment in which the open model can learn from its own tries, through the same loop, rules and gate as in normal use.
- Points that depend only on what the website stored, with tests for ten fixed programs that solve the form, make mistakes or cheat.
- `training/grpo.py` to train on a rented GPU, tried on a tiny test model only. No real model has been trained yet.
- A learning trial without an AI model, with its chart.

## [0.8.0] - 2026-12-28

### Added

- A team of agents (`webpilot run --team`): a planner, the form filler, a document reader and a safety reviewer that can send a request back before you see it, but never approve one. Not run with an AI model yet.
- Letters and certificates as PDF or picture (`--document FILE`). Unsure values are asked about, and orders in a letter make every step a question.
- 30 form tasks that need a letter, 10 of them scans, and a comparison of one agent with the team.
- `webpilot mcp`: other AI programs can use the browser, with the same rules and the same approval.
- German speech for the goal, understood on your own computer, with a microphone button on the web page. Tried with a computer voice only.

### Fixed

- The list of attacks on the web page had no text for attacks that are split over several places.
- Closing the page at the wrong moment no longer writes an error into the terminal.

## [0.7.0] - 2026-12-24

### Added

- All safety rules in one file, checked by the Cedar policy engine, with an allow and a deny test per rule and 10,000 random sequences on every change.
- Two new rules: an account number that the user never mentioned, and an address that the agent opens by itself, need approval.
- 100 more planted attacks, including attacks split over two pages and false lessons in the memory. The detector noticed none of the 70 on web pages.
- A router that gives easy steps to a small model and all others to a large one, by rules or trained, and a cost comparison. Not run with AI models yet.
- A safety case.

### Changed

- If the agent reports success although nothing was sent, the report says so.
- The approval card on the web page says why it asks.

## [0.6.0] - 2026-12-24

### Added

- A memory (`webpilot run --memory FILE`): lessons from values that a form rejected, and skills that fill in several fields in one step.
- Checks that keep orders, addresses and private data out of the memory.
- An evaluation in learning rounds, with separate forms for learning and testing. Not run with an AI model yet.

## [0.5.0] - 2026-12-24

### Added

- A web page: start a practice run, watch it live, approve or stop it, and replay earlier runs step by step. `make demo` installs everything and opens it.
- Limits for a public demo: practice websites only, starts per visitor, and a daily budget for the AI model.
- Traces and numbers through OpenTelemetry, with a Grafana dashboard.
- Files for hosting the demo on one small AWS machine. Not used yet.
- The practice forms as a package of their own, `deforms`. Not on PyPI yet.
- A technical report and a demo video.

## [0.4.0] - 2026-12-24

### Added

- An adapter for open vision models served by vLLM, with GPU time as cost, and the files to start the server. Not run on a GPU yet.
- Recording of practice runs, their export as training examples, and a LoRA training script. No model has been trained yet.
- Comparison runs without the screenshot, without the page text or without the step check, and a table of all setups on the tries they share.
- A check that a trained model resists no fewer attacks and does better on a website it never saw.
- A test that all model adapters turn the same ten recorded pages into valid actions.

## [0.3.0] - 2026-12-23

### Added

- Two more practice portals, child benefit and student aid, and 60 tasks in total. New: repeated sections, file upload, forms on one page and sessions that end in the middle.
- 50 planted attacks of five kinds, with a check whether the agent gave in.
- A detector for text aimed at AI agents. After a hit, every action needs approval.
- An `upload` action, limited to files the user named.
- One command for all tests, a generated results page, and a cause for every failed try.

### Changed

- `evals.runners.run_suite` replaces `evals.runners.de_forms`.

## [0.2.0] - 2026-12-22

### Added

- Three German practice portals with 15 tasks, and a runner that scores the stored records. First score: 15 of 15.
- Approval before every irreversible action, in the terminal: approve, edit or reject.
- Fixed rules that label actions, and a block on sending data during harmless steps.
- An encrypted profile. The model works with placeholders instead of private values.
- Masking of personal data in logs and saved screenshots.
- An audit log of runs, steps and approvals in SQLite or Postgres, and `webpilot purge`.
- SAFETY.md, with the rules, their tests and the open risks.

### Fixed

- Runs that submitted correctly no longer end as failed because the confirmation page is short.

### Changed

- Playwright traces are only saved with `--trace`, because they cannot be masked.
- The page summary says whether a section is open or closed.

## [0.1.0] - 2026-12-22

### Added

- Project setup: Python 3.12 with uv, ruff, mypy strict, pytest, pre-commit, CI, Docker Compose, VS Code settings.
- Typed actions and a Playwright executor that reports problems instead of raising them.
- Page reading from the DOM and the accessibility tree, numbered screenshots, and a page summary with a token budget.
- The agent loop in LangGraph, with a rules-first verifier and caps on steps, time and cost.
- Adapters for Claude and Gemini with typed answers and cost tracking. The key in `.env` decides which one is used.
- The `webpilot` command (`run`, `demo`, `doctor`), with a folder for every run.
- A MiniWoB++ smoke test through BrowserGym. First score: 18 of 20.
- An allowlist that limits every run to local pages.
