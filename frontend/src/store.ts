import { create } from 'zustand'
import type { TypeCode } from './types'

type Theme = 'light' | 'dark'
export type Page = 'dashboard' | 'intake' | 'board' | 'allocations' | 'persons' | 'resources' | 'import' | 'review' | 'settings'
export type IntakeTab = 'new' | 'requests'
export interface RegistryFilter { q?: string; status?: string; month?: string; type?: TypeCode | ''; onlyFree?: boolean; editPersonId?: number; editResourceId?: number }
export interface IntakePersonSeed { id: number; name: string; gender?: string; district: string; protection_class: string; birth_date?: string | null; phone?: string; household_note?: string }
export interface Toast { id: number; kind: 'info' | 'ok' | 'error'; text: string }

const read = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) as T : d } catch { return d } }
const write = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* 저장 불가 환경 */ } }

interface UiState {
  page: Page
  intakeTab: IntakeTab         // '지원 상담' 화면의 현재 탭 (다른 화면에서 요청 내역으로 바로 이동할 수 있게 전역 상태로 둔다)
  importFrom: Page             // 엑셀 가져오기를 연 화면 (돌아갈 곳이자 주 메뉴에서 활성으로 표시할 항목)
  registryFilter: RegistryFilter | null
  intakePerson: IntakePersonSeed | null  // '지원 상담' 메인 화면으로 이동 시 미리 선택할 대상자
  month: string
  theme: Theme
  fontScale: 0 | 1 | 2
  celebrate: boolean
  filterType: TypeCode | ''
  filterProtection: string
  filterTag: string
  filterText: string
  sortBy: 'auto' | 'fit' | 'wait' | 'name'
  selectedResource: number | null
  focusRequest: number | null
  accepted: number[]           // 사용자가 수락한 AI 제안 초안 id
  strategy: number
  toasts: Toast[]
  set: (p: Partial<UiState>) => void
  openImport: () => void
  toast: (kind: Toast['kind'], text: string) => void
  dismissToast: (id: number) => void
  accept: (ids: number[]) => void
  unaccept: (ids: number[]) => void
}

let toastId = 1
/** 이번 달(YYYY-MM, 컴퓨터 현지 시각 기준). 배분·한도 계산은 항상 이번 달로 한다. */
export const thisMonth = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

export const useUi = create<UiState>((set, get) => ({
  page: 'board',
  intakeTab: 'new',
  importFrom: 'persons',
  registryFilter: null,
  intakePerson: null,
  month: thisMonth(),
  theme: read<Theme>('theme', matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  fontScale: read<0 | 1 | 2>('fontScale', 1),
  celebrate: read('celebrate', true),
  filterType: '', filterProtection: '', filterTag: '', filterText: '',
  sortBy: 'auto',
  selectedResource: null, focusRequest: null,
  accepted: [],
  strategy: 0.5,
  toasts: [],
  set: (p) => {
    set(p)
    const s = get()
    if ('theme' in p) write('theme', s.theme)
    if ('fontScale' in p) write('fontScale', s.fontScale)
    if ('celebrate' in p) write('celebrate', s.celebrate)
  },
  openImport: () => set(s => ({ page: 'import', importFrom: s.page === 'import' ? s.importFrom : s.page, registryFilter: null })),
  toast: (kind, text) => {
    const id = toastId++
    set(s => ({ toasts: [...s.toasts.slice(-3), { id, kind, text }] }))
    setTimeout(() => get().dismissToast(id), kind === 'error' ? 7000 : 3500)
  },
  dismissToast: (id) => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })),
  accept: (ids) => set(s => ({ accepted: Array.from(new Set([...s.accepted, ...ids])) })),
  unaccept: (ids) => set(s => ({ accepted: s.accepted.filter(i => !ids.includes(i)) })),
}))
