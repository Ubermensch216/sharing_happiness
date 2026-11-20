import type { ReactNode } from 'react'
import { api, won } from '../../api'
import { STATUS_LABEL, colorVar, resourceCode } from '../../design/tokens'
import type { AllocationData, PersonCardData, PersonItem, ResourceCardData } from '../../types'
import { ProtChip, TypeChip, calcAge } from '../../components/ui'
import { Icon, TypeIcon, Plus, TriangleAlert, ChevronUp, ChevronDown, ArrowUpDown } from '../../components/icons'

const SOURCE_LABEL: Record<string, string> = { manual: '수동 배정', ai: 'AI 자동', ai_modified: 'AI 수정', import: '엑셀 이관' }
const AI_STATUS_LABEL: Record<string, string> = { done: 'AI 완료', fallback: '규칙 분석', none: '미분석', pending: '분석 대기', failed: '분석 오류' }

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

interface CommonProps {
  sort: string; order: 'asc' | 'desc'; onSort: (key: string) => void
  act: (fn: () => Promise<unknown>, ok: string) => void
}

export function PersonsTable({ items, onRequest, onEdit, ...c }: CommonProps & {
  items: PersonItem[]; onRequest: (p: PersonItem) => void; onEdit: (p: PersonItem) => void
}) {
  return (
    <Table {...c} cols={[
      { label: '이름', sort: 'name' }, { label: '성별', sort: 'gender' }, { label: '생년월일', sort: 'birth_date' },
      { label: '보호구분', sort: 'protection_class' }, { label: '행정동', sort: 'district' },
      { label: '연락처', sort: 'phone' }, { label: '메모', sort: 'household_note' }, '',
    ]}>
      {items.map(p => {
        const age = calcAge(p.birth_date)
        return (
          <tr key={p.id}>
            <td>{p.name}{p.history_only && <span className="chip ml-1" title="배부 이력에서만 발견된 사람">이력</span>}</td>
            <td className="whitespace-nowrap">{p.gender || <span style={{ color: 'var(--muted)' }}>-</span>}</td>
            <td className="whitespace-nowrap">
              {p.birth_date
                ? <>{p.birth_date}{age !== null && <span className="ml-1 text-xs" style={{ color: 'var(--muted)' }}>(만 {age}세)</span>}</>
                : p.birth_year ? <span style={{ color: 'var(--muted)' }}>{p.birth_year}년생</span> : '-'}
            </td>
            <td><ProtChip value={p.protection_class} /></td><td>{p.district}</td><td>{p.phone}</td><td className="max-w-48 truncate">{p.household_note}</td>
            <td className="whitespace-nowrap">
              <button className="btn btn-sm btn-primary" title={`${p.name}님의 도움 요청 등록 및 AI 자원 매칭`} onClick={() => onRequest(p)}><Icon as={Plus} size={14} />요청</button>{' '}
              <button className="btn btn-sm" onClick={() => onEdit(p)}>수정</button>{' '}
              <button className="btn btn-sm" onClick={() => confirm(`${p.name} 대상자를 삭제할까요?`) && c.act(() => api.del(`/api/persons/${p.id}`), '삭제했습니다')}>삭제</button>
            </td>
          </tr>
        )
      })}
    </Table>
  )
}

export function RequestsTable({ items, ...c }: CommonProps & { items: (PersonCardData & { requested_at?: string })[] }) {
  return (
    <Table {...c} cols={[
      { label: '이름', sort: 'name' }, { label: '유형', sort: 'type' },
      { label: '내용', sort: 'detail' }, { label: '요청일', sort: 'requested_at' },
      { label: '상태', sort: 'status' }, { label: 'AI', sort: 'ai' }, '',
    ]}>
      {items.map(r => (
        <tr key={r.id}>
          <td>{r.name}</td>
          <td><TypeChip type={r.type} /></td>
          <td className="max-w-64 truncate" title={r.detail}>{r.detail}</td>
          <td>{r.requested_at}</td>
          <td className="whitespace-nowrap">
            <span className="chip" style={
              r.status === 'fulfilled' ? { color: 'var(--sage)' }
                : r.status === 'closed' ? { color: 'var(--muted)' }
                : r.status === 'matched' ? { color: 'var(--accent)' }
                : undefined
            }>{STATUS_LABEL[r.status] ?? r.status}</span>
          </td>
          <td className="whitespace-nowrap text-xs">{AI_STATUS_LABEL[r.ai_status] ?? r.ai_status}{r.ai_urgency ? ` · 긴급${r.ai_urgency}` : ''}</td>
          <td className="whitespace-nowrap">
            {(r.status === 'open' || r.status === 'matched') && (
              <><button className="btn btn-sm" title="담당자 종결 처리 (매칭 보드에서 제외)"
                onClick={() => confirm('이 요청을 담당자 종결 처리할까요? 매칭 보드에서 제외됩니다.') && c.act(() => api.post(`/api/requests/${r.id}/close`), '담당자 종결 처리했습니다')}>종결</button>{' '}</>
            )}
            {r.status === 'closed' && (
              <><button className="btn btn-sm" title="종결을 취소하고 원래 상태로 복구합니다"
                onClick={() => confirm('종결된 요청을 다시 열까요?') && c.act(() => api.post(`/api/requests/${r.id}/reopen`), '요청을 다시 열었습니다')}>다시 열기</button>{' '}</>
            )}
            <button className="btn btn-sm" onClick={() => confirm('이 요청을 삭제할까요?') && c.act(() => api.del(`/api/requests/${r.id}`), '삭제했습니다')}>삭제</button>
          </td>
        </tr>
      ))}
    </Table>
  )
}

export function ResourcesTable({ items, onEdit, ...c }: CommonProps & { items: ResourceCardData[]; onEdit: (r: ResourceCardData) => void }) {
  return (
    <Table {...c} cols={[
      { label: 'ID', sort: 'id' }, { label: '자원명', sort: 'description' },
      { label: '기탁자', sort: 'donor' }, { label: '수량(배부/전체)', sort: 'qty' },
      { label: '유형', sort: 'type' }, { label: '분류', sort: 'category' },
      { label: '유통기한', sort: 'expires_at' }, '',
    ]}>
      {items.map(r => (
        <tr key={r.id}>
          <td className="whitespace-nowrap">
            <span aria-hidden className="mr-2 inline-block h-3 w-1.5 rounded-full align-middle" style={{ background: colorVar(r.color) }} />
            <span className="font-mono text-xs font-semibold" style={{ color: 'var(--muted)' }}>{resourceCode(r.id)}</span>
          </td>
          <td className="font-semibold">{r.description}{r.review_reason && !r.reviewed && <span className="chip ml-1" style={{ color: 'var(--warn)' }} title={r.review_reason}>검토</span>}</td>
          <td>{r.donor?.name ?? '-'}</td>
          <td>{r.qty_allocated} / {r.qty_total}</td>
          <td><TypeChip type={r.type} /></td>
          <td>{r.category_label}</td>
          <td>{r.expires_at ?? '-'}</td>
          <td className="whitespace-nowrap">
            <button className="btn btn-sm" onClick={() => onEdit(r)}>수정</button>{' '}
            <button className="btn btn-sm" onClick={() => confirm(`${resourceCode(r.id)} (${r.description}) 자원을 삭제할까요?`) && c.act(() => api.del(`/api/resources/${r.id}`), '삭제했습니다')}>삭제</button>
          </td>
        </tr>
      ))}
    </Table>
  )
}

export function AllocationsTable({ items, ...c }: CommonProps & { items: AllocationData[] }) {
  return (
    <Table {...c} cols={[
      { label: '월', sort: 'month' }, { label: '이름', sort: 'person_name' },
      { label: '자원', sort: 'description' }, { label: '수량', sort: 'qty' },
      { label: '금액', sort: 'amount' }, { label: '상태', sort: 'status' },
      { label: '배정 방식', sort: 'source' }, { label: '점수', sort: 'score' }, '',
    ]}>
      {items.map(a => (
        <tr key={a.id}>
          <td>{a.month}</td><td>{a.person_name}</td>
          <td><TypeIcon type={a.type} size={14} /> {a.description}{a.violations.length > 0 && <span title={a.rule_override_note}> <Icon as={TriangleAlert} size={14} style={{ color: 'var(--warn)' }} /></span>}</td>
          <td>{a.qty}</td><td>{won(a.amount)}</td>
          <td>{STATUS_LABEL[a.status] ?? a.status}</td>
          <td>{SOURCE_LABEL[a.source] ?? a.source}</td>
          <td>{a.score ? Math.round(a.score) : ''}</td>
          <td className="whitespace-nowrap">
            {a.status === 'confirmed' && <button className="btn btn-sm" onClick={() => c.act(() => api.post(`/api/allocations/${a.id}/deliver`), '배부 완료 처리')}>배부완료</button>}{' '}
            {(a.status === 'confirmed' || a.status === 'delivered') && (
              <button className="btn btn-sm" onClick={() => confirm('확정을 취소할까요? 재고가 복구됩니다.') && c.act(() => api.post(`/api/allocations/${a.id}/cancel?reason=${encodeURIComponent('관리 화면에서 취소')}`), '취소했습니다')}>취소</button>
            )}
          </td>
        </tr>
      ))}
    </Table>
  )
}
