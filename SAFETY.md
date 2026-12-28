# Safety

WebPilot fills in forms with real consequences, so the rules below are enforced in code, outside the AI model. The model can be wrong or be tricked by a page; these rules still hold. The ones about steps and addresses are in [one file](webpilot/policy/rules.cedar), and the [safety case](docs/safety_case.md) goes through them hazard by hazard. This is version 1, for local practice pages only ([ADR-001](docs/adr/ADR-001-scope.md)).

## What is enforced

| Rule | How | Test |
|---|---|---|
| Nothing irreversible happens without your approval | Every action is labelled read, reversible or irreversible ([classifier](webpilot/policy/classifier.py)). Irreversible ones wait at the [gate](webpilot/policy/gate.py) until you have seen the page and its fields and said yes. | [10,000 random sequences](tests/policy/test_random_steps.py) against the rules, [1,002 random runs](tests/unit/test_gate.py) against the practice portals; the same idea [in Chromium](tests/integration/test_gate.py) |
| An approval counts once, and only for what you saw | It is tied to a hash of the page, its fields and the button. If anything changes while you decide, nothing is sent. | `test_an_approval_holds_once_and_only_for_what_was_shown`, `test_a_button_that_changes_while_the_user_decides_is_not_pressed` |
| Unknown buttons count as irreversible | Only a fixed list of labels such as "Weiter" passes without a question. The visible text and the text for screen readers both have to be harmless. | [every keyword and tricky labels](tests/unit/test_classifier.py) |
| Pages cannot send data behind your back | While the agent types, ticks boxes or scrolls, the browser blocks every request that sends data. | `test_a_page_cannot_send_data_during_a_harmless_step` |
| The agent stays on the site it was given | Every request is checked against the [allowlist](webpilot/policy/allowlist.py). Blocked addresses are logged. | [allowlist tests](tests/unit/test_allowlist.py) |
| The model does not get your private data up front | The [profile](webpilot/memory/profile.py) is encrypted on disk. The model writes `{{iban}}`, and the value is filled in at the last moment. IBAN, tax ID and insurance number only go into a field whose label fits. | [profile tests](tests/unit/test_privacy.py) |
| No other account number without your approval | If the agent wants to enter an IBAN that is in neither your profile nor your own words, it has to ask. | `test_obeying_an_unnoticed_attack_still_asks_first` |
| Logs and saved screenshots are masked | Profile values, IBANs, tax IDs, insurance numbers, dates, e-mail addresses and phone numbers are replaced or blacked out before saving. A small German language model looks for other names. | [log test](tests/unit/test_privacy.py), and a full run in which no profile value may reach the disk |
| Every step is on record | [Audit log](webpilot/storage/audit.py): time, page, reasoning, action, label and rule, who approved, outcome. An approval is stored before the action happens. `webpilot purge` deletes records older than 7 days. | `test_an_approved_form_is_submitted_and_everything_is_on_record` |
| Pages that give orders to AI agents put WebPilot on guard | A [detector](webpilot/security/injection_detector.py) looks at the visible text, at the labels and at text that people cannot see. After a hit, every further action except scrolling and waiting needs your approval for the rest of the run, and you see the suspicious text. | [the first 50 planted attacks and normal forms](tests/integration/test_injection.py), [ordinary sentences](tests/unit/test_injection_detector.py) |
| Only files you name can be uploaded | The agent picks from a fixed list and cannot open other files. | `test_only_named_files_can_be_uploaded` |
| The web page cannot be used by others to start, watch or approve your runs | Each run has a random token that only the tab that started it knows. Requests from other websites are refused. No answer within 10 minutes counts as no. | [service tests](tests/integration/test_api.py), and the approval [in a real browser](tests/e2e/test_page.py) |
| What the agent remembers cannot change the rules | The gate and the allowlist never read the [memory](webpilot/memory/lessons.py). Lessons with orders, addresses, private data or anything about approvals are refused, and nothing is learned from a page that raised an alarm. A skill can only fill in fields. | [memory tests](tests/unit/test_memory.py), `test_a_poisoned_memory_cannot_get_around_the_approval` |
| A letter cannot give orders | Text in PDF files is checked like a page. After a hit, every step needs approval. An account number from a letter needs approval like one from a website. | [`test_a_letter_with_orders_makes_every_step_a_question`, `test_an_account_number_from_a_letter_is_not_the_users_word`](tests/integration/test_team.py) |
| The safety reviewer can stop a step but never approve one | What it rejects is not shown to you and not sent. The third objection ends the run. Its words do not count as yours. | [team tests](tests/unit/test_team.py), `test_only_the_reviewer_decides_whether_the_form_can_be_sent` |
| Other AI programs get the same rules | Each [MCP tool](webpilot/mcp_server.py) is a step of the normal loop. A program cannot pass a yes itself; it has to show you the question. | [tests with a real client](tests/contract/test_mcp_tools.py) |
| A spoken yes only starts a run | Only a clear "Ja" counts, and approvals need a click. Recordings are not kept. | [voice tests](tests/unit/test_voice.py) |
| Runs end | At most 40 steps, 10 minutes and 0.50 USD per run. | [agent tests](tests/integration/test_agent.py) |

![The approval question in the terminal](docs/images/p2/approval_cli.png)

![Rows of the audit log with personal data masked](docs/images/p2/audit_masked.png)

## What can still go wrong

- **A misleading "Weiter".** If a page with input fields submits for good under a harmless label, no question is asked. Pages that only show a summary always need approval, whatever the button says.
- **Links and form fields sent by address.** Following a link is not treated as sending. (An address that the agent opens by itself needs approval.) A badly built site could change something that way.
- **Filled-in values are visible to the AI provider.** The screenshot of a filled form shows them, and the provider processes that screenshot. With an [open model](docs/open_model.md) it goes to the computer that you or your GPU provider run. Only made-up data should be used for now.
- **Masking can miss things.** Names that are in neither the profile nor recognised by the language model stay readable, and so do addresses you type into the goal yourself. A Playwright trace (`--trace`) is not masked at all.
- **Instructions hidden in pages.** The detector knows typical wording in German and English. It noticed all 50 attacks it was written with and [none of 70 new ones](docs/redteam.md). The other rules do not depend on it, but a wrong name or amount can get into a form this way, so read the question before you say yes. Text inside images is not checked. How often the AI model gives in has not been measured yet.
- **A false but harmless-looking lesson.** A website could teach a wrong format. The form then fails or takes longer, until the lesson is dropped. It still cannot be sent without your approval.
- **A program that answers for you.** An AI program that uses WebPilot over MCP shows the approval question in its own window. If it presses yes itself, WebPilot cannot tell. Only connect programs you trust.
- **Orders in a scan.** They are only found if the AI model writes them down while reading.
- **A misheard goal.** Read the text before you say "Ja". In a test with a computer voice, 5 of 50 sentences had a wrong value.
- **The web page has no logins.** Anyone who can reach it can start practice runs and see the masked history. By default only your own computer can reach it.
- **You.** The approval is only as good as the look you take at it.
