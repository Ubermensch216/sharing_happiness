import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, won } from '../../api'
import { resourceCode } from '../../design/tokens'
import { ResourcePeek } from '../registry/HistoryDialog'
import { ALLOCATION_STATUS_LABEL } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { PersonSummary } from '../../types'
import { PersonForm, type PersonFormValues } from '../../components/PersonFields'
import { householdFromSummary, protectionForQualification, rosterBody, rosterFormFrom, type RosterFormValues } from '../../lib/roster'
import { ProtChip, QualChips, TypeChip, calcAge } from '../../components/ui'
import { Check, ChevronDown, ChevronRight, Clock, History, Icon, Pencil, Phone, TriangleAlert, UserCheck, X } from '../../components/icons'

export function PersonSummaryCard({ personId, summary, loading, activeRequestId, onSelectExistingRequest, onChangePerson }: {
  personId: number
  summary?: PersonSummary
  loading: boolean
  activeRequestId: number | null
  onSelectExistingRequest: (reqId: number | null) => void
  onChangePerson: () => void
}) {
  const ui = useUi(); const qc = useQueryClient()
  const { codes, protectionClasses } = useTypeMeta()
  const [editing, setEditing] = useState(false)
  const [editForm, setEditForm] = useState<PersonFormValues>({
    name: '', gender: '', protection_class: '일반', district: '', birth_date: '', phone: '', household_note: '',
  })
  const [rosterForm, setRosterForm] = useState<RosterFormValues>(() => rosterFormFrom({}))
  const [savingEdit, setSavingEdit] = useState(false)
  const [openAllocId, setOpenAllocId] = useState<number | null>(null)   // 펼친 수혜 이력 행

  useEffect(() => { setEditing(false); setOpenAllocId(null) }, [personId])

  const openInlineEdit = () => {
    if (!summary) return
    const p = summary.person
    setEditForm({
      name: p.name, gender: p.gender ?? '', protection_class: p.protection_class,
      district: p.district, birth_date: p.birth_date ?? '', phone: p.phone ?? '', household_note: p.household_note ?? '',
    })
    setRosterForm(rosterFormFrom(p))
    setEditing(true)
  }
  const onRoster = (patch: Partial<RosterFormValues>) => {
    setRosterForm(s => ({ ...s, ...patch }))
    if (patch.qualifications !== undefined) {
      const prot = protectionForQualification(patch.qualifications, protectionClasses, codes?.qualifications)
      if (prot) setEditForm(s => ({ ...s, protection_class: prot }))
    }
  }

  const restore = async () => {
    try {
      await api.post(`/api/persons/${personId}/restore`)
      ui.toast('ok', '복원했습니다. 다시 자원 연계 대상입니다')
      qc.invalidateQueries({ queryKey: ['person-summary', personId] })
      qc.invalidateQueries({ queryKey: ['match-preview'] })
      qc.invalidateQueries({ queryKey: ['manage'] })
      qc.invalidateQueries({ queryKey: ['board'] })
    } catch (e: any) { ui.toast('error', e.message) }
  }

  const saveInlineEdit = async () => {
    if (!editForm.name.trim()) return
    setSavingEdit(true)
    try {
      await api.patch(`/api/persons/${personId}`, {
        name: editForm.name.trim(), gender: editForm.gender, protection_class: editForm.protection_class,
        district: editForm.district.trim(),
        phone: editForm.phone.trim(), household_note: editForm.household_note.trim(),
        ...rosterBody(rosterForm),
      })
      ui.toast('ok', '대상자 정보를 수정했습니다')
      setEditing(false)
      qc.invalidateQueries({ queryKey: ['person-summary', personId] })
      qc.invalidateQueries({ queryKey: ['match-preview'] })
      qc.invalidateQueries({ queryKey: ['manage'] })
      qc.invalidateQueries({ queryKey: ['board'] })
    } catch (e: any) { ui.toast('error', e.message) } finally { setSavingEdit(false) }
  }

  return (
    <div className="space-y-3">
      <div className="rounded-xl p-3" style={{ background: 'var(--sage-soft)', border: '1px solid color-mix(in srgb, var(--sage) 45%, var(--line))' }}>
        {loading && !summary ? (
          <p className="text-sm" style={{ color: 'var(--muted)' }}>대상자 이력을 불러오는 중…</p>
        ) : summary ? (
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Icon as={UserCheck} size={16} style={{ color: 'var(--sage)' }} />
                  <span className="text-base font-extrabold">{summary.person.name}</span>
                  {summary.person.gender && <span className="chip">{summary.person.gender}</span>}
                  <ProtChip value={summary.person.protection_class} />
                  <QualChips items={summary.person.qualifications} cls={summary.person.qualification_class} />
                  {(() => {
                    const age = calcAge(summary.person.birth_date)
                    return age !== null ? <span className="chip">만 {age}세</span>
                      : summary.person.birth_year ? <span className="chip">{summary.person.birth_year}년생</span> : null
                  })()}
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-xs" style={{ color: 'var(--muted)' }}>
                  <span>{summary.person.district || '행정동 미등록'}</span>
                  {summary.person.birth_date && <span>· {summary.person.birth_date}</span>}
                  {summary.person.phone && <span className="inline-flex items-center gap-1"><Icon as={Phone} size={12} />{summary.person.phone}</span>}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <button type="button" className="btn btn-sm !min-h-8 !px-2 text-xs" title="대상자 정보 수정"
                  onClick={() => editing ? setEditing(false) : openInlineEdit()}><Icon as={Pencil} size={13} />수정</button>
                <button type="button" className="btn btn-sm !min-h-8 !px-2 text-xs" title="다른 대상자 조회"
                  onClick={onChangePerson}><Icon as={X} size={13} />변경</button>
              </div>
            </div>

            {summary.person.roster_status === 'dropped' && (
              <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs font-semibold"
                style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
                <span><Icon as={TriangleAlert} size={13} /> 명단 제외된 대상자입니다 — 자원 연계(매칭·추천)에서 빠져 있습니다.
                  {summary.person.dropped_reason && <> 사유: {summary.person.dropped_reason}</>}</span>
                <button type="button" className="btn btn-sm !min-h-8 !px-2 text-xs" onClick={restore}>복원</button>
              </div>
            )}
            {!editing && <RosterInfo summary={summary} />}

            {summary.person.household_note && !editing && (
              <p className="rounded-lg px-2.5 py-1.5 text-xs leading-relaxed" style={{ background: 'var(--surface)', color: 'var(--text)' }}>
                <b>가구 메모:</b> {summary.person.household_note}
              </p>
            )}

            {editing && summary && (() => {
              const { members: hhMembers, head: hhHead } = householdFromSummary(summary)
              return (
                <div className="space-y-3 rounded-xl p-3" style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
                  <PersonForm layout="compact" value={editForm} roster={rosterForm}
                    onChange={patch => setEditForm(s => ({ ...s, ...patch }))} onRosterChange={onRoster}
                    codes={codes} protectionClasses={protectionClasses}
                    hasRrn={summary.person.has_rrn}
                    members={hhMembers} head={hhHead} isMember={summary.person.is_member}
                    disabled={savingEdit} />
                  <div className="flex justify-end gap-1.5">
                    <button type="button" className="btn btn-sm" disabled={savingEdit} onClick={() => setEditing(false)}>취소</button>
                    <button type="button" className="btn btn-sm btn-primary" disabled={savingEdit || !editForm.name.trim()} onClick={saveInlineEdit}>
                      {savingEdit ? '저장 중…' : '정보 저장'}
                    </button>
                  </div>
                </div>
              )
            })()}

            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                <div className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>{summary.month} 배부</div>
                <div className="text-sm font-extrabold" style={{ color: summary.month_count >= summary.max_monthly_allocations ? 'var(--danger)' : 'var(--text)' }}>
                  {summary.month_count} / {summary.max_monthly_allocations}건
                </div>
              </div>
              <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                <div className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>최근 1년 수혜</div>
                <div className="text-sm font-extrabold">{summary.stats_12m.count}건</div>
                {summary.stats_12m.amount > 0 && <div className="text-xs" style={{ color: 'var(--muted)' }}>{won(summary.stats_12m.amount)}</div>}
              </div>
              <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                <div className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>진행 중 요청</div>
                <div className="text-sm font-extrabold" style={{ color: summary.open_requests.length > 0 ? 'var(--sage)' : 'var(--text)' }}>
                  {summary.open_requests.length}건
                </div>
              </div>
            </div>

            {(summary.month_count >= summary.max_monthly_allocations || summary.cooldowns.length > 0) && (
              <div className="space-y-1 rounded-lg px-2.5 py-2 text-xs" style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
                {summary.month_count >= summary.max_monthly_allocations && (
                  <div className="flex items-center gap-1.5 font-semibold">
                    <Icon as={TriangleAlert} size={13} />
                    {summary.month} 월 최대 배부({summary.max_monthly_allocations}건)에 도달했습니다 (예외 사유 입력 시 배정 가능)
                  </div>
                )}
                {summary.cooldowns.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    <span className="inline-flex items-center gap-1 font-semibold"><Icon as={Clock} size={13} />쿨다운 중:</span>
                    {summary.cooldowns.map(c => (
                      <span key={c.type} className="chip" style={{ background: 'var(--surface)', color: 'var(--warn)', borderColor: 'transparent' }}
                        title={`최근 수혜 ${c.last_date} · ${c.months_left}개월 남음`}>{c.type_name} (~{c.available_from.slice(5)})</span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ) : null}
      </div>

      {summary && summary.open_requests.length > 0 && (
        <div className="space-y-1.5 rounded-xl p-3" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
          <div className="flex items-center justify-between gap-2 text-xs font-bold">
            <span>진행 중인 기존 요청 ({summary.open_requests.length}건)</span>
            {activeRequestId && (
              <button type="button" className="underline" style={{ color: 'var(--sage)' }} onClick={() => onSelectExistingRequest(null)}>
                + 새 요청 작성으로 전환
              </button>
            )}
          </div>
          <ul className="space-y-1.5">
            {summary.open_requests.map(r => {
              const picked = activeRequestId === r.id
              return (
                <li key={r.id}>
                  <button type="button" onClick={() => onSelectExistingRequest(picked ? null : r.id)}
                    className="w-full cursor-pointer rounded-lg p-2 text-left text-xs transition-colors"
                    style={{ background: picked ? 'var(--sage-soft)' : 'var(--surface)', border: `1.5px solid ${picked ? 'var(--sage)' : 'var(--line)'}` }}>
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="flex flex-wrap items-center gap-1">
                        <TypeChip type={r.type} />
                        <span style={{ color: 'var(--muted)' }}>{r.wait_days}일 대기</span>
                        {r.draft_ids.length > 0 && <span className="chip" style={{ color: 'var(--accent)' }}>초안 {r.draft_ids.length}</span>}
                      </span>
                      <span className="shrink-0 font-bold" style={{ color: picked ? 'var(--sage)' : 'var(--accent)' }}>
                        {picked ? <><Icon as={Check} size={12} /> 선택됨</> : '이 요청에 매칭 →'}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2" style={{ color: 'var(--text)' }}>{r.ai_summary || r.detail || '(내용 없음)'}</p>
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      )}

      {summary && summary.recent_allocations.length > 0 && (
        <details className="rounded-xl px-3 py-2 text-xs" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
          <summary className="flex cursor-pointer items-center justify-between font-semibold">
            <span className="inline-flex items-center gap-1.5"><Icon as={History} size={13} />최근 수혜 이력 ({summary.recent_allocations.length}건)</span>
            <span style={{ color: 'var(--muted)' }}>펼치기</span>
          </summary>
          <ul className="mt-2 space-y-1.5">
            {summary.recent_allocations.slice(0, 6).map(a => {
              const open = openAllocId === a.id
              return (
                <li key={a.id} className="rounded-lg" style={{ background: 'var(--surface)', border: `1px solid ${open ? 'var(--sage)' : 'transparent'}` }}>
                  <button type="button" aria-expanded={open} title={open ? '접기' : '자세히 보기'}
                    onClick={() => setOpenAllocId(open ? null : a.id)}
                    className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left">
                    <span className="flex min-w-0 items-center gap-1.5">
                      <Icon as={open ? ChevronDown : ChevronRight} size={14} />
                      <span className="code-id">{a.allocate_date ?? a.month}</span>
                      <span className="min-w-0 truncate"><b>{a.description}</b> ×{a.qty}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1">
                      {a.amount > 0 && <span style={{ color: 'var(--muted)' }}>{won(a.amount)}</span>}
                      <span className="chip !text-xs">{ALLOCATION_STATUS_LABEL[a.status] ?? a.status}</span>
                    </span>
                  </button>
                  {open && (
                    <div className="appear space-y-1.5 border-t px-3 py-2" style={{ borderColor: 'var(--line)' }}>
                      {a.reason_text && <p><b>추천 이유:</b> {a.reason_text}</p>}
                      {a.rule_override_note && <p><b>예외 사유:</b> {a.rule_override_note}</p>}
                      {a.resource_id
                        ? <ResourcePeek id={a.resource_id} name={a.description}
                            onMove={() => ui.set({ page: 'resources', registryFilter: { q: resourceCode(a.resource_id!), editResourceId: a.resource_id! } })} />
                        : <p style={{ color: 'var(--muted)' }}>등록된 자원과 연결되지 않은 배부입니다.{a.donor_name && ` (기탁자: ${a.donor_name})`}</p>}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </details>
      )}
    </div>
  )
}

/** 대상자 명부 정보(읽기 전용). 주민등록번호는 화면에 보여 주지 않는다. */
function RosterInfo({ summary }: { summary: PersonSummary }) {
  const p = summary.person
  const rows: [string, string][] = [
    ['자격분류', p.qualification_class ?? ''],
    ['자격명', (p.qualifications ?? []).join(', ')],
    ['가구주', p.head_name ? `${p.head_name}${p.relation_to_head ? ` · 관계 ${p.relation_to_head}` : ''}` : ''],
    ['가구원수', p.household_size ? `${p.household_size}명` : ''],
    ['장애', p.disability_type ? `${p.disability_type}${p.disability_grade ? ` · ${p.disability_grade}` : ''}` : ''],
    ['의료급여', p.medical_aid ?? ''],
    ['모바일', p.mobile ?? ''],
    ['주소', p.address ?? ''],
    ['보유자격', p.held_qualifications ?? ''],
  ]
  const shown = rows.filter(([, v]) => v)
  const members = (summary.household ?? []).filter(m => !m.is_self)
  if (!shown.length && !members.length) return null
  return (
    <div className="rounded-lg px-2.5 py-2 text-xs" style={{ background: 'var(--surface)' }}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5">
        {shown.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="font-semibold" style={{ color: 'var(--muted)' }}>{k}</dt>
            <dd className="min-w-0 break-words" style={{ overflowWrap: 'anywhere' }}>{v}</dd>
          </div>
        ))}
      </dl>
      {members.length > 0 && (
        <div className="mt-2 space-y-1 border-t pt-1.5" style={{ borderColor: 'var(--line)' }}>
          <div className="font-semibold" style={{ color: 'var(--muted)' }}>같은 가구 ({members.length}명)</div>
          <ul className="space-y-0.5">
            {members.map(m => {
              const age = calcAge(m.birth_date)
              const extra = [
                m.birth_date ? `${m.birth_date}${age !== null ? ` · 만 ${age}세` : ''}` : '',
                m.qualification,
                m.disability_type ? `${m.disability_type}${m.disability_grade ? `(${m.disability_grade})` : ''}` : '',
              ].filter(Boolean).join(' · ')
              return (
                <li key={m.id}>
                  <b>{m.name}</b>{m.relation_to_head && <span style={{ color: 'var(--muted)' }}>({m.relation_to_head})</span>}
                  {extra && <span style={{ color: 'var(--muted)' }}> — {extra}</span>}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}
