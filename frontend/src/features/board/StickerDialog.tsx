import type { AllocationData } from '../../types'
import { Modal, QtyStepper } from '../../components/ui'
import { Explain } from '../../components/Explain'
import { ChipView } from '../../components/icons'

/** 드롭한 스티커를 클릭하면 열리는 수량 수정/취소 창 */
export function StickerDialog({ a, onClose, onQty, onDelete }: { a: AllocationData; onClose: () => void; onQty: (q: number) => void; onDelete: () => void }) {
  return (
    <Modal title={`${a.person_name} ← ${a.description}`} onClose={onClose}>
      <QtyStepper value={a.qty} onChange={onQty} size="lg" />
      {a.chips.length > 0 && <div className="mb-2 flex flex-wrap gap-1">{a.chips.map(c => <ChipView key={c.key} c={c} />)}</div>}
      {a.request_id && a.resource_id && <Explain requestId={a.request_id} resourceId={a.resource_id} />}
      <div className="mt-4 flex justify-between">
        <button className="btn" onClick={onDelete}>이 배정 취소</button>
        <button className="btn btn-primary" onClick={onClose}>닫기</button>
      </div>
    </Modal>
  )
}
