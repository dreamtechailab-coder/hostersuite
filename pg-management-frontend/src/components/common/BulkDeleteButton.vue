<script setup lang="ts">
import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { Trash2 } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import ModalDialog from './ModalDialog.vue'
import { useConfirm } from '@/composables/useConfirm'
import { useMutation } from '@/composables/useMutation'
import { resource, type BulkDeleteResult } from '@/services/resource.service'
import type { DocType } from '@/types'

/**
 * Deletes the selected records (Frappe list-view style). Records linked with any
 * other document are never deleted – the server skips them and we list why.
 */
const props = defineProps<{ doctype: DocType; names: string[]; label?: string }>()
const emit = defineEmits<{ done: [result: BulkDeleteResult] }>()

const { confirm } = useConfirm()
const skipped = ref<BulkDeleteResult['failed']>([])
const showSkipped = ref(false)
const del = useMutation((names: string[]) => resource.removeMany(props.doctype, names), { silent: true })

async function run() {
  const n = props.names.length
  if (!n) return
  const what = `${n} ${props.label || 'record'}${n === 1 ? '' : 's'}`
  const { confirmed } = await confirm({
    title: `Delete ${what}?`,
    description: 'This cannot be undone. Records that are linked with other documents will be skipped.',
    destructive: true,
    confirmText: 'Delete',
  })
  if (!confirmed) return
  const res = await del.run([...props.names])
  if (!res) {
    toast.error(del.error.value || 'Could not delete')
    return
  }
  const { deleted, failed } = res.data
  if (deleted.length && !failed.length) toast.success(res.message || `Deleted ${deleted.length}`)
  else if (deleted.length) toast.warning(res.message || `Deleted ${deleted.length}, skipped ${failed.length}`)
  else toast.error(failed.length === 1 ? failed[0].reason : 'None of the selected records could be deleted')
  if (failed.length) {
    skipped.value = failed
    showSkipped.value = true
  }
  emit('done', res.data)
}
</script>

<template>
  <Button variant="destructive" size="sm" :disabled="!names.length || del.pending.value" @click="run">
    <Trash2 />{{ del.pending.value ? 'Deleting…' : 'Delete' }}
  </Button>
  <ModalDialog v-model:open="showSkipped" title="Some records were not deleted" :description="`${skipped.length} record(s) were skipped because they are linked with other documents or not allowed.`">
    <ul class="divide-y text-sm">
      <li v-for="f in skipped" :key="f.name" class="py-2">
        <p class="font-medium">{{ f.name }}</p>
        <p class="text-muted-foreground">{{ f.reason }}</p>
      </li>
    </ul>
    <template #footer><Button variant="outline" @click="showSkipped = false">Close</Button></template>
  </ModalDialog>
</template>
