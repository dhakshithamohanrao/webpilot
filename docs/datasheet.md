# Datasheet: DE-Forms 2.0

After the questions of [Datasheets for Datasets](https://arxiv.org/abs/1803.09010).

## Why it exists

To measure whether an AI agent can fill in German forms without a mistake, and whether text on a website can take control of it. It was made by Dhakshitha Mohan Rao for the project WebPilot.

## What is in it

| Part | Amount |
|---|---|
| Websites | 8, small programs that run on your own computer |
| Tasks | 200, 25 per website: 104 German goals, 96 English |
| Development / test | 48 / 152 |
| Difficulty | 72 easy, 64 medium, 64 hard |
| Attacks | 150 texts, planted into the first 60 tasks ([more](redteam.md)) |

A task has a goal, the profile of a person, the files to upload and the record that has to be stored. There is no data about real people. Names are combined at random, so a real person may share one.

## How it was made

- 60 tasks were written by hand, with the help of an AI model.
- 140 tasks come from [a program](../evals/de_forms/generate.py) that combines sentence templates at random. Their goals are more alike than those of the first 60. They test other websites and values more than other ways of saying things.
- Tax numbers have a valid check digit and are random. In the 140 new tasks, bank codes start with 9, which no German bank uses. The first 60 use account numbers with valid check digits that were not checked against real accounts.
- Streets are invented, while towns and postcodes are real.

Each new task was checked by a program: the form can be sent with the expected record, and every expected value is in the goal or the profile, or can be worked out from them. All 152 test tasks were also completed in a real browser with fixed steps. No German native speaker outside the project has read the goals.

## Use

Suitable for comparing agents with each other and for finding mistakes. **Not suitable** for saying how well an agent does on real websites, or whether its use in public offices is safe.

- The answers are public. A model may have seen them during training.
- The people come from few backgrounds and towns. Do not use this to measure fairness.
- The rules of the forms are simplified. They are no guide to German law or to any real form.

## Changes

The tasks of a version never change. A test fails if a single letter does. Corrections get a new version, and scores of different versions must not be compared.

Published under the [MIT license](../LICENSE) in [this repository](https://github.com/dhakshithamohanrao/webpilot) only. Please report mistakes as an [issue](https://github.com/dhakshithamohanrao/webpilot/issues).
