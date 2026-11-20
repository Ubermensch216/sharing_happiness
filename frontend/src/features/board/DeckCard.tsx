import { useDraggable, useDroppable } from '@dnd-kit/core'
import type { Candidate, ResourceCardData } from '../../types'
import { TypeChip } from '../../components/ui'
import { colorVar, resourceCode } from '../../design/tokens'
import { Icon, TypeIcon, Lock, Hourglass } from '../../components/icons'

export function Gauge({ r }: { r: Pick<ResourceCardData, 'qty_total' | 'qty_allocated' | 'qty_drafted'> }) {
  const t = Math.max(1, r.qty_total)
  const a = (r.qty_allocated / t) * 100
  const d = (r.qty_drafted / t) * 100
  return (
    <div className="gauge h-2 w-full overflow-hidden rounded-full" style={{ background: 'var(--surface-2)' }} role="img"
      aria-label={`배부 ${r.qty_allocated}, 초안 ${r.qty_drafted}, 전체 ${r.qty_total}`}>
      <div className="flex h-full">
        <i style={{ width: `${a}%`, background: `var(--sage)` }} />
        <i style={{ width: `${d}%`, background: 'repeating-linear-gradient(45deg, var(--accent) 0 4px, transparent 4px 8px)' }} />
      </div>
    </div>
  )
}

export function DeckCardView({ r, lift, score, selected }: { r: ResourceCardData; lift?: boolean; score?: Candidate; selected?: boolean }) {
  const done = r.qty_free <= 0
  return (
    <div className={`card relative p-3 pl-5 ${lift ? 'lift' : ''}`}
      style={{ outline: selected ? '3px solid var(--focus)' : undefined, background: done ? 'var(--surface-2)' : undefined }}>
      {/* 사용자가 고른 색의 세로 막대(카드 모서리를 따라 휘지 않도록 안쪽에 둔다) */}
      <span aria-hidden className="absolute bottom-2.5 left-2 top-2.5 w-1.5 rounded-full" style={{ background: colorVar(r.color) }} />
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="font-mono text-[11px] font-semibold leading-tight" style={{ color: 'var(--muted)' }}>{resourceCode(r.id)}</div>
          <div className="mt-0.5 flex items-center gap-1 text-sm font-bold"><TypeIcon type={r.type} size={16} /><span className="truncate">{r.description || r.category_label}</span></div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
            <TypeChip type={r.type} label={r.category_label} />
            {r.donor && <span className="truncate">{r.donor.name} 기탁</span>}
          </div>
        </div>
        {score && (
          <span className="chip shrink-0" style={{ background: score.eligible ? 'var(--sage-soft)' : 'var(--surface-2)', color: score.eligible ? 'var(--sage)' : 'var(--muted)' }}
            title={score.violations.map(v => v.message).join(' / ')}>
            {score.eligible ? `${Math.round(score.score)}점` : <><Icon as={Lock} size={13} /><span className="sr-only">배정 불가</span></>}
          </span>
        )}
      </div>
      <div className="mt-2"><Gauge r={r} /></div>
      <div className="mt-1 flex items-center justify-between text-xs">
        <span className="font-semibold">남은 {r.qty_free} / {r.qty_total}</span>
        <span className="flex items-center gap-1">
          {r.review_reason && !r.expired && <span className="chip" title={r.review_reason} style={{ color: 'var(--warn)' }}>검토</span>}
          {r.expiry_days !== null && (
            <span className="chip" style={{ color: r.expired ? 'var(--danger)' : r.expiring_soon ? 'var(--warn)' : undefined }}>
              <Icon as={Hourglass} size={12} /> {r.expired ? '만료' : `D-${r.expiry_days}`}
            </span>
          )}
        </span>
      </div>
      {done && <span className="stamp">완료</span>}
    </div>
  )
}

export function DeckCard({ r, selected, score, onSelect }: { r: ResourceCardData; selected: boolean; score?: Candidate; onSelect: () => void }) {
  const drag = useDraggable({ id: `res-${r.id}`, data: { kind: 'resource', id: r.id } })
  const drop = useDroppable({ id: `resdrop-${r.id}`, data: { kind: 'resdrop', id: r.id } })
  const disabled = r.qty_free <= 0 || r.expired
  return (
    <div ref={el => { drag.setNodeRef(el); drop.setNodeRef(el) }} {...drag.attributes} {...drag.listeners}
      aria-label={`${resourceCode(r.id)} ${r.description} 자원 카드, 남은 수량 ${r.qty_free}. 스페이스로 집고 방향키로 사람 카드로 이동`}
      className={`deck-card touch-none select-none ${drag.isDragging ? 'dragging-src' : ''} ${disabled ? 'opacity-70' : 'cursor-grab'}`}
      style={{ outline: drop.isOver ? '3px solid var(--sage)' : undefined, borderRadius: 14 }}
      onClick={onSelect}>
      <DeckCardView r={r} selected={selected} score={score} />
    </div>
  )
}
