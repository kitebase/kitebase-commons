<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Not linked to any record': 'Non collegato a nessun record',
    'Link to...': 'Collega a...',
    'Link to': 'Collega a',
    'Error': 'Errore',
  });
</script>

<script lang="ts">
  /**
   * The records a document is linked to, on its card. Registry ID: dms.links,
   * the widget of a field whose value is the document's uuid (dms_card). Only
   * the records the user reads are listed; one opens in its form. "Link
   * to..." asks the server for the table and the record (links.link_to_dialog).
   */
  import { getContext } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { errorText } from '$kitebase/api/envelope';
  import { applyResult } from '$kitebase/components/resultAction';
  import DataFormView from '$kitebase/components/DataFormView.svelte';
  import { stack as globalStack, type StackInstance } from '$kitebase/stack/stack.svelte';
  import { Link2 } from '@lucide/svelte';

  interface Linked {
    model: string;
    id: string;
    label: string;
    role: string | null;
  }

  interface Props {
    value?: unknown;
  }

  let { value }: Props = $props();

  const stack = getContext<StackInstance>('kb:stack') ?? globalStack;
  const uuid = $derived(typeof value === 'string' ? value : null);

  let items = $state<Linked[] | null>(null);
  let canLink = $state(false);
  let error = $state<string | null>(null);

  async function load() {
    if (!uuid) return;
    const res = await api.endpoint('dms_document_links', { uuid });
    if (res.status === 'success') {
      const data = res.data as { links: Linked[]; can_link: boolean };
      items = data.links;
      canLink = data.can_link;
      error = null;
    } else {
      error = errorText(res, _('Error'));
    }
  }

  $effect(() => {
    void uuid;
    items = null;
    void load();
  });

  async function linkTo() {
    const res = await api.endpoint('dms_link_to', { uuid });
    await applyResult(res, { title: _('Link to'), stack, reload: () => void load() });
    await load();
  }

  const open = (item: Linked) => stack.push(DataFormView, {
    formId: `${item.model.toLowerCase()}_form`, recordId: item.id, title: item.label,
  });
</script>

<div class="links">
  {#if error}
    <p class="note error">{error}</p>
  {:else if items}
    {#if items.length === 0}
      <p class="note">{_('Not linked to any record')}</p>
    {:else}
      <ul>
        {#each items as item (`${item.model}:${item.id}`)}
          <li>
            <button class="record" onclick={() => open(item)}>{item.label}</button>
            {#if item.role}<span class="role">{item.role}</span>{/if}
          </li>
        {/each}
      </ul>
    {/if}
    {#if canLink}
      <button class="add" onclick={linkTo}><Link2 size={14} /> {_('Link to...')}</button>
    {/if}
  {/if}
</div>

<style>
  .links { display: flex; flex-direction: column; gap: 0.5rem; }
  .note { color: var(--kb-text-subtle); font-size: 0.875rem; margin: 0; }
  .error { color: var(--kb-danger); }
  ul { list-style: none; margin: 0; padding: 0; }
  li {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.3rem 0;
    border-bottom: 1px solid var(--kb-border);
  }
  .record {
    border: none;
    background: none;
    padding: 0;
    font: inherit;
    font-size: 0.9rem;
    color: var(--kb-accent);
    cursor: pointer;
    text-align: left;
  }
  .record:hover { text-decoration: underline; }
  .role {
    padding: 0 0.4rem;
    border-radius: 3px;
    background: var(--kb-accent-subtle);
    color: var(--kb-accent);
    font-size: 0.8rem;
  }
  .add {
    align-self: flex-start;
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.25rem 0.65rem;
    border: 1px solid var(--kb-border);
    border-radius: 4px;
    background: var(--kb-surface);
    color: var(--kb-text);
    font-size: 0.875rem;
    cursor: pointer;
  }
  .add:hover { background: var(--kb-surface-hover); }
</style>
