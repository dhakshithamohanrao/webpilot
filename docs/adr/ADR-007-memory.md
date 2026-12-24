# ADR-007: What the agent remembers, and how the memory is kept safe

Status: accepted, 2026-12-24. Built and tried with fixed rules. Not run with an AI model yet.

## Context

WebPilot starts every form from zero. It makes the same mistake with an IBAN each time, and it needs one question to the AI model for every single field. It could learn from its own runs, without training a model.

A memory is also a new way in for an attacker. A page could plant a sentence that is remembered and changes how the agent works on other pages. And a memory that holds real names or bank details would break the rule that these stay on the user's side.

## Decision

1. **Two kinds of memory.** *Lessons* are short notes, such as "Field IBAN: type it without spaces". *Skills* are groups of fields that were filled in together in at least three different tasks. One `use_skill` step fills in the whole group.
2. **Lessons come from two sources.** Fixed rules compare a value that a form rejected with the one it accepted later. They are free. The AI model can also be asked to look back at a run, which costs one more question.
3. **A lesson is a hint and nothing more.** The approval, the rules for buttons and the allowed addresses never read the memory. Even a lesson that somebody writes into the file by hand cannot get a form sent without approval.
4. **Every lesson is checked before it is kept.** It is refused if the detector for orders to AI agents finds something, if it is about approvals or sending, or if it contains an address, a long number, a value from the profile or anything that was typed in the run. Nothing is learned from a run in which the detector raised an alarm.
5. **A skill can only fill in text fields and dropdowns.** It cannot press, tick, open or upload. Each field is a step of its own that passes the gate and is checked. If one fails or is missing, the model takes over.
6. **Bad lessons are dropped.** Each lesson counts how the runs ended that used it. After four runs with a score below 0.4 it is no longer shown.
7. **A readable file instead of a vector database.** The plan was Postgres with pgvector. There will be tens of lessons, not millions, and each belongs to a website and a field, so looking them up needs no search by meaning. Repeats are found by comparing groups of three letters. This is free, works offline, and a person can read and correct the file.
8. **Learning and testing are kept apart.** Of the 60 forms, 30 are for learning and 30 for testing, evenly spread over websites and levels. The run stops if a test form ever gets into the memory.

## Consequences

- Without a memory, the model gets exactly the same question and the same answer format as before, so older results stay comparable.
- Two lessons that say the same in different words are both kept.
- The check refuses some harmless lessons, for example every lesson with the word "confirm".
- A false hint without any order in it, such as "the postcode has four digits", passes the check. It can make a form fail until its score drops, but it cannot send anything.
- Skills go by the exact label. A website that renames a field makes the skill disappear until it is learned again.
