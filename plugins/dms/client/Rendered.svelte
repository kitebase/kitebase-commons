<script lang="ts">
  /**
   * The text of a note as the server renders it (dms_note), in its page and in
   * the preview of the card. Raw HTML is off there: the markup is markdown-it's own.
   */
  import { mediaUrl } from '$kitebase/api/media';

  let { html }: { html: string } = $props();

  // The pictures of the archive come as `media/...`, to be put under the API
  const shown = $derived(html.replaceAll('src="media/', `src="${mediaUrl('media/')}`));
</script>

<div class="text">{@html shown}</div>

<style>
  .text { line-height: 1.55; }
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
  .text :global(img) { max-width: 100%; max-height: 32rem; }
  .text :global(blockquote) { border-left: 3px solid var(--kb-border); padding-left: 0.8rem; color: var(--kb-text-muted); }
  .text :global(th), .text :global(td) { border: 1px solid var(--kb-border); padding: 0.25rem 0.5rem; }
</style>
