import { useDroppable } from '@dnd-kit/core'
import { resourceCode } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { ResourceCardData, TypeCode } from '../../types'
import { Icon, TypeIcon, Lock } from '../../components/icons'

function Lane({ type, shortLabel, count, active, onClick }: {
  type: TypeCode | ''; shortLabel?: string; count: number; active: boolean; onClick: () => void
}) {
  const drop = useDroppable({ id: type ? `lane-${type}` : 'lane-all', disabled: !type })
  const label = type ? <><TypeIcon type={type} size={14} />{shortLabel ?? type}</> : '전체'
  return (
    <button ref={drop.setNodeRef} onClick={onClick} aria-pressed={active} className="chip min-h-9 px-3 text-sm"
      title={type ? '자원을 여기에 놓으면 이 유형에서 가장 적합한 사람에게 자동 배정됩니다' : undefined}
      style={{
        ...(active ? { background: type ? 'var(--sage-soft)' : 'var(--text)', color: type ? 'var(--sage)' : 'var(--bg)', borderColor: type ? 'var(--sage)' : 'var(--text)' } : {}),
        ...(drop.isOver ? { outline: '3px solid var(--sage)', transform: 'scale(1.06)' } : {}),
      }}>
      {label} <span className="opacity-70">{count}</span>
    </button>
  )
}

export function BoardFilters({ laneCount, selectedResource }: {
  laneCount: (t: TypeCode | '') => number
  selectedResource?: ResourceCardData
}) {
  const ui = useUi()
  const { types, protectionClasses } = useTypeMeta()
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <input className="input !min-h-9 min-w-48 flex-1" placeholder="이름·동·내용 검색" aria-label="검색"
          value={ui.filterText} onChange={e => ui.set({ filterText: e.target.value })} />
        <span aria-hidden="true" className="hidden h-6 w-px sm:block" style={{ background: 'var(--line)' }} />
        <div className="flex shrink-0 flex-nowrap items-center gap-2" role="group" aria-label="정렬">
          <span className="shrink-0 text-xs font-bold" style={{ color: 'var(--muted)' }}>정렬</span>
          <select className="input !min-h-9 !w-auto" aria-label="보호구분" value={ui.filterProtection}
            onChange={e => ui.set({ filterProtection: e.target.value })}
            style={ui.filterProtection ? undefined : { color: 'var(--muted)' }}>
            <option value="" style={{ background: 'var(--surface-2)', color: 'var(--muted)', fontWeight: 700 }}>보호구분</option>
            {protectionClasses.map(c => <option key={c} style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>{c}</option>)}
          </select>
          <select className="input !min-h-9 !w-auto" aria-label="정렬 기준" value={ui.sortBy}
            onChange={e => ui.set({ sortBy: e.target.value as any })}
            style={ui.sortBy === 'auto' ? { color: 'var(--muted)' } : undefined}>
            <option value="auto" style={{ background: 'var(--surface-2)', color: 'var(--muted)', fontWeight: 700 }}>자동(적합도 우선)</option>
            <option value="wait" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>대기 긴 순</option>
            <option value="fit" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>적합도 순</option>
            <option value="name" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>이름 순</option>
          </select>
        </div>
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="유형 레인">
        <Lane type="" count={laneCount('')} active={!ui.filterType} onClick={() => ui.set({ filterType: '' })} />
        {types.map(t => (
          <Lane key={t.code} type={t.code} shortLabel={t.short} count={laneCount(t.code)}
            active={ui.filterType === t.code} onClick={() => ui.set({ filterType: ui.filterType === t.code ? '' : t.code })} />
        ))}
      </div>

      {(ui.filterTag || ui.filterText || ui.filterProtection || ui.filterType) && (
        <p className="mb-2 text-xs" style={{ color: 'var(--muted)' }}>
          필터 적용 중 {ui.filterTag && <b>#{ui.filterTag} </b>}
          <button className="underline" onClick={() => ui.set({ filterType: '', filterProtection: '', filterTag: '', filterText: '' })}>모두 해제</button>
        </p>
      )}
      {selectedResource && (
        <p className="mb-2 rounded-lg p-2 text-xs" style={{ background: 'var(--surface-2)' }}>
          <TypeIcon type={selectedResource.type} size={14} /> <b>{resourceCode(selectedResource.id)} · {selectedResource.description}</b> 기준 적합도가 표시됩니다.
          사람 카드가 <b>초록으로 진하게</b> 빛날수록 적합하며, <Icon as={Lock} size={13} />는 현재 배정할 수 없는 사람입니다.{' '}
          {(ui.sortBy === 'wait' || ui.sortBy === 'name') && (
            <button className="underline" onClick={() => ui.set({ sortBy: 'auto' })}>적합도 순으로 정렬</button>
          )}
        </p>
      )}
    </>
  )
}
