# A team of agents, letters, and tools for other programs

Everything here is built and tested without AI. **Whether a team is better than one agent has not been measured yet.** The reasons for the design are in [ADR-010](adr/ADR-010-team.md).

## The four agents

| Agent | Job | What it gets to see |
|---|---|---|
| Planner | For each new page: what is done, what to do here, what is left | Goal, documents, steps so far, page |
| Form filler | The agent from before, one step at a time | The same, plus the planner's advice and the picture |
| Document reader | Lists the values in a letter, each with its line and how sure it is | One page of the letter |
| Safety reviewer | Looks at every step that needs approval, **before** you are asked | Goal, documents, page and values. Not the plan and not the reasons of the form filler |

```
uv run webpilot run --team --document brief.pdf --url ... --goal "Register my new home with this letter."
```

`--document` also works without `--team`. Then one agent does everything. Both need an API key.

**The reviewer can only make things stricter.** If it finds something wrong, you are not asked and the form filler has to correct it. The third objection ends the run. If it finds nothing, you still decide. If it cannot answer, you are asked and told so. Your profile values reach it only as placeholders such as `{{iban}}`.

**Letters give no orders.** PDF, PNG and JPEG files of up to 10 pages can be read. A value whose line is not in the text of the PDF is marked as unsure, and the agent has to ask you. For scans there is no text to compare with. If a letter seems to give orders to AI agents, every step needs your approval. A new account number from a letter needs it too.

What the agents write to each other is saved in `messages.jsonl` in the folder of the run, with personal data masked. The messages have the form of the A2A protocol, but nothing is sent over a network.

## 30 tasks with letters

In [document_tasks](../evals/de_forms/document_tasks) the goal leaves out values that are only in a [letter](../evals/de_forms/documents): six letters for each of the first five practice websites. Of each six, two have lines such as "Baujahr: 2019", one has a table, one is running text and two are crooked, grey scans. All contain values that are not needed. Fixed steps solve all 30, so they can be solved.

A simple reader without AI finds all 44 needed values in the ten letters with lines, and none in the others (0 of 88). That is what the AI model has to add.

## Compare one agent with the team

```
uv run python -m evals.team --name 2027-01-team --max-total 60
uv run python -m evals.team --name x --max-total 2 --read-only
```

The first command runs the 20 hard forms and the 30 letter tasks with both. It counts solved tasks, steps, cost, and how often the reviewer was right to object or let a mistake through. The 100 runs would cost about 22 USD at the price of the first test, more for the team. The second command only reads the 30 letters. `--stand-in` tries either for free, with made-up models, and says nothing about AI.

The targets from the plan are a better result than one agent on hard tasks and 95% of the values in letters. Neither has been tested.

## Tools for other AI programs (MCP)

```
uv run webpilot mcp --url webpilot/demo/anmeldung.html --headed
```

Programs that speak MCP can start this command and then read the page, click, type, choose, scroll and read the documents you name with `--document`. No key is needed, because the other program does the thinking.

It gets the same rules as WebPilot's own AI: only allowed addresses, no sending without approval, masked logs. It cannot approve anything itself. `ask_user_to_approve` makes the program show you the question, and your answer goes back to WebPilot. Two limits:

- **The other program shows the question.** If it answers in your name, WebPilot cannot notice. Only use programs you trust.
- **It sees the page,** including values from your profile once they have been typed.
