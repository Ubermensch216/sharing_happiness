import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, qs, won } from '../../api'
import { useUi } from '../../store'
import { DistrictSelect, useTypeMeta } from '../../lib/useCodes'
import type { Page, PersonItem, PersonSummary } from '../../types'
import { BirthDateInput, Field, ProtChip, TypeChip, calcAge } from '../../components/ui'
import {
  Check, Clock, History, Icon, Pencil, Phone, Plus, Search, TriangleAlert, UserCheck, UserPlus, Users, X,
} from '../../components/icons'

export interface NewPersonDraft {
  name: string
  protection_class: string
  district: string
  birth_date: string
  phone: string
  household_note: string
}

const ALLOC_STATUS_LABEL: Record<string, string> = {
  draft: '초안', confirmed: '확정', delivered: '배부완료', cancelled: '취소',
}

export function PersonPanel({
  mode,
  onModeChange,
  personId,
  onSelectPerson,
  onClearPerson,
  summary,
  summaryLoading,
  newPerson,
  onChangeNewPerson,
  activeRequestId,
  onSelectExistingRequest,
}: {
  mode: 'lookup' | 'new'
  onModeChange: (m: 'lookup' | 'new') => void
  personId: number | null
  onSelectPerson: (p: Pick<PersonItem, 'id' | 'name' | 'district' | 'protection_class' | 'birth_date'>) => void
  onClearPerson: () => void
  summary?: PersonSummary
  summaryLoading: boolean
  newPerson: NewPersonDraft
  onChangeNewPerson: (patch: Partial<NewPersonDraft>) => void
  activeRequestId: number | null
  onSelectExistingRequest: (reqId: number | null) => void
}) {
  const ui = useUi()
  const qc = useQueryClient()
  const { codes } = useTypeMeta()
  const [searchQ, setSearchQ] = useState('')
  const [editing, setEditing] = useState(false)
  const [editForm, setEditForm] = useState<NewPersonDraft>({
    name: '', protection_class: '일반', district: '', birth_date: '', phone: '', household_note: '',
  })
  const [savingEdit, setSavingEdit] = useState(false)

  // 조회 모드: 검색어 입력 시 실시간 조회(비어 있으면 최근 대상자 6명 표시)
  const lookupList = useQuery({
    queryKey: ['intake-person-search', searchQ.trim()],
    enabled: mode === 'lookup' && !personId,
    queryFn: () => api.get<Page<PersonItem>>(`/api/persons${qs({
      q: searchQ.trim() || undefined,
      size: searchQ.trim() ? 8 : 6,
      sort: searchQ.trim() ? 'name' : '',
      order: 'asc',
      reveal: true,
    })}`),
    placeholderData: prev => prev,
  })

  // 신규 등록 모드: 같은 이름 기존 대상자 실시간 감지 (동명이인 오등록 방지)
  const sameNameList = useQuery({
    queryKey: ['intake-same-name', newPerson.name.trim()],
    enabled: mode === 'new' && !personId && newPerson.name.trim().length >= 2,
    queryFn: () => api.get<Page<PersonItem>>(`/api/persons${qs({
      q: newPerson.name.trim(),
      size: 5,
      reveal: true,
    })}`),
  })

  // 대상자가 바뀌면 편집 모드 닫기
  useEffect(() => { setEditing(false) }, [personId])

  const openInlineEdit = () => {
    if (!summary) return
    const p = summary.person
    setEditForm({
      name: p.name,
      protection_class: p.protection_class,
      district: p.district,
      birth_date: p.birth_date ?? '',
      phone: p.phone ?? '',
      household_note: p.household_note ?? '',
    })
    setEditing(true)
  }

  const saveInlineEdit = async () => {
    if (!personId || !editForm.name.trim()) return
    setSavingEdit(true)
    try {
      await api.patch(`/api/persons/${personId}`, {
        name: editForm.name.trim(),
        protection_class: editForm.protection_class,
        district: editForm.district.trim(),
        birth_date: editForm.birth_date || null,
        phone: editForm.phone.trim(),
        household_note: editForm.household_note.trim(),
      })
      ui.toast('ok', '대상자 정보를 수정했습니다')
      setEditing(false)
      qc.invalidateQueries({ queryKey: ['person-summary', personId] })
      qc.invalidateQueries({ queryKey: ['match-preview'] })
      qc.invalidateQueries({ queryKey: ['manage'] })
      qc.invalidateQueries({ queryKey: ['board'] })
    } catch (e: any) {
      ui.toast('error', e.message)
    } finally {
      setSavingEdit(false)
    }
  }

  const startNewWithQuery = () => {
    const q = searchQ.trim()
    onClearPerson()
    onModeChange('new')
    if (q && !/^\d+$/.test(q.replace(/[-\s]/g, ''))) {
      onChangeNewPerson({ name: q })
    } else if (q) {
      onChangeNewPerson({ phone: q })
    }
  }

  const protList = codes?.protection_classes ?? ['기초수급', '차상위', '일반']
  const districts = codes?.districts ?? []

  return (
    <section className="card space-y-3 p-4" aria-label="1단계: 지원 대상자 확인">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <span className="grid h-6 w-6 place-items-center rounded-full text-xs font-extrabold"
            style={{ background: personId || newPerson.name.trim() ? 'var(--sage)' : 'var(--surface-2)', color: personId || newPerson.name.trim() ? '#fff' : 'var(--text)' }}>
            {personId || newPerson.name.trim() ? <Icon as={Check} size={13} /> : '1'}
          </span>
          지원 대상자 (민원인)
        </h2>
        <div className="inline-flex rounded-xl p-0.5" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }} role="tablist" aria-label="대상자 입력 방식">
          <button type="button" role="tab" aria-selected={mode === 'lookup'}
            className="btn btn-sm !min-h-8 !border-0 !px-2.5 text-xs"
            style={mode === 'lookup' ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
            onClick={() => onModeChange('lookup')}>
            <Icon as={Search} size={13} />기존 조회
          </button>
          <button type="button" role="tab" aria-selected={mode === 'new'}
            className="btn btn-sm !min-h-8 !border-0 !px-2.5 text-xs"
            style={mode === 'new' ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
            onClick={() => { onClearPerson(); onModeChange('new') }}>
            <Icon as={UserPlus} size={13} />신규 등록
          </button>
        </div>
      </div>

      {/* 기존 대상자 선택됨 → 360도 상담 브리핑 카드 */}
      {personId ? (
        <div className="space-y-3">
          <div className="rounded-xl p-3" style={{ background: 'var(--sage-soft)', border: '1px solid color-mix(in srgb, var(--sage) 45%, var(--line))' }}>
            {summaryLoading && !summary ? (
              <p className="text-sm" style={{ color: 'var(--muted)' }}>대상자 이력을 불러오는 중…</p>
            ) : summary ? (
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Icon as={UserCheck} size={16} style={{ color: 'var(--sage)' }} />
                      <span className="text-base font-extrabold">{summary.person.name}</span>
                      <ProtChip value={summary.person.protection_class} />
                      {(() => {
                        const age = calcAge(summary.person.birth_date)
                        return age !== null
                          ? <span className="chip">만 {age}세</span>
                          : summary.person.birth_year
                            ? <span className="chip">{summary.person.birth_year}년생</span>
                            : null
                      })()}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-xs" style={{ color: 'var(--muted)' }}>
                      <span>{summary.person.district || '행정동 미등록'}</span>
                      {summary.person.birth_date && <span>· {summary.person.birth_date}</span>}
                      {summary.person.phone && (
                        <span className="inline-flex items-center gap-1"><Icon as={Phone} size={12} />{summary.person.phone}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button type="button" className="btn btn-sm !min-h-8 !px-2 text-xs" title="대상자 정보 수정"
                      onClick={() => editing ? setEditing(false) : openInlineEdit()}>
                      <Icon as={Pencil} size={13} />수정
                    </button>
                    <button type="button" className="btn btn-sm !min-h-8 !px-2 text-xs" title="다른 대상자 조회"
                      onClick={() => { onClearPerson(); onModeChange('lookup') }}>
                      <Icon as={X} size={13} />변경
                    </button>
                  </div>
                </div>

                {summary.person.household_note && !editing && (
                  <p className="rounded-lg px-2.5 py-1.5 text-xs leading-relaxed" style={{ background: 'var(--surface)', color: 'var(--text)' }}>
                    <b>가구 메모:</b> {summary.person.household_note}
                  </p>
                )}

                {/* 인라인 정보 수정 패널 */}
                {editing && (
                  <div className="space-y-2 rounded-xl p-3" style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
                    <div className="grid grid-cols-2 gap-2">
                      <Field label="이름"><input className="input !min-h-9 text-sm" value={editForm.name} onChange={e => setEditForm(s => ({ ...s, name: e.target.value }))} /></Field>
                      <Field label="보호구분">
                        <select className="input !min-h-9 text-sm" value={editForm.protection_class} onChange={e => setEditForm(s => ({ ...s, protection_class: e.target.value }))}>
                          {protList.map(c => <option key={c}>{c}</option>)}
                        </select>
                      </Field>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <Field label="행정동"><DistrictSelect value={editForm.district} districts={districts} onChange={district => setEditForm(s => ({ ...s, district }))} /></Field>
                      <Field label="연락처"><input className="input !min-h-9 text-sm" value={editForm.phone} onChange={e => setEditForm(s => ({ ...s, phone: e.target.value }))} placeholder="010-0000-0000" /></Field>
                    </div>
                    <Field label="생년월일"><BirthDateInput value={editForm.birth_date} onChange={birth_date => setEditForm(s => ({ ...s, birth_date }))} /></Field>
                    <Field label="가구 메모"><textarea className="input text-sm" rows={2} value={editForm.household_note} onChange={e => setEditForm(s => ({ ...s, household_note: e.target.value }))} /></Field>
                    <div className="flex justify-end gap-1.5">
                      <button type="button" className="btn btn-sm" onClick={() => setEditing(false)}>취소</button>
                      <button type="button" className="btn btn-sm btn-primary" disabled={savingEdit || !editForm.name.trim()} onClick={saveInlineEdit}>
                        {savingEdit ? '저장 중…' : '정보 저장'}
                      </button>
                    </div>
                  </div>
                )}

                {/* 자격·수혜 현황 3칸 요약 */}
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                    <div className="text-[11px] font-semibold" style={{ color: 'var(--muted)' }}>{summary.month} 배부</div>
                    <div className="text-sm font-extrabold"
                      style={{ color: summary.month_count >= summary.max_monthly_allocations ? 'var(--danger)' : 'var(--text)' }}>
                      {summary.month_count} / {summary.max_monthly_allocations}건
                    </div>
                  </div>
                  <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                    <div className="text-[11px] font-semibold" style={{ color: 'var(--muted)' }}>최근 1년 수혜</div>
                    <div className="text-sm font-extrabold">{summary.stats_12m.count}건</div>
                    {summary.stats_12m.amount > 0 && <div className="text-[10px]" style={{ color: 'var(--muted)' }}>{won(summary.stats_12m.amount)}</div>}
                  </div>
                  <div className="rounded-lg px-2 py-1.5" style={{ background: 'var(--surface)' }}>
                    <div className="text-[11px] font-semibold" style={{ color: 'var(--muted)' }}>진행 중 요청</div>
                    <div className="text-sm font-extrabold" style={{ color: summary.open_requests.length > 0 ? 'var(--sage)' : 'var(--text)' }}>
                      {summary.open_requests.length}건
                    </div>
                  </div>
                </div>

                {/* 월 한도 / 쿨다운 경고 */}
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
                            title={`최근 수혜 ${c.last_date} · ${c.months_left}개월 남음`}>
                            {c.type_name} (~{c.available_from.slice(5)})
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : null}
          </div>

          {/* 진행 중인 기존 요청 (클릭하면 중복 등록 없이 바로 매칭 가능) */}
          {summary && summary.open_requests.length > 0 && (
            <div className="space-y-1.5 rounded-xl p-3" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
              <div className="flex items-center justify-between gap-2 text-xs font-bold">
                <span>진행 중인 기존 요청 ({summary.open_requests.length}건)</span>
                {activeRequestId && (
                  <button type="button" className="underline" style={{ color: 'var(--sage)' }}
                    onClick={() => onSelectExistingRequest(null)}>
                    + 새 요청 작성으로 전환
                  </button>
                )}
              </div>
              <ul className="space-y-1.5">
                {summary.open_requests.map(r => {
                  const picked = activeRequestId === r.id
                  return (
                    <li key={r.id}>
                      <button type="button"
                        onClick={() => onSelectExistingRequest(picked ? null : r.id)}
                        className="w-full cursor-pointer rounded-lg p-2 text-left text-xs transition-colors"
                        style={{
                          background: picked ? 'var(--sage-soft)' : 'var(--surface)',
                          border: `1.5px solid ${picked ? 'var(--sage)' : 'var(--line)'}`,
                        }}>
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

          {/* 최근 배부 이력 접이식 */}
          {summary && summary.recent_allocations.length > 0 && (
            <details className="rounded-xl px-3 py-2 text-xs" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
              <summary className="flex cursor-pointer items-center justify-between font-semibold">
                <span className="inline-flex items-center gap-1.5"><Icon as={History} size={13} />최근 수혜 이력 ({summary.recent_allocations.length}건)</span>
                <span style={{ color: 'var(--muted)' }}>펼치기</span>
              </summary>
              <ul className="mt-2 space-y-1.5">
                {summary.recent_allocations.slice(0, 6).map(a => (
                  <li key={a.id} className="flex items-center justify-between gap-2 rounded-lg px-2 py-1" style={{ background: 'var(--surface)' }}>
                    <span className="min-w-0 truncate">
                      <span className="mr-1.5 font-mono text-[11px]" style={{ color: 'var(--muted)' }}>{a.allocate_date ?? a.month}</span>
                      <b>{a.description}</b> ×{a.qty}
                    </span>
                    <span className="flex shrink-0 items-center gap-1">
                      {a.amount > 0 && <span style={{ color: 'var(--muted)' }}>{won(a.amount)}</span>}
                      <span className="chip !text-[11px]">{ALLOC_STATUS_LABEL[a.status] ?? a.status}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      ) : mode === 'lookup' ? (
        /* 기존 대상자 조회 모드 */
        <div className="space-y-2.5">
          <div className="relative">
            <Icon as={Search} size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
            <input
              type="search"
              className="input !pl-9"
              placeholder="이름, 연락처(뒷자리), 행정동으로 검색…"
              aria-label="기 등록 대상자 검색"
              value={searchQ}
              onChange={e => setSearchQ(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs" style={{ color: 'var(--muted)' }}>
              <span>
                {searchQ.trim()
                  ? `검색 결과 ${lookupList.data?.total ?? 0}명`
                  : `등록된 대상자 (총 ${(lookupList.data?.total ?? 0).toLocaleString()}명 중 최근 표시)`}
              </span>
              {searchQ.trim() && (
                <button type="button" className="underline" onClick={() => setSearchQ('')}>검색 지우기</button>
              )}
            </div>

            {lookupList.data && lookupList.data.items.length > 0 ? (
              <ul className="max-h-60 space-y-1.5 overflow-y-auto pr-0.5">
                {lookupList.data.items.map(p => {
                  const age = calcAge(p.birth_date)
                  return (
                    <li key={p.id}>
                      <button type="button"
                        onClick={() => onSelectPerson(p)}
                        className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 text-left transition-colors hover:bg-[var(--surface-2)]"
                        style={{ border: '1px solid var(--line)', background: 'var(--surface)' }}>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-bold">{p.name}</span>
                            {age !== null && <span className="text-xs" style={{ color: 'var(--muted)' }}>만 {age}세</span>}
                            {p.history_only && <span className="chip !text-[10px]">이력</span>}
                          </div>
                          <div className="mt-0.5 truncate text-xs" style={{ color: 'var(--muted)' }}>
                            {p.district || '동 미등록'}
                            {p.birth_date ? ` · ${p.birth_date}` : ''}
                            {p.phone ? ` · ${p.phone}` : ''}
                          </div>
                        </div>
                        <ProtChip value={p.protection_class} />
                      </button>
                    </li>
                  )
                })}
              </ul>
            ) : !lookupList.isLoading ? (
              <div className="rounded-xl border border-dashed p-4 text-center text-sm" style={{ borderColor: 'var(--line)', color: 'var(--muted)' }}>
                <p>{searchQ.trim() ? `“${searchQ.trim()}”에 해당하는 대상자가 없습니다.` : '아직 등록된 대상자가 없습니다.'}</p>
              </div>
            ) : null}

            <button type="button" className="btn btn-sm w-full" onClick={startNewWithQuery}>
              <Icon as={Plus} size={14} />
              {searchQ.trim() ? `“${searchQ.trim()}” 신규 대상자로 바로 등록` : '목록에 없나요? 신규 대상자 등록하기'}
            </button>
          </div>
        </div>
      ) : (
        /* 신규 대상자 등록 모드 */
        <div className="space-y-3">
          <Field label="이름 *" hint="같은 이름의 기존 대상자가 있으면 아래에 표시됩니다 (동명이인은 자동 병합되지 않습니다)">
            <input className="input" value={newPerson.name}
              onChange={e => onChangeNewPerson({ name: e.target.value })}
              placeholder="예: 김복순" />
          </Field>

          {sameNameList.data && sameNameList.data.items.length > 0 && (
            <div className="space-y-1.5 rounded-xl p-2.5 text-xs" style={{ background: 'var(--sage-soft)', border: '1px solid color-mix(in srgb, var(--sage) 40%, var(--line))' }}>
              <p className="flex items-center gap-1 font-bold" style={{ color: 'var(--sage)' }}>
                <Icon as={Users} size={14} />같은 이름의 기존 대상자가 있습니다 — 혹시 이 분이신가요?
              </p>
              <ul className="space-y-1">
                {sameNameList.data.items.map(p => (
                  <li key={p.id}>
                    <button type="button" className="btn btn-sm !min-h-8 w-full justify-between text-xs"
                      onClick={() => { onSelectPerson(p); onModeChange('lookup') }}>
                      <span className="truncate">기존 #{p.id}: <b>{p.name}</b> · {p.district || '동 미등록'}{p.birth_date ? ` · ${p.birth_date}` : ''}</span>
                      <ProtChip value={p.protection_class} />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <Field label="보호구분">
              <select className="input" value={newPerson.protection_class}
                onChange={e => onChangeNewPerson({ protection_class: e.target.value })}>
                {protList.map(c => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <Field label="행정동">
              <DistrictSelect value={newPerson.district} districts={districts}
                onChange={district => onChangeNewPerson({ district })} />
            </Field>
          </div>

          <Field label="생년월일 (선택)">
            <BirthDateInput value={newPerson.birth_date} onChange={birth_date => onChangeNewPerson({ birth_date })} />
          </Field>

          <details className="rounded-xl px-3 py-2" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer text-xs font-semibold" style={{ color: 'var(--muted)' }}>
              연락처 · 가구 메모 추가 입력 (선택)
            </summary>
            <div className="mt-2.5 space-y-2.5">
              <Field label="연락처">
                <input className="input !min-h-9 text-sm" value={newPerson.phone}
                  onChange={e => onChangeNewPerson({ phone: e.target.value })} placeholder="예: 010-1234-5678" />
              </Field>
              <Field label="가구 메모">
                <textarea className="input text-sm" rows={2} value={newPerson.household_note}
                  onChange={e => onChangeNewPerson({ household_note: e.target.value })}
                  placeholder="예: 독거, 거동 불편, 보호자 연락처 등" />
              </Field>
            </div>
          </details>
        </div>
      )}
    </section>
  )
}
