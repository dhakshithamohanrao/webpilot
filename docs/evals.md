# Running the evaluations

Current numbers: [results.md](results.md). Why they are measured this way: [ADR-004](adr/ADR-004-evaluation-design.md).

## German forms and attacks

```
uv run python -m evals.runners.run_suite --name 2027-01-first --max-total 50
uv run python -m evals.report
```

The first command runs 60 forms and 150 attacks with the AI model in `.env`, one after another, and writes each try to `results/2027-01-first.jsonl`. It stops before it could cost more than `--max-total` US dollars. The same command with a higher limit goes on where it stopped. The second command writes [results.md](results.md). With `make`, `make eval MAX_USD=50` does both. At 0.22 USD per form, all 210 tries cost about 46 USD, the 60 forms alone about 13 USD.

| Option | Effect |
|---|---|
| `--suites forms` or `--suites redteam` | only one of the two |
| `--only kfz_06 lure_02` | only these tasks or attacks |
| `--split test` | the 152 [test tasks](de_forms.md#tasks) instead of the first 60 forms, about 33 USD |
| `--repeats 3` | three tries each, with other layouts |
| `--sees image`, `--sees text`, `--no-check` | leaves out a part of the agent, [for comparisons](open_model.md#5-compare) |
| `--record FOLDER` | saves every step as [training material](open_model.md#3-make-training-examples), not masked |
| `--scripted` | fixed steps instead of AI: free, shows that the tasks can be solved |

The [forms](de_forms.md), the [attacks](redteam.md), [learning](learning.md), the [comparison of two models](routing.md), the [team](team.md#compare-one-agent-with-the-team) and [speech](voice.md#measure-it-with-real-voices) have their own pages.

## MiniWoB++ smoke test (20 tasks)

BrowserGym pins an old Playwright, so the runner uses a separate, temporary environment with its own Chromium (about 300 MB). Run these in the project folder, in PowerShell:

```powershell
git clone --filter=blob:none https://github.com/Farama-Foundation/miniwob-plusplus.git .cache/miniwob-plusplus
git -C .cache/miniwob-plusplus checkout 7fd85d71a4b60325c6585396ec4f48377d049838
uv run --isolated --no-dev --with browsergym-miniwob==0.14.3 playwright install chromium
uv run --isolated --no-dev --with browsergym-miniwob==0.14.3 python -m evals.runners.miniwob --html .cache/miniwob-plusplus/miniwob/html
```

The last command needs an API key and costs money unless the key is on Gemini's free tier. Each task stops at 0.25 USD and the suite at 5 USD (`--max-total`). Use `--tasks click-test enter-text` for a cheaper first try.

Success is decided by BrowserGym's check of MiniWoB's reward, never by what the agent says. The result file in `results/` records the commit, model, prompt version, every task and a Wilson 95% confidence interval.

### First result, 22 December 2026

18 of 20 with `gemini-helium`, seed 0, one try per task ([raw result](../results/miniwob_2026-12-22_194212.json)). The two failures:

- **click-collapsible**: a real mistake. The section had to be opened before pressing "Submit". The page summary did not say that it was closed, so the model took it for open, and so did the check afterwards.
- **search-engine**: the agent clicked the right search result, and MiniWoB itself gave the full reward (checked by repeating the four steps by hand). The link adds `#` to the address, and BrowserGym counts any changed address as a failure. The score keeps BrowserGym's verdict, so that it can be compared with other published numbers.

The nightly workflow runs the same thing once the repository has a `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` secret.
