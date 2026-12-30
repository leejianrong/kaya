# ADR 0021 — Links to Pandan cards and Cuttlefish projects

- **Status:** Proposed (KAY-217; Open points below need Jian)
- **Date:** 2026-12-30
- **Deciders:** Jian
- **Context source:** KAY-217 on board 18, [ADR 0018](0018-phase-0-product-review-verdicts.md) (card
  resolution, board embeds and the pandan link are kept and designed together here). Amends nothing;
  restates the rules of [ADR 0003](0003-cross-linking-one-way-soft.md) for the new reads, and uses
  [ADR 0008](0008-note-identity.md) (identity is the ref) and
  [ADR 0017](0017-workspaces-and-the-access-ladder.md) (the access ladder).

## Context: what exists today

Most of the card's first half shipped under E6 and R19:

- **Syntax.** `[[KAN-12]]` and `[[EPIC-3]]` (case-insensitive prefix, canonical ticket numbers
  only, `app/wikilinks.py`). Fenced code is ignored. Board-local refs such as `[[KAY-217]]` are not
  recognised: they read as a note title.
- **Storage.** One `note_link` row per distinct target per note, reconciled on every body save:
  `target_kind` `KAN`/`EPIC` (or `NOTE`), `target_ref` the canonical `KAN-12`, `resolved_id` always
  `NULL` for a card (a card's title is true only for the caller who asked, so it is never persisted).
- **Live titles.** `GET /notes/{ref}/links` resolves card refs with the caller's own linked pandan
  PAT through `CardEpicResolver` (per-caller cache, bounded, degrades to unresolved, never holds a
  Postgres connection across the upstream call). The editor shows a pill with column and title; Read
  mode shows a chip.
- **Board embeds.** `pandan-board` fenced blocks, previewed through `app/api/embeds.py` with the same
  linked credential.
- **Backlinks.** Note to note only (`/notes/{ref}/backlinks`). Nothing answers "which notes mention
  this card", and a resolved card chip has no destination.

## Decision

### 1. A card reference is the canonical ticket; a project reference is a new kind

- Card and epic references stay `[[KAN-n]]` / `[[EPIC-n]]`. The canonical number is immutable; a
  board-local ref (`KAY-217`) is not, because `board.key` is editable (pandan's `ref_text.py` makes
  the same argument). Open point A covers whether to also accept board-local refs.
- A **project reference** would be a new `target_kind` `PROJECT` with a `[[project:<id>]]` spelling,
  stored as `target_ref` = the Cuttlefish project id. The `project:` prefix keeps it out of the
  note-title namespace the way `KAN-` is kept out by a lookahead. **Not built in this slice**:
  Cuttlefish's project id format and stability, and whether it exposes a read endpoint, are its
  owner's to state (Open point B). The reads below take a `kind`-agnostic shape so adding `PROJECT`
  is a parser line plus a value, not a migration.

### 2. Edges stay local, titles stay per-viewer

The edge (`note_link`) is local bookkeeping and costs no network. A title, column or project name is
a fact about the *viewer's* access to another system, so it is fetched on read, with that viewer's own
linked credential, cached per caller with a TTL, and **never stored on the edge**. Any failure
(no linked account, Pandan down, no access, unknown ref) collapses to "unresolved", byte-identical,
so a note saves, renders and lists with Pandan or Cuttlefish stopped (ADR 0003).

### 3. Backlinks in both directions

- **In Kaya (built).** `GET /api/v1/mentions/{target}` lists the notes the caller may read whose body
  contains `[[KAN-12]]` / `[[EPIC-3]]`. It matches on `target_kind` + `target_ref` (found from the ref
  text, so it makes no Pandan call), composes onto `notes_visible_to` (ladder, trash, workspace
  membership), and returns the same `NoteList` as `/backlinks`. `kaya mentions KAN-12` and the SPA
  call it. It is its own verb, not a widened `backlinks`, so the note-ref parser stays the only one
  (ADR 0008).
- **For Pandan and Cuttlefish (Kaya side only).** The same endpoint is the contract: a sibling app
  that wants a "Notes" section on a card or project calls it with *the user's own Kaya credential*.
  Kaya never calls into them to push or announce a link. What each app needs on its side (a stored
  Kaya link mirroring `/pandan-link`, a CORS or server-side call, a card panel) is that app's card
  (Open point C). The endpoint answers 200 with an empty list for a ref nobody mentions, so a caller
  cannot tell "no such card" from "no notes".

### 4. Auth and privacy

- Titles use the **viewer's** linked pandan PAT only, never the author's, never a shared one. A
  workspace note therefore shows card titles to a member who can see that board and an unresolved
  chip to one who cannot; the cache key already includes the caller. Decided, no open question.
- The ref text itself (`KAN-12`) is part of the note body and is visible to everyone who can read the
  note; that is the author's content, not a leak.
- `/mentions` reveals only notes the caller may already read and consults nothing about the card, so
  it cannot disclose whether a card exists or what it is called.
- Stored data stays as it is: no card title in Kaya's database, so an export, a version and a backup
  carry only the ref.

### 5. Link-out

A resolved card chip links to `<pandan_url>/?card=KAN-12`. Pandan's SPA has no card deep link today
(it reads `?view=` only), so the URL opens the board app and the parameter is forward-compatible,
not yet honoured (Open point D). The chip stays a plain anchor with `rel="noopener noreferrer"`.

## Scope of this slice

Built: the `/mentions` route, `kaya-client` and CLI (`kaya mentions KAN-12`), the SPA's card-chip link-out, and an "Also cited in" list in the note's link panel for the
cards the note itself cites. Not built: project references, board-local refs, Pandan-side or
Cuttlefish-side panels, MCP (ADR 0019 folds backlinks into `get_backlinks` for a note ref only;
widening that tool is a separate card once Open point A settles).

## Open points for Jian

- **A. Board-local refs.** Accept `[[KAY-217]]` as a card reference? It needs a board id to resolve
  (pandan answers 422 without one), the key can be renamed (stored edges would go stale), and any
  `[[RFC-7]]`-shaped title would be claimed. Recommendation: no; keep canonical `KAN-n`, and let the
  editor's `[[` completion insert the canonical form.
- **B. Cuttlefish project reference.** Confirm the id (a stable project id, not the display name),
  the spelling `[[project:<id>]]`, and whether Cuttlefish will expose a read-only project lookup and a
  base URL Kaya may be configured with. Until then project links stay unbuilt.
- **C. Who builds the reverse panels.** Pandan card "Notes" section and Cuttlefish project "Notes"
  section need a stored Kaya credential in each app. Cards belong on boards 1 and 23, not here.
- **D. Pandan card deep link.** Pandan needs to honour `?card=KAN-12` (open the card drawer). Until
  then "a card link opens the card" is only half true: it opens Pandan.

## Consequences

- KAY-217 stays in progress until B and D are answered. The ladder, `notes_visible_to` and the
  AST guard `test_no_unscoped_note_query` cover the new query without special cases.
- A change to the accepted ref vocabulary (A) touches the parser in two languages
  (`app/wikilinks.py`, `frontend/src/lib/wikilinks.ts`) and their parity test.
