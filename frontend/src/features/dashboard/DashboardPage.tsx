import { useQuery } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { useUi } from '../../store'
import type { PersonCardData, ResourceCardData, TypeCode } from '../../types'
import { ProtChip } from '../../components/ui'
import { Icon, TypeIcon, ClipboardList, Hourglass, CalendarClock, TriangleAlert } from '../../components/icons'

/** 섹션 제목: 선형 아이콘 + 글자 */
const Heading = ({ icon, children, tag: Tag = 'h3' }: { icon: Parameters<typeof Icon>[0]['as']; children: React.ReactNode; tag?: 'h2' | 'h3' }) =>
  <Tag className="mb-3 flex items-center gap-2 font-bold"><Icon as={icon} size={18} style={{ color: 'var(--sage)' }} />{children}</Tag>

interface Dash {
  month: string; counts: { open_requests: number; resources_with_stock: number; confirmed_this_month: number; amount_this_month: number; review: number }
  by_type: { type: TypeCode; name: string; count: number; amount: number }[]
  demand_supply: { type: TypeCode; name: string; open_requests: number; stock: number }[]
  long_waiters: PersonCardData[]; expiring: ResourceCardData[]; expired_count: number; low_stock: ResourceCardData[]
  ai_acceptance: { assigned: number; kept: number; modified: number; rejected: number; acceptance_rate: number | null } | null
  briefing: { lines: string[] }
}

function Stat({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return <div className="card p-4"><div className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>{label}</div><div className="mt-1 text-2xl font-extrabold">{value}</div>{sub && <div className="text-xs" style={{ color: 'var(--muted)' }}>{sub}</div>}</div>
}

export default function DashboardPage() {
  const ui = useUi()
  const q = useQuery({ queryKey: ['dashboard', ui.month], queryFn: () => api.get<Dash>(`/api/dashboard${qs({ month: ui.month })}`) })
  const d = q.data
  if (!d) return <p role="status">불러오는 중…</p>
  const max = Math.max(1, ...d.demand_supply.flatMap(x => [x.open_requests, x.stock]))
  return (
    <div className="space-y-4">
      <section className="card p-4" aria-label="이번 달 브리핑">
        <Heading tag="h2" icon={ClipboardList}>{d.month} 브리핑</Heading>
        <ul className="space-y-1 text-sm">{d.briefing.lines.map((l, i) => <li key={i} className="flex gap-2"><span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: 'var(--sage)' }} />{l}</li>)}</ul>
      </section>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="미해결 요청" value={d.counts.open_requests} />
        <Stat label="재고 있는 자원" value={d.counts.resources_with_stock} />
        <Stat label="이번 달 확정" value={`${d.counts.confirmed_this_month}건`} sub={won(d.counts.amount_this_month)} />
        <Stat label="AI 검토 대기" value={d.counts.review} />
        <Stat label="AI 제안 수락률" value={d.ai_acceptance?.acceptance_rate == null ? '-' : `${Math.round(d.ai_acceptance.acceptance_rate * 100)}%`}
          sub={d.ai_acceptance ? `수락 ${d.ai_acceptance.kept} · 수정 ${d.ai_acceptance.modified} · 거절 ${d.ai_acceptance.rejected}` : '자동 배치 기록 없음'} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="card p-4">
          <h3 className="mb-3 font-bold">유형별 수요 vs 재고</h3>
          <ul className="space-y-3">
            {d.demand_supply.map(x => (
              <li key={x.type}>
                <div className="mb-1 flex justify-between text-sm"><span className="flex items-center gap-1.5"><TypeIcon type={x.type} size={15} /> {x.name}</span><span style={{ color: x.open_requests > x.stock ? 'var(--danger)' : 'var(--muted)' }}>요청 {x.open_requests} / 재고 {x.stock}{x.open_requests > x.stock && <> <Icon as={TriangleAlert} size={13} /> 부족</>}</span></div>
                <div className="space-y-1" role="img" aria-label={`${x.name} 요청 ${x.open_requests}, 재고 ${x.stock}`}>
                  <div className="h-2 rounded-full" style={{ width: `${(x.open_requests / max) * 100}%`, background: 'var(--accent)', opacity: .75, minWidth: 2 }} />
                  <div className="h-2 rounded-full" style={{ width: `${(x.stock / max) * 100}%`, background: 'var(--sage)', opacity: .55, minWidth: 2 }} />
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs" style={{ color: 'var(--muted)' }}>위 막대(주황): 요청 건수, 아래 막대(초록): 남은 재고 수량</p>
        </section>
        <section className="card p-4">
          <h3 className="mb-3 font-bold">이번 달 확정 (유형별)</h3>
          {d.by_type.length === 0 ? <p className="text-sm" style={{ color: 'var(--muted)' }}>아직 확정된 배부가 없습니다.</p> : (
            <table className="tbl"><thead><tr><th>유형</th><th>건수</th><th>금액</th></tr></thead>
              <tbody>{d.by_type.map(t => <tr key={t.type}><td><TypeIcon type={t.type} size={14} /> {t.name}</td><td>{t.count}</td><td>{won(t.amount)}</td></tr>)}</tbody></table>
          )}
        </section>
        <section className="card p-4">
          <Heading icon={Hourglass}>60일 이상 장기 대기 <span className="chip">{d.long_waiters.length}</span></Heading>
          {d.long_waiters.length === 0 ? <p className="text-sm" style={{ color: 'var(--muted)' }}>없습니다.</p> : (
            <ul className="space-y-1.5 text-sm">{d.long_waiters.map(p => <li key={p.id} className="flex items-center justify-between gap-2"><span className="flex items-center gap-1.5">{p.name} <ProtChip value={p.protection_class} /> <TypeIcon type={p.type} size={14} /></span><b>{p.wait_days}일</b></li>)}</ul>
          )}
        </section>
        <section className="card p-4">
          <Heading icon={CalendarClock}>유통기한 임박·재고 부족 자원</Heading>
          {d.expired_count > 0 && <p className="mb-2 text-sm font-semibold" style={{ color: 'var(--danger)' }}>만료된 재고 자원 {d.expired_count}건</p>}
          <ul className="space-y-1.5 text-sm">
            {d.expiring.map(r => <li key={`e${r.id}`}><TypeIcon type={r.type} size={14} /> {r.description} — <b>D-{r.expiry_days}</b> (남은 {r.qty_remaining})</li>)}
            {d.low_stock.map(r => <li key={`l${r.id}`}><TypeIcon type={r.type} size={14} /> {r.description} — 재고 {r.qty_remaining}/{r.qty_total}</li>)}
            {d.expiring.length + d.low_stock.length === 0 && <li style={{ color: 'var(--muted)' }}>해당 없음</li>}
          </ul>
        </section>
      </div>
    </div>
  )
}
