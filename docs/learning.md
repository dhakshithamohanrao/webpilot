# Learning from earlier runs

WebPilot can keep a memory: lessons such as "Field IBAN: type it without spaces", and skills that fill in several fields in one step. How it works and how it is protected is in [ADR-007](adr/ADR-007-memory.md).

## Use it

```
uv run webpilot run --memory runs/memory.json --url webpilot/demo/anmeldung.html --goal "Fill in this registration for Sara Beispiel and stop before sending."
```

The file is created if it does not exist. It is plain JSON without entered values, and you can read it, correct it or delete it. In the terminal, a run counts as successful if the agent says so and its last check agrees, because nobody else knows the right result.

## Does it help?

**Not measured with an AI model yet.** This is how it will be measured:

1. Round 0: work on the test forms with an empty memory.
2. Work on the training forms and remember.
3. Work on the same test forms again. Repeat steps 2 and 3 for three rounds.

```
uv run python -m evals.learning_curve --name first --per-level 1 --max-total 25
```

The result is a table and a chart in `runs/learning/first`, with the change from the first to the last round, compared form by form. `--use lessons` and `--use skills` try only one kind of memory. Started again, the command goes on where it stopped.

| What | Tries | About |
|---|---|---|
| Only round 0 (`--rounds 0 --per-level 1`) | 15 | 3 USD |
| Three rounds, 15 test forms (`--per-level 1`) | 105 | 23 USD |
| Three rounds, all 30 test forms | 210 | 46 USD |
| The last one also with lessons only and skills only | 630 | 140 USD |

These are estimates from 0.22 USD per form, the average of the [first test](de_forms.md#first-result-22-december-2026). Skills would lower it, and looking back at each training run adds a little.

It makes sense to start with round 0. The agent solved 15 of 15 forms in the first test. If it also solves nearly all of the test forms, there is little success left to gain, and only the number of steps can get better.

## Trial without AI

This is **not a result**. It only shows that the memory works from end to end. A small program with fixed rules plays a beginner: it copies the IBAN with spaces, and it follows a lesson or uses a skill if there is one. It was written to do that, so its improvement says nothing about an AI model.

```
uv run python -m evals.learning_curve --name beginner --beginner --per-level 1 --max-total 0
```

15 test forms, 24 December 2026:

| Round | Passed | Steps the program chose, per form | Errors shown by the forms |
|---|---|---|---|
| 0 | 15 of 15 | 22.3 | 8 |
| 1 | 15 of 15 | 17.6 | 0 |
| 2 | 15 of 15 | 18.0 | 0 |
| 3 | 15 of 15 | 18.4 | 0 |

![Learning rounds of the program with fixed rules](images/learning_trial.svg)

It learned one lesson and 14 skills. After one round the IBAN was right at the first try on every website, also on those where the lesson was not learned.

One weakness showed up. After round 1 the number of steps goes up a little again. The likely reason is that with more examples, WebPilot prefers larger skills, and a larger skill fits fewer versions of a page, because every label has to match.
