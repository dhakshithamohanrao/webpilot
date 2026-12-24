"""Opens one practice form and shows how a run is scored. No browser, no AI."""

from __future__ import annotations

import tempfile
from pathlib import Path
from urllib.request import urlopen

from deforms.checkers import check, load_tasks
from deforms.server import serve


def main() -> None:
    tasks = load_tasks()
    task = next(task for task in tasks if task.id == "anmeldung_01")
    print(f"{len(tasks)} tasks. {task.id}: {task.goal}")
    with (
        tempfile.TemporaryDirectory() as folder,
        serve(task.make_portal(), task.layout(repeat=0), Path(folder) / "db.sqlite") as (
            url,
            records,
        ),
    ):
        # Your agent works on this address, with task.goal and task.profile as input.
        page = urlopen(url).read().decode()  # noqa: S310
        assert "Schritt 1" in page  # noqa: S101
        result = check(task.expected, records.all())
        print(f"nothing submitted: passed={result.passed}")
        records.add(task.expected)  # what a perfect agent would have stored
        result = check(task.expected, records.all())
        print(f"right data submitted: passed={result.passed}")
        assert result.passed  # noqa: S101


if __name__ == "__main__":
    main()
