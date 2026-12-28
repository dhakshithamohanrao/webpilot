# ADR-010: Four agents behind one gate

Status: accepted, 2026-12-28. Not yet measured with an AI model.

## Context

One agent does everything: it plans, fills in, reads and claims to be finished. In the first test, planner and checker shared the same mistake. The plan asks for a planner, a form filler, a document reader and an independent safety reviewer.

## Decision

1. **The team looks like one model to the agent loop.** The loop, the gate and the audit log are unchanged. A new agent cannot open a second way to the browser.
2. **The reviewer stands before the person, not in their place.** It can send a request back but never approve one. An objection that is wrong costs a few steps. A wrong approval could not be taken back.
3. **The reviewer judges for itself.** It does not see the plan or the form filler's reasons, because it would tend to agree with them. It can still be the same AI model with other instructions, so it can share that model's blind spots.
4. **Its words do not count as the user's.** Otherwise a planted account number that it quotes would become a known one.
5. **No separate servers.** The messages have the form of the A2A protocol, but all agents run in one program. Four services would add ways to fail and nothing for one user.
6. **The planner is asked once per page,** and again if the form filler stops too early. If it fails, the work goes on without a plan.
7. **MCP tools go through the same loop.** The other program takes the place of the AI model. A plain browser tool would have gone around the gate.
8. **Speech runs on the user's computer.** Goals contain names, birthdays and addresses. The computer voice Piper is under the GPL, so it is optional, not part of the package, and started as a program of its own.

## Consequences

- The team asks the model more often and costs more. If the [comparison](../team.md#compare-one-agent-with-the-team) shows no gain, one agent stays the default. It is the default now.
- A reviewer that objects too often makes a run fail that would have been right. The comparison counts this.
- The new library `pypdfium2` opens files from strangers. Size and number of pages are limited, but it does not run in a sandbox.
