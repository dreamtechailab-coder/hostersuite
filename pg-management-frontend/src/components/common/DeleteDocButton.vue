<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { Trash2 } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { useConfirm } from '@/composables/useConfirm'
import { useMutation } from '@/composables/useMutation'
import { usePermissions } from '@/composables/usePermissions'
import { resource } from '@/services/resource.service'
import type { DocType } from '@/types'

/**
 * Deletes one record from its details page, then goes to `redirect`. Shown only to
 * users allowed to delete; the server still refuses records other documents link to
 * and says which ones.
 */
const props = withDefaults(
  defineProps<{
    doctype: DocType
    name: string
    label?: string
    redirect?: string
    description?: string
    /** submitted documents (docstatus 1) must be cancelled before they can be deleted */
    docstatus?: number
    iconOnly?: boolean
  }>(),
  { label: 'record', docstatus: 0 },
)
const emit = defineEmits<{ deleted: [] }>()
const router = useRouter()
const { can } = usePermissions()
const { confirm } = useConfirm()
const visible = computed(() => can(props.doctype, 'delete') && props.docstatus !== 1)
const del = useMutation(() => resource.remove(props.doctype, props.name), { success: () => `${capital(props.label)} deleted` })

function capital(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1)
}

async function run() {
  const { confirmed } = await confirm({
    title: `Delete this ${props.label}?`,
    description: props.description || `${props.name} will be permanently deleted. This cannot be undone.`,
    destructive: true,
    confirmText: 'Delete',
  })
  if (!confirmed || !(await del.run())) return
  emit('deleted')
  if (props.redirect) router.replace(props.redirect)
}
</script>

<template>
  <Button v-if="visible" variant="outline" :size="iconOnly ? 'icon' : 'default'" :aria-label="`Delete ${label}`" :loading="del.pending.value" class="text-destructive hover:text-destructive" @click="run">
    <Trash2 /><span v-if="!iconOnly">Delete</span>
  </Button>
</template>
