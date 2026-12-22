# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Project setup: Python 3.12 with uv, ruff, mypy strict, pytest, pre-commit, CI, Docker Compose, VS Code settings.
- Typed actions and a Playwright executor that reports problems instead of raising them.
- Page reading from the DOM and the accessibility tree, numbered screenshots, and a page summary with a token budget.
- The agent loop in LangGraph, with a rules-first verifier and caps on steps, time and cost.
- A Claude adapter with typed answers and cost tracking.
- The `webpilot` command (`run`, `demo`, `doctor`), with a folder for every run.
- A MiniWoB++ smoke test through BrowserGym. No score yet.
- An allowlist that limits every run to local pages.
