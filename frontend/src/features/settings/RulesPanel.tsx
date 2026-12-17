import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { Settings } from '../../types'
import { Field } from '../../components/ui'
import { TypeIcon } from '../../components/icons'

const W_LABEL: Record<string, string> = { need: '필요 적합도', urgency: '긴급도', vulnerability: '취약도', fairness: '공평성', proximity: '근접성' }
const W_HINT: Record<string, string> = { need: '세부분류·의미 유사도', urgency: 'AI 긴급도 + 대기일수', vulnerability: '보호구분 + 취약 태그', fairness: '최근 12개월 수혜가 적을수록', proximity: '기탁자와 같은 동네' }
const PRESETS = {
  '긴급 우선': { need: .3, urgency: .35, vulnerability: .25, fairness: .05, proximity: .05 },
  '균형': { need: .3, urgency: .25, vulnerability: .2, fairness: .15, proximity: .1 },
  '공평 분배': { need: .25, urgency: .15, vulnerability: .15, fairness: .35, proximity: .1 },
}

export function RulesPanel() {
  const ui = useUi(); const qc = useQueryClient()
  const { types } = useTypeMeta()
  const sq = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { if (sq.data) setS(sq.data) }, [sq.data])
  if (!s) return <p role="status">불러오는 중…</p>

  const save = async () => {
    try {
      const { weights, cooldown_months, cooldown_by_type, max_monthly_allocations, min_auto_score, expiry_soon_days, stale_stock_days } = s
      const out = await api.put<Settings>('/api/settings', { weights, cooldown_months, cooldown_by_type, max_monthly_allocations, min_auto_score, expiry_soon_days, stale_stock_days })
      setS(out); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['audit'] }); qc.invalidateQueries({ queryKey: ['settings'] })
      ui.toast('ok', '설정을 저장했습니다')
    } catch (e: any) { ui.toast('error', e.message) }
  }
  const total = Object.values(s.weights).reduce((a, b) => a + b, 0) || 1
  const setW = (k: string, v: number) => setS({ ...s, weights: { ...s.weights, [k]: v } })

  return (
    <div className="space-y-4">
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <section className="card space-y-4 p-4">
          <h2 className="font-bold">점수 가중치</h2>
          <div className="flex flex-wrap gap-2">
            {Object.entries(PRESETS).map(([n, w]) => <button key={n} className="btn btn-sm" onClick={() => setS({ ...s, weights: w })}>{n}</button>)}
          </div>
          {Object.keys(W_LABEL).map(k => (
            <div key={k}>
              <div className="flex justify-between text-sm">
                <label htmlFor={`w-${k}`} className="font-semibold">{W_LABEL[k]} <span className="text-xs font-normal" style={{ color: 'var(--muted)' }}>{W_HINT[k]}</span></label>
                <b>{Math.round((s.weights[k] / total) * 100)}%</b>
              </div>
              <input id={`w-${k}`} type="range" min={0} max={1} step={0.01} className="w-full" value={s.weights[k]} onChange={e => setW(k, Number(e.target.value))} />
            </div>
          ))}
          <p className="text-xs" style={{ color: 'var(--muted)' }}>합계는 저장할 때 100%로 자동 보정됩니다. 모든 배정에는 계산 당시의 점수 내역이 저장됩니다.</p>
        </section>

        <section className="card space-y-4 p-4">
          <h2 className="font-bold">배분 규칙</h2>
          <div className="grid grid-cols-2 gap-3">
            <Field label="기본 쿨다운(개월)" hint="같은 유형을 다시 받기까지"><input className="input" type="number" min={0} max={36} value={s.cooldown_months} onChange={e => setS({ ...s, cooldown_months: Number(e.target.value) })} /></Field>
            <Field label="월 최대 배부 건수" hint="확정 + 보드 초안 포함"><input className="input" type="number" min={1} max={20} value={s.max_monthly_allocations} onChange={e => setS({ ...s, max_monthly_allocations: Number(e.target.value) })} /></Field>
            <Field label="자동 배치 최소 점수"><input className="input" type="number" min={0} max={100} value={s.min_auto_score} onChange={e => setS({ ...s, min_auto_score: Number(e.target.value) })} /></Field>
            <Field label="유통기한 임박 기준(일)"><input className="input" type="number" min={1} max={90} value={s.expiry_soon_days} onChange={e => setS({ ...s, expiry_soon_days: Number(e.target.value) })} /></Field>
            <Field label="오래 남은 자원 기준(일)" hint="들어온 뒤 이 기간이 지나도 남아 있으면 현황에서 알림"><input className="input" type="number" min={1} max={90} value={s.stale_stock_days} onChange={e => setS({ ...s, stale_stock_days: Number(e.target.value) })} /></Field>
          </div>
          <details open><summary className="cursor-pointer text-sm font-semibold">유형별 쿨다운 (비우면 기본값)</summary>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {types.map(t => (
                <label key={t.code} className="text-xs"><TypeIcon type={t.code} icon={t.icon} size={13} /> {t.short}
                  <input className="input !min-h-9" type="number" min={0} max={36} value={s.cooldown_by_type[t.code] ?? ''} placeholder={String(s.cooldown_months)}
                    onChange={e => { const c = { ...s.cooldown_by_type }; if (e.target.value === '') delete c[t.code]; else c[t.code] = Number(e.target.value); setS({ ...s, cooldown_by_type: c }) }} />
                </label>
              ))}
            </div>
          </details>
        </section>
      </div>
      <button className="btn btn-primary" onClick={save}>설정 저장</button>
    </div>
  )
}
