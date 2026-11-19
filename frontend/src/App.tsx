import { Suspense, lazy, useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import { useUi, type Page } from './store'
import { useServerEvents } from './lib/sse'
import { Toasts } from './components/Toasts'
import { CommandPalette } from './components/CommandPalette'
import { ErrorBoundary } from './components/ErrorBoundary'
import type { AiStatus, Board } from './types'

const BoardPage = lazy(() => import('./features/board/BoardPage'))
const IntakePage = lazy(() => import('./features/intake/IntakePage'))
const ReviewPage = lazy(() => import('./features/review/ReviewPage'))
const DashboardPage = lazy(() => import('./features/dashboard/DashboardPage'))
const ManagePage = lazy(() => import('./features/manage/ManagePage'))
const SettingsPage = lazy(() => import('./features/settings/SettingsPage'))

const NAV: [Page, string][] = [['board', '🎯 매칭 보드'], ['intake', '📝 빠른 등록'], ['review', '🔎 AI 검토함'], ['dashboard', '📊 현황'], ['manage', '🗂 관리'], ['settings', '⚙ 설정']]

function Ring({ percent }: { percent: number }) {
  const r = 15, c = 2 * Math.PI * r
  return (
    <svg width="40" height="40" viewBox="0 0 40 40" role="img" aria-label={`이번 달 진행률 ${Math.round(percent)}퍼센트`}>
      <circle cx="20" cy="20" r={r} fill="none" stroke="var(--line)" strokeWidth="5" />
      <circle cx="20" cy="20" r={r} fill="none" stroke="var(--sage)" strokeWidth="5" strokeLinecap="round" strokeDasharray={c}
        strokeDashoffset={c * (1 - Math.min(100, percent) / 100)} transform="rotate(-90 20 20)" style={{ transition: 'stroke-dashoffset .6s' }} />
      <text x="20" y="24" textAnchor="middle" fontSize="11" fontWeight="700" fill="var(--text)">{Math.round(percent)}</text>
    </svg>
  )
}

function Confetti() {
  const colors = ['#c8472f', '#4f7d59', '#d9a12a', '#1d5fa8', '#6d3fb0']
  return <div className="confetti" aria-hidden>{Array.from({ length: 60 }, (_, i) => <i key={i} style={{ left: `${(i * 37) % 100}%`, background: colors[i % 5], animationDelay: `${(i % 12) * 80}ms` }} />)}</div>
}

export default function App() {
  const ui = useUi()
  useServerEvents()
  const board = useQuery({ queryKey: ['board', ui.month], queryFn: () => api.get<Board>(`/api/board?month=${ui.month}`) })
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<AiStatus>('/api/ai/status'), refetchInterval: 10000 })
  const queue = useQuery({ queryKey: ['ai-queue'], queryFn: () => Promise.resolve(null as any), enabled: false, initialData: ai.data?.queue })
  const review = useQuery({ queryKey: ['review'], queryFn: () => api.get<{ count: number }>('/api/review') })
  const [party, setParty] = useState(false)

  useEffect(() => { document.documentElement.dataset.theme = ui.theme }, [ui.theme])
  useEffect(() => { document.documentElement.dataset.scale = String(ui.fontScale) }, [ui.fontScale])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); ui.set({ paletteOpen: true }) } }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [ui])

  const pct = board.data?.progress.percent ?? 0
  const done = !!board.data && board.data.progress.open_requests === 0 && board.data.progress.confirmed > 0
  useEffect(() => {
    if (done && ui.celebrate && !sessionStorage.getItem(`party-${ui.month}`)) {
      try { sessionStorage.setItem(`party-${ui.month}`, '1') } catch { /* 무시 */ }
      setParty(true); const t = setTimeout(() => setParty(false), 3000); return () => clearTimeout(t)
    }
  }, [done, ui.celebrate, ui.month])

  const q = queue.data as { waiting: number; running: string | null } | null | undefined
  const busyAi = !!q && (q.waiting > 0 || !!q.running)
  const aiPill = !ai.data ? '…' : !ai.data.enabled ? 'AI 꺼짐' : ai.data.available ? (busyAi ? `AI 분석 중 ${q!.waiting + 1}` : 'AI 준비됨') : 'AI 쉬는 중'
  const aiColor = ai.data?.available ? 'var(--sage)' : 'var(--muted)'

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b backdrop-blur" style={{ background: 'color-mix(in srgb, var(--bg) 88%, transparent)', borderColor: 'var(--line)' }}>
        <div className="mx-auto flex max-w-[1800px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2">
          <h1 className="text-lg font-extrabold tracking-tight">🌱 행복나눔</h1>
          <input type="month" className="input !min-h-9 w-40" aria-label="배분 월" value={ui.month} onChange={e => e.target.value && ui.set({ month: e.target.value })} />
          <nav className="flex flex-wrap gap-1" aria-label="주 메뉴">
            {NAV.map(([k, l]) => (
              <button key={k} aria-current={ui.page === k ? 'page' : undefined} onClick={() => ui.set({ page: k })} className="btn btn-sm" style={ui.page === k ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}>
                {l}{k === 'review' && !!review.data?.count && <span className="chip ml-1" style={{ background: 'var(--accent)', color: 'var(--accent-fg)', borderColor: 'transparent' }}>{review.data.count}</span>}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <button className="btn btn-sm" onClick={() => ui.set({ paletteOpen: true })} aria-label="명령창 열기 (Ctrl+K)">🔍 <span className="hidden sm:inline">무엇을 도와드릴까요?</span> <kbd className="chip">Ctrl+K</kbd></button>
            <span className="chip" style={{ color: aiColor }} title="모든 추론은 이 PC의 Ollama에서만 수행됩니다">● {aiPill}</span>
            <Ring percent={pct} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1800px] px-4 py-4">
        <ErrorBoundary resetKey={ui.page}>
          <Suspense fallback={<p role="status" className="p-8 text-center">불러오는 중…</p>}>
            {ui.page === 'board' && <BoardPage />}
            {ui.page === 'intake' && <IntakePage />}
            {ui.page === 'review' && <ReviewPage />}
            {ui.page === 'dashboard' && <DashboardPage />}
            {ui.page === 'manage' && <ManagePage />}
            {ui.page === 'settings' && <SettingsPage />}
          </Suspense>
        </ErrorBoundary>
      </main>
      <CommandPalette />
      <Toasts />
      {party && <Confetti />}
    </div>
  )
}
