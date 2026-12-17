import { won } from '../../api'
import { REQUEST_STATUS_LABEL } from '../../design/tokens'
import type { AllocationData, PersonCardData } from '../../types'
import { TypeChip } from '../../components/ui'
import { Check, ClipboardCheck, Columns3, Icon, Plus, RotateCcw, Sparkles, TriangleAlert, Truck } from '../../components/icons'

export interface CompletedState {
  personId: number
  personName: string
  request: PersonCardData | null
  mode: 'request_only' | 'confirm'
  allocations: AllocationData[]
  conflicts: string[]
}

export function IntakeCompletedBanner({
  completed, deliveringId, onDeliver, onClose, onMatchJustCreated, onGoBoard, onAddAnotherRequest, onResetAll,
}: {
  completed: CompletedState
  deliveringId: number | null
  onDeliver: (allocId: number) => void
  onClose: () => void
  onMatchJustCreated: () => void
  onGoBoard: () => void
  onAddAnotherRequest: () => void
  onResetAll: () => void
}) {
  return (
    <section className="appear card p-4" aria-live="polite"
      style={{ background: 'var(--sage-soft)', borderColor: 'color-mix(in srgb, var(--sage) 55%, var(--line))' }}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Icon as={ClipboardCheck} size={20} style={{ color: 'var(--sage)' }} />
            <h2 className="text-base font-extrabold">
              {completed.mode === 'request_only' && `${completed.personName}님의 지원 요청이 등록되었습니다`}
              {completed.mode === 'confirm' && (completed.allocations.length
                ? `${completed.personName}님 지원 배부가 확정되었습니다`
                : `${completed.personName}님의 요청은 등록했지만 배부는 확정하지 못했습니다`)}
            </h2>
            <span className="chip" style={{ background: 'var(--surface)' }}>
              {completed.request
                ? `요청 #${completed.request.id} · ${REQUEST_STATUS_LABEL[completed.request.status] ?? completed.request.status}`
                : '일반 배분 (요청 없음)'}
            </span>
          </div>
          <p className="text-xs" style={{ color: 'var(--muted)' }}>
            {completed.mode === 'request_only'
              ? '지금 바로 보유 자원을 매칭하거나, 매칭 보드에서 다른 대상자와 함께 일괄 배분할 수 있습니다.'
              : !completed.allocations.length
                ? '아래 사유를 확인한 뒤 다시 자원을 골라 확정하세요.'
                : '재고와 수혜 이력이 즉시 반영되었습니다. 창구에서 물품을 바로 전달했다면 아래에서 배부완료 처리하세요.'}
          </p>
        </div>
        <button type="button" className="btn btn-sm" onClick={onClose}>닫기</button>
      </div>

      {completed.allocations.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {completed.allocations.map(a => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-sm"
              style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
              <div className="flex flex-wrap items-center gap-2">
                <TypeChip type={a.type} />
                <b>{a.description}</b>
                <span>×{a.qty}</span>
                {a.amount > 0 && <span className="text-xs" style={{ color: 'var(--muted)' }}>({won(a.amount)})</span>}
                {a.score !== null && <span className="chip">{Math.round(a.score)}점</span>}
              </div>
              <div className="flex items-center gap-2">
                {a.status === 'confirmed' ? (
                  <button type="button" className="btn btn-sm btn-sage !min-h-8 text-xs"
                    disabled={deliveringId === a.id} onClick={() => onDeliver(a.id)}>
                    <Icon as={Truck} size={14} />{deliveringId === a.id ? '처리 중…' : '현장 배부완료 처리'}
                  </button>
                ) : a.status === 'delivered' ? (
                  <span className="chip" style={{ background: 'var(--sage)', color: '#fff', borderColor: 'transparent' }}>
                    <Icon as={Check} size={12} />배부완료
                  </span>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}

      {completed.conflicts.length > 0 && (
        <div className="mt-2 rounded-lg p-2 text-xs font-semibold" style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
          {completed.conflicts.map((c, i) => <div key={i}><Icon as={TriangleAlert} size={13} /> {c}</div>)}
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {completed.mode === 'request_only' && completed.request && (
          <button type="button" className="btn btn-sm btn-sage" onClick={onMatchJustCreated}>
            <Icon as={Sparkles} size={14} />방금 등록한 요청에 자원 매칭하기
          </button>
        )}
        <button type="button" className="btn btn-sm" onClick={onGoBoard}>
          <Icon as={Columns3} size={14} />매칭 보드에서 보기
        </button>
        <button type="button" className="btn btn-sm" onClick={onAddAnotherRequest}>
          <Icon as={Plus} size={14} />{completed.personName}님 추가 요청
        </button>
        <button type="button" className="btn btn-sm btn-primary" onClick={onResetAll}>
          <Icon as={RotateCcw} size={14} />다음 민원인 접수
        </button>
      </div>
    </section>
  )
}
