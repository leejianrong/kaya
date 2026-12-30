<!--
  The consent screen's allow-list picker (ADR 0020, KAY-176): "everything this account can reach", or
  "only these". It can only remove access, so there is no way here to name a workspace the account
  is not in, and a choice that would reach nothing is reported back as invalid rather than sent.

  Shown by `DeviceApproval.svelte` for both entry paths (the CLI's device flow and a hosted MCP
  client's authorization_code flow). Not on the app shell: it asks `lib/tokenNarrowing.ts` and
  reports a `Narrowing` through `onchange`, nothing more.
-->
<script lang="ts">
  import {
    narrowingOf,
    reachesNothing,
    selectionOf,
    type Narrowing,
  } from '../lib/tokenNarrowing'

  const {
    workspaces,
    initial,
    onchange,
  }: {
    workspaces: { id: number; name: string }[]
    initial?: Narrowing
    onchange: (narrowing: Narrowing, valid: boolean) => void
  } = $props()

  // The pre-selection is read once: after that the person owns the choice.
  // svelte-ignore state_referenced_locally
  const start = selectionOf(initial)
  let everything = $state(start.everything)
  let personal = $state(start.personal)
  let ids = $state<number[]>([...start.ids])

  function toggle(id: number): void {
    ids = ids.includes(id) ? ids.filter((other) => other !== id) : [...ids, id]
  }

  $effect(() => {
    const narrowing = narrowingOf(
      { everything, personal, ids: new Set(ids) },
      workspaces.map((workspace) => workspace.id),
    )
    onchange(narrowing, !reachesNothing(narrowing))
  })
</script>

<fieldset class="picker" data-testid="workspace-picker">
  <legend>What may it reach?</legend>
  <label>
    <input type="radio" name="reach" checked={everything} onchange={() => (everything = true)} />
    Everything this account can: personal notes and every workspace
  </label>
  <label>
    <input
      type="radio"
      name="reach"
      checked={!everything}
      onchange={() => (everything = false)}
      data-testid="reach-only"
    />
    Only what I pick below
  </label>

  {#if !everything}
    <div class="only">
      <label>
        <input type="checkbox" bind:checked={personal} data-testid="reach-personal" />
        Personal notes
      </label>
      {#each workspaces as workspace (workspace.id)}
        <label>
          <input
            type="checkbox"
            checked={ids.includes(workspace.id)}
            onchange={() => toggle(workspace.id)}
            data-testid="reach-workspace-{workspace.id}"
          />
          {workspace.name}
        </label>
      {/each}
      {#if !personal && ids.length === 0}
        <p class="refused" role="alert" data-testid="reach-nothing">
          Pick at least one, or this token could reach nothing.
        </p>
      {/if}
    </div>
  {/if}
  <p class="help">Narrowing only ever removes access; it never gives more than your account has.</p>
</fieldset>

<style>
  .picker {
    margin: 1rem 0;
    padding: 0.5rem 1rem 0.75rem;
    border: 1px solid var(--outline-variant);
    border-radius: var(--shape-md);
  }

  legend {
    padding: 0 0.25rem;
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
  }

  label {
    display: block;
    margin: 0.35rem 0;
  }

  .only {
    margin-left: 1.5rem;
  }

  .help {
    margin: 0.5rem 0 0;
    color: var(--on-surface-variant);
    font-size: var(--type-body-medium-size);
  }
</style>
