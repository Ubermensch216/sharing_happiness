import { DistrictSelect } from '../lib/useCodes'
import { qualificationClass, rosterCodes, withCurrent, type RosterFormValues } from '../lib/roster'
import type { CodeTable } from '../types'
import { BirthDateInput, Field, GenderInput } from './ui'

/** 대상자 명부 항목(자격·가구·장애·연락처) 입력. 저장된 주민번호는 안내 문구로만 보여 주고(마스킹은 설정을 따름), 바꿀 때만 새로 입력한다. */
export function RosterFields({ value, onChange, codes, rrnCurrent, headRrnCurrent, disabled }: {
  value: RosterFormValues
  onChange: (patch: Partial<RosterFormValues>) => void
  codes?: CodeTable
  rrnCurrent?: string
  headRrnCurrent?: string
  disabled?: boolean
}) {
  const { qualifications, disabilityTypes, disabilityGrades } = rosterCodes(codes)
  const known = Object.values(qualifications).flat()
  const outside = value.qualifications.filter(q => !known.includes(q))     // 엑셀에서 들어온 목록 밖 값
  const cls = qualificationClass(value.qualifications, qualifications)
  const toggle = (q: string) => onChange({
    qualifications: value.qualifications.includes(q) ? value.qualifications.filter(x => x !== q) : [...value.qualifications, q],
  })
  const box = (q: string, note = '') => (
    <label key={q} className="flex items-center gap-1.5 text-sm">
      <input type="checkbox" disabled={disabled} checked={value.qualifications.includes(q)} onChange={() => toggle(q)} />{q}{note}
    </label>
  )
  const set = (k: keyof RosterFormValues) => (e: { target: { value: string } }) => onChange({ [k]: e.target.value })
  return (
    <div className="space-y-2.5">
      <Field label="가구원주민등록번호" hint={rrnCurrent ? `현재 ${rrnCurrent} · 바꿀 때만 입력` : '입력하면 생년월일·성별이 자동으로 채워집니다'}>
        <input className="input" disabled={disabled} value={value.rrn} onChange={set('rrn')} autoComplete="off"
          inputMode="numeric" placeholder={rrnCurrent || '900101-1234567'} />
      </Field>
      <fieldset className="rounded-xl p-2" style={{ border: '1px solid var(--line)' }}>
        <legend className="px-1 text-sm font-semibold">자격명 (여러 개 선택) · 자격분류: <span aria-live="polite">{cls || '없음'}</span></legend>
        <div className="grid grid-cols-2 gap-2">
          {Object.entries(qualifications).map(([group, names]) => (
            <div key={group} role="group" aria-label={group} className="space-y-1">
              <div className="text-xs font-bold" style={{ color: 'var(--muted)' }}>{group}</div>
              {names.map(n => box(n))}
            </div>
          ))}
        </div>
        {outside.length > 0 && <div className="mt-1 space-y-1">{outside.map(q => box(q, ' (목록 밖)'))}</div>}
      </fieldset>
      <div className="grid grid-cols-3 gap-2">
        <Field label="가구주성명">
          <input className="input" disabled={disabled} value={value.head_name} onChange={set('head_name')} />
        </Field>
        <Field label="가구주와의관계">
          <input className="input" disabled={disabled} value={value.relation_to_head} onChange={set('relation_to_head')}
            list="relation-options" placeholder="본인, 배우자, 자녀…" />
          <datalist id="relation-options">{['본인', '배우자', '자녀', '부', '모', '손자녀', '형제자매', '기타'].map(r => <option key={r} value={r} />)}</datalist>
        </Field>
        <Field label="가구원수">
          <input className="input" type="number" min={1} max={99} disabled={disabled} value={value.household_size} onChange={set('household_size')} />
        </Field>
      </div>
      <Field label="가구주주민번호" hint={headRrnCurrent ? `현재 ${headRrnCurrent} · 바꿀 때만 입력` : '같은 가구원을 묶는 데 씁니다'}>
        <input className="input" disabled={disabled} value={value.head_rrn} onChange={set('head_rrn')} autoComplete="off"
          inputMode="numeric" placeholder={headRrnCurrent || '본인이 가구주면 같은 번호'} />
      </Field>
      <Field label="주소">
        <input className="input" disabled={disabled} value={value.address} onChange={set('address')} />
      </Field>
      <div className="grid grid-cols-3 gap-2">
        <Field label="장애유형">
          <select className="input" disabled={disabled} value={value.disability_type} onChange={set('disability_type')}>
            <option value="">없음</option>
            {withCurrent(disabilityTypes, value.disability_type).map(t => <option key={t} value={t}>{t}</option>)}
          </select>
        </Field>
        <Field label="장애정도">
          <select className="input" disabled={disabled} value={value.disability_grade} onChange={set('disability_grade')}>
            <option value="">없음</option>
            {withCurrent(disabilityGrades, value.disability_grade).map(t => <option key={t} value={t}>{t}</option>)}
          </select>
        </Field>
        <Field label="의료급여">
          <input className="input" disabled={disabled} value={value.medical_aid} onChange={set('medical_aid')} list="medical-aid-options" placeholder="1종, 2종" />
          <datalist id="medical-aid-options"><option value="1종" /><option value="2종" /></datalist>
        </Field>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Field label="모바일번호">
          <input className="input" disabled={disabled} value={value.mobile} onChange={set('mobile')} placeholder="010-0000-0000" />
        </Field>
        <Field label="보유자격">
          <input className="input" disabled={disabled} value={value.held_qualifications} onChange={set('held_qualifications')} />
        </Field>
      </div>
    </div>
  )
}

export interface PersonFormValues {
  name: string
  gender: string
  protection_class: string
  district: string
  birth_date: string
  phone: string
  household_note: string
}

/** 대상자 기본 정보 입력 필드 묶음(등록/수정 공용). */
export function PersonFields({ value, onChange, protectionClasses, districts, disabled, nameHint, namePlaceholder }: {
  value: PersonFormValues
  onChange: (patch: Partial<PersonFormValues>) => void
  protectionClasses: string[]
  districts: string[]
  disabled?: boolean
  nameHint?: string
  namePlaceholder?: string
}) {
  return (
    <div className="space-y-2.5">
      <Field label="성명" hint={nameHint}>
        <input className="input" disabled={disabled} value={value.name}
          onChange={e => onChange({ name: e.target.value })} placeholder={namePlaceholder ?? '예: 김복순'} />
      </Field>
      <Field label="성별 (선택)">
        <GenderInput disabled={disabled} value={value.gender} onChange={gender => onChange({ gender })} />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="보호구분">
          <select className="input" disabled={disabled} value={value.protection_class}
            onChange={e => onChange({ protection_class: e.target.value })}>
            {protectionClasses.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </Field>
        <Field label="관리행정동">
          <DistrictSelect disabled={disabled} value={value.district} districts={districts}
            onChange={district => onChange({ district })} />
        </Field>
      </div>
      <Field label="생년월일 (선택)">
        <BirthDateInput disabled={disabled} value={value.birth_date} onChange={birth_date => onChange({ birth_date })} />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="전화번호 (선택)">
          <input className="input" disabled={disabled} value={value.phone}
            onChange={e => onChange({ phone: e.target.value })} placeholder="010-0000-0000" />
        </Field>
        <Field label="가구 메모 (선택)">
          <input className="input" disabled={disabled} value={value.household_note}
            onChange={e => onChange({ household_note: e.target.value })} placeholder="독거, 거동불편 등" />
        </Field>
      </div>
    </div>
  )
}
