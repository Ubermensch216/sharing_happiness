import { useState } from 'react'
import { VIOLATION_LABEL } from '../../design/tokens'
import { Modal } from '../../components/ui'
import { Icon, TriangleAlert } from '../../components/icons'

/** 규칙 위반 드롭은 거부하지 않고, 사유를 입력하면 예외로 허용한다(감사로그에 기록). */
export function OverrideDialog({ title, violations, onConfirm, onCancel }: {
  title: string
  violations: { code: string; message: string }[]
  onConfirm: (note: string) => void
  onCancel: () => void
}) {
  const [note, setNote] = useState('')
  return (
    <Modal title="규칙 예외 배정" onClose={onCancel}>
      <p className="mb-2 text-sm font-semibold">{title}</p>
      <ul className="mb-3 space-y-1 text-sm">
        {violations.map((v, i) => (
          <li key={i} className="flex gap-2"><span className="chip" style={{ color: 'var(--warn)' }}><Icon as={TriangleAlert} size={13} />{VIOLATION_LABEL[v.code] ?? v.code}</span><span>{v.message}</span></li>
        ))}
      </ul>
      <label className="block text-sm font-semibold" htmlFor="override-note">예외 사유 (필수)</label>
      <textarea id="override-note" className="input mt-1" rows={3} value={note} onChange={e => setNote(e.target.value)}
        placeholder="예: 방문 확인 결과 긴급 상황, 가족 구성원 추가 등" />
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onCancel}>취소</button>
        <button className="btn btn-primary" disabled={!note.trim()} onClick={() => onConfirm(note.trim())}>사유 기록하고 배정</button>
      </div>
    </Modal>
  )
}
