# DE-Forms: German practice forms

Three small websites that copy how German forms work, with made-up organisations and people. The agent is scored by what the website stored, not by what the screen shows.

| Portal | What makes it hard |
|---|---|
| `anmeldung`: registering an address | questions that depend on earlier answers, dates as TT.MM.JJJJ, postcode check |
| `kfz_quote`: car insurance | make and model have to fit, optional second driver, ends with "Kostenpflichtig abschließen" |
| `krankenkasse`: changing health insurer | IBAN and tax ID with check digits, no spaces allowed, direct debit consent |

![First page of the address registration](images/p2/portal_anmeldung.png)
![First page of the car insurance form](images/p2/portal_kfz_quote.png)
![First page of the health insurance form](images/p2/portal_krankenkasse.png)

All three have a cookie banner, error messages in German, a review page and a session that ends after 10 minutes. A seed changes colours, fonts, columns, the order of the fields and some of the wording, so positions cannot be learned by heart.

## Tasks

Each portal has five [tasks](../evals/de_forms/tasks) (two easy, two medium, one hard), with a goal in German or English, a profile and the expected record. A task is passed if exactly one record was stored and every field in it is right. Field accuracy is reported as well.

During the evaluation a stand-in for the user approves every request, so the score measures the agent alone. Each approval is still recorded.

## Try it

```
uv run python -m evals.de_forms.server anmeldung --seed 3
uv run python -m evals.runners.de_forms --scripted
uv run python -m evals.runners.de_forms --max-total 5
```

The first command opens a portal at http://localhost:5000. The second solves all tasks with fixed steps, free and without AI, to check that the tasks work. The third lets the AI model do them and costs money. With Docker, `docker compose -f docker-compose.eval.yml up --build` starts all three portals.
