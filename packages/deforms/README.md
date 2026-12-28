# DE-Forms

200 tasks on eight made-up German websites: registering an address, car insurance, changing health insurer, child benefit, student aid, moving house (broadcasting fee), registering as a job seeker, and a household insurance claim. An agent gets a goal and a profile. It is scored by what the website stored, not by what the screen shows.

The organisations and people are invented. Everything runs on your own computer.

**This package is not on PyPI.** Install it from the repository:

```
git clone https://github.com/dhakshithamohanrao/webpilot.git
cd webpilot
uv build --wheel packages/deforms --out-dir dist
pip install dist/deforms-2.0.0rc1-py3-none-any.whl
```

## Test your agent

```
python -m deforms.run --out my_agent.jsonl -- my_agent --headless
```

This starts your command once for each of the 152 test tasks. Its last argument is the path of a JSON file:

```json
{"url": "http://127.0.0.1:50123", "goal": "Melde meine neue Wohnung an: ...", "profile": {"vorname": "Clara", "iban": "DE.."}, "files": ["C:/.../immatrikulation.pdf"]}
```

Your agent fills in and sends the form at that address, then exits. If it knows its steps and cost, it prints them as its last line: `{"steps": 21, "cost_usd": 0.04}`. Started again, the test goes on where it stopped.

| Option | Effect |
|---|---|
| `--split development` | the 48 tasks for building and tuning |
| `--only kfz_13 hausrat_02` | only these tasks |
| `--repeats 3` | three tries each, with other layouts |
| `--timeout 900` | seconds per try |

`python -m deforms.run --out no_ai.jsonl -- python -m deforms.baseline` runs an example without AI. It copies the profile and guesses the rest, which takes about 5 minutes and gets no form right.

`python -m deforms.server hausrat` opens a website to try by hand. [example.py](example.py) shows the same from Python.

## Rules

- A try passes if exactly one record was stored and every field in it is right.
- Build and tune only on the development tasks. The answers of the test tasks are public, so please say so if your agent or model has seen them.
- `deforms.hidden` makes new tasks from a secret, for a test whose answers nobody has seen. It is not hosted anywhere.

[About the tasks and how to add a result](https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/de_forms.md) · [Datasheet](https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/datasheet.md)

The tasks were written together with the agent WebPilot, which may favour it.

## License

MIT © Dhakshitha Mohan Rao
