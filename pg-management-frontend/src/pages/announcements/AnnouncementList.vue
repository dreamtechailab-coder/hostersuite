<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { Plus } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/select'
import PageHeader from '@/components/common/PageHeader.vue'
import SearchInput from '@/components/common/SearchInput.vue'
import FilterPanel from '@/components/common/FilterPanel.vue'
import DataTable from '@/components/common/DataTable.vue'
import BulkDeleteButton from '@/components/common/BulkDeleteButton.vue'
import { useResourceList } from '@/composables/useResourceList'
import { useFilters } from '@/composables/useFilters'
import { usePermissions } from '@/composables/usePermissions'
import { formatDateTime } from '@/utils/date'
import type { Announcement } from '@/types'

const router = useRouter()
const { can } = usePermissions()
const { filters, activeCount, reset } = useFilters({ status: '' })
const list = useResourceList<Announcement>('PG Announcement', { filters: () => ({ status: filters.status }) })
const AUDIENCE_LABEL: Record<string, string> = { 'All Tenants': 'Everyone', Buildings: 'Blocks', Floors: 'Floors', Rooms: 'Rooms', 'Selected Tenants': 'Selected tenants' }
const columns = [
  { key: 'title', label: 'Title' },
  { key: 'property', label: 'Property', mobileHidden: true },
  { key: 'audience', label: 'Sent to', mobileHidden: true },
  { key: 'recipient_count', label: 'Recipients', align: 'right' as const },
  { key: 'sent_on', label: 'Sent', mobileHidden: true },
  { key: 'status', label: 'Status', format: 'status' as const },
]
const selected = ref<string[]>([])
function open(row: Announcement) {
  router.push(row.status === 'Draft' && can('PG Announcement', 'write') ? `/announcements/${row.name}/edit` : `/announcements/${row.name}`)
}
</script>

<template>
  <div>
    <PageHeader title="Announcements" description="Notices to everyone, a block, a floor, rooms or chosen tenants.">
      <template #actions>
        <Button v-if="can('PG Announcement', 'create')" as-child><RouterLink to="/announcements/new"><Plus />New announcement</RouterLink></Button>
      </template>
    </PageHeader>
    <div class="mb-4">
      <FilterPanel :active-count="activeCount" @reset="reset">
        <template #search><SearchInput v-model="list.search.value" placeholder="Search title or message…" /></template>
        <NativeSelect v-model="filters.status" :options="['Draft', 'Sent']" placeholder="Drafts & sent" class="lg:w-40" />
      </FilterPanel>
    </div>
    <DataTable
      :selectable="can('PG Announcement', 'delete')"
      v-model:selected="selected"
      :columns="columns"
      :rows="list.rows.value"
      :loading="list.loading.value"
      :error="list.error.value"
      clickable
      empty-title="No announcements yet"
      empty-description="Let tenants know about maintenance, rule changes or events."
      :pagination="{ page: list.page.value, pageCount: list.pageCount.value, total: list.total.value, from: list.from.value, to: list.to.value }"
      @update:page="list.setPage"
      @row-click="open"
      @retry="list.reload"
    >
      <template #cell-audience="{ value }">{{ AUDIENCE_LABEL[value] || value }}</template>
      <template #cell-recipient_count="{ row }"><span class="tabular">{{ row.status === 'Sent' ? row.recipient_count : '—' }}</span></template>
      <template #cell-sent_on="{ value }">{{ value ? formatDateTime(value) : '—' }}</template>
      <template #bulk-actions><BulkDeleteButton doctype="PG Announcement" :names="selected" label="announcement" @done="(selected = []), list.reload()" /></template>
    </DataTable>
  </div>
</template>
