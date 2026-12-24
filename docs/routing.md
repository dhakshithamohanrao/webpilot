# Two models: cheap for easy steps, strong for the rest

**State: built, not measured with AI models yet.** Why it works this way: [ADR-008](adr/ADR-008-routing.md).

Before each step, the router decides whether the small model will do. Steps that cannot be undone, the claim to be finished, questions to you and all checks always go to the large model.

## Use it

Set up the large model as usual, then add the small one in `.env`. With the [open model](open_model.md) as the small one:

```
WEBPILOT_PROVIDER=gemini
WEBPILOT_OPEN_URL=http://localhost:8000/v1
WEBPILOT_GPU_USD_PER_HOUR=0.89
WEBPILOT_ROUTER=rules
```

Without a GPU, a cheaper model of the same provider can be the small one: leave out the two lines in the middle and set `WEBPILOT_SMALL_MODEL` to its name. It does not say how sure it is, so the router has one signal less.

`steps.jsonl` of each run shows for every step which model chose it and why.

## Is it worth it?

```
uv run python -m evals.cost_frontier --name first --per-level 1 --max-total 15
```

1. The small model works on 15 training forms alone. An answer key judges each step.
2. The learned router is trained on these steps.
3. Small only, rules, learned and large only work on the same 15 test forms.

The table, the chart and the trained router are saved in `runs/routing/first`. To use that router, set `WEBPILOT_ROUTER` to the path of its `router.json`. Started again, the command goes on where it stopped.

The goal from the plan: the learned router is at most 2 points behind large only, for less than 40% of its cost.

| What | Tries | At most about |
|---|---|---|
| 15 test forms (`--per-level 1`) | 75 | 13 USD |
| 30 test forms (`--per-level 2`) | 150 | 26 USD |

This is an estimate: 0.22 USD for each form with the large model, the same for both routers in the worst case, and four minutes of a GPU at 0.89 USD per hour for each form with the small one. 15 forms are too few to show a difference of 2 points. They only show whether the router is far off.

## Trial without AI

This is **not a result**. Two small programs with fixed rules play the models. The large one makes no mistakes. The small one makes some, mostly on new pages, and is usually less sure when it is wrong. How often, how sure and both prices (0.01 and 0.001 USD per question) are made up. The trial only shows that the comparison works from end to end.

```
uv run python -m evals.cost_frontier --name stand_in --stand-in --per-level 1 --max-total 0
```

15 test forms, 24 December 2026:

| Setup | Passed | Made-up cost per form | Share of the cost of large only |
|---|---|---|---|
| small only | 12 of 15 | 0.023 USD | 11% |
| rules | 14 of 15 | 0.099 USD | 44% |
| learned | 15 of 15 | 0.221 USD | 99% |
| large only | 15 of 15 | 0.223 USD | 100% |

**The learned router missed the cost goal even here.** It lets at most 5% of the known wrong steps through. The training forms had only 27 wrong steps among 333, and a few of them looked just like right ones, so it learned to ask the large model nearly always. On the training steps, this is what a less strict setting would do:

| `--missed` | Steps that go to the large model | Wrong steps let through |
|---|---|---|
| 0.05 (default) | 94% | 1 of 27 |
| 0.1 | 89% | 2 of 27 |
| 0.2 | 53% | 5 of 27 |
| 0.3 | 33% | 8 of 27 |

With real models, choose this value before looking at the test forms. Otherwise the test no longer says anything.
