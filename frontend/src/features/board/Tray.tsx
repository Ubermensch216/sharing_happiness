import { useState } from 'react'
import { useDroppable } from '@dnd-kit/core'
import { won } from '../../api'
import { VIOLATION_LABEL } from '../../design/tokens'
import { useUi } from '../../store'
import type { AllocationData } from '../../types'
import { Explain } from './Explain'
import { SectionTitle } from '../../components/ui'
import { Icon, TypeIcon, ChipView, Sparkles, TriangleAlert, ArrowLeft, Check, Minus, Plus, Undo2, Redo2, Trash2, ClipboardCheck } from '../../components/icons'

function Row({ a, accepted, onAccept, onDelete, onQty }: {
  a: AllocationData; accepted: boolean; onAccept: () => void; onDelete: () => void; onQty: (q: number) => void
}) {
  const [open, setOpen] = useState(false)
  const ai = a.source === 'ai'
  return (
    <li className={`appear rounded-xl p-2.5 text-sm ${ai && !accepted ? 'proposal' : ''}`}
      style={{ border: `${ai && !accepted ? '2px dashed' : '1px solid'} var(--t-${a.type})`, background: `var(--t-${a.type}-bg)` }}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-1.5 font-bold">
            {ai && <Icon as={Sparkles} size={14} style={{ color: 'var(--sage)' }} />}{a.person_name}
            <Icon as={ArrowLeft} size={14} className="opacity-60" /><TypeIcon type={a.type} size={14} />{a.description}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
            <span>{a.district}</span>
            {a.score !== null && <span className="chip">{Math.round(a.score)}점</span>}
            {a.source === 'ai_modified' && <span className="chip">AI→수정</span>}
            <span>{won(a.amount)}</span>
          </div>
          {a.violations.length > 0 && (
            <p className="mt-1 text-xs font-semibold" style={{ color: 'var(--warn)' }}><Icon as={TriangleAlert} size={13} /> 규칙 예외({a.violations.map(v => VIOLATION_LABEL[v] ?? v).join(', ')}): {a.rule_override_note}</p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button className="btn btn-sm" aria-label="수량 줄이기" disabled={a.qty <= 1} onClick={() => onQty(a.qty - 1)}><Icon as={Minus} size={14} /></button>
          <span className="w-5 text-center font-bold" aria-label={`수량 ${a.qty}`}>{a.qty}</span>
          <button className="btn btn-sm" aria-label="수량 늘리기" onClick={() => onQty(a.qty + 1)}><Icon as={Plus} size={14} /></button>
        </div>
      </div>
      <div className="mt-1.5 flex items-center justify-between gap-1">
        <button className="text-xs underline" onClick={() => setOpen(o => !o)} aria-expanded={open}>왜 추천했나요?</button>
        <div className="flex gap-1">
          {ai && !accepted && <button className="btn btn-sm" onClick={onAccept}><Icon as={Check} size={14} />수락</button>}
          <button className="btn btn-sm" onClick={onDelete} aria-label="이 배정 취소">취소</button>
        </div>
      </div>
      {open && a.request_id && a.resource_id && (
        <div className="mt-1.5 space-y-1">
          <div className="flex flex-wrap gap-1">{a.chips.map(c => <ChipView key={c.key} c={c} />)}</div>
          <Explain requestId={a.request_id} resourceId={a.resource_id} />
        </div>
      )}
    </li>
  )
}

export function Tray({ drafts, confirmed, accepted, canUndo, canRedo, lastLabel, busy, onUndo, onRedo, onAccept, onAcceptAll, onDelete, onQty, onCommit, onCancelConfirmed }: {
  drafts: AllocationData[]; confirmed: AllocationData[]; accepted: number[]
  canUndo: boolean; canRedo: boolean; lastLabel?: string; busy: boolean
  onUndo: () => void; onRedo: () => void; onAccept: (id: number) => void; onAcceptAll: () => void
  onDelete: (a: AllocationData) => void; onQty: (a: AllocationData, q: number) => void
  onCommit: () => void; onCancelConfirmed: (a: AllocationData) => void
}) {
  const trash = useDroppable({ id: 'trash' })
  const ui = useUi()
  const pendingAi = drafts.filter(d => d.source === 'ai' && !accepted.includes(d.id))
  const commitCount = drafts.length - pendingAi.length
  return (
    <aside className="flex min-w-0 flex-col gap-3" aria-label="확정 트레이">
      <SectionTitle icon={ClipboardCheck} title="확정 트레이" count={drafts.length}
        sub={confirmed.length > 0 ? `(확정 ${confirmed.length})` : undefined} />
      <section className="card p-3">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-bold">확정 대기 <span className="chip">{drafts.length}</span></h3>
          <div className="flex gap-1">
            <button className="btn btn-sm" disabled={!canUndo || busy} onClick={onUndo} title={lastLabel ? `되돌리기: ${lastLabel} (Ctrl+Z)` : '되돌리기 (Ctrl+Z)'} aria-label="되돌리기"><Icon as={Undo2} size={16} /></button>
            <button className="btn btn-sm" disabled={!canRedo || busy} onClick={onRedo} title="다시하기 (Ctrl+Shift+Z)" aria-label="다시하기"><Icon as={Redo2} size={16} /></button>
          </div>
        </div>
        {drafts.length === 0
          ? <p className="py-6 text-center text-sm" style={{ color: 'var(--muted)' }}>자원 카드를 사람 카드 위에 끌어다 놓거나<br /><Icon as={Sparkles} size={14} /> AI 자동 배치를 눌러 보세요.</p>
          : <ul className="max-h-[46vh] space-y-2 overflow-auto pr-1">
              {drafts.map(a => <Row key={a.id} a={a} accepted={accepted.includes(a.id) || a.source !== 'ai'} onAccept={() => onAccept(a.id)} onDelete={() => onDelete(a)} onQty={q => onQty(a, q)} />)}
            </ul>}
        <div ref={trash.setNodeRef} className="mt-2 rounded-xl border-2 border-dashed p-2 text-center text-xs transition-colors"
          style={{ borderColor: trash.isOver ? 'var(--danger)' : 'var(--line)', color: trash.isOver ? 'var(--danger)' : 'var(--muted)', background: trash.isOver ? 'var(--accent-soft)' : undefined }}>
          <Icon as={Trash2} size={14} /> 배정 스티커를 여기로 끌면 취소됩니다
        </div>
        <div className="mt-3 flex gap-2">
          <button className="btn flex-1" disabled={pendingAi.length === 0} onClick={onAcceptAll}>모두 수락{pendingAi.length ? ` (${pendingAi.length})` : ''}</button>
          <button className="btn btn-primary flex-1" disabled={commitCount === 0 || busy} onClick={onCommit}>확정 ({commitCount}건)</button>
        </div>
        {pendingAi.length > 0 && <p className="mt-1.5 text-xs" style={{ color: 'var(--muted)' }}>점선 테두리의 AI 제안은 수락해야 확정됩니다.</p>}
      </section>

      <section className="card p-3">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-bold">{ui.month} 확정 <span className="chip">{confirmed.length}</span></h3>
          <button className="text-xs underline" onClick={() => ui.set({ page: 'registry', registryTab: 'allocations' })}>전체 보기</button>
        </div>
        <ul className="max-h-48 space-y-1 overflow-auto text-xs">
          {confirmed.slice(0, 12).map(a => (
            <li key={a.id} className="flex items-center justify-between gap-2 rounded-lg px-2 py-1" style={{ background: 'var(--surface-2)' }}>
              <span className="flex min-w-0 items-center gap-1 truncate"><Icon as={Check} size={13} style={{ color: 'var(--sage)' }} />{a.person_name} <Icon as={ArrowLeft} size={12} className="opacity-60" /> <TypeIcon type={a.type} size={13} />{a.description} ×{a.qty}</span>
              {a.status === 'confirmed' && <button className="underline" onClick={() => onCancelConfirmed(a)}>취소</button>}
            </li>
          ))}
          {confirmed.length === 0 && <li style={{ color: 'var(--muted)' }}>아직 확정된 배부가 없습니다.</li>}
        </ul>
      </section>
    </aside>
  )
}
