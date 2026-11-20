import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  DndContext, DragOverlay, KeyboardSensor, MeasuringStrategy, PointerSensor, TouchSensor, closestCenter, pointerWithin, useDroppable, useSensor, useSensors,
  type CollisionDetection, type DragEndEvent, type DragStartEvent,
} from '@dnd-kit/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../../api'
import { history } from '../../history'
import { resourceCode } from '../../design/tokens'
import { useUi } from '../../store'
import type { AllocationData, Board, Candidate, PersonCardData, ResourceCardData, TypeCode } from '../../types'
import { Empty, SectionTitle } from '../../components/ui'
import { Icon, TypeIcon, User, Lock, PartyPopper, Package, Users } from '../../components/icons'
import { useTypeMeta } from '../../lib/useCodes'
import { AutopilotPanel } from './AutopilotPanel'
import { DeckCard, DeckCardView } from './DeckCard'
import { OverrideDialog } from './OverrideDialog'
import { StickerDialog } from './StickerDialog'
import { PersonCard, PersonCardView } from './PersonCard'
import { Tray } from './Tray'

/** 포인터 드래그는 포인터가 실제로 들어간 대상만, 키보드 드래그는 가장 가까운 대상. 우선순위: 사람 > 자원 > 레인 > 휴지통 */
const PRIORITY = ['req-', 'resdrop-', 'lane-', 'trash', 'deck']
const collision: CollisionDetection = (args) => {
  if (args.pointerCoordinates) {
    const hits = pointerWithin(args)
    return hits.sort((a, b) => PRIORITY.findIndex(p => String(a.id).startsWith(p)) - PRIORITY.findIndex(p => String(b.id).startsWith(p)))
  }
  return closestCenter(args)
}

function Lane({ type, shortLabel, count, active, onClick }: { type: TypeCode | ''; shortLabel?: string; count: number; active: boolean; onClick: () => void }) {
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

type Pending = { title: string; violations: { code: string; message: string }[]; run: (note: string) => Promise<void> } | null

export default function BoardPage() {
  const ui = useUi()
  const qc = useQueryClient()
  const { codes, types, getType } = useTypeMeta()
  const boardQ = useQuery({ queryKey: ['board', ui.month], queryFn: () => api.get<Board>(`/api/board?month=${ui.month}`) })
  const board = boardQ.data
  const [cands, setCands] = useState<{ dir: 'resource' | 'request'; key: number; items: Candidate[] } | null>(null)
  const [active, setActive] = useState<{ kind: string; id: number } | null>(null)
  const [pending, setPending] = useState<Pending>(null)
  const [editing, setEditing] = useState<AllocationData | null>(null)
  const [busy, setBusy] = useState(false)
  const [, force] = useState(0)
  const dragQty = useRef(1)
  const frozenOrder = useRef<number[] | null>(null)       // 드래그 중에는 카드 순서를 고정(대상 위치가 밀리지 않게)
  const renderedIds = useRef<number[]>([])
  const [qtyShown, setQtyShown] = useState(1)
  const pinnedRef = useRef<HTMLDivElement>(null)
  const [deckOverlap, setDeckOverlap] = useState(false)
  const syncDeckOverlap = useCallback(() => {
    const el = pinnedRef.current
    const next = el?.nextElementSibling
    if (!el || !next) return
    setDeckOverlap(next.getBoundingClientRect().top < el.getBoundingClientRect().bottom + 8)
  }, [])

  useEffect(() => { const l = () => force(n => n + 1); history.listeners.add(l); return () => { history.listeners.delete(l) } }, [])

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ['board'] })
    await qc.invalidateQueries({ queryKey: ['dashboard'] })
  }, [qc])

  // ---------- 후보(적합도) ----------
  const loadCands = useCallback(async (dir: 'resource' | 'request', id: number) => {
    const body = dir === 'resource' ? { resource_id: id, month: ui.month, strategy: ui.strategy } : { request_id: id, month: ui.month, strategy: ui.strategy }
    const out = await api.post<{ items: Candidate[] }>('/api/match/candidates', body)
    setCands({ dir, key: id, items: out.items })
  }, [ui.month, ui.strategy])

  const reloadCands = useCallback(async () => {
    if (ui.selectedResource) await loadCands('resource', ui.selectedResource)
    else if (ui.focusRequest) await loadCands('request', ui.focusRequest)
  }, [ui.selectedResource, ui.focusRequest, loadCands])

  useEffect(() => { reloadCands().catch(() => setCands(null)) /* eslint-disable-next-line */ }, [ui.selectedResource, ui.focusRequest, ui.month])
  useEffect(() => {
    if (!ui.selectedResource && !ui.focusRequest) setCands(null)
  }, [ui.selectedResource, ui.focusRequest])

  const candByRequest = useMemo(() => cands?.dir === 'resource' ? new Map(cands.items.map(c => [c.request_id, c])) : new Map<number, Candidate>(), [cands])
  const candByResource = useMemo(() => cands?.dir === 'request' ? new Map(cands.items.map(c => [c.resource_id, c])) : new Map<number, Candidate>(), [cands])

  // ---------- 서버 동작 + 되돌리기 ----------
  const draftBody = (requestId: number, resourceId: number, qty: number, note = '') =>
    ({ request_id: requestId, resource_id: resourceId, qty, rule_override_note: note, month: ui.month })

  /** 규칙 위반(409)이면 사유 입력 다이얼로그를 띄워 재시도, 그 외 오류는 토스트 */
  const withOverride = async (title: string, op: (note: string) => Promise<void>) => {
    try { await op('') } catch (e) {
      if (e instanceof ApiError && e.isOverride) {
        setPending({ title, violations: e.violations, run: async (note) => { try { await op(note); setPending(null) } catch (e2: any) { ui.toast('error', e2.message); setPending(null) } } })
      } else ui.toast('error', (e as Error).message)
    }
  }

  const createDraft = async (requestId: number, resourceId: number, qty: number) => {
    const person = board?.requests.find(r => r.id === requestId)
    const res = board?.resources.find(r => r.id === resourceId)
    await withOverride(`${person?.name ?? ''} ← ${res?.description ?? ''} 배정`, async (note) => {
      const a = await api.post<AllocationData>('/api/allocations/drafts', draftBody(requestId, resourceId, qty, note))
      const ref = { id: a.id }
      history.push({
        label: `${a.person_name} ← ${a.description}`,
        undo: async () => { await api.del(`/api/allocations/drafts/${ref.id}`); await refresh() },
        redo: async () => { const b = await api.post<AllocationData>('/api/allocations/drafts', draftBody(requestId, resourceId, qty, note)); ref.id = b.id; await refresh() },
      })
      await refresh(); await reloadCands()
      ui.toast('ok', `${a.person_name}에게 ${a.description} ×${a.qty} 배정 (${Math.round(a.score ?? 0)}점)`)
    })
  }

  const deleteDraft = async (a: AllocationData) => {
    if (!a.request_id || !a.resource_id) return
    const { request_id, resource_id, qty, rule_override_note } = a
    try {
      await api.del(`/api/allocations/drafts/${a.id}`)
      const ref = { id: a.id }
      history.push({
        label: `취소: ${a.person_name} ← ${a.description}`,
        undo: async () => { const b = await api.post<AllocationData>('/api/allocations/drafts', draftBody(request_id, resource_id, qty, rule_override_note)); ref.id = b.id; await refresh() },
        redo: async () => { await api.del(`/api/allocations/drafts/${ref.id}`); await refresh() },
      })
      ui.unaccept([a.id])
      await refresh(); await reloadCands()
      ui.toast('info', `${a.person_name} ← ${a.description} 취소 (Ctrl+Z로 되돌리기)`)
    } catch (e: any) { ui.toast('error', e.message) }
  }

  const moveDraft = async (a: AllocationData, toRequestId: number) => {
    if (a.request_id === toRequestId || !a.request_id) return
    const fromRequestId = a.request_id
    const target = board?.requests.find(r => r.id === toRequestId)
    await withOverride(`${a.description}을(를) ${target?.name ?? ''}에게 이동`, async (note) => {
      const b = await api.post<AllocationData>(`/api/allocations/drafts/${a.id}/move`, { request_id: toRequestId, rule_override_note: note })
      const ref = { id: b.id }
      history.push({
        label: `이동: ${a.description} → ${b.person_name}`,
        undo: async () => { const c = await api.post<AllocationData>(`/api/allocations/drafts/${ref.id}/move`, { request_id: fromRequestId, rule_override_note: a.rule_override_note }); ref.id = c.id; await refresh() },
        redo: async () => { const c = await api.post<AllocationData>(`/api/allocations/drafts/${ref.id}/move`, { request_id: toRequestId, rule_override_note: note }); ref.id = c.id; await refresh() },
      })
      ui.unaccept([a.id])
      await refresh(); await reloadCands()
      ui.toast('ok', `${a.description}을(를) ${b.person_name}에게 옮겼습니다`)
    })
  }

  const setQty = async (a: AllocationData, q: number) => {
    if (q < 1) return
    try {
      const old = a.qty
      const b = await api.patch<AllocationData>(`/api/allocations/drafts/${a.id}`, { qty: q })
      history.push({
        label: `수량 ${old}→${q}`,
        undo: async () => { await api.patch(`/api/allocations/drafts/${a.id}`, { qty: old }); await refresh() },
        redo: async () => { await api.patch(`/api/allocations/drafts/${a.id}`, { qty: q }); await refresh() },
      })
      void b
      await refresh()
    } catch (e: any) { ui.toast('error', e.message) }
  }

  const commit = async () => {
    if (!board) return
    const ids = board.drafts.filter(d => d.source !== 'ai' || ui.accepted.includes(d.id)).map(d => d.id)
    if (!ids.length) return
    const versions: Record<number, number> = {}
    ids.forEach(id => { const d = board.drafts.find(x => x.id === id); const r = board.resources.find(x => x.id === d?.resource_id); if (d?.resource_id && r) versions[d.resource_id] = r.version })
    setBusy(true)
    try {
      const out = await api.post<{ confirmed: number[]; conflicts: { draft_id: number; problems: { message: string }[] }[] }>(
        '/api/allocations/commit', { draft_ids: ids, month: ui.month, expected_versions: versions })
      history.clear(); ui.unaccept(ids)
      if (out.confirmed.length) ui.toast('ok', `${out.confirmed.length}건을 확정했습니다. 재고와 요청 상태가 갱신되었습니다.`)
      out.conflicts.forEach(c => ui.toast('error', `확정 실패(초안 #${c.draft_id}): ${c.problems.map(p => p.message).join(', ')}`))
      await refresh(); await reloadCands()
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }

  const cancelConfirmed = async (a: AllocationData) => {
    if (!confirm(`${a.person_name} ← ${a.description} 확정을 취소할까요? 재고가 복구되고 요청이 다시 열립니다.`)) return
    try { await api.post(`/api/allocations/${a.id}/cancel?reason=${encodeURIComponent('보드에서 취소')}`); await refresh(); ui.toast('info', '확정을 취소했습니다') }
    catch (e: any) { ui.toast('error', e.message) }
  }

  const undo = async () => { setBusy(true); try { const c = await history.undo(); if (c) ui.toast('info', `되돌림: ${c.label}`); await reloadCands() } catch (e: any) { ui.toast('error', `되돌릴 수 없습니다: ${e.message}`) } finally { setBusy(false) } }
  const redo = async () => { setBusy(true); try { const c = await history.redo(); if (c) ui.toast('info', `다시 적용: ${c.label}`); await reloadCands() } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) } }

  // 단축키: Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo() }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); redo() }
    }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  })

  // 드래그 중 수량 조절: 숫자키 1~9 / 마우스 휠
  useEffect(() => {
    if (!active || active.kind !== 'resource') return
    const set = (n: number) => { dragQty.current = Math.max(1, Math.min(99, n)); setQtyShown(dragQty.current) }
    const key = (e: KeyboardEvent) => { if (/^[1-9]$/.test(e.key)) set(Number(e.key)) }
    const wheel = (e: WheelEvent) => set(dragQty.current + (e.deltaY < 0 ? 1 : -1))
    window.addEventListener('keydown', key); window.addEventListener('wheel', wheel, { passive: true })
    return () => { window.removeEventListener('keydown', key); window.removeEventListener('wheel', wheel) }
  }, [active])

  // ---------- DnD ----------
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 160, tolerance: 8 } }),
    useSensor(KeyboardSensor),
  )

  const onDragStart = (e: DragStartEvent) => {
    const d = e.active.data.current as { kind: string; id: number }
    frozenOrder.current = renderedIds.current
    setActive(d)
    dragQty.current = 1; setQtyShown(1)
    if (d.kind === 'resource') ui.set({ selectedResource: d.id, focusRequest: null })
    if (d.kind === 'person') ui.set({ focusRequest: d.id, selectedResource: null })
  }

  const onDragEnd = async (e: DragEndEvent) => {
    const a = active
    frozenOrder.current = null
    setActive(null)
    if (!a || !board) return
    const overId = e.over ? String(e.over.id) : null
    const qty = dragQty.current
    dragQty.current = 1
    if (a.kind === 'resource') {
      if (overId?.startsWith('req-')) await createDraft(Number(overId.slice(4)), a.id, qty)
      else if (overId?.startsWith('lane-') && overId !== 'lane-all') {
        const type = overId.slice(5)
        const best = (cands?.dir === 'resource' && cands.key === a.id ? cands.items : []).find(c => c.eligible && board.requests.find(r => r.id === c.request_id)?.type === type)
        if (best) await createDraft(best.request_id, a.id, qty)
        else ui.toast('info', `${getType(type).short} 유형에서 이 자원에 적격인 사람이 없습니다`)
      }
    } else if (a.kind === 'person') {
      if (overId?.startsWith('resdrop-')) await createDraft(a.id, Number(overId.slice(8)), 1)
      else ui.set({ focusRequest: a.id, selectedResource: null })       // 사람 → 덱: 그 사람에게 맞는 자원 순으로 재정렬
    } else if (a.kind === 'draft') {
      const draft = board.drafts.find(d => d.id === a.id)
      if (!draft) return
      if (overId?.startsWith('req-')) await moveDraft(draft, Number(overId.slice(4)))
      else if (overId === null || overId === 'trash') await deleteDraft(draft)       // 보드 밖으로 던지면 취소
    }
  }

  const announcements = {
    onDragStart: ({ active: a }: any) => `${a.data.current?.kind === 'resource' ? '자원' : a.data.current?.kind === 'person' ? '사람' : '배정'} 카드를 집었습니다. 방향키로 이동, 스페이스로 놓기`,
    onDragOver: ({ over }: any) => over ? `${String(over.id).startsWith('req-') ? '사람 카드' : '대상'} 위에 있습니다` : '대상 밖입니다',
    onDragEnd: ({ over }: any) => over ? '놓았습니다' : '놓았습니다. 대상이 없어 취소되거나 변경 없음',
    onDragCancel: () => '이동을 취소했습니다',
  }

  // ---------- 필터/정렬 ----------
  const requests = useMemo(() => {
    if (!board) return [] as PersonCardData[]
    const t = ui.filterText.trim()
    let rs = board.requests.filter(r =>
      (!ui.filterType || r.type === ui.filterType || r.ai_needs.some(n => n.type === ui.filterType)) &&
      (!ui.filterProtection || r.protection_class === ui.filterProtection) &&
      (!ui.filterTag || r.ai_tags.includes(ui.filterTag)) &&
      (!t || r.name.includes(t) || r.detail.includes(t) || r.district.includes(t)))
    const fit = (id: number) => candByRequest.get(id)
    const useFit = candByRequest.size > 0 && (ui.sortBy === 'fit' || ui.sortBy === 'auto')   // 자원을 집으면 적합한 사람이 위로
    if (useFit) rs = [...rs].sort((a, b) => (Number(fit(b.id)?.eligible) - Number(fit(a.id)?.eligible)) || ((fit(b.id)?.score ?? 0) - (fit(a.id)?.score ?? 0)))
    else if (ui.sortBy === 'name') rs = [...rs].sort((a, b) => a.name.localeCompare(b.name, 'ko'))
    else rs = [...rs].sort((a, b) => b.wait_days - a.wait_days)
    if (frozenOrder.current) {                       // 드래그 중: 시작 시점의 순서를 유지
      const pos = new Map(frozenOrder.current.map((id, i) => [id, i]))
      rs = [...rs].sort((a, b) => (pos.get(a.id) ?? 1e9) - (pos.get(b.id) ?? 1e9))
    }
    return rs
  }, [board, active, ui.filterType, ui.filterProtection, ui.filterTag, ui.filterText, ui.sortBy, candByRequest])

  const resources = useMemo(() => {
    if (!board) return [] as ResourceCardData[]
    if (!candByResource.size || active) return board.resources
    return [...board.resources].sort((a, b) => (Number(candByResource.get(b.id)?.eligible) - Number(candByResource.get(a.id)?.eligible)) || ((candByResource.get(b.id)?.score ?? 0) - (candByResource.get(a.id)?.score ?? 0)))
  }, [board, candByResource, active])

  renderedIds.current = requests.map(r => r.id)

  const draftsByReq = useMemo(() => {
    const m = new Map<number, AllocationData[]>()
    board?.drafts.forEach(d => { if (d.request_id) m.set(d.request_id, [...(m.get(d.request_id) ?? []), d]) })
    return m
  }, [board])

  useEffect(() => { syncDeckOverlap() }, [syncDeckOverlap, resources.length, ui.focusRequest, ui.selectedResource])

  if (boardQ.isLoading) return <p className="p-8 text-center" role="status">보드를 불러오는 중…</p>
  if (boardQ.error || !board) return <Empty>보드를 불러오지 못했습니다. 서버가 실행 중인지 확인하세요.</Empty>

  const laneCount = (t: TypeCode | '') => board.requests.filter(r => !t || r.type === t || r.ai_needs.some(n => n.type === t)).length
  const activeRes = active?.kind === 'resource' ? board.resources.find(r => r.id === active.id) : undefined
  const activePerson = active?.kind === 'person' ? board.requests.find(r => r.id === active.id) : undefined
  const activeDraft = active?.kind === 'draft' ? board.drafts.find(d => d.id === active.id) : undefined
  const sel = board.resources.find(r => r.id === ui.selectedResource)
  const foc = board.requests.find(r => r.id === ui.focusRequest)
  const noData = board.resources.length === 0 && board.requests.length === 0

  return (
    <DndContext sensors={sensors} collisionDetection={collision} onDragStart={onDragStart} onDragEnd={onDragEnd}
      onDragCancel={() => { frozenOrder.current = null; setActive(null) }} measuring={{ droppable: { strategy: MeasuringStrategy.Always } }} accessibility={{ announcements, screenReaderInstructions: { draggable: '스페이스를 눌러 카드를 집고, 방향키로 대상 카드로 이동한 뒤 스페이스로 놓으세요. Esc는 취소입니다.' } }}>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[19rem_minmax(0,1fr)_21rem]">
        {/* 자원 덱 */}
        <section aria-label="자원 덱" onScroll={syncDeckOverlap} className="flex min-w-0 flex-col gap-3 lg:max-h-[calc(100vh-9rem)] lg:overflow-y-auto lg:pr-1">
          <SectionTitle icon={Package} title="자원 덱" count={board.resources.length}
            sub={board.progress.completed_resources > 0 ? `(소진 ${board.progress.completed_resources})` : undefined} />
          {/* AI 자동 배치: 자원 덱 상단에 고정(덱이 스크롤돼도 항상 보임) */}
          <div ref={pinnedRef} className={`deck-pinned${deckOverlap ? ' overlapping' : ''}`}>
            <AutopilotPanel month={ui.month} selectedResource={ui.selectedResource} onDone={async () => { await refresh(); await reloadCands() }} />
          </div>
          {foc && <p className="rounded-lg p-2 text-xs" style={{ background: 'var(--sage-soft)' }}><Icon as={User} size={13} /> <b>{foc.name}</b>에게 맞는 순서로 정렬됨 <button className="underline" onClick={() => ui.set({ focusRequest: null })}>해제</button></p>}
          <div className="flex gap-3 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible" role="list">
            {resources.length === 0 && <Empty>배분할 자원이 없습니다.<br />[등록/관리]에서 자원을 추가하세요.</Empty>}
            {resources.map(r => (
              <div key={r.id} role="listitem" className="min-w-64 lg:min-w-0">
                <DeckCard r={r} selected={ui.selectedResource === r.id} score={candByResource.get(r.id)}
                  onSelect={() => ui.set({ selectedResource: ui.selectedResource === r.id ? null : r.id, focusRequest: null })} />
              </div>
            ))}
          </div>
        </section>

        {/* 대상자 보드 */}
        <section aria-label="대상자 보드" className="flex min-w-0 flex-col gap-3">
          <SectionTitle icon={Users} title="대상자 보드" count={board.requests.length}
            sub={requests.length !== board.requests.length ? `(표시 ${requests.length})` : draftsByReq.size > 0 ? `(배정 ${draftsByReq.size})` : undefined} />
          <div className="min-w-0">
          {/* 1열: 검색 | 정렬(보호구분·정렬 기준) — 수평 배치, 가운데 옅은 구분 바 */}
          <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
            <input className="input !min-h-9 min-w-48 flex-1" placeholder="이름·동·내용 검색" aria-label="검색" value={ui.filterText} onChange={e => ui.set({ filterText: e.target.value })} />
            <span aria-hidden="true" className="hidden h-6 w-px sm:block" style={{ background: 'var(--line)' }} />
            <div className="flex shrink-0 flex-nowrap items-center gap-2" role="group" aria-label="정렬">
              <span className="shrink-0 text-xs font-bold" style={{ color: 'var(--muted)' }}>정렬</span>
              <select className="input !min-h-9 !w-auto" aria-label="보호구분" value={ui.filterProtection} onChange={e => ui.set({ filterProtection: e.target.value })}
                style={ui.filterProtection ? undefined : { color: 'var(--muted)' }}>
                {/* 제목 항목: 세부 항목과 구분되도록 옅은 배경 + 흐린 굵은 글씨 */}
                <option value="" style={{ background: 'var(--surface-2)', color: 'var(--muted)', fontWeight: 700 }}>보호구분</option>
                {(codes?.protection_classes ?? ['기초수급', '차상위', '일반']).map(c => <option key={c} style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>{c}</option>)}
              </select>
              <select className="input !min-h-9 !w-auto" aria-label="정렬 기준" value={ui.sortBy} onChange={e => ui.set({ sortBy: e.target.value as any })}
                style={ui.sortBy === 'auto' ? { color: 'var(--muted)' } : undefined}>
                {/* 기본값(자동)은 제목 항목처럼 구분, 나머지는 세부 항목 */}
                <option value="auto" style={{ background: 'var(--surface-2)', color: 'var(--muted)', fontWeight: 700 }}>자동(적합도 우선)</option>
                <option value="wait" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>대기 긴 순</option>
                <option value="fit" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>적합도 순</option>
                <option value="name" style={{ background: 'var(--surface)', color: 'var(--text)', fontWeight: 400 }}>이름 순</option>
              </select>
            </div>
          </div>
          {/* 2열: 유형 레인 */}
          <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="유형 레인">
            <Lane type="" count={laneCount('')} active={!ui.filterType} onClick={() => ui.set({ filterType: '' })} />
            {types.map(t => <Lane key={t.code} type={t.code} shortLabel={t.short} count={laneCount(t.code)} active={ui.filterType === t.code} onClick={() => ui.set({ filterType: ui.filterType === t.code ? '' : t.code })} />)}
          </div>
          {(ui.filterTag || ui.filterText || ui.filterProtection || ui.filterType) && (
            <p className="mb-2 text-xs" style={{ color: 'var(--muted)' }}>필터 적용 중 {ui.filterTag && <b>#{ui.filterTag} </b>}
              <button className="underline" onClick={() => ui.set({ filterType: '', filterProtection: '', filterTag: '', filterText: '' })}>모두 해제</button></p>
          )}
          {sel && <p className="mb-2 rounded-lg p-2 text-xs" style={{ background: 'var(--surface-2)' }}><TypeIcon type={sel.type} size={14} /> <b>{resourceCode(sel.id)} · {sel.description}</b> 기준 적합도가 표시됩니다. 사람 카드가 <b>초록으로 진하게</b> 빛날수록 적합하며, <Icon as={Lock} size={13} />는 현재 배정할 수 없는 사람입니다. {ui.sortBy === 'wait' || ui.sortBy === 'name' ? <button className="underline" onClick={() => ui.set({ sortBy: 'auto' })}>적합도 순으로 정렬</button> : null}</p>}
          {noData ? <Empty>데이터가 없습니다. <button className="underline font-bold" onClick={() => ui.set({ page: 'registry', registryTab: 'import' })}>등록/관리 → 엑셀 가져오기</button>로 시작하세요.</Empty>
            : board.requests.length === 0 && board.progress.confirmed > 0 ? <Empty><Icon as={PartyPopper} size={30} style={{ color: 'var(--sage)' }} /><span className="mt-2 text-lg font-bold">{board.month} 열린 요청을 모두 처리했습니다</span><br />확정 {board.progress.confirmed}건 · <button className="underline" onClick={() => ui.set({ page: 'registry', registryTab: 'allocations' })}>배부 명단 출력하기</button></Empty>
            : requests.length === 0 ? <Empty>조건에 맞는 사람이 없습니다.</Empty>
            : <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {requests.map(p => (
                  <PersonCard key={p.id} p={p} cand={candByRequest.get(p.id)} dragging={!!active} focused={ui.focusRequest === p.id}
                    onFocus={() => ui.set({ focusRequest: ui.focusRequest === p.id ? null : p.id, selectedResource: null })}
                    stickers={draftsByReq.get(p.id) ?? []} accepted={ui.accepted}
                    onSticker={a => setEditing(a)} />
                ))}
              </div>}
          </div>
        </section>

        {/* 확정 트레이 */}
        <Tray drafts={board.drafts} confirmed={board.confirmed} accepted={ui.accepted} canUndo={history.canUndo} canRedo={history.canRedo}
          lastLabel={history.lastLabel} busy={busy} onUndo={undo} onRedo={redo}
          onAccept={id => ui.accept([id])} onAcceptAll={() => ui.accept(board.drafts.filter(d => d.source === 'ai').map(d => d.id))}
          onDelete={deleteDraft} onQty={setQty} onCommit={commit} onCancelConfirmed={cancelConfirmed} />
      </div>

      <DragOverlay dropAnimation={{ duration: 220 }}>
        {activeRes && <div className="relative w-64"><DeckCardView r={activeRes} lift />{qtyShown > 1 && <span className="chip absolute -right-2 -top-2" style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}>×{qtyShown}</span>}</div>}
        {activePerson && <div className="w-60"><PersonCardView p={activePerson} lift /></div>}
        {activeDraft && <span className="chip lift" style={{ background: 'var(--surface-2)', color: 'var(--text)' }}><TypeIcon type={activeDraft.type} size={14} />{activeDraft.description} ×{activeDraft.qty}</span>}
      </DragOverlay>

      {active?.kind === 'resource' && <p className="sr-only" aria-live="polite">수량 {qtyShown}개</p>}
      {editing && board.drafts.find(d => d.id === editing.id) && (
        <StickerDialog a={board.drafts.find(d => d.id === editing.id)!} onClose={() => setEditing(null)} onQty={q => setQty(board.drafts.find(d => d.id === editing.id)!, q)}
          onDelete={() => { const d = board.drafts.find(x => x.id === editing.id); setEditing(null); if (d) deleteDraft(d) }} />
      )}
      {pending && <OverrideDialog title={pending.title} violations={pending.violations} onCancel={() => setPending(null)} onConfirm={note => pending.run(note)} />}
    </DndContext>
  )
}
