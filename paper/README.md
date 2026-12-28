# Draft paper

[deforms_draft.pdf](deforms_draft.pdf) is a draft of the paper about DE-Forms and WebPilot, made from `main.tex`. It has not been reviewed or submitted anywhere. The experiments with an AI model that are still missing are listed in it as "not run".

No result is typed by hand. `build.py` reads the stored results and writes `generated/`, and a test fails if the two do not match:

```
uv run python -m evals.checks_without_ai      # measures again what needs no AI (about 1 minute)
uv run python paper/build.py                  # writes generated/
cd paper && latexmk -pdf main.tex             # needs LaTeX
```

Each change on GitHub also builds the PDF: open the latest [CI run](https://github.com/dhakshithamohanrao/webpilot/actions) and download `paper`.
