# Recall

## Purpose

Answer what the published pages say about a question, in three layers. Label each finding: your thinking (scope own, and not a record), read not endorsed (scope learned), or record (Person, Team, Service, or a page under hub:people, hub:organisations, or hub:services).

## Inputs

`$ARGUMENTS` is the query. This run is headless. Do not ask a question.

## Steps

1. Layer 1. `sectio_read` tool `search_pages`. Arguments: `query` from the input, `kinds` of `page`, `decision`, and `log`, `scopes` of `own` and `learned`, `limit` 5. Then `get_page` with that hit's `pageId` for the top two.
2. Layer 2. For the top hit, `get_backlinks` with `direction` `incoming`, then `outgoing`. Read `isPartOf`, `isAbout`, and `contradicts`. `get_page` for the top two neighbours.
3. Layer 3. `sectio_read` tool `get_tree`. Hubs are context. Do not create one.
4. Reply in a few lines. Start with `recall: <topic>`. At most five findings. Each line has the sectio id and one of the three labels. End with `sources:` and the sectio ids you opened. If the widened search is empty, the whole reply is `nothing on record for "<topic>"`. If a call fails, say `search unavailable:` and one line. Do not report nothing on record for a call that failed.

`search_pages` and `query_pages` hide learned pages unless `scopes` includes `learned`. Pass the kinds and scopes above before you say the corpus is empty. Omit `spaceId`. Do not invent one.

## May not

- Publish, call `sectio_write`, or spawn a subagent.
- Read or write a vault, or run a local search script.
- Use wiki-link syntax. Cite a page by its sectio id (`prefix:stem`). Edges are `isPartOf`, `isAbout`, and `contradicts`.
- Treat a learned page as the user's own view.
