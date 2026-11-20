export type TypeCode = string

export interface Violation { code: string; message: string; overridable: boolean }
export interface Chip { key: string; label: string; points: number }

export interface ResourceCardData {
  id: number; type: TypeCode; type_icon: string; category: string; category_label: string; description: string; color: string
  donor: { id: number; name: string; district: string } | null
  unit_price: number; qty_total: number; qty_allocated: number; qty_drafted: number; qty_remaining: number; qty_free: number
  expires_at: string | null; expiry_days: number | null; expiring_soon: boolean; expired: boolean
  version: number; ai_status: string; ai_category: string; ai_category_label?: string; review_reason: string; reviewed: boolean
}

export interface PersonCardData {
  id: number; person_id: number; name: string; gender?: string; protection_class: string; district: string
  type: TypeCode; type_icon: string; category: string | null; detail: string; wait_days: number; status: string
  ai_status: string; ai_urgency: number | null; ai_tags: string[]; ai_summary: string; ai_needs: { type: TypeCode; category: string; item: string }[]
  review_reason: string; draft_ids: number[]
}

export interface AllocationData {
  id: number; resource_id: number | null; request_id: number | null; person_id: number; person_name: string; gender?: string
  district: string; protection_class: string; type: TypeCode; type_icon: string; category: string; description: string
  qty: number; unit_price: number; amount: number; status: string; source: 'manual' | 'ai' | 'ai_modified' | 'import'
  score: number | null; chips: Chip[]; reason_text: string; rule_override_note: string; violations: string[]
  batch_id: number | null; month: string; allocate_date: string | null
}

export interface Board {
  month: string; today: string
  resources: ResourceCardData[]; requests: PersonCardData[]
  drafts: AllocationData[]; confirmed: AllocationData[]
  progress: { confirmed: number; drafts: number; open_requests: number; percent: number; completed_resources: number }
  settings: { max_monthly_allocations: number; cooldown_months: number; strategy: number; weights: Record<string, number> }
}

export interface Candidate {
  request_id: number; person_id: number; resource_id: number; eligible: boolean; overridable: boolean
  violations: Violation[]; score: number; factors: Record<string, number>; contrib: Record<string, number>
  category_match: boolean; cosine: number | null; chips: Chip[]
}

export interface CodeTable {
  types: { code: TypeCode; name: string; short?: string; icon: string }[]
  categories: Record<string, { code: string; label: string }[]>
  protection_classes: string[]
  districts: string[]
  genders?: string[]
  vulnerability_tags: string[]
}

export interface Settings {
  cooldown_months: number; cooldown_by_type: Record<string, number>; max_monthly_allocations: number
  weights: Record<string, number>; strategy: number; min_auto_score: number; expiry_soon_days: number
  district_adjacency: string[][]; backup_keep: number
}

/** 헤더에 표시하는 기관 정보 (설정 메뉴에서 등록) */
export interface Branding { org_name: string; logo_url: string | null }

export interface AiStatus {
  enabled: boolean; available: boolean; embed_available: boolean
  ollama: { ok: boolean; llm_ready?: boolean; embed_ready?: boolean }
  queue: { total: number; done: number; failed: number; waiting: number; running: string | null } | null
}

export interface Page<T> { total: number; page: number; size: number; items: T[] }

export interface PersonItem {
  id: number; name: string; gender: string; protection_class: string; district: string
  birth_year: number | null; birth_date: string | null; phone: string; household_note: string; history_only: boolean
}

export interface PersonCooldown {
  type: TypeCode; type_name: string; last_date: string; available_from: string; months_left: number
}

export interface PersonSummary {
  person: PersonItem
  month: string
  month_count: number
  max_monthly_allocations: number
  cooldowns: PersonCooldown[]
  stats_12m: { count: number; amount: number }
  open_requests: (PersonCardData & { requested_at?: string | null })[]
  recent_allocations: AllocationData[]
}

export interface RequestAiPreview {
  source: string; type: TypeCode; category: string
  needs: { type: TypeCode; category: string; item: string }[]
  urgency: number; tags: string[]; summary: string; confidence: number
}

export interface MatchPreviewItem {
  resource: ResourceCardData
  eligible: boolean
  overridable: boolean
  violations: Violation[]
  score: number
  factors: Record<string, number>
  contrib: Record<string, number>
  category_match: boolean
  cosine: number | null
  chips: Chip[]
}

export interface MatchPreviewResponse {
  month: string
  mode?: 'browse' | 'match'
  matched_types: TypeCode[]
  summary: { eligible: number; overridable: number; total: number }
  items: MatchPreviewItem[]
}
