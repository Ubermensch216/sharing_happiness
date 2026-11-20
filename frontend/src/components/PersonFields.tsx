import { DistrictSelect } from '../lib/useCodes'
import { BirthDateInput, Field, GenderInput } from './ui'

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
        <Field label="행정동">
          <DistrictSelect disabled={disabled} value={value.district} districts={districts}
            onChange={district => onChange({ district })} />
        </Field>
      </div>
      <Field label="생년월일 (선택)">
        <BirthDateInput disabled={disabled} value={value.birth_date} onChange={birth_date => onChange({ birth_date })} />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="연락처 (선택)">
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
