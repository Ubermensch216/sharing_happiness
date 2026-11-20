import type { AllocationData } from '../../types'
import { Modal } from '../../components/ui'
import { Explain } from './Explain'
import { Icon, ChipView, Minus, Plus } from '../../components/icons'

/** 드롭한 스티커를 클릭하면 열리는 수량 수정/취소 창 */
export function StickerDialog({ a, onClose, onQty, onDelete }: { a: AllocationData; onClose: () => void; onQty: (q: number) => void; onDelete: () => void }) {
  return (
    <Modal title={`${a.person_name} ← ${a.description}`} onClose={onClose}>
      <div className="flex items-center justify-center gap-4 py-2">
        <button className="btn" aria-label="수량 줄이기" disabled={a.qty <= 1} onClick={() => onQty(a.qty - 1)}><Icon as={Minus} size={16} /></button>
        <span className="text-3xl font-extrabold" aria-live="polite" aria-label={`수량 ${a.qty}`}>{a.qty}</span>
        <button className="btn" aria-label="수량 늘리기" onClick={() => onQty(a.qty + 1)}><Icon as={Plus} size={16} /></button>
      </div>
      {a.chips.length > 0 && <div className="mb-2 flex flex-wrap gap-1">{a.chips.map(c => <ChipView key={c.key} c={c} />)}</div>}
      {a.request_id && a.resource_id && <Explain requestId={a.request_id} resourceId={a.resource_id} />}
      <div className="mt-4 flex justify-between">
        <button className="btn" onClick={onDelete}>이 배정 취소</button>
        <button className="btn btn-primary" onClick={onClose}>닫기</button>
      </div>
    </Modal>
  )
}
