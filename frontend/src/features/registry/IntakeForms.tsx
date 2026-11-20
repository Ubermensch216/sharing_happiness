import { useRef, useState } from 'react'
import { DistrictSelect, useTypeMeta } from '../../lib/useCodes'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs } from '../../api'
import { useUi } from '../../store'
import type { CodeTable, Page, TypeCode } from '../../types'
import { BirthDateInput, ColorPicker, Field, Modal, ProtChip, TypeChip } from '../../components/ui'
import { Icon, Sparkles, Camera, Check, TriangleAlert, Bot } from '../../components/icons'

interface Preview { source: string; type: TypeCode; category: string; needs: { type: TypeCode; category: string; item: string }[]
  urgency: number; tags: string[]; summary: string; confidence: number }
interface ResPreview { source: string; type: TypeCode | ''; category: string; description: string; quantity: number | null; tags: string[]; confidence: number; expires_at?: string }

function CategorySelect({ codes, type, value, onChange }: { codes?: CodeTable; type: string; value: string; onChange: (v: string) => void }) {
  const opts = codes?.categories[type] ?? []
  return (
    <select className="input" value={value} onChange={e => onChange(e.target.value)} aria-label="세부분류">
      <option value="">(자동: 기타)</option>
      {opts.map(o => <option key={o.code} value={o.code}>{o.label}</option>)}
    </select>
  )
}

export interface PersonRef { id: number; name: string; district: string; protection_class: string; birth_date?: string | null }

/** initial: 대상자 목록에서 바로 "요청 등록"을 눌렀을 때 그 사람을 미리 선택해 둔다. onSaved: 등록 성공 후 호출(창 닫기 등) */
export function RequestForm({ initial, onSaved }: { initial?: PersonRef; onSaved?: () => void }) {
  const ui = useUi(); const qc = useQueryClient()
  const { codes, types: allTypes, getType } = useTypeMeta()
  const [name, setName] = useState(initial?.name ?? ''); const [prot, setProt] = useState(initial?.protection_class ?? '일반'); const [district, setDistrict] = useState(initial?.district ?? '')
  const [birthDate, setBirthDate] = useState(initial?.birth_date ?? '')
  const [personId, setPersonId] = useState<number | null>(initial?.id ?? null)
  const [type, setType] = useState<TypeCode>('MF'); const [text, setText] = useState('')
  const [pv, setPv] = useState<Preview | null>(null); const [busy, setBusy] = useState(false)
  const [category, setCategory] = useState('')
  const found = useQuery({ queryKey: ['person-find', name], enabled: name.trim().length >= 2 && !personId,
    queryFn: () => api.get<Page<PersonRef>>(`/api/persons${qs({ q: name.trim(), size: 6, reveal: true })}`) })

  const analyze = async () => {
    if (!text.trim()) return ui.toast('error', '요청 문장을 입력하세요')
    setBusy(true)
    try {
      const p = await api.post<Preview>('/api/ai/parse/request', { text, type_hint: type })
      setPv(p); setCategory(p.category)
      if (p.type && p.type !== type) ui.toast('info', `문장 내용이 등록 유형과 다릅니다: ${getType(p.type).name}`)
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  const save = async () => {
    if (!personId && !name.trim()) return ui.toast('error', '대상자 이름을 입력하세요')
    setBusy(true)
    try {
      await api.post('/api/requests', { ...(personId ? { person_id: personId } : { person: { name: name.trim(), protection_class: prot, district: district.trim(), birth_date: birthDate || null } }),
        type: pv?.type || type, category: category || null, detail: text.trim() })
      ui.toast('ok', '요청을 등록했습니다. AI가 백그라운드에서 분석합니다.')
      setText(''); setPv(null); setName(''); setBirthDate(''); setPersonId(null); setCategory('')
      qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['manage'] })
      onSaved?.()
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <section className="card space-y-3 p-4">
        <h3 className="font-bold">① 누구의 요청인가요?</h3>
        <Field label="이름" hint="같은 이름이 있으면 아래에서 기존 대상자를 선택하세요(동명이인은 병합되지 않습니다)">
          <input className="input" value={name} onChange={e => { setName(e.target.value); setPersonId(null) }} placeholder="예: 김복순" />
        </Field>
        {found.data && found.data.items.length > 0 && !personId && (
          <ul className="space-y-1 text-sm">
            {found.data.items.map(p => (
              <li key={p.id}><button className="btn btn-sm w-full justify-between" onClick={() => { setPersonId(p.id); setName(p.name); setProt(p.protection_class); setDistrict(p.district); setBirthDate(p.birth_date ?? '') }}>
                <span>기존: {p.name} · {p.district}{p.birth_date ? ` · ${p.birth_date}` : ''}</span><ProtChip value={p.protection_class} /></button></li>
            ))}
          </ul>
        )}
        {personId && <p className="text-sm" style={{ color: 'var(--sage)' }}><Icon as={Check} size={15} /> 기존 대상자 #{personId} 로 등록합니다 <button className="underline" onClick={() => setPersonId(null)}>새 사람으로</button></p>}
        <div className="grid grid-cols-2 gap-2">
          <Field label="보호구분"><select className="input" disabled={!!personId} value={prot} onChange={e => setProt(e.target.value)}>{(codes?.protection_classes ?? ['기초수급', '차상위', '일반']).map(p => <option key={p}>{p}</option>)}</select></Field>
          <Field label="행정동"><DistrictSelect disabled={!!personId} value={district} districts={codes?.districts ?? []} onChange={setDistrict} /></Field>
        </div>
        <Field label="생년월일 (선택)"><BirthDateInput disabled={!!personId} value={birthDate} onChange={setBirthDate} /></Field>
        <h3 className="pt-2 font-bold">② 어떤 도움이 필요한가요?</h3>
        <Field label="등록 유형"><select className="input" value={type} onChange={e => setType(e.target.value as TypeCode)}>{allTypes.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}</select></Field>
        <Field label="요청 내용 (자유 문장)"><textarea className="input" rows={4} value={text} onChange={e => setText(e.target.value)} placeholder="예: 혼자 사시는 80대 어르신인데 보일러가 고장 나 난방비도 없고 쌀도 떨어졌어요" /></Field>
        <button className="btn btn-primary" onClick={analyze} disabled={busy}>{busy ? '분석 중…' : <><Icon as={Sparkles} size={15} />AI로 분석</>}</button>
      </section>
      <section className="card space-y-3 p-4" aria-live="polite">
        <h3 className="font-bold">③ 분석 미리보기</h3>
        {!pv ? <p className="text-sm" style={{ color: 'var(--muted)' }}>문장을 분석하면 유형·세부분류·긴급도가 여기에 나타납니다. 확인하고 고친 뒤 등록하세요.<br />분석 없이도 [등록]할 수 있으며, 등록 후 AI가 백그라운드로 분석합니다.</p> : (
          <>
            <div className="flex flex-wrap gap-1.5">{pv.needs.map((n, i) => <span key={i} className="inline-flex items-center gap-1"><TypeChip type={n.type} /><span className="chip">{codes?.categories[n.type]?.find(c => c.code === n.category)?.label ?? n.category}</span>{n.item && <span className="text-xs">“{n.item}”</span>}</span>)}</div>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="chip">긴급도 {pv.urgency}/5</span>
              {pv.tags.map(t => <span key={t} className="chip">{t}</span>)}
              <span className="chip" style={{ color: pv.confidence < 0.6 ? 'var(--warn)' : 'var(--sage)' }}>신뢰도 {Math.round(pv.confidence * 100)}%</span>
              <span className="chip">{pv.source === 'llm' ? <><Icon as={Sparkles} size={12} />AI</> : '규칙 분석'}</span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Field label="유형(수정 가능)"><select className="input" value={pv.type} onChange={e => { setPv({ ...pv, type: e.target.value as TypeCode }); setCategory('') }}>{allTypes.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}</select></Field>
              <Field label="세부분류(수정 가능)"><CategorySelect codes={codes} type={pv.type} value={category} onChange={setCategory} /></Field>
            </div>
          </>
        )}
        <button className="btn btn-primary w-full" onClick={save} disabled={busy || !text.trim()}>요청 등록</button>
      </section>
    </div>
  )
}

export function ResourceForm({ onSaved }: { onSaved?: () => void }) {
  const ui = useUi(); const qc = useQueryClient()
  const { codes, types: allTypes } = useTypeMeta()
  const [text, setText] = useState(''); const [pv, setPv] = useState<ResPreview | null>(null); const [busy, setBusy] = useState(false)
  const [f, setF] = useState({ donor: '', phone: '', addr: '', description: '', type: 'MF' as TypeCode, category: '', qty: 1, price: 0, expires: '', color: '' })
  const fileRef = useRef<HTMLInputElement>(null)
  const fill = (p: ResPreview) => { setPv(p); setF(s => ({ ...s, description: p.description || s.description, type: (p.type || s.type) as TypeCode, category: p.category || '', qty: p.quantity ?? s.qty, expires: p.expires_at || s.expires })) }
  const analyze = async () => {
    if (!text.trim()) return ui.toast('error', '문장을 입력하세요')
    setBusy(true); try { fill(await api.post<ResPreview>('/api/ai/parse/resource', { text })) } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  const photo = async (file: File) => {
    setBusy(true); try { fill(await api.upload<ResPreview>('/api/ai/parse/resource-photo', file)); ui.toast('ok', '사진에서 정보를 읽었습니다. 확인 후 등록하세요.') }
    catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  const save = async () => {
    if (!f.description.trim()) return ui.toast('error', '자원 내용을 입력하세요')
    setBusy(true)
    try {
      const made = await api.post<{ color?: string }>('/api/resources', { donor: f.donor.trim() ? { name: f.donor.trim(), phone: f.phone, addr: f.addr } : undefined, type: f.type, category: f.category || undefined,
        description: f.description.trim(), color: f.color, unit_price: f.price, qty_total: f.qty, expires_at: f.expires || undefined })
      if ((made.color ?? '') !== f.color) ui.toast('error', '자원은 등록됐지만 색상이 저장되지 않았습니다. 서버가 예전 버전이니 start.bat 을 닫았다가 다시 실행해 주세요.')
      else ui.toast('ok', '자원을 등록했습니다')
      setText(''); setPv(null); setF(s => ({ ...s, description: '', category: '', qty: 1, price: 0, expires: '' }))
      qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['manage'] })
      onSaved?.()
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <section className="card space-y-3 p-4">
        <h3 className="font-bold">기탁 내용 입력</h3>
        <Field label="문장으로 입력"><textarea className="input" rows={3} value={text} onChange={e => setText(e.target.value)} placeholder="예: 백미 10kg 5포대, 유통기한 2027-03-01" /></Field>
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={analyze} disabled={busy}><Icon as={Sparkles} size={15} />문장 분석</button>
          <button className="btn" onClick={() => fileRef.current?.click()} disabled={busy}><Icon as={Camera} size={15} />사진으로 채우기</button>
          <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={e => { const file = e.target.files?.[0]; if (file) photo(file); e.target.value = '' }} />
        </div>
        {pv && <p className="text-xs" style={{ color: 'var(--muted)' }}>분석: {pv.source === 'vision' ? '사진(AI 비전)' : pv.source === 'llm' ? 'AI' : '규칙'} · 신뢰도 {Math.round(pv.confidence * 100)}% — 아래 값을 확인·수정하세요.</p>}
        <div className="grid grid-cols-2 gap-2">
          <Field label="기탁자"><input className="input" value={f.donor} onChange={e => setF({ ...f, donor: e.target.value })} /></Field>
          <Field label="연락처"><input className="input" value={f.phone} onChange={e => setF({ ...f, phone: e.target.value })} /></Field>
        </div>
        <Field label="기탁자 주소"><input className="input" value={f.addr} onChange={e => setF({ ...f, addr: e.target.value })} /></Field>
      </section>
      <section className="card space-y-3 p-4">
        <h3 className="font-bold">자원 정보</h3>
        <Field label="자원 내용"><input className="input" value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="유형"><select className="input" value={f.type} onChange={e => setF({ ...f, type: e.target.value as TypeCode, category: '' })}>{allTypes.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}</select></Field>
          <Field label="세부분류"><CategorySelect codes={codes} type={f.type} value={f.category} onChange={v => setF({ ...f, category: v })} /></Field>
          <Field label="수량"><input className="input" type="number" min={1} value={f.qty} onChange={e => setF({ ...f, qty: Math.max(1, Number(e.target.value)) })} /></Field>
          <Field label="단가(원)"><input className="input" type="number" min={0} value={f.price} onChange={e => setF({ ...f, price: Math.max(0, Number(e.target.value)) })} /></Field>
        </div>
        <Field label="유통기한(선택)"><input className="input" type="date" value={f.expires} onChange={e => setF({ ...f, expires: e.target.value })} /></Field>
        <div><span className="mb-1 block text-sm font-semibold">카드 색상</span><ColorPicker value={f.color} onChange={color => setF({ ...f, color })} /></div>
        <button className="btn btn-primary w-full" onClick={save} disabled={busy}>자원 등록</button>
      </section>
    </div>
  )
}

interface ImportResult { kind: string; rows: number; unmapped_headers: string[]; ai_queued: number; report: any; [k: string]: any }
interface ExcelPreview {
  kind: string; rows: number; headers: string[]; unmapped_headers: string[]; fields: { field: string; label: string }[]
  suggestions: { source: string; suggestions: Record<string, string> }; sample: Record<string, string>[]
}
interface MapDialog { file: File; pv: ExcelPreview; choice: Record<string, string>; done: (m: Record<string, string> | null) => void }
const KIND_NAME: Record<string, string> = { beneficiaries: '대상자', resources: '자원', allocations: '배부' }

export function ExcelImport() {
  const ui = useUi(); const qc = useQueryClient()
  const [results, setResults] = useState<ImportResult[]>([]); const [busy, setBusy] = useState(false)
  const [dlg, setDlg] = useState<MapDialog | null>(null)
  const report = results.at(-1)?.report
  const dupFields = dlg ? Object.values(dlg.choice).filter(f => f !== 'ignore').filter((f, i, a) => a.indexOf(f) !== i) : []
  /** 인식 못한 헤더가 있으면 AI/규칙 추천 매핑을 보여 주고 사용자가 확인한 매핑만 적용한다 */
  const askMapping = (file: File, pv: ExcelPreview) => new Promise<Record<string, string> | null>(done => {
    const choice: Record<string, string> = {}
    pv.unmapped_headers.forEach(h => { choice[h] = pv.suggestions.suggestions[h] ?? 'ignore' })
    setDlg({ file, pv, choice, done })
  })
  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    setBusy(true)
    // 권장 순서: 대상자 → 자원 → 배부 (배부가 자원/요청에 ID 로 연결되도록)
    const order = (n: string) => /(benef|대상)/i.test(n) ? 0 : /(resource|자원)/i.test(n) ? 1 : 2
    const list = Array.from(files).sort((a, b) => order(a.name) - order(b.name))
    try {
      for (const f of list) {
        const pv = await api.upload<ExcelPreview>('/api/io/preview', f)
        let mapping: Record<string, string> | undefined
        if (pv.unmapped_headers.length) {
          const m = await askMapping(f, pv)
          if (m === null) { ui.toast('info', `${f.name}: 건너뛰었습니다`); continue }
          mapping = m
        }
        const r = await api.upload<ImportResult>('/api/io/import', f, mapping ? { mapping: JSON.stringify(mapping) } : {})
        setResults(s => [...s, r]); ui.toast('ok', `${f.name}: ${KIND_NAME[r.kind] ?? r.kind} ${r.rows}행 처리`)
      }
      qc.invalidateQueries()
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }
  return (
    <div className="space-y-4">
      <section className="card p-4">
        <h3 className="mb-1 font-bold">엑셀 가져오기</h3>
        <p className="mb-3 text-sm" style={{ color: 'var(--muted)' }}>기존 시스템의 엑셀(대상자·자원·배부) 3종을 한 번에 선택하세요. 헤더로 종류를 자동 판별하고, 같은 파일을 다시 가져와도 중복되지 않습니다. 가져오기 전 DB 백업이 자동 생성됩니다.</p>
        <label className="grid cursor-pointer place-items-center rounded-xl border-2 border-dashed p-8 text-center" style={{ borderColor: 'var(--line)' }}
          onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); upload(e.dataTransfer.files) }}>
          <span className="font-semibold">{busy ? '가져오는 중…' : '여기에 .xlsx 파일을 놓거나 클릭해서 선택'}</span>
          <input type="file" accept=".xlsx,.xlsm" multiple className="sr-only" disabled={busy} onChange={e => { upload(e.target.files); e.target.value = '' }} />
        </label>
      </section>
      {dlg && (
        <Modal title={`열 이름 확인: ${dlg.file.name}`} wide onClose={() => { dlg.done(null); setDlg(null) }}>
          <p className="mb-3 text-sm">인식하지 못한 열 {dlg.pv.unmapped_headers.length}개가 있습니다. {dlg.pv.suggestions.source === 'llm' ? 'AI가' : '규칙으로'} 추천한 연결을 확인하고 필요하면 바꾸세요. 연결하지 않은 열은 무시됩니다.</p>
          <table className="tbl">
            <thead><tr><th>엑셀 열 이름</th><th>예시 값</th><th>연결할 항목</th></tr></thead>
            <tbody>
              {dlg.pv.unmapped_headers.map(h => (
                <tr key={h}>
                  <td className="font-semibold">{h}</td>
                  <td className="max-w-40 truncate text-xs" style={{ color: 'var(--muted)' }}>{dlg.pv.sample[0]?.[h] ?? ''}</td>
                  <td><select className="input !min-h-9" aria-label={`${h} 연결 항목`} value={dlg.choice[h]} onChange={e => setDlg({ ...dlg, choice: { ...dlg.choice, [h]: e.target.value } })}>
                    <option value="ignore">(무시)</option>
                    {dlg.pv.fields.map(f => <option key={f.field} value={f.field}>{f.label}</option>)}
                  </select></td>
                </tr>
              ))}
            </tbody>
          </table>
          {dupFields.length > 0 && <p className="mt-3 text-sm font-semibold" role="alert" style={{ color: 'var(--danger)' }}><Icon as={TriangleAlert} size={15} /> 한 항목({dupFields.map(f => dlg.pv.fields.find(x => x.field === f)?.label ?? f).join(', ')})에 열이 둘 이상 연결되어 있습니다. 하나만 남기고 나머지는 (무시)로 바꾸세요.</p>}
          <div className="mt-4 flex justify-end gap-2">
            <button className="btn" onClick={() => { dlg.done(null); setDlg(null) }}>이 파일 건너뛰기</button>
            <button className="btn btn-primary" disabled={dupFields.length > 0} onClick={() => { dlg.done(dlg.choice); setDlg(null) }}>이 연결로 가져오기</button>
          </div>
        </Modal>
      )}
      {results.length > 0 && (
        <section className="card p-4" aria-live="polite">
          <h3 className="mb-2 font-bold">가져오기 결과</h3>
          <ul className="space-y-1 text-sm">
            {results.map((r, i) => (
              <li key={i}><b>{KIND_NAME[r.kind]}</b> {r.rows}행 →{' '}
                {Object.entries(r).filter(([k, v]) => typeof v === 'number' && !['rows', 'ai_queued'].includes(k)).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ')}
                {r.unmapped_headers.length > 0 && <span style={{ color: 'var(--warn)' }}> · 인식 못한 열: {r.unmapped_headers.join(', ')}</span>}</li>
            ))}
          </ul>
          {results.at(-1)!.ai_queued > 0 && <p className="mt-2 text-sm"><Icon as={Bot} size={15} /> AI 분석 {results.at(-1)!.ai_queued}건이 백그라운드에서 진행됩니다. 지금도 규칙 기반으로 바로 매칭할 수 있습니다.</p>}
        </section>
      )}
      {report && (
        <section className="card p-4">
          <h3 className="mb-2 font-bold">이관 리포트</h3>
          <div className="grid grid-cols-2 gap-2 text-center sm:grid-cols-5">
            {Object.entries(report.totals).map(([k, v]) => <div key={k} className="rounded-xl p-2" style={{ background: 'var(--surface-2)' }}><div className="text-xl font-bold">{String(v)}</div><div className="text-xs">{({ persons: '사람', requests: '요청', resources: '자원', donors: '기탁자', allocations: '배부' } as any)[k]}</div></div>)}
          </div>
          <ul className="mt-3 space-y-1 text-sm">
            <li>배부 → 자원 연결률 <b>{report.allocation_link.resource_link_rate === null ? '-' : `${Math.round(report.allocation_link.resource_link_rate * 100)}%`}</b> ({report.allocation_link.resource_linked}/{report.allocation_link.imported}), 요청 연결 {report.allocation_link.request_linked}건</li>
            <li>미해결 요청 {report.request_status.open ?? 0}건 · 해결 {report.request_status.fulfilled ?? 0}건</li>
            <li>동명이인 후보 <b>{report.same_name_candidates.length}</b>쌍 — 자동 병합하지 않고 서로 다른 사람으로 보존했습니다.</li>
            <li>자원 분류와 내용이 어긋난 의심 <b>{report.category_description_mismatch.length}</b>건 — AI 검토함에서 확인하세요.</li>
            <li>재고 초과 배부 {report.over_allocated_resources.length}건</li>
          </ul>
          {report.same_name_candidates.length > 0 && (
            <details className="mt-2 text-sm"><summary className="cursor-pointer font-semibold">동명이인 후보 보기</summary>
              <ul className="mt-1 grid gap-1 sm:grid-cols-2">{report.same_name_candidates.map((c: any) => <li key={c.name} className="rounded-lg p-2" style={{ background: 'var(--surface-2)' }}>{c.name}: {c.people.map((p: any) => `${p.district}/${p.protection_class}`).join(' · ')}</li>)}</ul>
            </details>
          )}
        </section>
      )}
    </div>
  )
}
