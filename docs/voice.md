# Speaking the goal in German

You can say what you want instead of typing it. The recording is turned into text on your own computer and not kept. **It has not been tested with real voices yet.**

## Set it up

```
uv sync --group voice
uv run --group voice webpilot voice setup
```

This downloads 530 MB: the speech model (faster-whisper, size "small") and a German computer voice (Piper, "thorsten"). Then start the web page with `uv run --group voice python -m api --open`. With *AI model* chosen, a button *Speak the goal in German* appears under the goal.

1. Say the goal. The text appears in the goal field, where you can correct it.
2. WebPilot reads it back, and shows the same words on the page.
3. Press *Answer "Ja"* and say it, or press *Start*. Only a clear yes counts: "Ja, aber …" starts nothing.

A spoken yes only starts a run. Submitting a form still needs a click on the approval card.

In the terminal, `webpilot run --goal-audio goal.m4a --url ...` takes a recording. There the answer is typed.

## What fixed rules add

| Said | Text |
|---|---|
| vierzehnter März zweitausendsiebenundzwanzig | 14.03.2027 |
| acht null drei drei eins | 80331 |
| Meier, M wie Martha, E wie Emil, Y wie Ypsilon, E wie Emil, R wie Richard | Meyer |

When WebPilot reads the goal back, it says postcodes and account numbers digit by digit.

## First numbers, with a computer voice

[50 sentences](../evals/voice/sentences.yaml) were read by the computer voice and turned back into text, on 28 December 2026.

| | Result |
|---|---|
| Word error rate | 7.7% |
| Sentences in which every important value is right | 45 of 50 (90%, 95% interval 79% to 96%) |

Read this with care. The computer voice speaks clearly and without background noise, but it also mispronounces some words. The rules and the list of hint words were improved after looking at these same sentences: the first two rounds gave 40 and 42. The voice also sounds a little different each time, so the number moves without any change. "Every value right" allows other mistakes in the sentence. Spelled names and unusual street names are the weakest part.

One sentence takes about 3 to 6 seconds on a desktop computer without a graphics card. Set `WEBPILOT_VOICE_SIZE=medium` before the setup for a larger model. It was not tried.

## Measure it with real voices

1. Read the 50 sentences aloud and record each one, with a phone or the recorder of Windows. Only record people who agreed to it.
2. Name the files `01.m4a`, `02.m4a` and so on, and put them into a folder `recordings`. Git ignores this folder.
3. Run `uv run --group voice python -m evals.voice.score recordings`. This is free.

The plan also asks how many forms are solved from a spoken goal compared with a typed one. That needs an AI model and has not been run.
