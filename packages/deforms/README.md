# DE-Forms

60 tasks on five made-up German websites: registering an address, car insurance, changing health insurer, child benefit and student aid. An agent gets a goal and a profile, and is scored by what the website stored, not by what the screen shows.

The organisations and people are invented. Everything runs on your own computer.

**This package is not on PyPI yet.** Install it from the repository:

```
git clone https://github.com/dhakshithamohanrao/webpilot.git
cd webpilot
uv build --wheel packages/deforms --out-dir dist
pip install dist/deforms-0.1.0-py3-none-any.whl
```

## Use

```python
from pathlib import Path
from deforms.checkers import check, load_tasks
from deforms.server import serve

for repeat in range(3):
    for task in load_tasks():
        database = Path(f"{task.id}_{repeat}.sqlite")  # a new file for each try
        with serve(task.make_portal(), task.layout(repeat), database, expire_at=task.expire_at) as (
            url,
            records,
        ):
            my_agent(url, task.goal, task.profile, task.paths())
            print(task.id, check(task.expected, records.all()).passed)
```

`python -m deforms.server anmeldung` opens a website to try by hand.

A try is passed if exactly one record was stored and every field in it is right. The layout, the order of the fields and some of the wording change with `repeat`. What makes each website hard is described in the [documentation](https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/de_forms.md).

## Leaderboard

| Agent | Model | Tasks | Passed | 95% interval | Date |
|---|---|---|---|---|---|
| WebPilot 0.2.0 | `gemini-helium` | 15, first version | 15 of 15 | 80% to 100% | 2026-12-22 |

There is no score for all 60 tasks yet. To add one, open a pull request with the raw results. Please state the number of tries per task, and do not train on `bafoeg`: it is kept as the unseen website.

The tasks were written together with WebPilot, which may favour it.

## License

MIT © Dhakshitha Mohan Rao
