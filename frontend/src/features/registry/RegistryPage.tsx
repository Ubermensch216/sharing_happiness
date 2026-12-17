import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs } from '../../api'
import { STATUS_LABEL, resourceCode } from '../../design/tokens'
import { fetchPersonDetail, rosterCodes } from '../../lib/roster'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { Page, PersonItem, ResourceCardData } from '../../types'
import { Empty, Modal, Pager } from '../../components/ui'
import { Icon, ClipboardPen, Package, Users, Truck, Download, Printer, Plus, Columns3, type LucideIcon } from '../../components/icons'
import { ResourceForm } from './IntakeForms'
import { AllotDialog } from './AllotDialog'
import { HistoryDialog } from './HistoryDialog'
import { PersonEditor, ResourceEditor } from './RegistryEditors'
import { AllocationsTable, PersonsTable, RequestsTable, ResourcesTable } from './RegistryTables'

export type ListTab = 'persons' | 'requests' | 'resources' | 'allocations'
const TITLES: Record<ListTab, [LucideIcon, string]> = { requests: [ClipboardPen, '요청'], resources: [Package, '자원'], persons: [Users, '대상자'], allocations: [Truck, '배부 현황'] }
const KINDS = Object.keys(TITLES) as ListTab[]
const REQUEST_STATUS = ['open', 'matched', 'fulfilled', 'closed']
const ALLOCATION_STATUS = ['draft', 'confirmed', 'delivered', 'cancelled']
const SEARCH_HINT: Record<ListTab, string> = { persons: '이름(가구원 포함)·연락처·주소·생년월일 6자리 검색', requests: '이름·요청 내용 검색', resources: '자원 ID·자원명·기탁자 검색', allocations: '이름·자원 검색' }

export function useCount(kind: ListTab) {
  return useQuery({ queryKey: ['manage', 'count', kind], queryFn: () => api.get<Page<unknown>>(`/api/${kind}${qs({ page: 1, size: 1 })}`) }).data?.total
}

/** 목록 화면 하나(대상자·자원·배부 현황 메뉴, 지원 상담의 요청 내역 탭). */
export default function RegistryPage({ kind: tab }: { kind: ListTab }) {
  const ui = useUi(); const qc = useQueryClient()
  const { codes, getType } = useTypeMeta()
  const [q, setQ] = useState(() => ui.registryFilter?.q ?? '')
  const [status, setStatus] = useState(() => ui.registryFilter?.status ?? '')
  const [page, setPage] = useState(1)
  const [monthFilter, setMonthFilter] = useState(() => ui.registryFilter?.month ?? '')
  const [typeFilter, setTypeFilter] = useState<string>(() => ui.registryFilter?.type ?? '')
  const [genderFilter, setGenderFilter] = useState('')
  const [rosterFilter, setRosterFilter] = useState('')
  const [classFilter, setClassFilter] = useState('')
  const droppedCount = useQuery({ queryKey: ['manage', 'count', 'dropped'], queryFn: () => api.get<Page<unknown>>(`/api/persons${qs({ roster: 'dropped', page: 1, size: 1 })}`) }).data?.total
  const [onlyFree, setOnlyFree] = useState(() => !!ui.registryFilter?.onlyFree)
  const [sort, setSort] = useState(''); const [order, setOrder] = useState<'asc' | 'desc'>('asc')
  const [editPerson, setEditPerson] = useState<Partial<PersonItem> | null>(null)
  const [editRes, setEditRes] = useState<ResourceCardData | null>(null)
  const [addingRes, setAddingRes] = useState(false)
  const [allotId, setAllotId] = useState<number | null>(null)   // 입고 즉시 배분 창
  const [history, setHistory] = useState<{ by: 'person' | 'resource'; id: number; title: string } | null>(null)   // 배부 내역 팝업
  const size = 30
  const [TitleIcon, title] = TITLES[tab]

  useEffect(() => {
    if (!ui.registryFilter) return
    const f = ui.registryFilter
    setQ(f.q ?? ''); setStatus(f.status ?? ''); setMonthFilter(f.month ?? ''); setTypeFilter(f.type ?? ''); setOnlyFree(!!f.onlyFree)
    setPage(1); setSort(''); setOrder('asc')
    ui.set({ registryFilter: null })
    if (tab === 'persons' && f.editPersonId) {   // 다른 화면에서 '이동'으로 들어오면 그 대상자의 관리 창을 연다
      api.get<Page<PersonItem>>(`/api/persons${qs({ q: f.q, members: 'all', size: 200 })}`)
        .then(res => {
          const p = res.items.find(x => x.id === f.editPersonId)
          if (p) setEditPerson(p); else ui.toast('error', '대상자를 찾을 수 없습니다')
        })
        .catch((e: Error) => ui.toast('error', e.message))
    }
    if (tab === 'resources' && f.editResourceId) {
      api.get<Page<ResourceCardData>>(`/api/resources${qs({ q: f.q, size: 200 })}`)
        .then(res => {
          const r = res.items.find(x => x.id === f.editResourceId)
          if (r) setEditRes(r); else ui.toast('error', '자원을 찾을 수 없습니다')
        })
        .catch((e: Error) => ui.toast('error', e.message))
    }
  }, [ui.registryFilter, ui, tab])

  const counts: Record<ListTab, number | undefined> = { requests: useCount('requests'), resources: useCount('resources'), persons: useCount('persons'), allocations: useCount('allocations') }
  const everythingEmpty = KINDS.every(k => counts[k] === 0)

  const url = `/api/${tab}${qs({
    q,
    status: tab === 'requests' || tab === 'allocations' ? status : '',
    month: tab === 'requests' || tab === 'allocations' ? monthFilter : '',
    type: tab === 'requests' || tab === 'resources' || tab === 'allocations' ? typeFilter : '',
    gender: tab === 'persons' ? genderFilter : '',
    roster: tab === 'persons' ? rosterFilter : '',
    qualification_class: tab === 'persons' ? classFilter : '',
    only_free: tab === 'resources' && onlyFree ? 'true' : '',
    sort, order, page, size,
  })}`
  const list = useQuery({
    queryKey: ['manage', tab, q, status, monthFilter, typeFilter, genderFilter, rosterFilter, classFilter, onlyFree, sort, order, page],
    queryFn: () => api.get<Page<any>>(url),
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === tab ? prev : undefined),
  })
  const reload = () => { qc.invalidateQueries({ queryKey: ['manage'] }); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['person-detail'] }) }
  const openPersonById = async (id: number) => {
    try { setEditPerson(await fetchPersonDetail(id)) }
    catch (e: any) { ui.toast('error', e.message) }
  }
  const items = list.data?.items ?? []
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); ui.toast('ok', ok); reload() } catch (e: any) { ui.toast('error', e.message) } }
  const clearFilters = () => { setQ(''); setStatus(''); setMonthFilter(''); setTypeFilter(''); setGenderFilter(''); setRosterFilter(''); setClassFilter(''); setOnlyFree(false); setPage(1) }
  const newRequest = () => ui.set({ page: 'intake', intakeTab: 'new', intakePerson: null })
  const importButton = <button className="btn btn-sm" onClick={ui.openImport} title="기존 엑셀(대상자·자원·배부)을 한 번에 가져옵니다"><Icon as={Download} size={15} />엑셀 가져오기</button>
  const toggleSort = (key: string) => {
    if (sort === key) setOrder(o => (o === 'asc' ? 'desc' : 'asc'))
    else { setSort(key); setOrder('asc') }
    setPage(1)
  }
  const filtering = !!q || !!status || !!monthFilter || !!typeFilter || !!genderFilter || !!rosterFilter || !!classFilter || onlyFree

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
      {tab !== 'requests' && (   /* 요청 내역은 '지원 상담'의 탭이 제목 역할을 한다 */
        <h2 className="mb-3 flex items-center gap-2 text-lg font-bold">
          <Icon as={TitleIcon} size={20} style={{ color: 'var(--sage)' }} />{title}
          {counts[tab] !== undefined && <span className="chip">{counts[tab]!.toLocaleString()}</span>}
        </h2>
      )}

      {everythingEmpty && (
        <div className="card mb-3 flex flex-wrap items-center justify-between gap-3 p-4" style={{ background: 'var(--accent-soft)' }}>
          <p className="text-sm"><b>처음 시작하시나요?</b> 기존 엑셀이 있으면 한 번에 가져오고, 없으면 요청·자원을 하나씩 등록하세요.</p>
          <div className="flex gap-2">
            <button className="btn btn-sm btn-primary" onClick={ui.openImport}><Icon as={Download} size={15} />엑셀 가져오기</button>
            <button className="btn btn-sm" onClick={newRequest}><Icon as={ClipboardPen} size={15} />요청 등록</button>
            <button className="btn btn-sm" onClick={() => setAddingRes(true)}><Icon as={Package} size={15} />자원 등록</button>
          </div>
        </div>
      )}

          <div className="toolbar mb-3">
            <input className="input toolbar-search" type="search" placeholder={SEARCH_HINT[tab]} aria-label="검색" value={q} onChange={e => { setQ(e.target.value); setPage(1) }} />
            {tab === 'persons' && (
              <select className="input" aria-label="성별" value={genderFilter} onChange={e => { setGenderFilter(e.target.value); setPage(1) }}>
                <option value="">전체 성별</option>
                {(codes?.genders ?? ['남', '여']).map(g => <option key={g} value={g}>{g}</option>)}
              </select>
            )}
            {tab === 'persons' && (
              <select className="input" aria-label="명단 상태" value={rosterFilter} onChange={e => { setRosterFilter(e.target.value); setPage(1) }}>
                <option value="">전체 명단</option>
                <option value="active">지원 대상</option>
                <option value="dropped">명단 제외{droppedCount ? ` (${droppedCount})` : ''}</option>
              </select>
            )}
            {tab === 'persons' && (
              <select className="input" aria-label="자격분류" value={classFilter} onChange={e => { setClassFilter(e.target.value); setPage(1) }}>
                <option value="">전체 자격분류</option>
                {Object.keys(rosterCodes(codes).qualifications).map(c => <option key={c} value={c}>{c}</option>)}
                <option value="none">자격 없음</option>
              </select>
            )}
            {(tab === 'requests' || tab === 'allocations') && (
              <select className="input" aria-label="상태" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}>
                <option value="">전체 상태</option>
                {tab === 'requests' && <option value="open,matched">미해결 전체(대기·일부 해결)</option>}
                {tab === 'allocations' && <option value="confirmed,delivered">확정·배부완료</option>}
                {(tab === 'requests' ? REQUEST_STATUS : ALLOCATION_STATUS).map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
              </select>
            )}
            {tab === 'allocations' && (
              <input type="month" className="input !w-auto" aria-label="배분 월" title="이 달의 배부만 보기(비우면 전체)"
                value={monthFilter} max={ui.month} onChange={e => { setMonthFilter(e.target.value); setPage(1) }} />
            )}
            <div className="toolbar-actions">
              {tab === 'requests' && <button className="btn btn-sm btn-primary" onClick={newRequest}><Icon as={Plus} size={15} />요청 등록</button>}
              {tab === 'resources' && <button className="btn btn-sm btn-primary" onClick={() => setAddingRes(true)}><Icon as={Plus} size={15} />자원 등록</button>}
              {tab === 'persons' && <button className="btn btn-sm btn-primary" onClick={() => setEditPerson({})}><Icon as={Plus} size={15} />대상자 추가</button>}
              {tab === 'allocations' && <>
                <a className="btn btn-sm btn-primary" href={`/api/io/export?kind=distribution&month=${monthFilter || ui.month}`}
                  title={`${monthFilter || ui.month} 배부 명단을 내려받습니다. 다른 달은 월 필터로 고르세요.`}><Icon as={Printer} size={15} />{monthFilter && monthFilter !== ui.month ? `${monthFilter} ` : ''}배부 명단(서명용)</a>
                <a className="btn btn-sm" href="/api/io/export?kind=allocations">배부 엑셀</a></>}
              {tab === 'persons' && <a className="btn btn-sm" href="/api/io/export?kind=beneficiaries">대상자 엑셀</a>}
              {tab === 'resources' && <a className="btn btn-sm" href="/api/io/export?kind=resources">자원 엑셀</a>}
              {tab !== 'requests' && importButton}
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

          {items.length > 0 && (
            tab === 'persons' ? <PersonsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} onRequest={p => ui.set({ page: 'intake', intakeTab: 'new', intakePerson: p })} onEdit={setEditPerson}
              onOpenMember={openPersonById} onHistory={p => setHistory({ by: 'person', id: p.id, title: `${p.name}님 배부 내역` })} />
              : tab === 'requests' ? <RequestsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} />
              : tab === 'resources' ? <ResourcesTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} onEdit={setEditRes} onAllot={r => setAllotId(r.id)}
              onHistory={r => setHistory({ by: 'resource', id: r.id, title: `${resourceCode(r.id)} ${r.description} · 받은 사람` })} />
              : <AllocationsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} />
          )}
          {list.isSuccess && items.length === 0 && (
            tab === 'persons' ? emptyBox('대상자', { label: '대상자 추가', onClick: () => setEditPerson({}) })
              : tab === 'requests' ? emptyBox('요청', { label: '요청 등록', onClick: newRequest })
              : tab === 'resources' ? emptyBox('자원', { label: '자원 등록', onClick: () => setAddingRes(true) })
              : emptyBox('배부 내역')
          )}
          <Pager page={page} size={size} total={list.data?.total ?? 0} onPage={setPage} />

      {addingRes && <Modal title="자원 등록" wide="xl" onClose={() => setAddingRes(false)}><ResourceForm onSaved={r => { setAddingRes(false); if (r.qty_total > 0) setAllotId(r.id) }} /></Modal>}
      {history && <HistoryDialog {...history} onClose={() => setHistory(null)} />}
      {allotId !== null && <AllotDialog resourceId={allotId} onClose={() => setAllotId(null)} />}
      {editPerson && <PersonEditor key={editPerson.id ?? 'new'} p={editPerson} onClose={() => setEditPerson(null)} onSelectPerson={setEditPerson} onSaved={reload} />}
      {editRes && <ResourceEditor r={editRes} codes={codes} onClose={() => setEditRes(null)} onSaved={reload} />}
    </div>
  )
}
