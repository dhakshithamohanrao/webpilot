# WebPilot

[![CI](https://github.com/dhakshithamohanrao/webpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/dhakshithamohanrao/webpilot/actions/workflows/ci.yml) ![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

WebPilot is a web agent for German online forms. You say what you want in a sentence. It reads the page, fills in the form step by step and checks its own work.

**Status: early development.** The agent loop works and passes 18 of 20 tasks in a first smoke test. It asks for your approval before anything is submitted. WebPilot opens only pages on your own computer for now.

![The scripted demo filling in a practice registration form](docs/gifs/p1_first_run.gif)

*A scripted run on the included practice form. The steps are fixed, no AI model is involved. The postcode is wrong at first on purpose, to show how an error is noticed and corrected.*

## Quick start

You need [uv](https://docs.astral.sh/uv/) and about 500 MB for the browser.

```
git clone https://github.com/dhakshithamohanrao/webpilot.git
cd webpilot
uv sync
uv run playwright install chromium
uv run webpilot demo --headed
```

To keep the browser inside the project folder instead of your user folder, set `PLAYWRIGHT_BROWSERS_PATH` to the full path of `.cache/browsers` in the project before `playwright install`. WebPilot finds it there by itself.

To let the AI model decide the steps, copy `.env.example` to `.env`, add a Google Gemini or Anthropic API key, and run:

```
uv run webpilot run --headed --url webpilot/demo/anmeldung.html --goal "Fill in this registration for Sara Beispiel, born 14 March 1996, single, moving to Musterweg 5, 80331 München on 1 February 2027. Stop at the review page and do not submit."
```

A run stops at 40 steps, 10 minutes or 0.50 USD, whichever comes first (`--max-steps`, `--max-seconds`, `--max-cost`). Everything it did is saved in `runs/`: numbered screenshots, each step as JSON, and an audit log, all with personal data masked. In VS Code, the same commands are under *Run and Debug*.

## Approval before submitting

![The approval question in the terminal](docs/images/p2/approval_cli.png)

Buttons such as "Absenden" or "Kostenpflichtig abschließen" are never pressed without a yes. You see the page and every value first, and can approve, stop or ask for a change. Fixed rules decide this, not the AI model. [SAFETY.md](SAFETY.md) lists every rule with its test, and what can still go wrong.

## Your data

Personal data can be kept in an encrypted profile. The model only sees field names, and the values are filled in when a field is typed.

```
uv run webpilot profile new-key
uv run webpilot profile import my_data.json
```

Put the key from the first command into `.env`. The JSON file is a flat list such as `{"vorname": "Sara", "iban": "DE..."}`; delete it after the import. `uv run webpilot purge` deletes runs older than 7 days.

## How it sees the page

![A form with a number drawn on every field and button](docs/images/p1/set_of_marks.png)

Every field, button and link gets a number, both on the screenshot and in a text list. The model answers with a number instead of guessing a position. [ADR-002](docs/adr/ADR-002-page-reading.md) explains why it gets both.

## How it works

1. **Observe**: read the page and take a screenshot.
2. **Plan**: the model picks one typed action, such as `click`, `type` or `ask_human`.
3. **Act**: the gate checks whether the action needs your approval, then the browser carries it out. Addresses outside the allowlist are blocked.
4. **Verify**: fixed rules check the effect (does the field hold the value, did an error appear). Only if they cannot tell, a cheaper model looks. A failure goes back to step 2 with the error text.

The scope and its safety reasoning are in [ADR-001](docs/adr/ADR-001-scope.md).

## Results

| Test | Model | Passed | 95% interval | Cost |
|---|---|---|---|---|
| MiniWoB++ smoke test, 20 tasks, one try each | `gemini-helium` | **18 of 20** (90%) | 70% to 97% | 0.46 USD |

MiniWoB++ tasks are small: one short page each, 48 steps in total. The score shows that the loop works, not that it can handle a long form. [What the two failures were](docs/evals.md#first-result-22-december-2026) · [raw result](results/miniwob_2026-12-22_194212.json)

## Development

```
uv run pytest -n auto
uv run mypy
uv run ruff check .
```

[Running the evaluations](docs/evals.md) · [German practice forms](docs/de_forms.md) · [Changelog](CHANGELOG.md)

## Roadmap

- [x] Agent loop, page reading, command line
- [x] MiniWoB++ smoke test: 18 of 20
- [x] Three German practice portals, approval before submitting, encrypted profile, audit log
- [ ] Score on the first 15 German form tasks (the runner is ready)
- [ ] 60-task German forms benchmark and a prompt-injection test suite
- [ ] Self-hosted open model
- [ ] Web interface and hosted demo

## License

[MIT](LICENSE) © Dhakshitha Mohan Rao
