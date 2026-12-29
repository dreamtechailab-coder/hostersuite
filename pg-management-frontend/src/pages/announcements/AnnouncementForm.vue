<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { watchDebounced } from '@vueuse/core'
import { AlertTriangle, Megaphone, MessageCircle, Send, Users, X } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { NativeSelect } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Checkbox } from '@/components/ui/checkbox'
import PageHeader from '@/components/common/PageHeader.vue'
import FormField from '@/components/common/FormField.vue'
import SearchSelect from '@/components/common/SearchSelect.vue'
import LoadingSkeleton from '@/components/common/LoadingSkeleton.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { announcementService, type RecipientPreview } from '@/services/announcement.service'
import { useMutation } from '@/composables/useMutation'
import { useConfirm } from '@/composables/useConfirm'
import { usePropertyStore } from '@/stores/property'
import { required, validate } from '@/utils/validation'
import type { Announcement, AnnouncementAudience, AnnouncementTarget, AnnouncementTargetType, Option } from '@/types'

const props = defineProps<{ name?: string }>()
const router = useRouter()
const property = usePropertyStore()
const { confirm } = useConfirm()

const AUDIENCES: { value: AnnouncementAudience; label: string; doctype?: AnnouncementTargetType; noun?: string }[] = [
  { value: 'All Tenants', label: 'Everyone' },
  { value: 'Buildings', label: 'Blocks', doctype: 'PG Building', noun: 'block' },
  { value: 'Floors', label: 'Floors', doctype: 'PG Floor', noun: 'floor' },
  { value: 'Rooms', label: 'Rooms', doctype: 'PG Room', noun: 'room' },
  { value: 'Selected Tenants', label: 'Tenants', doctype: 'PG Tenant', noun: 'tenant' },
]
const MESSAGE_LIMIT = 1000

const form = reactive({
  name: undefined as string | undefined, modified: undefined as string | undefined,
  property: property.filter || '', title: '', message: '', audience: 'All Tenants' as AnnouncementAudience,
  food_filter: 'Everyone', include_on_notice: true, send_whatsapp: true, targets: [] as AnnouncementTarget[],
})
const errors = ref<Record<string, string>>({})
const loading = ref(!!props.name)
const loadError = ref<Error | null>(null)
const audience = computed(() => AUDIENCES.find((a) => a.value === form.audience)!)
let hydrating = false

onMounted(async () => {
  if (!props.name) return
  try {
    const a = await announcementService.get(props.name)
    if (a.status === 'Sent') return router.replace(`/announcements/${a.name}`)
    hydrating = true
    Object.assign(form, {
      name: a.name, modified: a.modified, property: a.property, title: a.title, message: a.message, audience: a.audience,
      food_filter: a.food_filter, include_on_notice: !!a.include_on_notice, send_whatsapp: !!a.send_whatsapp, targets: a.targets || [],
    })
    setTimeout(() => (hydrating = false))
  } catch (e) {
    loadError.value = e as Error
  } finally {
    loading.value = false
  }
})

// Targets belong to one audience type and one property: changing either clears them.
watch(() => [form.audience, form.property], () => !hydrating && (form.targets = []))

const picker = ref<string | null>(null)
const pickerFilters = computed(() => ({ property: form.property, ...(audience.value.doctype === 'PG Tenant' ? { status: ['in', ['Active', 'On Notice']] } : {}) }))
function addTarget(opt: Option | null) {
  if (!opt || !audience.value.doctype) return
  if (!form.targets.some((t) => t.target_name === opt.value)) {
    form.targets.push({ target_doctype: audience.value.doctype, target_name: opt.value, target_label: opt.label })
  }
  setTimeout(() => (picker.value = null))
}
const removeTarget = (name: string) => (form.targets = form.targets.filter((t) => t.target_name !== name))

// Live recipient preview
const preview = ref<RecipientPreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
async function loadPreview() {
  if (!form.property) {
    preview.value = null
    return
  }
  previewLoading.value = true
  try {
    preview.value = await announcementService.preview({
      property: form.property, audience: form.audience, targets: form.targets.map((t) => t.target_name),
      food_filter: form.food_filter, include_on_notice: form.include_on_notice ? 1 : 0, send_whatsapp: form.send_whatsapp ? 1 : 0,
    })
    previewError.value = ''
  } catch (e) {
    preview.value = null
    previewError.value = (e as Error).message
  } finally {
    previewLoading.value = false
  }
}
watchDebounced(
  () => [form.property, form.audience, form.targets.length, form.food_filter, form.include_on_notice, form.send_whatsapp],
  loadPreview,
  { debounce: 300, immediate: true },
)
const whatsappWarning = computed(() => {
  const w = preview.value?.whatsapp
  if (!form.send_whatsapp || !w) return ''
  if (!w.enabled) return 'WhatsApp is turned off in settings, so only the record will be saved.'
  if (!w.template) return "There is no enabled WhatsApp template with the purpose 'Announcement'. Add one under WhatsApp → Templates."
  return ''
})

function check() {
  errors.value = validate(form, { property: [required('Property')], title: [required('Title')], message: [required('Message')] })
  if (form.message.length > MESSAGE_LIMIT) errors.value.message = `Keep the message under ${MESSAGE_LIMIT} characters`
  if (audience.value.doctype && !form.targets.length) errors.value.targets = `Choose at least one ${audience.value.noun}`
  return !Object.keys(errors.value).length
}
function payload(): Partial<Announcement> {
  return {
    name: form.name, modified: form.modified, property: form.property, title: form.title, message: form.message, audience: form.audience,
    food_filter: form.food_filter as Announcement['food_filter'], include_on_notice: form.include_on_notice ? 1 : 0,
    send_whatsapp: form.send_whatsapp ? 1 : 0, targets: form.targets.map(({ target_doctype, target_name }) => ({ target_doctype, target_name })),
  }
}
const save = useMutation(announcementService.save, { success: 'Draft saved' })
const send = useMutation(announcementService.send)
const busy = computed(() => save.pending.value || send.pending.value)

async function saveDraft() {
  if (!check()) return
  const res = await save.run(payload())
  if (res) router.replace('/announcements')
}
async function sendNow() {
  if (!check()) return
  const n = preview.value?.count ?? 0
  if (!n) {
    errors.value.targets = 'No tenants match this audience'
    return
  }
  const wa = form.send_whatsapp && preview.value?.whatsapp?.template && preview.value.whatsapp.enabled ? ` ${preview.value.whatsapp.reachable} will get it on WhatsApp.` : ''
  const { confirmed } = await confirm({ title: `Send to ${n} tenant${n === 1 ? '' : 's'}?`, description: `“${form.title}” cannot be edited after it is sent.${wa}`, confirmText: 'Send now' })
  if (!confirmed) return
  const saved = await save.run(payload())
  if (!saved) return
  form.name = saved.data.name
  form.modified = saved.data.modified
  const res = await send.run(saved.data.name)
  if (res) router.replace(`/announcements/${res.data.name}`)
}
</script>

<template>
  <div class="mx-auto max-w-5xl">
    <PageHeader :title="name ? 'Edit announcement' : 'New announcement'" back="/announcements" />
    <ErrorState v-if="loadError" :error="loadError" />
    <LoadingSkeleton v-else-if="loading" variant="form" />
    <form v-else class="grid gap-5 lg:grid-cols-[1fr_320px]" novalidate @submit.prevent="sendNow">
      <div class="space-y-5">
        <Card>
          <CardHeader><CardTitle class="flex items-center gap-2"><Megaphone class="size-4 text-primary" />Message</CardTitle></CardHeader>
          <CardContent class="grid gap-4">
            <FormField v-slot="{ id, invalid }" label="Property" required :error="errors.property">
              <SearchSelect :id="id" v-model="form.property" doctype="PG Property" :invalid="invalid" :clearable="false" />
            </FormField>
            <FormField v-slot="{ id, invalid }" label="Title" required :error="errors.title">
              <Input :id="id" v-model="form.title" maxlength="140" placeholder="e.g. WiFi maintenance in Block A" :aria-invalid="invalid" />
            </FormField>
            <FormField v-slot="{ id, invalid }" label="Message" required :error="errors.message" :hint="`${form.message.length}/${MESSAGE_LIMIT}`">
              <Textarea :id="id" v-model="form.message" rows="5" placeholder="WiFi services for Block A are temporarily under maintenance. Expected to be fixed by tomorrow 5 pm." :aria-invalid="invalid" />
            </FormField>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle class="flex items-center gap-2"><Users class="size-4 text-primary" />Who should get it</CardTitle>
              <CardDescription>Only tenants currently staying are included.</CardDescription>
            </div>
          </CardHeader>
          <CardContent class="grid gap-4">
            <div class="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1 text-sm sm:grid-cols-5" role="radiogroup" aria-label="Send to">
              <button
                v-for="a in AUDIENCES" :key="a.value" type="button" role="radio" :aria-checked="form.audience === a.value"
                :class="['rounded-md px-3 py-1.5 font-medium transition', form.audience === a.value ? 'bg-background shadow-sm' : 'text-muted-foreground hover:text-foreground']"
                @click="form.audience = a.value"
              >{{ a.label }}</button>
            </div>
            <FormField v-if="audience.doctype" v-slot="{ id, invalid }" :label="`Add ${audience.noun}s`" :error="errors.targets">
              <SearchSelect
                :id="id" :key="audience.doctype" v-model="picker" :doctype="audience.doctype" :filters="pickerFilters"
                :disabled="!form.property" :invalid="invalid" :placeholder="form.property ? `Search ${audience.noun}s…` : 'Choose a property first'"
                @change="addTarget"
              />
              <div v-if="form.targets.length" class="flex flex-wrap gap-1.5 pt-1">
                <span v-for="t in form.targets" :key="t.target_name" class="inline-flex items-center gap-1 rounded-full border bg-secondary py-0.5 pl-2.5 pr-1 text-xs font-medium">
                  {{ t.target_label || t.target_name }}
                  <button type="button" class="rounded-full p-0.5 hover:bg-muted" :aria-label="`Remove ${t.target_label || t.target_name}`" @click="removeTarget(t.target_name)"><X class="size-3" /></button>
                </span>
              </div>
            </FormField>
            <div class="grid gap-4 sm:grid-cols-2">
              <FormField v-slot="{ id }" label="Food">
                <NativeSelect :id="id" v-model="form.food_filter" :options="[{ value: 'Everyone', label: 'Everyone' }, { value: 'With Food', label: 'Only tenants with food' }, { value: 'Without Food', label: 'Only tenants without food' }]" />
              </FormField>
              <label class="flex items-center gap-2 self-end pb-2 text-sm"><Checkbox v-model="form.include_on_notice" />Include tenants on notice</label>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent class="grid gap-3 pt-6">
            <label class="flex items-center justify-between gap-3 text-sm font-medium">
              <span class="flex items-center gap-2"><MessageCircle class="size-4 text-success" />Also send on WhatsApp</span>
              <Switch v-model="form.send_whatsapp" />
            </label>
            <p v-if="form.send_whatsapp" class="text-xs text-muted-foreground">
              Sent with the “Announcement” template to tenants who opted in. Meta only delivers messages started by you through an approved template, so link that template to your Meta template name.
            </p>
            <p v-if="whatsappWarning" class="flex gap-2 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-xs"><AlertTriangle class="size-4 shrink-0 text-warning" />{{ whatsappWarning }}</p>
          </CardContent>
        </Card>
      </div>

      <aside class="space-y-3 lg:sticky lg:top-4 lg:self-start">
        <Card>
          <CardHeader><CardTitle>Recipients</CardTitle></CardHeader>
          <CardContent class="space-y-3" aria-live="polite">
            <p v-if="previewError" class="text-sm text-destructive">{{ previewError }}</p>
            <p v-else-if="!form.property" class="text-sm text-muted-foreground">Choose a property to see who will get this.</p>
            <template v-else-if="preview">
              <p class="tabular text-3xl font-semibold" :class="{ 'opacity-60': previewLoading }">{{ preview.count }}</p>
              <p class="text-xs text-muted-foreground">
                tenant{{ preview.count === 1 ? '' : 's' }}<template v-if="preview.whatsapp"> · {{ preview.whatsapp.reachable }} on WhatsApp</template>
              </p>
              <ul v-if="preview.recipients.length" class="max-h-72 divide-y overflow-y-auto rounded-lg border text-sm">
                <li v-for="r in preview.recipients" :key="r.tenant" class="flex items-center justify-between gap-2 px-3 py-1.5">
                  <span class="truncate">{{ r.tenant_name }}</span>
                  <span class="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
                    <MessageCircle v-if="form.send_whatsapp && r.whatsapp" class="size-3 text-success" aria-label="WhatsApp" />Rm {{ r.room_number }}
                  </span>
                </li>
              </ul>
              <p v-if="preview.count > preview.recipients.length" class="text-xs text-muted-foreground">Showing first {{ preview.recipients.length }}.</p>
            </template>
            <p v-else class="text-sm text-muted-foreground">Calculating…</p>
          </CardContent>
        </Card>
        <div class="flex flex-col gap-2">
          <Button type="submit" :loading="send.pending.value" :disabled="busy || !preview?.count"><Send />Send now</Button>
          <Button type="button" variant="outline" :loading="save.pending.value && !send.pending.value" :disabled="busy" @click="saveDraft">Save draft</Button>
        </div>
      </aside>
    </form>
  </div>
</template>
