<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Every container': 'Tutti i contenitori',
    'Container': 'Contenitore',
    'Every document': 'Tutti i documenti',
    'Tags': 'Tag',
    'Views': 'Viste',
    'Read the tree again': "Rileggi l'albero",
    'No tags yet': 'Ancora nessun tag',
    'No views declared': 'Nessuna vista dichiarata',
    '(empty)': '(vuoto)',
    'Proposed: no document carries it yet': 'Proposto: ancora nessun documento lo porta',
    'The tree could not be read': "Non è stato possibile leggere l'albero",
  });
</script>

<script lang="ts">
  /**
   * The explorer's tree. Registry ID: dms.tree.
   *
   * Two sections, the tags and the views, read one level at a time from
   * `dms_tree`, with the documents each node counts for the caller. A node
   * clicked tells the page `filter` with the node's filter, in the
   * querybuilder's syntax: the list beside it takes it as `$trigger.filter`.
   * The container chosen above narrows the counts and the filters; Every
   * document sends no filter, and so does the tree when it opens.
   */
  import { onMount } from 'svelte';
  import { SvelteMap, SvelteSet } from 'svelte/reactivity';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';
  import { errorText } from '$kitebase/api/envelope';
  import { ChevronRight, ChevronDown, RefreshCw, Tag, Layers } from '@lucide/svelte';

  interface Props {
    onEvent?: (name: string, data: unknown) => void;
  }

  let { onEvent }: Props = $props();

  type Filter = Record<string, unknown> | null;
  interface Node {
    key: string;              // unique in the tree: section and path
    id: unknown;
    label: string;
    leaf: boolean;
    count: number;
    proposed?: boolean;
    filter: Filter;
    // What asks for the children
    request: Record<string, unknown>;
  }

  let containers = $state<Array<{ value: string; label: string }>>([]);
  let container = $state('');
  let selected = $state('all');
  let error = $state<string | null>(null);

  // The roots of the two sections, and the children of each node opened
  let tagRoots = $state<Node[]>([]);
  let viewRoots = $state<Node[]>([]);
  const children = new SvelteMap<string, Node[]>();
  const open = new SvelteSet<string>();
  const loading = new SvelteSet<string>();

  function nodesOf(rows: Array<Record<string, unknown>>, section: 'tags' | 'views',
                   parent: Record<string, unknown>): Node[] {
    return rows.map((r) => {
      let request: Record<string, unknown>;
      if (section === 'tags') request = { source: 'tags', node: r.id };
      else if (parent.view === undefined) request = { source: 'views', view: r.id, path: [] };
      else request = { source: 'views', view: parent.view, path: r.path };
      const where = section === 'tags' ? String(r.id) : JSON.stringify(request);
      return {
        key: `${section}:${where}`,
        id: r.id,
        label: r.label === '' ? _('(empty)') : String(r.label ?? r.id),
        leaf: !!r.leaf,
        count: Number(r.count ?? 0),
        proposed: !!r.proposed,
        filter: (r.filter as Filter) ?? null,
        request,
      };
    });
  }

  async function level(request: Record<string, unknown>): Promise<Array<Record<string, unknown>> | null> {
    const res = await api.endpoint('dms_tree', { ...request, container: container || null });
    if (res.status !== 'success') {
      error = errorText(res, _('The tree could not be read'));
      return null;
    }
    return res.data as Array<Record<string, unknown>>;
  }

  async function loadRoots() {
    error = null;
    children.clear();
    open.clear();
    const [tags, views] = await Promise.all([level({ source: 'tags' }), level({ source: 'views' })]);
    tagRoots = tags ? nodesOf(tags, 'tags', {}) : [];
    viewRoots = views ? nodesOf(views, 'views', {}) : [];
  }

  async function toggle(node: Node) {
    if (node.leaf) return;
    if (open.has(node.key)) {
      open.delete(node.key);
      return;
    }
    if (!children.has(node.key)) {
      loading.add(node.key);
      const rows = await level(node.request);
      loading.delete(node.key);
      if (!rows) return;
      const section = node.key.startsWith('tags:') ? 'tags' : 'views';
      children.set(node.key, nodesOf(rows, section, node.request));
    }
    open.add(node.key);
  }

  function scoped(): Filter {
    return container ? { conditions: [{ container_id: container }] } : null;
  }

  function choose(key: string, filter: Filter) {
    selected = key;
    onEvent?.('filter', { filter });
  }

  async function changeContainer() {
    await loadRoots();
    choose('all', scoped());
  }

  async function reload() {
    const wasOpen = [...open];
    await loadRoots();
    // The nodes opened before, opened again where they still are
    for (const key of wasOpen) {
      const node = find(key);
      if (node) await toggle(node);
    }
  }

  function find(key: string, nodes: Node[] = [...tagRoots, ...viewRoots]): Node | undefined {
    for (const n of nodes) {
      if (n.key === key) return n;
      const found = find(key, children.get(n.key) ?? []);
      if (found) return found;
    }
    return undefined;
  }

  onMount(async () => {
    const res = await api.endpoint('dms_containers', {});
    if (res.status === 'success') containers = res.data as typeof containers;
    onEvent?.('filter', { filter: null });
    await loadRoots();
  });
</script>

{#snippet branch(nodes: Node[], depth: number)}
  <ul role={depth === 0 ? undefined : 'group'}>
    {#each nodes as node (node.key)}
      <li role="treeitem" aria-selected={selected === node.key}
          aria-expanded={node.leaf ? undefined : open.has(node.key)}>
        <div class="row" class:selected={selected === node.key} style:padding-left="{depth * 0.9 + 0.25}rem">
          {#if node.leaf}
            <span class="twisty"></span>
          {:else}
            <button class="twisty" tabindex="-1" aria-label={node.label} onclick={() => toggle(node)}>
              {#if open.has(node.key)}<ChevronDown size={14} />{:else}<ChevronRight size={14} />{/if}
            </button>
          {/if}
          <button class="label" class:proposed={node.count === 0}
                  title={node.proposed && node.count === 0 ? _('Proposed: no document carries it yet') : undefined}
                  onclick={() => choose(node.key, node.filter)}
                  ondblclick={() => toggle(node)}
                  onkeydown={(e) => {
                    if (e.key === 'ArrowRight' && !open.has(node.key)) { e.preventDefault(); toggle(node); }
                    if (e.key === 'ArrowLeft' && open.has(node.key)) { e.preventDefault(); toggle(node); }
                  }}>
            <span class="text">{node.label}</span>
            <span class="count">{node.count}</span>
          </button>
        </div>
        {#if open.has(node.key)}
          {@render branch(children.get(node.key) ?? [], depth + 1)}
        {/if}
      </li>
    {/each}
  </ul>
{/snippet}

<div class="dms-tree">
  <div class="head">
    <select bind:value={container} onchange={changeContainer} aria-label={_('Container')}>
      <option value="">{_('Every container')}</option>
      {#each containers as c (c.value)}
        <option value={c.value}>{c.label}</option>
      {/each}
    </select>
    <button class="icon" title={_('Read the tree again')} aria-label={_('Read the tree again')} onclick={reload}>
      <RefreshCw size={14} />
    </button>
  </div>

  <div class="body" role="tree">
    <div class="row top" class:selected={selected === 'all'}>
      <button class="label" onclick={() => choose('all', scoped())}>
        <span class="text">{_('Every document')}</span>
      </button>
    </div>

    {#if error}<p class="error">{error}</p>{/if}

    <h3><Tag size={13} /> {_('Tags')}</h3>
    {#if tagRoots.length}
      {@render branch(tagRoots, 0)}
    {:else}
      <p class="note">{_('No tags yet')}</p>
    {/if}

    <h3><Layers size={13} /> {_('Views')}</h3>
    {#if viewRoots.length}
      {@render branch(viewRoots, 0)}
    {:else}
      <p class="note">{_('No views declared')}</p>
    {/if}
  </div>
</div>

<style>
  .dms-tree {
    height: 100%;
    display: flex;
    flex-direction: column;
    background: var(--kb-surface);
    color: var(--kb-text);
    font-size: 0.875rem;
  }
  .head {
    display: flex;
    gap: 0.25rem;
    padding: 0.5rem;
    border-bottom: 1px solid var(--kb-border);
  }
  .head select {
    flex: 1;
    min-width: 0;
    padding: 0.25rem 0.4rem;
    border: 1px solid var(--kb-border-input);
    border-radius: 4px;
    background: var(--kb-bg);
    color: var(--kb-text);
  }
  .icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.9rem;
    border: 1px solid var(--kb-border-input);
    border-radius: 4px;
    background: var(--kb-bg);
    color: var(--kb-text-muted);
    cursor: pointer;
  }
  .icon:hover { background: var(--kb-surface-hover); }
  .body {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 0.25rem 0 0.75rem;
  }
  h3 {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0.75rem 0.6rem 0.2rem;
    font-size: 0.7rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--kb-text-subtle);
  }
  ul { list-style: none; margin: 0; padding: 0; }
  .row {
    display: flex;
    align-items: center;
    border-radius: 4px;
    margin: 0 0.25rem;
  }
  .row:hover { background: var(--kb-surface-hover); }
  .row.selected { background: var(--kb-accent-subtle); }
  .row.top { padding-left: 0.25rem; }
  .twisty {
    flex: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.1rem;
    height: 1.1rem;
    border: 0;
    background: none;
    color: var(--kb-text-subtle);
    cursor: pointer;
  }
  .label {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.2rem 0.4rem 0.2rem 0.15rem;
    border: 0;
    background: none;
    color: inherit;
    text-align: left;
    cursor: pointer;
  }
  .label:focus-visible { outline: 2px solid var(--kb-accent); outline-offset: -2px; border-radius: 4px; }
  .text { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .proposed .text { color: var(--kb-text-subtle); font-style: italic; }
  .count {
    flex: none;
    font-size: 0.75rem;
    color: var(--kb-text-subtle);
    font-variant-numeric: tabular-nums;
  }
  .note { margin: 0.2rem 0.75rem; color: var(--kb-text-subtle); font-size: 0.8rem; }
  .error { margin: 0.4rem 0.75rem; color: var(--kb-danger); font-size: 0.8rem; }
</style>
