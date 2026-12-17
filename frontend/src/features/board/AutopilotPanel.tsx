import { useState } from 'react'
import { api } from '../../api'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { TypeCode } from '../../types'
import { Icon, TypeIcon, Sparkles } from '../../components/icons'

/** AI 자동 배치: 범위(전체/유형), 전략(긴급 우선 ↔ 공평 분배), 일반 대상자 포함 여부를 제어한다. */
export function AutopilotPanel({ month, selectedResource, hasOpenRequests = true, onDone }: {
  month: string; selectedResource: number | null; hasOpenRequests?: boolean; onDone: (n: number) => void
}) {
  const ui = useUi()
  const { types: allTypes } = useTypeMeta()
  const [types, setTypes] = useState<TypeCode[]>([])
  const [busy, setBusy] = useState(false)
  const [onlySel, setOnlySel] = useState(false)
  const [includeGeneral, setIncludeGeneral] = useState(!hasOpenRequests)

  const run = async () => {
    setBusy(true)
    try {
      const out = await api.post<{
        stats: { assigned: number; assigned_requests?: number; assigned_general?: number; avg_score: number; elapsed_ms: number; solver: string }
        draft_ids: number[]
      }>('/api/match/autopilot', {
        month,
        strategy: ui.strategy,
        types: types.length ? types : undefined,
        resource_ids: onlySel && selectedResource ? [selectedResource] : undefined,
        include_general: includeGeneral,
      })
      const reqN = out.stats.assigned_requests ?? out.stats.assigned
      const genN = out.stats.assigned_general ?? 0
      const detail = genN > 0 ? `요청 ${reqN} + 일반 ${genN}` : `${out.stats.assigned}건`
      ui.toast('ok', out.stats.assigned
        ? `AI 제안 ${detail} (평균 ${out.stats.avg_score}점, ${out.stats.elapsed_ms}ms)`
        : '배정할 수 있는 조합이 없습니다 (재고·쿨다운·월 최대 확인)')
      onDone(out.stats.assigned)
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }

  const toggle = (t: TypeCode) => setTypes(s => s.includes(t) ? s.filter(x => x !== t) : [...s, t])
  return (
    <section className="card p-3" aria-label="AI 자동 배치">
      <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold"><Icon as={Sparkles} size={16} style={{ color: 'var(--sage)' }} />AI 자동 배치</h3>
      <p className="mb-2 text-xs" style={{ color: 'var(--muted)' }}>명절 물품처럼 한꺼번에 많이 들어온 자원을 나눌 때 씁니다. 평소에는 자원을 등록하면서 바로 배분하세요.</p>
      <div className="mb-2 flex flex-wrap gap-1" role="group" aria-label="대상 유형">
        {allTypes.map(t => (
          <button key={t.code} type="button" aria-pressed={types.includes(t.code)} onClick={() => toggle(t.code)} className="chip"
            style={types.includes(t.code) ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'var(--sage)' } : undefined}>
            <TypeIcon type={t.code} size={13} />{t.short}
          </button>
        ))}
      </div>
      <div className="mb-2 space-y-1">
        {selectedResource && (
          <label className="flex cursor-pointer items-center gap-2 text-xs"><input type="checkbox" checked={onlySel} onChange={e => setOnlySel(e.target.checked)} />선택한 자원만 배치</label>
        )}
        <label className="flex cursor-pointer items-center gap-2 text-xs" title="열린 도움 요청을 우선 배정한 뒤 남은 재고를 배분규칙·점수 가중치 기준으로 일반 대상자에게 선정합니다">
          <input type="checkbox" checked={includeGeneral} onChange={e => setIncludeGeneral(e.target.checked)} />
          <span>남은 자원 일반 대상자도 자동 선정</span>
        </label>
      </div>
      <label className="block text-xs font-semibold" htmlFor="strategy">전략</label>
      <input id="strategy" type="range" min={0} max={1} step={0.05} value={ui.strategy} onChange={e => ui.set({ strategy: Number(e.target.value) })} className="w-full" aria-valuetext={ui.strategy < 0.4 ? '긴급 우선' : ui.strategy > 0.6 ? '공평 분배' : '균형'} />
      <div className="flex justify-between text-xs" style={{ color: 'var(--muted)' }}><span>긴급 우선</span><span>공평 분배</span></div>
      <button className="btn btn-primary mt-3 w-full" disabled={busy} onClick={run}>{busy ? '배치 계산 중…' : <><Icon as={Sparkles} size={16} />AI 자동 배치</>}</button>
    </section>
  )
}
