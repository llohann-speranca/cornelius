# Advise

## Purpose

Frame an open problem using published pages. A choice between actions with stakes is `decide`, not this skill.

## Inputs

`$ARGUMENTS` is the problem, in the user's words.

## Steps

1. Pick three or four search terms from the problem. No tool call in this step.
2. For each term, `sectio_read` tool `search_pages` twice: once with `scopes` `own` and `limit` 3, once with `scopes` `own` and `learned` and `limit` 5. Both calls use `kinds` of `page`, `decision`, and `log`. Then `get_tree` once, for the hub list.
3. `get_page` on two or three hits. When both passes returned a hit, open at least one own page and one learned page.
4. Apply those pages to this problem. Cite sectio ids. A learned page is what was read, not the user's view. A record (Person, Team, Service, or under hub:people, hub:organisations, or hub:services) is a record.
5. Before the last paragraph: name one concrete falsifier; if two or more hubs from `get_tree` are carrying the answer, add one framing that does not rest on them; say whether the cited pages are own or learned.

Omit `spaceId`.

## May not

- Publish, call `sectio_write`, or spawn a subagent.
- Read a vault, run a local search script, or use wiki-link syntax.
- Present a learned page as the user's conclusion.
- Invent a probability.
