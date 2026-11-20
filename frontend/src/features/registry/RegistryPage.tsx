import { useEffect, useState, type ReactNode } from 'react'
import { useCodes, DistrictSelect, useTypeMeta } from '../../lib/useCodes'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { useUi, type RegistryTab } from '../../store'
import type { AllocationData, CodeTable, Page, PersonCardData, ResourceCardData } from '../../types'
import { BirthDateInput, ColorPicker, Empty, Field, Modal, Pager, ProtChip, TypeChip, calcAge } from '../../components/ui'
import { colorVar, resourceCode } from '../../design/tokens'
import { Icon, TypeIcon, ClipboardPen, Package, Users, Truck, Download, Printer, Plus, Columns3, TriangleAlert, ChevronUp, ChevronDown, ArrowUpDown, type LucideIcon } from '../../components/icons'
import { ExcelImport, ResourceForm } from './IntakeForms'

interface PersonRow { id: number; name: string; protection_class: string; district: string; birth_year: number | null; birth_date: string | null; phone: string; household_note: string; history_only: boolean }
type ListTab = Exclude<RegistryTab, 'import'>
const TABS: [ListTab, LucideIcon, string][] = [['requests', ClipboardPen, '요청'], ['resources', Package, '자원'], ['persons', Users, '대상자'], ['allocations', Truck, '배부 현황']]
const STATUS_LABEL: Record<string, string> = { open: '대기', matched: '매칭됨', fulfilled: '해결', closed: '종료', draft: '초안', confirmed: '확정', delivered: '배부완료', cancelled: '취소' }
const REQUEST_STATUS = ['open', 'matched', 'fulfilled', 'closed']
const ALLOCATION_STATUS = ['draft', 'confirmed', 'delivered', 'cancelled']
const SEARCH_HINT: Record<ListTab, string> = { persons: '이름 검색', requests: '이름·요청 내용 검색', resources: '자원 ID·자원명·기탁자 검색', allocations: '이름·자원 검색' }

type Col = { label: string; sort?: string }

function Table({ cols, sort, order, onSort, children, empty }: {
  cols: (string | Col)[]; sort: string; order: 'asc' | 'desc'; onSort: (key: string) => void
  children: ReactNode; empty?: boolean
}) {
  return (
    <div className="card overflow-auto" style={{ maxHeight: '62vh' }}>
      <table className="tbl">
        <thead>
          <tr>
            {cols.map((raw, i) => {
              const c = typeof raw === 'string' ? { label: raw } : raw
              if (!c.sort) return <th key={c.label || i}>{c.label}</th>
              const active = sort === c.sort
              return (
                <th key={c.sort} aria-sort={active ? (order === 'asc' ? 'ascending' : 'descending') : 'none'}>
                  <button type="button" onClick={() => onSort(c.sort!)}
                    className="group inline-flex cursor-pointer items-center gap-1 whitespace-nowrap font-bold hover:opacity-80">
                    <span>{c.label}</span>
                    <Icon as={active ? (order === 'asc' ? ChevronUp : ChevronDown) : ArrowUpDown} size={14}
                      className={active ? '' : 'opacity-35 transition-opacity group-hover:opacity-80'}
                      style={active ? { color: 'var(--sage)' } : undefined} />
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
      {empty && <p className="p-6 text-center text-sm" style={{ color: 'var(--muted)' }}>데이터가 없습니다.</p>}
    </div>
  )
}

function PersonEditor({ p, onClose, onSaved }: { p: Partial<PersonRow>; onClose: () => void; onSaved: () => void }) {
  const ui = useUi(); const codes = useCodes()
  const [f, setF] = useState({ name: p.name ?? '', protection_class: p.protection_class ?? '일반', district: p.district ?? '', birth_date: p.birth_date ?? '', household_note: p.household_note ?? '', phone: p.phone ?? '' })
  const save = async () => {
    const body = { ...f, birth_date: f.birth_date || null }
    try { p.id ? await api.patch(`/api/persons/${p.id}`, body) : await api.post('/api/persons', body); ui.toast('ok', '저장했습니다'); onSaved(); onClose() }
    catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title={p.id ? '대상자 수정' : '대상자 추가'} onClose={onClose}>
      <div className="space-y-3">
        <Field label="이름"><input className="input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="보호구분"><select className="input" value={f.protection_class} onChange={e => setF({ ...f, protection_class: e.target.value })}>{(codes?.protection_classes ?? ['기초수급', '차상위', '일반']).map(c => <option key={c}>{c}</option>)}</select></Field>
          <Field label="행정동"><DistrictSelect value={f.district} districts={codes?.districts ?? []} onChange={v => setF({ ...f, district: v })} /></Field>
        </div>
        <Field label="생년월일" hint="숫자 8자리(19520315) 또는 6자리(520315) 입력, 또는 아래 년·월·일 선택">
          <BirthDateInput value={f.birth_date} onChange={birth_date => setF({ ...f, birth_date })} />
        </Field>
        <Field label="연락처"><input className="input" value={f.phone} onChange={e => setF({ ...f, phone: e.target.value })} /></Field>
        <Field label="가구 메모"><textarea className="input" rows={2} value={f.household_note} onChange={e => setF({ ...f, household_note: e.target.value })} /></Field>
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>취소</button><button className="btn btn-primary" disabled={!f.name.trim()} onClick={save}>저장</button></div>
      </div>
    </Modal>
  )
}

function ResourceEditor({ r, codes, onClose, onSaved }: { r: ResourceCardData; codes?: CodeTable; onClose: () => void; onSaved: () => void }) {
  const ui = useUi()
  const [f, setF] = useState({ description: r.description, qty_total: r.qty_total, unit_price: r.unit_price, category: r.category, expires_at: r.expires_at ?? '', color: r.color ?? '' })
  const save = async () => {
    try {
      const out = await api.patch<ResourceCardData>(`/api/resources/${r.id}`, f)
      onSaved()
      // 서버가 예전 버전이면 새 항목(색상)을 말없이 무시한다 → 저장된 척하지 않고 알려 준다
      if ((out.color ?? '') !== f.color) { ui.toast('error', '색상이 저장되지 않았습니다. 서버가 예전 버전이니 start.bat 을 닫았다가 다시 실행해 주세요.'); return }
      ui.toast('ok', '저장했습니다'); onClose()
    } catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title={`자원 수정 · ${resourceCode(r.id)}`} onClose={onClose}>
      <div className="space-y-3">
        <Field label="자원 내용"><input className="input" value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="총 수량" hint={`이미 배부된 ${r.qty_allocated}개 미만으로는 줄일 수 없습니다`}><input className="input" type="number" min={r.qty_allocated || 1} value={f.qty_total} onChange={e => setF({ ...f, qty_total: Number(e.target.value) })} /></Field>
          <Field label="단가(원)"><input className="input" type="number" min={0} value={f.unit_price} onChange={e => setF({ ...f, unit_price: Number(e.target.value) })} /></Field>
          <Field label="세부분류"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}>{(codes?.categories[r.type] ?? []).map(c => <option key={c.code} value={c.code}>{c.label}</option>)}</select></Field>
          <Field label="유통기한"><input className="input" type="date" value={f.expires_at} onChange={e => setF({ ...f, expires_at: e.target.value })} /></Field>
        </div>
        <div><span className="mb-1 block text-sm font-semibold">카드 색상</span><ColorPicker value={f.color} onChange={color => setF({ ...f, color })} /></div>
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>취소</button><button className="btn btn-primary" onClick={save}>저장</button></div>
      </div>
    </Modal>
  )
}

type Dialog = { kind: 'resource' } | null

/** 탭별 전체 건수. 훅 호출 순서가 항상 같도록 탭마다 개별 useQuery 를 쓴다. */
function useCount(kind: ListTab) {
  return useQuery({ queryKey: ['manage', 'count', kind], queryFn: () => api.get<Page<unknown>>(`/api/${kind}${qs({ page: 1, size: 1 })}`) }).data?.total
}

export default function RegistryPage() {
  const ui = useUi(); const qc = useQueryClient()
  const { getType } = useTypeMeta()
  const tab = ui.registryTab
  const [q, setQ] = useState(() => ui.registryFilter?.q ?? '')
  const [status, setStatus] = useState(() => ui.registryFilter?.status ?? '')
  const [page, setPage] = useState(1)
  const [monthFilter, setMonthFilter] = useState(() => ui.registryFilter?.month ?? '')
  const [typeFilter, setTypeFilter] = useState<string>(() => ui.registryFilter?.type ?? '')
  const [onlyFree, setOnlyFree] = useState(() => !!ui.registryFilter?.onlyFree)
  const [sort, setSort] = useState(''); const [order, setOrder] = useState<'asc' | 'desc'>('asc')
  const [editPerson, setEditPerson] = useState<Partial<PersonRow> | null>(null)
  const [editRes, setEditRes] = useState<ResourceCardData | null>(null)
  const [dialog, setDialog] = useState<Dialog>(null)
  const codes = useQuery({ queryKey: ['codes'], queryFn: () => api.get<CodeTable>('/api/codes'), staleTime: Infinity }).data
  const size = 30
  const isList = tab !== 'import'

  useEffect(() => {
    if (!ui.registryFilter) return
    const f = ui.registryFilter
    setQ(f.q ?? '')
    setStatus(f.status ?? '')
    setMonthFilter(f.month ?? '')
    setTypeFilter(f.type ?? '')
    setOnlyFree(!!f.onlyFree)
    setPage(1)
    setSort('')
    setOrder('asc')
    ui.set({ registryFilter: null })
  }, [ui.registryFilter, ui])

  // 탭마다 전체 건수를 보여 줘서 "어디에 무엇이 얼마나 있는지"를 한눈에 알 수 있게 한다
  const counts: Record<ListTab, number | undefined> = { requests: useCount('requests'), resources: useCount('resources'), persons: useCount('persons'), allocations: useCount('allocations') }
  const everythingEmpty = TABS.every(([k]) => counts[k] === 0)

  const url = `/api/${isList ? tab : 'persons'}${qs({
    q,
    status: tab === 'requests' || tab === 'allocations' ? status : '',
    month: tab === 'requests' || tab === 'allocations' ? monthFilter : '',
    type: tab === 'requests' || tab === 'resources' || tab === 'allocations' ? typeFilter : '',
    only_free: tab === 'resources' && onlyFree ? 'true' : '',
    sort, order, page, size,
  })}`
  const list = useQuery({ queryKey: ['manage', tab, q, status, monthFilter, typeFilter, onlyFree, sort, order, page], enabled: isList, queryFn: () => api.get<Page<any>>(url),
    // 같은 탭 안에서(검색·정렬·페이지 이동)만 이전 데이터를 유지한다. 탭이 바뀌면 다른 종류의 행이 섞여 렌더가 깨지므로 버린다.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === tab ? prev : undefined) })
  const reload = () => { qc.invalidateQueries({ queryKey: ['manage'] }); qc.invalidateQueries({ queryKey: ['board'] }) }
  const items = list.data?.items ?? []
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); ui.toast('ok', ok); reload() } catch (e: any) { ui.toast('error', e.message) } }
  const clearFilters = () => { setQ(''); setStatus(''); setMonthFilter(''); setTypeFilter(''); setOnlyFree(false); setPage(1) }
  const switchTab = (t: RegistryTab) => { ui.set({ registryTab: t }); clearFilters(); setSort(''); setOrder('asc') }
  const toggleSort = (key: string) => {
    if (sort === key) setOrder(o => (o === 'asc' ? 'desc' : 'asc'))
    else { setSort(key); setOrder('asc') }
    setPage(1)
  }
  const closeDialog = () => setDialog(null)
  const filtering = !!q || !!status || !!monthFilter || !!typeFilter || onlyFree

  /** 목록이 비었을 때: 필터 때문이면 필터 해제를, 진짜 비었으면 바로 등록할 수 있는 버튼을 보여 준다 */
  const emptyBox = (noun: string, cta?: { label: string; onClick: () => void }) => (
    <Empty>
      <p className="mb-3">{filtering ? '조건에 맞는 항목이 없습니다.' : `등록된 ${noun}이(가) 없습니다.`}</p>
      {filtering
        ? <button className="btn btn-sm" onClick={clearFilters}>검색·필터 지우기</button>
        : cta && <button className="btn btn-primary" onClick={cta.onClick}>{cta.label}</button>}
    </Empty>
  )

  return (
    <div>
      {/* 1단: 무엇을 보고/등록할지 고르는 탭(건수 표시) + 일괄 가져오기 */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="등록/관리 항목" className="flex flex-wrap gap-1.5">
          {TABS.map(([k, TabIcon, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={`btn ${tab === k ? 'btn-primary' : ''}`} onClick={() => switchTab(k)}>
              <Icon as={TabIcon} size={16} />{label}
              {counts[k] !== undefined && <span className="chip" style={tab === k ? { background: 'transparent', color: 'inherit', borderColor: 'currentColor' } : undefined}>{counts[k]!.toLocaleString()}</span>}
            </button>
          ))}
        </div>
        <button role="tab" aria-selected={tab === 'import'} className={`btn ml-auto ${tab === 'import' ? 'btn-primary' : ''}`} onClick={() => switchTab('import')}
          title="기존 엑셀(대상자·자원·배부)을 한 번에 가져옵니다"><Icon as={Download} size={16} />엑셀 가져오기</button>
      </div>

      {everythingEmpty && tab !== 'import' && (
        <div className="card mb-3 flex flex-wrap items-center justify-between gap-3 p-4" style={{ background: 'var(--accent-soft)' }}>
          <p className="text-sm"><b>처음 시작하시나요?</b> 기존 엑셀이 있으면 한 번에 가져오고, 없으면 요청·자원을 하나씩 등록하세요.</p>
          <div className="flex gap-2">
            <button className="btn btn-sm btn-primary" onClick={() => switchTab('import')}><Icon as={Download} size={15} />엑셀 가져오기</button>
            <button className="btn btn-sm" onClick={() => ui.set({ page: 'intake', intakePerson: null })}><Icon as={ClipboardPen} size={15} />요청 등록</button>
            <button className="btn btn-sm" onClick={() => setDialog({ kind: 'resource' })}><Icon as={Package} size={15} />자원 등록</button>
          </div>
        </div>
      )}

      {tab === 'import' ? <ExcelImport /> : (
        <>
          {/* 2단: 현재 탭의 검색·상태 선택·버튼을 모든 탭에서 같은 한 행으로. 주요 CTA(btn-primary)만 강조 색을 쓰고 나머지는 보조 버튼 */}
          <div className="toolbar mb-3">
            <input className="input toolbar-search" type="search" placeholder={SEARCH_HINT[tab]} aria-label="검색" value={q} onChange={e => { setQ(e.target.value); setPage(1) }} />
            {(tab === 'requests' || tab === 'allocations') && (
              <select className="input" aria-label="상태" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}>
                <option value="">전체 상태</option>
                {tab === 'requests' && <option value="open,matched">미해결 전체(대기·매칭됨)</option>}
                {tab === 'allocations' && <option value="confirmed,delivered">확정·배부완료</option>}
                {(tab === 'requests' ? REQUEST_STATUS : ALLOCATION_STATUS).map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
              </select>
            )}
            <div className="toolbar-actions">
              {tab === 'requests' && <button className="btn btn-sm btn-primary" onClick={() => ui.set({ page: 'intake', intakePerson: null })}><Icon as={Plus} size={15} />요청 등록</button>}
              {tab === 'resources' && <button className="btn btn-sm btn-primary" onClick={() => setDialog({ kind: 'resource' })}><Icon as={Plus} size={15} />자원 등록</button>}
              {tab === 'persons' && <button className="btn btn-sm btn-primary" onClick={() => setEditPerson({})}><Icon as={Plus} size={15} />대상자 추가</button>}
              {tab === 'allocations' && <>
                <a className="btn btn-sm btn-primary" href={`/api/io/export?kind=distribution&month=${ui.month}`}><Icon as={Printer} size={15} />배부 명단(서명용)</a>
                <a className="btn btn-sm" href="/api/io/export?kind=allocations">배부 엑셀</a></>}
              {tab === 'persons' && <a className="btn btn-sm" href="/api/io/export?kind=beneficiaries">대상자 엑셀</a>}
              {tab === 'resources' && <a className="btn btn-sm" href="/api/io/export?kind=resources">자원 엑셀</a>}
            </div>
          </div>
          {(monthFilter || typeFilter || onlyFree) && (
            <div className="mb-3 flex flex-wrap items-center gap-1.5 text-xs" style={{ color: 'var(--muted)' }}>
              <span>적용된 필터:</span>
              {monthFilter && <button type="button" className="chip cursor-pointer" onClick={() => { setMonthFilter(''); setPage(1) }}>월: {monthFilter} ×</button>}
              {typeFilter && <button type="button" className="chip cursor-pointer" onClick={() => { setTypeFilter(''); setPage(1) }}>유형: {getType(typeFilter).short} ×</button>}
              {onlyFree && <button type="button" className="chip cursor-pointer" onClick={() => { setOnlyFree(false); setPage(1) }}>재고 있는 자원만 ×</button>}
              <button type="button" className="underline" onClick={clearFilters}>모두 해제</button>
            </div>
          )}
          {tab === 'allocations' && <p className="mb-3 text-sm" style={{ color: 'var(--muted)' }}>배부는 <button className="underline font-semibold" onClick={() => ui.set({ page: 'board' })}><Icon as={Columns3} size={14} /> 매칭 보드</button>에서 요청과 자원을 이어 만듭니다. 여기서는 확정된 배부를 완료·취소 처리하고 명단을 출력합니다.</p>}

          {tab === 'persons' && items.length > 0 && (
            <Table sort={sort} order={order} onSort={toggleSort} cols={[
              { label: '이름', sort: 'name' }, { label: '생년월일', sort: 'birth_date' },
              { label: '보호구분', sort: 'protection_class' }, { label: '행정동', sort: 'district' },
              { label: '연락처', sort: 'phone' }, { label: '메모', sort: 'household_note' }, '',
            ]}>
              {(items as PersonRow[]).map(p => {
                const age = calcAge(p.birth_date)
                return (
                  <tr key={p.id}>
                    <td>{p.name}{p.history_only && <span className="chip ml-1" title="배부 이력에서만 발견된 사람">이력</span>}</td>
                    <td className="whitespace-nowrap">
                      {p.birth_date
                        ? <>{p.birth_date}{age !== null && <span className="ml-1 text-xs" style={{ color: 'var(--muted)' }}>(만 {age}세)</span>}</>
                        : p.birth_year ? <span style={{ color: 'var(--muted)' }}>{p.birth_year}년생</span> : '-'}
                    </td>
                    <td><ProtChip value={p.protection_class} /></td><td>{p.district}</td><td>{p.phone}</td><td className="max-w-48 truncate">{p.household_note}</td>
                    <td className="whitespace-nowrap">
                      <button className="btn btn-sm btn-primary" title={`${p.name}님의 도움 요청 등록 및 AI 자원 매칭`} onClick={() => ui.set({ page: 'intake', intakePerson: p })}><Icon as={Plus} size={14} />요청</button>{' '}
                      <button className="btn btn-sm" onClick={() => setEditPerson(p)}>수정</button>{' '}
                      <button className="btn btn-sm" onClick={() => confirm(`${p.name} 대상자를 삭제할까요?`) && act(() => api.del(`/api/persons/${p.id}`), '삭제했습니다')}>삭제</button></td></tr>
                )
              })}
            </Table>
          )}
          {tab === 'requests' && items.length > 0 && (
            <Table sort={sort} order={order} onSort={toggleSort} cols={[
              { label: '이름', sort: 'name' }, { label: '유형', sort: 'type' },
              { label: '내용', sort: 'detail' }, { label: '요청일', sort: 'requested_at' },
              { label: '상태', sort: 'status' }, { label: 'AI', sort: 'ai' }, '',
            ]}>
              {(items as (PersonCardData & { requested_at: string })[]).map((r: any) => (
                <tr key={r.id}><td>{r.name}</td><td><TypeChip type={r.type} /></td><td className="max-w-64 truncate" title={r.detail}>{r.detail}</td><td>{r.requested_at}</td>
                  <td><select className="input !min-h-8 !px-1 text-xs" value={r.status} aria-label="상태 변경" onChange={e => act(() => api.patch(`/api/requests/${r.id}`, { status: e.target.value }), '상태를 바꿨습니다')}>
                    {REQUEST_STATUS.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}</select></td>
                  <td className="text-xs">{r.ai_status}{r.ai_urgency ? ` · 긴급${r.ai_urgency}` : ''}</td>
                  <td><button className="btn btn-sm" onClick={() => confirm('이 요청을 삭제할까요?') && act(() => api.del(`/api/requests/${r.id}`), '삭제했습니다')}>삭제</button></td></tr>
              ))}
            </Table>
          )}
          {tab === 'resources' && items.length > 0 && (
            <Table sort={sort} order={order} onSort={toggleSort} cols={[
              { label: 'ID', sort: 'id' }, { label: '자원명', sort: 'description' },
              { label: '기탁자', sort: 'donor' }, { label: '수량(배부/전체)', sort: 'qty' },
              { label: '유형', sort: 'type' }, { label: '분류', sort: 'category' },
              { label: '유통기한', sort: 'expires_at' }, '',
            ]}>
              {(items as ResourceCardData[]).map(r => (
                <tr key={r.id}>
                  <td className="whitespace-nowrap"><span aria-hidden className="mr-2 inline-block h-3 w-1.5 rounded-full align-middle" style={{ background: colorVar(r.color) }} /><span className="font-mono text-xs font-semibold" style={{ color: 'var(--muted)' }}>{resourceCode(r.id)}</span></td>
                  <td className="font-semibold">{r.description}{r.review_reason && !r.reviewed && <span className="chip ml-1" style={{ color: 'var(--warn)' }} title={r.review_reason}>검토</span>}</td>
                  <td>{r.donor?.name ?? '-'}</td>
                  <td>{r.qty_allocated} / {r.qty_total}</td>
                  <td><TypeChip type={r.type} /></td>
                  <td>{r.category_label}</td>
                  <td>{r.expires_at ?? '-'}</td>
                  <td className="whitespace-nowrap"><button className="btn btn-sm" onClick={() => setEditRes(r)}>수정</button>{' '}
                    <button className="btn btn-sm" onClick={() => confirm(`${resourceCode(r.id)} (${r.description}) 자원을 삭제할까요?`) && act(() => api.del(`/api/resources/${r.id}`), '삭제했습니다')}>삭제</button></td></tr>
              ))}
            </Table>
          )}
          {tab === 'allocations' && items.length > 0 && (
            <Table sort={sort} order={order} onSort={toggleSort} cols={[
              { label: '월', sort: 'month' }, { label: '이름', sort: 'person_name' },
              { label: '자원', sort: 'description' }, { label: '수량', sort: 'qty' },
              { label: '금액', sort: 'amount' }, { label: '상태', sort: 'status' },
              { label: '출처', sort: 'source' }, { label: '점수', sort: 'score' }, '',
            ]}>
              {(items as AllocationData[]).map(a => (
                <tr key={a.id}><td>{a.month}</td><td>{a.person_name}</td><td><TypeIcon type={a.type} size={14} /> {a.description}{a.violations.length > 0 && <span title={a.rule_override_note}> <Icon as={TriangleAlert} size={14} style={{ color: 'var(--warn)' }} /></span>}</td><td>{a.qty}</td><td>{won(a.amount)}</td><td>{STATUS_LABEL[a.status] ?? a.status}</td><td>{a.source}</td><td>{a.score ? Math.round(a.score) : ''}</td>
                  <td className="whitespace-nowrap">{a.status === 'confirmed' && <button className="btn btn-sm" onClick={() => act(() => api.post(`/api/allocations/${a.id}/deliver`), '배부 완료 처리')}>배부완료</button>}{' '}
                    {(a.status === 'confirmed' || a.status === 'delivered') && <button className="btn btn-sm" onClick={() => confirm('확정을 취소할까요? 재고가 복구됩니다.') && act(() => api.post(`/api/allocations/${a.id}/cancel?reason=${encodeURIComponent('관리 화면에서 취소')}`), '취소했습니다')}>취소</button>}</td></tr>
              ))}
            </Table>
          )}
          {list.isSuccess && items.length === 0 && (
            tab === 'persons' ? emptyBox('대상자', { label: '대상자 추가', onClick: () => setEditPerson({}) })
              : tab === 'requests' ? emptyBox('요청', { label: '요청 등록', onClick: () => ui.set({ page: 'intake', intakePerson: null }) })
              : tab === 'resources' ? emptyBox('자원', { label: '자원 등록', onClick: () => setDialog({ kind: 'resource' }) })
              : emptyBox('배부 내역')
          )}
          <Pager page={page} size={size} total={list.data?.total ?? 0} onPage={setPage} />
        </>
      )}

      {dialog?.kind === 'resource' && (
        <Modal title="자원 등록" wide="xl" onClose={closeDialog}>
          <ResourceForm onSaved={closeDialog} />
        </Modal>
      )}
      {editPerson && <PersonEditor p={editPerson} onClose={() => setEditPerson(null)} onSaved={reload} />}
      {editRes && <ResourceEditor r={editRes} codes={codes} onClose={() => setEditRes(null)} onSaved={reload} />}
    </div>
  )
}
