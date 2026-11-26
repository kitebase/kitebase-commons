<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Read': 'Leggi',
    'Write': 'Scrivi',
    'Save': 'Salva',
    'Saved': 'Salvata',
    'Not saved': 'Non salvata',
    'The note is empty': 'La nota è vuota',
    'The note could not be read': 'Non è stato possibile leggere la nota',
    'The note could not be saved': 'Non è stato possibile salvare la nota',
    'What you wrote': 'Quello che hai scritto',
    'Keep writing': 'Continua a scrivere',
    'Read the note again': 'Rileggi la nota',
    'The note changed since you opened it: what you wrote is in the details, copy it before reloading.':
      'La nota è cambiata da quando l\'hai aperta: quello che hai scritto è nei dettagli, copialo prima di ricaricare.',
  });
</script>

<script lang="ts">
  /**
   * A note, read and written. Registry ID: dms.note, the content of the page
   * dms_note, opened with `{uuid}` (the page's trigger).
   *
   * Read shows the text as the server renders it (dms_note: no raw HTML); an
   * empty note opens in Write.
   * Write edits the body only, the frontmatter staying the card's, with the
   * editor of the Markdown fields and its source button. The editor
   * normalizes markdown as it writes it back, so nothing is saved unless the
   * text was changed: a note only opened stays as it is on disk.
   *
   * The save sends the digest read (dms_note_write): a note changed meanwhile
   * is refused, not overwritten. Leaving with changes saves them; refused,
   * the text written is shown in the error, to be copied.
   */
  import { onDestroy, onMount } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { errorText } from '$kitebase/api/envelope';
  import { msgbox } from '$kitebase/components/msgbox.svelte';
  import { BookOpen, PenLine, Save } from '@lucide/svelte';

  interface Props {
    trigger?: Record<string, unknown>;
    uuid?: string;
    onEvent?: (name: string, data: unknown) => void;
  }

  let { trigger, uuid: given, onEvent }: Props = $props();

  const uuid = $derived(given ?? (trigger?.uuid as string | undefined));

  let title = $state('');
  let html = $state('');
  let saved = $state('');          // the body as on disk
  let text = $state('');           // the body being written
  let digest = $state<string | null>(null);
  let mode = $state<'read' | 'write'>('read');
  let error = $state<string | null>(null);
  let status = $state<string | null>(null);
  let saving = $state(false);

  const dirty = $derived(mode === 'write' && text !== saved);
  const editor = import('$kitebase/components/editor/MarkdownEditor.svelte');

  async function load() {
    if (!uuid) return;
    const res = await api.endpoint('dms_note', { uuid });
    if (res.status !== 'success') {
      error = errorText(res, _('The note could not be read'));
      return;
    }
    const note = res.data as { title: string; body: string; html: string; digest: string };
    title = note.title;
    html = note.html;
    saved = text = note.body;
    digest = note.digest;
    error = null;
  }

  async function save(): Promise<boolean> {
    if (!uuid || !dirty || saving) return true;
    saving = true;
    const body = text;
    try {
      const res = await api.endpoint('dms_note_write', { uuid, body, expect: digest });
      if (res.status !== 'success') {
        if (res.error_type !== 'Conflict') {
          await msgbox.error(errorText(res, _('The note could not be saved')), undefined, title);
          return false;
        }
        // Someone saved it first: what was written stays here to copy, and
        // the note as it is now can be read again in its place
        const again = await msgbox.show({
          title,
          message: _('The note changed since you opened it: what you wrote is in the details, copy it before reloading.'),
          detail: body,
          detailLabel: _('What you wrote'),
          variant: 'warning',
          modal: true,
          buttons: [
            { label: _('Keep writing'), value: false, variant: 'secondary' },
            { label: _('Read the note again'), value: true, variant: 'primary' },
          ],
        });
        if (again) await load();
        return false;
      }
      digest = (res.data as { digest: string }).digest;
      saved = body;
      status = _('Saved');
      setTimeout(() => (status = null), 2500);
      onEvent?.('changed', { uuid });
      return true;
    } finally {
      saving = false;
    }
  }

  async function read() {
    if (dirty && !(await save())) return;
    await load();
    mode = 'read';
  }

  function onKeydown(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 's' && mode === 'write') {
      e.preventDefault();
      save();
    }
  }

  // Closing the browser with changes: the browser asks
  function beforeUnload(e: BeforeUnloadEvent) {
    if (dirty) e.preventDefault();
  }

  // An empty note, just created, is there to be written
  onMount(async () => {
    await load();
    if (!error && !saved.trim()) mode = 'write';
  });
  // Leaving the page with changes: they are saved
  onDestroy(() => { if (dirty) save(); });
</script>

<svelte:window onbeforeunload={beforeUnload} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="dms-note" onkeydown={onKeydown}>
  <div class="bar">
    <h2>{title}</h2>
    {#if status}<span class="status">{status}</span>{/if}
    {#if dirty}<span class="status dirty">{_('Not saved')}</span>{/if}
    <div class="modes" role="group">
      <button class:active={mode === 'read'} onclick={read}><BookOpen size={14} /> {_('Read')}</button>
      <button class:active={mode === 'write'} onclick={() => (mode = 'write')}><PenLine size={14} /> {_('Write')}</button>
    </div>
    {#if mode === 'write'}
      <button class="primary" disabled={!dirty || saving} onclick={save}><Save size={14} /> {_('Save')}</button>
    {/if}
  </div>

  {#if error}
    <p class="error">{error}</p>
  {:else if mode === 'read'}
    <article class="text">
      {#if html.trim()}
        <!-- Rendered by the server with raw HTML off: the markup is markdown-it's own -->
        {@html html}
      {:else}
        <p class="empty">{_('The note is empty')}</p>
      {/if}
    </article>
  {:else}
    <div class="editor">
      {#await editor then { default: MarkdownEditor }}
        <MarkdownEditor value={text} onchange={(v) => (text = v ?? '')} field={{ name: 'body', label: title }} />
      {/await}
    </div>
  {/if}
</div>

<style>
  .dms-note {
    height: 100%;
    display: flex;
    flex-direction: column;
    background: var(--kb-bg);
    color: var(--kb-text);
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.5rem 0.9rem;
    border-bottom: 1px solid var(--kb-border);
    background: var(--kb-surface);
  }
  h2 {
    flex: 1;
    min-width: 0;
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .status { font-size: 0.8rem; color: var(--kb-success); }
  .status.dirty { color: var(--kb-warning); }
  .modes { display: inline-flex; border: 1px solid var(--kb-border-input); border-radius: 4px; overflow: hidden; }
  button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.3rem 0.65rem;
    border: 0;
    background: var(--kb-bg);
    color: var(--kb-text-muted);
    font-size: 0.85rem;
    cursor: pointer;
  }
  .modes button + button { border-left: 1px solid var(--kb-border-input); }
  .modes button.active { background: var(--kb-accent-subtle); color: var(--kb-accent); }
  button.primary {
    border-radius: 4px;
    background: var(--kb-accent);
    color: var(--kb-bg);
  }
  button.primary:disabled { opacity: 0.45; cursor: default; }
  .error { margin: 1rem; color: var(--kb-danger); }
  .text {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 1rem 1.5rem 2rem;
    max-width: 52rem;
    line-height: 1.55;
  }
  .text :global(h1), .text :global(h2), .text :global(h3) { margin: 1.1em 0 0.4em; font-weight: 600; }
  .text :global(h1) { font-size: 1.4rem; }
  .text :global(h2) { font-size: 1.2rem; }
  .text :global(h3) { font-size: 1.05rem; }
  .text :global(p), .text :global(ul), .text :global(ol), .text :global(table) { margin: 0 0 0.8em; }
  .text :global(ul) { list-style: disc; padding-left: 1.4rem; }
  .text :global(ol) { list-style: decimal; padding-left: 1.4rem; }
  .text :global(a) { color: var(--kb-accent); text-decoration: underline; }
  .text :global(code) { font-family: ui-monospace, monospace; font-size: 0.9em; background: var(--kb-surface); padding: 0 0.2em; border-radius: 3px; }
  .text :global(pre) { background: var(--kb-surface); padding: 0.6rem 0.8rem; border-radius: 4px; overflow-x: auto; }
  .text :global(blockquote) { border-left: 3px solid var(--kb-border); padding-left: 0.8rem; color: var(--kb-text-muted); }
  .text :global(th), .text :global(td) { border: 1px solid var(--kb-border); padding: 0.25rem 0.5rem; }
  .empty { color: var(--kb-text-subtle); font-style: italic; }
  .editor {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 0.75rem 1rem;
  }
</style>
