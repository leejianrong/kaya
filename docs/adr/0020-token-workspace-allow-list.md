# ADR 0020 — An optional workspace allow-list on a token

- **Status:** Proposed
- **Date:** 2026-12-30
- **Deciders:** Jian (open points below)
- **Context source:** KAY-176 on board 18 (EPIC-326's last slice). Mirrors pandan
  [ADR 0024](https://github.com/leejianrong/pandan/blob/main/docs/adr/0024-oauth-device-flow-and-scoped-tokens.md)
  (board and workspace scoped PATs on the consent screen). Builds on
  [ADR 0017](0017-workspaces-and-the-access-ladder.md) (its Consequences section names this slice),
  [ADR 0013](0013-device-flow-and-hosted-mcp.md), [ADR 0014](0014-oauth-authorization-code-pkce-grant.md)
  and [ADR 0016](0016-short-lived-tokens-and-refresh-rotation.md).

## Context

ADR 0013 said kaya's consent screen has no scoping step, because kaya had no board-like entity, so every
token was account-wide. ADR 0017 added workspaces, and with them the same problem pandan met: a token
handed to an agent reaches every workspace its owner belongs to, plus their personal notes. The `read`
and `write-no-delete` scopes (KAN-1887, KAY-141) cap *what* a token may do, not *where*.

## Decision

A token may carry a **narrowing**: two optional fields on the token row.

- `workspace_allow`: `NULL` means every workspace the account belongs to (today's behaviour, and every
  token minted before this ADR). A list of workspace ids limits the token to those. An empty list means
  no workspace.
- `allow_personal`: `true` by default. `false` hides the account's personal notes from the token.

**A narrowing can only remove access.** A token's reach is the intersection of the account's
memberships and roles, the token's scope preset, and its allow-list. An id in the list the account is
not a member of reaches nothing; it is never a grant. Minting refuses such an id with `422
unknown_workspace` rather than storing a no-op that reads as access. A narrowing that would reach
nothing (`workspace_allow = []` and `allow_personal = false`) is a `422` too.

### Enforced where the ladder already is

`get_principal` copies the two fields onto `Principal`, and `app/auth/authorization.py` applies them as
one extra clause on every membership question (`workspace_role_of`, `visible_workspace_ids`,
`writable_workspace_ids`, the personal branch of `note_access`, `_readable_by` and `notes_with_paths`).
Because every note route already goes through those, lists, search, backlinks, graph, trash, single
fetches, writes, container moves and folder moves inherit it, and so does the hosted `/mcp`, which calls
the REST API with the caller's bearer (the same inheritance the `read` scope has). The workspace
endpoints (`app/api/workspaces.py`) use the same clause through `within_token_allow`.

The rule for a note or workspace outside the narrowing: **behave as though the account were not a
member.** A note is the same `403 note_forbidden` a non-member gets (ADR 0017's "the ref exists" trade),
a workspace is `404 workspace_not_found`, and `?workspace_id=` naming one is a `404`. Writes that would
land in the personal space for a token that dropped it are `403 token_not_allowed`, as is creating a
workspace with a token limited to some (the new workspace would sit outside its own list). Moving a note
into or out of a workspace the token cannot reach is refused by the unchanged ADR 0017 amendment checks,
which now see no membership; `PATCH workspace_id` cannot widen a token.

### Minting

- The device-flow consent screen (and the authorization-code screen, which is the same page) shows a
  picker: everything the account can reach, or only the personal notes and workspaces ticked. What the
  CLI asked for (`kaya auth login --workspace ID`, repeatable, `--personal-only`, `--no-personal`) is
  pre-selected and may be changed in either direction by the person; **the approver's choice is final**.
  It is stored on `device_authorization` and copied onto the token at first poll, and onto every token a
  refresh rotates to (ADR 0016), so a refresh can never shed or widen it.
- `POST /api/v1/tokens` accepts the same two fields, so a hand-made token can be narrowed through the API.
  The Tokens page lists each token's reach; it does not yet have a picker on its create form.
- Storage is two columns on `personal_access_token` and two on `device_authorization` (migration 0019,
  additive). A Postgres integer array with no foreign key, on purpose: a deleted workspace leaves an
  inert id, where a cascade would silently change what the token reaches.

## Consequences

- No allow-list is exactly today's behaviour; nothing existing changes.
- A narrowing is fixed at mint time. Changing it means minting a new token. Removing someone from a
  workspace still removes their tokens' access to it at once, because membership is read on every call.
- The list is one clause in `authorization.py`, covered by negative tests: a narrowed token cannot read,
  search, graph, move into, list members of or write to another workspace, and cannot widen via `PATCH`.

## Open points for the maintainer

1. **Outside the list is `403`, not `404`.** The card asked for "a `404` like a non-member", but ADR 0017
   gives a non-member's note a `403` (Q40). This ADR keeps the two identical rather than inventing a
   second answer. Making both `404` would be a change to ADR 0017, not to this one.
2. **A narrowed token cannot create a workspace.** Refused rather than allowed-and-unreachable.
3. **No picker on the Tokens create form yet**, only on the consent screens and the API.

## Alternatives considered

- **A join table with "no rows means unrestricted"** (pandan's shape). It cannot say "personal notes
  only" or "nothing in workspaces", which is the common agent case here.
- **Enforcing in each route.** The `read` scope precedent argues against it: one decision point cannot
  be forgotten by the next route.
