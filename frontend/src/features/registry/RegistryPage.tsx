import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs } from '../../api'
import { STATUS_LABEL } from '../../design/tokens'
import { rosterCodes } from '../../lib/roster'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi, type RegistryTab } from '../../store'
import type { Page, PersonItem, ResourceCardData } from '../../types'
import { Empty, Modal, Pager } from '../../components/ui'
import { Icon, ClipboardPen, Package, Users, Truck, Download, Printer, Plus, Columns3, type LucideIcon } from '../../components/icons'
import { ExcelImport, ResourceForm } from './IntakeForms'
import { PersonEditor, ResourceEditor } from './RegistryEditors'
import { AllocationsTable, PersonsTable, RequestsTable, ResourcesTable } from './RegistryTables'

type ListTab = Exclude<RegistryTab, 'import'>
const TABS: [ListTab, LucideIcon, string][] = [['requests', ClipboardPen, '요청'], ['resources', Package, '자원'], ['persons', Users, '대상자'], ['allocations', Truck, '배부 현황']]
const REQUEST_STATUS = ['open', 'matched', 'fulfilled', 'closed']
const ALLOCATION_STATUS = ['draft', 'confirmed', 'delivered', 'cancelled']
const SEARCH_HINT: Record<ListTab, string> = { persons: '이름(가구원 포함)·연락처·주소·생년월일 6자리 검색', requests: '이름·요청 내용 검색', resources: '자원 ID·자원명·기탁자 검색', allocations: '이름·자원 검색' }

function useCount(kind: ListTab) {
  return useQuery({ queryKey: ['manage', 'count', kind], queryFn: () => api.get<Page<unknown>>(`/api/${kind}${qs({ page: 1, size: 1 })}`) }).data?.total
}

export default function RegistryPage() {
  const ui = useUi(); const qc = useQueryClient()
  const { codes, getType } = useTypeMeta()
  const tab = ui.registryTab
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
  const size = 30
  const isList = tab !== 'import'

  useEffect(() => {
    if (!ui.registryFilter) return
    const f = ui.registryFilter
    setQ(f.q ?? ''); setStatus(f.status ?? ''); setMonthFilter(f.month ?? ''); setTypeFilter(f.type ?? ''); setOnlyFree(!!f.onlyFree)
    setPage(1); setSort(''); setOrder('asc')
    ui.set({ registryFilter: null })
  }, [ui.registryFilter, ui])

  const counts: Record<ListTab, number | undefined> = { requests: useCount('requests'), resources: useCount('resources'), persons: useCount('persons'), allocations: useCount('allocations') }
  const everythingEmpty = TABS.every(([k]) => counts[k] === 0)

  const url = `/api/${isList ? tab : 'persons'}${qs({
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
    enabled: isList, queryFn: () => api.get<Page<any>>(url),
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === tab ? prev : undefined),
  })
  const reload = () => { qc.invalidateQueries({ queryKey: ['manage'] }); qc.invalidateQueries({ queryKey: ['board'] }) }
  const items = list.data?.items ?? []
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); ui.toast('ok', ok); reload() } catch (e: any) { ui.toast('error', e.message) } }
  const clearFilters = () => { setQ(''); setStatus(''); setMonthFilter(''); setTypeFilter(''); setGenderFilter(''); setRosterFilter(''); setClassFilter(''); setOnlyFree(false); setPage(1) }
  const switchTab = (t: RegistryTab) => { ui.set({ registryTab: t }); clearFilters(); setSort(''); setOrder('asc') }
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
            <button className="btn btn-sm" onClick={() => setAddingRes(true)}><Icon as={Package} size={15} />자원 등록</button>
          </div>
        </div>
      )}

      {tab === 'import' ? <ExcelImport /> : (
        <>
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
            <div className="toolbar-actions">
              {tab === 'requests' && <button className="btn btn-sm btn-primary" onClick={() => ui.set({ page: 'intake', intakePerson: null })}><Icon as={Plus} size={15} />요청 등록</button>}
              {tab === 'resources' && <button className="btn btn-sm btn-primary" onClick={() => setAddingRes(true)}><Icon as={Plus} size={15} />자원 등록</button>}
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

          {items.length > 0 && (
            tab === 'persons' ? <PersonsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} onRequest={p => ui.set({ page: 'intake', intakePerson: p })} onEdit={setEditPerson} />
              : tab === 'requests' ? <RequestsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} />
              : tab === 'resources' ? <ResourcesTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} onEdit={setEditRes} />
              : <AllocationsTable items={items} sort={sort} order={order} onSort={toggleSort} act={act} />
          )}
          {list.isSuccess && items.length === 0 && (
            tab === 'persons' ? emptyBox('대상자', { label: '대상자 추가', onClick: () => setEditPerson({}) })
              : tab === 'requests' ? emptyBox('요청', { label: '요청 등록', onClick: () => ui.set({ page: 'intake', intakePerson: null }) })
              : tab === 'resources' ? emptyBox('자원', { label: '자원 등록', onClick: () => setAddingRes(true) })
              : emptyBox('배부 내역')
          )}
          <Pager page={page} size={size} total={list.data?.total ?? 0} onPage={setPage} />
        </>
      )}

      {addingRes && <Modal title="자원 등록" wide="xl" onClose={() => setAddingRes(false)}><ResourceForm onSaved={() => setAddingRes(false)} /></Modal>}
      {editPerson && <PersonEditor p={editPerson} onClose={() => setEditPerson(null)} onSaved={reload} />}
      {editRes && <ResourceEditor r={editRes} codes={codes} onClose={() => setEditRes(null)} onSaved={reload} />}
    </div>
  )
}
