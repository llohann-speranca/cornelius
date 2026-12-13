# Search pages

## Purpose

Find published pages by full text and, when the query is a sectio id, by an exact property match.

## Inputs

`$ARGUMENTS` is the query.

## Steps

1. `sectio_read` tool `search_pages`. Arguments: `query` from the input, `kinds` of `page`, `decision`, and `log`, `scopes` of `own` and `learned`, `limit` 5.
2. When the query looks like `prefix:stem`, also `query_pages` with `filters` `[{key: id, op: eq, value: <that id>}]`, the same `kinds` and `scopes`, and `limit` 5.
3. `get_page` for the top hit's `pageId`.
4. Report full-text matches and the exact id match separately. Label each hit: your thinking, read not endorsed, or record.

Omit `spaceId`. Pass `kinds` and `scopes` before concluding a page is absent.

## May not

- Search a vault by path or filename, or use wiki-link syntax.
- Publish, call `sectio_write`, or spawn a subagent.
- Cite a local file path. Cite the sectio id.
