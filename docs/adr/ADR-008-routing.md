# ADR-008: A small model for easy steps, a large one for the rest

Status: accepted, 2026-12-24. Built and tried with stand-ins. Not run with AI models yet.

## Context

One form costs about 0.22 USD with the large model, because it is asked about every field. Most steps are easy. The plan asks for a router that stays within 2 points of the large model for less than 40% of its cost.

## Decision

1. **The router looks like a model.** It has the same two functions, so the agent does not know that there are two models behind it.
2. **Some steps are never left to the small model:** steps that cannot be undone, the claim to be finished, questions to the user, and all checks. This is fixed in code and holds for every router, also a trained one.
3. **First router: rules.** The large model is asked if the page is new, more than 30 things can be clicked, the last step failed or the page shows an error, or the small model was unsure.
4. **Second router: learned.** A logistic regression with five weights, trained on steps of the small model that an answer key has judged. It needs no extra library, and the five numbers can be read. The threshold is set so that about 5% of the wrong steps in training get through.
5. **How sure the small model was** is the chance of the least certain piece of its action, without its free-text reason. Only the self-hosted model reports it. For others the signal is missing and the rest decides.
6. **After a rejected step, the large model is next.** The plan says "retry once with the large model". Here it simply gets the next step, with the failure in the list of steps so far.

## Consequences

- If the small model answers and the large one is asked after all, both are paid.
- The comparison costs money for four setups on the same forms. Without the training forms it would be judged on forms it has learned from.
- The strict threshold can make the learned router ask the large model nearly always. This happened in the [trial without AI](../routing.md#trial-without-ai). It can be set with `--missed`, before the test.
- The answer key knows the practice forms only. On other websites nobody can judge single steps, so the trained router cannot be improved there in the same way.
