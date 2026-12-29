<script setup lang="ts" generic="T extends Record<string, any>">
import { computed, watch } from 'vue'
import { ArrowDown, ArrowUp, ChevronRight, X } from 'lucide-vue-next'
import { Checkbox } from '@/components/ui/checkbox'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { formatCurrency, formatNumber } from '@/utils/currency'
import { formatDate } from '@/utils/date'
import EmptyState from './EmptyState.vue'
import ErrorState from './ErrorState.vue'
import LoadingSkeleton from './LoadingSkeleton.vue'
import Pagination from './Pagination.vue'
import StatusBadge from './StatusBadge.vue'

export interface Column {
  key: string
  label: string
  align?: 'left' | 'right' | 'center'
  format?: 'currency' | 'date' | 'status' | 'number'
  sortable?: boolean
  class?: string
  /** hide from the mobile card body */
  mobileHidden?: boolean
}

const props = withDefaults(
  defineProps<{
    columns: Column[]
    rows: T[]
    loading?: boolean
    error?: Error | null
    rowKey?: string
    clickable?: boolean
    emptyTitle?: string
    emptyDescription?: string
    /** column used as the card title on mobile (default: first column) */
    titleKey?: string
    /** column shown as the card badge on mobile */
    badgeKey?: string
    pagination?: { page: number; pageCount: number; total: number; from: number; to: number }
    sort?: string
    /** show row checkboxes + select-all (use with v-model:selected) */
    selectable?: boolean
  }>(),
  { rowKey: 'name' },
)
const emit = defineEmits<{ 'row-click': [row: T]; 'update:page': [page: number]; 'update:sort': [sort: string]; retry: [] }>()
/** keys (rowKey) of the selected rows on the current page */
const selected = defineModel<string[]>('selected', { default: () => [] })

const keyOf = (row: T) => String(row[props.rowKey])
const selectedSet = computed(() => new Set(selected.value))
const isSelected = (row: T) => selectedSet.value.has(keyOf(row))
const allState = computed<boolean | 'indeterminate'>(() => {
  const n = props.rows.filter(isSelected).length
  return n === 0 ? false : n === props.rows.length ? true : 'indeterminate'
})
function toggleRow(row: T, on: boolean | 'indeterminate') {
  const k = keyOf(row)
  selected.value = on === true ? [...selected.value.filter((x) => x !== k), k] : selected.value.filter((x) => x !== k)
}
function toggleAll(on: boolean | 'indeterminate') {
  selected.value = on === true ? props.rows.map(keyOf) : []
}
function clearSelection() {
  selected.value = []
}
// drop selections that are no longer visible (page change, filter, reload, delete)
watch(
  () => props.rows,
  (rows) => {
    if (!selected.value.length) return
    const keys = new Set(rows.map(keyOf))
    const kept = selected.value.filter((k) => keys.has(k))
    if (kept.length !== selected.value.length) selected.value = kept
  },
)

function display(col: Column, row: T) {
  const v = row[col.key]
  if (v === null || v === undefined || v === '') return '—'
  if (col.format === 'currency') return formatCurrency(v)
  if (col.format === 'date') return formatDate(v)
  if (col.format === 'number') return formatNumber(v, 2)
  return v
}
function toggleSort(col: Column) {
  if (!col.sortable) return
  const [field, dir] = (props.sort || '').split(' ')
  emit('update:sort', field === col.key && dir === 'desc' ? `${col.key} asc` : `${col.key} desc`)
}
const sortDir = (col: Column) => {
  const [field, dir] = (props.sort || '').split(' ')
  return field === col.key ? dir : null
}
const titleCol = () => props.columns.find((c) => c.key === props.titleKey) || props.columns[0]
const badgeCol = () => props.columns.find((c) => c.key === props.badgeKey) || props.columns.find((c) => c.format === 'status')
const bodyCols = () => props.columns.filter((c) => c !== titleCol() && c !== badgeCol() && !c.mobileHidden)
const alignClass = (c: Column) => (c.align === 'right' ? 'text-right' : c.align === 'center' ? 'text-center' : '')
</script>

<template>
  <div class="overflow-hidden rounded-xl border bg-card shadow-xs">
    <slot name="toolbar" />
    <div v-if="selectable && selected.length" class="flex flex-wrap items-center gap-2 border-b bg-primary/5 px-4 py-2 text-sm" role="region" aria-label="Bulk actions">
      <span class="font-medium">{{ selected.length }} selected</span>
      <button v-if="allState !== true" type="button" class="text-primary hover:underline" @click="toggleAll(true)">Select all {{ rows.length }}</button>
      <button type="button" class="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground" @click="clearSelection"><X class="size-3.5" />Clear</button>
      <div class="ml-auto flex items-center gap-2"><slot name="bulk-actions" :selected="selected" :clear="clearSelection" /></div>
    </div>
    <ErrorState v-if="error && !loading" :error="error" @retry="emit('retry')" />
    <LoadingSkeleton v-else-if="loading && !rows.length" />
    <template v-else-if="!rows.length">
      <EmptyState :title="emptyTitle || 'No records found'" :description="emptyDescription"><slot name="empty" /></EmptyState>
    </template>
    <template v-else>
      <!-- Desktop / tablet -->
      <div :class="['hidden md:block', loading && 'opacity-60 transition-opacity']">
        <Table>
          <TableHeader>
            <TableRow class="hover:bg-transparent">
              <TableHead v-if="selectable" class="w-10 pr-0">
                <Checkbox :model-value="allState" aria-label="Select all rows" @update:model-value="toggleAll" />
              </TableHead>
              <TableHead v-for="col in columns" :key="col.key" :class="cn(alignClass(col), col.class)" :aria-sort="sortDir(col) ? (sortDir(col) === 'asc' ? 'ascending' : 'descending') : undefined">
                <button v-if="col.sortable" type="button" class="inline-flex items-center gap-1 uppercase hover:text-foreground" @click="toggleSort(col)">
                  {{ col.label }}
                  <ArrowUp v-if="sortDir(col) === 'asc'" class="size-3" />
                  <ArrowDown v-else-if="sortDir(col) === 'desc'" class="size-3" />
                </button>
                <template v-else>{{ col.label }}</template>
              </TableHead>
              <TableHead v-if="$slots['row-actions']" class="w-12"><span class="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow
              v-for="row in rows"
              :key="row[rowKey]"
              :class="cn(clickable && 'cursor-pointer', selectable && isSelected(row) && 'bg-primary/5')"
              :data-state="selectable && isSelected(row) ? 'selected' : undefined"
              :tabindex="clickable ? 0 : undefined"
              @click="clickable && emit('row-click', row)"
              @keydown.enter="clickable && emit('row-click', row)"
            >
              <TableCell v-if="selectable" class="w-10 pr-0" @click.stop @keydown.enter.stop>
                <Checkbox :model-value="isSelected(row)" :aria-label="`Select ${row[rowKey]}`" @update:model-value="(v) => toggleRow(row, v)" />
              </TableCell>
              <TableCell v-for="col in columns" :key="col.key" :class="cn(alignClass(col), (col.format === 'currency' || col.format === 'number') && 'tabular', col.class)">
                <slot :name="`cell-${col.key}`" :row="row" :value="row[col.key]">
                  <StatusBadge v-if="col.format === 'status'" :status="row[col.key]" />
                  <template v-else>{{ display(col, row) }}</template>
                </slot>
              </TableCell>
              <TableCell v-if="$slots['row-actions']" class="text-right" @click.stop>
                <slot name="row-actions" :row="row" />
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
      <!-- Mobile: card list -->
      <ul :class="['divide-y md:hidden', loading && 'opacity-60']">
        <li v-if="selectable" class="flex items-center gap-3 bg-muted/30 px-4 py-2 text-[13px] text-muted-foreground">
          <Checkbox :model-value="allState" aria-label="Select all rows" @update:model-value="toggleAll" />Select all
        </li>
        <li v-for="row in rows" :key="row[rowKey]" :class="['flex items-start', selectable && isSelected(row) && 'bg-primary/5']">
          <div v-if="selectable" class="py-3.5 pl-4">
            <Checkbox :model-value="isSelected(row)" :aria-label="`Select ${row[rowKey]}`" @update:model-value="(v) => toggleRow(row, v)" />
          </div>
          <div class="min-w-0 flex-1">
          <slot name="mobile-card" :row="row">
            <component
              :is="clickable ? 'button' : 'div'"
              type="button"
              class="flex w-full items-start gap-3 px-4 py-3.5 text-left active:bg-muted/60"
              @click="clickable && emit('row-click', row)"
            >
              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-2">
                  <p class="truncate font-medium">
                    <slot :name="`cell-${titleCol().key}`" :row="row" :value="row[titleCol().key]">{{ display(titleCol(), row) }}</slot>
                  </p>
                  <StatusBadge v-if="badgeCol()" :status="row[badgeCol()!.key]" />
                </div>
                <dl class="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 text-[13px]">
                  <template v-for="col in bodyCols()" :key="col.key">
                    <div class="flex min-w-0 flex-col">
                      <dt class="text-xs text-muted-foreground">{{ col.label }}</dt>
                      <dd :class="['truncate', (col.format === 'currency' || col.format === 'number') && 'tabular']">
                        <slot :name="`cell-${col.key}`" :row="row" :value="row[col.key]">{{ display(col, row) }}</slot>
                      </dd>
                    </div>
                  </template>
                </dl>
              </div>
              <ChevronRight v-if="clickable" class="mt-1 size-4 shrink-0 text-muted-foreground" />
            </component>
            <div v-if="$slots['row-actions']" class="flex justify-end gap-2 px-4 pb-3"><slot name="row-actions" :row="row" /></div>
          </slot>
          </div>
        </li>
      </ul>
      <Pagination v-if="pagination" v-bind="pagination" @update:page="emit('update:page', $event)" />
    </template>
  </div>
</template>
