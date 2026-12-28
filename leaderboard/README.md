# Results page

[index.html](index.html) is made from the files in this folder. It is not online: download it and open it in a browser.

To add a result:

1. Run `python -m deforms.run --out my_agent.jsonl -- my_agent` ([how](../packages/deforms/README.md)).
2. Put `my_agent.jsonl` here, and next to it `my_agent.json`:
   ```json
   {"agent": "My agent 1.0", "model": "name of the model", "date": "2027-01-15", "link": "https://...", "forms": "my_agent.jsonl"}
   ```
3. Run `uv run python -m evals.leaderboard` and open a pull request.

Only results with all 152 test tasks, each tried equally often, are ranked.
