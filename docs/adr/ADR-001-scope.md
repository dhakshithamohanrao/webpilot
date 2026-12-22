# ADR-001: Browser only, local pages only, a person approves what cannot be undone

Status: accepted, 2026-12-22

## Context

An agent that operates websites can do real harm: submit wrong data to an authority, sign a contract, or follow instructions hidden in a page. A general agent is also a research problem, while a narrow one can be built, measured and made safe.

## Decision

1. WebPilot controls one browser tab. It does not control other programs.
2. It is built and tested on local copies of German form patterns without real branding. Until a later ADR changes this, the code refuses any start address that is not on this computer, and blocks requests that leave the start address's origin (or folder, for files).
3. Nothing irreversible (submit, pay, delete, send) happens without a person's approval. The approval gate comes in Phase 2. **Until then rule 2 is what makes this safe**: a local practice page has nobody to submit to.

## Consequences

- WebPilot cannot be pointed at a real website yet, not even to read it.
- Results on local copies do not prove that real portals would work. Reports have to say so.
- Redirects bypass the request filter, so the landing address is checked after each action. A redirect can therefore send one request out before it is stopped.
- WebSocket connections are not filtered yet.
