import { Suspense, lazy, useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import { useUi, type Page } from './store'
import { useServerEvents } from './lib/sse'
import { Toasts } from './components/Toasts'
import { logout } from './features/auth/AuthGate'
import { CommandPalette } from './components/CommandPalette'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Icon, Bot, Leaf, Search, Settings } from './components/icons'
import type { AiStatus, Board, Branding } from './types'

const BoardPage = lazy(() => import('./features/board/BoardPage'))
const IntakeSection = lazy(() => import('./features/intake/IntakeSection'))
const RegistryPage = lazy(() => import('./features/registry/RegistryPage'))
const ImportPage = lazy(() => import('./features/registry/ImportPage'))
const ReviewPage = lazy(() => import('./features/review/ReviewPage'))
const DashboardPage = lazy(() => import('./features/dashboard/DashboardPage'))
const SettingsPage = lazy(() => import('./features/settings/SettingsPage'))

// 주 메뉴: 보기 | 업무(접수 → 배정 → 전달) | 명부. AI 검토함과 설정은 우측 상단 버튼으로 따로 둔다.
const NAV: [Page, string][][] = [
  [['dashboard', '현황']],
  [['intake', '지원 상담'], ['board', '매칭 보드'], ['allocations', '배부 현황']],
  [['persons', '대상자'], ['resources', '자원']],
]

/** 이번 달 매칭률 원형 그래프. 글자·트랙은 currentColor 를 따라 선택된(반전된) 메뉴 버튼 위에서도 보인다. */
function Ring({ percent, size = 30, onDark = false }: { percent: number; size?: number; onDark?: boolean }) {
  const r = 15, c = 2 * Math.PI * r
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" role="img" aria-label={`이번 달 매칭률 ${Math.round(percent)}퍼센트`} className="shrink-0">
      <circle cx="20" cy="20" r={r} fill="none" stroke="currentColor" strokeOpacity=".22" strokeWidth="5" />
      <circle cx="20" cy="20" r={r} fill="none" stroke={onDark ? 'currentColor' : 'var(--sage)'} strokeWidth="5" strokeLinecap="round" strokeDasharray={c}
        strokeDashoffset={c * (1 - Math.min(100, percent) / 100)} transform="rotate(-90 20 20)" style={{ transition: 'stroke-dashoffset .6s' }} />
      <text x="20" y="25" textAnchor="middle" fontSize="14" fontWeight="700" fill="currentColor">{Math.round(percent)}</text>
    </svg>
  )
}

function Confetti() {
  const colors = ['#c8472f', '#4f7d59', '#9dbfa5', '#e7a898']   // 팔레트(테라코타·세이지)의 진한/옅은 톤만 사용
  return <div className="confetti" aria-hidden>{Array.from({ length: 60 }, (_, i) => <i key={i} style={{ left: `${(i * 37) % 100}%`, background: colors[i % colors.length], animationDelay: `${(i % 12) * 80}ms` }} />)}</div>
}

export default function App() {
  const ui = useUi()
  useServerEvents()
  const board = useQuery({ queryKey: ['board', ui.month], queryFn: () => api.get<Board>(`/api/board?month=${ui.month}`) })
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<AiStatus>('/api/ai/status'), refetchInterval: 10000 })
  const queue = useQuery({ queryKey: ['ai-queue'], queryFn: () => Promise.resolve(null as any), enabled: false, initialData: ai.data?.queue })
  const review = useQuery({ queryKey: ['review'], queryFn: () => api.get<{ count: number }>('/api/review') })
  const branding = useQuery({ queryKey: ['branding'], queryFn: () => api.get<Branding>('/api/branding'), staleTime: Infinity }).data
  const [party, setParty] = useState(false)
  const [logoBroken, setLogoBroken] = useState<string | null>(null)   // 불러오지 못한 아이콘 주소(깨진 이미지 대신 기본 아이콘)
  const orgName = branding?.org_name ?? ''
  const logoUrl = branding?.logo_url && branding.logo_url !== logoBroken ? branding.logo_url : null
  useEffect(() => { document.title = orgName ? `행복나눔 매칭 · ${orgName}` : '행복나눔 매칭' }, [orgName])

  useEffect(() => { document.documentElement.dataset.theme = ui.theme }, [ui.theme])
  useEffect(() => { document.documentElement.dataset.scale = String(ui.fontScale) }, [ui.fontScale])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); ui.set({ paletteOpen: true }) } }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [ui])

  const pct = board.data?.progress.percent ?? 0
  const activeNav = ui.page === 'import' ? ui.importFrom : ui.page
  const reviewCount = review.data?.count ?? 0
  const done = !!board.data && board.data.progress.open_requests === 0 && board.data.progress.confirmed > 0
  useEffect(() => {
    if (done && ui.celebrate && !sessionStorage.getItem(`party-${ui.month}`)) {
      try { sessionStorage.setItem(`party-${ui.month}`, '1') } catch { /* 무시 */ }
      setParty(true); const t = setTimeout(() => setParty(false), 3000); return () => clearTimeout(t)
    }
  }, [done, ui.celebrate, ui.month])

  const q = queue.data as { waiting: number; running: string | null } | null | undefined
  const busyAi = !!q && (q.waiting > 0 || !!q.running)
  const aiPill = !ai.data ? 'AI 상태 확인 중' : !ai.data.enabled ? 'AI 꺼짐' : ai.data.available ? (busyAi ? `AI 분석 중 ${q!.waiting + 1}` : 'AI 준비됨') : 'AI 쉬는 중'
  const aiOn = !!ai.data?.enabled && !!ai.data.available   // 불이 켜지는 조건: 사용 설정 + 지금 쓸 수 있음

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b backdrop-blur" style={{ background: 'color-mix(in srgb, var(--bg) 88%, transparent)', borderColor: 'var(--line)' }}>
        <div className="mx-auto flex max-w-[1800px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2">
          <div className="flex items-center gap-3">
            <h1 className="flex items-center gap-2.5 text-[1.6875rem] font-extrabold leading-tight tracking-tight">
              {logoUrl
                ? <img src={logoUrl} alt="" className="brand-icon h-9 w-9 rounded-xl object-contain" onError={() => setLogoBroken(logoUrl)} />
                : <span className="brand-icon grid h-9 w-9 place-items-center rounded-xl" style={{ background: 'var(--sage)', color: '#fff' }}><Icon as={Leaf} size={22} /></span>}
              <span className="brand-name">행복나눔</span>
            </h1>
            {orgName && <span className="org-name" title="이 시스템을 사용하는 기관">{orgName}</span>}
            <span className={`ai-light ${aiOn ? 'on' : ''} ${aiOn && busyAi ? 'busy' : ''}`} role="img" aria-label={aiPill}
              title={`${aiPill} — 모든 추론은 이 PC의 Ollama에서만 수행됩니다`}>AI</span>
          </div>
          <nav className="main-nav" aria-label="주 메뉴">
            {NAV.map((group, i) => (
              <div key={i} className="nav-group">
                {group.map(([k, l]) => {
                  const active = activeNav === k
                  return (
                    <button key={k} aria-current={active ? 'page' : undefined} className="btn btn-sm"
                      onClick={() => ui.set(k === 'intake' ? { page: k, intakeTab: 'new', registryFilter: null } : { page: k, registryFilter: null })}
                      style={active ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}>
                      {l}
                      {k === 'dashboard' && <Ring percent={pct} onDark={active} />}
                    </button>
                  )
                })}
              </div>
            ))}
          </nav>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-2">
            <input type="month" className="month-picker" aria-label="배분 월 선택" title="클릭해서 다른 달을 선택" value={ui.month}
              onClick={e => { try { e.currentTarget.showPicker?.() } catch { /* 사용자 동작이 아니면 무시 */ } }}
              onChange={e => e.target.value && ui.set({ month: e.target.value })} />
            <button className="btn btn-sm" onClick={() => ui.set({ paletteOpen: true })} aria-label="명령창 열기 (Ctrl+K)"><Icon as={Search} size={16} /><span className="hidden sm:inline">무엇을 도와드릴까요?</span> <kbd className="chip">Ctrl+K</kbd></button>
            <button className="btn btn-sm" onClick={() => logout()} title="로그아웃하고 로그인 화면으로 돌아갑니다">잠그기</button>
            <button className="btn btn-sm" title="AI 검토함" aria-label={reviewCount ? `AI 검토함, 검토할 항목 ${reviewCount}건` : 'AI 검토함'}
              aria-current={ui.page === 'review' ? 'page' : undefined} onClick={() => ui.set({ page: 'review' })}
              style={ui.page === 'review' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}>
              <Icon as={Bot} size={18} /><span className="hidden sm:inline">AI 검토</span>
              {reviewCount > 0 && <span className="chip" style={{ background: 'var(--accent)', color: 'var(--accent-fg)', borderColor: 'transparent' }}>{reviewCount}</span>}
            </button>
            <button className="btn btn-sm !w-9 !p-0" aria-label="설정" title="설정" aria-current={ui.page === 'settings' ? 'page' : undefined} onClick={() => ui.set({ page: 'settings' })}
              style={ui.page === 'settings' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}><Icon as={Settings} size={18} /></button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1800px] px-4 py-4">
        <ErrorBoundary resetKey={ui.page}>
          <Suspense fallback={
            <div role="status" aria-busy="true" aria-label="화면을 불러오는 중" className="space-y-3">
              <div className="skeleton h-10 w-1/3" />
              <div className="grid gap-3 md:grid-cols-3">{[0, 1, 2].map(i => <div key={i} className="skeleton h-40" />)}</div>
            </div>
          }>
            {ui.page === 'intake' && <IntakeSection />}
            {ui.page === 'board' && <BoardPage />}
            {(ui.page === 'allocations' || ui.page === 'persons' || ui.page === 'resources') && <RegistryPage key={ui.page} kind={ui.page} />}
            {ui.page === 'import' && <ImportPage />}
            {ui.page === 'review' && <ReviewPage />}
            {ui.page === 'dashboard' && <DashboardPage />}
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
