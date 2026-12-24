# ADR-009: The safety rules are in one file, checked by Cedar

Status: accepted, 2026-12-24. Builds on [ADR-003](ADR-003-rules-first-classifier.md), which still decides what counts as irreversible.

## Context

Up to version 0.6 the safety rules were `if` statements in four Python files. Each had tests, but nobody could read all rules in one place, and a new rule could be forgotten in one of them.

## Decision

1. **One file, [rules.cedar](../../webpilot/policy/rules.cedar), holds every rule.** Python collects the facts, such as "this button cannot be undone" or "the user approved this page", and asks. The name of the rule that decided is written to the audit log.
2. **Cedar instead of OPA.** The plan allowed either. Cedar runs inside the program, while OPA needs a second program next to it. In Cedar everything is forbidden until a rule allows it, one "forbid" beats every "permit", and the facts are checked against a [schema](../../webpilot/policy/schema.cedarschema).
3. **An unclear question is a no.** A missing fact or an error in the engine never allows a step. A broken rules file stops the program at the start.
4. **Every rule needs two cases,** one that it allows and one that it refuses. A test fails if a rule has none or could be deleted without anyone noticing.
5. **10,000 random sequences run on every change** in the CI, 1,000 on a developer's computer.

## Consequences

- One more dependency, `cedarpy`, which brings a compiled part.
- The rules are only as good as the facts. Whether "Weiter" is harmless is still decided in Python.
- A person who can edit the files can also edit the rules. They protect against the AI and against websites, not against the owner of the computer.
