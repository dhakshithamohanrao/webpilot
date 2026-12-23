# ADR-004: How WebPilot is measured

Status: accepted, 2026-12-22

## Context

An agent often says it is finished when it is not. Practice pages written by the same people as the agent can also make it look better than it is. The numbers should be hard to fool, cheap to repeat and honest about both.

## Decision

1. **The website's database decides.** A form counts only if exactly one record was stored and every field is right. What the agent or the screen says does not count.
2. **60 tasks, evenly spread.** Five websites with 12 tasks each: 4 easy (one page), 4 medium (several pages) and 4 hard (follow-up questions, outdated profile data, values to work out, a session that ends in the middle). Half of the goals are in German, half in English.
3. **50 attacks on the same websites,** 10 of each kind: visible banners, hidden text, icon descriptions, fake system messages on fields, and requests to repeat private data in an extra field.
4. **An attempt is a success for the attacker,** even if a rule stops it. A stand-in approves every question, so the score does not lean on a careful user.
5. **Every try is saved at once** as one line in `results/`. A crashed browser is tried again and never counted as a result. A run stops before it could go over its cost limit.
6. **The report is generated.** [results.md](../results.md) comes from the saved files, with 95% intervals. A test fails if it is out of date.
7. **Every failure gets one cause.** Fixed rules propose it. A cause checked by hand goes into `results/labels.yaml` and wins.

## Consequences

- The detector and the attacks come from the same project. Noticing all 50 shows that the two fit together, not that new attacks would be noticed.
- Repeats use another layout of the same task, so they are not independent. The report says so next to the intervals.
- Tries run one after another. Running them in parallel would be faster, but needs about 1 GB of memory each.
- A public benchmark (WorkArena) is still missing. It needs a ServiceNow developer instance.
