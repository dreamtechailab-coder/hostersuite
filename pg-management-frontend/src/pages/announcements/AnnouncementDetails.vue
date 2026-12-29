<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RotateCw } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import PageHeader from '@/components/common/PageHeader.vue'
import DeleteDocButton from '@/components/common/DeleteDocButton.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import StatCard from '@/components/common/StatCard.vue'
import DataTable from '@/components/common/DataTable.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import LoadingSkeleton from '@/components/common/LoadingSkeleton.vue'
import { announcementService } from '@/services/announcement.service'
import { whatsappService } from '@/services/whatsapp.service'
import { useMutation } from '@/composables/useMutation'
import { usePermissions } from '@/composables/usePermissions'
import { formatDateTime } from '@/utils/date'
import type { Announcement } from '@/types'

const props = defineProps<{ name: string }>()
const { can } = usePermissions()
const data = ref<Announcement | null>(null)
const error = ref<Error | null>(null)
const loading = ref(true)
async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await announcementService.get(props.name)
  } catch (e) {
    error.value = e as Error
  } finally {
    loading.value = false
  }
}
onMounted(load)

const AUDIENCE_LABEL: Record<string, string> = { 'All Tenants': 'Everyone', Buildings: 'Blocks', Floors: 'Floors', Rooms: 'Rooms', 'Selected Tenants': 'Selected tenants' }
const audienceText = computed(() => {
  const a = data.value
  if (!a) return ''
  const parts = [a.audience === 'All Tenants' ? 'Everyone staying' : `${AUDIENCE_LABEL[a.audience]}: ${a.targets.map((t) => t.target_label || t.target_name).join(', ')}`]
  if (a.food_filter !== 'Everyone') parts.push(a.food_filter === 'With Food' ? 'with food only' : 'without food only')
  if (!a.include_on_notice) parts.push('excluding tenants on notice')
  return parts.join(' · ')
})
const rows = computed(() =>
  (data.value?.recipients || []).map((r) => ({
    ...r,
    whatsapp: r.whatsapp_status || (r.whatsapp_note ? 'Skipped' : data.value?.send_whatsapp ? '—' : 'Not sent'),
  })),
)
const retry = useMutation((n: string) => whatsappService.retry(n))
async function retryOne(n: string) {
  if (await retry.run(n)) load()
}
</script>

<template>
  <div class="mx-auto max-w-5xl">
    <ErrorState v-if="error" :error="error" @retry="load" />
    <LoadingSkeleton v-else-if="loading && !data" variant="detail" />
    <template v-else-if="data">
      <PageHeader :title="data.title" back="/announcements">
        <template #badge><StatusBadge :status="data.status" /></template>
        <template #description>{{ data.property }}<template v-if="data.sent_on"> · sent {{ formatDateTime(data.sent_on) }}</template></template>
        <template #actions>
          <Button variant="outline" :loading="loading" @click="load"><RotateCw />Refresh</Button>
          <DeleteDocButton doctype="PG Announcement" :name="data.name" label="announcement" redirect="/announcements" description="The announcement and its delivery log will be deleted. Messages already sent cannot be recalled." />
        </template>
      </PageHeader>

      <div class="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Recipients" :value="String(data.recipient_count ?? 0)" />
        <template v-if="data.send_whatsapp">
          <StatCard label="WhatsApp sent" :value="String(data.whatsapp_summary?.Sent ?? 0)" tone="success" :hint="`${data.whatsapp_summary?.Queued ?? 0} still queued`" />
          <StatCard label="WhatsApp failed" :value="String(data.whatsapp_summary?.Failed ?? 0)" :tone="data.whatsapp_summary?.Failed ? 'danger' : 'default'" />
          <StatCard label="Not on WhatsApp" :value="String(data.whatsapp_skipped ?? 0)" hint="Opted out or no mobile" />
        </template>
      </div>

      <Card class="mb-5">
        <CardHeader><CardTitle>Message</CardTitle></CardHeader>
        <CardContent class="space-y-3">
          <p class="whitespace-pre-line text-sm">{{ data.message }}</p>
          <p class="text-xs text-muted-foreground">To: {{ audienceText }}</p>
        </CardContent>
      </Card>

      <h2 class="mb-3 font-semibold">Recipients</h2>
      <DataTable
        :columns="[
          { key: 'tenant_name', label: 'Tenant' },
          { key: 'room_number', label: 'Room' },
          { key: 'mobile', label: 'Mobile', mobileHidden: true },
          { key: 'whatsapp', label: 'WhatsApp' },
        ]"
        :rows="rows"
        empty-title="No recipients"
      >
        <template #cell-tenant_name="{ row }"><RouterLink :to="`/tenants/${row.tenant}`" class="font-medium hover:underline">{{ row.tenant_name }}</RouterLink></template>
        <template #cell-whatsapp="{ row }">
          <span class="inline-flex items-center gap-2">
            <StatusBadge v-if="['Queued', 'Sent', 'Failed'].includes(row.whatsapp)" :status="row.whatsapp" />
            <span v-else class="text-muted-foreground" :title="row.whatsapp_note">{{ row.whatsapp_note || row.whatsapp }}</span>
            <span v-if="row.whatsapp_error" class="max-w-56 truncate text-xs text-destructive" :title="row.whatsapp_error">{{ row.whatsapp_error }}</span>
            <Button v-if="row.whatsapp === 'Failed' && can('PG WhatsApp Message', 'create')" size="sm" variant="ghost" :disabled="retry.pending.value" @click="retryOne(row.whatsapp_message!)">Retry</Button>
          </span>
        </template>
      </DataTable>
    </template>
  </div>
</template>
