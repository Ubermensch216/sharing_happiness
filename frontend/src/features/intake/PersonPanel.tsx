import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, qs } from '../../api'
import { DistrictSelect, useTypeMeta } from '../../lib/useCodes'
import type { Page, PersonItem, PersonSummary } from '../../types'
import { BirthDateInput, Field, GenderInput, ProtChip, QualChips, StepBadge, calcAge } from '../../components/ui'
import { Icon, Search, UserPlus, Users } from '../../components/icons'
import { PersonSummaryCard } from './PersonSummaryCard'

export interface NewPersonDraft {
  name: string; gender: string; protection_class: string; district: string
  birth_date: string; phone: string; household_note: string
}

export function PersonPanel({
  mode, onModeChange, personId, onSelectPerson, onClearPerson,
  summary, summaryLoading, newPerson, onChangeNewPerson, activeRequestId, onSelectExistingRequest,
}: {
  mode: 'lookup' | 'new'
  onModeChange: (m: 'lookup' | 'new') => void
  personId: number | null
  onSelectPerson: (p: Pick<PersonItem, 'id' | 'name' | 'gender' | 'district' | 'protection_class' | 'birth_date'>) => void
  onClearPerson: () => void
  summary?: PersonSummary
  summaryLoading: boolean
  newPerson: NewPersonDraft
  onChangeNewPerson: (patch: Partial<NewPersonDraft>) => void
  activeRequestId: number | null
  onSelectExistingRequest: (reqId: number | null) => void
}) {
  const { codes, protectionClasses } = useTypeMeta()
  const [searchQ, setSearchQ] = useState('')
  const trimmedQ = searchQ.trim()

  const lookupList = useQuery({
    queryKey: ['intake-person-search', trimmedQ],
    enabled: mode === 'lookup' && !personId && trimmedQ.length > 0,
    queryFn: () => api.get<Page<PersonItem>>(`/api/persons${qs({ q: trimmedQ, size: 10, sort: 'name', order: 'asc' })}`),
  })

  const sameNameList = useQuery({
    queryKey: ['intake-same-name', newPerson.name.trim()],
    enabled: mode === 'new' && !personId && newPerson.name.trim().length >= 2,
    queryFn: () => api.get<Page<PersonItem>>(`/api/persons${qs({ q: newPerson.name.trim(), size: 5 })}`),
  })

  const districts = codes?.districts ?? []

  return (
    <section className="card space-y-3 p-4" aria-label="1단계: 지원 대상자 확인">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <StepBadge step={1} done={Boolean(personId || newPerson.name.trim())} />
          지원 대상자 (민원인)
        </h2>
        <div className="inline-flex rounded-xl p-0.5" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }} role="tablist" aria-label="대상자 입력 방식">
          <button type="button" role="tab" aria-selected={mode === 'lookup'} className="btn btn-sm !min-h-8 !border-0 !px-2.5 text-xs"
            style={mode === 'lookup' ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
            onClick={() => onModeChange('lookup')}>
            <Icon as={Search} size={13} />기존 조회
          </button>
          <button type="button" role="tab" aria-selected={mode === 'new'} className="btn btn-sm !min-h-8 !border-0 !px-2.5 text-xs"
            style={mode === 'new' ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
            onClick={() => { onClearPerson(); onModeChange('new') }}>
            <Icon as={UserPlus} size={13} />신규 등록
          </button>
        </div>
      </div>

      {personId ? (
        <PersonSummaryCard personId={personId} summary={summary} loading={summaryLoading}
          activeRequestId={activeRequestId} onSelectExistingRequest={onSelectExistingRequest}
          onChangePerson={() => { onClearPerson(); onModeChange('lookup') }} />
      ) : mode === 'lookup' ? (
        <div className="space-y-2.5">
          <div className="relative">
            <Icon as={Search} size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
            <input type="search" className="input !pl-9" placeholder="이름, 연락처(뒷자리), 행정동으로 검색…"
              aria-label="기 등록 대상자 검색" value={searchQ} onChange={e => setSearchQ(e.target.value)} />
          </div>
          <div className="space-y-2">
            {!trimmedQ ? (
              <p className="rounded-xl border border-dashed px-3 py-4 text-center text-xs leading-relaxed" style={{ borderColor: 'var(--line)', color: 'var(--muted)' }}>
                이름, 연락처(뒷자리) 또는 행정동을 입력하면<br />기존 등록 대상자를 조회할 수 있습니다.
              </p>
            ) : (
              <>
                <div className="flex items-center justify-between text-xs" style={{ color: 'var(--muted)' }}>
                  <span>{lookupList.isFetching && !lookupList.data ? '검색 중…' : `검색 결과 ${lookupList.data?.total ?? 0}명`}</span>
                  <button type="button" className="underline" onClick={() => setSearchQ('')}>검색 지우기</button>
                </div>
                {lookupList.data && lookupList.data.items.length > 0 ? (
                  <ul className="max-h-60 space-y-1.5 overflow-y-auto pr-0.5">
                    {lookupList.data.items.map(p => {
                      const age = calcAge(p.birth_date)
                      return (
                        <li key={p.id}>
                          <button type="button" onClick={() => onSelectPerson(p)}
                            className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 text-left transition-colors hover:bg-[var(--surface-2)]"
                            style={{ border: '1px solid var(--line)', background: 'var(--surface)' }}>
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-bold">{p.name}</span>
                                {p.gender && <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>{p.gender}</span>}
                                {age !== null && <span className="text-xs" style={{ color: 'var(--muted)' }}>만 {age}세</span>}
                                {p.history_only && <span className="chip !text-xs">이력</span>}
                              </div>
                              <div className="mt-0.5 truncate text-xs" style={{ color: 'var(--muted)' }}>
                                {p.district || '동 미등록'}{p.birth_date ? ` · ${p.birth_date}` : ''}{p.phone ? ` · ${p.phone}` : ''}
                              </div>
                              {!!p.qualifications?.length && <div className="mt-1"><QualChips items={p.qualifications} cls={p.qualification_class} /></div>}
                              {!!p.members?.length && (
                                <div className="mt-0.5 truncate text-xs" style={{ color: 'var(--muted)' }}>
                                  가구원: {p.members.map(m => `${m.name}${m.relation_to_head ? `(${m.relation_to_head})` : ''}`).join(', ')}
                                </div>
                              )}
                            </div>
                            <ProtChip value={p.protection_class} />
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                ) : !lookupList.isLoading ? (
                  <div className="rounded-xl border border-dashed p-4 text-center text-sm" style={{ borderColor: 'var(--line)', color: 'var(--muted)' }}>
                    <p>“{trimmedQ}”에 해당하는 대상자가 없습니다.</p>
                  </div>
                ) : null}
              </>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <Field label="이름 *" hint="같은 이름의 기존 대상자가 있으면 아래에 표시됩니다 (동명이인은 자동 병합되지 않습니다)">
            <input className="input" value={newPerson.name} onChange={e => onChangeNewPerson({ name: e.target.value })} placeholder="예: 김복순" />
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
                      <span className="truncate">기존 #{p.id}: <b>{p.name}</b>{p.gender ? `(${p.gender})` : ''} · {p.district || '동 미등록'}{p.birth_date ? ` · ${p.birth_date}` : ''}</span>
                      <ProtChip value={p.protection_class} />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Field label="성별 (선택)"><GenderInput value={newPerson.gender} onChange={gender => onChangeNewPerson({ gender })} /></Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="보호구분">
              <select className="input" value={newPerson.protection_class} onChange={e => onChangeNewPerson({ protection_class: e.target.value })}>
                {protectionClasses.map(c => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <Field label="행정동"><DistrictSelect value={newPerson.district} districts={districts} onChange={district => onChangeNewPerson({ district })} /></Field>
          </div>
          <Field label="생년월일 (선택)"><BirthDateInput value={newPerson.birth_date} onChange={birth_date => onChangeNewPerson({ birth_date })} /></Field>
          <details className="rounded-xl px-3 py-2" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer text-xs font-semibold" style={{ color: 'var(--muted)' }}>연락처 · 가구 메모 추가 입력 (선택)</summary>
            <div className="mt-2.5 space-y-2.5">
              <Field label="연락처"><input className="input !min-h-9 text-sm" value={newPerson.phone} onChange={e => onChangeNewPerson({ phone: e.target.value })} placeholder="예: 010-1234-5678" /></Field>
              <Field label="가구 메모"><textarea className="input text-sm" rows={2} value={newPerson.household_note} onChange={e => onChangeNewPerson({ household_note: e.target.value })} placeholder="예: 독거, 거동 불편, 보호자 연락처 등" /></Field>
            </div>
          </details>
        </div>
      )}
    </section>
  )
}
