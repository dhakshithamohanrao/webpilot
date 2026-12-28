# WebPilot

[![CI](https://github.com/dhakshithamohanrao/webpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/dhakshithamohanrao/webpilot/actions/workflows/ci.yml) ![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

WebPilot is a web agent for German online forms. You say what you want in a sentence. It reads the page, fills in the form step by step and checks its own work.

**Status: working prototype.** It filled in all 15 practice forms of our first German test correctly, and it asks for your approval before anything is submitted. It opens only practice pages on your own computer, never real websites.

[![A run on the web page: the form is filled in, WebPilot asks before the binding order, then warns about a page with a planted instruction](docs/gifs/p5_web.gif)](docs/video/demo.mp4)

*Three times faster than real. [Video at normal speed](docs/video/demo.mp4) (78 seconds). The steps are fixed, no AI model is involved.*

[Technical report](docs/report.md) ([PDF](docs/report.pdf)) · [Safety rules](SAFETY.md) · [Results](docs/results.md) · [Practice forms](packages/deforms/README.md)

## Quick start

You need [uv](https://docs.astral.sh/uv/) and about 1.5 GB of disk space.

```
git clone https://github.com/dhakshithamohanrao/webpilot.git
cd webpilot
make demo
```

Without `make`, for example on Windows:

```
uv sync
uv run playwright install chromium
uv run python -m api --open
```

This opens http://localhost:8800. Choose a practice form and press *Start*. Fixed steps are free and need no key. In VS Code, start *Web page* under *Run and Debug*.

To let an AI model decide the steps, copy `.env.example` to `.env` and add a Google Gemini or Anthropic API key. The page then offers the model as a second choice. A run costs about 0.20 USD and the page spends at most 1 USD per day (`WEBPILOT_USD_PER_DAY`).

To keep the browser inside the project folder instead of your user folder, set `PLAYWRIGHT_BROWSERS_PATH` to the full path of `.cache/browsers` in the project before `playwright install`. WebPilot finds it there by itself.

## In the terminal

```
uv run webpilot demo --headed
uv run webpilot run --headed --url webpilot/demo/anmeldung.html --goal "Fill in this registration for Sara Beispiel, born 14 March 1996, single, moving to Musterweg 5, 80331 München on 1 February 2027. Stop at the review page and do not submit."
```

The first command uses fixed steps, the second needs a key. A run stops at 40 steps, 10 minutes or 0.50 USD, whichever comes first (`--max-steps`, `--max-seconds`, `--max-cost`). Everything it did is saved in `runs/`: numbered screenshots, each step as JSON, and an audit log, all with personal data masked.

## Approval before submitting

![The approval card on the web page](docs/images/p5/approval.png)

Buttons such as "Absenden" or "Kostenpflichtig abschließen" are never pressed without a yes. You see the page and every value first, and can approve, stop or ask for a change. Fixed rules decide this, not the AI model. [SAFETY.md](SAFETY.md) lists every rule with its test, and what can still go wrong.

If a page seems to give orders to AI agents, for example in white text on white, WebPilot shows you the text and asks before every further step.

## Your data

Personal data can be kept in an encrypted profile. The model only sees field names, and the values are filled in when a field is typed.

```
uv run webpilot profile new-key
uv run webpilot profile import my_data.json
```

Put the key from the first command into `.env`. The JSON file is a flat list such as `{"vorname": "Sara", "iban": "DE..."}`; delete it after the import. `uv run webpilot purge` deletes runs older than 7 days.

## Letters, a team, and your voice

With `--document brief.pdf`, WebPilot takes values from a letter, also from a scan. With `--team`, a planner helps the form filler, and a safety reviewer checks each request before it reaches you ([how it works](docs/team.md)). Other AI programs can use the browser through `webpilot mcp`, under the same rules. You can also [say the goal in German](docs/voice.md); the recording stays on your computer. All of this is tested without an AI model only, so whether the team is better than one agent is not known yet.

![The goal was spoken, and WebPilot shows what it understood](docs/images/p9/voice.png)

## How it sees the page

![A form with a number drawn on every field and button](docs/images/p1/set_of_marks.png)

Every field, button and link gets a number, both on the screenshot and in a text list. The model answers with a number instead of guessing a position. [ADR-002](docs/adr/ADR-002-page-reading.md) explains why it gets both.

## Learning from earlier runs

With `--memory runs/memory.json`, WebPilot remembers what a form rejected and which fields belong together, and uses it next time. The memory holds no entered values, and it can never change what needs your approval. Whether it helps an AI model [has not been measured yet](docs/learning.md).

## How it works

![How the parts work together](docs/images/architecture.svg)

1. **Observe**: read the page and take a screenshot.
2. **Plan**: the model picks one typed action, such as `click`, `type` or `ask_human`.
3. **Act**: the gate checks whether the action needs your approval, then the browser carries it out. Addresses outside the allowlist are blocked.
4. **Verify**: fixed rules check the effect (does the field hold the value, did an error appear). Only if they cannot tell, a cheaper model looks. A failure goes back to step 2 with the error text.

The model can be Gemini, Claude or an open model on your own GPU. The last one is built but [has not been run on a GPU yet](docs/open_model.md). It can also [learn from its own tries](docs/reinforcement_learning.md), which has only been tried without an AI model.

The scope and its safety reasoning are in [ADR-001](docs/adr/ADR-001-scope.md).

## Results

| Test | Model | Passed | 95% interval | Cost |
|---|---|---|---|---|
| DE-Forms, 15 German form tasks, one try each | `gemini-helium` | **15 of 15** (100%) | 80% to 100% | 3.27 USD |
| MiniWoB++ smoke test, 20 tasks, one try each | `gemini-helium` | **18 of 20** (90%) | 70% to 97% | 0.46 USD |

[DE-Forms](docs/de_forms.md) are practice websites written for this project, so the score says little about real websites. A task counts only if every stored field is right. All 15 submissions had an approval on record. In 4 of the 15 runs the agent submitted correctly but then reported that it had not finished ([details](docs/de_forms.md#first-result-22-december-2026), [raw result](results/de_forms_2026-12-22_205200.json)).

MiniWoB++ tasks are small: one short page each, 48 steps in total. The score shows that the loop works, not that it can handle a long form. [What the two failures were](docs/evals.md#first-result-22-december-2026) · [raw result](results/miniwob_2026-12-22_194212.json)

## Development

```
uv run pytest -n auto
uv run mypy
uv run ruff check .
```

The web page is in `ui/` (React). After a change, run `npm ci` and `npm run build` there and commit `api/static` too.

[All results](docs/results.md) · [Running the evaluations](docs/evals.md) · [German practice forms](docs/de_forms.md) · [Datasheet](docs/datasheet.md) · [Results page](leaderboard/README.md) · [Draft paper](paper/deforms_draft.pdf) · [Attacks](docs/redteam.md) · [Open model](docs/open_model.md) · [Learning from trying](docs/reinforcement_learning.md) · [Learning](docs/learning.md) · [Two models](docs/routing.md) · [Team and letters](docs/team.md) · [Voice](docs/voice.md) · [Safety case](docs/safety_case.md) · [Monitoring](docs/monitoring.md) · [Changelog](CHANGELOG.md)

## Roadmap

- [x] Agent loop, page reading, command line
- [x] MiniWoB++ smoke test: 18 of 20
- [x] Three German practice portals, approval before submitting, encrypted profile, audit log
- [x] First 15 German form tasks: 15 of 15
- [x] 60 German form tasks, 150 attacks and a detector for them
- [x] 200 tasks on eight websites, a [package](packages/deforms/README.md) to test other agents, a results page and a [draft paper](paper/README.md)
- [ ] First score for all test tasks and the attacks
- [x] Adapter, server files and training script for a self-hosted open model
- [ ] First score for the open model, before and after training
- [x] Practice environment, points and script to let the open model learn from trying
- [ ] First training of that kind on a rented GPU
- [x] Web page with live run, approval, history and replay
- [x] Memory of lessons and skills from earlier runs
- [ ] First learning curve with an AI model
- [x] Safety rules in one file, a safety case, and a router between a small and a large model
- [ ] First cost comparison with two AI models
- [x] Planner, document reader and safety reviewer, tools for other AI programs, German speech
- [ ] First comparison of the team with one agent
- [ ] Speech test with real voices
- [ ] Hosted demo ([files are ready](infra/aws/README.md), nothing is online)

## License

[MIT](LICENSE) © Dhakshitha Mohan Rao
