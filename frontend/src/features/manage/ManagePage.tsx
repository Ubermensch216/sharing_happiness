import { useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { useUi } from '../../store'
import type { AllocationData, CodeTable, Page, PersonCardData, ResourceCardData } from '../../types'
import { Field, Modal, Pager, ProtChip, TypeChip } from '../../components/ui'

interface PersonRow { id: number; name: string; protection_class: string; district: string; birth_year: number | null; phone: string; household_note: string; history_only: boolean }
type Tab = 'persons' | 'requests' | 'resources' | 'allocations'
const TABS: [Tab, string][] = [['persons', '대상자'], ['requests', '요청'], ['resources', '자원'], ['allocations', '배부 현황']]

function Table({ head, children, empty }: { head: string[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="card overflow-auto" style={{ maxHeight: '62vh' }}>
      <table className="tbl"><thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{children}</tbody></table>
      {empty && <p className="p-6 text-center text-sm" style={{ color: 'var(--muted)' }}>데이터가 없습니다.</p>}
    </div>
  )
}

function PersonEditor({ p, onClose, onSaved }: { p: Partial<PersonRow>; onClose: () => void; onSaved: () => void }) {
  const ui = useUi()
  const [f, setF] = useState({ name: p.name ?? '', protection_class: p.protection_class ?? '일반', district: p.district ?? '', household_note: p.household_note ?? '', phone: p.phone ?? '' })
  const save = async () => {
    try { p.id ? await api.patch(`/api/persons/${p.id}`, f) : await api.post('/api/persons', f); ui.toast('ok', '저장했습니다'); onSaved(); onClose() }
    catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title={p.id ? '대상자 수정' : '대상자 추가'} onClose={onClose}>
      <div className="space-y-3">
        <Field label="이름"><input className="input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="보호구분"><select className="input" value={f.protection_class} onChange={e => setF({ ...f, protection_class: e.target.value })}><option>기초수급</option><option>차상위</option><option>일반</option></select></Field>
          <Field label="행정동"><input className="input" value={f.district} onChange={e => setF({ ...f, district: e.target.value })} /></Field>
        </div>
        <Field label="연락처"><input className="input" value={f.phone} onChange={e => setF({ ...f, phone: e.target.value })} /></Field>
        <Field label="가구 메모"><textarea className="input" rows={2} value={f.household_note} onChange={e => setF({ ...f, household_note: e.target.value })} /></Field>
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>취소</button><button className="btn btn-primary" disabled={!f.name.trim()} onClick={save}>저장</button></div>
      </div>
    </Modal>
  )
}

function ResourceEditor({ r, codes, onClose, onSaved }: { r: ResourceCardData; codes?: CodeTable; onClose: () => void; onSaved: () => void }) {
  const ui = useUi()
  const [f, setF] = useState({ description: r.description, qty_total: r.qty_total, unit_price: r.unit_price, category: r.category, expires_at: r.expires_at ?? '' })
  const save = async () => {
    try { await api.patch(`/api/resources/${r.id}`, f); ui.toast('ok', '저장했습니다'); onSaved(); onClose() } catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title="자원 수정" onClose={onClose}>
      <div className="space-y-3">
        <Field label="자원 내용"><input className="input" value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="총 수량" hint={`이미 배부된 ${r.qty_allocated}개 미만으로는 줄일 수 없습니다`}><input className="input" type="number" min={r.qty_allocated || 1} value={f.qty_total} onChange={e => setF({ ...f, qty_total: Number(e.target.value) })} /></Field>
          <Field label="단가(원)"><input className="input" type="number" min={0} value={f.unit_price} onChange={e => setF({ ...f, unit_price: Number(e.target.value) })} /></Field>
          <Field label="세부분류"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}>{(codes?.categories[r.type] ?? []).map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></Field>
          <Field label="유통기한"><input className="input" type="date" value={f.expires_at} onChange={e => setF({ ...f, expires_at: e.target.value })} /></Field>
        </div>
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>취소</button><button className="btn btn-primary" onClick={save}>저장</button></div>
      </div>
    </Modal>
  )
}

export default function ManagePage() {
  const ui = useUi(); const qc = useQueryClient()
  const [tab, setTab] = useState<Tab>('persons')
  const [q, setQ] = useState(''); const [status, setStatus] = useState(''); const [page, setPage] = useState(1)
  const [editPerson, setEditPerson] = useState<Partial<PersonRow> | null>(null)
  const [editRes, setEditRes] = useState<ResourceCardData | null>(null)
  const codes = useQuery({ queryKey: ['codes'], queryFn: () => api.get<CodeTable>('/api/codes'), staleTime: Infinity }).data
  const size = 30
  const url = `/api/${tab}${qs({ q: tab === 'allocations' ? q : q, status: tab === 'persons' || tab === 'resources' ? '' : status, page, size })}`
  const list = useQuery({ queryKey: ['manage', tab, q, status, page], queryFn: () => api.get<Page<any>>(url),
    // 같은 탭 안에서(검색·페이지 이동)만 이전 데이터를 유지한다. 탭이 바뀌면 다른 종류의 행이 섞여 렌더가 깨지므로 버린다.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === tab ? prev : undefined) })
  const reload = () => { qc.invalidateQueries({ queryKey: ['manage'] }); qc.invalidateQueries({ queryKey: ['board'] }) }
  const items = list.data?.items ?? []
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); ui.toast('ok', ok); reload() } catch (e: any) { ui.toast('error', e.message) } }
  const switchTab = (t: Tab) => { setTab(t); setPage(1); setQ(''); setStatus('') }

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="tablist" className="flex gap-1.5">{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={`btn btn-sm ${tab === k ? 'btn-primary' : ''}`} onClick={() => switchTab(k)}>{l}</button>)}</div>
        <input className="input !min-h-9 w-48" placeholder="검색" aria-label="검색" value={q} onChange={e => { setQ(e.target.value); setPage(1) }} />
        {(tab === 'requests' || tab === 'allocations') && (
          <select className="input !min-h-9 w-32" aria-label="상태" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}>
            <option value="">전체 상태</option>
            {(tab === 'requests' ? ['open', 'matched', 'fulfilled', 'closed'] : ['draft', 'confirmed', 'delivered', 'cancelled']).map(s => <option key={s}>{s}</option>)}
          </select>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          {tab === 'persons' && <button className="btn btn-sm btn-primary" onClick={() => setEditPerson({})}>＋ 대상자</button>}
          {tab === 'allocations' && <>
            <a className="btn btn-sm" href={`/api/io/export?kind=distribution&month=${ui.month}`}>🖨 배부 명단(서명용)</a>
            <a className="btn btn-sm" href="/api/io/export?kind=allocations">배부 엑셀</a></>}
          {tab === 'persons' && <a className="btn btn-sm" href="/api/io/export?kind=beneficiaries">대상자 엑셀</a>}
          {tab === 'resources' && <a className="btn btn-sm" href="/api/io/export?kind=resources">자원 엑셀</a>}
        </div>
      </div>

      {tab === 'persons' && (
        <Table head={['이름', '보호구분', '행정동', '연락처', '메모', '']} empty={!items.length}>
          {(items as PersonRow[]).map(p => (
            <tr key={p.id}><td>{p.name}{p.history_only && <span className="chip ml-1" title="배부 이력에서만 발견된 사람">이력</span>}</td><td><ProtChip value={p.protection_class} /></td><td>{p.district}</td><td>{p.phone}</td><td className="max-w-48 truncate">{p.household_note}</td>
              <td className="whitespace-nowrap"><button className="btn btn-sm" onClick={() => setEditPerson(p)}>수정</button>{' '}
                <button className="btn btn-sm" onClick={() => confirm(`${p.name} 대상자를 삭제할까요?`) && act(() => api.del(`/api/persons/${p.id}`), '삭제했습니다')}>삭제</button></td></tr>
          ))}
        </Table>
      )}
      {tab === 'requests' && (
        <Table head={['이름', '유형', '내용', '요청일', '상태', 'AI', '']} empty={!items.length}>
          {(items as PersonCardData[] & { requested_at: string }[]).map((r: any) => (
            <tr key={r.id}><td>{r.name}</td><td><TypeChip type={r.type} /></td><td className="max-w-64 truncate" title={r.detail}>{r.detail}</td><td>{r.requested_at}</td>
              <td><select className="input !min-h-8 !px-1 text-xs" value={r.status} aria-label="상태 변경" onChange={e => act(() => api.patch(`/api/requests/${r.id}`, { status: e.target.value }), '상태를 바꿨습니다')}>
                {['open', 'matched', 'fulfilled', 'closed'].map(s => <option key={s}>{s}</option>)}</select></td>
              <td className="text-xs">{r.ai_status}{r.ai_urgency ? ` · 긴급${r.ai_urgency}` : ''}</td>
              <td><button className="btn btn-sm" onClick={() => confirm('이 요청을 삭제할까요?') && act(() => api.del(`/api/requests/${r.id}`), '삭제했습니다')}>삭제</button></td></tr>
          ))}
        </Table>
      )}
      {tab === 'resources' && (
        <Table head={['자원', '유형', '분류', '기탁자', '수량(배부/전체)', '유통기한', '']} empty={!items.length}>
          {(items as ResourceCardData[]).map(r => (
            <tr key={r.id}><td>{r.description}{r.review_reason && !r.reviewed && <span className="chip ml-1" style={{ color: 'var(--warn)' }} title={r.review_reason}>검토</span>}</td><td><TypeChip type={r.type} /></td><td>{r.category_label}</td><td>{r.donor?.name}</td>
              <td>{r.qty_allocated} / {r.qty_total}</td><td>{r.expires_at ?? '-'}</td>
              <td className="whitespace-nowrap"><button className="btn btn-sm" onClick={() => setEditRes(r)}>수정</button>{' '}
                <button className="btn btn-sm" onClick={() => confirm('이 자원을 삭제할까요?') && act(() => api.del(`/api/resources/${r.id}`), '삭제했습니다')}>삭제</button></td></tr>
          ))}
        </Table>
      )}
      {tab === 'allocations' && (
        <Table head={['월', '이름', '자원', '수량', '금액', '상태', '출처', '점수', '']} empty={!items.length}>
          {(items as AllocationData[]).map(a => (
            <tr key={a.id}><td>{a.month}</td><td>{a.person_name}</td><td>{a.type_icon} {a.description}{a.violations.length > 0 && <span title={a.rule_override_note}> ⚠</span>}</td><td>{a.qty}</td><td>{won(a.amount)}</td><td>{a.status}</td><td>{a.source}</td><td>{a.score ? Math.round(a.score) : ''}</td>
              <td className="whitespace-nowrap">{a.status === 'confirmed' && <button className="btn btn-sm" onClick={() => act(() => api.post(`/api/allocations/${a.id}/deliver`), '배부 완료 처리')}>배부완료</button>}{' '}
                {(a.status === 'confirmed' || a.status === 'delivered') && <button className="btn btn-sm" onClick={() => confirm('확정을 취소할까요? 재고가 복구됩니다.') && act(() => api.post(`/api/allocations/${a.id}/cancel?reason=${encodeURIComponent('관리 화면에서 취소')}`), '취소했습니다')}>취소</button>}</td></tr>
          ))}
        </Table>
      )}
      <Pager page={page} size={size} total={list.data?.total ?? 0} onPage={setPage} />
      {editPerson && <PersonEditor p={editPerson} onClose={() => setEditPerson(null)} onSaved={reload} />}
      {editRes && <ResourceEditor r={editRes} codes={codes} onClose={() => setEditRes(null)} onSaved={reload} />}
    </div>
  )
}
