<!--
title: "MCP tool reference"
description: The frozen kaya MCP tools, what each does, and how fields, truncation and the count aggregate apply to each.
-->

# MCP tool reference

A frozen set of tools: the six of
[ADR 0006](https://github.com/leejianrong/kaya/blob/main/docs/adr/0006-mcp-surface-born-narrow.md)
(`list_notes`, `get_note`, `create_note`, `edit_note`, `search_notes`, `get_backlinks`) plus the
additions of [ADR 0019](https://github.com/leejianrong/kaya/blob/main/docs/adr/0019-mcp-target-tool-list.md)
(`list_workspaces`, `list_tree`, `move_note`, `delete_note`, `restore_note`). Each one opens one `KayaClient` session, makes the one call its CLI equivalent
makes, and returns through the same `render()` the CLI calls on its own output. See
[`mcp/README.md`](https://github.com/leejianrong/kaya/blob/main/mcp/README.md) for the CLI verb
behind each tool, the direction that pins them together (`MCP ⊆ CLI`), and the test that proves it
(`mcp/tests/test_cli_parity.py`).

Your client namespaces the tool names by the name you gave the server (the `mcpServers` key, or the name in `claude mcp add`): with the name `kaya`, `list_notes` is
really `mcp__kaya__list_notes`.

## Reading

| Tool | Arguments | What it returns |
| --- | --- | --- |
| `list_notes` | `fields?` | Every note you own, newest-updated first. |
| `get_note` | `ref`, `fields?`, `section?` | One note, addressed as `NOTE-12`, `note-12`, or a bare `12` — every spelling resolves the same way ([ADR 0008](https://github.com/leejianrong/kaya/blob/main/docs/adr/0008-note-identity.md)). `section` (a heading from `note_outline`) returns only that section as the body. |
| `note_outline` | `ref`, `fields?` | A note's heading map: `line`, `level`, `heading`. Read it first, then `get_note` with `section` for the part you need. |
| `search_notes` | `q`, `fields?` | Notes matching `q` in title or body, ranked by relevance — the same call `list_notes` makes, with `q` forwarded. There's no separate search endpoint. |
| `get_backlinks` | `ref`, `fields?` | Notes whose body links to `ref` — the same shape a plain list returns, so `fields`, truncation and the count aggregate all apply here with nothing tool-specific written for them. |
| `list_workspaces` | `fields?` | The workspaces you belong to, with your role. |
| `list_tree` | `path?`, `workspace?`, `personal?`, `fields?` | One level of the folder tree: subfolders with note counts, then the notes filed there. Pass a folder's `path` back to open it. |
| `list_versions` | `ref`, `fields?` | A note's versions, newest first: ordinal, time and who or which token wrote each. Bodies only if `fields` asks. |
| `diff_version` | `ref`, `from_version?`, `to_version?`, `fields?` | A unified diff between two versions; default is previous against latest. |

## Writing

| Tool | Arguments | What it does |
| --- | --- | --- |
| `create_note` | `title`, `body?`, `path?` | Creates a note. |
| `edit_note` | `ref`, `title?`, `body?`, `path?`, `if_updated_at?`, `format?`, `section?`, `append?` | Changes a note; arguments left unset are untouched. `if_updated_at` is [ADR 0009](https://github.com/leejianrong/kaya/blob/main/docs/adr/0009-optimistic-concurrency-on-note-bodies.md)'s precondition, opt-in — omit it for a plain overwrite, or pass back an earlier read's `updated_at` and get a structured `409` (`attempted`/`stored`, both whole notes) if the note has moved on. `section` with `body` replaces just that section; `append` adds text to the end of the note, or of `section`. Both read the note first and guard the write with what they read (an unknown heading is an error that writes nothing). |
| `restore_version` | `ref`, `version`, `if_updated_at?` | Puts an earlier version's body back, saved as a new version so it can be undone. Title and path stay. |
| `move_note` | `ref`, `path` | Files a note at a new path. Only the path changes; nothing is rewritten. |
| `delete_note` | `ref` | Moves a note to the trash (marked destructive). Permanent deletion (`purge`) is CLI-only. |
| `restore_note` | `ref` | Takes a trashed note out of the trash, with its ref and history. |

No write tool takes `fields`. There's nothing to project before the write happens, and what
comes back is exactly the note you just wrote, in full.

## `fields`, on every read

`fields` takes a JSON array of column names and narrows the result to those columns — the same
projection `kaya note list --fields ref,title,path` applies, just spelled as a list argument instead
of a comma-joined string:

```json
{ "name": "list_notes", "arguments": { "fields": ["ref", "title", "path"] } }
```

Omit it and you get every column the payload carries. It's accepted on every read tool above and on
neither write tool, matching ADR 0006 §1's literal scope: a write's `fields` would have nothing to
narrow before the request is made.

## Truncation

Long prose — a note's `body` — is cut at `KAYA_MAX_TEXT_CHARS` (500 characters by default) with a
hint saying how much was dropped, resolved the same way a CLI session resolves it: environment, then
the user config file, then the default. There's no per-call `--full` equivalent on any tool; raise
or disable the limit for the whole server process instead. With the stdio server that is the `env`
block your host launches it with (see [MCP setup](mcp-setup.md#the-three-settings)). On the hosted
endpoint the limit comes from the environment of the kaya deployment itself, so a client can't
change it, and a script that needs whole bodies can use the CLI's `--full`.

Applied to every tool, reads and writes alike: a note `edit_note` echoes back can hold exactly as
much prose as a `get_note` read.

## The count aggregate

Every read that returns a *list* — `list_notes`, `search_notes`, `get_backlinks` — carries a
`summary: {"count": n}` alongside its `notes` array, computed over the rows actually returned (after
`fields` and truncation, never before). `get_note`, `create_note` and `edit_note` each return one
note and carry no `summary` at all — a single record isn't a set.

## Errors

Every failure comes back as a structured tool-level error rather than a traceback: the same
`{"code", "message", "arg", …}` object the CLI's stdout row and a raw API error body both carry,
raised as the SDK's `ToolError` so a caller can read and recover from it instead of catching an
opaque exception. A stale `if_updated_at` on `edit_note` is the case worth knowing by name: its
`409` carries `attempted` and `stored` as two whole notes inside that error, not a bare message.

## Recap

- Reads, all taking `fields`: `list_notes`, `get_note`, `search_notes`, `get_backlinks`,
  `list_workspaces`, `list_tree`, `note_outline`, `list_versions`, `diff_version`. Writes, none taking it: `create_note`, `edit_note`,
  `move_note`, `delete_note`, `restore_note`, `restore_version`.
- `fields` narrows a read to named columns as a JSON array; omit it for everything the payload
  carries.
- Truncation and the `KAYA_MAX_TEXT_CHARS` it reads are a server-process setting, not a per-call
  one.
- A list read carries `summary.count`; a single-note read or write carries none.

Next: [agent workflows](workflows.md) — a couple of worked examples using these tools.
