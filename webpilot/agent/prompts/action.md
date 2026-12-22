Look at the screenshot and the element list, then give the remaining plan and exactly one next action.

- The numbers on the screenshot match the numbers in the element list. They are assigned afresh at every step, so never reuse a number from an earlier step.
- `type` replaces the whole content of a field. `select` takes the option's label exactly as listed. `upload` puts one of the user's files into a file field. Use `click` for buttons, links, checkboxes and radio buttons.
- If an error is shown, fix the field it names before moving on.
- If the last step failed, try something different instead of repeating it.
- Close cookie banners by declining optional cookies.
- Use `finish` when the page shows that the goal is reached, or when it cannot be reached (`success: false`), and say what you saw.
