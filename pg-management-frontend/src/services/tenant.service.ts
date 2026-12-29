import { api } from './api'
import { resource } from './resource.service'
import type { Booking, Invoice, Occupancy, Payment, Tenant } from '@/types'

export interface TenantDetails {
  tenant: Tenant
  occupancies: Occupancy[]
  bookings: Booking[]
  invoices?: Invoice[]
  payments?: Payment[]
  balance?: number
}

export const tenantService = {
  list: (params = {}) => resource.list<Tenant>('PG Tenant', params),
  get: (name: string) => resource.get<Tenant>('PG Tenant', name),
  save: (data: Partial<Tenant>) => resource.save<Tenant>('PG Tenant', data),
  remove: (name: string) => resource.remove('PG Tenant', name),
  details: (name: string) => api.pgGet<{ data: TenantDetails }>('tenant.get_tenant_details', { name }).then((r) => r.data),
}

export const bookingService = {
  list: (params = {}) => resource.list<Booking>('PG Booking', params),
  save: (data: Partial<Booking>) => resource.save<Booking>('PG Booking', data),
  confirm: (name: string) => api.pgPost<{ data: Booking; message: string }>('tenant.confirm_booking', { name }),
  cancel: (name: string, reason?: string) => api.pgPost<{ data: Booking; message: string }>('tenant.cancel_booking', { name, reason }),
}

export interface CheckInPayload {
  tenant: string
  bed: string
  check_in_date?: string
  monthly_rent?: number | null
  security_deposit?: number | null
  rent_due_day?: number | null
  booking?: string
  generate_invoice?: number
  is_day_based?: number
  daily_rate?: number | null
  food_included?: number
  food_charge?: number | null
}
export const occupancyService = {
  list: (params = {}) => resource.list<Occupancy>('PG Occupancy', params),
  save: (data: Partial<Occupancy>) => resource.save<Occupancy>('PG Occupancy', data),
  checkIn: (payload: CheckInPayload) =>
    api.pgPost<{ data: { occupancy: Occupancy; invoice?: string }; message: string }>('tenant.check_in', { ...payload }),
  giveNotice: (name: string, notice_date?: string, expected_check_out?: string) =>
    api.pgPost<{ message: string }>('tenant.give_notice', { name, notice_date, expected_check_out }),
  checkOut: (payload: {
    name: string
    check_out_date?: string
    deposit_status: string
    deposit_refund_amount?: number
    generate_final_invoice?: number
    daily_rate?: number | null
  }) =>
    api.pgPost<{ data: { invoice?: string }; message: string }>('tenant.check_out', payload),
}

// ------------------------------------------------------------------ bulk import
export interface ImportColumn {
  key: string
  label: string
  required: boolean
  help: string
  example: string
}
export interface ImportRow {
  row: number
  ok: boolean
  tenant?: string
  full_name?: string
  mobile?: string
  property?: string
  room?: string
  bed?: string
  check_in_date?: string
  error?: string
}
export interface ImportResult {
  dry_run: boolean
  total: number
  valid: number
  imported: number
  failed: number
  checked_in: number
  rows: ImportRow[]
}
export interface ImportFile {
  /** base64 file content */
  content: string
  filename: string
  property?: string
}
export const tenantImportService = {
  template: () =>
    api.pgGet<{ data: { columns: ImportColumn[]; max_rows: number } }>('tenant_import.get_template').then((r) => r.data),
  preview: (f: ImportFile) => api.pgPost<{ data: ImportResult }>('tenant_import.preview_import', { ...f }).then((r) => r.data),
  run: (f: ImportFile) => api.pgPost<{ data: ImportResult; message: string }>('tenant_import.run_import', { ...f }),
}

// ------------------------------------------------------------------ removing wrong entries
export type RemovalScope = 'PG Tenant' | 'PG Occupancy'
export interface RemovalPlan {
  doctype: RemovalScope
  name: string
  tenant: string | null
  tenant_name: string | null
  occupancies: string[]
  bookings: string[]
  reset_bookings: string[]
  invoices: string[]
  payments: string[]
  to_cancel: { payments: string[]; invoices: string[] }
  blockers: string[]
  allowed: boolean
}
export const removalService = {
  plan: (doctype: RemovalScope, name: string) =>
    api.pgGet<{ data: RemovalPlan }>('tenant.get_removal_plan', { doctype, name }).then((r) => r.data),
  remove: (doctype: RemovalScope, name: string) =>
    api.pgPost<{ data: RemovalPlan; message: string }>('tenant.remove_with_records', { doctype, name }),
}
