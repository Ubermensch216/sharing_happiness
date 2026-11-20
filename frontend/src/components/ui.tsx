import { useEffect, useRef, type ReactNode } from 'react'
import { TYPE_META, PROTECTION_STYLE, RESOURCE_COLORS, colorVar } from '../design/tokens'
import { Icon, TypeIcon, X, Check, type LucideIcon } from './icons'
import type { TypeCode } from '../types'

export function TypeChip({ type, label }: { type: TypeCode; label?: string }) {
  const m = TYPE_META[type] ?? { name: String(type ?? ''), short: String(type ?? '?') }   // 알 수 없는 유형에도 화면이 깨지지 않게
  return (
    <span className="chip">
      <TypeIcon type={type} size={14} />{label ?? m.short}
    </span>
  )
}

/** 자원 카드 색 선택: 기본 + 8색 견본. 선택된 견본에는 체크 표시(색만으로 구분하지 않음). */
export function ColorPicker({ value, onChange }: { value: string; onChange: (key: string) => void }) {
  const opts = [{ key: '', label: '기본' }, ...RESOURCE_COLORS]
  return (
    <div role="radiogroup" aria-label="카드 색상" className="flex flex-wrap items-center gap-2">
      {opts.map(o => {
        const on = value === o.key
        return (
          <button key={o.key || 'default'} type="button" role="radio" aria-checked={on} aria-label={o.label} title={o.label} onClick={() => onChange(o.key)}
            className="grid h-8 w-8 place-items-center rounded-full transition-transform hover:scale-110"
            style={{ background: colorVar(o.key), color: '#fff', boxShadow: on ? `0 0 0 2px var(--surface), 0 0 0 4px ${colorVar(o.key)}` : 'inset 0 0 0 1px rgb(0 0 0 / .08)' }}>
            {on && <Icon as={Check} size={16} />}
          </button>
        )
      })}
      <span className="text-xs" style={{ color: 'var(--muted)' }}>{opts.find(o => o.key === value)?.label ?? '기본'}</span>
    </div>
  )
}

export function ProtChip({ value }: { value: string }) {
  return <span className={`chip border-transparent ${PROTECTION_STYLE[value] ?? 'bg-[var(--prot-3)] text-[var(--prot-3-fg)]'}`}>{value}</span>
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean | 'xl' }) {
  const ref = useRef<HTMLDivElement>(null)
  // onClose 가 매 렌더마다 새 함수여도 포커스가 첫 입력칸으로 되돌아가지 않도록 ref 로 들고 있는다
  const closeRef = useRef(onClose); closeRef.current = onClose
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    ref.current?.querySelector<HTMLElement>('textarea,input,select,button')?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeRef.current() }
    window.addEventListener('keydown', onKey)
    return () => { window.removeEventListener('keydown', onKey); prev?.focus() }
  }, [])
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} className={`card w-full ${wide === 'xl' ? 'max-w-5xl' : wide ? 'max-w-3xl' : 'max-w-lg'} max-h-[90vh] overflow-auto p-5`}>
        <div className="mb-3 flex items-start justify-between gap-3">
          <h2 className="text-lg font-bold">{title}</h2>
          <button className="btn btn-sm" onClick={onClose} aria-label="닫기"><Icon as={X} size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-semibold">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs" style={{ color: 'var(--muted)' }}>{hint}</span>}
    </label>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="grid place-items-center rounded-xl border border-dashed p-8 text-center" style={{ borderColor: 'var(--line)', color: 'var(--muted)' }}>{children}</div>
}

export function SectionTitle({ icon, title, count, sub }: { icon: LucideIcon; title: string; count: number; sub?: string }) {
  return (
    <h2 className="flex min-h-7 flex-wrap items-center gap-1.5 text-base font-bold">
      <Icon as={icon} size={17} style={{ color: 'var(--sage)' }} />
      <span>{title}</span>
      <span className="chip">{count}</span>
      {sub && <span className="text-xs font-normal" style={{ color: 'var(--muted)' }}>{sub}</span>}
    </h2>
  )
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size))
  return (
    <div className="mt-3 flex items-center justify-between text-sm" style={{ color: 'var(--muted)' }}>
      <span>총 {total.toLocaleString()}건</span>
      <div className="flex items-center gap-2">
        <button className="btn btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>이전</button>
        <span>{page} / {last}</span>
        <button className="btn btn-sm" disabled={page >= last} onClick={() => onPage(page + 1)}>다음</button>
      </div>
    </div>
  )
}
