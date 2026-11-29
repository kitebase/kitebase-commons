<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Save': 'Salva',
    'Saved': 'Salvato',
    'Not saved': 'Non salvato',
    'Download': 'Scarica',
    'The file could not be read': 'Non è stato possibile leggere il file',
    'The file could not be saved': 'Non è stato possibile salvare il file',
    'What you wrote': 'Quello che hai scritto',
    'Keep writing': 'Continua a scrivere',
    'Read the file again': 'Rileggi il file',
    'The file changed since you opened it: what you wrote is in the details, copy it before reloading.':
      'Il file è cambiato da quando l\'hai aperto: quello che hai scritto è nei dettagli, copialo prima di ricaricare.',
  });
</script>

<script lang="ts">
  /**
   * A text file, read and written in place. Registry ID: dms.text, the content
   * of the page dms_text, opened with `{uuid}` (the page's trigger).
   *
   * The text as it is, in a plain editor: a csv or a json is not markdown, and
   * nothing is reformatted. Save writes it back only when it changed, in the
   * file's own encoding and line endings (the server keeps them), with the
   * digest read: a file changed meanwhile is refused, and what was written is
   * shown to be copied. Download gives the file as it is on disk.
   */
  import { onDestroy, onMount } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { errorText } from '$kitebase/api/envelope';
  import { mediaUrl } from '$kitebase/api/media';
  import { msgbox } from '$kitebase/components/msgbox.svelte';
  import { Download, Save } from '@lucide/svelte';

  interface Props {
    trigger?: Record<string, unknown>;
    uuid?: string;
    onEvent?: (name: string, data: unknown) => void;
  }

  let { trigger, uuid: given, onEvent }: Props = $props();

  const uuid = $derived(given ?? (trigger?.uuid as string | undefined));

  let title = $state('');
  let format = $state('');
  let encoding = $state('');
  let url = $state<string | null>(null);
  let saved = $state('');          // the text as on disk
  let text = $state('');           // the text being written
  let digest = $state<string | null>(null);
  let error = $state<string | null>(null);
  let status = $state<string | null>(null);
  let saving = $state(false);

  const dirty = $derived(text !== saved);
  const href = $derived(mediaUrl(url));

  interface TextFile {
    title: string; format: string; encoding: string; body: string; digest: string; url: string;
  }

  function take(file: TextFile) {
    title = file.title;
    format = file.format;
    encoding = file.encoding;
    url = file.url;
    saved = text = file.body;
    digest = file.digest;
  }

  async function load() {
    if (!uuid) return;
    const res = await api.endpoint('dms_text', { uuid });
    if (res.status !== 'success') {
      error = errorText(res, _('The file could not be read'));
      return;
    }
    take(res.data as TextFile);
    error = null;
  }

  async function save(): Promise<boolean> {
    if (!uuid || !dirty || saving) return true;
    saving = true;
    const body = text;
    try {
      const res = await api.endpoint('dms_text_write', { uuid, body, expect: digest });
      if (res.status !== 'success') {
        if (res.error_type !== 'Conflict') {
          await msgbox.error(errorText(res, _('The file could not be saved')), undefined, title);
          return false;
        }
        const again = await msgbox.show({
          title,
          message: _('The file changed since you opened it: what you wrote is in the details, copy it before reloading.'),
          detail: body,
          detailLabel: _('What you wrote'),
          variant: 'warning',
          modal: true,
          buttons: [
            { label: _('Keep writing'), value: false, variant: 'secondary' },
            { label: _('Read the file again'), value: true, variant: 'primary' },
          ],
        });
        if (again) await load();
        return false;
      }
      const file = res.data as TextFile;
      digest = file.digest;
      url = file.url;
      saved = body;
      status = _('Saved');
      setTimeout(() => (status = null), 2500);
      onEvent?.('changed', { uuid });
      return true;
    } finally {
      saving = false;
    }
  }

  function onKeydown(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 's') {
      e.preventDefault();
      save();
    }
  }

  function beforeUnload(e: BeforeUnloadEvent) {
    if (dirty) e.preventDefault();
  }

  onMount(load);
  // Leaving the page with changes: they are saved
  onDestroy(() => { if (dirty) save(); });
</script>

<svelte:window onbeforeunload={beforeUnload} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="dms-text" onkeydown={onKeydown}>
  <div class="bar">
    <h2>{title}</h2>
    {#if format}<span class="format">{format}{#if encoding && encoding !== 'utf-8'} &middot; {encoding}{/if}</span>{/if}
    {#if status}<span class="status">{status}</span>{/if}
    {#if dirty}<span class="status dirty">{_('Not saved')}</span>{/if}
    {#if href}
      <a class="button" {href} download=""><Download size={14} /> {_('Download')}</a>
    {/if}
    <button class="primary" disabled={!dirty || saving} onclick={save}><Save size={14} /> {_('Save')}</button>
  </div>

  {#if error}
    <p class="error">{error}</p>
  {:else}
    <textarea bind:value={text} spellcheck="false" aria-label={title}></textarea>
  {/if}
</div>

<style>
  .dms-text {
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
  .format {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--kb-text-subtle);
  }
  .status { font-size: 0.8rem; color: var(--kb-success); }
  .status.dirty { color: var(--kb-warning); }
  button, .button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.3rem 0.65rem;
    border: 1px solid var(--kb-border-input);
    border-radius: 4px;
    background: var(--kb-bg);
    color: var(--kb-text-muted);
    font-size: 0.85rem;
    text-decoration: none;
    cursor: pointer;
  }
  .button:hover { background: var(--kb-surface-hover); }
  button.primary {
    border-color: var(--kb-accent);
    background: var(--kb-accent);
    color: var(--kb-bg);
  }
  button.primary:disabled { opacity: 0.45; cursor: default; }
  .error { margin: 1rem; color: var(--kb-danger); }
  textarea {
    flex: 1;
    min-height: 0;
    margin: 0;
    padding: 0.75rem 1rem;
    border: 0;
    resize: none;
    outline: none;
    background: var(--kb-bg);
    color: var(--kb-text);
    font-family: ui-monospace, monospace;
    font-size: 0.85rem;
    line-height: 1.5;
    tab-size: 4;
  }
</style>
