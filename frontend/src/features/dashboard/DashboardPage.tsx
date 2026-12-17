import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { useUi } from '../../store'
import { resourceCode } from '../../design/tokens'
import type { PersonCardData, ResourceCardData, TypeCode } from '../../types'
import { ProtChip, SectionTitle } from '../../components/ui'
import { AllotDialog } from '../registry/AllotDialog'
import { Icon, TypeIcon, ClipboardList, Hourglass, CalendarClock, TriangleAlert, ChevronRight, Inbox, PackageCheck, Receipt, Bot, ThumbsUp, ChartColumn, type LucideIcon } from '../../components/icons'

interface Dash {
  month: string; counts: { open_requests: number; resources_with_stock: number; confirmed_this_month: number; amount_this_month: number; review: number }
  by_type: { type: TypeCode; name: string; count: number; amount: number }[]
  demand_supply: { type: TypeCode; name: string; open_requests: number; stock: number }[]
  long_waiters: PersonCardData[]; expiring: ResourceCardData[]; expired_count: number
  stale: (ResourceCardData & { held_days: number; waiting: number })[]; stale_count: number; stale_days: number
  ai_acceptance: { assigned: number; kept: number; modified: number; rejected: number; acceptance_rate: number | null } | null
  briefing: { lines: string[] }
}

function Stat({ label, value, sub, onClick, hint, icon, tone }: {
  label: string; value: string | number; sub?: string; onClick?: () => void; hint?: string; icon: LucideIcon; tone?: 'warn'
}) {
  const body = (
    <>
      <div className="flex items-center gap-2">
        <span className={`stat-icon ${tone ?? ''}`}><Icon as={icon} size={17} /></span>
        <span className="text-sm font-semibold" style={{ color: 'var(--muted)' }}>{label}</span>
        {onClick && <Icon as={ChevronRight} size={18} className="stat-go ml-auto" />}
      </div>
      <div className="stat-value mt-1">{value}</div>
      <div className="min-h-[1.125rem] text-xs num" style={{ color: 'var(--muted)' }}>{sub}</div>
    </>
  )
  if (!onClick) return <div className="card stat">{body}</div>
  return <button type="button" onClick={onClick} title={hint ?? `${label} 상세 보기`} aria-label={`${label} ${value}${sub ? `, ${sub}` : ''} — ${hint ?? '상세 보기'}`} className="card stat stat-link">{body}</button>
}

/** 데이터를 불러오는 동안 실제 배치와 같은 자리를 잡아 두는 자리 표시 */
function DashboardSkeleton() {
  return (
    <div className="space-y-4" role="status" aria-busy="true" aria-label="현황을 불러오는 중">
      <div className="card space-y-2 p-4"><div className="skeleton h-5 w-40" /><div className="skeleton h-4 w-3/4" /><div className="skeleton h-4 w-2/3" /></div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {Array.from({ length: 5 }, (_, i) => <div key={i} className="card space-y-2 p-4"><div className="skeleton h-8 w-28" /><div className="skeleton h-8 w-16" /></div>)}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {Array.from({ length: 2 }, (_, i) => <div key={i} className="card space-y-3 p-4"><div className="skeleton h-5 w-40" />{Array.from({ length: 5 }, (_, j) => <div key={j} className="skeleton h-6" />)}</div>)}
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const ui = useUi()
  const [allotId, setAllotId] = useState<number | null>(null)   // 경고에서 바로 배분
  // 현황은 지난달 보고서도 볼 수 있도록 화면 안에서만 월을 고른다(배분은 늘 이번 달)
  const [viewMonth, setViewMonth] = useState(ui.month)
  const q = useQuery({ queryKey: ['dashboard', viewMonth], queryFn: () => api.get<Dash>(`/api/dashboard${qs({ month: viewMonth })}`) })
  const d = q.data
  if (!d) return <DashboardSkeleton />
  const max = Math.max(1, ...d.demand_supply.flatMap(x => [x.open_requests, x.stock]))
  return (
    <div className="space-y-4">
      <section className="card p-4" aria-label="이번 달 브리핑">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <SectionTitle icon={ClipboardList} title={viewMonth === ui.month ? '이번 달 브리핑' : `${d.month} 브리핑`} />
          <div className="flex items-center gap-2">
            {viewMonth !== ui.month && <button type="button" className="btn btn-sm" onClick={() => setViewMonth(ui.month)}>이번 달로</button>}
            <input type="month" className="input !min-h-8 !w-auto !py-1 text-sm" aria-label="현황을 볼 달" title="다른 달의 현황 보기"
              value={viewMonth} max={ui.month} onChange={e => e.target.value && setViewMonth(e.target.value)} />
          </div>
        </div>
        <ul className="space-y-1 text-sm">{d.briefing.lines.map((l, i) => <li key={i} className="flex gap-2"><span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: 'var(--sage)' }} />{l}</li>)}</ul>
      </section>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat icon={Inbox} tone={d.counts.open_requests > 0 ? 'warn' : undefined} label="미해결 요청" value={d.counts.open_requests} hint="지원 상담 > 요청 내역의 미해결 목록으로 이동"
          onClick={() => ui.set({ page: 'intake', intakeTab: 'requests', registryFilter: { status: 'open,matched' } })} />
        <Stat icon={PackageCheck} tone={d.stale_count > 0 ? 'warn' : undefined} label="오래 남은 자원" value={d.stale_count}
          sub={`들어온 지 ${d.stale_days}일 넘게 남음`} hint="아래 '오래 남은 자원' 목록으로 이동"
          onClick={() => document.getElementById('stale-resources')?.scrollIntoView({ behavior: 'smooth', block: 'center' })} />
        <Stat icon={Receipt} label="이번 달 확정" value={`${d.counts.confirmed_this_month}건`} sub={won(d.counts.amount_this_month)} hint="배부 현황 > 이번 달 확정 내역으로 이동"
          onClick={() => ui.set({ page: 'allocations', registryFilter: { month: d.month, status: 'confirmed,delivered' } })} />
        <Stat icon={Bot} tone={d.counts.review > 0 ? 'warn' : undefined} label="AI 검토 대기" value={d.counts.review} hint="AI 검토함으로 이동"
          onClick={() => ui.set({ page: 'review' })} />
        <Stat icon={ThumbsUp} label="AI 제안 수락률" value={d.ai_acceptance?.acceptance_rate == null ? '-' : `${Math.round(d.ai_acceptance.acceptance_rate * 100)}%`}
          sub={d.ai_acceptance ? `수락 ${d.ai_acceptance.kept} · 수정 ${d.ai_acceptance.modified} · 거절 ${d.ai_acceptance.rejected}` : '자동 배치 기록 없음'} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <SectionTitle tag="h3" icon={ChartColumn} title="유형별 대기 vs 재고" />
            <div className="flex items-center gap-3 text-xs" style={{ color: 'var(--muted)' }} aria-hidden>
              <span className="flex items-center gap-1.5"><i className="legend-swatch" style={{ background: 'var(--accent)' }} />대기 요청</span>
              <span className="flex items-center gap-1.5"><i className="legend-swatch" style={{ background: 'var(--sage)' }} />남은 재고</span>
            </div>
          </div>
          <ul className="space-y-3">
            {d.demand_supply.map(x => (
              <li key={x.type}>
                <button type="button" className="w-full cursor-pointer rounded-lg p-1 text-left transition-colors hover:bg-[var(--surface-2)]"
                  title={`${x.name} 매칭 보드로 이동`}
                  onClick={() => ui.set({ page: 'board', filterType: x.type, filterProtection: '', filterTag: '', filterText: '', selectedResource: null, focusRequest: null })}>
                  <div className="mb-1 flex justify-between text-sm"><span className="flex items-center gap-1.5"><TypeIcon type={x.type} size={15} /> {x.name}</span><span className="num" style={{ color: x.open_requests > x.stock ? 'var(--danger)' : 'var(--muted)', fontWeight: x.open_requests > x.stock ? 700 : undefined }}>대기 {x.open_requests} / 재고 {x.stock}{x.open_requests > x.stock && <> <Icon as={TriangleAlert} size={13} /> 대기 많음</>}</span></div>
                  <div className="space-y-1" role="img" aria-label={`${x.name} 요청 ${x.open_requests}, 재고 ${x.stock}`}>
                    <div className="h-2 rounded-full" style={{ width: `${(x.open_requests / max) * 100}%`, background: 'var(--accent)', minWidth: 2 }} />
                    <div className="h-2 rounded-full" style={{ width: `${(x.stock / max) * 100}%`, background: 'var(--sage)', minWidth: 2 }} />
                  </div>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs" style={{ color: 'var(--muted)' }}>위 막대: 대기 중인 요청, 아래 막대: 남은 재고 · 자원이 들어오면 대기가 많은 유형부터 배분하세요 · 누르면 해당 유형 보드로 이동</p>
        </section>
        <section className="card p-4">
          <SectionTitle tag="h3" icon={Receipt} title="이번 달 확정 (유형별)" className="mb-3" />
          {d.by_type.length === 0 ? <p className="text-sm" style={{ color: 'var(--muted)' }}>아직 확정된 배부가 없습니다.</p> : (
            <table className="tbl"><thead><tr><th>유형</th><th className="!text-right">건수</th><th className="!text-right">금액</th></tr></thead>
              <tbody>{d.by_type.map(t => (
                <tr key={t.type} className="cursor-pointer hover:bg-[var(--surface-2)]" title={`${t.name} 배부 내역 보기`}
                  onClick={() => ui.set({ page: 'allocations', registryFilter: { month: d.month, type: t.type, status: 'confirmed,delivered' } })}>
                  <td><TypeIcon type={t.type} size={14} /> {t.name}</td><td className="text-right">{t.count}</td><td className="text-right">{won(t.amount)}</td>
                </tr>
              ))}</tbody></table>
          )}
        </section>
        <section className="card p-4">
          <SectionTitle tag="h3" icon={Hourglass} title="60일 이상 장기 대기" count={d.long_waiters.length} className="mb-3" />
          {d.long_waiters.length === 0 ? <p className="text-sm" style={{ color: 'var(--muted)' }}>없습니다.</p> : (
            <ul className="space-y-1.5 text-sm">{d.long_waiters.map(p => (
              <li key={p.id}>
                <button type="button" className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1 text-left transition-colors hover:bg-[var(--surface-2)]"
                  title={`${p.name} 매칭 보드에서 보기`}
                  onClick={() => ui.set({ page: 'board', focusRequest: p.id, selectedResource: null, filterType: '', filterProtection: '', filterTag: '', filterText: p.name })}>
                  <span className="flex items-center gap-1.5">{p.name} <ProtChip value={p.protection_class} /> <TypeIcon type={p.type} size={14} /></span><b className="num shrink-0" style={{ color: p.wait_days >= 90 ? 'var(--danger)' : undefined }}>{p.wait_days}일</b>
                </button>
              </li>
            ))}</ul>
          )}
        </section>
        <section className="card p-4" id="stale-resources">
          <SectionTitle tag="h3" icon={CalendarClock} title="유통기한 임박·오래 남은 자원" className="mb-3" />
          {d.expired_count > 0 && (
            <p className="mb-2 text-sm font-semibold" style={{ color: 'var(--danger)' }}>
              <button type="button" className="cursor-pointer underline" onClick={() => ui.set({ page: 'resources', registryFilter: { onlyFree: true } })}>
                만료된 재고 자원 {d.expired_count}건
              </button>
            </p>
          )}
          <ul className="space-y-1.5 text-sm">
            {d.expiring.map(r => (
              <li key={`e${r.id}`}>
                <button type="button" className="w-full cursor-pointer rounded-lg px-2 py-1 text-left transition-colors hover:bg-[var(--surface-2)]"
                  title="받을 사람을 골라 바로 배분합니다" onClick={() => setAllotId(r.id)}>
                  <span className="code-id mr-1.5">{resourceCode(r.id)}</span><TypeIcon type={r.type} size={14} /> {r.description} — <b>D-{r.expiry_days}</b> (남은 {r.qty_free})
                </button>
              </li>
            ))}
            {d.stale.filter(r => !d.expiring.some(e => e.id === r.id)).map(r => (
              <li key={`s${r.id}`}>
                <button type="button" className="w-full cursor-pointer rounded-lg px-2 py-1 text-left transition-colors hover:bg-[var(--surface-2)]"
                  title="받을 사람을 골라 바로 배분합니다" onClick={() => setAllotId(r.id)}>
                  <span className="code-id mr-1.5">{resourceCode(r.id)}</span><TypeIcon type={r.type} size={14} /> {r.description} — <b>{r.held_days}일째</b> 남은 {r.qty_free}
                  <span className="ml-1 text-xs" style={{ color: 'var(--muted)' }}>· 같은 유형 대기 {r.waiting}명</span>
                </button>
              </li>
            ))}
            {d.expiring.length + d.stale.length === 0 && <li style={{ color: 'var(--muted)' }}>해당 없음</li>}
          </ul>
          {d.stale_count > d.stale.length && (
            <p className="mt-2 text-xs" style={{ color: 'var(--muted)' }}>들어온 지 {d.stale_days}일 넘은 자원 {d.stale_count}건 중 오래된 {d.stale.length}건만 표시</p>
          )}
        </section>
      </div>
      {allotId !== null && <AllotDialog resourceId={allotId} onClose={() => setAllotId(null)} />}
    </div>
  )
}
