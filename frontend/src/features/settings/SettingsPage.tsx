import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { AiStatus, Branding, Settings } from '../../types'
import { Field, ProtChip } from '../../components/ui'
import { Icon, TypeIcon, TYPE_ICON_CHOICES, Moon, Sun, CircleCheck, Circle, Leaf, Pencil, Plus, Trash2, SlidersHorizontal, Database, Server, type LucideIcon } from '../../components/icons'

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

/* ───────────── 매칭 기준: 점수 가중치 + 배분 규칙 ───────────── */
function RulesPanel() {
  const ui = useUi(); const qc = useQueryClient()
  const { types } = useTypeMeta()
  const sq = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { if (sq.data) setS(sq.data) }, [sq.data])
  if (!s) return <p role="status">불러오는 중…</p>

  const save = async () => {
    try {
      // 이 화면이 다루는 항목만 보낸다(행정동 인접표 등 다른 화면의 값을 오래된 값으로 덮어쓰지 않도록)
      const { weights, cooldown_months, cooldown_by_type, max_monthly_allocations, min_auto_score, expiry_soon_days } = s
      const out = await api.put<Settings>('/api/settings', { weights, cooldown_months, cooldown_by_type, max_monthly_allocations, min_auto_score, expiry_soon_days })
      setS(out); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['audit'] }); qc.invalidateQueries({ queryKey: ['settings'] })
      ui.toast('ok', '설정을 저장했습니다')
    } catch (e: any) { ui.toast('error', e.message) }
  }
  const total = Object.values(s.weights).reduce((a, b) => a + b, 0) || 1
  const setW = (k: string, v: number) => setS({ ...s, weights: { ...s.weights, [k]: v } })
  const presets = { '긴급 우선': { need: .3, urgency: .35, vulnerability: .25, fairness: .05, proximity: .05 }, '균형': { need: .3, urgency: .25, vulnerability: .2, fairness: .15, proximity: .1 }, '공평 분배': { need: .25, urgency: .15, vulnerability: .15, fairness: .35, proximity: .1 } }

  return (
    <div className="space-y-4">
      <div className="grid items-start gap-4 xl:grid-cols-2">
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
        </section>

        <section className="card space-y-4 p-4">
          <h2 className="font-bold">배분 규칙</h2>
          <div className="grid grid-cols-2 gap-3">
            <Field label="기본 쿨다운(개월)" hint="같은 유형을 다시 받기까지"><input className="input" type="number" min={0} max={36} value={s.cooldown_months} onChange={e => setS({ ...s, cooldown_months: Number(e.target.value) })} /></Field>
            <Field label="월 최대 배부 건수" hint="확정 + 보드 초안 포함"><input className="input" type="number" min={1} max={20} value={s.max_monthly_allocations} onChange={e => setS({ ...s, max_monthly_allocations: Number(e.target.value) })} /></Field>
            <Field label="자동 배치 최소 점수"><input className="input" type="number" min={0} max={100} value={s.min_auto_score} onChange={e => setS({ ...s, min_auto_score: Number(e.target.value) })} /></Field>
            <Field label="유통기한 임박 기준(일)"><input className="input" type="number" min={1} max={90} value={s.expiry_soon_days} onChange={e => setS({ ...s, expiry_soon_days: Number(e.target.value) })} /></Field>
          </div>
          <details open><summary className="cursor-pointer text-sm font-semibold">유형별 쿨다운 (비우면 기본값)</summary>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {types.map(t => <label key={t.code} className="text-xs"><TypeIcon type={t.code} icon={t.icon} size={13} /> {t.short}
                <input className="input !min-h-9" type="number" min={0} max={36} value={s.cooldown_by_type[t.code] ?? ''} placeholder={String(s.cooldown_months)}
                  onChange={e => { const c = { ...s.cooldown_by_type }; if (e.target.value === '') delete c[t.code]; else c[t.code] = Number(e.target.value); setS({ ...s, cooldown_by_type: c }) }} /></label>)}
            </div>
          </details>
        </section>
      </div>
      <button className="btn btn-primary" onClick={save}>설정 저장</button>
    </div>
  )
}

/* ───────────── 기준 정보: 자원 유형·세부분류·행정동·보호구분 관리 ───────────── */
interface CatalogCategory { code: string; label: string; requests: number; resources: number; allocations: number }
interface CatalogType { code: string; name: string; short: string; icon: string; requests: number; resources: number; allocations: number; categories: CatalogCategory[] }
interface Catalog {
  districts: { name: string; persons: number; donors: number }[]
  protection_classes: { name: string; weight: number; count: number }[]
  types: CatalogType[]
}

/** 기준 정보 조회 + 변경 호출. 변경 후에는 코드표·보드·목록이 새 값을 쓰도록 전체를 갱신한다. */
function useCatalog() {
  const ui = useUi(); const qc = useQueryClient()
  const q = useQuery({ queryKey: ['catalog'], queryFn: () => api.get<Catalog>('/api/catalog') })
  const apply = async (fn: () => Promise<Catalog>, ok: string): Promise<boolean> => {
    try { qc.setQueryData(['catalog'], await fn()); qc.invalidateQueries(); ui.toast('ok', ok); return true }
    catch (e: any) { ui.toast('error', e.message); return false }
  }
  return { data: q.data, apply }
}

/** 이름 + 연필 버튼. 누르면 그 자리에서 입력 칸으로 바뀌어 이름을 바꾼다(Enter 저장, Esc 취소). */
function EditableName({ name, display, onRename }: { name: string; display?: ReactNode; onRename: (n: string) => Promise<boolean> }) {
  const [edit, setEdit] = useState(false); const [v, setV] = useState(name)
  useEffect(() => setV(name), [name])
  if (!edit) return (
    <span className="flex min-w-0 flex-1 items-center gap-1.5">
      {display ?? <b className="truncate">{name}</b>}
      <button type="button" className="btn btn-sm !px-1.5" aria-label={`${name} 이름 변경`} title="이름 변경" onClick={() => setEdit(true)}><Icon as={Pencil} size={13} /></button>
    </span>
  )
  const cancel = () => { setV(name); setEdit(false) }
  return (
    <form className="flex min-w-0 flex-1 items-center gap-1.5" onSubmit={async e => {
      e.preventDefault()
      const n = v.trim()
      if (n && n !== name && !(await onRename(n))) return
      setEdit(false)
    }}>
      <input autoFocus className="input !min-h-9" aria-label="새 이름" maxLength={40} value={v} onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') cancel() }} />
      <button className="btn btn-sm btn-primary">저장</button>
      <button type="button" className="btn btn-sm" onClick={cancel}>취소</button>
    </form>
  )
}

function AddRow({ label, placeholder, onAdd, children }: { label: string; placeholder: string; onAdd: (name: string) => Promise<boolean>; children?: ReactNode }) {
  const [v, setV] = useState('')
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={async e => { e.preventDefault(); if (v.trim() && await onAdd(v.trim())) setV('') }}>
      <input className="input !min-h-10 min-w-40 flex-1" aria-label={label} placeholder={placeholder} maxLength={40} value={v} onChange={e => setV(e.target.value)} />
      {children}
      <button className="btn btn-primary" disabled={!v.trim()}><Icon as={Plus} size={16} />추가</button>
    </form>
  )
}

/** 취약도 점수(0~100). 입력을 마치면(포커스 이동·Enter) 저장한다. */
function WeightInput({ value, onSave }: { value: number; onSave: (w: number) => void }) {
  const pct = Math.round(value * 100)
  const [v, setV] = useState(String(pct))
  useEffect(() => setV(String(pct)), [pct])
  const commit = () => {
    const n = Math.min(100, Math.max(0, Math.round(Number(v))))
    if (!Number.isFinite(n) || v.trim() === '') { setV(String(pct)); return }
    setV(String(n))
    if (n !== pct) onSave(n / 100)
  }
  return <input className="input !min-h-9 !w-20 text-right" type="number" min={0} max={100} step={5} aria-label="취약도 점수" value={v}
    onChange={e => setV(e.target.value)} onBlur={commit} onKeyDown={e => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
}

const rowCls = 'flex items-center gap-2 rounded-xl px-3 py-2'

function DistrictSection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const ui = useUi(); const qc = useQueryClient()
  const sq = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const [adj, setAdj] = useState('')
  useEffect(() => { if (sq.data) setAdj(sq.data.district_adjacency.map(p => p.join(',')).join('\n')) }, [sq.data])
  const list = cat.data?.districts ?? []
  const enc = encodeURIComponent
  const pairs = adj.split('\n').map(l => l.split(',').map(x => x.trim()).filter(Boolean)).filter(p => p.length === 2)
  const unknown = [...new Set(pairs.flat())].filter(n => !list.some(d => d.name === n))
  const saveAdj = async () => {
    try {
      await api.put<Settings>('/api/settings', { district_adjacency: pairs })
      qc.invalidateQueries({ queryKey: ['settings'] }); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['audit'] })
      ui.toast('ok', '인접 행정동을 저장했습니다')
    } catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <section className="card space-y-3 p-4">
      <div><h2 className="font-bold">행정동 <span className="chip">{list.length}</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>대상자·기탁자 등록 화면의 선택 목록입니다. 이름을 바꾸면 해당 동의 대상자·기탁자와 인접표도 함께 바뀝니다.</p></div>
      <ul className="max-h-80 space-y-1 overflow-auto">
        {list.length === 0 && <li className="py-3 text-center text-sm" style={{ color: 'var(--muted)' }}>등록된 행정동이 없습니다. 아래에서 추가하세요.</li>}
        {list.map(d => {
          const used = d.persons + d.donors > 0
          return (
            <li key={d.name} className={rowCls} style={{ background: 'var(--surface-2)' }}>
              <EditableName name={d.name} onRename={n => cat.apply(() => api.patch<Catalog>(`/api/catalog/districts/${enc(d.name)}`, { name: n }), `'${n}'(으)로 이름을 바꿨습니다`)} />
              <span className="shrink-0 text-xs" style={{ color: 'var(--muted)' }}>대상자 {d.persons}명 · 기탁자 {d.donors}곳</span>
              <button className="btn btn-sm" aria-label={`${d.name} 삭제`} disabled={used} title={used ? '사용 중이라 삭제할 수 없습니다' : '삭제'}
                onClick={() => { if (confirm(`'${d.name}'을(를) 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/districts/${enc(d.name)}`), '삭제했습니다') }}><Icon as={Trash2} size={14} /></button>
            </li>
          )
        })}
      </ul>
      <AddRow label="새 행정동" placeholder="예: 연산1동" onAdd={n => cat.apply(() => api.post<Catalog>('/api/catalog/districts', { name: n }), `'${n}'을(를) 추가했습니다`)} />

      <div className="border-t pt-3" style={{ borderColor: 'var(--line)' }}>
        <Field label="인접 행정동" hint="한 줄에 한 쌍: 연산1동,연산2동 — 입력하면 근접성이 동일 1.0 / 인접 0.6 / 기타 0.3 으로 계산됩니다">
          <textarea className="input" rows={3} value={adj} onChange={e => setAdj(e.target.value)} /></Field>
        {unknown.length > 0 && <p className="mt-1 text-xs" style={{ color: 'var(--warn)' }}>목록에 없는 행정동: {unknown.join(', ')}</p>}
        <button className="btn mt-2" onClick={saveAdj}>인접 행정동 저장</button>
      </div>
    </section>
  )
}

function ProtectionSection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const list = cat.data?.protection_classes ?? []
  const enc = encodeURIComponent
  const [w, setW] = useState(30)
  return (
    <section className="card space-y-3 p-4">
      <div><h2 className="font-bold">지원 대상자 보호구분 <span className="chip">{list.length}</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>대상자 등급(기초수급·차상위 등)을 추가·삭제·이름 변경합니다. <b>취약도 점수</b>(0~100)는 점수 계산의 '취약도' 요소에 쓰이며, 높을수록 우선합니다.</p></div>
      <ul className="space-y-1">
        {list.map(p => {
          const used = p.count > 0
          return (
            <li key={p.name} className={rowCls} style={{ background: 'var(--surface-2)' }}>
              <EditableName name={p.name} display={<ProtChip value={p.name} />} onRename={n => cat.apply(() => api.patch<Catalog>(`/api/catalog/protection/${enc(p.name)}`, { name: n }), `'${n}'(으)로 이름을 바꿨습니다`)} />
              <span className="shrink-0 text-xs" style={{ color: 'var(--muted)' }}>{p.count}명</span>
              <label className="flex shrink-0 items-center gap-1 text-xs">취약도 <WeightInput value={p.weight} onSave={x => cat.apply(() => api.patch<Catalog>(`/api/catalog/protection/${enc(p.name)}`, { weight: x }), '취약도 점수를 저장했습니다')} />점</label>
              <button className="btn btn-sm" aria-label={`${p.name} 삭제`} disabled={used || list.length <= 1} title={used ? '사용 중이라 삭제할 수 없습니다' : list.length <= 1 ? '최소 1개는 있어야 합니다' : '삭제'}
                onClick={() => { if (confirm(`'${p.name}'을(를) 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/protection/${enc(p.name)}`), '삭제했습니다') }}><Icon as={Trash2} size={14} /></button>
            </li>
          )
        })}
      </ul>
      <AddRow label="새 보호구분" placeholder="예: 차차상위" onAdd={n => cat.apply(() => api.post<Catalog>('/api/catalog/protection', { name: n, weight: w / 100 }), `'${n}'을(를) 추가했습니다`)}>
        <label className="flex items-center gap-1 text-xs">취약도 <input className="input !min-h-10 !w-20 text-right" type="number" min={0} max={100} step={5} aria-label="새 보호구분 취약도 점수" value={w} onChange={e => setW(Number(e.target.value))} />점</label>
      </AddRow>
    </section>
  )
}

function TypeRow({ t, selected, onlyOne, onSelect, cat }: {
  t: CatalogType; selected: boolean; onlyOne: boolean; onSelect: () => void; cat: ReturnType<typeof useCatalog>
}) {
  const [edit, setEdit] = useState(false)
  const [name, setName] = useState(t.name)
  const [short, setShort] = useState(t.short)
  const [icon, setIcon] = useState(t.icon)
  useEffect(() => { setName(t.name); setShort(t.short); setIcon(t.icon) }, [t.name, t.short, t.icon])
  const enc = encodeURIComponent
  const used = t.requests + t.resources + t.allocations

  if (edit) {
    return (
      <li className="rounded-xl border p-2.5" style={{ background: 'var(--surface-2)', borderColor: 'var(--sage)' }}>
        <form className="space-y-2" onSubmit={async e => {
          e.preventDefault()
          const ok = await cat.apply(() => api.patch<Catalog>(`/api/catalog/types/${enc(t.code)}`, { name: name.trim(), short: short.trim() || name.trim().slice(0, 12), icon }), `'${name.trim()}'(으)로 수정했습니다`)
          if (ok) setEdit(false)
        }}>
          <div className="grid grid-cols-2 gap-2">
            <input autoFocus className="input !min-h-9" placeholder="유형 이름" aria-label="유형 이름" maxLength={30} value={name} onChange={e => setName(e.target.value)} />
            <input className="input !min-h-9" placeholder="짧은 이름(칩 표시)" aria-label="줄임말" maxLength={12} value={short} onChange={e => setShort(e.target.value)} />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <select className="input !min-h-9 !w-auto text-xs" aria-label="아이콘" value={icon} onChange={e => setIcon(e.target.value)}>
              {TYPE_ICON_CHOICES.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
            <span className="chip"><TypeIcon type={t.code} icon={icon} size={14} />{short || name}</span>
            <div className="ml-auto flex gap-1">
              <button className="btn btn-sm btn-primary" disabled={!name.trim()}>저장</button>
              <button type="button" className="btn btn-sm" onClick={() => { setName(t.name); setShort(t.short); setIcon(t.icon); setEdit(false) }}>취소</button>
            </div>
          </div>
        </form>
      </li>
    )
  }

  return (
    <li className={`${rowCls} border-2 transition-colors`}
      style={selected ? { background: 'var(--sage-soft)', borderColor: 'var(--sage)' } : { background: 'var(--surface-2)', borderColor: 'transparent' }}>
      <button type="button" onClick={onSelect} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-lg text-left focus-visible:outline-offset-0">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg" style={{ background: 'var(--surface)' }}>
          <TypeIcon type={t.code} icon={t.icon} size={15} />
        </span>
        <span className="min-w-0 flex-1">
          <b className="block truncate text-sm">{t.name}</b>
          <span className="block text-xs" style={{ color: 'var(--muted)' }}>표시: {t.short} · 세부분류 {t.categories.length}개</span>
        </span>
      </button>
      <span className="shrink-0 text-xs" style={{ color: 'var(--muted)' }}>{used > 0 ? `사용 ${used}건` : '미사용'}</span>
      <button type="button" className="btn btn-sm !px-1.5" aria-label={`${t.name} 수정`} title="수정" onClick={() => setEdit(true)}><Icon as={Pencil} size={13} /></button>
      <button type="button" className="btn btn-sm" aria-label={`${t.name} 삭제`} disabled={used > 0 || onlyOne}
        title={used > 0 ? '사용 중이라 삭제할 수 없습니다' : onlyOne ? '최소 1개는 있어야 합니다' : '삭제'}
        onClick={() => { if (confirm(`'${t.name}' 유형과 세부분류를 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/types/${enc(t.code)}`), '유형을 삭제했습니다') }}>
        <Icon as={Trash2} size={14} />
      </button>
    </li>
  )
}

function ResourceTypeSection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const list = cat.data?.types ?? []
  const [selectedCode, setSelectedCode] = useState('')
  const [newName, setNewName] = useState('')
  const [newShort, setNewShort] = useState('')
  const [newIcon, setNewIcon] = useState('shapes')
  const enc = encodeURIComponent

  const selected = list.find(t => t.code === selectedCode) ?? list[0]
  useEffect(() => {
    if (selected && selected.code !== selectedCode) setSelectedCode(selected.code)
  }, [selected, selectedCode])

  const addType = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newName.trim()) return
    const ok = await cat.apply(
      () => api.post<Catalog>('/api/catalog/types', { name: newName.trim(), short: newShort.trim(), icon: newIcon }),
      `'${newName.trim()}' 유형을 추가했습니다`,
    )
    if (ok) { setNewName(''); setNewShort(''); setNewIcon('shapes') }
  }

  return (
    <section className="card space-y-3 p-4 xl:col-span-2">
      <div>
        <h2 className="font-bold">자원 유형 및 세부분류 <span className="chip">{list.length}종</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>
          자원과 요청에 쓰는 유형(예: 식사식품지원)과 각 유형에 속한 세부분류(예: 쌀·곡류)를 추가·수정·삭제합니다. 왼쪽에서 유형을 누르면 오른쪽에 해당 세부분류가 나타납니다.
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {/* 왼쪽: 자원 유형 */}
        <div className="space-y-3 rounded-xl border p-3" style={{ borderColor: 'var(--line)' }}>
          <h3 className="text-sm font-bold">1. 자원 유형</h3>
          <ul className="max-h-80 space-y-1.5 overflow-auto p-1">
            {list.map(t => (
              <TypeRow key={t.code} t={t} selected={selected?.code === t.code} onlyOne={list.length <= 1}
                onSelect={() => setSelectedCode(t.code)} cat={cat} />
            ))}
          </ul>
          <form className="space-y-2 border-t pt-3" style={{ borderColor: 'var(--line)' }} onSubmit={addType}>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input className="input !min-h-10" aria-label="새 유형 이름" placeholder="유형 이름 (예: 교육지원)" maxLength={30} value={newName} onChange={e => setNewName(e.target.value)} />
              <input className="input !min-h-10" aria-label="새 유형 짧은 이름" placeholder="짧은 이름 (예: 교육)" maxLength={12} value={newShort} onChange={e => setNewShort(e.target.value)} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select className="input !min-h-10 !w-auto text-sm" aria-label="새 유형 아이콘" value={newIcon} onChange={e => setNewIcon(e.target.value)}>
                {TYPE_ICON_CHOICES.map(c => <option key={c.key} value={c.key}>아이콘: {c.label}</option>)}
              </select>
              <span className="chip"><TypeIcon type="" icon={newIcon} size={14} />{newShort.trim() || newName.trim() || '미리보기'}</span>
              <button className="btn btn-primary ml-auto" disabled={!newName.trim()}><Icon as={Plus} size={16} />유형 추가</button>
            </div>
          </form>
        </div>

        {/* 오른쪽: 선택된 유형의 세부분류 */}
        <div className="space-y-3 rounded-xl border p-3" style={{ borderColor: 'var(--line)' }}>
          {selected ? (
            <>
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-bold">
                  <TypeIcon type={selected.code} icon={selected.icon} size={16} />
                  <span>2. {selected.name} 세부분류</span>
                  <span className="chip">{selected.categories.length}</span>
                </h3>
              </div>
              <ul className="max-h-80 space-y-1.5 overflow-auto p-1">
                {selected.categories.map(c => {
                  const used = c.requests + c.resources + c.allocations
                  const onlyOne = selected.categories.length <= 1
                  return (
                    <li key={c.code} className={rowCls} style={{ background: 'var(--surface-2)' }}>
                      <EditableName name={c.label}
                        onRename={lbl => cat.apply(() => api.patch<Catalog>(`/api/catalog/types/${enc(selected.code)}/categories/${enc(c.code)}`, { label: lbl }), `'${lbl}'(으)로 이름을 바꿨습니다`)} />
                      <span className="shrink-0 text-xs" style={{ color: 'var(--muted)' }}>{used > 0 ? `사용 ${used}건` : '미사용'}</span>
                      <button type="button" className="btn btn-sm" aria-label={`${c.label} 삭제`} disabled={used > 0 || onlyOne}
                        title={used > 0 ? '사용 중이라 삭제할 수 없습니다' : onlyOne ? '유형당 최소 1개는 있어야 합니다' : '삭제'}
                        onClick={() => { if (confirm(`'${c.label}' 세부분류를 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/types/${enc(selected.code)}/categories/${enc(c.code)}`), '세부분류를 삭제했습니다') }}>
                        <Icon as={Trash2} size={14} />
                      </button>
                    </li>
                  )
                })}
              </ul>
              <div className="border-t pt-3" style={{ borderColor: 'var(--line)' }}>
                <AddRow label="새 세부분류" placeholder={`'${selected.short}' 세부분류 추가 (예: 특식·도시락)`}
                  onAdd={lbl => cat.apply(() => api.post<Catalog>(`/api/catalog/types/${enc(selected.code)}/categories`, { label: lbl }), `'${lbl}' 세부분류를 추가했습니다`)} />
              </div>
            </>
          ) : (
            <p className="py-8 text-center text-sm" style={{ color: 'var(--muted)' }}>왼쪽에서 자원 유형을 선택하세요.</p>
          )}
        </div>
      </div>
    </section>
  )
}

function DataPanel() {
  const cat = useCatalog()
  if (!cat.data) return <p role="status">불러오는 중…</p>
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <ResourceTypeSection cat={cat} />
      <ProtectionSection cat={cat} />
      <DistrictSection cat={cat} />
    </div>
  )
}

/* ───────────── 시스템: 기관 표시·화면·AI·백업·감사 로그 ───────────── */
function SystemPanel() {
  const ui = useUi(); const qc = useQueryClient()
  const ai = useQuery({ queryKey: ['ai-status'], queryFn: () => api.get<AiStatus>('/api/ai/status'), refetchInterval: 8000 })
  const backups = useQuery({ queryKey: ['backups'], queryFn: () => api.get<{ name: string; size: number; at: string }[]>('/api/backups') })
  const audit = useQuery({ queryKey: ['audit'], queryFn: () => api.get<{ items: any[]; total: number }>('/api/audit?size=40') })
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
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

/* ───────────── 설정: 좌측 하위 메뉴 + 내용 ───────────── */
type Tab = 'rules' | 'data' | 'system'
const MENUS: { key: Tab; label: string; desc: string; icon: LucideIcon }[] = [
  { key: 'rules', label: '매칭 기준', desc: '점수 가중치 · 배분 규칙', icon: SlidersHorizontal },
  { key: 'data', label: '기준 정보', desc: '행정동 · 보호구분', icon: Database },
  { key: 'system', label: '시스템', desc: '기관 · 화면 · AI · 백업 · 로그', icon: Server },
]

export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>(() => {
    try { const t = sessionStorage.getItem('settings-tab'); if (MENUS.some(m => m.key === t)) return t as Tab } catch { /* 저장소를 못 쓰면 기본값 */ }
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
        {tab === 'data' && <DataPanel />}
        {tab === 'system' && <SystemPanel />}
      </div>
    </div>
  )
}
