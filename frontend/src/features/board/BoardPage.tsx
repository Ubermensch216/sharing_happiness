import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  DndContext, DragOverlay, KeyboardSensor, MeasuringStrategy, PointerSensor, TouchSensor, closestCenter, pointerWithin, useSensor, useSensors,
  type CollisionDetection, type DragEndEvent, type DragStartEvent,
} from '@dnd-kit/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, qs } from '../../api'
import { history } from '../../history'
import { useUi } from '../../store'
import type {
  AllocationData, Board, Candidate, GeneralPersonCardData, Page, PersonCardData, ResourceCardData, TypeCode,
} from '../../types'
import { Empty, Pager, SectionTitle } from '../../components/ui'
import { OverrideDialog } from '../../components/OverrideDialog'
import { Icon, TypeIcon, User, PartyPopper, Package, Users, Lock } from '../../components/icons'
import { resourceCode } from '../../design/tokens'
import { rosterCodes } from '../../lib/roster'
import { useTypeMeta } from '../../lib/useCodes'
import { AutopilotPanel } from './AutopilotPanel'
import { BoardFilters } from './BoardFilters'
import { DeckCard, DeckCardView } from './DeckCard'
import { GeneralPersonCard, GeneralPersonCardView } from './GeneralPersonCard'
import { StickerDialog } from './StickerDialog'
import { PersonCard, PersonCardView } from './PersonCard'
import { Tray } from './Tray'

/** 포인터 드래그는 포인터가 실제로 들어간 대상만, 키보드 드래그는 가장 가까운 대상. 우선순위: 요청 > 일반 대상자 > 자원 > 레인 > 휴지통 */
const PRIORITY = ['req-', 'gen-', 'resdrop-', 'lane-', 'trash', 'deck']
const collision: CollisionDetection = (args) => {
  if (args.pointerCoordinates) {
    const hits = pointerWithin(args)
    return hits.sort((a, b) => PRIORITY.findIndex(p => String(a.id).startsWith(p)) - PRIORITY.findIndex(p => String(b.id).startsWith(p)))
  }
  return closestCenter(args)
}

type Pending = { title: string; violations: { code: string; message: string }[]; run: (note: string) => Promise<void> } | null
type DraftTarget = { requestId?: number; personId?: number }
type BoardPersonsPage = Page<GeneralPersonCardData> & { eligible_total?: number }

export default function BoardPage() {
  const ui = useUi()
  const qc = useQueryClient()
  const { codes, protectionClasses, getType } = useTypeMeta()
  const boardQ = useQuery({ queryKey: ['board', ui.month], queryFn: () => api.get<Board>(`/api/board?month=${ui.month}`) })
  const board = boardQ.data

  const [boardTab, setBoardTab] = useState<'requests' | 'general'>('requests')
  const [focusPerson, setFocusPerson] = useState<number | null>(null)
  const [genPage, setGenPage] = useState(1)
  const [genCls, setGenCls] = useState('')
  const [genDistrict, setGenDistrict] = useState('')
  const [genEligibleOnly, setGenEligibleOnly] = useState(false)
  const [genSort, setGenSort] = useState<'auto' | 'fit' | 'fairness' | 'name'>('auto')
  const [debouncedQ, setDebouncedQ] = useState(ui.filterText)

  const [cands, setCands] = useState<{ dir: 'resource' | 'request' | 'person'; key: number; items: Candidate[] } | null>(null)
  const [active, setActive] = useState<{ kind: string; id: number } | null>(null)
  const [pending, setPending] = useState<Pending>(null)
  const [editing, setEditing] = useState<AllocationData | null>(null)
  const [busy, setBusy] = useState(false)
  const [, force] = useState(0)
  const dragQty = useRef(1)
  const frozenOrder = useRef<number[] | null>(null)
  const renderedIds = useRef<number[]>([])
  const [qtyShown, setQtyShown] = useState(1)
  const pinnedRef = useRef<HTMLDivElement>(null)
  const [deckOverlap, setDeckOverlap] = useState(false)

  useEffect(() => {
    const t = setTimeout(() => { setDebouncedQ(ui.filterText); setGenPage(1) }, 200)
    return () => clearTimeout(t)
  }, [ui.filterText])
  useEffect(() => { setGenPage(1) }, [ui.filterProtection, ui.selectedResource, genCls, genDistrict, genEligibleOnly, genSort, ui.month])
  useEffect(() => { if (ui.selectedResource) setFocusPerson(null) }, [ui.selectedResource])

  const generalQ = useQuery({
    queryKey: [
      'board-general', ui.month, debouncedQ, ui.filterProtection, genCls, genDistrict,
      ui.selectedResource, ui.strategy, genEligibleOnly, genSort, genPage,
    ],
    queryFn: () => api.get<BoardPersonsPage>(`/api/board/persons${qs({
      month: ui.month,
      q: debouncedQ,
      protection: ui.filterProtection,
      qualification_class: genCls,
      district: genDistrict,
      resource_id: ui.selectedResource ?? '',
      strategy: ui.strategy,
      eligible_only: ui.selectedResource ? genEligibleOnly : false,
      sort: genSort,
      page: genPage,
      size: 30,
    })}`),
    enabled: boardTab === 'general',
    placeholderData: prev => prev,
  })

  const syncDeckOverlap = useCallback(() => {
    const el = pinnedRef.current
    const next = el?.nextElementSibling
    if (!el || !next) return
    setDeckOverlap(next.getBoundingClientRect().top < el.getBoundingClientRect().bottom + 8)
  }, [])

  useEffect(() => { const l = () => force(n => n + 1); history.listeners.add(l); return () => { history.listeners.delete(l) } }, [])

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ['board'] })
    await qc.invalidateQueries({ queryKey: ['board-general'] })
    await qc.invalidateQueries({ queryKey: ['dashboard'] })
  }, [qc])

  const loadCands = useCallback(async (dir: 'resource' | 'request' | 'person', id: number) => {
    const body = dir === 'resource'
      ? { resource_id: id, month: ui.month, strategy: ui.strategy }
      : dir === 'request'
        ? { request_id: id, month: ui.month, strategy: ui.strategy }
        : { person_id: id, month: ui.month, strategy: ui.strategy }
    const out = await api.post<{ items: Candidate[] }>('/api/match/candidates', body)
    setCands({ dir, key: id, items: out.items })
  }, [ui.month, ui.strategy])

  const reloadCands = useCallback(async () => {
    if (ui.selectedResource) await loadCands('resource', ui.selectedResource)
    else if (ui.focusRequest) await loadCands('request', ui.focusRequest)
    else if (focusPerson) await loadCands('person', focusPerson)
  }, [ui.selectedResource, ui.focusRequest, focusPerson, loadCands])

  useEffect(() => { reloadCands().catch(() => setCands(null)) /* eslint-disable-next-line */ }, [ui.selectedResource, ui.focusRequest, focusPerson, ui.month, ui.strategy])
  useEffect(() => {
    if (!ui.selectedResource && !ui.focusRequest && !focusPerson) setCands(null)
  }, [ui.selectedResource, ui.focusRequest, focusPerson])

  const candByRequest = useMemo(() => cands?.dir === 'resource' ? new Map(cands.items.filter(c => c.request_id !== null).map(c => [c.request_id!, c])) : new Map<number, Candidate>(), [cands])
  const candByResource = useMemo(() => (cands?.dir === 'request' || cands?.dir === 'person') ? new Map(cands.items.map(c => [c.resource_id, c])) : new Map<number, Candidate>(), [cands])

  // ---------- 서버 동작 + 되돌리기 ----------
  const draftBody = (target: DraftTarget, resourceId: number, qty: number, note = '') => ({
    ...(target.requestId != null ? { request_id: target.requestId } : { person_id: target.personId }),
    resource_id: resourceId,
    qty,
    rule_override_note: note,
    month: ui.month,
  })

  const withOverride = async (title: string, op: (note: string) => Promise<void>) => {
    try { await op('') } catch (e) {
      if (e instanceof ApiError && e.isOverride) {
        setPending({ title, violations: e.violations, run: async (note) => { try { await op(note); setPending(null) } catch (e2: any) { ui.toast('error', e2.message); setPending(null) } } })
      } else ui.toast('error', (e as Error).message)
    }
  }

  const createDraft = async (target: DraftTarget, resourceId: number, qty: number) => {
    const personName = target.requestId != null
      ? board?.requests.find(r => r.id === target.requestId)?.name
      : generalQ.data?.items.find(p => p.id === target.personId)?.name
    const res = board?.resources.find(r => r.id === resourceId)
    await withOverride(`${personName ?? ''} ← ${res?.description ?? ''} 배정`, async (note) => {
      const a = await api.post<AllocationData>('/api/allocations/drafts', draftBody(target, resourceId, qty, note))
      const ref = { id: a.id }
      history.push({
        label: `${a.person_name} ← ${a.description}`,
        undo: async () => { await api.del(`/api/allocations/drafts/${ref.id}`); await refresh() },
        redo: async () => { const b = await api.post<AllocationData>('/api/allocations/drafts', draftBody(target, resourceId, qty, note)); ref.id = b.id; await refresh() },
      })
      await refresh(); await reloadCands()
      ui.toast('ok', `${a.person_name}에게 ${a.description} ×${a.qty} 배정 (${Math.round(a.score ?? 0)}점)`)
    })
  }

  const deleteDraft = async (a: AllocationData) => {
    if ((!a.request_id && !a.person_id) || !a.resource_id) return
    const target: DraftTarget = a.request_id ? { requestId: a.request_id } : { personId: a.person_id }
    const { resource_id, qty, rule_override_note } = a
    try {
      await api.del(`/api/allocations/drafts/${a.id}`)
      const ref = { id: a.id }
      history.push({
        label: `취소: ${a.person_name} ← ${a.description}`,
        undo: async () => { const b = await api.post<AllocationData>('/api/allocations/drafts', draftBody(target, resource_id, qty, rule_override_note)); ref.id = b.id; await refresh() },
        redo: async () => { await api.del(`/api/allocations/drafts/${ref.id}`); await refresh() },
      })
      ui.unaccept([a.id])
      await refresh(); await reloadCands()
      ui.toast('info', `${a.person_name} ← ${a.description} 취소 (Ctrl+Z로 되돌리기)`)
    } catch (e: any) { ui.toast('error', e.message) }
  }

  const moveDraft = async (a: AllocationData, target: DraftTarget) => {
    if (target.requestId != null && a.request_id === target.requestId) return
    if (target.personId != null && !a.request_id && a.person_id === target.personId) return
    if (!a.request_id && !a.person_id) return
    const fromTarget: DraftTarget = a.request_id ? { requestId: a.request_id } : { personId: a.person_id }
    const targetName = target.requestId != null
      ? board?.requests.find(r => r.id === target.requestId)?.name
      : generalQ.data?.items.find(p => p.id === target.personId)?.name
    const toBody = (t: DraftTarget, note: string) => ({
      ...(t.requestId != null ? { request_id: t.requestId } : { person_id: t.personId }),
      rule_override_note: note,
    })
    await withOverride(`${a.description}을(를) ${targetName ?? ''}에게 이동`, async (note) => {
      const b = await api.post<AllocationData>(`/api/allocations/drafts/${a.id}/move`, toBody(target, note))
      const ref = { id: b.id }
      history.push({
        label: `이동: ${a.description} → ${b.person_name}`,
        undo: async () => { const c = await api.post<AllocationData>(`/api/allocations/drafts/${ref.id}/move`, toBody(fromTarget, a.rule_override_note)); ref.id = c.id; await refresh() },
        redo: async () => { const c = await api.post<AllocationData>(`/api/allocations/drafts/${ref.id}/move`, toBody(target, note)); ref.id = c.id; await refresh() },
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
      await api.patch<AllocationData>(`/api/allocations/drafts/${a.id}`, { qty: q })
      history.push({
        label: `수량 ${old}→${q}`,
        undo: async () => { await api.patch(`/api/allocations/drafts/${a.id}`, { qty: old }); await refresh() },
        redo: async () => { await api.patch(`/api/allocations/drafts/${a.id}`, { qty: q }); await refresh() },
      })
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

  const undo = useCallback(async () => { setBusy(true); try { const c = await history.undo(); if (c) ui.toast('info', `되돌림: ${c.label}`); await reloadCands() } catch (e: any) { ui.toast('error', `되돌릴 수 없습니다: ${e.message}`) } finally { setBusy(false) } }, [reloadCands, ui])
  const redo = useCallback(async () => { setBusy(true); try { const c = await history.redo(); if (c) ui.toast('info', `다시 적용: ${c.label}`); await reloadCands() } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) } }, [reloadCands, ui])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo() }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); redo() }
    }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [undo, redo])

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
    if (d.kind === 'resource') { ui.set({ selectedResource: d.id, focusRequest: null }); setFocusPerson(null) }
    if (d.kind === 'person') { ui.set({ focusRequest: d.id, selectedResource: null }); setFocusPerson(null) }
    if (d.kind === 'general_person') { setFocusPerson(d.id); ui.set({ focusRequest: null, selectedResource: null }) }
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
      if (overId?.startsWith('req-')) await createDraft({ requestId: Number(overId.slice(4)) }, a.id, qty)
      else if (overId?.startsWith('gen-')) await createDraft({ personId: Number(overId.slice(4)) }, a.id, qty)
      else if (overId?.startsWith('lane-') && overId !== 'lane-all') {
        const type = overId.slice(5)
        const best = (cands?.dir === 'resource' && cands.key === a.id ? cands.items : [])
          .find(c => c.eligible && c.request_id !== null && board.requests.find(r => r.id === c.request_id)?.type === type)
        if (best && best.request_id !== null) await createDraft({ requestId: best.request_id }, a.id, qty)
        else ui.toast('info', `${getType(type).short} 유형에서 이 자원에 적격인 사람이 없습니다`)
      }
    } else if (a.kind === 'person') {
      if (overId?.startsWith('resdrop-')) await createDraft({ requestId: a.id }, Number(overId.slice(8)), 1)
      else { ui.set({ focusRequest: a.id, selectedResource: null }); setFocusPerson(null) }
    } else if (a.kind === 'general_person') {
      if (overId?.startsWith('resdrop-')) await createDraft({ personId: a.id }, Number(overId.slice(8)), 1)
      else { setFocusPerson(a.id); ui.set({ focusRequest: null, selectedResource: null }) }
    } else if (a.kind === 'draft') {
      const draft = board.drafts.find(d => d.id === a.id)
      if (!draft) return
      if (overId?.startsWith('req-')) await moveDraft(draft, { requestId: Number(overId.slice(4)) })
      else if (overId?.startsWith('gen-')) await moveDraft(draft, { personId: Number(overId.slice(4)) })
      else if (overId === null || overId === 'trash') await deleteDraft(draft)
    }
  }

  const announcements = {
    onDragStart: ({ active: a }: any) => `${a.data.current?.kind === 'resource' ? '자원' : a.data.current?.kind === 'draft' ? '배정' : '대상자'} 카드를 집었습니다. 방향키로 이동, 스페이스로 놓기`,
    onDragOver: ({ over }: any) => over ? `${(String(over.id).startsWith('req-') || String(over.id).startsWith('gen-')) ? '대상자 카드' : '대상'} 위에 있습니다` : '대상 밖입니다',
    onDragEnd: ({ over }: any) => over ? '놓았습니다' : '놓았습니다. 대상이 없어 취소되거나 변경 없음',
    onDragCancel: () => '이동을 취소했습니다',
  }

  const requests = useMemo(() => {
    if (!board) return [] as PersonCardData[]
    const t = ui.filterText.trim()
    let rs = board.requests.filter(r =>
      (!ui.filterType || r.type === ui.filterType || r.ai_needs.some(n => n.type === ui.filterType)) &&
      (!ui.filterProtection || r.protection_class === ui.filterProtection) &&
      (!ui.filterTag || r.ai_tags.includes(ui.filterTag)) &&
      (!t || r.name.includes(t) || r.detail.includes(t) || r.district.includes(t)))
    const fit = (id: number) => candByRequest.get(id)
    const useFit = candByRequest.size > 0 && (ui.sortBy === 'fit' || ui.sortBy === 'auto')
    if (useFit) rs = [...rs].sort((a, b) => (Number(fit(b.id)?.eligible) - Number(fit(a.id)?.eligible)) || ((fit(b.id)?.score ?? 0) - (fit(a.id)?.score ?? 0)))
    else if (ui.sortBy === 'name') rs = [...rs].sort((a, b) => a.name.localeCompare(b.name, 'ko'))
    else rs = [...rs].sort((a, b) => b.wait_days - a.wait_days)
    if (frozenOrder.current) {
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

  const draftsByGeneralPerson = useMemo(() => {
    const m = new Map<number, AllocationData[]>()
    board?.drafts.forEach(d => { if (!d.request_id && d.person_id) m.set(d.person_id, [...(m.get(d.person_id) ?? []), d]) })
    return m
  }, [board])

  useEffect(() => { syncDeckOverlap() }, [syncDeckOverlap, resources.length, ui.focusRequest, focusPerson, ui.selectedResource])

  if (boardQ.isLoading) return <p className="p-8 text-center" role="status">보드를 불러오는 중…</p>
  if (boardQ.error || !board) return <Empty>보드를 불러오지 못했습니다. 서버가 실행 중인지 확인하세요.</Empty>

  const laneCount = (t: TypeCode | '') => board.requests.filter(r => !t || r.type === t || r.ai_needs.some(n => n.type === t)).length
  const activeRes = active?.kind === 'resource' ? board.resources.find(r => r.id === active.id) : undefined
  const activePerson = active?.kind === 'person' ? board.requests.find(r => r.id === active.id) : undefined
  const activeGeneralPerson = active?.kind === 'general_person' ? generalQ.data?.items.find(p => p.id === active.id) : undefined
  const activeDraft = active?.kind === 'draft' ? board.drafts.find(d => d.id === active.id) : undefined
  const sel = board.resources.find(r => r.id === ui.selectedResource)
  const focReq = board.requests.find(r => r.id === ui.focusRequest)
  const focGen = generalQ.data?.items.find(p => p.id === focusPerson)
  const focName = focReq?.name ?? focGen?.name
  const noData = board.resources.length === 0 && board.requests.length === 0 && (board.progress.active_persons ?? 0) === 0
  const generalItems = generalQ.data?.items ?? []
  const generalTotal = generalQ.data?.total ?? 0
  const activePersonsCount = board.progress.active_persons ?? generalTotal

  return (
    <DndContext sensors={sensors} collisionDetection={collision} onDragStart={onDragStart} onDragEnd={onDragEnd}
      onDragCancel={() => { frozenOrder.current = null; setActive(null) }} measuring={{ droppable: { strategy: MeasuringStrategy.Always } }} accessibility={{ announcements, screenReaderInstructions: { draggable: '스페이스를 눌러 카드를 집고, 방향키로 대상 카드로 이동한 뒤 스페이스로 놓으세요. Esc는 취소입니다.' } }}>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[25rem_minmax(0,1fr)_19rem] xl:grid-cols-[28.5rem_minmax(0,1fr)_21rem]">
        {/* 자원 덱 (폭 1.5배 · 2열 배치) */}
        <section aria-label="자원 덱" onScroll={syncDeckOverlap} className="flex min-w-0 flex-col gap-3 lg:max-h-[calc(100vh-9rem)] lg:overflow-y-auto lg:pr-1">
          <SectionTitle icon={Package} title="자원 덱" count={board.resources.length}
            sub={board.progress.completed_resources > 0 ? `(소진 ${board.progress.completed_resources})` : undefined} />
          <div ref={pinnedRef} className={`deck-pinned${deckOverlap ? ' overlapping' : ''}`}>
            <AutopilotPanel month={ui.month} selectedResource={ui.selectedResource} hasOpenRequests={board.requests.length > 0}
              onDone={async () => { await refresh(); await reloadCands() }} />
          </div>
          {focName && (
            <p className="rounded-lg p-2 text-xs" style={{ background: 'var(--sage-soft)' }}>
              <Icon as={User} size={13} /> <b>{focName}</b>에게 맞는 순서로 정렬됨{' '}
              <button className="underline" onClick={() => { ui.set({ focusRequest: null }); setFocusPerson(null) }}>해제</button>
            </p>
          )}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-2" role="list">
            {resources.length === 0 && (
              <div className="col-span-full">
                <Empty>배분할 자원이 없습니다.<br />[자원] 메뉴에서 자원을 추가하세요.</Empty>
              </div>
            )}
            {resources.map(r => (
              <div key={r.id} role="listitem" className="min-w-0">
                <DeckCard r={r} selected={ui.selectedResource === r.id} score={candByResource.get(r.id)}
                  onSelect={() => {
                    setFocusPerson(null)
                    ui.set({ selectedResource: ui.selectedResource === r.id ? null : r.id, focusRequest: null })
                  }} />
              </div>
            ))}
          </div>
        </section>

        {/* 중앙: 도움 요청 (우선) / 일반 배분 (전체 대상자) */}
        <section aria-label={boardTab === 'requests' ? '도움 요청' : '일반 배분'} className="flex min-w-0 flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SectionTitle icon={Users}
              title={boardTab === 'requests' ? '도움 요청' : '일반 배분'}
              count={boardTab === 'requests' ? board.requests.length : generalTotal}
              sub={boardTab === 'requests'
                ? (requests.length !== board.requests.length ? `(표시 ${requests.length})` : draftsByReq.size > 0 ? `(배정 ${draftsByReq.size})` : undefined)
                : (draftsByGeneralPerson.size > 0 ? `(배정 ${draftsByGeneralPerson.size})` : undefined)} />
            <div role="tablist" aria-label="매칭 대상 구분" className="inline-flex rounded-xl p-1"
              style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
              <button type="button" role="tab" aria-selected={boardTab === 'requests'}
                onClick={() => setBoardTab('requests')}
                className="btn btn-sm !min-h-8 !border-0 text-xs font-bold"
                style={boardTab === 'requests'
                  ? { background: 'var(--surface)', color: 'var(--text)', boxShadow: 'var(--shadow)' }
                  : { background: 'transparent', color: 'var(--muted)' }}>
                도움 요청 ({board.requests.length})
              </button>
              <button type="button" role="tab" aria-selected={boardTab === 'general'}
                onClick={() => setBoardTab('general')}
                className="btn btn-sm !min-h-8 !border-0 text-xs font-bold"
                style={boardTab === 'general'
                  ? { background: 'var(--surface)', color: 'var(--text)', boxShadow: 'var(--shadow)' }
                  : { background: 'transparent', color: 'var(--muted)' }}>
                일반 배분 · 전체 ({activePersonsCount})
              </button>
            </div>
          </div>

          {boardTab === 'requests' ? (
            <div className="min-w-0">
              <BoardFilters laneCount={laneCount} selectedResource={sel} />
              {noData ? <Empty>데이터가 없습니다. <button className="underline font-bold" onClick={ui.openImport}>엑셀 가져오기</button>로 시작하세요.</Empty>
                : board.requests.length === 0 ? (
                  <Empty>
                    {board.progress.confirmed > 0
                      ? <><Icon as={PartyPopper} size={30} style={{ color: 'var(--sage)' }} /><span className="mt-2 text-lg font-bold">{board.month} 열린 요청을 모두 처리했습니다</span><br />확정 {board.progress.confirmed}건 · <button className="underline" onClick={() => ui.set({ page: 'allocations' })}>배부 명단 출력하기</button></>
                      : <span>현재 열린 도움 요청이 없습니다.</span>}
                    <div className="mt-3">
                      <button type="button" className="btn btn-sm btn-primary" onClick={() => setBoardTab('general')}>
                        일반 배분(전체 대상자)에서 매칭하기 →
                      </button>
                    </div>
                  </Empty>
                )
                : requests.length === 0 ? (
                  <Empty>
                    조건에 맞는 요청자가 없습니다.
                    <div className="mt-2">
                      <button type="button" className="btn btn-sm" onClick={() => setBoardTab('general')}>
                        일반 배분에서 전체 대상자 검색 →
                      </button>
                    </div>
                  </Empty>
                )
                : <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                    {requests.map(p => (
                      <PersonCard key={p.id} p={p} cand={candByRequest.get(p.id)} dragging={!!active} focused={ui.focusRequest === p.id}
                        onFocus={() => { setFocusPerson(null); ui.set({ focusRequest: ui.focusRequest === p.id ? null : p.id, selectedResource: null }) }}
                        stickers={draftsByReq.get(p.id) ?? []} accepted={ui.accepted}
                        onSticker={a => setEditing(a)} />
                    ))}
                  </div>}
            </div>
          ) : (
            <div className="min-w-0 space-y-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <input className="input !min-h-9 min-w-44 flex-1" type="search"
                  placeholder="이름(가구원 포함)·동·연락처·자격·생년월일 6자리" aria-label="일반 배분 대상자 검색"
                  value={ui.filterText} onChange={e => ui.set({ filterText: e.target.value })} />
                <select className="input !min-h-9 !w-auto" aria-label="보호구분" value={ui.filterProtection}
                  onChange={e => ui.set({ filterProtection: e.target.value })}
                  style={ui.filterProtection ? undefined : { color: 'var(--muted)' }}>
                  <option value="">보호구분</option>
                  {protectionClasses.map(c => <option key={c}>{c}</option>)}
                </select>
                <select className="input !min-h-9 !w-auto" aria-label="자격분류" value={genCls}
                  onChange={e => setGenCls(e.target.value)}
                  style={genCls ? undefined : { color: 'var(--muted)' }}>
                  <option value="">자격분류</option>
                  {Object.keys(rosterCodes(codes).qualifications).map(c => <option key={c} value={c}>{c}</option>)}
                  <option value="none">자격 없음</option>
                </select>
                <select className="input !min-h-9 !w-auto" aria-label="행정동" value={genDistrict}
                  onChange={e => setGenDistrict(e.target.value)}
                  style={genDistrict ? undefined : { color: 'var(--muted)' }}>
                  <option value="">행정동</option>
                  {(codes?.districts ?? []).map(d => <option key={d} value={d}>{d}</option>)}
                </select>
                <select className="input !min-h-9 !w-auto" aria-label="정렬 기준" value={genSort}
                  onChange={e => setGenSort(e.target.value as any)}>
                  <option value="auto">자동(가중치·적합도)</option>
                  <option value="fit">적합도 순</option>
                  <option value="fairness">수혜 적은 순</option>
                  <option value="name">이름 순</option>
                </select>
                {sel && (
                  <button type="button" aria-pressed={genEligibleOnly}
                    onClick={() => setGenEligibleOnly(v => !v)}
                    className="chip min-h-9 px-2.5 text-xs font-semibold"
                    style={genEligibleOnly ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'var(--sage)' } : undefined}>
                    적격자만 보기{generalQ.data?.eligible_total !== undefined ? ` (${generalQ.data.eligible_total})` : ''}
                  </button>
                )}
              </div>

              {sel ? (
                <p className="rounded-lg p-2 text-xs" style={{ background: 'var(--surface-2)' }}>
                  <TypeIcon type={sel.type} size={14} /> <b>{resourceCode(sel.id)} · {sel.description}</b> 기준 배분규칙(쿨다운·월 한도)·가중치(취약도·공평성·근접성) 적합도가 표시됩니다.
                  <span className="ml-1" style={{ color: 'var(--muted)' }}>카드를 드래그하거나 <b>+ 배정</b>을 누르세요. (<Icon as={Lock} size={12} /> 예외 사유 입력 시 배정 가능)</span>
                </p>
              ) : (
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  도움 요청 없이도 모든 대상자(가구주 기준)에게 배분규칙·점수 가중치 순으로 재량 배정할 수 있습니다. 왼쪽 자원을 선택하거나 대상자 카드 위로 끌어다 놓으세요.
                </p>
              )}

              {generalQ.isLoading && !generalQ.data ? (
                <p className="p-8 text-center text-sm" role="status" style={{ color: 'var(--muted)' }}>대상자 목록을 불러오는 중…</p>
              ) : generalItems.length === 0 ? (
                <Empty>조건에 맞는 대상자가 없습니다.</Empty>
              ) : (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                    {generalItems.map(p => (
                      <GeneralPersonCard key={p.id} p={p} focused={focusPerson === p.id}
                        hasSelectedResource={Boolean(sel && sel.qty_free > 0 && !sel.expired)}
                        dragging={!!active}
                        stickers={draftsByGeneralPerson.get(p.id) ?? []} accepted={ui.accepted}
                        onFocus={() => {
                          setFocusPerson(cur => cur === p.id ? null : p.id)
                          ui.set({ focusRequest: null, selectedResource: null })
                        }}
                        onAssign={sel ? () => createDraft({ personId: p.id }, sel.id, 1) : undefined}
                        onSticker={a => setEditing(a)} />
                    ))}
                  </div>
                  <Pager page={genPage} size={30} total={generalTotal} onPage={setGenPage} />
                </>
              )}
            </div>
          )}
        </section>

        {/* 확정 트레이 */}
        <Tray drafts={board.drafts} confirmed={board.confirmed} accepted={ui.accepted} canUndo={history.canUndo} canRedo={history.canRedo}
          lastLabel={history.lastLabel} busy={busy} onUndo={undo} onRedo={redo}
          onAccept={id => ui.accept([id])} onAcceptAll={() => ui.accept(board.drafts.filter(d => d.source === 'ai').map(d => d.id))}
          onDelete={deleteDraft} onQty={setQty} onCommit={commit} onCancelConfirmed={cancelConfirmed} />
      </div>

      <DragOverlay dropAnimation={{ duration: 220 }}>
        {activeRes && <div className="relative w-56"><DeckCardView r={activeRes} lift />{qtyShown > 1 && <span className="chip absolute -right-2 -top-2" style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}>×{qtyShown}</span>}</div>}
        {activePerson && <div className="w-60"><PersonCardView p={activePerson} lift /></div>}
        {activeGeneralPerson && <div className="w-60"><GeneralPersonCardView p={activeGeneralPerson} lift /></div>}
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
