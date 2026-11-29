<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Open': 'Apri',
    'Download': 'Scarica',
    'Open the link': 'Apri il collegamento',
    'Open the note': 'Apri la nota',
    'Open the text': 'Apri il testo',
  });
</script>

<script lang="ts">
  /**
   * How a document of the card opens. Registry ID: dms.open, the widget of a
   * field whose value is `{url, how}` (dms_card): a link in a tab of its own,
   * a note or a text file in its page (a text file also downloaded, from
   * `file`), a file the browser shows in a tab, any other file saved. The server
   * decides which, and serves a file that could run anything as an
   * attachment whatever the link says.
   */
  import { getContext } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import PanelPage from '$kitebase/components/PanelPage.svelte';
  import { stack as globalStack, type StackInstance } from '$kitebase/stack/stack.svelte';
  import { mediaUrl } from '$kitebase/api/media';
  import { Download, ExternalLink, FilePen, NotebookPen } from '@lucide/svelte';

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

  const stack = getContext<StackInstance>('kb:stack') ?? globalStack;
  const openNote = () => stack.push(PanelPage, { panelId: 'dms_note', uuid: raw });
  const openText = () => stack.push(PanelPage, { panelId: 'dms_text', uuid: raw });
  const file = $derived(mediaUrl((value as { file?: string } | null)?.file));
</script>

{#if how === 'text' && raw}
  <span class="both">
    <button class="open" onclick={openText}><FilePen size={14} /> {_('Open the text')}</button>
    {#if file}
      <a class="open" href={file} download=""><Download size={14} /> {_('Download')}</a>
    {/if}
  </span>
{:else if how === 'note' && raw}
  <button class="open" onclick={openNote}><NotebookPen size={14} /> {_('Open the note')}</button>
{:else if href}
  <a class="open" {href} target="_blank" rel="noopener noreferrer"
     download={how === 'download' ? '' : undefined}>
    {#if how === 'download'}<Download size={14} />{:else}<ExternalLink size={14} />{/if}
    {label}
  </a>
{/if}

<style>
  .both { display: inline-flex; gap: 0.5rem; flex-wrap: wrap; }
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
  button.open { cursor: pointer; font: inherit; font-size: 0.875rem; }
  .open:hover { background: var(--kb-accent-light); }
</style>
