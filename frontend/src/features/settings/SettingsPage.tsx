import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { TYPE_META, TYPE_ORDER } from '../../design/tokens'
import { useUi } from '../../store'
import type { AiStatus, Branding, Settings } from '../../types'
import { Field } from '../../components/ui'
import { Icon, TypeIcon, Moon, Sun, CircleCheck, Circle, Leaf } from '../../components/icons'

const LOGO_PX = 256

/** 어떤 이미지든 한 변 256px 이내 PNG 로 줄여 올린다(용량 제한·헤더 표시 크기에 맞춤, SVG 도 이때 그림으로 바뀌어 안전). */
async function toLogoPng(file: File): Promise<File> {
  const url = URL.createObjectURL(file)
  try {
    const img = await new Promise<HTMLImageElement>((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('이미지를 읽을 수 없습니다')); i.src = url })
    const w = img.naturalWidth || LOGO_PX, h = img.naturalHeight || LOGO_PX
    const k = Math.min(1, LOGO_PX / Math.max(w, h))
    const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k))
    c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
    const blob = await new Promise<Blob | null>(ok => c.toBlob(ok, 'image/png'))
    if (!blob) throw new Error('이미지를 변환하지 못했습니다')
    return new File([blob], 'logo.png', { type: 'image/png' })
  } finally { URL.revokeObjectURL(url) }
}

/** 헤더에 표시되는 시스템 아이콘과 기관명. 저장 버튼 없이 아이콘은 고르는 즉시, 기관명은 [저장]으로 반영된다. */
function BrandingSection() {
  const ui = useUi(); const qc = useQueryClient()
  const b = useQuery({ queryKey: ['branding'], queryFn: () => api.get<Branding>('/api/branding'), staleTime: Infinity }).data
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => { if (b) setName(b.org_name) }, [b?.org_name])
  const apply = (out: Branding) => qc.setQueryData(['branding'], out)
  const run = async (fn: () => Promise<Branding>, ok: string) => {
    setBusy(true)
    try { apply(await fn()); ui.toast('ok', ok); qc.invalidateQueries({ queryKey: ['audit'] }) }
    catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  const dirty = name.trim() !== (b?.org_name ?? '')
  return (
    <section className="card space-y-3 p-4">
      <h2 className="font-bold">기관 표시</h2>
      <p className="text-xs" style={{ color: 'var(--muted)' }}>화면 맨 위 시스템명 옆에 표시됩니다.</p>
      {/* 아이콘 · 기관명 · 저장을 한 행에 두고, 라벨 높이를 같게 해 컨트롤(44px) 아랫선을 맞춘다 */}
      <form className="flex items-end gap-3" onSubmit={e => { e.preventDefault(); if (dirty) run(() => api.put<Branding>('/api/branding', { org_name: name }), name.trim() ? '기관명을 저장했습니다' : '기관명 표시를 껐습니다') }}>
        <div>
          <span className="mb-1 block text-sm font-semibold">아이콘</span>
          <button type="button" disabled={busy} onClick={() => fileRef.current?.click()} aria-label={b?.logo_url ? '시스템 아이콘 바꾸기' : '시스템 아이콘 등록'} title={b?.logo_url ? '클릭해서 아이콘 바꾸기' : '클릭해서 아이콘 등록'}
            className="grid h-11 w-11 cursor-pointer place-items-center overflow-hidden rounded-xl border transition-opacity hover:opacity-80 disabled:opacity-50"
            style={b?.logo_url ? { borderColor: 'var(--line)', background: 'var(--surface-2)' } : { borderColor: 'transparent', background: 'var(--sage)', color: '#fff' }}>
            {b?.logo_url ? <img src={b.logo_url} alt="" className="h-full w-full object-contain" /> : <Icon as={Leaf} size={24} />}
          </button>
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml" className="hidden"
            onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) run(async () => api.upload<Branding>('/api/branding/logo', await toLogoPng(f)), '시스템 아이콘을 등록했습니다') }} />
        </div>
        <div className="flex-1"><Field label="기관명">
          <input className="input" maxLength={30} value={name} placeholder="예: 연산6동" onChange={e => setName(e.target.value)} /></Field></div>
        <button className="btn btn-primary" disabled={busy || !dirty}>저장</button>
      </form>
      <p className="flex flex-wrap items-center gap-x-3 text-xs" style={{ color: 'var(--muted)' }}>
        <span>아이콘을 클릭하면 등록·변경합니다. 기관명을 비우면 표시하지 않습니다 (30자 이내).</span>
        {b?.logo_url && <button type="button" className="underline" disabled={busy} onClick={() => run(() => api.del<Branding>('/api/branding/logo'), '기본 아이콘으로 되돌렸습니다')}>기본 아이콘으로 되돌리기</button>}
      </p>
    </section>
  )
}

/** 상태 표시: 연결됨은 세이지 체크, 꺼짐은 회색 빈 원 */
const Status = ({ ok, on, off }: { ok: boolean; on: string; off: string }) =>
  <span className="inline-flex items-center gap-1" style={{ color: ok ? 'var(--sage)' : 'var(--muted)' }}><Icon as={ok ? CircleCheck : Circle} size={15} />{ok ? on : off}</span>

const W_LABEL: Record<string, string> = { need: '필요 적합도', urgency: '긴급도', vulnerability: '취약도', fairness: '공평성', proximity: '근접성' }
const W_HINT: Record<string, string> = { need: '세부분류·의미 유사도', urgency: 'AI 긴급도 + 대기일수', vulnerability: '보호구분 + 취약 태그', fairness: '최근 12개월 수혜가 적을수록', proximity: '기탁자와 같은 동네' }

export default function SettingsPage() {
  const ui = useUi(); const qc = useQueryClient()
  const sq = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<AiStatus>('/api/ai/status'), refetchInterval: 8000 })
  const backups = useQuery({ queryKey: ['backups'], queryFn: () => api.get<{ name: string; size: number; at: string }[]>('/api/backups') })
  const audit = useQuery({ queryKey: ['audit'], queryFn: () => api.get<{ items: any[]; total: number }>('/api/audit?size=40') })
  const [s, setS] = useState<Settings | null>(null)
  const [adj, setAdj] = useState('')
  useEffect(() => { if (sq.data) { setS(sq.data); setAdj(sq.data.district_adjacency.map(p => p.join(',')).join('\n')) } }, [sq.data])
  if (!s) return <p role="status">불러오는 중…</p>

  const save = async () => {
    try {
      const district_adjacency = adj.split('\n').map(l => l.split(',').map(x => x.trim()).filter(Boolean)).filter(p => p.length === 2)
      const out = await api.put<Settings>('/api/settings', { ...s, district_adjacency })
      setS(out); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['audit'] }); qc.invalidateQueries({ queryKey: ['settings'] })
      ui.toast('ok', '설정을 저장했습니다')
    } catch (e: any) { ui.toast('error', e.message) }
  }
  const total = Object.values(s.weights).reduce((a, b) => a + b, 0) || 1
  const setW = (k: string, v: number) => setS({ ...s, weights: { ...s.weights, [k]: v } })
  const presets = { '긴급 우선': { need: .3, urgency: .35, vulnerability: .25, fairness: .05, proximity: .05 }, '균형': { need: .3, urgency: .25, vulnerability: .2, fairness: .15, proximity: .1 }, '공평 분배': { need: .25, urgency: .15, vulnerability: .15, fairness: .35, proximity: .1 } }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="card space-y-4 p-4">
        <h2 className="font-bold">점수 가중치</h2>
        <div className="flex flex-wrap gap-2">{Object.entries(presets).map(([n, w]) => <button key={n} className="btn btn-sm" onClick={() => setS({ ...s, weights: w })}>{n}</button>)}</div>
        {Object.keys(W_LABEL).map(k => (
          <div key={k}>
            <div className="flex justify-between text-sm"><label htmlFor={`w-${k}`} className="font-semibold">{W_LABEL[k]} <span className="text-xs font-normal" style={{ color: 'var(--muted)' }}>{W_HINT[k]}</span></label><b>{Math.round((s.weights[k] / total) * 100)}%</b></div>
            <input id={`w-${k}`} type="range" min={0} max={1} step={0.01} className="w-full" value={s.weights[k]} onChange={e => setW(k, Number(e.target.value))} />
          </div>
        ))}
        <p className="text-xs" style={{ color: 'var(--muted)' }}>합계는 저장할 때 100%로 자동 보정됩니다. 모든 배정에는 계산 당시의 점수 내역이 저장됩니다.</p>

        <h2 className="pt-2 font-bold">배분 규칙</h2>
        <div className="grid grid-cols-2 gap-3">
          <Field label="기본 쿨다운(개월)" hint="같은 유형을 다시 받기까지"><input className="input" type="number" min={0} max={36} value={s.cooldown_months} onChange={e => setS({ ...s, cooldown_months: Number(e.target.value) })} /></Field>
          <Field label="월 최대 배부 건수" hint="확정 + 보드 초안 포함"><input className="input" type="number" min={1} max={20} value={s.max_monthly_allocations} onChange={e => setS({ ...s, max_monthly_allocations: Number(e.target.value) })} /></Field>
          <Field label="자동 배치 최소 점수"><input className="input" type="number" min={0} max={100} value={s.min_auto_score} onChange={e => setS({ ...s, min_auto_score: Number(e.target.value) })} /></Field>
          <Field label="유통기한 임박 기준(일)"><input className="input" type="number" min={1} max={90} value={s.expiry_soon_days} onChange={e => setS({ ...s, expiry_soon_days: Number(e.target.value) })} /></Field>
        </div>
        <details><summary className="cursor-pointer text-sm font-semibold">유형별 쿨다운 (비우면 기본값)</summary>
          <div className="mt-2 grid grid-cols-3 gap-2">
            {TYPE_ORDER.map(t => <label key={t} className="text-xs"><TypeIcon type={t} size={13} /> {TYPE_META[t].short}
              <input className="input !min-h-9" type="number" min={0} max={36} value={s.cooldown_by_type[t] ?? ''} placeholder={String(s.cooldown_months)}
                onChange={e => { const c = { ...s.cooldown_by_type }; if (e.target.value === '') delete c[t]; else c[t] = Number(e.target.value); setS({ ...s, cooldown_by_type: c }) }} /></label>)}
          </div>
        </details>
        <Field label="행정동 인접표" hint="한 줄에 한 쌍: 괴정1동,괴정2동 — 입력하면 근접성이 동일 1.0 / 인접 0.6 / 기타 0.3 으로 계산됩니다"><textarea className="input" rows={3} value={adj} onChange={e => setAdj(e.target.value)} /></Field>
        <button className="btn btn-primary" onClick={save}>설정 저장</button>
      </section>

      <div className="space-y-4">
        <BrandingSection />
        <section className="card space-y-2 p-4">
          <h2 className="font-bold">화면</h2>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            테마 <button className="btn btn-sm" onClick={() => ui.set({ theme: ui.theme === 'dark' ? 'light' : 'dark' })}><Icon as={ui.theme === 'dark' ? Moon : Sun} size={15} />{ui.theme === 'dark' ? '다크' : '라이트'}</button>
            글자 크기 {[0, 1, 2].map(n => <button key={n} className={`btn btn-sm ${ui.fontScale === n ? 'btn-primary' : ''}`} onClick={() => ui.set({ fontScale: n as 0 | 1 | 2 })}>{['작게', '보통', '크게'][n]}</button>)}
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={ui.celebrate} onChange={e => ui.set({ celebrate: e.target.checked })} />완료 축하 효과</label>
          </div>
        </section>
        <section className="card space-y-2 p-4" aria-live="polite">
          <h2 className="font-bold">AI 상태</h2>
          {ai.data && <ul className="space-y-1 text-sm">
            <li>Ollama 서버: <Status ok={!!ai.data.ollama?.ok} on="연결됨" off="꺼져 있음" /></li>
            <li>gemma4:e2b (추론·사유 생성): <Status ok={!!ai.data.available} on="사용 가능" off="사용 불가" /></li>
            <li>bge-m3 (의미 유사도): <Status ok={!!ai.data.embed_available} on="사용 가능" off="사용 불가" /></li>
            {ai.data.queue && <li>분석 큐: 완료 {ai.data.queue.done} · 대기 {ai.data.queue.waiting} · 실패 {ai.data.queue.failed}</li>}
            {!ai.data.enabled && <li style={{ color: 'var(--warn)' }}>AI 기능이 꺼져 있습니다(HAPPY_AI=0). 규칙 엔진만 동작합니다.</li>}
          </ul>}
          <p className="text-xs" style={{ color: 'var(--muted)' }}>AI가 꺼져도 매칭 보드·점수·확정은 정상 동작합니다. 모든 추론은 이 PC의 Ollama에서만 수행됩니다.</p>
          <button className="btn btn-sm" onClick={async () => { try { const r = await api.post<{ queued: number }>('/api/ai/reanalyze'); ui.toast('ok', `${r.queued}건 재분석을 예약했습니다`) } catch (e: any) { ui.toast('error', e.message) } }}>전체 재분석</button>
        </section>
        <section className="card space-y-2 p-4">
          <div className="flex items-center justify-between"><h2 className="font-bold">백업</h2>
            <button className="btn btn-sm" onClick={async () => { try { const r = await api.post<{ file: string }>('/api/backup'); ui.toast('ok', `백업 생성: ${r.file}`); qc.invalidateQueries({ queryKey: ['backups'] }) } catch (e: any) { ui.toast('error', e.message) } }}>지금 백업</button></div>
          <p className="text-xs" style={{ color: 'var(--muted)' }}>시작할 때, 엑셀 가져오기 전, 확정 후(5분 간격)에 자동 백업됩니다. 복원하려면 서버를 끄고 var\backups의 파일을 var\happiness.db 로 덮어쓰세요.</p>
          <ul className="max-h-32 space-y-0.5 overflow-auto text-xs">{backups.data?.map(b => <li key={b.name}>{b.at.replace('T', ' ')} · {b.name} · {(b.size / 1024).toFixed(0)}KB</li>)}</ul>
        </section>
        <section className="card p-4">
          <h2 className="mb-2 font-bold">감사 로그 <span className="chip">{audit.data?.total ?? 0}</span></h2>
          <div className="max-h-72 overflow-auto"><table className="tbl"><thead><tr><th>시각</th><th>작성자</th><th>작업</th><th>대상</th></tr></thead>
            <tbody>{audit.data?.items.map(a => <tr key={a.id}><td className="whitespace-nowrap text-xs">{a.at}</td><td className="text-xs">{a.actor}</td><td className="text-xs">{a.action}</td><td className="text-xs">{a.entity} {a.entity_id ?? ''}</td></tr>)}</tbody></table></div>
        </section>
      </div>
    </div>
  )
}
