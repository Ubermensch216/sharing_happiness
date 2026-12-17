import type { ReactNode } from 'react'
import { api, won } from '../../api'
import { STATUS_LABEL, colorVar, resourceCode } from '../../design/tokens'
import type { AllocationData, PersonCardData, PersonItem, ResourceCardData } from '../../types'
import { ProtChip, QualChips, TypeChip, calcAge } from '../../components/ui'
import { Icon, TypeIcon, Plus, TriangleAlert, ChevronUp, ChevronDown, ArrowUpDown, CircleCheck, CircleDashed, CircleDot, Truck, Users, type LucideIcon } from '../../components/icons'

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

export function PersonsTable({ items, onRequest, onEdit, onHistory, onOpenMember, ...c }: CommonProps & {
  items: PersonItem[]; onRequest: (p: PersonItem) => void; onEdit: (p: PersonItem) => void; onHistory: (p: PersonItem) => void
  onOpenMember?: (memberId: number) => void
}) {
  return (
    <Table {...c} cols={[
      { label: '이름', sort: 'name' }, { label: '성별', sort: 'gender' }, { label: '생년월일', sort: 'birth_date' },
      { label: '보호구분·자격분류·자격명', sort: 'qualification_class' }, { label: '관리행정동', sort: 'district' }, { label: '배부 내역', sort: 'last_allocation' },
      '가구원(관계)', { label: '가구원수', sort: 'household_size' },
      { label: '장애', sort: 'disability_type' }, { label: '연락처', sort: 'mobile' }, { label: '메모', sort: 'household_note' }, '',
    ]}>
      {items.map(p => {
        const age = calcAge(p.birth_date)
        const dash = <span style={{ color: 'var(--muted)' }}>-</span>
        const dropped = p.roster_status === 'dropped'
        return (
          <tr key={p.id} style={dropped ? { opacity: 0.75 } : undefined}>
            <td className="whitespace-nowrap">{p.name}{p.history_only && <span className="chip ml-1" title="배부 이력에서만 발견된 사람">이력</span>}
              {dropped && <span className="chip ml-1" style={{ color: 'var(--warn)' }} title={`${p.dropped_reason || ''}${p.dropped_at ? ` · ${p.dropped_at.replace('T', ' ')}` : ''}`}>명단 제외</span>}</td>
            <td className="whitespace-nowrap">{p.gender || dash}</td>
            <td className="whitespace-nowrap">
              {p.birth_date
                ? <>{p.birth_date}{age !== null && <span className="ml-1 text-xs" style={{ color: 'var(--muted)' }}>(만 {age}세)</span>}</>
                : p.birth_year ? <span style={{ color: 'var(--muted)' }}>{p.birth_year}년생</span> : '-'}
            </td>
            <td className="min-w-48"><span className="flex flex-wrap items-center gap-1"><ProtChip value={p.protection_class} /><QualChips items={p.qualifications} cls={p.qualification_class} /></span></td>
            <td>{p.district}</td>
            <td className="min-w-40">{p.last_allocation ? (
              <button type="button" className="cursor-pointer text-left hover:underline" title="배부 받은 전체 내역 보기" onClick={() => onHistory(p)}>
                <span className="whitespace-nowrap text-xs" style={{ color: 'var(--muted)' }}>{p.last_allocation.date}</span>
                <span className="block"><TypeIcon type={p.last_allocation.type} size={13} /> {p.last_allocation.description}{p.last_allocation.qty > 1 && ` ×${p.last_allocation.qty}`}</span>
                {(p.allocation_count ?? 0) > 1 && <span className="text-xs font-semibold" style={{ color: 'var(--sage)' }}>전체 {p.allocation_count}건 보기</span>}
              </button>
            ) : dash}</td>
            <td className="min-w-32">{p.is_member
              ? <span title="가구원은 대상자가 아닙니다">가구주 {p.head_name || '-'}<span className="ml-1 text-xs" style={{ color: 'var(--muted)' }}>({p.relation_to_head})</span></span>
              : p.members?.length
                ? <span className="flex flex-wrap gap-x-2 gap-y-0.5">{p.members.map(m => (
                    onOpenMember
                      ? <button key={m.id} type="button" onClick={() => onOpenMember(m.id)}
                          className="cursor-pointer whitespace-nowrap text-left underline-offset-2 hover:underline"
                          style={m.roster_status === 'dropped' ? { opacity: 0.6 } : undefined}
                          title={[`${m.name} 상세 정보 조회`, m.birth_date, m.qualification, m.disability_type].filter(Boolean).join(' · ')}>
                          {m.name}{m.relation_to_head && <span className="ml-0.5 text-xs" style={{ color: 'var(--muted)' }}>({m.relation_to_head})</span>}
                        </button>
                      : <span key={m.id} className="whitespace-nowrap" style={m.roster_status === 'dropped' ? { opacity: 0.6 } : undefined}
                          title={[m.birth_date, m.qualification].filter(Boolean).join(' · ')}>
                          {m.name}{m.relation_to_head && <span className="ml-0.5 text-xs" style={{ color: 'var(--muted)' }}>({m.relation_to_head})</span>}
                        </span>))}</span>
                : dash}</td>
            <td>{p.household_size ?? dash}</td>
            <td className="whitespace-nowrap text-xs">{p.disability_type ? `${p.disability_type}${p.disability_grade ? ` · ${p.disability_grade}` : ''}` : dash}</td>
            <td className="whitespace-nowrap">{p.mobile || p.phone || dash}{p.mobile && p.phone && <div className="text-xs" style={{ color: 'var(--muted)' }}>{p.phone}</div>}</td>
            <td className="max-w-48 truncate">{p.household_note}</td>
            <td className="whitespace-nowrap">
              {dropped
                ? <button className="btn btn-sm btn-primary" title="지원 대상으로 되돌려 다시 자원 연계에 포함합니다"
                    onClick={() => confirm(`${p.name} 대상자를 복원할까요? 다시 매칭 대상이 됩니다.${p.members?.length ? '\n함께 제외됐던 가구원도 복원됩니다.' : ''}`) && c.act(() => api.post(`/api/persons/${p.id}/restore`), '복원했습니다')}>복원</button>
                : <button className="btn btn-sm btn-primary" title={`${p.name}님의 도움 요청 등록 및 AI 자원 매칭`} onClick={() => onRequest(p)}><Icon as={Plus} size={14} />요청</button>}{' '}
              <button className="btn btn-sm" onClick={() => onEdit(p)}>수정</button>{' '}
              {!dropped && <><button className="btn btn-sm" title="삭제하지 않고 자원 연계에서만 뺍니다(이력 보존, 언제든 복원)"
                onClick={() => {
                  const withMembers = p.members?.length ? `\n가구원 ${p.members.length}명(${p.members.map(m => m.name).join(', ')})도 함께 제외됩니다.` : ''
                  const reason = prompt(`${p.name} 대상자를 명단 제외할까요? 사유(선택)를 입력하세요.\n초안 배부는 지워지고, 확정 대기 배부는 그대로 남습니다.${withMembers}`, '자격 상실')
                  if (reason !== null) c.act(() => api.post(`/api/persons/${p.id}/drop`, { reason }), '명단 제외했습니다')
                }}>제외</button>{' '}</>}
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

/** 배부 완료 여부: 미배부 / 배부 중 / 전달 대기 / 배부 완료 */
function allotState(r: ResourceCardData): { label: string; icon: LucideIcon; color: string; title: string } {
  const delivered = r.qty_delivered ?? 0
  const waiting = r.qty_allocated - delivered
  if (r.qty_allocated === 0) return { label: '미배부', icon: CircleDashed, color: 'var(--muted)', title: '아직 아무에게도 배부되지 않았습니다' }
  if (r.qty_remaining > 0) return { label: '배부 중', icon: CircleDot, color: 'var(--c-sky)', title: `${r.qty_allocated}/${r.qty_total} 배부, ${r.qty_remaining} 남음` }
  if (waiting > 0) return { label: '전달 대기', icon: Truck, color: 'var(--warn)', title: `모두 배정했고 ${waiting}개는 아직 전달 전(배부완료 처리 전)입니다` }
  return { label: '배부 완료', icon: CircleCheck, color: 'var(--sage)', title: '전량 배부완료 처리되었습니다' }
}

/** 수량과 배부 상태를 한 칸에: 상태 아이콘 · 배부/전체 · 받은 사람 버튼, 아래에 전달·전달 대기·남은 수량 막대 */
function AllotCell({ r, onHistory }: { r: ResourceCardData; onHistory: (r: ResourceCardData) => void }) {
  const st = allotState(r)
  const total = Math.max(1, r.qty_total)
  const delivered = Math.min(r.qty_delivered ?? 0, r.qty_allocated)
  const waiting = r.qty_allocated - delivered
  const pct = (n: number) => `${(n / total) * 100}%`
  const parts = [delivered > 0 && `전달 ${delivered}`, waiting > 0 && `전달 대기 ${waiting}`, `남은 ${r.qty_remaining}`].filter(Boolean).join(' · ')
  return (
    <div className="flex min-w-36 items-center gap-2" title={`${st.label} · ${parts}`}>
      <span role="img" aria-label={st.label} className="grid h-7 w-7 shrink-0 place-items-center rounded-full"
        style={{ color: st.color, background: `color-mix(in srgb, ${st.color} 14%, transparent)` }}><Icon as={st.icon} size={16} /></span>
      <div className="min-w-0 flex-1">
        <div className="num flex items-baseline gap-1 whitespace-nowrap text-sm leading-tight">
          <b>{r.qty_allocated}</b><span className="text-xs" style={{ color: 'var(--muted)' }}>/ {r.qty_total}</span>
        </div>
        <div role="img" aria-label={parts} className="mt-1 flex h-1.5 w-full overflow-hidden rounded-full" style={{ background: 'var(--line)' }}>
          {delivered > 0 && <span style={{ width: pct(delivered), background: 'var(--sage)' }} />}
          {waiting > 0 && <span style={{ width: pct(waiting), background: 'var(--warn)' }} />}
        </div>
      </div>
      {(r.recipients ?? 0) > 0 ? (
        <button type="button" className="btn btn-sm shrink-0 !min-h-7 gap-1 !px-1.5 text-xs" style={{ color: 'var(--sage)' }}
          aria-label={`받은 사람 ${r.recipients}명 보기`} title={`받은 사람 ${r.recipients}명 보기`} onClick={() => onHistory(r)}>
          <Icon as={Users} size={14} /><span className="num">{r.recipients}</span>
        </button>
      ) : <span aria-hidden className="w-[2.6rem] shrink-0" />}
    </div>
  )
}

export function ResourcesTable({ items, onEdit, onAllot, onHistory, ...c }: CommonProps & {
  items: ResourceCardData[]; onEdit: (r: ResourceCardData) => void; onAllot: (r: ResourceCardData) => void; onHistory: (r: ResourceCardData) => void
}) {
  return (
    <Table {...c} cols={[
      { label: 'ID', sort: 'id' }, { label: '자원명', sort: 'description' },
      { label: '기탁자', sort: 'donor' }, { label: '기탁일', sort: 'donated_at' }, { label: '배부 현황', sort: 'qty' },
      { label: '유형', sort: 'type' }, { label: '분류', sort: 'category' },
      { label: '유통기한', sort: 'expires_at' }, '',
    ]}>
      {items.map(r => (
        <tr key={r.id}>
          <td className="whitespace-nowrap">
            <span aria-hidden className="mr-2 inline-block h-3 w-1.5 rounded-full align-middle" style={{ background: colorVar(r.color) }} />
            <span className="code-id">{resourceCode(r.id)}</span>
          </td>
          <td className="font-semibold">{r.description}{r.review_reason && !r.reviewed && <span className="chip ml-1" style={{ color: 'var(--warn)' }} title={r.review_reason}>검토</span>}</td>
          <td>{r.donor?.name ?? '-'}</td>
          <td className="whitespace-nowrap">{r.donated_at ?? '-'}</td>
          <td><AllotCell r={r} onHistory={onHistory} /></td>
          <td><TypeChip type={r.type} /></td>
          <td>{r.category_label}</td>
          <td>{r.expires_at ?? '-'}</td>
          <td className="whitespace-nowrap">
            {r.qty_remaining > 0 && <><button className="btn btn-sm btn-sage" title="이 자원을 기다리는 요청자에게 바로 나눠 확정합니다" onClick={() => onAllot(r)}>배분</button>{' '}</>}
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
