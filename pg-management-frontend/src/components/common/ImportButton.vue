<script setup lang="ts">
import { computed } from 'vue'
import { Upload } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { usePermissions } from '@/composables/usePermissions'
import type { DocType } from '@/types'

/**
 * Opens Frappe's Data Import tool (CSV / Excel, thousands of rows, with a preview before
 * anything is saved) for one DocType. Only PG Admin / PG Manager are allowed into it.
 */
const props = defineProps<{ doctype: DocType; label?: string }>()
const { can, hasRole } = usePermissions()
const visible = computed(() => hasRole('PG Admin', 'PG Manager') && can(props.doctype, 'create'))
const href = computed(() => `/app/data-import/new?${new URLSearchParams({ reference_doctype: props.doctype })}`)
</script>

<template>
  <Button v-if="visible" variant="outline" as-child>
    <a :href="href" target="_blank" rel="noopener" :title="`Bulk import ${label || 'records'} from CSV or Excel`"><Upload />Import</a>
  </Button>
</template>
