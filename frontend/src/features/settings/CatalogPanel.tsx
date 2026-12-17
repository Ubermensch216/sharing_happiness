import { useEffect, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useUi } from '../../store'
import type { Settings } from '../../types'
import { Field, ProtChip } from '../../components/ui'
import { Icon, TypeIcon, TYPE_ICON_CHOICES, Pencil, Plus, Trash2 } from '../../components/icons'

interface CatalogCategory { code: string; label: string; requests: number; resources: number; allocations: number }
interface CatalogType { code: string; name: string; short: string; icon: string; requests: number; resources: number; allocations: number; categories: CatalogCategory[] }
interface CatalogItem { name: string; count: number }
interface CatalogQualificationGroup { group: string; items: CatalogItem[] }
interface Catalog {
  districts: { name: string; persons: number; donors: number }[]
  protection_classes: { name: string; weight: number; count: number }[]
  types: CatalogType[]
  qualifications: CatalogQualificationGroup[]
  disability_types: CatalogItem[]
  disability_grades: CatalogItem[]
}

const rowCls = 'flex items-center gap-2 rounded-xl px-3 py-2'
const enc = encodeURIComponent

function useCatalog() {
  const ui = useUi(); const qc = useQueryClient()
  const q = useQuery({ queryKey: ['catalog'], queryFn: () => api.get<Catalog>('/api/catalog') })
  const apply = async (fn: () => Promise<Catalog>, ok: string): Promise<boolean> => {
    try { qc.setQueryData(['catalog'], await fn()); qc.invalidateQueries(); ui.toast('ok', ok); return true }
    catch (e: any) { ui.toast('error', e.message); return false }
  }
  return { data: q.data, apply }
}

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

function AddRow({ label, placeholder, maxLength = 40, onAdd, children }: { label: string; placeholder: string; maxLength?: number; onAdd: (name: string) => Promise<boolean>; children?: ReactNode }) {
  const [v, setV] = useState('')
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={async e => { e.preventDefault(); if (v.trim() && await onAdd(v.trim())) setV('') }}>
      <input className="input !min-h-10 min-w-40 flex-1" aria-label={label} placeholder={placeholder} maxLength={maxLength} value={v} onChange={e => setV(e.target.value)} />
      {children}
      <button className="btn btn-primary" disabled={!v.trim()}><Icon as={Plus} size={16} />추가</button>
    </form>
  )
}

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

function DistrictSection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const ui = useUi(); const qc = useQueryClient()
  const sq = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/api/settings') })
  const [adj, setAdj] = useState('')
  useEffect(() => { if (sq.data) setAdj(sq.data.district_adjacency.map(p => p.join(',')).join('\n')) }, [sq.data])
  const list = cat.data?.districts ?? []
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
  const [name, setName] = useState(t.name); const [short, setShort] = useState(t.short); const [icon, setIcon] = useState(t.icon)
  useEffect(() => { setName(t.name); setShort(t.short); setIcon(t.icon) }, [t.name, t.short, t.icon])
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
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg" style={{ background: 'var(--surface)' }}><TypeIcon type={t.code} icon={t.icon} size={15} /></span>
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
  const [newName, setNewName] = useState(''); const [newShort, setNewShort] = useState(''); const [newIcon, setNewIcon] = useState('shapes')
  const selected = list.find(t => t.code === selectedCode) ?? list[0]
  useEffect(() => { if (selected && selected.code !== selectedCode) setSelectedCode(selected.code) }, [selected, selectedCode])

  const addType = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newName.trim()) return
    const ok = await cat.apply(() => api.post<Catalog>('/api/catalog/types', { name: newName.trim(), short: newShort.trim(), icon: newIcon }), `'${newName.trim()}' 유형을 추가했습니다`)
    if (ok) { setNewName(''); setNewShort(''); setNewIcon('shapes') }
  }

  return (
    <section className="card space-y-3 p-4 xl:col-span-2">
      <div>
        <h2 className="font-bold">자원 유형 및 세부분류 <span className="chip">{list.length}종</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>자원과 요청에 쓰는 유형(예: 식사식품지원)과 각 유형에 속한 세부분류(예: 쌀·곡류)를 추가·수정·삭제합니다. 왼쪽에서 유형을 누르면 오른쪽에 해당 세부분류가 나타납니다.</p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-3 rounded-xl border p-3" style={{ borderColor: 'var(--line)' }}>
          <h3 className="text-sm font-bold">1. 자원 유형</h3>
          <ul className="max-h-80 space-y-1.5 overflow-auto p-1">
            {list.map(t => <TypeRow key={t.code} t={t} selected={selected?.code === t.code} onlyOne={list.length <= 1} onSelect={() => setSelectedCode(t.code)} cat={cat} />)}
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

function SimpleCatalogColumn({ title, items, addLabel, placeholder, maxLength, onAdd, onRename, onDelete }: {
  title: string
  items: CatalogItem[]
  addLabel: string
  placeholder: string
  maxLength: number
  onAdd: (name: string) => Promise<boolean>
  onRename: (old: string, next: string) => Promise<boolean>
  onDelete: (name: string) => void
}) {
  return (
    <div className="flex flex-col justify-between space-y-3 rounded-xl border p-3" style={{ borderColor: 'var(--line)' }}>
      <div className="space-y-2.5">
        <h3 className="flex items-center gap-1.5 text-sm font-bold">
          <span>{title}</span>
          <span className="chip">{items.length}</span>
        </h3>
        <ul className="max-h-80 space-y-1.5 overflow-auto p-1">
          {items.length === 0 && <li className="py-3 text-center text-sm" style={{ color: 'var(--muted)' }}>등록된 항목이 없습니다.</li>}
          {items.map(item => {
            const used = item.count > 0
            return (
              <li key={item.name} className={rowCls} style={{ background: 'var(--surface-2)' }}>
                <EditableName name={item.name} onRename={n => onRename(item.name, n)} />
                <span className="shrink-0 text-xs" style={{ color: 'var(--muted)' }}>{item.count}명</span>
                <button type="button" className="btn btn-sm" aria-label={`${item.name} 삭제`} disabled={used}
                  title={used ? '사용 중이라 삭제할 수 없습니다' : '삭제'} onClick={() => onDelete(item.name)}>
                  <Icon as={Trash2} size={14} />
                </button>
              </li>
            )
          })}
        </ul>
      </div>
      <div className="border-t pt-3" style={{ borderColor: 'var(--line)' }}>
        <AddRow label={addLabel} placeholder={placeholder} maxLength={maxLength} onAdd={onAdd} />
      </div>
    </div>
  )
}

function QualificationSection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const groups = cat.data?.qualifications ?? []
  const total = groups.reduce((acc, g) => acc + g.items.length, 0)
  return (
    <section className="card space-y-3 p-4 xl:col-span-2">
      <div>
        <h2 className="font-bold">복지 자격명 (수급자 · 차상위) <span className="chip">{total}종</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>
          대상자 등록·명부 엑셀 가져오기에 쓰이는 자격명을 관리합니다. 이름을 바꾸면 해당 자격을 가진 대상자의 목록·자격분류도 함께 갱신되며, 사용 중인 항목은 삭제할 수 없습니다.
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {groups.map((g, i) => (
          <SimpleCatalogColumn key={g.group} title={`${i + 1}. ${g.group}`} items={g.items}
            addLabel={`새 ${g.group} 자격명`}
            placeholder={g.group === '수급자' ? '예: 기초해산급여' : '예: 한부모가족'}
            maxLength={40}
            onAdd={n => cat.apply(() => api.post<Catalog>(`/api/catalog/qualifications/${enc(g.group)}`, { name: n }), `'${n}'을(를) 추가했습니다`)}
            onRename={(old, n) => cat.apply(() => api.patch<Catalog>(`/api/catalog/qualifications/${enc(g.group)}/${enc(old)}`, { name: n }), `'${n}'(으)로 이름을 바꿨습니다`)}
            onDelete={name => { if (confirm(`'${name}' 자격명을 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/qualifications/${enc(g.group)}/${enc(name)}`), '자격명을 삭제했습니다') }} />
        ))}
      </div>
    </section>
  )
}

function DisabilitySection({ cat }: { cat: ReturnType<typeof useCatalog> }) {
  const types = cat.data?.disability_types ?? []
  const grades = cat.data?.disability_grades ?? []
  return (
    <section className="card space-y-3 p-4 xl:col-span-2">
      <div>
        <h2 className="font-bold">장애유형 및 장애정도 <span className="chip">유형 {types.length} · 정도 {grades.length}</span></h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--muted)' }}>
          대상자 장애 정보 선택 목록입니다. 이름을 바꾸면 해당 값을 가진 대상자 정보도 함께 바뀌며, 사용 중인 항목은 삭제할 수 없습니다.
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <SimpleCatalogColumn title="1. 장애유형" items={types}
          addLabel="새 장애유형" placeholder="예: 희귀난치성장애" maxLength={20}
          onAdd={n => cat.apply(() => api.post<Catalog>('/api/catalog/disability-types', { name: n }), `'${n}'을(를) 추가했습니다`)}
          onRename={(old, n) => cat.apply(() => api.patch<Catalog>(`/api/catalog/disability-types/${enc(old)}`, { name: n }), `'${n}'(으)로 이름을 바꿨습니다`)}
          onDelete={name => { if (confirm(`'${name}' 장애유형을 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/disability-types/${enc(name)}`), '장애유형을 삭제했습니다') }} />
        <SimpleCatalogColumn title="2. 장애정도" items={grades}
          addLabel="새 장애정도" placeholder="예: 미등록" maxLength={20}
          onAdd={n => cat.apply(() => api.post<Catalog>('/api/catalog/disability-grades', { name: n }), `'${n}'을(를) 추가했습니다`)}
          onRename={(old, n) => cat.apply(() => api.patch<Catalog>(`/api/catalog/disability-grades/${enc(old)}`, { name: n }), `'${n}'(으)로 이름을 바꿨습니다`)}
          onDelete={name => { if (confirm(`'${name}' 장애정도를 삭제할까요?`)) cat.apply(() => api.del<Catalog>(`/api/catalog/disability-grades/${enc(name)}`), '장애정도를 삭제했습니다') }} />
      </div>
    </section>
  )
}

export function CatalogPanel() {
  const cat = useCatalog()
  if (!cat.data) return <p role="status">불러오는 중…</p>
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <ResourceTypeSection cat={cat} />
      <QualificationSection cat={cat} />
      <DisabilitySection cat={cat} />
      <ProtectionSection cat={cat} />
      <DistrictSection cat={cat} />
    </div>
  )
}
