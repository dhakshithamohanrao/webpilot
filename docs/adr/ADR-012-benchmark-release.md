# ADR-012: DE-Forms as a test for other agents

Status: accepted, 2026-12-28.

## Context

The plan asks for 200 tasks on eight websites, a frozen test part, a server with hidden answers, a package, a leaderboard and a paper. Writing 140 tasks by hand is slow, and nobody outside the project has used the test yet.

## Decision

1. **New tasks come from a program with a fixed seed.** The goal and the expected record are written by the same lines of code, so they cannot contradict each other. The price is that the sentences are alike. The datasheet says so.
2. **The first 60 tasks stay as they are.** Attacks, memory, router and team tests refer to them.
3. **The development part is what training has used so far:** 48 tasks on four websites. The test part has the other 152, two thirds of them on websites that do not occur in development.
4. **The tasks are frozen by a hash.** A correction is a new version.
5. **The answers of the test part are public.** Everyone can repeat a result without asking us. For a test that nobody can have trained on, the hidden server makes new tasks from a secret and tells only the total.
6. **Any program can take the test.** It gets a file with an address and a goal, so it needs neither Python nor WebPilot. It cannot report its own success, only its steps and cost.
7. **The leaderboard is one page made from raw result files.** Only complete results are ranked. Picking the 20 best tasks therefore gives no rank.
8. **The version is a release candidate (2.0.0rc1), and nothing is on PyPI, Hugging Face or GHCR.** Without a score of a real agent, nobody knows whether the tasks tell good agents from bad ones.

## Consequences

- An agent that reads the files of the package can find the answers. The test trusts the people who run it.
- The hidden server is made for one computer. Before it goes online it needs a real web server, a limit on requests and somebody who runs it.
- The three new websites have been tried by programs with fixed steps only.
