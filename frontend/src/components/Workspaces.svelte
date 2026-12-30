<!--
  KAY-175: `/workspaces`, under Settings. Create a workspace, and for each one you belong to see its
  members; an owner (MANAGE, ADR 0017) can also rename it, delete it, add members, change a role and
  remove a member. A viewer or editor gets the same list with every control absent, not disabled.

  The list of workspaces is `App.svelte`'s (the switcher shares it); this screen reports every change
  through `onchange` so the switcher and the note list follow. Members belong to this screen alone and
  are fetched when a workspace is opened. A `401` is `App.svelte`'s to handle (`onexpired`).

  `GET /me` says which row is yours: it gets a "you" marker. Your own row has no Remove; a separate
  "Leave workspace" does that, and is absent (not disabled) for the last owner. An owner may change
  their own role while another owner remains; the workspace list is then re-read so every control
  follows the new role.

  Delete is two clicks (the first arms it), like the editor's. A workspace that still holds notes
  answers `409`, and the API's own message is shown. Text interpolation only, never `{@html}`.
-->
<script lang="ts">
  import { ApiError } from '../lib/api'
  import {
    ROLES,
    type Member,
    type Role,
    type Workspace,
    addMember,
    canLeave,
    canManage,
    changeMemberRole,
    createWorkspace,
    deleteWorkspace,
    fetchMe,
    listMembers,
    memberAddBody,
    memberControls,
    removeMember,
    renameWorkspace,
    roleBlurb,
    roleLabel,
    workspaceNameProblem,
  } from '../lib/workspaces'

  const {
    workspaces,
    onchange,
    onexpired,
  }: {
    workspaces: Workspace[]
    /** The set of workspaces (or a name) changed: `App` re-reads it. `deleted` is the id removed. */
    onchange: (deleted?: number) => void | Promise<void>
    onexpired: (reason: string) => void
  } = $props()

  let failure: string | null = $state(null)
  let newName = $state('')
  let creating = $state(false)

  /** The workspace whose members are shown, one at a time so a phone is not a wall of tables. */
  let openId: number | null = $state(null)
  let members: Member[] = $state([])
  let loadingMembers = $state(false)
  let memberFailure: string | null = $state(null)

  /** The caller's account id (`GET /me`); `null` until it answers, or if it cannot be read, in which
   *  case no row is marked and Leave is simply absent. */
  let meId: string | null = $state(null)

  $effect(() => {
    let live = true
    fetchMe().then(
      (me) => live && (meId = me.user_id),
      () => {},
    )
    return () => {
      live = false
    }
  })

  let renameDraft = $state('')
  let addInput = $state('')
  let addRole: Role = $state('viewer')
  let armedDelete: number | null = $state(null)
  let busy = $state(false)

  const open = $derived(workspaces.find((workspace) => workspace.id === openId) ?? null)
  const manage = $derived(canManage(open?.role ?? null))

  function absorb(error: unknown, into: 'page' | 'members'): void {
    if (error instanceof ApiError && error.isUnauthenticated) {
      onexpired(error.message)
      return
    }
    const message = error instanceof Error ? error.message : 'Something went wrong.'
    if (into === 'members') {
      memberFailure = message
    } else {
      failure = message
    }
  }

  async function create(event: SubmitEvent): Promise<void> {
    event.preventDefault()
    const problem = workspaceNameProblem(newName)
    if (problem !== null) {
      failure = problem
      return
    }
    failure = null
    creating = true
    try {
      const made = await createWorkspace(newName.trim())
      newName = ''
      await onchange()
      await show(made.id)
    } catch (error) {
      absorb(error, 'page')
    } finally {
      creating = false
    }
  }

  async function show(id: number): Promise<void> {
    if (openId === id) {
      openId = null
      return
    }
    openId = id
    armedDelete = null
    memberFailure = null
    members = []
    addInput = ''
    renameDraft = workspaces.find((workspace) => workspace.id === id)?.name ?? ''
    loadingMembers = true
    try {
      const found = await listMembers(id)
      if (openId === id) {
        members = found
      }
    } catch (error) {
      absorb(error, 'members')
    } finally {
      if (openId === id) {
        loadingMembers = false
      }
    }
  }

  /** Run one write against the open workspace, report its failure in place, and reload members. */
  async function write(action: () => Promise<unknown>, reload = true): Promise<boolean> {
    if (open === null) {
      return false
    }
    const id = open.id
    memberFailure = null
    busy = true
    try {
      await action()
      if (reload) {
        members = await listMembers(id)
      }
      return true
    } catch (error) {
      absorb(error, 'members')
      return false
    } finally {
      busy = false
    }
  }

  async function rename(event: SubmitEvent): Promise<void> {
    event.preventDefault()
    const problem = workspaceNameProblem(renameDraft)
    if (problem !== null) {
      memberFailure = problem
      return
    }
    if (open !== null && (await write(() => renameWorkspace(open.id, renameDraft.trim()), false))) {
      onchange()
    }
  }

  async function add(event: SubmitEvent): Promise<void> {
    event.preventDefault()
    const body = memberAddBody(addInput, addRole)
    if (body === null) {
      memberFailure = 'Enter an email address or an account id.'
      return
    }
    if (open !== null && (await write(() => addMember(open.id, body)))) {
      addInput = ''
    }
  }

  async function changeRole(member: Member, event: Event): Promise<void> {
    const role = (event.currentTarget as HTMLSelectElement).value as Role
    if (open !== null && (await write(() => changeMemberRole(open.id, member.user_id, role))) && member.user_id === meId) {
      // Your own role moved, so what you may do here (and in the switcher) did too.
      void onchange()
    }
  }

  async function leave(): Promise<void> {
    if (open === null) {
      return
    }
    const id = open.id
    if (await write(() => removeMember(id, meId ?? ''), false)) {
      openId = null
      onchange(id)
    }
  }

  function remove(member: Member): void {
    if (open !== null) {
      void write(() => removeMember(open.id, member.user_id))
    }
  }

  async function destroy(): Promise<void> {
    if (open === null) {
      return
    }
    if (armedDelete !== open.id) {
      armedDelete = open.id
      return
    }
    const id = open.id
    if (await write(() => deleteWorkspace(id), false)) {
      openId = null
      armedDelete = null
      onchange(id)
    } else {
      armedDelete = null
    }
  }
</script>

<section class="workspaces" data-testid="workspaces-page">
  <h1>Workspaces</h1>
  <p class="lede">
    A workspace is a shared set of notes. Each person in it is a viewer (reads), an editor (reads and
    edits) or an owner (also manages the members).
  </p>

  <form class="create" onsubmit={create} data-testid="workspace-create-form">
    <label class="visually-hidden" for="new-workspace">New workspace name</label>
    <input id="new-workspace" type="text" placeholder="New workspace name" bind:value={newName} data-testid="workspace-name-input" />
    <button type="submit" disabled={creating} data-testid="workspace-create">Create</button>
  </form>

  {#if failure}
    <p class="refused" role="alert" data-testid="problem">{failure}</p>
  {/if}

  {#if workspaces.length === 0}
    <p class="empty" data-testid="workspaces-empty">You are not in any workspace yet. Create one above.</p>
  {:else}
    <ul class="list" aria-label="Your workspaces">
      {#each workspaces as workspace (workspace.id)}
        <li>
          <button
            type="button"
            class="row"
            aria-expanded={openId === workspace.id}
            aria-controls="members-{workspace.id}"
            onclick={() => void show(workspace.id)}
            data-testid="workspace-row"
          >
            <span class="name">{workspace.name}</span>
            <span class="role" data-testid="workspace-role">{roleLabel(workspace.role)}</span>
          </button>

          {#if openId === workspace.id}
            <div class="detail" id="members-{workspace.id}" data-testid="workspace-detail">
              {#if manage}
                <form class="inline" onsubmit={rename} data-testid="workspace-rename-form">
                  <label class="visually-hidden" for="rename-workspace">Workspace name</label>
                  <input id="rename-workspace" type="text" bind:value={renameDraft} data-testid="workspace-rename-input" />
                  <button type="submit" disabled={busy || renameDraft.trim() === workspace.name}>Rename</button>
                </form>
              {/if}

              <h2>Members</h2>
              {#if loadingMembers}
                <p class="empty">Loading members…</p>
              {:else}
                <ul class="members" aria-label="Members of {workspace.name}">
                  {#each members as member (member.user_id)}
                    {@const controls = memberControls(workspace.role, member, members, meId)}
                    <li class="member" data-testid="member-row">
                      <span class="who">{member.email}{#if member.user_id === meId}<span class="you" data-testid="member-you">(you)</span>{/if}</span>
                      {#if controls.canChangeRole}
                        <select
                          aria-label="Role of {member.email}"
                          value={member.role}
                          disabled={busy}
                          onchange={(event) => changeRole(member, event)}
                          data-testid="member-role-select"
                        >
                          {#each ROLES as role (role)}
                            <option value={role}>{roleLabel(role)}</option>
                          {/each}
                        </select>
                        {#if controls.canRemove}
                          <button
                            type="button"
                            class="danger"
                            disabled={busy}
                            onclick={() => remove(member)}
                            aria-label="Remove {member.email}"
                            data-testid="member-remove"
                          >
                            Remove
                          </button>
                        {/if}
                      {:else}
                        <span class="role" title={controls.reason ?? undefined} data-testid="member-role">{roleLabel(member.role)}</span>
                      {/if}
                    </li>
                  {/each}
                </ul>
              {/if}

              {#if !loadingMembers && canLeave(members, meId)}
                <div class="leave">
                  <button type="button" class="danger" disabled={busy} onclick={() => void leave()} data-testid="workspace-leave">
                    Leave workspace
                  </button>
                </div>
              {/if}

              {#if manage}
                <form class="add" onsubmit={add} data-testid="member-add-form">
                  <label class="visually-hidden" for="add-member">Email or account id</label>
                  <input id="add-member" type="text" placeholder="Email or account id" bind:value={addInput} data-testid="member-add-input" />
                  <label class="visually-hidden" for="add-role">Role</label>
                  <select id="add-role" bind:value={addRole} data-testid="member-add-role">
                    {#each ROLES as role (role)}
                      <option value={role}>{roleLabel(role)}: {roleBlurb(role)}</option>
                    {/each}
                  </select>
                  <button type="submit" disabled={busy} data-testid="member-add">Add</button>
                </form>
                <p class="help">They need a kaya account already; an email with none is refused.</p>
              {:else}
                <p class="help" data-testid="members-readonly">Only an owner can change who is in this workspace.</p>
              {/if}

              {#if memberFailure}
                <p class="refused" role="alert" data-testid="member-problem">{memberFailure}</p>
              {/if}

              {#if manage}
                <div class="danger-zone">
                  <button type="button" class="danger" disabled={busy} onclick={() => void destroy()} data-testid="workspace-delete">
                    {armedDelete === workspace.id ? 'Confirm delete workspace?' : 'Delete workspace'}
                  </button>
                  {#if armedDelete === workspace.id}
                    <button type="button" onclick={() => (armedDelete = null)}>Cancel</button>
                  {/if}
                  <p class="help">Only an empty workspace can be deleted. Move or delete its notes first.</p>
                </div>
              {/if}
            </div>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .you {
    margin-inline-start: var(--space-1);
    color: var(--on-surface-variant);
    font-size: 0.85em;
  }
  .leave {
    margin-block: var(--space-2);
  }
  .workspaces {
    max-width: var(--pane-max, 38rem);
    padding: var(--pane-pad, 3rem 1.5rem);
  }

  h1 {
    margin: 0 0 0.5rem;
    font-size: var(--type-title-large-size);
  }

  h2 {
    margin: 1.25rem 0 0.5rem;
    font-size: var(--type-title-small-size);
    font-weight: var(--type-title-small-weight);
  }

  .lede,
  .help,
  .empty {
    margin: 0.5rem 0;
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
    line-height: 1.5;
  }

  .create,
  .inline,
  .add {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin: 1rem 0;
  }

  input[type='text'],
  select {
    min-width: 0;
    min-height: 2.5rem;
    padding: 0 0.75rem;
    border: 1px solid var(--outline);
    border-radius: var(--shape-sm);
    background: var(--surface-container-low);
    color: var(--on-surface);
    font: inherit;
    font-size: var(--type-body-medium-size);
  }

  input[type='text'] {
    flex: 1 1 12rem;
  }

  button {
    min-height: 2.5rem;
    padding: 0 1rem;
    border: 0;
    border-radius: var(--shape-full);
    background: var(--secondary-container);
    color: var(--on-secondary-container);
    cursor: pointer;
    font: inherit;
    font-size: var(--type-label-large-size);
    font-weight: var(--type-label-large-weight);
  }

  button:disabled {
    color: color-mix(in srgb, var(--on-surface) calc(var(--state-disabled-content) * 100%), transparent);
    background: color-mix(in srgb, var(--on-surface) calc(var(--state-disabled-container) * 100%), transparent);
    cursor: default;
  }

  button.danger {
    background: var(--error-container);
    color: var(--on-error-container);
  }

  .list,
  .members {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .list {
    margin-top: 1.5rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-md);
    background: var(--surface-container-low);
  }

  .list > li + li {
    border-top: 1px solid var(--outline-variant);
  }

  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    width: 100%;
    min-height: 3.5rem;
    padding: 0.5rem 1rem;
    border-radius: 0;
    background: transparent;
    color: inherit;
    font-size: var(--type-body-large-size);
    text-align: left;
  }

  .row:hover {
    background: var(--layer-hover);
  }

  .name {
    min-width: 0;
    overflow-wrap: anywhere;
    font-weight: 500;
  }

  .role {
    flex: none;
    padding: 0.05rem 0.55rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-full);
    color: var(--on-surface-variant);
    font-size: var(--type-label-medium-size);
  }

  .detail {
    padding: 0 1rem 1rem;
  }

  .member {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    min-height: 3rem;
    border-top: 1px solid var(--outline-variant);
  }

  .who {
    flex: 1 1 10rem;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .danger-zone {
    margin-top: 1.5rem;
    padding-top: 0.5rem;
    border-top: 1px solid var(--outline-variant);
  }

  .refused {
    margin: 0.75rem 0 0;
    color: var(--error);
    font-size: var(--type-body-medium-size);
  }

  .visually-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  @media (max-width: 599.98px) {
    .workspaces {
      padding: var(--pane-pad, 1.5rem 1rem);
    }

    input[type='text'],
    select,
    button {
      min-height: 2.75rem;
    }

    .add select,
    .add button,
    .create button {
      flex: 1 1 auto;
    }
  }
</style>
