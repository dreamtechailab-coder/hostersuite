<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { CheckCircle2, ChevronDown, Download, FileSpreadsheet, TriangleAlert, UploadCloud } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import ModalDialog from '@/components/common/ModalDialog.vue'
import FormField from '@/components/common/FormField.vue'
import SearchSelect from '@/components/common/SearchSelect.vue'
import { useMutation } from '@/composables/useMutation'
import { usePropertyStore } from '@/stores/property'
import { tenantImportService, type ImportColumn, type ImportResult } from '@/services/tenant.service'

/**
 * Bulk import of tenants from CSV / Excel. Every upload is first run as a preview on
 * the server (nothing saved) so the user sees exactly which rows will go in and why
 * the others will not; then the same file is imported.
 */
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [] }>()
const propertyStore = usePropertyStore()

const MAX_MB = 5
const property = ref('')
const file = ref<{ name: string; content: string } | null>(null)
const preview = ref<ImportResult | null>(null)
const result = ref<ImportResult | null>(null)
const columns = ref<ImportColumn[]>([])
const onlyProblems = ref(false)
const showGuide = ref(false)
const input = ref<HTMLInputElement>()

watch(open, (o) => {
  if (!o) return
  property.value = propertyStore.filter || ''
  file.value = preview.value = result.value = null
  onlyProblems.value = false
  if (!columns.value.length) tenantImportService.template().then((t) => (columns.value = t.columns)).catch(() => {})
})

const previewer = useMutation(tenantImportService.preview, { silent: true })
const importer = useMutation(tenantImportService.run)

async function check() {
  if (!file.value) return
  preview.value = null
  const res = await previewer.run({ content: file.value.content, filename: file.value.name, property: property.value || undefined })
  if (res) {
    preview.value = res
    onlyProblems.value = res.failed > 0 && res.valid > 0
  } else toast.error(previewer.error.value || 'Could not read the file')
}
// The property is the default for rows without one, so a change can change the outcome.
watch(property, () => file.value && check())

function pick(files: FileList | null | undefined) {
  const f = files?.[0]
  if (input.value) input.value.value = ''
  if (!f) return
  if (!/\.(csv|xlsx)$/i.test(f.name)) return toast.error('Choose a .csv or .xlsx file')
  if (f.size > MAX_MB * 1024 * 1024) return toast.error(`File is larger than ${MAX_MB} MB`)
  const reader = new FileReader()
  reader.onload = () => {
    file.value = { name: f.name, content: String(reader.result) }
    check()
  }
  reader.onerror = () => toast.error('Could not read the file')
  reader.readAsDataURL(f)
}

async function runImport() {
  if (!file.value) return
  const res = await importer.run({ content: file.value.content, filename: file.value.name, property: property.value || undefined })
  if (!res) return
  result.value = res.data
  emit('done')
}

function downloadTemplate() {
  const cell = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v)
  const header = columns.value.map((c) => cell(c.label + (c.required ? ' *' : ''))).join(',')
  const blob = new Blob(['﻿' + header + '\r\n'], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'tenant-import-template.csv'
  a.click()
  URL.revokeObjectURL(a.href)
}

const shown = computed(() => {
  const r = result.value || preview.value
  if (!r) return []
  return onlyProblems.value ? r.rows.filter((x) => !x.ok) : r.rows
})
const stay = (r: { room?: string; bed?: string; check_in_date?: string }) =>
  r.room ? `Room ${r.room}${r.bed ? ` · Bed ${r.bed}` : ''}` : 'Not checked in'
</script>

<template>
  <ModalDialog v-model:open="open" size="xl" title="Import tenants" description="Add many tenants at once from a CSV or Excel sheet, and optionally check them into their rooms.">
    <!-- finished -->
    <div v-if="result" class="space-y-4">
      <div class="flex items-start gap-3 rounded-xl border border-success/30 bg-success-soft p-4 text-sm">
        <CheckCircle2 class="mt-0.5 size-5 shrink-0 text-success" />
        <div>
          <p class="font-medium">{{ result.imported }} tenant{{ result.imported === 1 ? '' : 's' }} imported<span v-if="result.checked_in">, {{ result.checked_in }} checked in</span>.</p>
          <p v-if="result.failed" class="text-muted-foreground">{{ result.failed }} row{{ result.failed === 1 ? ' was' : 's were' }} skipped. Fix {{ result.failed === 1 ? 'it' : 'them' }} in the sheet and import just those rows again.</p>
        </div>
      </div>
    </div>

    <div v-else class="space-y-4">
      <ol class="grid gap-3 text-sm sm:grid-cols-3">
        <li class="rounded-lg border p-3"><span class="font-medium">1. Get the template</span><p class="text-muted-foreground">Only Full Name and Mobile are required.</p></li>
        <li class="rounded-lg border p-3"><span class="font-medium">2. Fill one row per tenant</span><p class="text-muted-foreground">Add Room (and Bed) to check them in.</p></li>
        <li class="rounded-lg border p-3"><span class="font-medium">3. Upload & check</span><p class="text-muted-foreground">Nothing is saved until you press Import.</p></li>
      </ol>

      <div class="flex flex-wrap items-end gap-3">
        <FormField v-slot="{ id }" label="Property" hint="Used for rows that leave Property blank" class="min-w-56 flex-1">
          <SearchSelect :id="id" v-model="property" doctype="PG Property" />
        </FormField>
        <Button variant="outline" :disabled="!columns.length" @click="downloadTemplate"><Download />Template</Button>
        <Button :loading="previewer.pending.value" @click="input?.click()"><UploadCloud />{{ file ? 'Choose another file' : 'Choose file' }}</Button>
        <input ref="input" type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" class="hidden" @change="pick(($event.target as HTMLInputElement).files)" />
      </div>

      <div>
        <button type="button" class="inline-flex items-center gap-1 text-sm font-medium text-primary" @click="showGuide = !showGuide">
          <ChevronDown :class="['size-4 transition-transform', showGuide && 'rotate-180']" />Column guide
        </button>
        <dl v-if="showGuide" class="mt-2 grid gap-x-6 gap-y-1.5 rounded-lg border p-3 text-sm sm:grid-cols-2">
          <div v-for="c in columns" :key="c.key">
            <dt class="font-medium">{{ c.label }}<span v-if="c.required" class="text-destructive"> *</span></dt>
            <dd class="text-xs text-muted-foreground">{{ c.help || 'Optional' }}<template v-if="c.example"> · e.g. {{ c.example }}</template></dd>
          </div>
        </dl>
      </div>

      <div v-if="file" class="flex flex-wrap items-center gap-3 rounded-xl border p-3 text-sm">
        <FileSpreadsheet class="size-5 text-muted-foreground" />
        <span class="min-w-0 flex-1 truncate font-medium">{{ file.name }}</span>
        <span v-if="previewer.pending.value" class="text-muted-foreground">Checking rows…</span>
        <template v-else-if="preview">
          <span class="text-success">{{ preview.valid }} ready</span>
          <span v-if="preview.checked_in" class="text-muted-foreground">({{ preview.checked_in }} with check-in)</span>
          <span v-if="preview.failed" class="inline-flex items-center gap-1 text-destructive"><TriangleAlert class="size-4" />{{ preview.failed }} with problems</span>
        </template>
      </div>
    </div>

    <div v-if="(result || preview) && (result || preview)!.rows.length" class="mt-4">
      <label class="mb-2 inline-flex items-center gap-2 text-sm">
        <input v-model="onlyProblems" type="checkbox" class="size-4 accent-primary" />Show only rows with problems
      </label>
      <div class="max-h-80 overflow-auto rounded-lg border">
        <table class="w-full text-sm">
          <thead class="sticky top-0 bg-muted text-left text-xs text-muted-foreground">
            <tr><th class="px-3 py-2 font-medium">Row</th><th class="px-3 py-2 font-medium">Tenant</th><th class="px-3 py-2 font-medium">Mobile</th><th class="px-3 py-2 font-medium">Result</th></tr>
          </thead>
          <tbody class="divide-y">
            <tr v-for="r in shown" :key="r.row" :class="!r.ok && 'bg-destructive/5'">
              <td class="tabular px-3 py-2 text-muted-foreground">{{ r.row }}</td>
              <td class="px-3 py-2 font-medium">
                <RouterLink v-if="result && r.tenant" :to="`/tenants/${r.tenant}`" class="hover:text-primary hover:underline" @click="open = false">{{ r.full_name }}</RouterLink>
                <template v-else>{{ r.full_name || '—' }}</template>
              </td>
              <td class="tabular px-3 py-2">{{ r.mobile || '—' }}</td>
              <td class="px-3 py-2">
                <span v-if="r.ok" class="text-muted-foreground">{{ stay(r) }}</span>
                <span v-else class="text-destructive">{{ r.error }}</span>
              </td>
            </tr>
            <tr v-if="!shown.length"><td colspan="4" class="px-3 py-6 text-center text-muted-foreground">No rows with problems</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <template #footer>
      <template v-if="result"><Button @click="open = false">Done</Button></template>
      <template v-else>
        <Button variant="outline" @click="open = false">Cancel</Button>
        <Button :disabled="!preview?.valid || previewer.pending.value" :loading="importer.pending.value" @click="runImport">
          Import {{ preview?.valid || '' }} tenant{{ preview?.valid === 1 ? '' : 's' }}<template v-if="preview?.failed"> · skip {{ preview.failed }}</template>
        </Button>
      </template>
    </template>
  </ModalDialog>
</template>
