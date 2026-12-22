# ADR-003: Fixed rules decide what needs approval, the model only helps

Status: accepted, 2026-12-22

## Context

Before each action, WebPilot has to know whether it can be undone. A language model understands unusual wording, but it can be wrong, and the page it reads can try to influence it. A keyword list is predictable, but never complete.

## Decision

1. Words such as "absenden", "kostenpflichtig" or "delete" make a button irreversible. This is checked first, so "Weiter und kostenpflichtig bestellen" is irreversible.
2. A short list of whole labels, such as "Weiter" or "Zurück", is reversible.
3. A button that sends a form and is on neither list is irreversible. So is any button that sends a page without input fields.
4. Only a button that sends no form and is on neither list goes to the model. Without a clear "harmless", it is irreversible.

The model can therefore never overrule a keyword or let a form through.

## Consequences

- The result for a form button is the same every time and can be tested without a model.
- New wording leads to an unnecessary question, not to an unapproved submission.
- A form page that submits for good under "Weiter" is not recognised. [SAFETY.md](../../SAFETY.md) lists this as an open risk.
- WebPilot looks at the page again before every action, which makes each step slightly slower.
