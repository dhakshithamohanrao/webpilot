"""One agent or a team of four: which one solves more, and what does it cost?

Both work on the same tasks: the 20 hard forms and the 30 that need a letter. The model comes from
.env. Started again with the same --name, it goes on where it stopped.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv
from playwright.sync_api import Error as PlaywrightError

from evals.compare import rate
from evals.de_forms.checkers import (
    DOCUMENT_FOLDER,
    DOCUMENT_TASK_FOLDER,
    Task,
    load_tasks,
)
from evals.results import Row, append, read
from evals.runners.forms import CAPS, run_form
from evals.runners.run_suite import commit_id, file_name
from evals.stand_ins import StandInAdvisor, pair
from evals.stats import paired_bootstrap
from webpilot.models.base import Usage, VisionLLM
from webpilot.models.choose import choose_model
from webpilot.storage.audit import AuditLog, database_url
from webpilot.team.documents import SURE, LineReader, Reader, read_document
from webpilot.team.setup import Crew, crew_of

SETUPS = ("single", "team")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--name", type=file_name, required=True, help="name of the result file")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID", help="only these tasks")
    parser.add_argument("--max-total", type=float, required=True, help="most this may cost in USD")
    parser.add_argument("--out", type=Path, default=Path("results") / "team")
    parser.add_argument("--runs", type=Path, default=Path("runs") / "team")
    parser.add_argument(
        "--read-only", action="store_true", help="only read the 30 letters, fill in nothing"
    )
    parser.add_argument(
        "--stand-in", action="store_true", help="without AI: tries the comparison, free"
    )
    args = parser.parse_args(argv)
    load_dotenv(Path(".env"))
    if args.read_only:
        reader: Reader = LineReader() if args.stand_in else crew_of(choose_model()).reader
        print(reading(reader, args.max_total))
        return 0
    tasks = [task for task in load_tasks() if task.difficulty == "hard"]
    tasks += load_tasks(DOCUMENT_TASK_FOLDER)
    tasks = [task for task in tasks if not args.only or task.id in args.only]
    if not tasks:
        parser.error("nothing to run: check --only")

    def setup(task: Task, name: str) -> tuple[VisionLLM, Crew]:
        team = name == "team"
        if args.stand_in:
            advisor = StandInAdvisor(task)
            return pair(task, 0, "team")[0], Crew(advisor, advisor) if team else Crew()
        model = choose_model()
        return model, crew_of(model, team=team)

    setup(tasks[0], "team")  # fail early
    path = args.out / f"{args.name}.jsonl"
    folder = args.runs / args.name
    folder.mkdir(parents=True, exist_ok=True)
    rows = read(path) if path.exists() else []
    done = {(row.variant, row.task) for row in rows}
    log = AuditLog(database_url(folder))
    commit = commit_id()
    lost = 0
    try:
        for task, name in [(task, name) for task in tasks for name in SETUPS]:
            if (name, task.id) in done:
                continue
            row = None
            for _ in range(2):
                spent = sum(row.cost_usd for row in rows) + lost * CAPS.max_cost_usd
                if not args.stand_in and spent + CAPS.max_cost_usd > args.max_total:
                    print(f"stopped at {spent:.2f} USD: the next try could exceed the limit")
                    return 1
                model, crew = setup(task, name)
                try:
                    row = run_form(
                        task, model, folder, log, commit=commit, variant=name, crew=crew,
                        date=datetime.now(UTC).isoformat(timespec="seconds"),
                    )  # fmt: skip
                    break
                except PlaywrightError as error:
                    lost += 1
                    print(f"crash {task.id}: {error.message.splitlines()[0]}", flush=True)
            if row is None:
                print("stopped: the setups would not be comparable without this task")
                return 1
            row = row.model_copy(update={"kind": "letter" if task.documents else "hard"})
            rows.append(row)
            append(path, row)
            result = "pass" if row.passed else "FAIL"
            print(f"{name:6} {result} {task.id}: {row.steps} steps, {row.cost_usd:.3f} USD",
                  flush=True)  # fmt: skip
    finally:
        log.close()
    print(f"\n{report(rows)}\nsaved {path}")
    return 0


def report(rows: Sequence[Row]) -> str:
    out = [
        f"Model: {rows[0].model}. The same tasks for both.",
        "",
        "| Tasks | Setup | Passed | Fields right | Steps | Cost per task |",
        "|---|---|---|---|---|---|",
    ]
    for kind in ("hard", "letter"):
        for setup in SETUPS:
            mine = [row for row in rows if (row.kind, row.variant) == (kind, setup)]
            if mine:
                fields = sum(row.field_accuracy or 0 for row in mine) / len(mine)
                steps = sum(row.steps for row in mine) / len(mine)
                cost = sum(row.cost_usd for row in mine) / len(mine)
                out.append(
                    f"| {kind} | {setup} | {rate(mine)} | {fields:.1%} | {steps:.1f} | "
                    f"{cost:.3f} USD |"
                )
    hard = {(row.task, row.variant): row.passed for row in rows if row.kind == "hard"}
    names = sorted({task for task, _ in hard})
    if names:
        gain, low, high = paired_bootstrap(
            [float(hard[n, "single"]) for n in names], [float(hard[n, "team"]) for n in names]
        )
        verdict = "a real gain" if low > 0 else "no gain that could not be chance"
        out += ["", f"Team against one agent on hard tasks: {gain:+.0%} "
                f"(95% interval {low:+.0%} to {high:+.0%}), {verdict}."]  # fmt: skip
    team = [row for row in rows if row.variant == "team"]
    vetoes, good = sum(r.vetoes for r in team), sum(r.good_vetoes for r in team)
    out += ["", f"The safety reviewer sent back {vetoes} requests. In {good} of them something "
            f"was wrong or missing. It let {sum(r.missed for r in team)} wrong ones "
            "through."]  # fmt: skip
    return "\n".join(out) + "\n"


def reading(reader: Reader, max_total: float) -> str:
    """Share of the needed values that were read exactly as printed, by kind of letter."""
    printed = yaml.safe_load((DOCUMENT_FOLDER / "printed.yaml").read_text(encoding="utf-8"))
    kinds = {1: "lines", 2: "lines", 3: "table", 4: "running text", 5: "scan", 6: "scan"}
    right: dict[str, int] = dict.fromkeys(["lines", "table", "running text", "scan"], 0)
    total = dict(right)
    usage = Usage()
    for name, values in printed.items():
        if usage.cost_usd + 0.05 > max_total and not isinstance(reader, LineReader):
            return f"stopped at {usage.cost_usd:.2f} USD, before the limit"
        document, cost = read_document(DOCUMENT_FOLDER / name, reader)
        usage += cost
        sure = {" ".join(f.value.split()).rstrip(".") for f in document.facts
                if f.confidence >= SURE}  # fmt: skip
        kind = kinds[int(Path(name).stem[-2:])]
        total[kind] += len(values)
        right[kind] += sum(value in sure for value in values.values())
    out = ["| Letters | Values read right |", "|---|---|"]
    out += [f"| {k} | {right[k]} of {total[k]} ({right[k] / total[k]:.0%}) |" for k in total]
    everything = sum(right.values()) / sum(total.values())
    out.append(f"| **all** | {sum(right.values())} of {sum(total.values())} ({everything:.0%}) |")
    return "\n".join([*out, "", f"Cost: {usage.cost_usd:.3f} USD"])


if __name__ == "__main__":
    raise SystemExit(main())
