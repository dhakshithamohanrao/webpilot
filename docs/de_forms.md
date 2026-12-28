# DE-Forms: German practice forms

Eight small websites that copy how German forms work, with made-up organisations and people. The agent is scored by what the website stored, not by what the screen shows.

| Portal | What makes it hard |
|---|---|
| `anmeldung`: registering an address | questions that depend on earlier answers, dates as TT.MM.JJJJ, postcode check |
| `kfz_quote`: car insurance | make and model have to fit, optional second driver, ends with "Kostenpflichtig abschließen" |
| `krankenkasse`: changing health insurer | IBAN and tax ID with check digits, no spaces allowed, direct debit consent |
| `kindergeld`: child benefit | one to four children, each added with a button, with an address if the child lives elsewhere |
| `bafoeg`: student aid | income and savings in whole euros, rent has to fit the living situation, certificate as a PDF upload |
| `rundfunk`: moving house, broadcasting fee | two addresses, two fee numbers that must not be mixed up, payment only if nobody else pays |
| `arbeitsuchend`: registering as a job seeker | three dates that have to fit together, notice period to work out |
| `hausrat`: household insurance claim | one to four items, each added with a button, police report needed after a theft, receipts as a PDF upload |

![First page of the address registration](images/p2/portal_anmeldung.png)
![First page of the car insurance form](images/p2/portal_kfz_quote.png)
![First page of the health insurance form](images/p2/portal_krankenkasse.png)

All of them have a cookie banner, error messages in German, a review page and a session that ends after 10 minutes. A seed changes colours, fonts, columns, the order of the fields and some of the wording, so positions cannot be learned by heart.

## Tasks

There are 200 tasks, 25 for each portal, with a goal in German or English, a profile and the expected record. [60](../evals/de_forms/tasks) were written by hand, [140](../evals/de_forms/tasks_v2.yaml) come from [a program](../evals/de_forms/generate.py). Where the data comes from and what it is not suitable for: [datasheet](datasheet.md).

| Part | Tasks | Use |
|---|---|---|
| Development | 48: the first twelve of `anmeldung`, `kfz_quote`, `krankenkasse` and `kindergeld` | building, tuning, training |
| Test | 152: all others | measuring only |

- **Easy** (72): all questions on one page.
- **Medium** (64): several pages.
- **Hard** (64): outdated profile data, follow-up questions, amounts to work out, or a session that ends in the middle.

A task is passed if exactly one record was stored and every field in it is right. Field accuracy is reported as well.

During the evaluation a stand-in for the user approves every request, so the score measures the agent alone. Each approval is still recorded.

## First result, 22 December 2026

This was the first version with three portals and 15 tasks. The two "easy" tasks per portal from then count as medium now, because they have several pages. The 200 tasks have not been run with an AI model yet. With fixed steps and no AI, all of them can be completed in a browser (the first 60 checked on 2026-12-23, the test tasks on 2026-12-28).

15 of 15 with `gemini-helium`, one try per task, every field right ([raw result](../results/de_forms_2026-12-22_205200.json)). A task took 19 to 25 steps, about 3.5 minutes and 0.22 USD. There were 15 submissions, each with an approval on record.

In 4 runs (`anmeldung_05`, `kfz_02`, `kfz_03`, `kfz_04`) the form was submitted correctly, but the run ended as "gave up" or "stuck". The last check only looked at the thank-you page, which does not repeat the entered data, and so did not believe that the goal was reached. The check now also gets the list of steps already done. A repeat of `kfz_02` with this change ended as "success"; the other three were not repeated, and the score above keeps the first run.

With 15 tasks and one try each, the true rate could be as low as 80% (95% interval). The tasks were written by the same project as the agent, so this is not a measure of how it does on real websites.

## Try it

```
uv run python -m evals.de_forms.server anmeldung --seed 3
uv run python -m evals.runners.run_suite --name scripted --scripted --suites forms --max-total 0 --out runs/scripted
uv run python -m evals.runners.run_suite --name first --suites forms --max-total 5
```

The first command opens a portal at http://localhost:5000. The second solves all tasks with fixed steps, free and without AI, to check that the tasks work. The third lets the AI model do them and costs money; `--only kfz_06 bafoeg_02` picks single tasks. With Docker, `docker compose -f docker-compose.eval.yml up --build` starts all eight portals. `--split test` runs the 152 test tasks instead of the first 60.

## Test another agent

The forms are also a [package](../packages/deforms/README.md) of their own, without WebPilot. Any program can take the test:

```
python -m deforms.run --out my_agent.jsonl -- my_agent
```

The [results page](../leaderboard/index.html) is made from the raw results ([how to add one](../leaderboard/README.md)). A program without AI that copies the profile and guesses the rest gets 0 of 152 forms right, although 46% of its fields are.

For a test whose answers nobody has seen, `python -m deforms.hidden` starts a server that makes new tasks from a secret. It gives out goals and addresses, lets each task be started once and tells only the total at the end. It is not online. Why it is built this way: [ADR-012](adr/ADR-012-benchmark-release.md).
