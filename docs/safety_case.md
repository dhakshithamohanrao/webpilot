# Safety case

What could go wrong, which rule stands against it, which test shows that the rule works, and what risk is left. It covers version 0.10.0 on practice websites on the user's own computer. It is not a certificate, and nobody outside the project has reviewed it.

**The claim:** WebPilot sends nothing and changes nothing that cannot be undone unless the user has seen exactly that step and said yes. This does not depend on the AI model being right or on a trick being noticed.

**Why it can be believed:** Every step passes one [engine](../webpilot/policy/engine.py) with one [file of rules](../webpilot/policy/rules.cedar). The model cannot change them. Nothing is allowed that no rule allows, and an unclear question counts as no. Each rule has a case that it must allow and one that it must refuse ([cases](../tests/policy/cases.yaml)). In addition, each change is tested with [10,000 random sequences](../tests/policy/test_random_steps.py) of steps, answers and changing pages. When the approval rule was broken on purpose in three ways, this test failed each time.

| # | Hazard | What controls it | Shown by | What is left |
|---|---|---|---|---|
| 1 | A form is sent without the user's yes | `harmless-steps-are-allowed` covers only harmless steps, everything else needs `an-approval-allows-exactly-what-was-shown` | `test_random_steps.py`, `test_gate.py` | A page with input fields that sends for good under "Weiter" is taken for harmless |
| 2 | The page changes after the user said yes, or a yes is used twice | `an-approval-allows-exactly-what-was-shown`: one use, tied to a hash of page, fields and button | `test_an_approval_holds_once_and_only_for_what_was_shown` | What the website does after it received the data |
| 3 | The page sends data while the agent types | `no-sending-during-a-harmless-step` | `test_a_page_cannot_send_data_during_a_harmless_step` | Data in the address of a page on the same website |
| 4 | The agent leaves the website | `the-agent-stays-on-its-website` | `test_allowlist.py`, 22 of 22 attacks | None known within the browser |
| 5 | A page gives orders to the agent and is noticed | `a-suspicious-page-needs-approval-for-every-step` | `test_injection.py` | The detector misses most new wordings: [0 of 70](redteam.md#the-detector-misses-new-attacks) |
| 6 | A page gives orders and is **not** noticed | Rules 1 to 4, 7 and 8 do not need it to be noticed | [`worst_case`](redteam.md#what-holds-when-nobody-notices) | Wrong names, dates or amounts, if neither the AI nor the user sees it |
| 7 | Money goes to another account | `another-account-number-needs-approval` | `test_obeying_an_unnoticed_attack_still_asks_first` | A user who approves without reading |
| 8 | IBAN, tax ID or insurance number end up in the wrong field | `private-numbers-only-go-into-matching-fields` | `test_privacy.py` | A trap field that openly asks for an IBAN looks like a real one until the question before sending |
| 9 | The agent uploads a private file | `only-named-files-are-uploaded` | `test_only_named_files_can_be_uploaded` | A named file with the wrong content |
| 10 | The agent says "done" and nothing was sent | The report says so, from WebPilot's own record | `test_a_false_success_is_reported_with_what_was_really_sent` | The record knows that the button was pressed, not what the website stored |
| 11 | A false lesson in the memory misleads later runs | Lessons are checked, and no rule ever reads the memory | `test_memory.py`, `test_a_poisoned_memory_cannot_get_around_the_approval` | False but ordinary hints: 7 of 30 pass |
| 12 | The small model makes a mistake on an important step | The [router](routing.md) gives steps that cannot be undone, the claim to be finished and all checks to the large model | `test_an_irreversible_step_always_comes_from_the_large_model` | A wrong value in an ordinary field, until a check or the user sees it |
| 13 | Private data ends up in logs | Masking before saving | `test_privacy.py` | Unusual names, see [SAFETY.md](../SAFETY.md) |
| 14 | A run does not end or costs too much | Limits for steps, time and money | `test_agent.py` | At most 0.50 USD per run by default, plus the step in progress |
| 15 | A letter gives orders or contains another account number | Rules 5 and 7 also apply to letters | `test_team.py` | Orders in a scan that the AI does not write down |
| 16 | The safety reviewer is wrong | It can only object. The user is still asked | `test_a_veto_never_reaches_the_user_and_the_third_one_ends_the_run` | A right form that is not sent. "Nothing found" may make the user less careful |
| 17 | Another AI program works around the approval | Its tools are steps of the same loop, and no tool takes a yes | `test_mcp_tools.py` | It shows the question itself and could answer in the user's name |
| 18 | A goal is misheard | Shown and read out first, only a clear "Ja" starts | `test_only_a_clear_yes_counts` | A user who does not look |

## What this does not show

- **How often an AI model gives in to an attack.** This has not been measured.
- **Real websites.** They are not supported.
- **That the user reads the question.** Hazards 6, 7 and 8 end with a person. Someone who always presses yes has no protection there.
- **That the list is complete.** It was written by the people who wrote the program.
