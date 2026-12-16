<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'No preview for this kind of file': 'Nessuna anteprima per questo tipo di file',
    'The note is empty': 'La nota è vuota',
    'Loading...': 'Caricamento...',
    'The file could not be read': 'Il file non si è potuto leggere',
    'Only the beginning is shown': 'Si vede solo l\'inizio',
  });
</script>

<script lang="ts">
  /**
   * A look at the document beside its card. Registry ID: dms.preview, the
   * widget of the field that carries `{url, how}` (dms_card), as dms.open.
   * Only what the browser shows without running anything: a PDF in its
   * viewer, an image, a text file as plain text (its beginning, when long), a
   * note as it is read in its page; for anything else, a word. The file comes
   * from its signed URL, as when it is opened.
   */
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { mediaUrl } from '$kitebase/api/media';
  import Rendered from './Rendered.svelte';

  // Read as text: what a person writes or a program exports
  const TEXT = new Set(['txt', 'csv', 'md', 'json', 'xml', 'log', 'yaml', 'yml']);
  const MAX_BYTES = 200_000;

  interface Props {
    value?: unknown;
    record?: Record<string, unknown>;
  }

  let { value, record }: Props = $props();

  const how = $derived((value as { how?: string } | null)?.how);
  const src = $derived(how === 'inline' ? mediaUrl((value as { url?: string }).url) : null);
  const mime = $derived(String(record?.mime ?? ''));
  const name = $derived(String(record?.original_name ?? ''));
  const ext = $derived(name.includes('.') ? name.split('.').pop()!.toLowerCase() : '');
  // A text file opens in its page: the file itself is in `file`
  const textUrl = $derived(how === 'text'
    ? mediaUrl((value as { file?: string } | null)?.file)
    : how !== 'note' && how !== 'link' && TEXT.has(ext)
      ? mediaUrl((value as { url?: string } | null)?.url) : null);

  let text = $state<string | null>(null);
  let cut = $state(false);
  let failed = $state(false);

  // The page of a note is opened by its uuid, which is its `url`
  const uuid = $derived(how === 'note' ? (value as { url?: string }).url : null);
  let html = $state<string | null>(null);

  /** UTF-8 when it is, the Windows encoding otherwise, as the server reads it. */
  function decode(bytes: Uint8Array): string {
    try {
      return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch {
      return new TextDecoder('windows-1252').decode(bytes);
    }
  }

  $effect(() => {
    const url = textUrl;
    text = null; cut = false; failed = false;
    if (!url) return;
    let gone = false;
    fetch(url)
      .then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(r.status)))
      .then((buffer) => {
        if (gone) return;
        cut = buffer.byteLength > MAX_BYTES;
        text = decode(new Uint8Array(buffer.slice(0, MAX_BYTES)));
      })
      .catch(() => { if (!gone) failed = true; });
    return () => { gone = true; };
  });

  $effect(() => {
    if (!uuid) return;
    html = null; failed = false;
    let gone = false;
    api.endpoint('dms_note', { uuid }).then((res) => {
      if (gone) return;
      if (res.status === 'success') html = (res.data as { html: string }).html;
      else failed = true;
    });
    return () => { gone = true; };
  });
</script>

<div class="preview">
  {#if src && mime === 'application/pdf'}
    <iframe {src} title={String(record?.title ?? '')}></iframe>
  {:else if src && mime.startsWith('image/')}
    <img {src} alt={String(record?.title ?? '')} />
  {:else if textUrl}
    {#if failed}
      <p class="note">{_('The file could not be read')}</p>
    {:else if text === null}
      <p class="note">{_('Loading...')}</p>
    {:else}
      <div class="text">
        {#if cut}<p class="note">{_('Only the beginning is shown')}</p>{/if}
        <pre>{text}</pre>
      </div>
    {/if}
  {:else if how === 'note'}
    {#if failed}
      <p class="note">{_('The file could not be read')}</p>
    {:else if html === null}
      <p class="note">{_('Loading...')}</p>
    {:else if !html.trim()}
      <p class="note">{_('The note is empty')}</p>
    {:else}
      <div class="text page"><Rendered {html} /></div>
    {/if}
  {:else}
    <p class="note">{_('No preview for this kind of file')}</p>
  {/if}
</div>

<style>
  .preview {
    height: 32rem;
    display: flex;
    align-items: flex-start;
    justify-content: center;
    border: 1px solid var(--kb-border);
    border-radius: 4px;
    background: var(--kb-surface);
    overflow: hidden;
  }
  iframe { width: 100%; height: 100%; border: 0; background: var(--kb-bg); }
  img { max-width: 100%; max-height: 100%; object-fit: contain; }
  .note { margin: 1rem; color: var(--kb-text-subtle); font-size: 0.875rem; }
  .text { width: 100%; height: 100%; overflow: auto; }
  .page { padding: 0.75rem 1rem; background: var(--kb-bg); color: var(--kb-text); }
  pre {
    margin: 0;
    padding: 0.75rem 1rem;
    font-family: ui-monospace, monospace;
    font-size: 0.8rem;
    line-height: 1.45;
    white-space: pre-wrap;
    word-break: break-word;
    color: var(--kb-text);
  }
</style>
