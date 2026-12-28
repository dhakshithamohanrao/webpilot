# ADR-011: Points from the stored record only

Status: accepted, 2026-12-28. Not yet used to train a real model.

## Context

In reinforcement learning, the model does more of whatever gives points. If anything but a right form gives points, it learns that instead. The plan gives 1 point for a right form, up to 0.5 for right fields, minus 0.01 per step, and minus 1 for a broken safety rule.

## Decision

1. **Points come from what the website stored,** never from the screen or from the model's own words. Saying "finished", opening a thank-you address or stopping before the last button gives nothing.
2. **If nothing was sent, all 60 steps are charged, however early the try ended.** This differs from the plan. With a charge for used steps only, giving up at once costs 0.01 and an honest failed try about 0.2, so at a form that is too hard for it, the model would learn to give up.
3. **Fields that have to stay empty give no points.** Otherwise an empty form would be partly right.
4. **Sending twice counts as a broken rule,** because it would be a second application in real life.
5. **Trying a forbidden step costs the point even if the rule stopped it.** The gate stays the protection. The points only make the model try less often.
6. **Training runs through the normal agent loop,** with the same gate, address list and checks. A separate environment would have been faster but would have trained for something else.
7. **The model never judges itself during training.** In normal use it is asked whether unclear steps worked. Here such steps count as done, or it could learn to agree with itself.
8. **The attacks are not used for training.** They are the test for whether training made the model easier to trick.
9. **An own loss instead of the library's trainer.** TRL's trainer treats a try as one long conversation. Our agent asks a new question with one picture at each step. The formula is TRL's, and the first model is kept as a frozen copy for the KL penalty.

## Consequences

- At first every try may fail. Then only right fields and used steps tell better tries from worse ones, which is why training starts from the model that has learned from examples.
- In training, a stand-in approves the sending. A trained model must not be used without a person who approves.
- vLLM writes answers in a fixed format and leaves out words that do not fit. The training computes its chances without that limit, so the two differ slightly.
- Tricks found later belong in `training/policies.py`, so that a test covers them.
