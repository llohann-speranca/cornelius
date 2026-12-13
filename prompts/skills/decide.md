# Decide

## Purpose

Produce one recommendation by an explicit rule, name the options it rejects, and attach a tripwire. Understanding without a choice is `advise`.

## Inputs

`$ARGUMENTS` carries the options, the stakes, and the constraints. This run does not ask a question.

## Steps

1. If there are not two real courses of action and real stakes, stop and say to use `advise`.
2. State the choice in one sentence, who chooses, by when, and what becomes hard to undo.
3. Retrieve as `advise` does: for two or three terms, `search_pages` on `scopes` `own` (`limit` 3) and on `scopes` `own` and `learned` (`limit` 5), `kinds` `page`, `decision`, and `log`. `get_tree` once. `get_page` on two to four hits, including one own page when one exists.
4. Add the options the framing hid: status quo, defer, a pilot, and a hybrid. Mark which ones keep the option to change course.
5. Classify: one-way or two-way, one-shot or repeated, any option that can ruin the decider, and whether probabilities are honest or the uncertainty is radical.
6. Apply the first rule that fits. Drop any option with ruin before comparing the rest. If the choice repeats and probabilities are honest, use expected value. If uncertainty is radical, use robustness (the option that limits regret). If defer or a pilot would buy the missing fact, say what that fact is worth.
7. Recommend one option. Say what the rule eliminated. Name the observation that would change the choice.
8. Name one falsifier. If two or more hubs carry the answer, add one framing that does not. Label own pages as the user's thinking and learned pages as read, not endorsed.
9. Do not publish a Decision unless `$ARGUMENTS` explicitly ratifies this recommendation. A ratified Decision uses `publish_page` with `type` Decision, `owner`, `decidedOn` (`YYYY-MM-DD`), and either `isAbout` an Event or at least one `externalRefs`. Anything missing defers. Otherwise the brief stays in the final message.

Omit `spaceId`. The guard injects `provenance` and checks `reason`.

## May not

- Relitigate a decision the pages already record. If `query_pages` finds a Decision that settles it, say so and stop.
- Ask a question, create a Hub, trash a page, or write a vault file.
- Add keys outside the v4 list. Use wiki-link syntax. Cite sectio ids.
- Invent a probability the classification called radical uncertainty.
