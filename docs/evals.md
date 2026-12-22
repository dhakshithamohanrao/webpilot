# Running the evaluations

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
