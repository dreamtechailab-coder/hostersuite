<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { TriangleAlert } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import ModalDialog from '@/components/common/ModalDialog.vue'
import { useMutation } from '@/composables/useMutation'
import { removalService, type RemovalPlan, type RemovalScope } from '@/services/tenant.service'

/**
 * Undo a tenant / check-in entered by mistake: shows everything that will be cancelled
 * and deleted (and anything that must be fixed first), then removes it all at once.
 */
const props = defineProps<{ doctype: RemovalScope; name: string | null }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [] }>()

const plan = ref<RemovalPlan | null>(null)
const loadError = ref<string | null>(null)
const understood = ref(false)
const loader = useMutation(removalService.plan, { silent: true })
const remover = useMutation(removalService.remove)

watch(open, async (o) => {
  if (!o || !props.name) return
  plan.value = null
  loadError.value = null
  understood.value = false
  plan.value = (await loader.run(props.doctype, props.name)) || null
  if (!plan.value) loadError.value = loader.error.value
})

const isTenant = computed(() => props.doctype === 'PG Tenant')
const title = computed(() => (isTenant.value ? 'Delete tenant and all their records' : 'Undo this check-in'))
const n = (list: string[], one: string, many = `${one}s`) => `${list.length} ${list.length === 1 ? one : many}`
const steps = computed(() => {
  const p = plan.value
  if (!p) return []
  const out: { text: string; names: string[] }[] = []
  if (p.to_cancel.payments.length) out.push({ text: `Cancel ${n(p.to_cancel.payments, 'payment')}`, names: p.to_cancel.payments })
  if (p.to_cancel.invoices.length) out.push({ text: `Cancel ${n(p.to_cancel.invoices, 'invoice')}`, names: p.to_cancel.invoices })
  if (p.payments.length) out.push({ text: `Delete ${n(p.payments, 'payment')}`, names: p.payments })
  if (p.invoices.length) out.push({ text: `Delete ${n(p.invoices, 'invoice')}`, names: p.invoices })
  if (p.occupancies.length) out.push({ text: `Delete ${n(p.occupancies, 'stay', 'stays')} and free the bed`, names: p.occupancies })
  if (p.bookings.length) out.push({ text: `Delete ${n(p.bookings, 'booking')}`, names: p.bookings })
  if (p.reset_bookings.length) out.push({ text: `Move ${n(p.reset_bookings, 'booking')} back to Pending (no bed)`, names: p.reset_bookings })
  if (isTenant.value) out.push({ text: `Delete tenant ${p.tenant_name || p.name}`, names: [] })
  return out
})
const canRun = computed(() => !!plan.value && plan.value.allowed && !plan.value.blockers.length && understood.value)

async function run() {
  if (!props.name || !(await remover.run(props.doctype, props.name))) return
  open.value = false
  emit('done')
}
</script>

<template>
  <ModalDialog v-model:open="open" :title="title" :description="isTenant ? 'For a tenant added by mistake. Everything recorded for them is removed.' : 'For a check-in made by mistake (wrong tenant, room or bed). The stay is removed as if it never happened.'">
    <p v-if="loader.pending.value" class="text-sm text-muted-foreground">Checking linked records…</p>
    <p v-else-if="loadError" class="text-sm text-destructive">{{ loadError }}</p>
    <div v-else-if="plan" class="space-y-4 text-sm">
      <div v-if="plan.blockers.length" class="rounded-xl border border-destructive/30 bg-destructive/5 p-3">
        <p class="mb-1 flex items-center gap-2 font-medium text-destructive"><TriangleAlert class="size-4" />Fix these first</p>
        <ul class="list-disc space-y-1 pl-5">
          <li v-for="b in plan.blockers" :key="b">{{ b }}</li>
        </ul>
      </div>
      <p v-else-if="!plan.allowed" class="rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-destructive">
        You are not allowed to cancel or delete some of these records. Ask a PG Admin to do this.
      </p>
      <div>
        <p class="mb-2 font-medium">This will:</p>
        <ol class="space-y-1.5">
          <li v-for="(s, i) in steps" :key="i" class="flex gap-2">
            <span class="tabular text-muted-foreground">{{ i + 1 }}.</span>
            <span>{{ s.text }}<span v-if="s.names.length" class="block truncate text-xs text-muted-foreground">{{ s.names.join(', ') }}</span></span>
          </li>
        </ol>
      </div>
      <p v-if="plan.payments.length" class="rounded-lg bg-warning-soft p-3 text-warning">
        Payment records are removed from the books. Refund any money actually received separately.
      </p>
      <label v-if="!plan.blockers.length && plan.allowed" class="flex items-start gap-2">
        <input v-model="understood" type="checkbox" class="mt-0.5 size-4 accent-destructive" />
        <span>I understand this cannot be undone.</span>
      </label>
    </div>
    <template #footer>
      <Button variant="outline" @click="open = false">Keep</Button>
      <Button variant="destructive" :disabled="!canRun" :loading="remover.pending.value" @click="run">{{ isTenant ? 'Delete everything' : 'Undo check-in' }}</Button>
    </template>
  </ModalDialog>
</template>
