import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useUi } from '../../store'
import { SecuritySection } from '../auth/AuthGate'
import type { AiStatus, Branding, Settings } from '../../types'
import { Field } from '../../components/ui'
import { Icon, Moon, Sun, CircleCheck, Circle, Leaf } from '../../components/icons'

const LOGO_PX = 256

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

const Status = ({ ok, on, off }: { ok: boolean; on: string; off: string }) =>
  <span className="inline-flex items-center gap-1" style={{ color: ok ? 'var(--sage)' : 'var(--muted)' }}><Icon as={ok ? CircleCheck : Circle} size={15} />{ok ? on : off}</span>

function PrivacySection() {
  const ui = useUi(); const qc = useQueryClient()
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const [busy, setBusy] = useState(false)
  const toggle = async (mask_rrn: boolean) => {
    setBusy(true)
    try {
      qc.setQueryData(['settings'], await api.put<Settings>('/api/settings', { mask_rrn }))
      qc.removeQueries({ type: 'inactive' })          // 이전 표시 방식으로 받아 둔 대상자 정보는 버리고 새로 받는다
      qc.invalidateQueries({ queryKey: ['audit'] })
      ui.toast('ok', mask_rrn ? '주민번호 뒷자리를 가립니다' : '주민번호를 원문 그대로 표시합니다')
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  return (
    <section className="card space-y-2 p-4">
      <h2 className="font-bold">개인정보 표시</h2>
      <label className="flex items-center gap-1.5 text-sm">
        <input type="checkbox" disabled={!settings.data || busy} checked={!!settings.data?.mask_rrn} onChange={e => toggle(e.target.checked)} />주민번호 뒷자리 가리기 (마스킹)
      </label>
      <p className="text-xs" style={{ color: 'var(--muted)' }}>끄면 대상자 화면에 주민번호 13자리가 모두 보입니다. 화면 표시만 바뀌며 저장된 값은 그대로이고, 감사 로그에는 항상 가려서 남깁니다.</p>
    </section>
  )
}

export function SystemPanel() {
  const ui = useUi(); const qc = useQueryClient()
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<AiStatus>('/api/ai/status'), refetchInterval: 8000 })
  const backups = useQuery({ queryKey: ['backups'], queryFn: () => api.get<{ name: string; size: number; at: string }[]>('/api/backups') })
  const audit = useQuery({ queryKey: ['audit'], queryFn: () => api.get<{ items: any[]; total: number }>('/api/audit?size=40') })
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <div className="space-y-4">
        <BrandingSection />
        <PrivacySection />
        <SecuritySection />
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
      </div>
      <div className="space-y-4">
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
