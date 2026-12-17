import { useDraggable, useDroppable } from '@dnd-kit/core'
import { glow, VIOLATION_LABEL } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import type { AllocationData, Candidate, PersonCardData } from '../../types'
import { ProtChip, QualChips, TypeChip } from '../../components/ui'
import { Icon, TypeIcon, ChipView, Sparkles, TriangleAlert, Check, Clock, Lock } from '../../components/icons'

/** 배정 불가 표시(자물쇠). 스크린리더에는 글자로 알린다. */
const Locked = () => <><Icon as={Lock} size={13} /><span className="sr-only">배정 불가</span></>

export function Sticker({ a, accepted, onOpen }: { a: AllocationData; accepted: boolean; onOpen: () => void }) {
  const drag = useDraggable({ id: `draft-${a.id}`, data: { kind: 'draft', id: a.id, request_id: a.request_id } })
  const ai = a.source === 'ai'
  return (
    <button ref={drag.setNodeRef} {...drag.attributes} {...drag.listeners} onClick={e => { e.stopPropagation(); onOpen() }}
      className={`sticker chip touch-none ${ai ? 'proposal' : ''} ${drag.isDragging ? 'opacity-40' : ''}`}
      style={{ animationDelay: `${(a.id % 10) * 45}ms`, borderColor: 'var(--t-fg)', background: ai && !accepted ? 'transparent' : 'var(--t-bg)', color: 'var(--t-fg)', minHeight: 32 }}
      aria-label={`${a.description} ${a.qty}개 ${ai ? 'AI 제안' : '배정'}${a.violations.length ? ', 규칙 예외' : ''}. 클릭하여 수정`}>
      {ai && <Icon as={Sparkles} size={13} />}<TypeIcon type={a.type} size={13} />{a.description} ×{a.qty}
      {a.violations.length > 0 && <span title="규칙 예외"><Icon as={TriangleAlert} size={13} /></span>}
      {ai && accepted && <Icon as={Check} size={13} />}
    </button>
  )
}

export function PersonCardView({ p, lift, cand }: { p: PersonCardData; lift?: boolean; cand?: Candidate }) {
  return (
    <div className={`card p-3 ${lift ? 'lift' : ''}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="font-bold">{p.name}</div>
        <ProtChip value={p.protection_class} />
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
        {p.gender && <><span>{p.gender}</span><span aria-hidden>·</span></>}
        <span>{p.district}</span><span aria-hidden>·</span><span><Icon as={Clock} size={12} /> {p.wait_days}일 대기</span>
        {cand && <span className="chip" style={{ color: cand.eligible ? 'var(--sage)' : 'var(--warn)' }}>{cand.eligible ? `${Math.round(cand.score)}점` : <Locked />}</span>}
      </div>
    </div>
  )
}

export function PersonCard({ p, cand, dragging, onFocus, stickers, accepted, onSticker, focused }: {
  p: PersonCardData; cand?: Candidate; dragging: boolean; onFocus: () => void; focused: boolean
  stickers: AllocationData[]; accepted: number[]; onSticker: (a: AllocationData) => void
}) {
  const { getType } = useTypeMeta()
  const drop = useDroppable({ id: `req-${p.id}`, data: { kind: 'request', id: p.id } })
  const drag = useDraggable({ id: `p-${p.id}`, data: { kind: 'person', id: p.id } })
  const eligible = cand?.eligible
  const g = cand && eligible ? glow(cand.score) : 0
  const dim = !!cand && !eligible
  const overClass = drop.isOver && cand ? (eligible ? 'over-ok' : 'over-bad') : ''
  const reason = cand?.violations[0]
  return (
    <div ref={el => { drop.setNodeRef(el); drag.setNodeRef(el) }} {...drag.attributes} {...drag.listeners}
      aria-label={`${p.name}${p.gender ? `(${p.gender})` : ''}, ${p.protection_class}, ${p.district}, ${getType(p.type).short} 요청, ${p.wait_days}일 대기${cand ? (eligible ? `, 적합도 ${Math.round(cand.score)}점` : ', 배정 불가') : ''}`}
      className={`person-card card touch-none select-none p-3 ${dim ? 'dim' : ''} ${overClass} ${drag.isDragging ? 'opacity-40' : ''}`}
      style={{ ['--g' as string]: g, outline: focused ? '3px solid var(--focus)' : undefined }}
      onClick={onFocus}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-1.5"><span className="whitespace-nowrap font-bold">{p.name}</span>{p.gender && <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>{p.gender}</span>}<ProtChip value={p.protection_class} /></div>
          <div className="mt-0.5 text-xs" style={{ color: 'var(--muted)' }}>{p.district} · <Icon as={Clock} size={12} /> {p.wait_days}일 대기</div>
        </div>
        {cand && (
          <span className="chip shrink-0" style={{ background: eligible ? 'var(--sage-soft)' : 'var(--surface-2)', color: eligible ? 'var(--sage)' : 'var(--warn)' }}
            title={cand.violations.map(v => v.message).join(' / ')}>{eligible ? `${Math.round(cand.score)}점` : <Locked />}</span>
        )}
      </div>
      {!!p.qualifications?.length && <div className="mt-1.5"><QualChips items={p.qualifications} cls={p.qualification_class} /></div>}
      <div className="mt-2 flex flex-wrap items-center gap-1">
        <TypeChip type={p.type} />
        {p.ai_needs.filter(n => n.type !== p.type).map((n, i) => <TypeChip key={i} type={n.type} />)}
        {p.ai_tags.map(t => <span key={t} className="chip">{t}</span>)}
        {p.review_reason && <span className="chip" style={{ color: 'var(--warn)' }} title={p.review_reason}>검토</span>}
      </div>
      {/* 높이를 바꾸지 않도록 요약 자리에 사유를 대신 표시한다(드래그 중 레이아웃 이동 방지) */}
      {dim && reason
        ? <p className="mt-1.5 line-clamp-2 min-h-[2.1em] text-xs font-semibold" style={{ color: 'var(--warn)' }} title={cand?.violations.map(v => v.message).join(' / ')}><Icon as={Lock} size={13} /> {VIOLATION_LABEL[reason.code] ?? ''} · {reason.message}{cand?.overridable ? ' (예외 가능)' : ''}</p>
        : <p className="mt-1.5 line-clamp-2 min-h-[2.1em] text-xs" style={{ color: 'var(--muted)' }}>{p.ai_summary || p.detail}</p>}
      {cand && (drop.isOver || focused) && cand.chips.length > 0 && (
        <div className="absolute inset-x-2 top-full z-20 -mt-1 flex flex-wrap gap-1 rounded-b-xl p-1.5 shadow-lg" style={{ background: 'var(--surface)', border: '1px solid var(--sage)' }} aria-label="추천 이유">
          {cand.chips.map(c => <ChipView key={c.key} c={c} style={{ background: 'var(--sage-soft)', color: 'var(--sage)' }} />)}
        </div>
      )}
      {stickers.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {stickers.map(a => <Sticker key={a.id} a={a} accepted={accepted.includes(a.id)} onOpen={() => onSticker(a)} />)}
        </div>
      )}
      {dragging && !cand && <span className="sr-only">드롭 대상</span>}
    </div>
  )
}
