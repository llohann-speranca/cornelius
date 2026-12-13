# Graduate insights

## Purpose

Review learned pages and proposals that a person has not endorsed. Recommend up to five. Endorse one only when `$ARGUMENTS` already names that sectio id and says to endorse it. Otherwise publish a single Proposal. Do not ask a question.

## Inputs

`$ARGUMENTS` is either empty or an explicit endorsement of one sectio id. There is no question tool.

## Steps

1. `sectio_read` tool `get_tree`, then `query_pages` with `scopes` `learned`, `kinds` `page`, `sort` `{key: updatedAt, dir: desc}`, `limit` 100. Candidates are Proposal pages and learned Reference pages, updated more than 14 days ago. Skip Person, Team, and Service. Take at most five. Prefer a page that `get_backlinks` (`incoming`) shows is already used.
2. `get_page` each candidate. In the final message, give sectio id, type, scope, and a short preview. List neighbours by sectio id.
3. If `$ARGUMENTS` explicitly endorses one of those ids: `publish_page` that page as `type` Reference, `scope` own, the same `id`, the same `isPartOf`. Body stays the page body. `reason` is an imperative sentence. No other keys.
4. Otherwise `publish_page` one Proposal: `scope` learned, `id` `proposal:<slug>`, `isPartOf` `hub:proposals`. The body lists the candidate ids and the recommendation. If `hub:proposals` is not in the tree, do not invent a hub. Stop after the summary. The guard defers with `UNRESOLVED_HUB`.

## May not

- Change an own page unless step 3's endorsement names it.
- Trash, delete, move, or create a Hub.
- Add keys outside the v4 list (`created`, `tags`, and path fields fail `UNKNOWN_RELATION`).
- Use wiki-link syntax. Cite sectio ids.
- Read or write a vault.
