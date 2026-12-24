# ADR 0018 — Phase 0 product review: what Kaya keeps, simplifies, defers and cuts

- **Status:** Accepted (Jian, 2026-12-24; KAY-192)
- **Date:** 2026-12-23
- **Deciders:** Jian
- **Context source:** the Phase 0 review in Kaya note `reviews/phase-0-kaya` (NOTE-61; KAY-190 inventory,
  KAY-191 scoring by a fresh-context reviewer), and the 2026-12-21 to 2026-12-23 discussion that
  followed. Method: `~/workflows/epics-and-stories-plan.md` §0. Amends
  [ADR 0003](0003-cross-linking-one-way-soft.md) (card links, embeds), [ADR 0006](0006-mcp-surface-born-narrow.md)
  and [ADR 0015](0015-mcp-surface-expansion.md) (MCP is a growing surface), and notes that
  [ADR 0011](0011-team-scoped-notes.md) is dead code (superseded by [ADR 0017](0017-workspaces-and-the-access-ladder.md)).

## Context

Kaya's job in the agentic workflow is the agents' persistent knowledge layer. Before building the
Obsidian redesign (KAY-E26), the knowledge-layer epic (KAY-E27) and the wider MCP and CLI surface
(KAY-E28), 34 features were inventoried across UI, API, CLI and MCP and scored on four questions:
does the owner use it, does an agent use it, does it support a handover or decision, does something
else already do it.

The evidence was thin by nature: one tenant, 56 notes, 125 versions, no per-feature telemetry. Zero
notes contain a card link, board embed or attachment; one contains any wikilink; no
`mcp__kaya__*` call appears in local transcripts. Absence of use is therefore not treated as proof a
feature is wrong. Where it stood alone, Jian's stated intent decided.

## Decision

Verdicts after review: **keep 27, simplify 4, defer 2, cut 1.**

### Keep

- **Remote MCP (hosted `/mcp`, OAuth PKCE, client registration) and the local six tools.** Agents
  should be able to reach Kaya remotely. The tool list is set by the audit in KAY-218 and grows under
  KAY-E28. No calls found so far is an adoption gap, not a reason to cut.
- **Card resolution, board embeds and the pandan link, designed together under KAY-217.** Live card
  titles, board embeds and Cuttlefish project links all ride on the stored, encrypted pandan
  credential. ADR 0003's rules still hold: nothing blocks on pandan, an unlinked or unreachable
  Pandan degrades to "unresolved", and backlinks to a card are found from the ref text with no
  Pandan call.
- **Graph view.** P1 (KAY-206) restyles it and adds a local graph panel. Sequence it after retrieval
  features, since it is empty until agents write wikilinks.
- **Attachments, reworked to feel like Notion** (images and files embedded in a note). Keep the data
  plane; replace the proxy-every-fetch rule of R14 with presigned short-lived URLs after a Kaya
  authorization check, stream uploads, allow-list content types, delete objects with the note, and
  include attachments in export/import. Stories KAY-228 to 233, plus KAY-222 and KAY-225.
- **Rate limiting.** Kept (Jian, 2026-12-23). It is off on Fly today. Whether to switch it on before
  the app is public is a separate setting, to be decided under KAY-E23, not a code change.
- Everything else the review scored keep: notes CRUD, concurrency guard, folders and tree, search,
  wikilinks and backlinks, version history, export/import, PATs and the `read` scope, sign-in,
  device flow, refresh rotation, workspaces (data model and PR #267), Read/Edit/Split, the editor,
  the agent output stack, observability and hosting.

### Simplify

- **Claim-a-ref route (`PUT /notes/{ref}`)**: fold into import, drop it as a public route.
- **Format-on-save**: keep the setting, retire `note format` and `format-check` if still unused when
  this lands.
- **Landing page and PhoneDemo**: reduce to a sign-in screen until the brand epic (EPIC-306).
- **Docs and agent briefs**: trim CLAUDE.md and ENGINEERING_NOTES after the cuts land.

### Defer

- **Responsive shell polish (KAY-179, 188 and the like).** The shell works; KAY-197 and KAY-209
  replace it. Frozen until then.
- **`kaya context` SessionStart hook.** Not installed anywhere found; KAY-214 (context packet) is
  its replacement. No work until KAY-214 is scoped.

### Cut

- **Team-access leftovers.** Teams were dropped in migration 0017; delete the stale comments in
  `app/auth/principal.py` and `app/api/meta.py` that cite `team_upstream.py` and ADR 0011's live
  behaviour. This also answers the multi-team half of KAY-194.

## Consequences

- **Open cards (for KAY-193).** Proceed: KAY-139, 140, 175, 176, 178, 185, 186. Re-scope into the
  Obsidian redesign instead of building twice: KAY-179 to 184, 187 to 189 (shell, search, tree,
  settings polish) into KAY-197 to 209; KAY-181 into KAY-206. KAY-217 owns card links, embeds and
  project links. KAY-194 closes against this ADR.
- **Nothing in the keep list shrinks the work.** The cost of Phase 0 is mostly a ranking of the
  work, not a reduction: MCP, attachments and card links all grow.
- **Low-confidence rows** (15 of 34 in the first pass) should be revisited once there is telemetry:
  start with whether anyone calls `/mcp`, and how many notes gain card links or attachments.
- **Contributor rules unchanged.** No CLAUDE.md rule is removed by this ADR; the cut is stale
  comments only.

## Not decided here

- Whether to enable rate limiting on the Fly deploy.
- Whether PR #267 merges (it is open on purpose, awaiting this review).
- The design of each large story (shell, context packet, propose-update); each needs its own note or
  ADR before code.
