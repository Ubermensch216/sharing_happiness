import { Fragment, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { STATUS_LABEL, resourceCode } from '../../design/tokens'
import { useUi } from '../../store'
import type { AllocationData, Page, PersonItem, ResourceCardData } from '../../types'
import { Empty, Modal, Pager, ProtChip, QualChips, calcAge } from '../../components/ui'
import { ArrowRight, ChevronDown, ChevronRight, Icon, TypeIcon } from '../../components/icons'

/** 받은 사람 목록에서 펼쳐 보는 대상자 요약. 이동 버튼은 대상자 관리 창을 연다. */
function PersonPeek({ id, name, onMove }: { id: number; name: string; onMove: () => void }) {
  const q = useQuery({
    queryKey: ['manage', 'peek', id],
    queryFn: () => api.get<Page<PersonItem>>(`/api/persons${qs({ q: name, members: 'all', size: 200 })}`),
  })
  const p = q.data?.items.find(x => x.id === id)
  if (!p) return <p className="text-xs" style={{ color: 'var(--muted)' }}>{q.isLoading ? '불러오는 중…' : '대상자 정보를 찾을 수 없습니다.'}</p>
  const age = calcAge(p.birth_date)
  const rows: [string, string][] = [
    ['생년월일', p.birth_date ? `${p.birth_date}${age !== null ? ` (만 ${age}세)` : ''}` : '-'],
    ['성별', p.gender || '-'],
    ['연락처', p.mobile || p.phone || '-'],
    ['주소', p.address || p.district || '-'],
    ['가구', [p.household_size ? `${p.household_size}명` : '', (p.members ?? []).map(m => m.relation_to_head ? `${m.name}(${m.relation_to_head})` : m.name).join(', ')].filter(Boolean).join(' · ') || '-'],
    ...(p.household_note ? [['메모', p.household_note] as [string, string]] : []),
  ]
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0 space-y-1.5">
        {!!p.qualifications?.length && <QualChips items={p.qualifications} cls={p.qualification_class} />}
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          {rows.map(([k, v]) => <Fragment key={k}><dt style={{ color: 'var(--muted)' }}>{k}</dt><dd>{v}</dd></Fragment>)}
        </dl>
      </div>
      <button type="button" className="btn btn-sm shrink-0 !px-2" aria-label={`${name} 대상자 관리 창으로 이동`} title="대상자 관리 창으로 이동" onClick={onMove}>
        <Icon as={ArrowRight} size={17} />
      </button>
    </div>
  )
}

/** 배부 내역에서 펼쳐 보는 자원 요약. 이동 버튼은 자원 관리 창을 연다. */
export function ResourcePeek({ id, name, onMove }: { id: number; name: string; onMove: () => void }) {
  const q = useQuery({
    queryKey: ['manage', 'peek-resource', id],
    queryFn: () => api.get<Page<ResourceCardData>>(`/api/resources${qs({ q: resourceCode(id), size: 200 })}`),
  })
  const r = q.data?.items.find(x => x.id === id)
  if (!r) return <p className="text-xs" style={{ color: 'var(--muted)' }}>{q.isLoading ? '불러오는 중…' : '자원 정보를 찾을 수 없습니다.'}</p>
  const rows: [string, string][] = [
    ['자원 ID', resourceCode(r.id)],
    ['기탁자', r.donor?.name || '-'],
    ['기탁일', r.donated_at || '-'],
    ['분류', r.category_label || '-'],
    ['수량', `배부 ${r.qty_allocated} / 전체 ${r.qty_total} (남은 ${r.qty_remaining})`],
    ['단가', r.unit_price ? won(r.unit_price) : '-'],
    ...(r.expires_at ? [['유통기한', r.expires_at] as [string, string]] : []),
  ]
  return (
    <div className="flex items-start justify-between gap-3">
      <dl className="grid min-w-0 grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
        {rows.map(([k, v]) => <Fragment key={k}><dt style={{ color: 'var(--muted)' }}>{k}</dt><dd>{v}</dd></Fragment>)}
      </dl>
      <button type="button" className="btn btn-sm shrink-0 !px-2" aria-label={`${name} 자원 관리 창으로 이동`} title="자원 관리 창으로 이동" onClick={onMove}>
        <Icon as={ArrowRight} size={17} />
      </button>
    </div>
  )
}

/**
 * 배부 내역 팝업.
 * - by="person": 한 대상자가 받은 물품 전체(일자·품명·수량)
 * - by="resource": 한 자원을 받은 대상자 목록
 */
export function HistoryDialog({ by, id, title, onClose }: { by: 'person' | 'resource'; id: number; title: string; onClose: () => void }) {
  const [page, setPage] = useState(1)
  const [withCancelled, setWithCancelled] = useState(false)
  const [openId, setOpenId] = useState<number | null>(null)   // 펼친 배부 행
  const ui = useUi()
  const moveTo = (a: AllocationData) => {
    onClose()
    ui.set({ page: 'persons', registryFilter: { q: a.person_name, editPersonId: a.person_id } })
  }
  const moveToResource = (id: number) => {
    onClose()
    ui.set({ page: 'resources', registryFilter: { q: resourceCode(id), editResourceId: id } })
  }
  const size = 20
  const q = useQuery({
    queryKey: ['manage', 'history', by, id, page, withCancelled],
    queryFn: () => api.get<Page<AllocationData>>(`/api/allocations${qs({
      [by === 'person' ? 'person_id' : 'resource_id']: id,
      status: withCancelled ? 'confirmed,delivered,cancelled' : 'confirmed,delivered',
      sort: 'date', order: 'desc', page, size,
    })}`),
    placeholderData: prev => prev,
  })
  const items = q.data?.items ?? []
  const total = q.data?.total ?? 0
  const sumQty = items.reduce((s, a) => s + (a.status === 'cancelled' ? 0 : a.qty), 0)
  const sumAmount = items.reduce((s, a) => s + (a.status === 'cancelled' ? 0 : a.amount), 0)

  return (
    <Modal title={title} wide onClose={onClose}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-sm">
        <span style={{ color: 'var(--muted)' }}>
          {by === 'person' ? '받은 배부' : '배부'} <b style={{ color: 'var(--text)' }}>{total}</b>건
          {total > 0 && total <= size && <> · 수량 {sumQty}{sumAmount > 0 && ` · ${won(sumAmount)}`}</>}
        </span>
        <label className="flex items-center gap-1.5 text-xs">
          <input type="checkbox" checked={withCancelled} onChange={e => { setWithCancelled(e.target.checked); setPage(1) }} />취소된 배부도 보기
        </label>
      </div>
      {q.isSuccess && items.length === 0 ? (
        <Empty>{by === 'person' ? '아직 받은 배부가 없습니다.' : '아직 이 자원을 받은 사람이 없습니다.'}</Empty>
      ) : (
        <div className="overflow-auto" style={{ maxHeight: '55vh' }}>
          <table className="tbl">
            <thead>
              {by === 'person'
                ? <tr><th>일자</th><th>품명</th><th>기탁자</th><th className="!text-right">수량</th><th className="!text-right">금액</th><th>상태</th></tr>
                : <tr><th>일자</th><th>대상자</th><th>행정동</th><th className="!text-right">수량</th><th>상태</th></tr>}
            </thead>
            <tbody>
              {items.map(a => (
                <Fragment key={a.id}>
                <tr style={a.status === 'cancelled' ? { opacity: 0.55, textDecoration: 'line-through' } : undefined}>
                  <td className="whitespace-nowrap">{a.date ?? '-'}</td>
                  {by === 'person' ? <>
                    <td>{a.resource_id ? (
                      <button type="button" className="inline-flex cursor-pointer items-center gap-1.5 text-left" aria-expanded={openId === a.id}
                        onClick={() => setOpenId(openId === a.id ? null : a.id)}>
                        <Icon as={openId === a.id ? ChevronDown : ChevronRight} size={15} /><TypeIcon type={a.type} size={14} /><span className="font-semibold">{a.description}</span>
                      </button>
                    ) : <span title="등록된 자원과 연결되지 않은 배부입니다"><TypeIcon type={a.type} size={14} /> {a.description}</span>}</td>
                    <td>{a.donor_name || '-'}</td>
                    <td className="text-right">{a.qty}</td>
                    <td className="text-right">{a.amount ? won(a.amount) : '-'}</td>
                  </> : <>
                    <td className="whitespace-nowrap">
                      <button type="button" className="inline-flex cursor-pointer items-center gap-1.5" aria-expanded={openId === a.id}
                        onClick={() => setOpenId(openId === a.id ? null : a.id)}>
                        <Icon as={openId === a.id ? ChevronDown : ChevronRight} size={15} /><span className="font-semibold">{a.person_name}</span> <ProtChip value={a.protection_class} />
                      </button>
                    </td>
                    <td>{a.district}</td>
                    <td className="text-right">{a.qty}</td>
                  </>}
                  <td className="whitespace-nowrap">{STATUS_LABEL[a.status] ?? a.status}</td>
                </tr>
                {by === 'person' && openId === a.id && a.resource_id && (
                  <tr>
                    <td colSpan={6} style={{ background: 'var(--surface-2)' }}>
                      <div className="appear px-3 py-1"><ResourcePeek id={a.resource_id} name={a.description} onMove={() => moveToResource(a.resource_id!)} /></div>
                    </td>
                  </tr>
                )}
                {by === 'resource' && openId === a.id && (
                  <tr>
                    <td colSpan={5} style={{ background: 'var(--surface-2)' }}>
                      <div className="appear px-3 py-1"><PersonPeek id={a.person_id} name={a.person_name} onMove={() => moveTo(a)} /></div>
                    </td>
                  </tr>
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager page={page} size={size} total={total} onPage={setPage} />
      <div className="mt-3 flex justify-end"><button className="btn" onClick={onClose}>닫기</button></div>
    </Modal>
  )
}
