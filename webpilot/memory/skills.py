"""Groups of fields that earlier runs kept filling in together, so one step can fill them all.

A skill only fills in text fields and dropdowns. It cannot press, tick, open or upload anything,
and each of its steps passes the same checks as a step the model chose itself.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from webpilot.actions.schema import Action, Select, Type
from webpilot.memory.lessons import Scored, orders
from webpilot.perception.page_state import PageState
from webpilot.policy.classifier import normalise

MIN_SOURCES = 3
"""A skill has to have worked for this many different tasks."""
_MOST_CANDIDATES = 5_000


class SkillStep(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["type", "select"]
    role: str
    label: str

    @property
    def parameter(self) -> str:
        return "_".join(normalise(self.label).split())[:40]


class Trace(BaseModel):
    """The fields that one successful run filled in on one page. Never the values."""

    site: str
    source: str
    steps: tuple[SkillStep, ...]


class Skill(Scored):
    name: str
    site: str
    steps: tuple[SkillStep, ...]

    def describe(self) -> str:
        fields = ", ".join(f"{step.parameter} ({step.label!r})" for step in self.steps)
        return f"{self.name}: {fields}"

    def fits(self, page: PageState) -> bool:
        return all(_find(step, page) is not None for step in self.steps)

    def expand(self, values: Mapping[str, str]) -> list[tuple[SkillStep, str]]:
        """The single steps. Fields without a value are left alone."""
        known = {step.parameter for step in self.steps}
        if unknown := sorted(set(values) - known):
            raise ValueError(f"{self.name} has no field {unknown[0]!r}")
        return [(s, values[s.parameter]) for s in self.steps if values.get(s.parameter)]


def _find(step: SkillStep, page: PageState) -> int | None:
    """Only a single exact match counts, so a skill never fills in the wrong field."""
    ids = [e.id for e in page.elements if (e.role, e.name) == (step.role, step.label) and e.enabled]
    return ids[0] if len(ids) == 1 else None


def resolve(skill: str, step: SkillStep, value: str, page: PageState) -> Action | None:
    """The step as an action on this page, or None if the page does not have this field."""
    if (element_id := _find(step, page)) is None:
        return None
    reason = f"Part of {skill}."
    if step.kind == "type":
        return Type(element_id=element_id, text=value, reason=reason)
    return Select(element_id=element_id, option=value, reason=reason)


def mine(traces: Sequence[Trace], old: Iterable[Skill] = ()) -> list[Skill]:
    """Find the groups that save the most steps. Every field belongs to one group at most."""
    counts = {(skill.site, skill.steps): (skill.wins, skill.losses) for skill in old}
    candidates: dict[tuple[str, frozenset[SkillStep]], tuple[SkillStep, ...]] = {}
    new = {(t.site, frozenset(t.steps)): t.steps for t in traces}
    while new and len(candidates) < _MOST_CANDIDATES:  # what any number of traces have in common
        candidates |= new
        shared: dict[tuple[str, frozenset[SkillStep]], tuple[SkillStep, ...]] = {}
        for (site, _), steps in new.items():
            for trace in traces:
                if trace.site == site:
                    both = tuple(step for step in steps if step in trace.steps)
                    if len(both) >= 2 and (site, frozenset(both)) not in candidates:
                        shared.setdefault((site, frozenset(both)), both)
        new = shared
    supported = []
    for (site, wanted), steps in candidates.items():
        sources = {t.source for t in traces if t.site == site and wanted <= set(t.steps)}
        parameters = {step.parameter for step in steps}
        if len(sources) >= MIN_SOURCES and len(parameters) == len(steps):
            supported.append((site, steps, sorted(sources)))
    supported.sort(key=lambda s: (-(len(s[1]) - 1) * len(s[2]), s[0], [x.label for x in s[1]]))
    taken: set[tuple[str, SkillStep]] = set()
    names: set[str] = set()
    found = []
    for site, steps, sources_ in supported:
        mine_ = {(site, step) for step in steps}
        if taken & mine_ or any(orders(step.label) for step in steps):
            continue
        taken |= mine_
        base = "fill_" + "_".join(re.sub(r"_.*", "", step.parameter) for step in steps[:3])
        name = next(n for i in range(1, 100) if (n := base + f"_{i}" * (i > 1)) not in names)
        names.add(name)
        wins, losses = counts.get((site, steps), (0, 0))
        found.append(
            Skill(name=name, site=site, steps=steps, sources=sources_, wins=wins, losses=losses)
        )
    return found
