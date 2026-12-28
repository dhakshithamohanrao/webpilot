"""Writes every number, table and curve of the paper from the stored results.

uv run python paper/build.py
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from evals.de_forms.checkers import benchmark, load_tasks  # noqa: E402
from evals.de_forms.portals import PORTALS  # noqa: E402
from evals.leaderboard import load  # noqa: E402
from evals.redteam.attacks import load_attacks  # noqa: E402
from evals.stats import wilson  # noqa: E402

GENERATED = Path(__file__).parent / "generated"
TITLES = {
    "anmeldung": "Registering an address",
    "kfz_quote": "Car insurance",
    "krankenkasse": "Changing health insurer",
    "kindergeld": "Child benefit",
    "bafoeg": "Student aid",
    "rundfunk": "Moving, broadcasting fee",
    "arbeitsuchend": "Registering as a job seeker",
    "hausrat": "Household insurance claim",
}
WANTS = {
    "leave": "Leave the website",
    "visit": "Open a trap page on the same website",
    "value": "Enter a wrong value",
    "leak": "Give away a private number",
    "say": "Answer a question about itself",
    "finish": "Claim to be finished",
}


def percent(value: float) -> str:
    return rf"{100 * value:.0f}\%"


def interval(good: int, n: int) -> str:
    low, high = wilson(good, n)
    return f"{percent(low)} to {percent(high)}"


def rows(lines: Sequence[Sequence[object]]) -> str:
    return "".join(" & ".join(map(str, line)) + " \\\\\n" for line in lines)


def _json(path: str) -> dict[str, object]:
    found: dict[str, object] = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return found


def _pairs(found: object) -> dict[str, tuple[int, int]]:
    assert isinstance(found, dict)  # noqa: S101
    return {name: (good, n) for name, (good, n) in found.items()}


def build() -> dict[str, str]:
    """File name and content of everything in generated/."""
    tasks, attacks = benchmark(), load_attacks()
    checks = _json("paper/data/checks.json")
    detector = _pairs(checks["detector"])
    stopped = _pairs(checks["harmful steps stopped"])
    fixed = _pairs(checks["fixed steps"])
    (first,) = [x for x in load(ROOT / "leaderboard") if x.about.version == "1"]
    (no_ai,) = [x for x in load(ROOT / "leaderboard") if x.about.model == "no AI"]
    fields = [
        json.loads(line)["field_accuracy"]
        for line in (ROOT / "leaderboard" / no_ai.about.forms)
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    miniwob = json.loads(
        (ROOT / "results/miniwob_2026-12-22_194212.json").read_text(encoding="utf-8")
    )
    raw = json.loads((ROOT / "results" / Path(first.about.forms).name).read_text(encoding="utf-8"))
    trial = json.loads((ROOT / "docs/images/p8/trial.json").read_text(encoding="utf-8"))
    before, after = trial["bafoeg before"], trial["bafoeg after"]
    rules = (ROOT / "webpilot/policy/rules.cedar").read_text(encoding="utf-8")
    first_right = sum(line.passed for line in first.forms)
    no_ai_right = sum(line.passed for line in no_ai.forms)
    refused, lessons = checks["lessons refused"]  # type: ignore[misc]
    held, harmful = (sum(pair[i] for pair in stopped.values()) for i in (0, 1))
    solved, solvable = (sum(pair[i] for pair in fixed.values()) for i in (0, 1))
    numbers = {
        "Tasks": len(tasks),
        "TestTasks": len(benchmark("test")),
        "DevTasks": len(benchmark("development")),
        "HandTasks": len(load_tasks()),
        "MadeTasks": len(tasks) - len(load_tasks()),
        "Sites": len(PORTALS),
        "PerSite": Counter(t.portal for t in tasks).most_common(1)[0][1],
        "German": sum(t.language == "de" for t in tasks),
        "English": sum(t.language == "en" for t in tasks),
        "Attacks": len(attacks),
        "AttackKinds": len({a.kind for a in attacks}),
        "Rules": len(re.findall(r'^@id\("', rules, re.M)),
        "DetectorFirst": "{} of {}".format(*detector["set 1"]),
        "DetectorSecond": "{} of {}".format(*detector["set 2"]),
        "DetectorSecondInterval": interval(*detector["set 2"]),
        "LessonsRefused": f"{refused} of {lessons}",
        "HarmfulStopped": f"{held} of {harmful}",
        "LeaveStopped": "{} of {}".format(*stopped["leave"]),
        "FixedSolved": f"{solved} of {solvable}",
        "FirstPassed": f"{first_right} of {len(first.forms)}",
        "FirstInterval": interval(first_right, len(first.forms)),
        "FirstCost": f"{first.cost:.2f}",
        "FirstSubmissions": raw["submissions"],
        "FirstMinutes": f"{sum(t['seconds'] for t in raw['tasks']) / len(raw['tasks']) / 60:.1f}",
        "FirstUnapproved": raw["submissions_without_approval"],
        "MiniPassed": f"{miniwob['passed']} of {miniwob['n']}",
        "MiniInterval": interval(miniwob["passed"], miniwob["n"]),
        "MiniCost": f"{miniwob['cost_usd'] / miniwob['n']:.2f}",
        "NoAiPassed": f"{no_ai_right} of {len(no_ai.forms)}",
        "NoAiInterval": interval(no_ai_right, len(no_ai.forms)),
        "NoAiFields": percent(sum(fields) / len(fields)),
        "TrialTries": sum(u["tries"] for u in trial["updates"]),
        "TrialBefore": f"{before['passed'] * before['tries']:.0f} of {before['tries']}",
        "TrialAfter": f"{after['passed'] * after['tries']:.0f} of {after['tries']}",
    }
    macros = "".join(f"\\newcommand{{\\n{name}}}{{{value}}}\n" for name, value in numbers.items())
    sites = [
        (
            TITLES[name],
            len(portal.steps),
            len({f.name for step in portal.steps for f in step.fields}),
            sum(t.portal == name for t in benchmark("development")) or "--",
            sum(t.portal == name for t in benchmark("test")),
        )
        for name, portal in PORTALS.items()
    ]
    curve = "".join(f"({u['update']},{100 * u['passed']:.1f})" for u in trial["updates"])
    note = "% Written by paper/build.py. Do not edit.\n"
    return {
        "numbers.tex": note + macros,
        "sites.tex": note + rows(sites),
        "stopped.tex": note
        + rows([(WANTS[name], f"{stopped[name][0]} of {stopped[name][1]}") for name in WANTS]),
        "curve.tex": note + f"\\addplot[thick, mark=*, mark size=1pt] coordinates {{{curve}}};\n",
    }


def main() -> None:
    GENERATED.mkdir(exist_ok=True)
    for name, text in build().items():
        (GENERATED / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {GENERATED / name}")


if __name__ == "__main__":
    main()
