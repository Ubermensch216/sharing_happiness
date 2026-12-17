import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { resourceCode } from '../../design/tokens'
import { CategorySelect, useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { CodeTable, PersonItem, ResourceCardData } from '../../types'
import { PersonForm, type PersonFormValues } from '../../components/PersonFields'
import { fetchPersonDetail, parseRrn, protectionForQualification, qualificationClass, rosterBody, rosterFormFrom, type RosterFormValues } from '../../lib/roster'
import { ColorPicker, Field, Modal, ProtChip, calcAge } from '../../components/ui'

export function PersonEditor({ p, onClose, onSaved, onSelectPerson }: {
  p: Partial<PersonItem>; onClose: () => void; onSaved: () => void; onSelectPerson?: (person: PersonItem) => void
}) {
  const ui = useUi()
  const qc = useQueryClient()
  const { codes, protectionClasses } = useTypeMeta()
  const detailQuery = useQuery({
    queryKey: ['person-detail', p.id],
    queryFn: () => fetchPersonDetail(p.id!),
    enabled: Boolean(p.id),
  })
  const detail = detailQuery.data
  const [f, setF] = useState<PersonFormValues>({
    name: p.name ?? '', gender: p.gender ?? '', protection_class: p.protection_class ?? '일반',
    district: p.district ?? '', birth_date: p.birth_date ?? '', household_note: p.household_note ?? '', phone: p.phone ?? '',
  })
  const [r, setR] = useState<RosterFormValues>(() => rosterFormFrom(p))
  const [saving, setSaving] = useState(false)

  const onRoster = (patch: Partial<RosterFormValues>) => {
    setR(s => ({ ...s, ...patch }))
    if (patch.qualifications !== undefined) {   // 자격분류에 맞춰 보호구분을 따라 바꾼다(수급자 → 기초수급, 차상위 → 차상위)
      const prot = protectionForQualification(patch.qualifications, protectionClasses, codes?.qualifications)
      if (prot) setF(s => ({ ...s, protection_class: prot }))
    }
  }

  const save = async () => {
    if (!f.name.trim() || saving) return
    setSaving(true)
    const { birth_date: _ignoredBirthDate, ...rest } = f
    const body = { ...rest, ...rosterBody(r) }
    try {
      p.id ? await api.patch(`/api/persons/${p.id}`, body) : await api.post('/api/persons', body)
      qc.invalidateQueries({ queryKey: ['person-detail'] })
      ui.toast('ok', '저장했습니다')
      onSaved()
      onClose()
    } catch (e: any) { ui.toast('error', e.message) } finally { setSaving(false) }
  }

  const openPerson = async (personId: number) => {
    try {
      const next = await fetchPersonDetail(personId)
      onSelectPerson?.(next)
    } catch (e: any) { ui.toast('error', e.message) }
  }

  const cls = qualificationClass(r.qualifications, codes?.qualifications)
  const effectiveBirthDate = parseRrn(r.rrn)?.birthDate || f.birth_date
  const age = calcAge(effectiveBirthDate)
  const isMember = detail?.is_member ?? p.is_member
  const showChips = Boolean(p.id || f.name.trim() || effectiveBirthDate || f.district || r.qualifications.length)
  const subtitle = showChips ? (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <ProtChip value={f.protection_class} />
      {cls && <span className="chip" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>{cls}</span>}
      {isMember && <span className="chip">가구원{r.relation_to_head ? ` (${r.relation_to_head})` : ''}</span>}
      {age !== null && <span className="chip">만 {age}세</span>}
      {f.district && <span className="chip">{f.district}</span>}
      {p.roster_status === 'dropped' && (
        <span className="chip" style={{ background: 'var(--accent-soft)', color: 'var(--warn)', borderColor: 'transparent' }}>명단 제외됨</span>
      )}
    </div>
  ) : (
    <p className="text-xs" style={{ color: 'var(--muted)' }}>
      * 표시된 성명만 입력해도 등록할 수 있으며, 나머지 명부 정보는 나중에 보완할 수 있습니다.
    </p>
  )

  const footer = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="text-xs" style={{ color: 'var(--muted)' }}>
        <span style={{ color: 'var(--accent)' }}>*</span> 성명은 필수 입력입니다
      </span>
      <div className="flex items-center gap-2">
        <button type="button" className="btn" disabled={saving} onClick={onClose}>취소</button>
        <button type="button" className="btn btn-primary" disabled={saving || !f.name.trim()} onClick={save}>
          {saving ? '저장 중…' : '저장'}
        </button>
      </div>
    </div>
  )

  return (
    <Modal title={p.id ? `대상자 수정 · ${f.name.trim() || p.name || ''}` : '대상자 추가'}
      subtitle={subtitle} footer={footer} wide="xl" onClose={onClose}>
      <PersonForm layout="modal" value={f} roster={r}
        onChange={patch => setF(s => ({ ...s, ...patch }))} onRosterChange={onRoster}
        codes={codes} protectionClasses={protectionClasses}
        hasRrn={detail?.has_rrn ?? p.has_rrn}
        members={detail?.members ?? p.members} head={detail?.head ?? p.head} isMember={isMember}
        onOpenPerson={onSelectPerson ? openPerson : undefined} disabled={saving} />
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
  const footer = (
    <div className="flex justify-end gap-2">
      <button type="button" className="btn" onClick={onClose}>취소</button>
      <button type="button" className="btn btn-primary" onClick={save}>저장</button>
    </div>
  )
  return (
    <Modal title={`자원 수정 · ${resourceCode(r.id)}`} footer={footer} onClose={onClose}>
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
      </div>
    </Modal>
  )
}
