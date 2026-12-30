<!--
  KAY-175: the confirm step of "Move to workspace…". A move changes who can see a note, so it is never
  one click: this names the note, where it is and where it goes, says what that means, and waits for
  an explicit Confirm. The caller only mounts it when `targets` is not empty (`moveTargets`, which has
  already applied MANAGE on the source and WRITE on the destination), so there is nothing here to
  disable. A refusal from the server is shown in place; the dialog stays open.

  Focus goes to the destination (or Cancel when there is one choice, so Enter cannot confirm), and
  returns to what opened it. Escape and the scrim cancel; Tab stays inside.
-->
<script lang="ts">
  import { untrack } from 'svelte'

  import { MOVE_WARNING, type Container, type MoveTarget, moveSummary } from '../lib/workspaces'

  const {
    title,
    from,
    targets,
    onconfirm,
    oncancel,
  }: {
    title: string
    /** The source container's name. */
    from: string
    targets: MoveTarget[]
    /** Resolves to a refusal message to show, or `null` once the move is done. */
    onconfirm: (to: Container) => Promise<string | null>
    oncancel: () => void
  } = $props()

  const key = (container: Container): string => (container === null ? 'personal' : String(container))

  let chosen = $state(untrack(() => key(targets[0]?.container ?? null)))
  let busy = $state(false)
  let problem: string | null = $state(null)
  let dialog: HTMLElement | undefined = $state()

  const target = $derived(targets.find((found) => key(found.container) === chosen) ?? targets[0])

  $effect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialog?.querySelector<HTMLElement>('select, [data-testid="move-cancel"]')?.focus()
    return () => {
      if (opener?.isConnected) {
        opener.focus()
      }
    }
  })

  async function confirm(): Promise<void> {
    if (target === undefined || busy) {
      return
    }
    busy = true
    problem = null
    problem = await onconfirm(target.container)
    busy = false
  }

  function onkeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault()
      oncancel()
      return
    }
    if (event.key !== 'Tab' || dialog === undefined) {
      return
    }
    const stops = [...dialog.querySelectorAll<HTMLElement>('select, button:not([disabled])')]
    const first = stops[0]
    const last = stops[stops.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last?.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first?.focus()
    }
  }
</script>

<div class="scrim" role="presentation" onclick={oncancel} data-testid="move-scrim"></div>
<div
  class="dialog"
  role="dialog"
  aria-modal="true"
  aria-labelledby="move-heading"
  tabindex="-1"
  bind:this={dialog}
  {onkeydown}
  data-testid="move-dialog"
>
  <h2 id="move-heading">Move to workspace</h2>
  {#if target !== undefined}
    <p data-testid="move-summary">{moveSummary(title, from, target.name)}</p>
  {/if}
  {#if targets.length > 1}
    <label class="field">
      <span>Destination</span>
      <select bind:value={chosen} disabled={busy} data-testid="move-destination">
        {#each targets as option (key(option.container))}
          <option value={key(option.container)}>{option.name}</option>
        {/each}
      </select>
    </label>
  {/if}
  <p class="warning">{MOVE_WARNING}</p>
  {#if problem !== null}
    <p class="refused" role="alert" data-testid="move-problem">{problem}</p>
  {/if}
  <div class="actions">
    <button type="button" onclick={oncancel} disabled={busy} data-testid="move-cancel">Cancel</button>
    <button type="button" class="primary" onclick={() => void confirm()} disabled={busy} data-testid="move-confirm">
      Confirm move
    </button>
  </div>
</div>

<style>
  .scrim {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: color-mix(in srgb, var(--scrim) 40%, transparent);
  }
  .dialog {
    position: fixed;
    z-index: 61;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    width: min(26rem, calc(100vw - 2rem));
    padding: var(--space-4);
    display: grid;
    gap: var(--space-3);
    background: var(--surface-container-high);
    color: var(--on-surface);
    border-radius: var(--shape-lg);
    box-shadow: var(--elevation-float);
  }
  h2,
  p {
    margin: 0;
  }
  h2 {
    font-size: 1.1rem;
  }
  .warning {
    color: var(--on-surface-variant);
    font-size: 0.9rem;
  }
  .field {
    display: grid;
    gap: var(--space-1);
  }
  .refused {
    color: var(--error);
  }
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
  }
  .primary {
    background: var(--primary);
    color: var(--on-primary);
    border: none;
    border-radius: var(--shape-full);
    padding: var(--space-2) var(--space-4);
    cursor: pointer;
  }
</style>
