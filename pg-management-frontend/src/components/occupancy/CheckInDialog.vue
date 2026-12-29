<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Checkbox } from '@/components/ui/checkbox'
import { NativeSelect } from '@/components/ui/select'
import ModalDialog from '@/components/common/ModalDialog.vue'
import FormField from '@/components/common/FormField.vue'
import SearchSelect from '@/components/common/SearchSelect.vue'
import { occupancyService, tenantService } from '@/services/tenant.service'
import { roomService } from '@/services/property.service'
import { useMutation } from '@/composables/useMutation'
import { usePermissions } from '@/composables/usePermissions'
import { usePropertyStore } from '@/stores/property'
import { useDashboardStore } from '@/stores/dashboard'
import { between, nonNegative, positive, required, validate } from '@/utils/validation'
import { today } from '@/utils/date'
import { formatCurrency } from '@/utils/currency'
import type { Room } from '@/types'

const props = defineProps<{
  bed?: string
  room?: Room | null
  tenant?: string
  tenantLabel?: string
  booking?: string
  property?: string
}>()
const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{ done: [] }>()
const router = useRouter()
const { can } = usePermissions()
const propertyStore = usePropertyStore()
const dashboard = useDashboardStore()

const blank = () => ({
  tenant: props.tenant || '', bed: props.bed || '', check_in_date: today(), monthly_rent: null as number | null,
  security_deposit: null as number | null, rent_due_day: 5, generate_invoice: can('PG Rent Invoice', 'create'),
  is_day_based: false, daily_rate: null as number | null, food_included: true, food_charge: 0 as number | null,
})
const form = reactive(blank())
const errors = ref<Record<string, string>>({})
const rooms = ref<Room[]>([])
const bedOptions = computed(() =>
  rooms.value.flatMap((r) =>
    (r.beds || [])
      .filter((b) => b.status === 'Vacant' || (props.booking && b.reserved_booking === props.booking))
      .map((b) => ({ value: b.name, label: `Room ${r.room_number} · Bed ${b.bed_label} (${form.is_day_based ? `${formatCurrency(r.rent_per_day)}/day` : formatCurrency(r.rent_per_bed)})` })),
  ),
)
const selectedRoom = computed(() => props.room || rooms.value.find((r) => r.beds?.some((b) => b.name === form.bed)) || null)

watch(open, async (o) => {
  if (!o) return
  errors.value = {}
  Object.assign(form, blank())
  applyRoomDefaults(selectedRoom.value)
  loadTenantPrefs(form.tenant)
  if (!props.bed) rooms.value = await roomService.board({ property: props.property || propertyStore.filter })
})
function applyRoomDefaults(r: Room | null) {
  if (!r) return
  form.monthly_rent = r.rent_per_bed
  form.daily_rate = r.rent_per_day || null
  form.security_deposit = r.security_deposit ?? 0
}
watch(selectedRoom, applyRoomDefaults, { immediate: true })
// Stay type and food default to what was ticked on the tenant's record.
async function loadTenantPrefs(t: string) {
  if (!t) return
  try {
    const tenant = (await tenantService.get(t)).data
    if (form.tenant !== t) return
    form.is_day_based = !!tenant.is_day_based
    form.food_included = !!tenant.food_included
  } catch {
    /* keep current choices */
  }
}
watch(() => form.tenant, loadTenantPrefs)

const checkIn = useMutation(occupancyService.checkIn)
async function submit() {
  errors.value = validate(form, {
    tenant: [required('Tenant')], bed: [required('Bed')], check_in_date: [required('Check-in date')],
    security_deposit: [nonNegative('Deposit')],
    ...(form.is_day_based
      ? { daily_rate: [required('Daily rate'), positive('Daily rate')] }
      : { monthly_rent: [required('Rent'), positive('Rent')], rent_due_day: [between(1, 28, 'Due day')] }),
    ...(form.food_included ? { food_charge: [nonNegative('Food charge')] } : {}),
  })
  if (Object.keys(errors.value).length) return
  const res = await checkIn.run({
    tenant: form.tenant, bed: form.bed, check_in_date: form.check_in_date, monthly_rent: form.monthly_rent, security_deposit: form.security_deposit,
    rent_due_day: form.rent_due_day, booking: props.booking, generate_invoice: form.generate_invoice && !form.is_day_based ? 1 : 0,
    is_day_based: form.is_day_based ? 1 : 0, daily_rate: form.daily_rate, food_included: form.food_included ? 1 : 0,
    food_charge: form.food_included ? form.food_charge || 0 : 0,
  })
  if (res) {
    dashboard.invalidate()
    open.value = false
    emit('done')
    if (res.data.invoice) router.push(`/rent/invoices/${res.data.invoice}`)
  }
}
</script>

<template>
  <ModalDialog v-model:open="open" title="Check in tenant" description="Assign a bed and start the tenancy." size="lg">
    <form id="checkin-form" class="grid gap-4 sm:grid-cols-2" novalidate @submit.prevent="submit">
      <FormField v-slot="{ id, invalid }" label="Tenant" required :error="errors.tenant" class="sm:col-span-2">
        <SearchSelect
          :id="id"
          v-model="form.tenant"
          doctype="PG Tenant"
          :filters="{ status: ['in', ['Prospective', 'Vacated']] }"
          :initial-label="tenantLabel"
          :disabled="!!tenant"
          :invalid="invalid"
          placeholder="Search prospective tenants…"
        />
        <p v-if="!tenant" class="text-xs text-muted-foreground">New person? <RouterLink to="/tenants/new" class="font-medium text-primary hover:underline">Create a tenant first</RouterLink></p>
      </FormField>
      <FormField v-if="!bed" v-slot="{ id, invalid }" label="Bed" required :error="errors.bed" class="sm:col-span-2">
        <SearchSelect :id="id" v-model="form.bed" :options="bedOptions" :invalid="invalid" placeholder="Choose a vacant bed" />
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Check-in date" required :error="errors.check_in_date">
        <Input :id="id" v-model="form.check_in_date" type="date" :aria-invalid="invalid" />
      </FormField>
      <FormField label="Stay type">
        <div class="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1 text-sm" role="radiogroup" aria-label="Stay type">
          <button v-for="opt in [{ v: false, l: 'Monthly' }, { v: true, l: 'Day-based' }]" :key="opt.l" type="button" role="radio"
            :aria-checked="form.is_day_based === opt.v"
            :class="['rounded-md px-3 py-1.5 font-medium transition', form.is_day_based === opt.v ? 'bg-background shadow-sm' : 'text-muted-foreground hover:text-foreground']"
            @click="form.is_day_based = opt.v">{{ opt.l }}</button>
        </div>
      </FormField>
      <FormField v-if="form.is_day_based" v-slot="{ id, invalid }" label="Daily rate" required :error="errors.daily_rate" hint="Can be changed on each invoice">
        <Input :id="id" v-model.number="form.daily_rate" type="number" min="0" inputmode="decimal" :aria-invalid="invalid" />
      </FormField>
      <template v-else>
        <FormField v-slot="{ id, invalid }" label="Monthly rent" required :error="errors.monthly_rent">
          <Input :id="id" v-model.number="form.monthly_rent" type="number" min="0" inputmode="decimal" :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Rent due day" :error="errors.rent_due_day" hint="Day of each month">
          <NativeSelect :id="id" v-model.number="form.rent_due_day" :options="Array.from({ length: 28 }, (_, i) => ({ value: i + 1, label: String(i + 1) }))" :aria-invalid="invalid" />
        </FormField>
      </template>
      <FormField v-slot="{ id, invalid }" label="Security deposit" :error="errors.security_deposit">
        <Input :id="id" v-model.number="form.security_deposit" type="number" min="0" inputmode="decimal" :aria-invalid="invalid" />
      </FormField>
      <label class="flex items-center gap-2 text-sm" :class="{ 'sm:col-span-2': !form.food_included }">
        <Checkbox v-model="form.food_included" />With food
      </label>
      <FormField v-if="form.food_included" v-slot="{ id, invalid }" :label="form.is_day_based ? 'Food charge per day' : 'Food charge per month'" :error="errors.food_charge" hint="0 if food is included in the rent">
        <Input :id="id" v-model.number="form.food_charge" type="number" min="0" inputmode="decimal" :aria-invalid="invalid" />
      </FormField>
      <label v-if="can('PG Rent Invoice', 'create') && !form.is_day_based" class="flex items-center gap-2 text-sm sm:col-span-2">
        <Checkbox v-model="form.generate_invoice" />Generate this month's (pro-rated) rent invoice now
      </label>
      <p v-else-if="form.is_day_based" class="rounded-lg bg-muted/50 px-3 py-2 text-xs text-muted-foreground sm:col-span-2">
        Day-based stays are billed for the days actually stayed: at check-out, or anytime from the tenant's page.
      </p>
    </form>
    <template #footer>
      <Button variant="outline" @click="open = false">Cancel</Button>
      <Button type="submit" form="checkin-form" :loading="checkIn.pending.value">Check in</Button>
    </template>
  </ModalDialog>
</template>
