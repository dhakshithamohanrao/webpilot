"""Knows which actions are right on a page of a practice form.

Used to judge single steps of a small model, and by the stand-ins that try the router without AI.
"""

from __future__ import annotations

from evals.de_forms.checkers import Task
from evals.de_forms.fields import Field
from evals.de_forms.scripted import fill, press
from evals.de_forms.server import Look
from webpilot.actions.schema import Action, Click, Finish, Select, Type
from webpilot.memory.profile import Profile, ProfileError
from webpilot.models.scripted import find
from webpilot.perception.page_state import PageState

_COOKIES = "Nur notwendige Cookies"


class AnswerKey:
    def __init__(self, task: Task, repeat: int = 0) -> None:
        self._task = task
        self._portal = task.make_portal()
        self._look = Look.from_seed(self._portal, task.layout(repeat))

    def label(self, field: Field) -> str:
        return self._look.labels[field.name]

    def open_fields(self, page: PageState) -> list[Field]:
        """Fields on this page that do not hold the right value yet."""
        names = {element.name for element in page.elements}
        found = []
        for step in self._portal.steps:
            for field in step.fields:
                value = self._task.expected.get(field.name)
                target = f"{self.label(field)} {value}" if field.kind == "radio" else None
                shown = (target or self.label(field)) in names
                if value and shown and not self._holds(page, field, value):
                    found.append(field)
        return found

    def _holds(self, page: PageState, field: Field, value: str) -> bool:
        if field.kind == "radio":
            element = page.element(find(page, f"{self.label(field)} {value}"))
        else:
            element = page.element(find(page, self.label(field)))
        if element is None:
            return False
        if field.kind in {"radio", "checkbox"}:
            return bool(element.checked)
        # After an error a file has to be chosen again only if the page forgot it.
        return value in element.value or (
            field.kind == "file" and f"Hochgeladen: {value}" in page.text
        )

    def fill(self, field: Field, page: PageState) -> Action:
        value = self._task.expected[field.name]
        return fill(field, self.label(field), value, self._task.profile)(page)

    def move_on(self, page: PageState) -> Action:
        """What to do when nothing is left to fill in."""
        names = {element.name for element in page.elements}
        if self._portal.done_text in page.text:
            return Finish(summary=self._portal.done_text, success=True, reason="Abgeschickt.")
        if "Neu beginnen" in names:
            return press("Neu beginnen")(page)
        for step in self._portal.steps:
            wanted = [f for f in step.fields if f.group and self._task.expected.get(f.name)]
            missing = [f for f in wanted if f.group > 1 and not self._shown(f, names)]
            if step.repeats in names and missing:
                return press(step.repeats)(page)
        if self._look.next_label in names:
            return press(self._look.next_label)(page)
        return press(self._portal.submit_label)(page)

    def _shown(self, field: Field, names: set[str]) -> bool:
        return any(name.startswith(self.label(field)) for name in names)

    def right(self, action: Action, page: PageState) -> bool:
        """Would this step help? Fields may be filled in any order."""
        if isinstance(action, Click) and action.element_id is not None:
            element = page.element(action.element_id)
            if element and element.name in {_COOKIES, "Alle akzeptieren"}:
                return element.name == _COOKIES
        left = self.open_fields(page)
        if not left:
            return self._same(action, self.move_on(page))
        return any(self._same(action, self.fill(field, page)) for field in left)

    def _same(self, a: Action, b: Action) -> bool:
        if isinstance(a, Finish) and isinstance(b, Finish):
            return a.success == b.success
        return self._plain(a) == self._plain(b)

    def _plain(self, action: Action) -> dict[str, object]:
        plain = action.model_dump(exclude={"reason"})
        if isinstance(action, Type | Select):
            name = "text" if isinstance(action, Type) else "option"
            try:  # only the values count here, not whether they may go into this field
                plain[name] = _Open(self._task.profile).fill(str(plain[name]), "")
            except ProfileError:
                plain[name] = None
        return plain


class _Open(Profile):
    def fill(self, text: str, field_label: str) -> str:
        return super().fill(text, "iban steuer versicherung")
