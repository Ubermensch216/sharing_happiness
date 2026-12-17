export type TypeCode = string

export interface Violation { code: string; message: string; overridable: boolean }
export interface Chip { key: string; label: string; points: number }

export interface ResourceCardData {
  id: number; type: TypeCode; type_icon: string; category: string; category_label: string; description: string; color: string
  donor: { id: number; name: string; district: string } | null
  unit_price: number; qty_total: number; qty_allocated: number; qty_drafted: number; qty_remaining: number; qty_free: number
  expires_at: string | null; expiry_days: number | null; expiring_soon: boolean; expired: boolean
  version: number; ai_status: string; ai_category: string; ai_category_label?: string; review_reason: string; reviewed: boolean
  /** 목록 API 전용: 기탁일, 배부완료(전달) 수량, 받은 사람 수 */
  donated_at?: string | null; qty_delivered?: number; recipients?: number
}

export interface PersonCardData {
  id: number; person_id: number; name: string; gender?: string; protection_class: string; district: string
  type: TypeCode; type_icon: string; category: string | null; detail: string; wait_days: number; status: string
  ai_status: string; ai_urgency: number | null; ai_tags: string[]; ai_summary: string; ai_needs: { type: TypeCode; category: string; item: string }[]
  review_reason: string; draft_ids: number[]
  qualifications?: string[]; qualification_class?: string
}

export interface AllocationData {
  id: number; resource_id: number | null; request_id: number | null; person_id: number; person_name: string; gender?: string
  district: string; protection_class: string; type: TypeCode; type_icon: string; category: string; description: string
  qty: number; unit_price: number; amount: number; status: string; source: 'manual' | 'ai' | 'ai_modified' | 'import'
  score: number | null; chips: Chip[]; reason_text: string; rule_override_note: string; violations: string[]
  batch_id: number | null; month: string; allocate_date: string | null
  /** 배부 일자(배부일 → 확정일 → 배분 월) */
  date?: string | null; donor_name?: string
}

export interface Board {
  month: string; today: string
  resources: ResourceCardData[]; requests: PersonCardData[]
  drafts: AllocationData[]; confirmed: AllocationData[]
  progress: { confirmed: number; drafts: number; open_requests: number; active_persons?: number; percent: number; completed_resources: number }
  settings: { max_monthly_allocations: number; cooldown_months: number; strategy: number; weights: Record<string, number> }
}

export interface Candidate {
  request_id: number | null; person_id: number; resource_id: number; eligible: boolean; overridable: boolean
  violations: Violation[]; score: number; factors: Record<string, number>; contrib: Record<string, number>
  category_match: boolean; cosine: number | null; chips: Chip[]
}

export interface GeneralPersonCardData {
  id: number
  name: string
  gender: string
  birth_date: string | null
  district: string
  protection_class: string
  qualifications: string[]
  qualification_class: string
  household_size: number | null
  disability_type: string
  disability_grade: string
  medical_aid: string
  household_note: string
  open_request_count: number
  month_count: number
  count_12m: number
  amount_12m: number
  last_date: string | null
  base_score: number
  draft_ids: number[]
  candidate?: Candidate | null
}

export interface CodeTable {
  types: { code: TypeCode; name: string; short?: string; icon: string }[]
  categories: Record<string, { code: string; label: string }[]>
  protection_classes: string[]
  districts: string[]
  genders?: string[]
  vulnerability_tags: string[]
  /** 자격분류(수급자/차상위) → 자격명 */
  qualifications?: Record<string, string[]>
  disability_types?: string[]
  disability_grades?: string[]
}

export interface Settings {
  cooldown_months: number; cooldown_by_type: Record<string, number>; max_monthly_allocations: number
  weights: Record<string, number>; strategy: number; min_auto_score: number; expiry_soon_days: number; stale_stock_days: number
  mask_rrn: boolean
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
  /** 대상자 명부 항목. 주민등록번호는 서버가 뒷자리를 가린 값만 준다. */
  rrn_display?: string; has_rrn?: boolean
  /** qualification 은 ', ' 로 이은 표시용 문자열, qualifications 가 원본 목록. qualification_class 는 서버가 자동 결정 */
  qualification?: string; qualifications?: string[]; qualification_class?: string; household_size?: number | null
  head_name?: string; head_rrn_display?: string; relation_to_head?: string; address?: string; medical_aid?: string
  disability_type?: string; disability_grade?: string; mobile?: string; held_qualifications?: string
  /** '' = 지원 대상, 'dropped' = 명단 제외(자원 연계 제외) */
  roster_status?: string; dropped_at?: string | null; dropped_reason?: string
  /** 목록 API 전용: 최근 배부 1건과 전체 배부 건수(확정·배부완료) */
  last_allocation?: { date: string | null; description: string; qty: number; type: TypeCode } | null; allocation_count?: number
  /** 가구원이면 true. 대상자는 가구주('본인')뿐이고 가구원은 가구주 아래에 종속된다. */
  is_member?: boolean
  /** 대상자 목록에서 가구주 행 아래에 보여 줄 가구원 */
  members?: HouseholdMemberBrief[]
  /** 가구원 상세 조회 시 소속 가구주 요약 */
  head?: HouseholdMemberBrief | null
}

export interface HouseholdMemberBrief {
  id: number; name: string; relation_to_head: string; gender: string; birth_date: string | null
  rrn_display: string; qualification: string; roster_status: string
  protection_class?: string; qualifications?: string[]; qualification_class?: string; medical_aid?: string
  disability_type?: string; disability_grade?: string; mobile?: string; phone?: string
}

export interface HouseholdMember {
  id: number; name: string; relation_to_head: string; gender: string; birth_date: string | null; is_self: boolean
  is_head?: boolean
  rrn_display?: string; qualification?: string; disability_type?: string; disability_grade?: string
  mobile?: string; phone?: string; roster_status?: string
}

export interface PersonCooldown {
  type: TypeCode; type_name: string; last_date: string; available_from: string; months_left: number
}

export interface PersonSummary {
  person: PersonItem
  household?: HouseholdMember[]
  /** 조회한 사람이 가구원이면 그 가구주의 id(요청·배부·한도는 가구주 기준) */
  head_id?: number | null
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
