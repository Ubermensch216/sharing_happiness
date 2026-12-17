import { useDraggable, useDroppable } from '@dnd-kit/core'
import { won } from '../../api'
import { glow, VIOLATION_LABEL } from '../../design/tokens'
import type { AllocationData, GeneralPersonCardData } from '../../types'
import { ProtChip, QualChips, calcAge } from '../../components/ui'
import { Icon, ChipView, Lock, Plus } from '../../components/icons'
import { Sticker } from './PersonCard'

const Locked = () => <><Icon as={Lock} size={13} /><span className="sr-only">배정 불가</span></>

export function GeneralPersonCardView({ p, lift }: { p: GeneralPersonCardData; lift?: boolean }) {
  const age = calcAge(p.birth_date)
  return (
    <div className={`card p-3 ${lift ? 'lift' : ''}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="font-bold">{p.name}{age !== null && <span className="ml-1 text-xs font-normal" style={{ color: 'var(--muted)' }}>만 {age}세</span>}</div>
        <ProtChip value={p.protection_class} />
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
        {p.gender && <><span>{p.gender}</span><span aria-hidden>·</span></>}
        <span>{p.district || '행정동 미등록'}</span>
        <span aria-hidden>·</span>
        <span>최근 1년 {p.count_12m}건</span>
      </div>
    </div>
  )
}

export function GeneralPersonCard({
  p, focused, hasSelectedResource, dragging, stickers, accepted, onFocus, onAssign, onSticker,
}: {
  p: GeneralPersonCardData
  focused: boolean
  hasSelectedResource: boolean
  dragging: boolean
  stickers: AllocationData[]
  accepted: number[]
  onFocus: () => void
  onAssign?: () => void
  onSticker: (a: AllocationData) => void
}) {
  const drop = useDroppable({ id: `gen-${p.id}`, data: { kind: 'general_person', id: p.id } })
  const drag = useDraggable({ id: `gp-${p.id}`, data: { kind: 'general_person', id: p.id } })
  const cand = p.candidate ?? undefined
  const eligible = cand?.eligible
  const g = cand && eligible ? glow(cand.score) : 0
  const dim = !!cand && !eligible
  const overClass = drop.isOver && cand ? (eligible ? 'over-ok' : 'over-bad') : ''
  const reason = cand?.violations[0]
  const age = calcAge(p.birth_date)
  const hardBlocked = Boolean(cand && !cand.eligible && !cand.overridable)

  return (
    <div ref={el => { drop.setNodeRef(el); drag.setNodeRef(el) }} {...drag.attributes} {...drag.listeners}
      aria-label={`${p.name}${p.gender ? `(${p.gender})` : ''}, ${p.protection_class}, ${p.district || '행정동 미등록'}, 일반 배분 대상${cand ? (eligible ? `, 적합도 ${Math.round(cand.score)}점` : ', 배정 불가') : ''}`}
      className={`person-card card touch-none select-none p-3 ${dim ? 'dim' : ''} ${overClass} ${drag.isDragging ? 'opacity-40' : ''}`}
      style={{ ['--g' as string]: g, outline: focused ? '3px solid var(--focus)' : undefined }}
      onClick={onFocus}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
            <span className="whitespace-nowrap font-bold">{p.name}</span>
            {p.gender && <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>{p.gender}</span>}
            {age !== null && <span className="text-xs" style={{ color: 'var(--muted)' }}>만 {age}세</span>}
            <ProtChip value={p.protection_class} />
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs" style={{ color: 'var(--muted)' }}>
            <span>{p.district || '행정동 미등록'}</span>
            {p.household_size ? <span>· {p.household_size}인 가구</span> : null}
            <span>· 1년 {p.count_12m}건{p.amount_12m > 0 ? `(${won(p.amount_12m)})` : ''}</span>
          </div>
        </div>
        {cand ? (
          <span className="chip shrink-0"
            style={{ background: eligible ? 'var(--sage-soft)' : 'var(--surface-2)', color: eligible ? 'var(--sage)' : 'var(--warn)' }}
            title={cand.violations.map(v => v.message).join(' / ')}>
            {eligible ? `${Math.round(cand.score)}점` : <Locked />}
          </span>
        ) : (
          <span className="chip shrink-0 !text-xs" title="보호구분 취약도·공평성 가중치 기반 우선순위 점수">
            기본 {Math.round(p.base_score)}점
          </span>
        )}
      </div>

      {(p.qualifications.length > 0 || p.disability_type || p.medical_aid || p.open_request_count > 0) && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1">
          <QualChips items={p.qualifications} cls={p.qualification_class} />
          {p.disability_type && (
            <span className="chip !py-0 !text-[11px]">{p.disability_type}{p.disability_grade ? `(${p.disability_grade})` : ''}</span>
          )}
          {p.medical_aid && <span className="chip !py-0 !text-[11px]">의료 {p.medical_aid}</span>}
          {p.open_request_count > 0 && (
            <span className="chip !py-0 !text-[11px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>
              요청 {p.open_request_count}건
            </span>
          )}
        </div>
      )}

      {dim && reason ? (
        <p className="mt-1.5 line-clamp-2 min-h-[2.1em] text-xs font-semibold" style={{ color: 'var(--warn)' }}
          title={cand?.violations.map(v => v.message).join(' / ')}>
          <Icon as={Lock} size={13} /> {VIOLATION_LABEL[reason.code] ?? ''} · {reason.message}{cand?.overridable ? ' (예외 가능)' : ''}
        </p>
      ) : (
        <p className="mt-1.5 line-clamp-2 min-h-[2.1em] text-xs" style={{ color: 'var(--muted)' }}>
          {p.household_note || (p.last_date ? `최근 수혜일 ${p.last_date}` : '최근 1년 내 수혜 이력 없음')}
        </p>
      )}

      {cand && (drop.isOver || focused) && cand.chips.length > 0 && (
        <div className="absolute inset-x-2 top-full z-20 -mt-1 flex flex-wrap gap-1 rounded-b-xl p-1.5 shadow-lg"
          style={{ background: 'var(--surface)', border: '1px solid var(--sage)' }} aria-label="추천 이유">
          {cand.chips.map(c => <ChipView key={c.key} c={c} style={{ background: 'var(--sage-soft)', color: 'var(--sage)' }} />)}
        </div>
      )}

      {(stickers.length > 0 || (hasSelectedResource && onAssign)) && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-1.5">
          <div className="flex flex-wrap gap-1.5">
            {stickers.map(a => <Sticker key={a.id} a={a} accepted={accepted.includes(a.id)} onOpen={() => onSticker(a)} />)}
          </div>
          {hasSelectedResource && onAssign && !hardBlocked && (
            <button type="button" className="btn btn-sm ml-auto !min-h-7 !px-2 text-xs"
              style={eligible ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'var(--sage)' } : undefined}
              onClick={e => { e.stopPropagation(); onAssign() }}>
              <Icon as={Plus} size={12} />{eligible ? '배정' : '예외 배정'}
            </button>
          )}
        </div>
      )}
      {dragging && !cand && <span className="sr-only">드롭 대상</span>}
    </div>
  )
}
