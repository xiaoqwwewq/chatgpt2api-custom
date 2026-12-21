import apiClient, { type ApiResponse, withResponseMetadata } from './client'

export type CredentialPoolStatus = 'in_pool' | 'not_in_pool'
export type CredentialPoolStatusFilter = 'all' | CredentialPoolStatus
export type CredentialAccountStatus = 'normal' | 'limited' | 'abnormal' | 'disabled'
export type CredentialAccountStatusFilter = 'all' | CredentialAccountStatus
export type CredentialExpiryFilter = 'all' | 'expired' | 'within'
export type CredentialTone = 'neutral' | 'success' | 'warning' | 'error' | 'info'
export type CredentialDeleteMode = 'record' | 'pool' | 'both'
export type CredentialExportScope = 'filtered' | 'selected' | 'all'
export type CredentialExportVariant = 'credentials' | 'full'
export type CredentialDuplicateAction = 'skip' | 'update'

export interface CredentialLinkedAccount {
  id: string
  management_id: string
  account_id: string
  user_id: string
  email: string
  display_name: string
  plan_label: string
  source_label: string
  status_category: CredentialAccountStatus | ''
  status_label: string
  status_tone: CredentialTone
  status_reason: string
  available: boolean
  enabled: boolean
  access_token_status: string
  access_token_label: string
  access_token_tone: CredentialTone
  access_token_expires_at: number | null
  access_token_expires_at_iso: string | null
  refresh_token_status: string
  refresh_token_label: string
  refresh_token_tone: CredentialTone
  refresh_token_expires_at: number | null
  refresh_token_expires_at_iso: string | null
  group_id: string
  group_name: string
  proxy_label: string
  quota_label: string
  at_expiry_state: string
  at_expiry_label: string
  at_expiry_tone: CredentialTone
  at_expires_at: number | null
  at_expires_at_iso: string | null
  at_expires_in_seconds: number | null
  at_expired: boolean
  rt_expiry_state: string
  rt_expiry_label: string
  rt_expiry_tone: CredentialTone
  rt_expires_at: number | null
  rt_expires_at_iso: string | null
  rt_expires_in_seconds: number | null
  rt_expired: boolean
}

export interface CredentialRecord {
  id: string
  email: string
  password: string
  twofa: string
  notes: string
  account_id: string
  created_at: string
  updated_at: string
  pool_status: CredentialPoolStatus
  pool_status_label: string
  pool_status_tone: CredentialTone
  linked_accounts_count: number
  account: CredentialLinkedAccount | null
  account_status_category: CredentialAccountStatus | ''
  account_status_label: string
  account_status_tone: CredentialTone
  at_expiry_state: string
  at_expiry_label: string
  at_expiry_tone: CredentialTone
  at_expires_at: number | null
  at_expires_at_iso: string | null
  at_expires_in_seconds: number | null
  at_expired: boolean
  rt_expiry_state: string
  rt_expiry_label: string
  rt_expiry_tone: CredentialTone
  rt_expires_at: number | null
  rt_expires_at_iso: string | null
  rt_expires_in_seconds: number | null
  rt_expired: boolean
}

export interface CredentialSummary {
  total: number
  in_pool: number
  not_in_pool: number
  normal: number
  limited: number
  abnormal: number
  disabled: number
  expired: number
  expiring: number
}

export interface CredentialListResponse {
  items: CredentialRecord[]
  total: number
  all_total: number
  page: number
  page_size: number
  summary: CredentialSummary
}

export interface CredentialListParams {
  page?: number
  page_size?: number
  keyword?: string
  pool_status?: CredentialPoolStatusFilter
  status?: CredentialAccountStatusFilter
  at_expiry?: CredentialExpiryFilter
  at_expiry_minutes?: number
}

export interface CredentialCreatePayload {
  email: string
  password: string
  twofa: string
  notes?: string
  account_id?: string
}

export interface CredentialUpdatePayload {
  email?: string
  password?: string
  twofa?: string
  notes?: string
  account_id?: string
}

export interface CredentialImportPayload {
  content: string
  filename?: string
  duplicate_action: CredentialDuplicateAction
  account_action: CredentialDuplicateAction
}

export interface CredentialImportResult {
  filename: string
  duplicate_action: CredentialDuplicateAction
  account_action: CredentialDuplicateAction
  lines: number
  credentials: {
    added: number
    updated: number
    skipped: number
    invalid: number
    parsed: number
  }
  accounts: {
    added: number
    updated: number
    skipped: number
    failed: number
    not_provided: number
  }
  warnings: string[]
  warnings_truncated: number
  errors: { line: number; message: string }[]
  errors_truncated: number
}

export interface CredentialDeleteResult {
  mode: CredentialDeleteMode
  requested: number
  records_deleted: number
  records_missing: string[]
  pool_removed: number
  unlinked: number
  errors: string[]
}

export interface CredentialExportPayload {
  scope: CredentialExportScope
  ids?: string[]
  variant: CredentialExportVariant
  keyword?: string
  pool_status?: CredentialPoolStatusFilter
  status?: CredentialAccountStatusFilter
  at_expiry?: CredentialExpiryFilter
  at_expiry_minutes?: number
}

export interface CredentialExportResult {
  blob: Blob
  filename: string
  requested: number
  exported: number
  skipped: number
}

function filenameFromDisposition(value: unknown, fallback: string) {
  const raw = String(value || '')
  const match = raw.match(/filename="?([^";]+)"?/i)
  return match?.[1]?.trim() || fallback
}

export const credentialsApi = {
  list: (params?: CredentialListParams) =>
    apiClient.get<never, CredentialListResponse>('/api/credentials', {
      params: params || undefined,
    }),

  get: (credentialId: string) =>
    apiClient.get<never, { item: CredentialRecord }>(
      `/api/credentials/${encodeURIComponent(credentialId)}`,
    ),

  lookupByEmail: (email: string) =>
    apiClient.get<never, { item: CredentialRecord }>('/api/credentials/lookup', {
      params: { email },
    }),

  create: (payload: CredentialCreatePayload) =>
    apiClient.post<CredentialCreatePayload, { item: CredentialRecord }>(
      '/api/credentials',
      payload,
    ),

  update: (credentialId: string, payload: CredentialUpdatePayload) =>
    apiClient.post<CredentialUpdatePayload, { item: CredentialRecord }>(
      `/api/credentials/${encodeURIComponent(credentialId)}`,
      payload,
    ),

  remove: (credentialId: string) =>
    apiClient.delete<never, CredentialDeleteResult>(
      `/api/credentials/${encodeURIComponent(credentialId)}`,
    ),

  deleteMany: (ids: string[], mode: CredentialDeleteMode) =>
    apiClient.post<{ ids: string[]; mode: CredentialDeleteMode }, CredentialDeleteResult>(
      '/api/credentials/delete',
      { ids, mode },
    ),

  importContent: (payload: CredentialImportPayload) =>
    apiClient.post<CredentialImportPayload, CredentialImportResult>(
      '/api/credentials/import',
      payload,
    ),

  exportFile: async (
    payload: CredentialExportPayload,
    fallbackFilename: string,
  ): Promise<CredentialExportResult> => {
    const response = await apiClient.post<CredentialExportPayload, ApiResponse<Blob>>(
      '/api/credentials/export',
      payload,
      withResponseMetadata({ responseType: 'blob' }),
    )
    const requested = Math.max(0, Number(response.headers['x-export-requested'] || 0))
    const exported = Math.max(0, Number(response.headers['x-exported'] || 0))
    const skipped = Math.max(0, Number(response.headers['x-skipped'] || requested - exported))
    return {
      blob: response.data,
      filename: filenameFromDisposition(response.headers['content-disposition'], fallbackFilename),
      requested,
      exported,
      skipped,
    }
  },
}

export type CredentialRefreshMode = 'session' | 'all'

export interface CredentialRefreshLogEntry {
  time: string
  level: string
  msg: string
}

export interface CredentialRefreshItemResult {
  id: string
  email: string
  status: 'success' | 'failed' | 'skipped'
  message: string
  account_action: string
  account_id: string
  mode: string
  at_expires_at: number | null
  at_expires_at_iso: string | null
  at_expires_in_seconds: number | null
  duration_ms?: number
  logs?: CredentialRefreshLogEntry[]
}

export interface CredentialRefreshSummary {
  ok: boolean
  trigger: string
  mode: string
  auto_create: boolean
  concurrency: number
  requested: number
  success: number
  failed: number
  skipped: number
  started_at: string
  finished_at: string
  duration_ms: number
  status?: string
  message?: string
  skipped_cooldown?: number
  threshold_minutes?: number
}

export interface CredentialRefreshBatchResponse extends CredentialRefreshSummary {
  results: CredentialRefreshItemResult[]
  results_truncated?: number
}

export interface CredentialRefreshOneResponse {
  item: CredentialRefreshItemResult
  summary: CredentialRefreshSummary
}

export interface CredentialRefreshSettings {
  enabled: boolean
  interval_minutes: number
  threshold_minutes: number
  concurrency: number
  auto_create: boolean
  mode: CredentialRefreshMode
}

export interface CredentialRefreshSettingsPatch {
  enabled?: boolean
  interval_minutes?: number
  threshold_minutes?: number
  concurrency?: number
  auto_create?: boolean
  mode?: CredentialRefreshMode
}

export interface CredentialRefreshRuntimeStatus {
  settings: CredentialRefreshSettings
  bridge: {
    reachable: boolean
    ready: boolean
    url: string
    service?: string
    error?: string
  }
  scheduler: {
    running: boolean
    next_run_at: string | null
    last_run: (CredentialRefreshSummary & { recorded_at?: string; results?: CredentialRefreshItemResult[] }) | null
  }
}

export interface CredentialRefreshPayload {
  scope?: CredentialExportScope
  ids?: string[]
  mode?: CredentialRefreshMode
  auto_create?: boolean
  concurrency?: number
  keyword?: string
  pool_status?: CredentialPoolStatusFilter
  status?: CredentialAccountStatusFilter
  at_expiry?: CredentialExpiryFilter
  at_expiry_minutes?: number
}

const LONG_REFRESH_TIMEOUT_MS = 60 * 60 * 1000

export const credentialRefreshApi = {
  refreshOne: (credentialId: string, payload: { mode?: CredentialRefreshMode; auto_create?: boolean } = {}) =>
    apiClient.post<typeof payload, CredentialRefreshOneResponse>(
      `/api/credentials/${encodeURIComponent(credentialId)}/refresh-at`,
      payload,
      { timeout: LONG_REFRESH_TIMEOUT_MS },
    ),

  refreshMany: (payload: CredentialRefreshPayload) =>
    apiClient.post<CredentialRefreshPayload, CredentialRefreshBatchResponse>(
      '/api/credentials/refresh-at',
      payload,
      { timeout: LONG_REFRESH_TIMEOUT_MS },
    ),

  getRefreshSettings: () =>
    apiClient.get<never, CredentialRefreshRuntimeStatus>('/api/credentials/refresh-settings'),

  updateRefreshSettings: (patch: CredentialRefreshSettingsPatch) =>
    apiClient.post<CredentialRefreshSettingsPatch, CredentialRefreshRuntimeStatus>(
      '/api/credentials/refresh-settings',
      patch,
    ),

  runRefreshScheduler: (force = true) =>
    apiClient.post<never, CredentialRefreshBatchResponse>(
      '/api/credentials/refresh-scheduler/run',
      undefined,
      { params: { force }, timeout: LONG_REFRESH_TIMEOUT_MS },
    ),
}
