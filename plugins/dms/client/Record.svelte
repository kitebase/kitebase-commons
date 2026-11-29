<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Loading...': 'Caricamento...',
    'No documents yet': 'Nessun documento',
    'Save the record to file its documents': 'Salva il record per archiviarne i documenti',
    'Pick a row to see its documents': 'Scegli una riga per vederne i documenti',
    'Upload': 'Carica',
    'Link a document': 'Collega un documento',
    'Unlink': 'Scollega',
    'Open': 'Apri',
    'Edit the text': 'Modifica il testo',
    'Download': 'Scarica',
    'Take this document out of the record? It stays where it is.':
      'Togliere questo documento dal record? Resta dove si trova.',
    'Error': 'Errore',
  });
</script>

<script lang="ts">
  /**
   * The documents of one record, its fascicolo. Registry ID: dms.record. In a
   * form's layout (`{type: plugin, component: dms.record}`) the form gives the
   * table and the record; beside a list, the view names the table in
   * `props.model` and the area's trigger gives the row, as for
   * activities.timeline. The table declares `dms.links`, or the server
   * refuses.
   *
   * Each user sees the documents they may: the server decides, and says what
   * the user may do here (upload, link one that exists, unlink). The dialogs
   * are the server's (`applyResult`); the list reads again after each.
   */
  import { getContext } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { errorText } from '$kitebase/api/envelope';
  import { mediaUrl } from '$kitebase/api/media';
  import { msgbox } from '$kitebase/components/msgbox.svelte';
  import { applyResult } from '$kitebase/components/resultAction';
  import PanelPage from '$kitebase/components/PanelPage.svelte';
  import { stack as globalStack, type StackInstance } from '$kitebase/stack/stack.svelte';
  import { Download, ExternalLink, FilePen, FileText, Link2, Link2Off, NotebookPen, Paperclip, Upload } from '@lucide/svelte';

  interface Doc {
    id: number;
    uuid: string;
    kind: 'file' | 'note' | 'link';
    title: string;
    type: string | null;
    container_id: string;
    container: string;
    format: string | null;
    role: string | null;
    open: { url: string; how: 'link' | 'note' | 'text' | 'inline' | 'download'; file?: string };
    linked_at: string | null;
    linked_by: string | null;
  }

  interface Fascicolo {
    documents: Doc[];
    writable: boolean;
    can_upload: boolean;
    can_pick: boolean;
    can_card: boolean;
  }

  interface Props {
    model?: string;
    recordId?: string | number | null;
    trigger?: Record<string, unknown>;
    /** The page's: told `changed` when the fascicolo changed. */
    onEvent?: (name: string, data: unknown) => void;
  }

  let { model, recordId, trigger, onEvent }: Props = $props();

  const stack = getContext<StackInstance>('kb:stack') ?? globalStack;
  // On the stack (dms_record_open) the page hands the table and the record in
  // the trigger, with the record's name as the heading
  const table = $derived(model ?? (trigger?.model as string | undefined));
  const heading = $derived(trigger?.heading as string | undefined);
  const id = $derived(recordId ?? (trigger?.id as string | number | null | undefined));
  const ready = $derived(!!table && id !== null && id !== undefined && id !== '');

  let data = $state<Fascicolo | null>(null);
  let error = $state<string | null>(null);

  async function load() {
    if (!ready) return;
    const res = await api.endpoint('dms_record', { model: table, id });
    if (res.status === 'success') {
      data = res.data as Fascicolo;
      error = null;
    } else {
      error = errorText(res, _('Error'));
    }
  }

  $effect(() => {
    void table; void id; void trigger;
    data = null;
    void load();
  });

  function changed() {
    void load();
    onEvent?.('changed', {});
  }

  async function command(op: string, title: string) {
    const res = await api.endpoint(op, { model: table, id });
    await applyResult(res, { title, stack, reload: changed });
    await load();
  }

  async function unlink(doc: Doc) {
    if (!(await msgbox.confirm(_('Take this document out of the record? It stays where it is.'),
                               doc.title))) return;
    const res = await api.endpoint('dms_record_unlink', { model: table, id, uuid: doc.uuid });
    if (res.status !== 'success') await applyResult(res, { title: doc.title, stack });
    changed();
  }

  function href(doc: Doc): string | null {
    if (doc.open.how === 'link') return /^(https?:|mailto:)/i.test(doc.open.url) ? doc.open.url : null;
    if (doc.open.how === 'note') return null;
    // A text file: its page is for whoever uses the documents, the file for all
    if (doc.open.how === 'text') return mediaUrl(doc.open.file);
    return mediaUrl(doc.open.url);
  }

  const openNote = (doc: Doc) => stack.push(PanelPage, { panelId: 'dms_note', uuid: doc.open.url });
  const openText = (doc: Doc) =>
    stack.push(PanelPage, { panelId: 'dms_text', uuid: doc.open.url }, () => changed());

  // The card, as beside the list of the documents: read again on the way
  // back, since a title, a type or a container may have changed there
  const openCard = (doc: Doc) =>
    stack.push(PanelPage, { panelId: 'dms_document', id: doc.id }, () => changed());
</script>

<div class="record">
  {#if heading}<h2 class="heading">{heading}</h2>{/if}
  {#if !ready}
    <p class="note">{recordId === undefined ? _('Pick a row to see its documents')
                                            : _('Save the record to file its documents')}</p>
  {:else if error}
    <p class="note error">{error}</p>
  {:else if !data}
    <p class="note">{_('Loading...')}</p>
  {:else}
    {#if data.can_upload || data.can_pick}
      <div class="bar">
        {#if data.can_upload}
          <button onclick={() => command('dms_record_new', _('Upload'))}>
            <Upload size={14} /> {_('Upload')}
          </button>
        {/if}
        {#if data.can_pick}
          <button onclick={() => command('dms_record_pick', _('Link a document'))}>
            <Link2 size={14} /> {_('Link a document')}
          </button>
        {/if}
      </div>
    {/if}
    {#if data.documents.length === 0}
      <p class="note">{_('No documents yet')}</p>
    {:else}
      <ul>
        {#each data.documents as doc (doc.uuid)}
          {@const link = href(doc)}
          <li>
            <span class="icon">
              {#if doc.kind === 'note'}<NotebookPen size={15} />
              {:else if doc.kind === 'link'}<Link2 size={15} />
              {:else if doc.open.how === 'inline'}<FileText size={15} />
              {:else}<Paperclip size={15} />{/if}
            </span>
            <span class="main">
              {#if data.can_card}
                <button class="title" onclick={() => openCard(doc)}>{doc.title}</button>
              {:else if doc.open.how === 'note'}
                <button class="title" onclick={() => openNote(doc)}>{doc.title}</button>
              {:else if link}
                <a class="title" href={link} target="_blank" rel="noopener noreferrer"
                   download={doc.open.how === 'download' ? '' : undefined}>{doc.title}</a>
              {:else}
                <span class="title">{doc.title}</span>
              {/if}
              <span class="meta">
                {#if doc.format}<span class="format">{doc.format}</span>{/if}
                {#if doc.role}<span class="role">{doc.role}</span>{/if}
                <span>{doc.container}</span>
                {#if doc.linked_at}<span>{doc.linked_at}</span>{/if}
                {#if doc.linked_by}<span>{doc.linked_by}</span>{/if}
              </span>
            </span>
            {#if data.can_card}
              {#if doc.open.how === 'text'}
                <button class="act" title={_('Edit the text')} aria-label={_('Edit the text')}
                        onclick={() => openText(doc)}><FilePen size={14} /></button>
                {#if link}
                  <a class="act" href={link} download="" title={_('Download')}
                     aria-label={_('Download')}><Download size={14} /></a>
                {/if}
              {:else if doc.open.how === 'note'}
                <button class="act" title={_('Open')} aria-label={_('Open')}
                        onclick={() => openNote(doc)}><ExternalLink size={14} /></button>
              {:else if link}
                <a class="act" href={link} target="_blank" rel="noopener noreferrer"
                   title={_('Open')} aria-label={_('Open')}
                   download={doc.open.how === 'download' ? '' : undefined}><ExternalLink size={14} /></a>
              {/if}
            {/if}
            {#if data.writable}
              <button class="unlink" title={_('Unlink')} aria-label={_('Unlink')}
                      onclick={() => unlink(doc)}><Link2Off size={14} /></button>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  {/if}
</div>

<style>
  .record {
    height: 100%;
    overflow-y: auto;
    padding: 0.5rem 0.75rem;
  }
  .note {
    color: var(--kb-text-subtle);
    font-size: 0.875rem;
  }
  .heading {
    margin: 0 0 0.75rem;
    font-size: 1rem;
    font-weight: 600;
    color: var(--kb-text);
  }
  .error { color: var(--kb-danger); }
  .bar {
    display: flex;
    gap: 0.5rem;
    margin-bottom: 0.5rem;
  }
  .bar button {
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
  .bar button:hover { background: var(--kb-surface-hover); }
  ul { list-style: none; margin: 0; padding: 0; }
  li {
    display: flex;
    align-items: flex-start;
    gap: 0.5rem;
    padding: 0.4rem 0.25rem;
    border-bottom: 1px solid var(--kb-border);
  }
  .icon { color: var(--kb-text-subtle); padding-top: 0.1rem; }
  .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  .title {
    color: var(--kb-accent);
    font-size: 0.9rem;
    text-decoration: none;
    text-align: left;
    background: none;
    border: none;
    padding: 0;
    font: inherit;
    cursor: pointer;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  span.title { color: var(--kb-text); cursor: default; }
  a.title:hover, button.title:hover { text-decoration: underline; }
  .meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.2rem 0.75rem;
    color: var(--kb-text-subtle);
    font-size: 0.8rem;
  }
  .format {
    text-transform: uppercase;
    letter-spacing: 0.03em;
    font-weight: 600;
  }
  .role {
    display: inline-block;
    padding: 0 0.4rem;
    border-radius: 3px;
    background: var(--kb-accent-subtle);
    color: var(--kb-accent);
  }
  .act {
    border: none;
    background: none;
    color: var(--kb-text-subtle);
    cursor: pointer;
    padding: 0.15rem;
  }
  .act:hover { color: var(--kb-accent); }
  .unlink {
    border: none;
    background: none;
    color: var(--kb-text-subtle);
    cursor: pointer;
    padding: 0.15rem;
  }
  .unlink:hover { color: var(--kb-danger); }
</style>
