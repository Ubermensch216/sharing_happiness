import { useState } from 'react'
import { Icon, SlidersHorizontal, Database, Server, Download, type LucideIcon } from '../../components/icons'
import { CatalogPanel } from './CatalogPanel'
import { RulesPanel } from './RulesPanel'
import { SystemPanel } from './SystemPanel'
import { UpdatePanel } from './UpdatePanel'

type Tab = 'rules' | 'data' | 'system' | 'update'
const MENUS: { key: Tab; label: string; desc: string; icon: LucideIcon }[] = [
  { key: 'rules', label: '매칭 기준', desc: '점수 가중치 · 배분 규칙', icon: SlidersHorizontal },
  { key: 'data', label: '기준 정보', desc: '자원 유형 · 보호구분 · 행정동', icon: Database },
  { key: 'system', label: '시스템', desc: '기관 · 화면 · AI · 백업 · 로그', icon: Server },
  { key: 'update', label: '업데이트', desc: '새 버전 확인 · 적용', icon: Download },
]

export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>(() => {
    try { const t = sessionStorage.getItem('settings-tab'); if (MENUS.some(m => m.key === t)) return t as Tab } catch { /* 기본값 */ }
    return 'rules'
  })
  const pick = (t: Tab) => { setTab(t); try { sessionStorage.setItem('settings-tab', t) } catch { /* 무시 */ } }
  return (
    <div className="grid gap-4 lg:grid-cols-[14.5rem_minmax(0,1fr)] lg:items-start">
      <nav aria-label="설정 메뉴" className="flex gap-2 overflow-x-auto pb-1 lg:sticky lg:top-0 lg:flex-col lg:overflow-visible lg:pb-0">
        {MENUS.map(m => {
          const on = tab === m.key
          return (
            <button key={m.key} type="button" aria-current={on ? 'page' : undefined} onClick={() => pick(m.key)}
              className="flex min-w-44 items-start gap-2.5 rounded-xl border p-3 text-left transition-colors lg:min-w-0"
              style={on ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : { background: 'var(--surface)', borderColor: 'var(--line)' }}>
              <Icon as={m.icon} size={18} className="mt-0.5" />
              <span className="min-w-0"><b className="block text-sm">{m.label}</b><span className="block text-xs" style={{ opacity: .7 }}>{m.desc}</span></span>
            </button>
          )
        })}
      </nav>
      <div className="min-w-0">
        {tab === 'rules' && <RulesPanel />}
        {tab === 'data' && <CatalogPanel />}
        {tab === 'system' && <SystemPanel />}
        {tab === 'update' && <UpdatePanel />}
      </div>
    </div>
  )
}
