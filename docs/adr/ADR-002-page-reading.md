# ADR-002: The model gets an element list and a screenshot

Status: accepted, 2026-12-22

## Context

A screenshot alone makes the model guess pixel positions. A list of elements alone hides layout, images and anything the markup does not describe.

## Decision

Each step sends both. A script finds the operable elements and numbers them; Chromium's accessibility tree corrects their roles and names; the same numbers are drawn on the screenshot. The model answers with a number. If no element is found (for example on a canvas), it clicks by pixel position, and the step is logged with `mode: pixels`.

The list is capped at about 3,000 tokens. Visible form fields are kept first.

## Consequences

- Numbers are only valid for one step, because the page may change. The history therefore describes targets by name.
- The scan adds a randomly named attribute to elements in the page. Pages could notice that, but cannot predict the name.
- Content inside iframes and shadow DOM is visible in the screenshot but not in the list. This is a known gap.
- Whether both inputs are worth their cost will be measured in Phase 4 (screenshot only, list only, both).
