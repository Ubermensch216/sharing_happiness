import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { STATUS_LABEL } from '../../design/tokens'
import type { AllocationData, Page } from '../../types'
import { Empty, Modal, Pager, ProtChip } from '../../components/ui'
import { TypeIcon } from '../../components/icons'

/**
 * 배부 내역 팝업.
 * - by="person": 한 대상자가 받은 물품 전체(일자·품명·수량)
 * - by="resource": 한 자원을 받은 대상자 목록
 */
export function HistoryDialog({ by, id, title, onClose }: { by: 'person' | 'resource'; id: number; title: string; onClose: () => void }) {
  const [page, setPage] = useState(1)
  const [withCancelled, setWithCancelled] = useState(false)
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
                <tr key={a.id} style={a.status === 'cancelled' ? { opacity: 0.55, textDecoration: 'line-through' } : undefined}>
                  <td className="whitespace-nowrap">{a.date ?? '-'}</td>
                  {by === 'person' ? <>
                    <td><TypeIcon type={a.type} size={14} /> {a.description}</td>
                    <td>{a.donor_name || '-'}</td>
                    <td className="text-right">{a.qty}</td>
                    <td className="text-right">{a.amount ? won(a.amount) : '-'}</td>
                  </> : <>
                    <td className="whitespace-nowrap">{a.person_name} <ProtChip value={a.protection_class} /></td>
                    <td>{a.district}</td>
                    <td className="text-right">{a.qty}</td>
                  </>}
                  <td className="whitespace-nowrap">{STATUS_LABEL[a.status] ?? a.status}</td>
                </tr>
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
