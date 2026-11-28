<script module lang="ts">
  import { registerTranslations } from '$kitebase/i18n';

  registerTranslations('it', {
    'Choose a type to see its fields': 'Scegli un tipo per vederne i campi',
    'This type has no fields': 'Questo tipo non ha campi',
    'The type is no longer in the catalog': 'Il tipo non è più nel catalogo',
    'Yes': 'Sì',
  });
</script>

<script lang="ts">
  /**
   * The fields of a document, as its type declares them. Registry ID:
   * dms.fields, the widget of the card's `fields`. The type is read from the
   * record (`record.type`), the catalog from dms_types: choosing another type
   * shows its fields, and a value whose code both types have stays.
   *
   * The value is the envelope's `fields`, flat by code. Only the declared
   * ones are shown; the others travel along untouched, so a field taken away
   * from the type keeps its values in the envelope. The server reads each
   * value by its kind and says which ones do not fit.
   */
  import { onMount } from 'svelte';
  import { _ } from '$kitebase/i18n';
  import { api } from '$kitebase/api/client';

  interface Field {
    code: string;
    label: string;
    kind: string;
    choices?: string[];
  }
  type Catalog = Record<string, { label: string; fields: Field[] }>;

  interface Props {
    value?: unknown;
    onchange?: (v: Record<string, unknown>) => void;
    readonly?: boolean;
    record?: Record<string, unknown>;
  }

  let { value, onchange, readonly = false, record }: Props = $props();

  let catalog = $state<Catalog | null>(null);
  onMount(async () => {
    const res = await api.endpoint('dms_types', {});
    catalog = res.status === 'success' ? (res.data as Catalog) : {};
  });

  const values = $derived((value && typeof value === 'object' ? value : {}) as Record<string, unknown>);
  const type = $derived((record?.type as string | null | undefined) ?? null);
  const fields = $derived<Field[] | null>(type && catalog ? (catalog[type]?.fields ?? null) : null);

  function set(code: string, v: unknown) {
    const next = { ...values };
    if (v === '' || v === null || v === undefined) delete next[code];
    else next[code] = v;
    onchange?.(next);
  }

  const text = (v: unknown) => (v === null || v === undefined ? '' : String(v));
</script>

<div class="dms-fields">
  {#if !type}
    <p class="note">{_('Choose a type to see its fields')}</p>
  {:else if catalog && !catalog[type]}
    <p class="note">{_('The type is no longer in the catalog')}</p>
  {:else if fields && fields.length === 0}
    <p class="note">{_('This type has no fields')}</p>
  {:else if fields}
    {#each fields as field (field.code)}
      <label class="field">
        <span class="label">{field.label}</span>
        {#if field.kind === 'Text'}
          <textarea class="input" rows="3" disabled={readonly} value={text(values[field.code])}
                    onchange={(e) => set(field.code, e.currentTarget.value)}></textarea>
        {:else if field.kind === 'Date'}
          <input class="input" type="date" disabled={readonly} value={text(values[field.code]).slice(0, 10)}
                 onchange={(e) => set(field.code, e.currentTarget.value)} />
        {:else if field.kind === 'Integer' || field.kind === 'Decimal'}
          <input class="input number" type="text" inputmode="decimal" disabled={readonly}
                 value={text(values[field.code])}
                 onchange={(e) => set(field.code, e.currentTarget.value)} />
        {:else if field.kind === 'Boolean'}
          <span class="check">
            <input type="checkbox" disabled={readonly} checked={values[field.code] === true}
                   onchange={(e) => set(field.code, e.currentTarget.checked)} />
            {_('Yes')}
          </span>
        {:else if field.kind === 'Choice'}
          <select class="input" disabled={readonly} value={text(values[field.code])}
                  onchange={(e) => set(field.code, e.currentTarget.value)}>
            <option value=""></option>
            {#each field.choices ?? [] as choice (choice)}
              <option value={choice}>{choice}</option>
            {/each}
            {#if values[field.code] !== undefined && !(field.choices ?? []).includes(text(values[field.code]))}
              <option value={text(values[field.code])}>{text(values[field.code])}</option>
            {/if}
          </select>
        {:else}
          <input class="input" type="text" disabled={readonly} value={text(values[field.code])}
                 onchange={(e) => set(field.code, e.currentTarget.value)} />
        {/if}
      </label>
    {/each}
  {/if}
</div>

<style>
  .dms-fields {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    padding: 0.5rem 0.6rem;
    border: 1px solid var(--kb-border);
    border-radius: 4px;
    background: var(--kb-surface);
  }
  .field { display: flex; flex-direction: column; gap: 0.2rem; }
  .label { font-size: 0.8rem; color: var(--kb-text-muted); }
  .number { text-align: right; font-variant-numeric: tabular-nums; }
  .check { display: inline-flex; align-items: center; gap: 0.4rem; font-size: 0.875rem; color: var(--kb-text); }
  .note { margin: 0; color: var(--kb-text-subtle); font-size: 0.85rem; }
</style>
