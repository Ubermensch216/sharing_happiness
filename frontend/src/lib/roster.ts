import { ApiError, api } from '../api'
import type { CodeTable, HouseholdMember, HouseholdMemberBrief, PersonItem, PersonSummary } from '../types'

/** 서버 코드표가 오기 전·구버전 서버용 기본 코드값(backend/app/codes.py 와 같은 값). */
export const DEFAULT_QUALIFICATIONS: Record<string, string[]> = {
  수급자: ['기초생계급여', '기초의료급여', '기초주거급여', '기초교육급여'],
  차상위: ['모자가족', '부자가족', '조손가족', '차상위장애인', '차상위본인부담경감대상자', '차상위계층 확인'],
}
export const DEFAULT_DISABILITY_TYPES = [
  '지체장애', '뇌병변장애', '시각장애', '청각장애', '언어장애', '지적장애', '자폐성장애', '정신장애',
  '신장장애', '심장장애', '호흡기장애', '간장애', '안면장애', '장루·요루장애', '뇌전증장애',
]
export const DEFAULT_DISABILITY_GRADES = ['심한장애', '심하지 않은 장애']
/** 자격분류 → 기본 보호구분 */
const CLASS_PROTECTION: Record<string, string> = { 수급자: '기초수급', 차상위: '차상위' }

export function rosterCodes(codes?: CodeTable) {
  return {
    qualifications: codes?.qualifications ?? DEFAULT_QUALIFICATIONS,
    disabilityTypes: codes?.disability_types ?? DEFAULT_DISABILITY_TYPES,
    disabilityGrades: codes?.disability_grades ?? DEFAULT_DISABILITY_GRADES,
  }
}

/** 자격명 목록 → 자격분류. 코드표에서 앞에 있는 분류(수급자)가 우선, 해당 없으면 ''. 서버가 최종 결정한다. */
export function qualificationClass(names: string[], qualifications: Record<string, string[]> = DEFAULT_QUALIFICATIONS): string {
  const have = new Set(names.map(n => n.replace(/\s+/g, '')))
  for (const [cls, list] of Object.entries(qualifications)) {
    if (list.some(x => have.has(x.replace(/\s+/g, '')))) return cls
  }
  return ''
}

/** 자격분류가 정해지면 보호구분은 그 값을 따른다(보호구분 목록에 있을 때). 없으면 null. */
export function protectionForQualification(names: string[], protectionClasses: string[], qualifications?: Record<string, string[]>): string | null {
  const cls = qualificationClass(names, qualifications)
  if (!cls) return null
  const want = CLASS_PROTECTION[cls]
  if (want && protectionClasses.includes(want)) return want
  return protectionClasses.includes(cls) ? cls : null
}

export interface RosterFormValues {
  rrn: string            // 새로 입력할 때만 채운다(비우면 기존 값 유지)
  head_rrn: string
  qualifications: string[]
  household_size: string
  head_name: string
  relation_to_head: string
  address: string
  medical_aid: string
  disability_type: string
  disability_grade: string
  mobile: string
  held_qualifications: string
}

export function normalizeMedicalAid(raw?: string | null): string {
  const s = (raw ?? '').replace(/\s+/g, '')
  if (!s || ['없음', '해당없음', '미해당', '비대상', '-'].includes(s)) return ''
  const m = /^(?:(?:기초)?의료(?:급여)?|제)?\(?([12])종?\)?$/.exec(s)
  return m ? `${m[1]}종` : (raw ?? '').trim()
}

export function rosterFormFrom(p: Partial<PersonItem>): RosterFormValues {
  return {
    rrn: '', head_rrn: '',
    qualifications: [...(p.qualifications ?? [])], household_size: p.household_size ? String(p.household_size) : '',
    head_name: p.head_name ?? '', relation_to_head: p.relation_to_head ?? '', address: p.address ?? '',
    medical_aid: normalizeMedicalAid(p.medical_aid), disability_type: p.disability_type ?? '', disability_grade: p.disability_grade ?? '',
    mobile: p.mobile ?? '', held_qualifications: p.held_qualifications ?? '',
  }
}

/** API 로 보낼 명부 항목. 주민번호 칸이 비어 있으면 보내지 않아 기존 값을 그대로 둔다. */
export function rosterBody(f: RosterFormValues): Record<string, string | string[] | number | null> {
  const body: Record<string, string | string[] | number | null> = {
    qualifications: f.qualifications, household_size: f.household_size.trim() ? Number(f.household_size) : null,
    head_name: f.head_name.trim(), relation_to_head: f.relation_to_head.trim(), address: f.address.trim(),
    medical_aid: f.medical_aid.trim(), disability_type: f.disability_type, disability_grade: f.disability_grade,
    mobile: f.mobile.trim(), held_qualifications: f.held_qualifications.trim(),
  }
  if (f.rrn.trim()) body.rrn = f.rrn.trim()
  if (f.head_rrn.trim()) body.head_rrn = f.head_rrn.trim()
  return body
}

/** 목록에 없는 기존 값(엑셀에서 들어온 값)도 잃지 않도록 선택지에 덧붙인다. */
export function withCurrent(options: string[], value: string): string[] {
  return value && !options.includes(value) ? [...options, value] : options
}

/** 한국 주민등록번호(앞 6자리 + 뒷자리 첫 숫자)에서 생년월일(YYYY-MM-DD)과 성별을 추출한다. */
export function parseRrn(raw?: string | null): { birthDate: string; gender: string } | null {
  const s = (raw ?? '').trim().replace(/\s+/g, '')
  const m = /^(\d{2})(\d{2})(\d{2})-?([0-9])/.exec(s)
  if (!m) return null
  const yy = Number(m[1])
  const mm = Number(m[2])
  const dd = Number(m[3])
  const g = m[4]
  const gender = '13579'.includes(g) ? '남' : '여'
  const century = '1256'.includes(g) ? 1900 : '3478'.includes(g) ? 2000 : 1800
  const year = century + yy
  if (year < 1900 || mm < 1 || mm > 12 || dd < 1 || dd > 31) return null
  const d = new Date(year, mm - 1, dd)
  if (d.getFullYear() !== year || d.getMonth() !== mm - 1 || d.getDate() !== dd) return null
  const now = new Date()
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
  const birthDate = `${year}-${String(mm).padStart(2, '0')}-${String(dd).padStart(2, '0')}`
  if (birthDate > todayIso) return null
  return { birthDate, gender }
}

function toMemberBrief(m: HouseholdMember): HouseholdMemberBrief {
  return {
    id: m.id, name: m.name, relation_to_head: m.relation_to_head, gender: m.gender,
    birth_date: m.birth_date, rrn_display: m.rrn_display ?? '', qualification: m.qualification ?? '',
    roster_status: m.roster_status ?? '', disability_type: m.disability_type, disability_grade: m.disability_grade,
    mobile: m.mobile, phone: m.phone,
  }
}

/** 360도 요약 응답에서 소속 가구원 목록과 가구주 요약을 추출한다. */
export function householdFromSummary(summary: PersonSummary): {
  members: HouseholdMemberBrief[]
  head: HouseholdMemberBrief | null
} {
  const hh = summary.household ?? []
  const members = summary.person.is_member ? [] : hh.filter(m => !m.is_self && !m.is_head).map(toMemberBrief)
  const headRaw = summary.person.is_member ? hh.find(m => m.is_head && !m.is_self) : undefined
  return { members, head: headRaw ? toMemberBrief(headRaw) : null }
}

/** 대상자 단건 상세 조회. 구버전 백엔드(404)에서는 /summary 로 자동 폴백한다. */
export async function fetchPersonDetail(id: number): Promise<PersonItem> {
  try {
    return await api.get<PersonItem>(`/api/persons/${id}`)
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) {
      const summary = await api.get<PersonSummary>(`/api/persons/${id}/summary`)
      return { ...summary.person, ...householdFromSummary(summary) }
    }
    throw e
  }
}
