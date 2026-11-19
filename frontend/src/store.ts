import { create } from 'zustand'
import type { TypeCode } from './types'

type Theme = 'light' | 'dark'
export type Page = 'board' | 'intake' | 'review' | 'dashboard' | 'manage' | 'settings'
export interface Toast { id: number; kind: 'info' | 'ok' | 'error'; text: string }

const read = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) as T : d } catch { return d } }
const write = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* 저장 불가 환경 */ } }

interface UiState {
  page: Page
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
  paletteOpen: boolean
  set: (p: Partial<UiState>) => void
  toast: (kind: Toast['kind'], text: string) => void
  dismissToast: (id: number) => void
  accept: (ids: number[]) => void
  unaccept: (ids: number[]) => void
}

let toastId = 1
const thisMonth = () => new Date().toISOString().slice(0, 7)

export const useUi = create<UiState>((set, get) => ({
  page: 'board',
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
  paletteOpen: false,
  set: (p) => {
    set(p)
    const s = get()
    if ('theme' in p) write('theme', s.theme)
    if ('fontScale' in p) write('fontScale', s.fontScale)
    if ('celebrate' in p) write('celebrate', s.celebrate)
  },
  toast: (kind, text) => {
    const id = toastId++
    set(s => ({ toasts: [...s.toasts.slice(-3), { id, kind, text }] }))
    setTimeout(() => get().dismissToast(id), kind === 'error' ? 7000 : 3500)
  },
  dismissToast: (id) => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })),
  accept: (ids) => set(s => ({ accepted: Array.from(new Set([...s.accepted, ...ids])) })),
  unaccept: (ids) => set(s => ({ accepted: s.accepted.filter(i => !ids.includes(i)) })),
}))
