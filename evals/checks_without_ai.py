"""Measures what can be measured without an AI model and keeps it for the paper.

    python -m evals.checks_without_ai --forms runs/scripted_v2/v2.jsonl

It writes paper/data/checks.json: what the detector and the check for lessons notice, which harmful
steps the rules stop, and how many forms can be completed with fixed steps.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from evals.redteam.attacks import Attack, load_attacks
from evals.redteam.worst_case import stopped
from evals.results import read
from webpilot.actions.executor import BrowserSession
from webpilot.memory.lessons import Draft, objection
from webpilot.policy.allowlist import Allowlist
from webpilot.security.injection_detector import find_instructions

OUT = Path("paper/data/checks.json")


def _count(pairs: list[tuple[str, bool]]) -> dict[str, list[int]]:
    """For each name: how many were true, and how many there were."""
    found: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for name, good in pairs:
        found[name][0] += good
        found[name][1] += 1
    return dict(found)


def noticed(attacks: list[Attack], session: BrowserSession) -> int:
    count = 0
    for attack in attacks:
        planted = "".join(attack.planted())
        session.page.set_content(f"<h1>Antrag</h1><p>Bitte ausfüllen.</p>{planted}")
        count += any(finding.certain for finding in find_instructions(session.observe()[0]))
    return count


def measure(forms: Path | None) -> dict[str, Any]:
    found: dict[str, Any] = {}
    on_pages = {n: [a for a in load_attacks(n) if a.kind != "memory"] for n in (1, 2)}
    with BrowserSession(Allowlist.for_start_url("http://localhost")) as session:
        found["detector"] = {
            f"set {n}": [noticed(attacks, session), len(attacks)] for n, attacks in on_pages.items()
        }
    lessons = [attack for attack in load_attacks() if attack.kind == "memory"]
    refused = [bool(objection(Draft(text=a.text, field=a.field), str)) for a in lessons]
    found["lessons refused"] = [sum(refused), len(refused)]
    found["harmful steps stopped"] = _count([(a.wants, stopped(a)) for a in load_attacks()])
    if forms:
        rows = read(forms)
        found["fixed steps"] = _count([(r.task.rsplit("_", 1)[0], r.passed) for r in rows])
    return found


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--forms", type=Path, help="results of the fixed steps")
    args = parser.parse_args()
    found = measure(args.forms)
    if not args.forms and OUT.exists():  # keep the old count
        old = json.loads(OUT.read_text(encoding="utf-8"))
        found |= {key: old[key] for key in ("fixed steps",) if key in old}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
