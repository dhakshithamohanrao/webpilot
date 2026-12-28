---
license: mit
language: [de, en]
pretty_name: DE-Forms
size_categories: [n<1K]
tags: [web-agents, forms, benchmark, prompt-injection]
---

<!-- Draft for Hugging Face. It has not been uploaded. -->

# DE-Forms 2.0

200 tasks on eight made-up German websites. An agent fills in a form from a goal and the profile of an invented person, and passes only if the website stored exactly one record with every field right.

The tasks alone are not enough to run the test, because the websites are programs. Get both from [the repository](https://github.com/dhakshithamohanrao/webpilot/tree/main/packages/deforms).

| Column | Content |
|---|---|
| `id`, `portal`, `difficulty`, `language` | which website, easy to hard, language of the goal |
| `goal` | what the person wants |
| `profile` | made-up personal data |
| `files` | names of the files to upload |
| `expected` | the record that has to be stored |
| `seed`, `one_page`, `expire_at` | layout, one or several pages, page on which the session ends |

Build and tune only on the 48 development tasks. The answers of the other 152 are public. How the tasks were made and what they are not suitable for: [datasheet](https://github.com/dhakshithamohanrao/webpilot/blob/main/docs/datasheet.md).
