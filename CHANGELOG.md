# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Three German practice portals with 15 tasks, and a runner that scores the stored records. No AI score yet.
- Approval before every irreversible action, in the terminal: approve, edit or reject.
- Fixed rules that label actions, and a block on sending data during harmless steps.
- An encrypted profile. The model works with placeholders instead of private values.
- Masking of personal data in logs and saved screenshots.
- An audit log of runs, steps and approvals in SQLite or Postgres, and `webpilot purge`.
- SAFETY.md, with the rules, their tests and the open risks.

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
