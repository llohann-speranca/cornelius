# Quick search

## Purpose

One full-text search and the neighbourhood of the top hit. No second pass, no subagents.

## Inputs

`$ARGUMENTS` is the query.

## Steps

1. `sectio_read` tool `search_pages`. Arguments: `query` from the input, `kinds` of `page`, `decision`, and `log`, `scopes` of `own` and `learned`, `limit` 5.
2. `get_backlinks` on the top hit's `pageId`, once `incoming` and once `outgoing`.
3. `get_page` for that same `pageId` only.
4. Stop. Print at most three matches. Each line is the sectio id, one label (your thinking, read not endorsed, or record), and one sentence. List neighbours by sectio id. Deeper questions belong to `recall`.

Omit `spaceId`. Pass `kinds` and `scopes` as above. A default search hides learned pages.

## May not

- Spawn a subagent, publish, or call `sectio_write`.
- Read a vault, run a local search script, or use wiki-link syntax.
- Open more than the top page.
