import { useState } from 'react'
import { api } from '../../api'
import { resourceCode } from '../../design/tokens'
import { CategorySelect, useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { CodeTable, PersonItem, ResourceCardData } from '../../types'
import { PersonFields, RosterFields, type PersonFormValues } from '../../components/PersonFields'
import { protectionForQualification, rosterBody, rosterFormFrom, type RosterFormValues } from '../../lib/roster'
import { ColorPicker, Field, Modal } from '../../components/ui'

export function PersonEditor({ p, onClose, onSaved }: { p: Partial<PersonItem>; onClose: () => void; onSaved: () => void }) {
  const ui = useUi()
  const { codes, protectionClasses } = useTypeMeta()
  const [f, setF] = useState<PersonFormValues>({
    name: p.name ?? '', gender: p.gender ?? '', protection_class: p.protection_class ?? '일반',
    district: p.district ?? '', birth_date: p.birth_date ?? '', household_note: p.household_note ?? '', phone: p.phone ?? '',
  })
  const [r, setR] = useState<RosterFormValues>(() => rosterFormFrom(p))
  const onRoster = (patch: Partial<RosterFormValues>) => {
    setR(s => ({ ...s, ...patch }))
    if (patch.qualifications !== undefined) {   // 자격분류에 맞춰 보호구분을 따라 바꾼다(수급자 → 기초수급, 차상위 → 차상위)
      const prot = protectionForQualification(patch.qualifications, protectionClasses, codes?.qualifications)
      if (prot) setF(s => ({ ...s, protection_class: prot }))
    }
  }
  const save = async () => {
    const body = { ...f, birth_date: f.birth_date || null, ...rosterBody(r) }
    try {
      p.id ? await api.patch(`/api/persons/${p.id}`, body) : await api.post('/api/persons', body)
      ui.toast('ok', '저장했습니다')
      onSaved()
      onClose()
    } catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title={p.id ? '대상자 수정' : '대상자 추가'} wide="xl" onClose={onClose}>
      <div className="space-y-3">
        <div className="grid gap-4 md:grid-cols-2">
          <section>
            <h4 className="mb-2 text-sm font-bold">기본 정보 (가구원)</h4>
            <PersonFields value={f} onChange={patch => setF(s => ({ ...s, ...patch }))}
              protectionClasses={protectionClasses} districts={codes?.districts ?? []} nameHint="가구원성명" />
          </section>
          <section>
            <h4 className="mb-2 text-sm font-bold">자격·가구·장애</h4>
            <RosterFields value={r} onChange={onRoster} codes={codes} rrnCurrent={p.rrn_display} headRrnCurrent={p.head_rrn_display} />
          </section>
        </div>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose}>취소</button>
          <button className="btn btn-primary" disabled={!f.name.trim()} onClick={save}>저장</button>
        </div>
      </div>
    </Modal>
  )
}

export function ResourceEditor({ r, codes, onClose, onSaved }: { r: ResourceCardData; codes?: CodeTable; onClose: () => void; onSaved: () => void }) {
  const ui = useUi()
  const [f, setF] = useState({
    description: r.description, qty_total: r.qty_total, unit_price: r.unit_price,
    category: r.category, expires_at: r.expires_at ?? '', color: r.color ?? '',
  })
  const save = async () => {
    try {
      await api.patch<ResourceCardData>(`/api/resources/${r.id}`, f)
      onSaved()
      ui.toast('ok', '저장했습니다')
      onClose()
    } catch (e: any) { ui.toast('error', e.message) }
  }
  return (
    <Modal title={`자원 수정 · ${resourceCode(r.id)}`} onClose={onClose}>
      <div className="space-y-3">
        <Field label="자원 내용"><input className="input" value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="총 수량" hint={`이미 배부된 ${r.qty_allocated}개 미만으로는 줄일 수 없습니다`}>
            <input className="input" type="number" min={r.qty_allocated || 1} value={f.qty_total} onChange={e => setF({ ...f, qty_total: Number(e.target.value) })} />
          </Field>
          <Field label="단가(원)"><input className="input" type="number" min={0} value={f.unit_price} onChange={e => setF({ ...f, unit_price: Number(e.target.value) })} /></Field>
          <Field label="세부분류"><CategorySelect codes={codes} type={r.type} value={f.category} onChange={category => setF({ ...f, category })} /></Field>
          <Field label="유통기한"><input className="input" type="date" value={f.expires_at} onChange={e => setF({ ...f, expires_at: e.target.value })} /></Field>
        </div>
        <div><span className="mb-1 block text-sm font-semibold">카드 색상</span><ColorPicker value={f.color} onChange={color => setF({ ...f, color })} /></div>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose}>취소</button>
          <button className="btn btn-primary" onClick={save}>저장</button>
        </div>
      </div>
    </Modal>
  )
}
