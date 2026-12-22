# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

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
