<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'No preview for this kind of file': 'Nessuna anteprima per questo tipo di file',
    'A note is read in its own page': 'Una nota si legge nella sua pagina',
  });
</script>

<script lang="ts">
  /**
   * A look at the document beside its card. Registry ID: dms.preview, the
   * widget of the field that carries `{url, how}` (dms_card), as dms.open.
   * Only what the browser shows without running anything: a PDF in its
   * viewer, an image; for anything else, a word. The file comes from its
   * signed URL, as when it is opened.
   */
  import { _ } from '$kitebase/i18n';
  import { mediaUrl } from '$kitebase/api/media';

  interface Props {
    value?: unknown;
    record?: Record<string, unknown>;
  }

  let { value, record }: Props = $props();

  const how = $derived((value as { how?: string } | null)?.how);
  const src = $derived(how === 'inline' ? mediaUrl((value as { url?: string }).url) : null);
  const mime = $derived(String(record?.mime ?? ''));
</script>

<div class="preview">
  {#if src && mime === 'application/pdf'}
    <iframe {src} title={String(record?.title ?? '')}></iframe>
  {:else if src && mime.startsWith('image/')}
    <img {src} alt={String(record?.title ?? '')} />
  {:else if how === 'note'}
    <p class="note">{_('A note is read in its own page')}</p>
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
</style>
