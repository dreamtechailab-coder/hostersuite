import { api } from './api'
import { resource } from './resource.service'
import type { Announcement, AnnouncementAudience } from '@/types'

export interface RecipientPreview {
  count: number
  recipients: { tenant: string; tenant_name: string; room_number?: string; whatsapp: boolean }[]
  whatsapp: { enabled: boolean; template: string | null; reachable: number } | null
}
export interface AudienceQuery {
  property: string
  audience: AnnouncementAudience
  targets: string[]
  food_filter: string
  include_on_notice: number
  send_whatsapp: number
}

export const announcementService = {
  list: (params = {}) => resource.list<Announcement>('PG Announcement', params),
  save: (data: Partial<Announcement>) => resource.save<Announcement>('PG Announcement', data as Partial<Announcement> & Record<string, unknown>),
  remove: (name: string) => resource.remove('PG Announcement', name),
  get: (name: string) => api.pgGet<{ data: Announcement }>('announcement.get_announcement', { name }).then((r) => r.data),
  preview: (q: AudienceQuery) =>
    api.pgPost<{ data: RecipientPreview }>('announcement.preview_recipients', { ...q, targets: JSON.stringify(q.targets) }).then((r) => r.data),
  send: (name: string) => api.pgPost<{ data: Announcement; message: string }>('announcement.send_announcement', { name }),
}
