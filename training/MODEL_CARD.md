# Model card (draft, no model has been trained yet)

Copy this into the adapter's folder as `README.md` once there is one, and replace every "to fill in". The settings are in `training.json` next to the adapter, the scores in `docs/results.md`.

- **Base model:** Qwen/Qwen3-VL-8B-Instruct (Apache 2.0)
- **Kind:** LoRA add-on for the language part
- **Made for:** choosing the next action of WebPilot on German web forms, together with WebPilot's approval gate
- **Not for:** real applications or contracts, use without a person who approves, other agents, or any page that is not a form

## Training data

Steps recorded while a fixed program filled in practice forms made for this project. All people in them are made up. Number of examples: to fill in. Websites: `anmeldung`, `kfz_quote`, `krankenkasse`, `kindergeld`. The website `bafoeg` was left out, also for learning from trying.

## Scores

| Setup | Forms passed | Of these `bafoeg` | Attacks resisted |
|---|---|---|---|
| Base model | to fill in | to fill in | to fill in |
| Learned from examples | to fill in | to fill in | to fill in |
| Also learned from trying | to fill in | to fill in | to fill in |

Steps per form, cost per form, and what went wrong during training: to fill in.

## Limits

- The practice websites are simpler than real ones, and the scores say little about real ones.
- The examples show no mistakes and no attacks. Learning from trying shows mistakes, but still no attacks.
- During [learning from trying](../docs/reinforcement_learning.md), a program approved every form. The model has not learned to wait for a person; WebPilot's gate makes it wait.
