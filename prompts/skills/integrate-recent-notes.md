# Integrate recent pages

## Purpose

Find pages updated in the last 14 days and say how they connect to the rest of the corpus.

## Inputs

`$ARGUMENTS` may narrow the set. Empty means every page in the window.

## Steps

1. `sectio_read` tool `query_pages`. Arguments: `kinds` of `page`, `decision`, and `log`, `scopes` of `own` and `learned`, `sort` `{key: updatedAt, dir: desc}`, `limit` 100. Page with `offset` until a page is older than 14 days or the page ends. Keep those inside the window. If `$ARGUMENTS` is set, drop pages whose title or sectio id does not match it.
2. For each kept page, `get_page` and `get_backlinks` (`incoming` and `outgoing`). Neighbours are `isPartOf`, `isAbout`, `contradicts`, and backlinks, all by sectio id.
3. Class each page: well connected (3 or more neighbours), partial (1 or 2), isolated (none).
4. The report is the final message: sectio id, label (your thinking, read not endorsed, or record), class, and neighbour ids. Do not publish the report.

Omit `spaceId`.

## May not

- Move, rewrite, or delete a page. Do not create a Hub.
- Write a changelog page, or write under a vault folder.
- Use wiki-link syntax, or run a local search script.
