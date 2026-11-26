<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Open': 'Apri',
    'Download': 'Scarica',
    'Open the link': 'Apri il collegamento',
  });
</script>

<script lang="ts">
  /**
   * How a document of the card opens. Registry ID: dms.open, the widget of a
   * field whose value is `{url, how}` (dms_card): a link in a tab of its own,
   * a file the browser shows in a tab, any other file saved. The server
   * decides which, and serves a file that could run anything as an
   * attachment whatever the link says.
   */
  import { _ } from '$kitebase/i18n';
  import { mediaUrl } from '$kitebase/api/media';
  import { Download, ExternalLink } from '@lucide/svelte';

  interface Props {
    value?: unknown;
  }

  let { value }: Props = $props();

  const how = $derived((value as { how?: string } | null)?.how);
  const raw = $derived((value as { url?: string } | null)?.url);
  // A link is the address as written (http, https, mailto: the server allows
  // no other); a file is a signed URL under the API
  const href = $derived(how === 'link'
    ? (typeof raw === 'string' && /^(https?:|mailto:)/i.test(raw) ? raw : null)
    : mediaUrl(raw));
  const label = $derived(how === 'link' ? _('Open the link') : how === 'inline' ? _('Open') : _('Download'));
</script>

{#if href}
  <a class="open" {href} target="_blank" rel="noopener noreferrer"
     download={how === 'download' ? '' : undefined}>
    {#if how === 'download'}<Download size={14} />{:else}<ExternalLink size={14} />{/if}
    {label}
  </a>
{/if}

<style>
  .open {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.3rem 0.7rem;
    border: 1px solid var(--kb-accent-border);
    border-radius: 4px;
    background: var(--kb-accent-subtle);
    color: var(--kb-accent);
    font-size: 0.875rem;
    text-decoration: none;
  }
  .open:hover { background: var(--kb-accent-light); }
</style>
