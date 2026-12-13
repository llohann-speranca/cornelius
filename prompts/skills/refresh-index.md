# Refresh the mirror

## Purpose

Report the live page set that `cornelius sync` copies into `$CORNELIUS_STATE_DIR/mirror`. This skill does not build a search index. The mirror is the corpus the next search reads.

## Inputs

None. `$ARGUMENTS` is ignored.

## Steps

1. `sectio_read` tool `query_pages`. Arguments: `kinds` of `page`, `decision`, and `log`, `scopes` of `own` and `learned`, `limit` 100, `offset` 0. Raise `offset` by 100 until a page is empty or repeats. Count distinct page ids.
2. The final message is that count, plus one line: the refresh command is `cornelius sync`, and it needs `SECTIO_MCP_URL`, `SECTIO_API_KEY`, `SECTIO_SPACE_ID`, and `CORNELIUS_STATE_DIR`. This run does not perform that sync and does not fetch page bodies.

Omit `spaceId`. Pass `kinds` and `scopes`. A default query hides learned, decision, and log pages, so an own-only count is not the corpus.

## May not

- Run a local indexer, delete an index file, or bootstrap a graph.
- Publish, call `sectio_write`, or read a vault.
- Fetch every page body.
