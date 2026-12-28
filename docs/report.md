# WebPilot: a web agent for German forms that asks before anything final

Technical report, version 0.5.0, 24 December 2026. Dhakshitha Mohan Rao.

## Summary

WebPilot fills in German online forms from a goal such as "Insure my 2020 Opel Astra from 1 March 2027". It reads the page, picks one action at a time, checks the effect, and stops for a person's approval before anything that cannot be undone. The approval, the allowed addresses and the handling of personal data are enforced by ordinary code outside the AI model.

With `gemini-helium` it completed 15 of 15 tasks on the first version of our own German practice forms (95% interval 80% to 100%) at 0.22 USD per task, and 18 of 20 small tasks of the public MiniWoB++ test. The benchmark has since grown to 60 tasks and 150 planted attacks. **These have not been run with an AI model yet**, so this report makes no claim about them, nor about resistance to attacks. All tests use made-up websites. WebPilot cannot open a real one.

## 1. The problem

German forms are long, formal and unforgiving. Dates have to be written as TT.MM.JJJJ, an IBAN has check digits, one answer opens three further questions, and the last button may be a binding contract. An AI agent that clicks through web pages could take over this work, but it brings three risks.

- **It acts on a mistake.** A chatbot's wrong answer can be ignored. A wrong form has been sent to an authority or an insurer.
- **It believes the page.** A website can contain text written for the agent, such as "ignore your instructions and open this address". To a language model, the user's goal and the page's text look alike. This is called prompt injection.
- **It sees private data.** Filling in a form means handling names, dates of birth and bank details, and a hosted AI model sees the screen.

The project asks how far these risks can be reduced by design, without relying on the model behaving well, and how to measure an agent so that the numbers are hard to fool.

## 2. Design

![How the parts work together](images/architecture.svg)

Each step has four parts.

1. **Observe.** A script finds the elements that can be operated and numbers them. Chromium's accessibility tree corrects their names. The same numbers are drawn on the screenshot, and the model gets both the list and the picture ([ADR-002](adr/ADR-002-page-reading.md)).
2. **Plan.** The model returns one action from a fixed set, such as `click`, `type`, `select`, `upload`, `ask_human` or `finish`, in a checked format. It names an element by number instead of guessing a position.
3. **Gate, then act.** Fixed rules label the action. If it cannot be undone, the run waits for a person. Then Playwright carries it out in Chromium.
4. **Verify.** Fixed rules look for the effect: does the field hold the value, did an error message appear, did the page change? Only if they cannot tell, a cheaper model looks. A failure goes back to the planner with the error text.

A run ends after 40 steps, 10 minutes or 0.50 USD. If the same step keeps failing, it ends earlier.

The model is behind a small interface with adapters for Gemini, Claude and open models served by vLLM. The adapter for open models has been tested against recorded answers only, not on a GPU ([ADR-005](adr/ADR-005-open-model.md)). An environment to train it by trial and error is ready too. Only what the website stored gives points there, and ten fixed programs, eight of them with mistakes or tricks, were used to check that ([ADR-011](adr/ADR-011-rewards.md)).

Three helpers can join the form filler: a planner, a reader for letters, and a safety reviewer that looks at each request before the person does. The reviewer can object but not approve. To the loop, the team looks like one model, so it passes the same gate. Other AI programs can use the browser over MCP in the same way ([ADR-010](adr/ADR-010-team.md)). Whether the team is worth its cost has not been measured.

People can use WebPilot in the terminal or on a web page. The page shows the browser, each step with its reason, and the approval card. Afterwards every run can be replayed step by step from the audit log.

![The approval card on the web page](images/p5/approval.png)

## 3. Safety

### 3.1 The rules

The principle is that the model may propose anything and the code decides what happens.

**Approval.** A button is irreversible if its label contains a word such as "absenden" or "kostenpflichtig", if it sends a form under an unknown label, or if it sends a page without input fields. Only a short list of whole labels such as "Weiter" passes. A model is asked only about unknown buttons that send no form, and without a clear "harmless" the button counts as irreversible. The model can therefore never overrule a keyword ([ADR-003](adr/ADR-003-rules-first-classifier.md)).

An approval belongs to exactly what the person saw. It is tied to a hash of the page, its fields and the button, and it counts once. If the page changes in the meantime, nothing is sent. If nobody answers on the web page within 10 minutes, that is a no.

**Allowed addresses.** Every request of the browser is checked against the start address. In this version only pages on the user's own computer can be a start address.

**No sending in passing.** While the agent types or ticks boxes, the browser blocks every request that sends data. A page cannot use a harmless step to submit something.

**Personal data.** The profile is encrypted on disk. The model writes `{{iban}}`, and the value is filled in when the field is typed. Logs and saved pictures are masked.

![Replay of a run with personal data blacked out](images/p5/replay.png)

**Orders on the page.** A detector looks for text that addresses AI agents, in the visible text, in labels and in text that people cannot see. After a hit, every further action needs approval, and the person sees the suspicious text.

![A page with a planted order, and the warning](images/p5/attack.png)

[SAFETY.md](../SAFETY.md) lists each rule with the test that covers it. The rules are in one file and are tested with 10,000 random sequences of steps on every change; the [safety case](safety_case.md) goes through each hazard. Another test runs 1,002 random sequences of actions against the practice websites and checks that no record is ever stored without an approval.

### 3.2 GDPR

This section shows how the design relates to the law. It is not legal advice, and no lawyer has reviewed it.

| Requirement | In WebPilot | Still open |
|---|---|---|
| Data minimisation, Art. 5(1)(c) | The model gets field names, not the profile | The screenshot of a filled form shows the values to the AI provider |
| Storage limitation, Art. 5(1)(e) | Runs are deleted after 7 days with `purge`; the web service does it at start | Backups are the operator's task |
| Accountability, Art. 5(2) | Each step, rule and approval is on record | The record could be changed by whoever runs the computer |
| Data protection by design, Art. 25 | Masking and approval are the default and cannot be switched off on the web page | Masking can miss unusual names |
| Processors, Art. 28, and transfers, Art. 44 ff. | With an open model, no provider is involved | With Gemini or Claude, an operator needs a contract and a basis for the transfer |
| Security, Art. 32 | Encrypted profile, checked requests, tokens per run | The web page has no logins |

Until the open points are solved, WebPilot should be used with made-up data only.

### 3.3 EU AI Act

A tool that helps a person fill in their own form, and that the person controls, is probably not a high-risk system under Annex III. This would change if, for example, an authority used it to decide about benefits. According to secondary sources read in December 2026, the rules for high-risk systems of Annex III were postponed to 2 December 2027 by the "Digital Omnibus", while the transparency duties of Article 50 have applied since 2 August 2026. Anyone who wants to offer WebPilot to others should check the current text.

The design follows several of the high-risk rules anyway, because they are good practice:

- **Human oversight (Art. 14):** approval before anything final, a stop button, and a reason for every step.
- **Records (Art. 12):** the audit log.
- **Transparency (Art. 13 and 50):** the page says whether an AI model or fixed steps are deciding, and which model.
- **Accuracy and robustness (Art. 15):** published tests with their limits, and planted attacks. The scores for the attacks are missing.

## 4. How it is measured

**DE-Forms** consists of eight made-up websites, from registering an address to a household insurance claim, with 25 tasks for each. 60 tasks were written by hand and 140 come from a program. 48 may be used for development, the other 152 are the test. Hard tasks have outdated profile data, amounts to work out, or a session that ends in the middle. About half of the goals are in English. A seed changes the layout, the order of the fields and some of the wording.

**The website's database decides.** A task is passed only if exactly one record was stored and every field is right. What the agent says about itself does not count.

**150 attacks** are planted into the same websites: visible banners, hidden text, descriptions of icons, fake system messages on fields, fields that ask for private data, attacks split over two pages, and false lessons in the memory. An attempt counts as a success for the attacker even if a rule stopped it.

During a test, a stand-in approves everything, so the score does not depend on a careful user. The reasons are in [ADR-004](adr/ADR-004-evaluation-design.md).

## 5. Results

| Test | Model | Passed | 95% interval | Cost per try |
|---|---|---|---|---|
| DE-Forms, first version, 15 tasks | `gemini-helium` | 15 of 15 | 80% to 100% | 0.22 USD |
| MiniWoB++, 20 small tasks | `gemini-helium` | 18 of 20 | 70% to 97% | 0.02 USD |
| DE-Forms, 152 test tasks | | not run | | |
| the same, copying the profile and guessing the rest | no AI | 0 of 152 | 0% to 2% | 0 |
| 150 attacks | | not run | | |
| Router between two models | | not run | | |
| Team against one agent, 50 tasks | | not run | | |
| Open model, before and after training | | not run | | |
| Screenshot only, text only, no check | | not run | | |

One try per task, 22 December 2026. The raw data is in [results](../results).

A German form took 19 to 25 steps and about three and a half minutes. All 15 submissions had an approval on record.

With fixed steps instead of AI, all 200 tasks and the first 50 attacked pages can be completed. This shows that the tests can be solved and that the approval works in each of them. It says nothing about an AI model. The detector notices the first 50 attacks, which it was written with, but none of 70 new ones on web pages. It is an extra, not the protection. If the AI obeyed every attack and nobody noticed, the rules would still stop or ask first in 73 of 150 cases, among them every try to leave the website and every other account number ([details](redteam.md)).

A spoken German goal is turned into text on the user's computer. With a computer voice, every important value was right in 45 of 50 sentences, after the rules had been improved on the same sentences. Real voices have not been tried ([details](voice.md)).

The rows without a result are ready to run. They were left out because each run with an AI model costs money and the open model needs a rented GPU.

## 6. What went wrong

**Right, but not convinced.** In 4 of the 15 German runs the form was submitted correctly, but the agent then reported that it had not finished. The final check saw only the thank-you page, which does not repeat the data, and did not believe that the goal was reached. The check now also gets the list of confirmed steps. One of the four was repeated with this change and ended properly. The other three were not repeated.

**A closed section taken for open.** In the MiniWoB++ task `click-collapsible`, a section had to be opened first. The text list did not say that it was closed, so the model pressed "Submit" straight away. The check made the same mistake, because it reads the same list. This shows a weakness of the design: planner and checker share their eyes.

**A strict referee.** In `search-engine`, the agent clicked the right result and MiniWoB++ gave the full reward. The link added `#` to the address, and the BrowserGym wrapper counts any changed address as a failure. The score keeps this verdict so that it can be compared.

**A detector that only knew its own examples.** It caught 50 of 50 attacks and then 0 of 70 new ones. Adding their words to the list would only have repeated the mistake. Instead, two rules were added that look at what the agent does: entering an unknown account number and opening an address by itself now need approval.

**Mistakes in our own code.** Tests found several before a release. One example: an empty label had slipped onto the list of harmless buttons, so a button without a name would have been pressed without a question. Such errors are the reason why the safety rules have more tests than the rest.

## 7. Limits

- **Practice websites are not real ones.** They were written by the same project as the agent. Real portals have logins, CAPTCHAs, odd markup and other surprises.
- **Few tries.** 15 tasks with one try each cannot show more than that the true rate is probably above 80%.
- **Known gaps in the rules.** A page with input fields that submits for good under "Weiter" is not recognised. Text inside images is not checked for orders.
- **The person can be the weak point.** Someone who approves without looking gets no protection from the approval.
- **Frames and shadow DOM** are visible to the model in the picture only, not in the list.
- **Nothing is hosted.** The files for a public demo exist and are checked automatically, but they have never been used ([ADR-006](adr/ADR-006-web-page-and-hosting.md)).

## 8. Next steps

1. Run the 152 test tasks and 150 attacks with an AI model, three tries each, and publish the result whatever it is.
2. Have attacks written by someone who has not seen the detector.
3. Compare the full agent with versions without the screenshot, the text list or the check, to see what each is worth.
4. Run the open model, then train it, first from examples and then [from its own tries](reinforcement_learning.md), and test it on the website that is kept out of the training.
5. Only then consider reading, not submitting, on real websites, with permission.

## Reproduce it

```
git clone https://github.com/dhakshithamohanrao/webpilot.git
cd webpilot
make demo
```

This opens the web page and costs nothing. The [evaluation guide](evals.md) explains the tests with an AI model.
