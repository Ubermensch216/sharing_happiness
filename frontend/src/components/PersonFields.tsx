import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { DistrictSelect } from '../lib/useCodes'
import { parseRrn, qualificationClass, rosterCodes, withCurrent, type RosterFormValues } from '../lib/roster'
import type { CodeTable, HouseholdMemberBrief } from '../types'
import { Check, ChevronDown, ShieldCheck, User, Users, Icon, type LucideIcon } from './icons'
import { Field, GenderInput, calcAge } from './ui'

export interface PersonFormValues {
  name: string
  gender: string
  protection_class: string
  district: string
  birth_date: string
  phone: string
  household_note: string
}

export interface PersonFormProps {
  value: PersonFormValues
  roster: RosterFormValues
  onChange: (patch: Partial<PersonFormValues>) => void
  onRosterChange: (patch: Partial<RosterFormValues>) => void
  codes?: CodeTable
  protectionClasses: string[]
  hasRrn?: boolean
  members?: HouseholdMemberBrief[]
  head?: HouseholdMemberBrief | null
  isMember?: boolean
  onOpenPerson?: (personId: number) => void
  disabled?: boolean
  layout?: 'modal' | 'compact'
}

function SectionCard({ icon, title, right, children }: {
  icon: LucideIcon
  title: string
  right?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="form-section">
      <div className="form-section-head">
        <h3 className="flex items-center gap-2 text-sm font-bold">
          <span className="form-section-icon"><Icon as={icon} size={15} /></span>
          <span>{title}</span>
        </h3>
        {right}
      </div>
      <div className="space-y-3">{children}</div>
    </section>
  )
}

function CollapsibleSection({ icon, title, summary, children }: {
  icon: LucideIcon
  title: string
  summary?: ReactNode
  children: ReactNode
}) {
  return (
    <details className="form-section group">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2 text-sm font-bold">
          <span className="form-section-icon"><Icon as={icon} size={15} /></span>
          <span>{title}</span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5 text-xs" style={{ color: 'var(--muted)' }}>
          {summary}
          <Icon as={ChevronDown} size={14} className="transition-transform group-open:rotate-180" />
        </span>
      </summary>
      <div className="mt-3 space-y-3 border-t pt-3" style={{ borderColor: 'var(--line)' }}>
        {children}
      </div>
    </details>
  )
}

function SavedBadge() {
  return (
    <span className="chip !py-0 !text-[11px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>
      <Icon as={Check} size={11} />등록됨
    </span>
  )
}

/** 내용 길이에 맞춰 자동으로 줄바꿈·높이 확장되어 전체 내용을 보여 주는 입력란. */
function AutoGrowTextarea({ value, onChange, disabled, placeholder }: {
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  placeholder?: string
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const sync = () => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    if (el.scrollHeight > 0) el.style.height = `${el.scrollHeight}px`
  }
  useLayoutEffect(() => {
    sync()
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(sync)
    ro.observe(el)
    return () => ro.disconnect()
  }, [value])
  return (
    <textarea ref={ref} rows={1} disabled={disabled} value={value}
      onChange={e => onChange(e.target.value)} placeholder={placeholder}
      className="input resize-none overflow-hidden break-words leading-relaxed"
      style={{ overflowWrap: 'anywhere' }} />
  )
}

/** 대상자 추가·수정 통합 폼: 기본 인적사항(연락처·거주지) / 복지 자격·보호구분·장애 / 가구·메모 3개 섹션으로 구조화. */
export function PersonForm({
  value, roster, onChange, onRosterChange, codes, protectionClasses,
  hasRrn, members, head, isMember, onOpenPerson, disabled, layout = 'modal',
}: PersonFormProps) {
  const isCompact = layout === 'compact'
  const { qualifications, disabilityTypes, disabilityGrades } = rosterCodes(codes)
  const known = Object.values(qualifications).flat()
  const outside = roster.qualifications.filter(q => !known.includes(q)) // 엑셀에서 들어온 목록 밖 값
  const cls = qualificationClass(roster.qualifications, qualifications)
  const districts = codes?.districts ?? []

  const setR = (k: keyof RosterFormValues) => (e: { target: { value: string } }) => onRosterChange({ [k]: e.target.value })
  const toggleQual = (q: string) => onRosterChange({
    qualifications: roster.qualifications.includes(q)
      ? roster.qualifications.filter(x => x !== q)
      : [...roster.qualifications, q],
  })

  const medicalOpts = withCurrent(['', '1종', '2종'], roster.medical_aid)
  const parsedRrn = parseRrn(roster.rrn)
  const displayBirthDate = parsedRrn?.birthDate || value.birth_date
  const displayAge = calcAge(displayBirthDate)
  const onRrnChange = (raw: string) => {
    onRosterChange({ rrn: raw })
    const parsed = parseRrn(raw)
    if (parsed && parsed.gender !== value.gender) onChange({ gender: parsed.gender })
  }
  const rrnBadge = parsedRrn ? (
    <span className="chip !py-0 !text-[11px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>
      생년월일 {parsedRrn.birthDate}{displayAge !== null ? ` · 만 ${displayAge}세` : ''} · {parsedRrn.gender}
    </span>
  ) : (hasRrn || value.birth_date) ? (
    <span className="flex flex-wrap items-center gap-1">
      {hasRrn && <SavedBadge />}
      {value.birth_date && (
        <span className="chip !py-0 !text-[11px]">
          {value.birth_date}{displayAge !== null ? ` · 만 ${displayAge}세` : ''}
        </span>
      )}
    </span>
  ) : undefined

  const basicBody = (
    <>
      <div className={isCompact ? 'grid grid-cols-1 gap-2.5' : 'grid grid-cols-1 gap-2.5 sm:grid-cols-[1fr_11.5rem]'}>
        <Field label="성명" required>
          <input className="input" disabled={disabled} value={value.name}
            onChange={e => onChange({ name: e.target.value })} placeholder="예: 김복순" />
        </Field>
        <Field label="성별">
          <GenderInput disabled={disabled} value={value.gender} onChange={gender => onChange({ gender })} />
        </Field>
      </div>
      <Field label="주민등록번호" badge={rrnBadge}
        hint={hasRrn
          ? '엑셀 명부와 연계됨(보안상 원문 비표시) · 번호 변경 시에만 새 번호 입력'
          : '대상자 명부 엑셀 일괄 업로드와 주민등록번호로 연계되며, 입력 시 생년월일·성별이 자동 반영됩니다'}>
        <input className="input num" disabled={disabled} value={roster.rrn} onChange={e => onRrnChange(e.target.value)} autoComplete="off"
          inputMode="numeric" placeholder={hasRrn ? '변경 시에만 새 번호 입력 (900101-1234567)' : '900101-1234567'} />
      </Field>
      <div className="border-t pt-3" style={{ borderColor: 'var(--line)' }}>
        <div className="mb-2 text-xs font-bold uppercase tracking-wide" style={{ color: 'var(--muted)' }}>연락처 · 거주지</div>
        <div className="space-y-3">
          <div className={isCompact ? 'grid grid-cols-1 gap-2.5' : 'grid grid-cols-1 gap-2.5 sm:grid-cols-2'}>
            <Field label="전화번호">
              <input className="input num" disabled={disabled} value={value.phone}
                onChange={e => onChange({ phone: e.target.value })} placeholder="02-000-0000" />
            </Field>
            <Field label="모바일번호">
              <input className="input num" disabled={disabled} value={roster.mobile}
                onChange={setR('mobile')} placeholder="010-0000-0000" />
            </Field>
          </div>
          <div className={isCompact ? 'grid grid-cols-1 gap-2.5' : 'grid grid-cols-1 gap-2.5 sm:grid-cols-[10.5rem_1fr]'}>
            <Field label="관리행정동">
              <DistrictSelect disabled={disabled} value={value.district} districts={districts}
                onChange={district => onChange({ district })} />
            </Field>
            <Field label="상세 주소">
              <input className="input" disabled={disabled} value={roster.address} onChange={setR('address')} placeholder="도로명 또는 지번 주소" />
            </Field>
          </div>
        </div>
      </div>
    </>
  )

  const qualBadge = (
    <span aria-live="polite" className="chip !text-xs"
      style={cls
        ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }
        : undefined}>
      자격분류: {cls || '없음'}
    </span>
  )

  const qualBody = (
    <>
      <div className={isCompact ? 'grid grid-cols-1 gap-2.5' : 'grid grid-cols-1 gap-2.5 sm:grid-cols-2'}>
        <Field label="보호구분"
          badge={cls ? <span className="chip !py-0 !text-[11px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>자격분류 연동</span> : undefined}>
          <select className="input" disabled={disabled} value={value.protection_class}
            onChange={e => onChange({ protection_class: e.target.value })}>
            {protectionClasses.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </Field>
        <Field label="의료급여">
          <div role="radiogroup" aria-label="의료급여"
            className="grid gap-1 rounded-xl p-1"
            style={{ gridTemplateColumns: `repeat(${medicalOpts.length}, minmax(0, 1fr))`, background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
            {medicalOpts.map(opt => {
              const active = (roster.medical_aid || '') === opt
              return (
                <button key={opt || 'none'} type="button" role="radio" aria-checked={active} disabled={disabled}
                  onClick={() => onRosterChange({ medical_aid: opt })}
                  className="btn btn-sm !min-h-8 !border-0 text-xs font-semibold"
                  style={active
                    ? { background: 'var(--surface)', color: 'var(--text)', boxShadow: 'var(--shadow)' }
                    : { background: 'transparent', color: 'var(--muted)' }}>
                  {opt || '없음'}
                </button>
              )
            })}
          </div>
        </Field>
      </div>

      <div>
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="field-label">자격명 (복수 선택)</span>
          {roster.qualifications.length > 0 && (
            <span className="text-xs font-semibold" style={{ color: 'var(--sage)' }}>
              {roster.qualifications.length}개 선택됨
            </span>
          )}
        </div>
        <div className="space-y-2.5 rounded-xl p-2.5" style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
          {Object.entries(qualifications).map(([group, names]) => (
            <div key={group} role="group" aria-label={group}>
              <div className="mb-1 text-xs font-bold" style={{ color: 'var(--muted)' }}>{group}</div>
              <div className="flex flex-wrap gap-1.5">
                {names.map(q => {
                  const on = roster.qualifications.includes(q)
                  return (
                    <button key={q} type="button" aria-pressed={on} disabled={disabled}
                      onClick={() => toggleQual(q)} className={`qual-pill ${on ? 'on' : ''}`}>
                      {on && <Icon as={Check} size={13} />}
                      <span>{q}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
          {outside.length > 0 && (
            <div role="group" aria-label="목록 밖 자격">
              <div className="mb-1 text-xs font-bold" style={{ color: 'var(--muted)' }}>기타 (명부 원문)</div>
              <div className="flex flex-wrap gap-1.5">
                {outside.map(q => {
                  const on = roster.qualifications.includes(q)
                  return (
                    <button key={q} type="button" aria-pressed={on} disabled={disabled}
                      onClick={() => toggleQual(q)} className={`qual-pill ${on ? 'on' : ''}`}>
                      {on && <Icon as={Check} size={13} />}
                      <span>{q} (목록 밖)</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      <Field label="보유자격 (명부 원문)">
        <AutoGrowTextarea disabled={disabled} value={roster.held_qualifications}
          onChange={held_qualifications => onRosterChange({ held_qualifications })}
          placeholder="명부 원본 보유자격 문자열 (선택)" />
      </Field>

      <div className="border-t pt-3" style={{ borderColor: 'var(--line)' }}>
        <div className="mb-2 text-xs font-bold uppercase tracking-wide" style={{ color: 'var(--muted)' }}>장애 정보</div>
        <div className={isCompact ? 'grid grid-cols-1 gap-2.5' : 'grid grid-cols-1 gap-2.5 sm:grid-cols-2'}>
          <Field label="장애유형">
            <select className="input" disabled={disabled} value={roster.disability_type} onChange={setR('disability_type')}>
              <option value="">없음</option>
              {withCurrent(disabilityTypes, roster.disability_type).map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </Field>
          <Field label="장애정도">
            <select className="input" disabled={disabled} value={roster.disability_grade} onChange={setR('disability_grade')}>
              <option value="">{roster.disability_type ? '정도 선택' : '없음'}</option>
              {withCurrent(disabilityGrades, roster.disability_grade).map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </Field>
        </div>
      </div>
    </>
  )

  const hasMembers = Boolean(members && members.length > 0)
  const showHeadBox = Boolean(isMember && head)
  const hasHouseholdBlock = hasMembers || showHeadBox

  const householdBody = (
    <>
      {hasMembers && members && (
        <div>
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-bold uppercase tracking-wide" style={{ color: 'var(--muted)' }}>소속 가구원</span>
            <div className="flex items-center gap-1.5">
              {roster.household_size && <span className="text-xs" style={{ color: 'var(--muted)' }}>총 가구원수 {roster.household_size}명</span>}
              <span className="chip !py-0 !text-[11px]">{members.length}명</span>
            </div>
          </div>
          <ul className="space-y-2">
            {members.map(m => {
              const mAge = calcAge(m.birth_date)
              const meta = [
                m.rrn_display,
                m.qualification || m.protection_class,
                m.medical_aid ? `의료급여 ${m.medical_aid}` : '',
                m.disability_type ? `${m.disability_type}${m.disability_grade ? `(${m.disability_grade})` : ''}` : '',
                m.mobile || m.phone,
              ].filter(Boolean).join(' · ')
              return (
                <li key={m.id} className="space-y-1 rounded-xl border p-2.5" style={{ background: 'var(--surface)', borderColor: 'var(--line)' }}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-xs">
                      <b className="text-sm">{m.name}</b>
                      {m.relation_to_head && <span className="chip !py-0 !text-[11px]">{m.relation_to_head}</span>}
                      {m.gender && <span style={{ color: 'var(--muted)' }}>{m.gender}</span>}
                      {m.birth_date && (
                        <span className="num" style={{ color: 'var(--muted)' }}>
                          {m.birth_date}{mAge !== null ? ` (만 ${mAge}세)` : ''}
                        </span>
                      )}
                      {m.roster_status === 'dropped' && (
                        <span className="chip !py-0 !text-[11px]" style={{ background: 'var(--accent-soft)', color: 'var(--warn)', borderColor: 'transparent' }}>명단 제외</span>
                      )}
                    </div>
                    {onOpenPerson && (
                      <button type="button" disabled={disabled} className="btn btn-sm !min-h-7 !px-2 text-xs"
                        onClick={() => onOpenPerson(m.id)}>
                        상세 조회
                      </button>
                    )}
                  </div>
                  {meta && <p className="text-xs break-words" style={{ color: 'var(--muted)' }}>{meta}</p>}
                </li>
              )
            })}
          </ul>
        </div>
      )}

      {showHeadBox && head && (
        <div className={hasMembers ? 'border-t pt-3' : undefined} style={hasMembers ? { borderColor: 'var(--line)' } : undefined}>
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-2.5 text-xs"
            style={{ background: 'var(--sage-soft)', borderColor: 'color-mix(in srgb, var(--sage) 40%, var(--line))' }}>
            <div>
              <span className="font-semibold" style={{ color: 'var(--muted)' }}>소속 가구주: </span>
              <b className="text-sm">{head.name}</b>
              {(head.birth_date || head.rrn_display) && (
                <span className="ml-1.5 num" style={{ color: 'var(--muted)' }}>
                  ({[head.birth_date, head.rrn_display].filter(Boolean).join(' · ')})
                </span>
              )}
            </div>
            {onOpenPerson && (
              <button type="button" disabled={disabled} className="btn btn-sm !min-h-7 !px-2 text-xs"
                onClick={() => onOpenPerson(head.id)}>
                가구주 정보 보기
              </button>
            )}
          </div>
        </div>
      )}

      <div className={hasHouseholdBlock ? 'border-t pt-3' : undefined} style={hasHouseholdBlock ? { borderColor: 'var(--line)' } : undefined}>
        <Field label="가구 메모">
          <textarea className="input" rows={3} disabled={disabled} value={value.household_note}
            onChange={e => onChange({ household_note: e.target.value })}
            placeholder="예: 독거, 거동불편, 보호자 연락처, 방문 시 유의사항 등" />
        </Field>
      </div>
    </>
  )

  if (isCompact) {
    const qualSummary = [
      value.protection_class,
      roster.qualifications.length ? `자격 ${roster.qualifications.length}` : '',
      roster.disability_type,
    ].filter(Boolean).join(' · ')
    const hhSummary = [
      members?.length ? `가구원 ${members.length}명` : '',
      showHeadBox && head ? `가구주 ${head.name}` : '',
      value.household_note.trim() ? '메모 있음' : '',
    ].filter(Boolean).join(' · ')
    return (
      <div className="space-y-3">
        <SectionCard icon={User} title="기본 인적사항">{basicBody}</SectionCard>
        <CollapsibleSection icon={ShieldCheck} title="복지 자격 · 보호구분 · 장애" summary={qualSummary && <span>{qualSummary}</span>}>
          <div className="mb-1 flex justify-end">{qualBadge}</div>
          {qualBody}
        </CollapsibleSection>
        <CollapsibleSection icon={Users} title="가구 · 메모" summary={hhSummary && <span>{hhSummary}</span>}>
          {householdBody}
        </CollapsibleSection>
      </div>
    )
  }

  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <div className="space-y-4">
        <SectionCard icon={User} title="1. 기본 인적사항">{basicBody}</SectionCard>
        <SectionCard icon={Users} title="3. 가구 · 메모">{householdBody}</SectionCard>
      </div>
      <div className="space-y-4">
        <SectionCard icon={ShieldCheck} title="2. 복지 자격 · 보호구분 · 장애" right={qualBadge}>{qualBody}</SectionCard>
      </div>
    </div>
  )
}
