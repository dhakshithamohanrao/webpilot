"""How much money does the router save, and what does it cost in accuracy?

1. The small model works on the training forms alone, and an answer key judges each of its steps.
2. The learned router is trained on that.
3. Small only, large only, rules and learned router work on the same test forms.

Set up two models in .env first, see docs/routing.md. Started again with the same --name, it goes
on where it stopped.
"""

from __future__ import annotations

import argparse
import html
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import Error as PlaywrightError

from evals.answer_key import AnswerKey
from evals.compare import rate
from evals.de_forms.checkers import Task, load_tasks
from evals.learning_curve import split
from evals.results import Row, append, read
from evals.runners.forms import CAPS, run_form
from evals.runners.run_suite import commit_id, file_name
from evals.stand_ins import pair
from evals.stats import wilson
from webpilot.memory.experience import Experience
from webpilot.models.base import Proposal, Usage, Verdict, VisionLLM
from webpilot.models.choose import choose_model
from webpilot.models.router import (
    Example,
    Learned,
    Router,
    Watcher,
    load_examples,
    save_examples,
    train,
)
from webpilot.perception.page_state import PageState
from webpilot.storage.audit import AuditLog, database_url

SETUPS = ("small only", "rules", "learned", "large only")
TRAINING = "training"


class Judged:
    """Passes everything on to the small model and notes which of its steps were right."""

    def __init__(self, model: VisionLLM, key: AnswerKey) -> None:
        self.name = model.name
        self._model = model
        self._key = key
        self._watcher = Watcher()
        self.examples: list[Example] = []

    def propose_action(
        self,
        goal: str,
        page_state: PageState,
        image: bytes,
        history: list[str],
        *,
        timeout_s: float,
        experience: Experience | None = None,
    ) -> tuple[Proposal, Usage]:
        signals = self._watcher.look(page_state, history)
        proposal, usage = self._model.propose_action(
            goal, page_state, image, history, timeout_s=timeout_s, experience=experience
        )
        signals = signals.model_copy(update={"confidence": proposal.confidence})
        wrong = not self._key.right(proposal.action, page_state)
        self.examples.append(Example(signals=signals, wrong=wrong))
        return proposal, usage

    def check(
        self, expectation: str, page_state: PageState, image: bytes, *, timeout_s: float
    ) -> tuple[Verdict, Usage]:
        return self._model.check(expectation, page_state, image, timeout_s=timeout_s)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--name", type=file_name, required=True, help="name of the result file")
    parser.add_argument(
        "--per-level", type=int, choices=[1, 2], default=2, help="forms per website and level"
    )
    parser.add_argument(
        "--missed", type=float, choices=[0.05, 0.1, 0.2, 0.3], default=0.05,
        help="share of the wrong training steps that the learned router may let through",
    )  # fmt: skip
    parser.add_argument("--max-total", type=float, required=True, help="most this may cost in USD")
    parser.add_argument("--out", type=Path, default=Path("results") / "routing")
    parser.add_argument("--runs", type=Path, default=Path("runs") / "routing")
    parser.add_argument("--only", nargs="+", default=[], metavar="ID", help="only these forms")
    parser.add_argument(
        "--stand-in", action="store_true", help="two stand-ins without AI: tries the router, free"
    )
    args = parser.parse_args(argv)
    training, test = (
        [task for task in half if not args.only or task.id in args.only]
        for half in split(load_tasks(), args.per_level)
    )
    if not (training and test):
        parser.error("training and test forms are both needed: check --only")
    load_dotenv(Path(".env"))

    def models(task: Task, setup: str) -> tuple[VisionLLM, VisionLLM]:
        if args.stand_in:
            return pair(task, 0, setup)
        both = choose_model()
        if not isinstance(both, Router):
            parser.error("set up two models first: WEBPILOT_ROUTER in .env")
        return both.small, both.large

    models(test[0], SETUPS[0])  # fail early
    path = args.out / f"{args.name}.jsonl"
    folder = args.runs / args.name
    folder.mkdir(parents=True, exist_ok=True)
    steps_file, router_file = folder / "steps.jsonl", folder / "router.json"
    rows = read(path) if path.exists() else []
    done = {(row.variant, row.task) for row in rows}
    jobs = [(TRAINING, task) for task in training]
    jobs += [(setup, task) for task in test for setup in SETUPS]
    log = AuditLog(database_url(folder))
    commit = commit_id()
    lost = 0
    learned: Learned | None = None
    try:
        for setup, task in jobs:
            if (setup, task.id) in done:
                continue
            if setup != TRAINING and learned is None:
                learned = train(load_examples(steps_file), args.missed)
                router_file.write_text(learned.model_dump_json(indent=1) + "\n", encoding="utf-8")
            row = None
            for _ in range(2):
                spent = sum(row.cost_usd for row in rows) + lost * CAPS.max_cost_usd
                if not args.stand_in and spent + CAPS.max_cost_usd > args.max_total:
                    print(f"stopped at {spent:.2f} USD: the next try could exceed the limit")
                    return 1
                small, large = models(task, setup)
                judged = Judged(small, AnswerKey(task))
                model: VisionLLM = judged
                if setup == "small only":
                    model = small
                elif setup == "large only":
                    model = large
                elif setup == "rules":
                    model = Router(small, large)
                elif learned:
                    model = Router(small, large, learned)
                try:
                    row = run_form(
                        task, model, folder, log, commit=commit, variant=setup,
                        date=datetime.now(UTC).isoformat(timespec="seconds"),
                    )  # fmt: skip
                    break
                except PlaywrightError as error:
                    lost += 1
                    print(f"crash {task.id}: {error.message.splitlines()[0]}", flush=True)
            if row is None:
                print("stopped: the setups would not be comparable without this form")
                return 1
            if setup == TRAINING:
                save_examples(steps_file, judged.examples)
            row = row.model_copy(update={"split": "train" if setup == TRAINING else "test"})
            rows.append(row)
            append(path, row)
            result = "pass" if row.passed else "FAIL"
            print(f"{setup:10} {result} {task.id}: {row.steps} steps, {row.cost_usd:.3f} USD",
                  flush=True)  # fmt: skip
    finally:
        log.close()
    page, chart = report(rows)
    (folder / "routing.md").write_text(page, encoding="utf-8", newline="\n")
    (folder / "routing.svg").write_text(chart, encoding="utf-8", newline="\n")
    print(f"\n{page}\nsaved {folder / 'routing.md'}, {router_file} and {path}")
    return 0


def report(rows: Sequence[Row]) -> tuple[str, str]:
    tries = {s: [r for r in rows if r.variant == s and r.split == "test"] for s in SETUPS}
    cost = {s: sum(r.cost_usd for r in mine) / len(mine) for s, mine in tries.items()}
    passed = {s: sum(r.passed for r in mine) / len(mine) for s, mine in tries.items()}
    out = [
        f"Models: {tries['rules'][0].model}. {len(tries['rules'])} test forms, the same for all.",
        "",
        "| Setup | Passed | Cost per form | Share of the cost of large only |",
        "|---|---|---|---|",
    ]
    for setup in SETUPS:
        share = cost[setup] / (cost["large only"] or 1)
        out.append(f"| {setup} | {rate(tries[setup])} | {cost[setup]:.3f} USD | {share:.0%} |")
    close = passed["learned"] >= passed["large only"] - 0.02
    cheap = cost["learned"] < 0.4 * cost["large only"]
    out += [
        "",
        "Goal for the learned router: at most 2 points behind large only "
        f"({'reached' if close else 'missed'}), for less than 40% of its cost "
        f"({'reached' if cheap else 'missed'}).",
    ]
    return "\n".join(out) + "\n", _chart(tries, cost, tries["rules"][0].model)


def _chart(tries: dict[str, list[Row]], cost: dict[str, float], model: str) -> str:
    most = max(cost.values()) * 1.25 or 1
    left, width, top, height = 60, 560, 50, 220

    def y(share: float) -> float:
        return top + height * (1 - share)

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 660 330" role="img" '
        'font-family="system-ui, sans-serif" font-size="13" fill="#1f2937">',
        f"<title>Success and cost with {html.escape(model)}</title>",
        '<rect width="660" height="330" fill="#ffffff"/>',
        f'<text x="{left}" y="24" font-weight="600">Forms passed, by cost per form</text>',
    ]
    for share in (0.0, 0.5, 1.0):
        parts += [
            f'<path d="M{left} {y(share):.1f}h{width}" stroke="#e5e7eb"/>',
            f'<text x="{left - 8}" y="{y(share) + 4:.1f}" text-anchor="end" fill="#4b5563">'
            f"{share:.0%}</text>",
        ]
    for part in range(5):
        x = left + width * part / 4
        parts.append(
            f'<text x="{x:.1f}" y="{top + height + 22}" text-anchor="middle" fill="#4b5563">'
            f"{most * part / 4:.3f}</text>"
        )
    for setup, mine in tries.items():
        x = left + width * cost[setup] / most
        passed = sum(row.passed for row in mine)
        low, high = wilson(passed, len(mine))
        share = passed / len(mine)
        parts += [
            f'<path d="M{x:.1f} {y(low):.1f}V{y(high):.1f}" stroke="#93b4d8" stroke-width="2"/>',
            f'<circle cx="{x:.1f}" cy="{y(share):.1f}" r="5" fill="#2563a8"/>',
            f'<text x="{x + 9:.1f}" y="{y(share) - 9:.1f}">{setup}</text>',
        ]
    parts.append(
        f'<text x="{left + width / 2:.0f}" y="{top + height + 46}" text-anchor="middle" '
        'fill="#4b5563">USD per form, bars show 95% intervals</text>'
    )
    return "\n".join([*parts, "</svg>"]) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
