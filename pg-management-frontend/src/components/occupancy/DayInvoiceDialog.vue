<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { watchDebounced } from '@vueuse/core'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import ModalDialog from '@/components/common/ModalDialog.vue'
import FormField from '@/components/common/FormField.vue'
import Money from '@/components/common/Money.vue'
import { rentService, type DayInvoicePreview } from '@/services/rent.service'
import { useMutation } from '@/composables/useMutation'
import { useDashboardStore } from '@/stores/dashboard'
import { formatDate, today } from '@/utils/date'
import type { Occupancy } from '@/types'

/** Raise an invoice for the unbilled days of a day-based stay, at a rate that can be changed per invoice. */
const props = defineProps<{ occupancy: Occupancy | null }>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [] }>()
const router = useRouter()
const dashboard = useDashboardStore()

const form = reactive({ upto: today(), rate: null as number | null })
const preview = ref<DayInvoicePreview | null>(null)
const previewError = ref('')
const loading = ref(false)

watch(open, (o) => {
  if (!o || !props.occupancy) return
  form.upto = props.occupancy.check_out_date || today()
  form.rate = props.occupancy.daily_rate || null
  load()
})

async function load() {
  if (!open.value || !props.occupancy) return
  if (!form.rate || form.rate <= 0) {
    preview.value = null
    previewError.value = 'Enter a daily rate'
    return
  }
  loading.value = true
  try {
    preview.value = await rentService.previewDayInvoice(props.occupancy.name, form.upto, form.rate)
    previewError.value = ''
  } catch (e) {
    preview.value = null
    previewError.value = (e as Error).message
  } finally {
    loading.value = false
  }
}
watchDebounced(() => [form.upto, form.rate], load, { debounce: 350 })

const create = useMutation(() => rentService.createDayInvoice(props.occupancy!.name, form.upto, form.rate))
async function submit() {
  const res = await create.run()
  if (res) {
    dashboard.invalidate()
    open.value = false
    emit('done')
    router.push(`/rent/invoices/${res.data.name}`)
  }
}
</script>

<template>
  <ModalDialog v-model:open="open" title="Day-based invoice" :description="occupancy?.tenant_name">
    <form id="day-invoice-form" class="space-y-4" @submit.prevent="submit">
      <div class="grid gap-4 sm:grid-cols-2">
        <FormField v-slot="{ id }" label="Bill up to" hint="Check-out date, or the day to bill up to (that day is not charged)">
          <Input :id="id" v-model="form.upto" type="date" :min="occupancy?.check_in_date" :max="occupancy?.check_out_date || undefined" />
        </FormField>
        <FormField v-slot="{ id }" label="Rate per day" hint="Applies to this invoice only">
          <Input :id="id" v-model.number="form.rate" type="number" min="0" inputmode="decimal" />
        </FormField>
      </div>

      <div class="rounded-lg border p-3 text-sm" aria-live="polite">
        <p v-if="previewError" class="text-destructive">{{ previewError }}</p>
        <p v-else-if="loading && !preview" class="text-muted-foreground">Calculating…</p>
        <template v-else-if="preview">
          <p class="mb-2 text-xs text-muted-foreground">
            <template v-if="preview.billed_until">Already billed up to {{ formatDate(preview.billed_until) }}. </template>
            <template v-if="preview.days">{{ preview.days }} day{{ preview.days === 1 ? '' : 's' }}: {{ formatDate(preview.start) }} – {{ formatDate(preview.end!) }}</template>
            <template v-else>No unbilled days up to this date.</template>
          </p>
          <ul v-if="preview.items.length" class="divide-y">
            <li v-for="(item, i) in preview.items" :key="i" class="flex justify-between gap-3 py-1.5">
              <span>{{ item.description }}</span><Money :value="item.amount" />
            </li>
          </ul>
          <p class="mt-2 flex justify-between border-t pt-2 font-semibold"><span>Total</span><Money :value="preview.total" /></p>
        </template>
      </div>
    </form>
    <template #footer>
      <Button variant="outline" @click="open = false">Cancel</Button>
      <Button type="submit" form="day-invoice-form" :disabled="!preview?.items.length" :loading="create.pending.value">Create invoice</Button>
    </template>
  </ModalDialog>
</template>
