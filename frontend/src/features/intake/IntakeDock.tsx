import { won } from '../../api'
import type { PersonCardData } from '../../types'
import { ClipboardPen, Icon, Zap } from '../../components/icons'
import type { SelectedResource } from './ResourceMatcher'

export function IntakeDock({
  personLabel, typeLabel, hasType, activeRequest, hasRequestInput, selectedList, selectedTotalAmount,
  submitting, canRequestOnly, canConfirm, onExecute,
}: {
  personLabel: string
  typeLabel: string
  hasType: boolean
  activeRequest: PersonCardData | null
  hasRequestInput: boolean
  selectedList: SelectedResource[]
  selectedTotalAmount: number
  submitting: boolean
  canRequestOnly: boolean
  canConfirm: boolean
  onExecute: (mode: 'request_only' | 'confirm') => void
}) {
  return (
    <div className="intake-dock flex flex-wrap items-center justify-between gap-3 p-3.5" role="region" aria-label="요청 등록 및 자원 매칭 실행">
      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="flex flex-wrap items-center gap-1.5 text-sm font-bold">
          <span className="truncate">{personLabel}</span>
          <span aria-hidden style={{ color: 'var(--muted)' }}>·</span>
          <span style={{ color: hasType ? 'var(--sage)' : 'var(--muted)' }}>{typeLabel}</span>
        </div>
        <div className="truncate text-xs" style={{ color: 'var(--muted)' }}>
          {selectedList.length > 0 ? (
            <>
              선택 자원 <b>{selectedList.map(s => `${s.item.resource.description} ×${s.qty}`).join(', ')}</b>
              {selectedTotalAmount > 0 && <> · 합계 <b>{won(selectedTotalAmount)}</b></>}
            </>
          ) : activeRequest ? (
            '위 보유 자원 목록에서 배정할 자원을 선택하세요.'
          ) : hasRequestInput ? (
            '자원을 선택하지 않으면 요청만 등록되며, 이후 매칭 보드에서 배분할 수 있습니다.'
          ) : (
            '위 보유 자원을 선택해 바로 배부 확정하거나, 2단계 요청 입력 후 요청만 등록할 수 있습니다.'
          )}
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {selectedList.length === 0 ? (
          !activeRequest ? (
            <button type="button" className="btn btn-primary" disabled={submitting || !canRequestOnly}
              onClick={() => onExecute('request_only')}>
              <Icon as={ClipboardPen} size={16} />{submitting ? '등록 중…' : '요청만 등록'}
            </button>
          ) : (
            <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>자원을 선택해 주세요</span>
          )
        ) : (
          <button type="button" className="btn btn-primary" disabled={submitting || !canConfirm}
            onClick={() => onExecute('confirm')}
            title={activeRequest || !hasRequestInput ? '선택한 자원을 바로 배부 확정합니다' : '요청을 등록하고 선택한 자원을 바로 배부 확정합니다'}>
            <Icon as={Zap} size={16} />{submitting ? '확정 중…' : (activeRequest || !hasRequestInput) ? '배부 확정' : '요청 등록 + 배부 확정'}
          </button>
        )}
      </div>
    </div>
  )
}
