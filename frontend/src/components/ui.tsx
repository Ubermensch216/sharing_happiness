import { useEffect, useRef, useState, type ReactNode } from 'react'
import { PROTECTION_STYLE, RESOURCE_COLORS, colorVar } from '../design/tokens'
import { useTypeMeta } from '../lib/useCodes'
import { Icon, TypeIcon, X, Check, type LucideIcon } from './icons'
import type { TypeCode } from '../types'

export function TypeChip({ type, label }: { type: TypeCode; label?: string }) {
  const { getType } = useTypeMeta()
  const m = getType(type)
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

export function calcAge(iso?: string | null): number | null {
  if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null
  const [y, m, d] = iso.split('-').map(Number)
  const now = new Date()
  let age = now.getFullYear() - y
  if (now.getMonth() + 1 < m || (now.getMonth() + 1 === m && now.getDate() < d)) age -= 1
  return age >= 0 ? age : null
}

function daysInMonth(y: number, m: number) {
  return new Date(y, m, 0).getDate()
}

function parseBirthDigits(raw: string, allowSixDigit: boolean): { iso?: string; err?: string; sixHint?: string } {
  const s = raw.trim()
  if (!s) return { iso: '' }
  const clean = s.replace(/[.\-/년월일\s]/g, '')
  if (!/^\d+$/.test(clean)) return { err: '숫자로 입력하세요 (예: 19520315 또는 520315)' }

  let y = 0, m = 0, d = 0
  if (clean.length === 8) {
    y = Number(clean.slice(0, 4)); m = Number(clean.slice(4, 6)); d = Number(clean.slice(6, 8))
  } else if (clean.length === 6) {
    const yy = Number(clean.slice(0, 2))
    const fullY = yy <= new Date().getFullYear() % 100 ? 2000 + yy : 1900 + yy
    const mm = Number(clean.slice(2, 4)), dd = Number(clean.slice(4, 6))
    const candidate = `${fullY}-${String(mm).padStart(2, '0')}-${String(dd).padStart(2, '0')}`
    if (!allowSixDigit) return { sixHint: candidate }
    y = fullY; m = mm; d = dd
  } else {
    return allowSixDigit ? { err: '8자리(19520315) 또는 6자리(520315)로 입력하세요' } : {}
  }

  const maxY = new Date().getFullYear()
  if (y < 1900 || y > maxY) return { err: `연도는 1900~${maxY}년 사이여야 합니다` }
  if (m < 1 || m > 12) return { err: '월은 01~12 사이여야 합니다' }
  if (d < 1 || d > daysInMonth(y, m)) return { err: `${y}년 ${m}월은 ${daysInMonth(y, m)}일까지 있습니다` }
  const iso = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
  const todayIso = new Date().toISOString().slice(0, 10)
  if (iso > todayIso) return { err: '오늘 이후 날짜는 입력할 수 없습니다' }
  return { iso }
}

/** 생년월일 입력: 8자리/6자리 빠른 숫자 입력 + 년·월·일 드롭다운 + 만 나이 실시간 표시 */
export function BirthDateInput({ value, onChange, disabled }: { value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const [text, setText] = useState(value)
  const [err, setErr] = useState('')
  const [selY, setSelY] = useState(() => value ? value.slice(0, 4) : '')
  const [selM, setSelM] = useState(() => value ? String(Number(value.slice(5, 7))) : '')
  const [selD, setSelD] = useState(() => value ? String(Number(value.slice(8, 10))) : '')

  useEffect(() => {
    setText(value)
    setErr('')
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
      setSelY(value.slice(0, 4))
      setSelM(String(Number(value.slice(5, 7))))
      setSelD(String(Number(value.slice(8, 10))))
    } else if (!value) {
      setSelY(''); setSelM(''); setSelD('')
    }
  }, [value])

  const nowYear = new Date().getFullYear()
  const years = Array.from({ length: nowYear - 1909 }, (_, i) => nowYear - i)
  const maxDay = selY && selM ? daysInMonth(Number(selY), Number(selM)) : 31
  const age = calcAge(value)
  const sixPreview = !err ? parseBirthDigits(text, false).sixHint : undefined

  const commitText = (raw: string, allowSix: boolean) => {
    const res = parseBirthDigits(raw, allowSix)
    setErr(res.err ?? '')
    if (res.iso !== undefined) {
      setText(res.iso)
      onChange(res.iso)
    }
  }

  const pickPart = (y: string, m: string, d: string) => {
    setErr('')
    const clampedD = y && m && d ? String(Math.min(Number(d), daysInMonth(Number(y), Number(m)))) : d
    setSelY(y); setSelM(m); setSelD(clampedD)
    if (y && m && clampedD) {
      const iso = `${y}-${m.padStart(2, '0')}-${clampedD.padStart(2, '0')}`
      const todayIso = new Date().toISOString().slice(0, 10)
      if (iso > todayIso) { setErr('오늘 이후 날짜는 입력할 수 없습니다'); return }
      setText(iso); onChange(iso)
    } else if (!y && !m && !d) {
      setText(''); onChange('')
    }
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2">
        <input className="input !min-h-10 flex-1 font-mono" inputMode="numeric" disabled={disabled}
          placeholder="예: 19520315 또는 520315" aria-label="생년월일 빠른 입력"
          value={text}
          onChange={e => {
            const v = e.target.value
            setText(v)
            const digits = v.replace(/[.\-/년월일\s]/g, '')
            if (!v.trim()) { setErr(''); onChange('') }
            else if (digits.length === 8) commitText(v, false)
            else setErr('')
          }}
          onBlur={() => { if (text.trim() !== value) commitText(text, true) }}
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); commitText(text, true) } }} />
        {age !== null && <span className="chip shrink-0" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>만 {age}세</span>}
        {value && !disabled && (
          <button type="button" className="btn btn-sm !px-2" aria-label="생년월일 지우기" title="지우기"
            onClick={() => { setText(''); setErr(''); setSelY(''); setSelM(''); setSelD(''); onChange('') }}><Icon as={X} size={14} /></button>
        )}
      </div>
      {sixPreview && !disabled && (
        <button type="button" className="chip cursor-pointer" style={{ background: 'var(--sage-soft)', color: 'var(--sage)' }}
          onClick={() => commitText(text, true)}>
          {sixPreview} 로 적용하기
        </button>
      )}
      <div className="grid grid-cols-3 gap-1.5">
        <select className="input !min-h-9 text-sm" aria-label="출생년도" disabled={disabled} value={selY} onChange={e => pickPart(e.target.value, selM, selD)}>
          <option value="">년</option>
          {years.map(y => <option key={y} value={String(y)}>{y}년</option>)}
        </select>
        <select className="input !min-h-9 text-sm" aria-label="출생월" disabled={disabled} value={selM} onChange={e => pickPart(selY, e.target.value, selD)}>
          <option value="">월</option>
          {Array.from({ length: 12 }, (_, i) => i + 1).map(m => <option key={m} value={String(m)}>{m}월</option>)}
        </select>
        <select className="input !min-h-9 text-sm" aria-label="출생일" disabled={disabled} value={selD} onChange={e => pickPart(selY, selM, e.target.value)}>
          <option value="">일</option>
          {Array.from({ length: maxDay }, (_, i) => i + 1).map(d => <option key={d} value={String(d)}>{d}일</option>)}
        </select>
      </div>
      {err && <p className="text-xs font-semibold" style={{ color: 'var(--warn)' }}>{err}</p>}
    </div>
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
