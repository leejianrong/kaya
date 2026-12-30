# ADR 0019 — The MCP target tool list, set by what the workflow needs

- **Status:** Accepted (Jian, 2026-12-29; KAY-218)
- **Date:** 2026-12-25
- **Deciders:** Jian
- **Context source:** the Phase 0 review (note `reviews/phase-0-kaya`, ADR 0018, which keeps the hosted
  MCP); `~/workflows/agentic-scrum-operating-model.md` §7 (agent-facing operations);
  [ADR 0015](0015-mcp-surface-expansion.md), whose nine-tool plan this ADR re-checks against need;
  cards KAY-210 to 224, 229 and KAY-175/223. Amends ADR 0015 (the list, not the principles).

## Context

Six tools exist: `list_notes`, `get_note`, `create_note`, `edit_note`, `search_notes`, `get_backlinks`.
Each maps to a CLI verb and the parity test (`mcp/tests/test_cli_parity.py`) keeps MCP a subset of the
CLI. ADR 0015 planned nine more by guesswork about knowledge management. The Phase 0 principle is the
opposite: **add tools by need, not by guess**. The need is what an agent does around a task: take
context, do work, record a result, and hand over.

What the workflow asks of the notes layer, from the operating model and the KAY-E27 stories:

1. **Orient.** Find the notes that matter for a card or project: accepted decisions, policies, the last
   handover (`get_task_context`, `get_applicable_policies`, `search_knowledge`).
2. **Read cheaply.** Not whole notes: a heading map, then one section.
3. **Write safely.** Append or replace a section, never overwrite a page; preconditioned, attributed.
4. **Propose, not impose.** Changes to accepted notes arrive as a diff for a person (`propose_document_update`).
5. **Report.** Create a handover or lesson from a template, with status.
6. **Scope.** Work inside a project's workspace.

No tool call is recorded in local transcripts today, so this list is an argument from the workflow, not
from usage. Re-measure after the first tools ship.

## Decision

**Target: 15 tools now (6 existing + 9 new), about 20 after tier 2, in three tiers, each with its reason and its CLI verb (CLI first, ADR 0015 §4).**
Tier 1 is justified by the workflow today and can proceed. Tier 2 waits on a data model that does not
exist. Tier 3 is plausible but has no demand yet and is not built.

### Existing six, mapped

| Tool | CLI verb | Change |
|---|---|---|
| `list_notes` | `note list` | gains `path`, `workspace`, paging (KAY-140) |
| `get_note` | `note get` | gains `section` (read one heading) |
| `search_notes` | `note list --q` | gains `workspace`, `path` filters |
| `get_backlinks` | `backlinks` | none |
| `create_note` | `note create` | gains `workspace`, `template` (tier 2) |
| `edit_note` | `note edit` | becomes the operation list of ADR 0015 §2 (replace_section, append_to_section, replace_body; `format` folds in) |

### Tier 1: justified now

| Tool | Reason (workflow need) | CLI verb | Card |
|---|---|---|---|
| `note_outline` | cheap read: a heading map of a note before reading a section (need 2) | `note outline` (new) | KAY-220 |
| `move_note` | file a handover or lesson where the convention says; `dry_run` lists rewritten links | `note move` (exists) | KAY-219 |
| `list_tree` | find where a project's decisions/handovers live (need 1) | `note tree` (new) | KAY-219 |
| `delete_note` | soft delete into trash only (needs KAY-139) | `note delete` (exists) | KAY-219 |
| `restore_note` | undo of delete (needs KAY-139) | `note restore` (new, KAY-139) | KAY-219 |
| `list_versions`, `diff_version`, `restore_version` | audit and undo of agent writes; already CLI (`history`, `diff`) | exists, plus `restore` | KAY-221 |
| `list_workspaces` | scope (need 6); workspace members stay CLI/REST only | `workspace list` (KAY-175) | KAY-223 |

Nine new tools (`note_outline`, `move_note`, `list_tree`, `delete_note`, `restore_note`, the three
version tools, `list_workspaces`), so 6 + 9 = **15**. ADR 0015's `recent_changes` and `health_check`
are dropped from this tier (see tier 3).

### Tier 2: after the knowledge-layer data model

| Tool | Waits on | Card |
|---|---|---|
| `get_context_packet` | KAY-211/212/213/214: status, properties, folder convention, the packet itself | KAY-224 |
| `propose_update` | KAY-215: the proposal store and accept/reject UI | KAY-224 |
| `list_templates` / create from template | KAY-210 | KAY-210 |
| tags and properties read/write | KAY-212 | KAY-222 |

Tier 2 adds about five (`get_context_packet`, `propose_update`, template create, tags/properties
read and write), so the bound is **about 20** after tier 2. The bound is
re-measured with `mcp/scripts/measure_schema_compaction.py` after each tier (ADR 0015 §5).

### Tier 3: not built yet

`recent_changes` and `health_check` (ADR 0015): useful, no workflow demand yet; revisit if agents ask.
`graph_neighbours` and attachment tools (KAY-222, KAY-229): attachments follow the Notion-style editor
work; graph neighbours duplicate backlinks plus outgoing links, so fold into `get_backlinks` first.
`export` stays CLI-only (answers ADR 0015's open question): it is a human operation.

## Rules carried forward

1. CLI before MCP, parity test unchanged, MCP stays a subset of the CLI.
2. Every write takes `if_updated_at` and returns a compact receipt, not the body.
3. Reads stay shaped (`fields`, truncation, small pages) in `kaya-client`.
4. `delete_note` is not exposed until trash exists; `restore_note` ships with it.
5. A tool that mutates structure (`move_note`, `delete_note`, `restore_*`) needs the structural token
   scope of ADR 0015 §4. Workspace membership changes are never MCP tools.
6. `propose_update` is the only write an agent may aim at an *accepted* note; direct `edit_note` on an
   accepted note should be refused or routed there once KAY-211 status exists.

## Consequences

- KAY-219 to 224 keep their cards but each gains the tier above; `delete`/`restore` stay blocked by
  KAY-139. KAY-223 shrinks to one tool plus the CLI and REST work.
- The hosted `/mcp` and the stdio server share the same tools, so one list serves both.
- Open: whether `list_notes` should default to the caller's active workspace or take it as an
  argument. Proposed: an argument, default personal, so nothing changes for existing callers.

## Amendment (KAY-220): the edit operations are two arguments, not a list

`edit_note` gained `section` and `append` instead of an `operations` array. `section` + `body`
replaces one section (the heading stays), `append` adds text at the end of the note or of `section`,
`format` stays as the boolean ADR 0015's amendment introduced. A section is a heading plus its
subsections, found by exact then case-insensitive text; a repeated heading is named `Heading#2`; an
unknown heading is a usage error that lists the real ones and writes nothing. These edits are a
read-modify-write, so unlike a plain `PATCH` they are guarded by the `updated_at` they read unless the
caller sends `if_updated_at` (ADR 0009 amended: the client fetches the precondition only here).
`get_note` gained `section`, and `note_outline` is the heading map. CLI: `note outline`,
`note get --section`, `note edit --section`, `note append`. `insert_after` and `set_frontmatter`
(ADR 0015) are not built.

## Amendment (KAY-221): the version restore verb

`restore_version` maps to the new CLI verb `note restore-version REF VERSION` (`note restore` already
means "out of the trash"). It writes that version's body back with an ordinary guarded body `PATCH`,
so the restore is a new version. `list_versions` returns the default row (no bodies) unless `fields`
asks for them.
