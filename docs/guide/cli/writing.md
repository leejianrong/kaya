<!--
title: "Writing notes"
description: Create, edit, move and delete notes, export and import them, and the optimistic-concurrency guard on note bodies.
-->

# Writing notes

Every write goes through the same API the web UI and the MCP server use, so nothing here is
second-class. The server is authoritative: a write returns the stored note, and that's what you
should trust rather than what you sent.

## Create

The title is positional and required. A body and a path are optional flags:

```bash
kaya note create "Groceries"
kaya note create "Groceries" --body "milk, eggs" --path home/groceries.md
kaya note create "Groceries" --body-file ./groceries.md
```

`--body` and `--body-file` are mutually exclusive — pick one. There's no way to read the body from
standard input as a bare `-`: kaya's CLI never reads stdin at all, on any verb, so a script that
wants to pipe text in names a file (`--body-file /dev/stdin` costs nothing and works today).

```console
$ kaya note create "Groceries" --body $'milk\neggs' --path home/groceries.md
ref          NOTE-12
title        Groceries
path         home/groceries.md
created_at   2026-09-05T04:12:03+00:00
updated_at   2026-09-05T04:12:03+00:00

milk
eggs

help: kaya note edit <ref> --body-file <path>
```

The ref, the numeric id and both timestamps are the database's — nothing you pass in influences
any of them.

### Creating in a workspace

```bash
kaya note create "Sprint retro" --workspace 4
```

`--workspace` is a plain numeric id, since a workspace has no ref of its own, and it exists only on
`create`. Without it the note is personal. You need the editor or owner role in that workspace, or
the answer is a `403`. A note in a workspace is readable by every member, and a path is relative to
its workspace, so `docs/plan.md` there is a different folder from `docs/plan.md` in your own notes
([ADR 0017](https://github.com/leejianrong/kaya/blob/main/docs/adr/0017-workspaces-and-the-access-ladder.md)).

## Edit

```bash
kaya note edit NOTE-12 --title "A clearer title"
kaya note edit NOTE-12 --body-file ./updated-groceries.md
kaya note edit NOTE-12 --path archive/2026/groceries.md
```

Fields you don't name are left alone — `edit` is a partial update, not a replace. `--body ""`
clears the body deliberately; omitting `--body` entirely leaves it untouched, and those are
different requests.

!!! note "`note move` is `note edit --path`"

    ```bash
    kaya note move NOTE-12 archive/2026/groceries.md
    ```

    `move` earns its own word because "move this note" is the sentence a person says, but it is
    sugar over the identical `PATCH` request `edit --path` makes — one column changed, no link
    rewriting, no separate endpoint
    ([ADR 0008](https://github.com/leejianrong/kaya/blob/main/docs/adr/0008-note-identity.md): a
    note's identity is its ref, never its path).

### One section at a time: `--section` and `note append`

```bash
kaya note outline NOTE-12                                   # the headings
kaya note edit NOTE-12 --section Goals --body-file goals.md # replace one section, heading kept
kaya note append NOTE-12 --section Goals --body "- ship it" # add to the end of a section
kaya note append NOTE-12 --body "Addendum"                  # or to the end of the note
```

A section is a heading and everything under it up to the next heading of the same or a higher
level. An unknown heading is exit 2 and lists the real ones; name a repeated heading as
`Heading#2`. These read the note first and guard the write with what they read, so a concurrent
edit is a `409`; pass `--if-updated-at` to guard against an earlier read instead.

### Formatting is a second pass: `note format`

A write is stored exactly as sent; nothing formats a body implicitly. When the body you just saved
*would* change under the formatter, `note create` and `note edit` add one line saying so and by how
many lines (and a structured result carries it as a `help` key). A formatted body gets no hint.

```bash
kaya note format NOTE-12 --check     # {changed, changed_lines}; writes nothing
kaya note format NOTE-12             # format and save once
kaya note format NOTE-12 --if-updated-at 2026-08-09T11:02:33.123456+00:00   # guarded, 409 if stale
```

`--check` takes no precondition, because a read has nothing to guard. Like `note move`, `format` has
no endpoint of its own: it is the same `PATCH` as `note edit` with the server's formatter switched on.

### Who changed it, and what: `note history` and `note diff`

Every save keeps the body it wrote. `note history` lists them newest first, each with an
oldest-first `version` number and who made it: your account on the web, or the token that wrote it
by name and its non-secret prefix. A version saved before kaya tracked authors says
`before tracking`. A token that has since been revoked still shows, because the record is a
snapshot.

```bash
kaya note history NOTE-12
kaya note diff NOTE-12            # previous version against the latest
kaya note diff NOTE-12 2          # version 2 against the latest
kaya note diff NOTE-12 2 5        # version 2 against version 5
```

`note diff` is read-only and prints a unified diff plus the counts of lines added and removed. It has
no endpoint of its own: the client reads the version list and diffs two bodies.

```bash
kaya note restore-version NOTE-12 2     # put version 2's body back
```

`note restore-version` is an ordinary body write of that version's text, so history stays
append-only: the restore is a new version, attributed to whoever restored it, and can itself be
undone. Title and path are not versioned and stay as they are. It takes `--if-updated-at` like
`note edit`.

### Optimistic concurrency: `--if-updated-at`

A note body is long-form prose, and two writers editing the same one under plain
last-write-wins means one of them silently loses work — no error, no notification, discovered days
later if at all. So a body write can carry a precondition:

```bash
kaya note get NOTE-12 --format json | jq -r .updated_at
# 2026-09-05T04:12:03.881903+00:00

kaya note edit NOTE-12 --body "new text" --if-updated-at 2026-09-05T04:12:03.881903+00:00
```

If the note hasn't changed since that timestamp, the write proceeds. If it has, the write is
refused whole — **nothing is written, not even a title or path change bundled into the same
call** — with a `409` carrying both the note you attempted and the note as it's actually stored,
so you can see exactly what changed and retry:

```console
$ kaya note edit NOTE-12 --body "new text" --if-updated-at 2026-09-05T04:12:03.881903+00:00
error	note_conflict	NOTE-12 has changed since you read it: stored 2026-09-05T04:19:47.220110+00:00, precondition 2026-09-05T04:12:03.881903+00:00. Nothing was written.	
$ echo $?
6
```

`arg` is blank here — the refusal's two extra details, `attempted` and `stored`, are each a whole
note object rather than a scalar, so there's nothing that fits ADR 0005's single-value `arg` slot.
Both travel in full under `--format json`, which is where a script that wants to merge
programmatically reads them from:

```console
$ kaya note edit NOTE-12 --body "new text" --if-updated-at 2026-09-05T04:12:03.881903+00:00 --format json
{"error":{"code":"note_conflict","message":"NOTE-12 has changed since you read it: stored 2026-09-05T04:19:47.220110+00:00, precondition 2026-09-05T04:12:03.881903+00:00. Nothing was written.","arg":"","attempted":{"ref":"NOTE-12","id":12,"title":"Groceries","body":"new text","path":"home/groceries.md","created_at":"2026-09-05T04:12:03+00:00","updated_at":"2026-09-05T04:12:03.881903+00:00","team_id":null},"stored":{"ref":"NOTE-12","id":12,"title":"Groceries","body":"milk\neggs\nbutter","path":"home/groceries.md","created_at":"2026-09-05T04:12:03+00:00","updated_at":"2026-09-05T04:19:47.220110+00:00","team_id":null}}}
```

`attempted` is what you were trying to write — every field you sent, plus whatever you didn't
change carried over from the stored note, and `updated_at` set to the precondition you sent (the
version you thought you were editing). `stored` is the note exactly as it is right now. Diffing
the two `body` fields is the whole of "keep mine, keep theirs, or merge by hand".

Omit `--if-updated-at` for a plain overwrite. **There is no `--force`.** The precondition is a
guarantee available to any write that wants it, not a tax on every one — the same reasoning
[ADR 0009](https://github.com/leejianrong/kaya/blob/main/docs/adr/0009-optimistic-concurrency-on-note-bodies.md)
gives for making it opt-in at the API itself.

!!! note "The guard is on `body`, not on the note"

    A title- or path-only edit is never guarded, even if you send `--if-updated-at`: a rename
    conflicts with nothing this precondition is about. Only a write that touches `body` can produce
    a `409`.

## Delete

```console
$ kaya note delete NOTE-12
ref      NOTE-12
deleted  true

help: kaya note edit <ref> --body-file <path>
```

`note delete` moves the note to the **trash**. It vanishes from lists, search, links and the graph
(a `note get NOTE-12` is a `404`), but keeps its ref and history. The ref is never reused. **There is
no `--yes` and nothing here ever prompts** — every verb in this CLI answers structurally rather than
asking a question, which is what lets a script run `note delete` in a pipeline with no confirmation
to suppress. The undo is a verb, not a prompt:

```console
$ kaya note trash                 # what is in the trash, newest-trashed first
NOTE-12  Groceries  home/groceries.md  2026-12-25T07:00:00+00:00
$ kaya note restore NOTE-12       # back as it was: same ref, body, links and history
$ kaya note purge NOTE-12         # permanent; refused (exit 6) unless the note is in the trash
```

`note trash` pages like `note list` (`--limit`, `--cursor`). Nothing empties the trash on a timer.
Links to a trashed note show as unresolved until it is restored. A trashed note still holds its
ref, so importing a file that claims that ref fails until it is purged.

## Export and import

`note export` writes one note to a markdown file with front matter, and `note import` reverses it:

```bash
kaya note export NOTE-12 --out groceries.md
kaya note import groceries.md
```

A fresh ref is always minted on import — kaya's ref allocator is a Postgres sequence, not
application code, so it can't accept a caller-chosen one — but the file's own `kaya_ref` (if it has
one) comes back as `imported_from_ref`, so you can see what it used to be called. `title`/`path`/
`body` come from the front matter when present; failing that, a title comes from an H1 heading or
the filename, and the note is unfiled.

For a whole vault at once:

```bash
kaya export-all ./vault      # every note you own, one file per note
kaya import-all ./vault      # every *.md file under the directory, recursively
```

Attachments travel with the vault. For every note whose body links to an attachment, `export-all`
writes the files to `_attachments/<ref>/<id>-<filename>` next to the notes, and leaves the body
exactly as stored, so its links still name `/api/v1/notes/<ref>/attachments/<id>`. (Obsidian will
not draw those images; the files are there so nothing is lost.) `import-all` skips that folder when
looking for notes, uploads each file to the note it creates, and rewrites the body's links to the
new note ref and attachment id. A file the server refuses is counted in `attachments_failed` and its
link is left alone. A single `note import` does not read the folder.

`import-all` walks files in any order — `[[Title]]` links are resolved against the whole batch as
it's created, so a link named before its target has been walked is simply unresolved until the
target arrives, the same reconciliation an ordinary edit already gets.

## Attachments

`attach` uploads a file to a note and prints the markdown that references it. It never edits the
body; put the reference there yourself:

```bash
kaya attach NOTE-12 ./diagram.png        # the `markdown` column is ![diagram.png](/api/v1/notes/...)
kaya note append NOTE-12 "![diagram.png](/api/v1/notes/NOTE-12/attachments/7)"
kaya attachments NOTE-12                 # id, filename, type, size, markdown
kaya attachment-get NOTE-12 7 --out ./diagram.png
kaya attachment-delete NOTE-12 7         # the file, not the links to it; no prompt
```

Images, PDF, ZIP, JSON, text, Markdown and CSV are accepted up to the server's size cap, and you
need write access to the note. There are no attachment tools over MCP yet.

## Recap

```bash
kaya note create "Groceries" --body "milk, eggs" --path home/groceries.md
kaya note edit NOTE-12 --title "Weekly groceries"
kaya note move NOTE-12 archive/2026/groceries.md
kaya note edit NOTE-12 --body "new text" --if-updated-at <the updated_at you read>
kaya note delete NOTE-12
```

Next: [Output formats](output-formats.md) for how much of this comes back and in what shape, or
[errors and exit codes](errors-and-exit-codes.md) for handling a `409` or anything else in a
script.
