import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../../api'
import { useUi } from '../../store'
import { useTypeMeta } from '../../lib/useCodes'
import type {
  AllocationData, MatchPreviewItem, MatchPreviewResponse, PersonCardData, PersonSummary, RequestAiPreview, TypeCode,
} from '../../types'
import { OverrideDialog } from '../../components/OverrideDialog'
import { ArrowRight, Check, ClipboardPen, Icon, RotateCcw } from '../../components/icons'
import { IntakeCompletedBanner, type CompletedState } from './IntakeCompletedBanner'
import { IntakeDock } from './IntakeDock'
import { PersonPanel, type NewPersonDraft } from './PersonPanel'
import { RequestComposer } from './RequestComposer'
import { ResourceMatcher, type SelectedResource } from './ResourceMatcher'

const EMPTY_PERSON: NewPersonDraft = {
  name: '', gender: '', protection_class: '일반', district: '', birth_date: '', phone: '', household_note: '',
}

interface PendingOverride {
  title: string
  violations: { code: string; message: string }[]
  run: (note: string) => Promise<void>
}

export default function IntakePage() {
  const ui = useUi()
  const qc = useQueryClient()
  const { getType } = useTypeMeta()

  // 1단계: 대상자 상태
  const [personMode, setPersonMode] = useState<'lookup' | 'new'>('lookup')
  const [personId, setPersonId] = useState<number | null>(null)
  const [newPerson, setNewPerson] = useState<NewPersonDraft>(EMPTY_PERSON)

  // 2단계: 요청 & AI 분석 상태
  const [activeRequestId, setActiveRequestId] = useState<number | null>(null)
  const [reqType, setReqType] = useState<TypeCode>('')
  const [category, setCategory] = useState('')
  const [detail, setDetail] = useState('')
  const [debouncedDetail, setDebouncedDetail] = useState('')
  const [aiPreview, setAiPreview] = useState<RequestAiPreview | null>(null)
  const [aiStale, setAiStale] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)

  // 3단계: 보유 자원 매칭 & 실행 상태
  const [selectedMap, setSelectedMap] = useState<Map<number, SelectedResource>>(new Map())
  const [submitting, setSubmitting] = useState(false)
  const [pendingOverride, setPendingOverride] = useState<PendingOverride | null>(null)
  const [completed, setCompleted] = useState<CompletedState | null>(null)
  const [deliveringId, setDeliveringId] = useState<number | null>(null)

  useEffect(() => {
    const t = setTimeout(() => setDebouncedDetail(detail.trim()), 250)
    return () => clearTimeout(t)
  }, [detail])

  useEffect(() => {
    if (!ui.intakePerson) return
    setPersonMode('lookup'); setPersonId(ui.intakePerson.id)
    setActiveRequestId(null); setSelectedMap(new Map()); setCompleted(null)
    ui.set({ intakePerson: null })
  }, [ui.intakePerson, ui])

  const summaryQ = useQuery({
    queryKey: ['person-summary', personId, ui.month],
    enabled: personId !== null,
    queryFn: () => api.get<PersonSummary>(`/api/persons/${personId}/summary?month=${ui.month}`),
  })
  const summary = summaryQ.data
  // 가구원을 골랐으면 가구주로 바꿔 연다(요청·배부·한도는 가구주 기준)
  useEffect(() => {
    if (summary?.head_id) setPersonId(summary.head_id)
  }, [summary?.head_id])

  const activeRequest = useMemo(() => {
    if (!activeRequestId || !summary) return null
    return summary.open_requests.find(r => r.id === activeRequestId) ?? null
  }, [activeRequestId, summary])

  const hasPerson = personId !== null || newPerson.name.trim().length > 0
  const hasTypeFilter = activeRequest !== null || !!reqType || (aiPreview !== null && aiPreview.needs.length > 0)

  const previewBody = useMemo(() => {
    if (activeRequestId) return { request_id: activeRequestId, month: ui.month, strategy: ui.strategy }
    return {
      person_id: personId, has_person: hasPerson,
      protection_class: newPerson.protection_class, district: newPerson.district,
      type: reqType, category: category || null, detail: debouncedDetail,
      ai_needs: aiPreview?.needs ?? [], ai_urgency: aiPreview?.urgency ?? null, ai_tags: aiPreview?.tags ?? [],
      month: ui.month, strategy: ui.strategy,
    }
  }, [activeRequestId, ui.month, ui.strategy, personId, hasPerson, newPerson.protection_class, newPerson.district, reqType, category, debouncedDetail, aiPreview])

  const previewQ = useQuery({
    queryKey: ['match-preview', previewBody],
    queryFn: () => api.post<MatchPreviewResponse>('/api/match/preview', previewBody),
    placeholderData: prev => prev,
  })

  useEffect(() => {
    if (!previewQ.data) return
    const byId = new Map(previewQ.data.items.map(it => [it.resource.id, it]))
    setSelectedMap(prev => {
      if (prev.size === 0) return prev
      const next = new Map<number, SelectedResource>()
      let changed = false
      prev.forEach((sel, id) => {
        const fresh = byId.get(id)
        if (!fresh || fresh.resource.qty_free <= 0 || fresh.resource.expired) { changed = true; return }
        const qty = Math.min(sel.qty, fresh.resource.qty_free)
        if (fresh !== sel.item || qty !== sel.qty) changed = true
        next.set(id, { item: fresh, qty })
      })
      return changed ? next : prev
    })
  }, [previewQ.data])

  const selectedList = useMemo(() => Array.from(selectedMap.values()), [selectedMap])
  const selectedTotalAmount = useMemo(() => selectedList.reduce((acc, s) => acc + s.item.resource.unit_price * s.qty, 0), [selectedList])
  const hasRequest = activeRequest !== null || detail.trim().length > 0

  const invalidateAll = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ['board'] }), qc.invalidateQueries({ queryKey: ['manage'] }),
      qc.invalidateQueries({ queryKey: ['dashboard'] }), qc.invalidateQueries({ queryKey: ['review'] }),
      qc.invalidateQueries({ queryKey: ['person-summary'] }), qc.invalidateQueries({ queryKey: ['match-preview'] }),
    ])
  }

  const resetRequestOnly = () => {
    setActiveRequestId(null); setReqType(''); setCategory(''); setDetail(''); setDebouncedDetail('')
    setAiPreview(null); setAiStale(false); setSelectedMap(new Map()); setCompleted(null)
  }

  const resetAll = () => {
    setPersonMode('lookup'); setPersonId(null); setNewPerson(EMPTY_PERSON)
    resetRequestOnly()
  }

  const analyze = async () => {
    if (!detail.trim()) return ui.toast('error', '요청 내용을 먼저 입력하세요')
    setAnalyzing(true)
    try {
      const p = await api.post<RequestAiPreview>('/api/ai/parse/request', { text: detail.trim(), type_hint: reqType || undefined })
      setAiPreview(p); setAiStale(false)
      if (!reqType && p.type) {
        setReqType(p.type); if (p.category) setCategory(p.category)
        ui.toast('ok', `AI 분석 완료: ${getType(p.type).name} 유형을 자동 선택하고 추천 자원을 갱신했습니다`)
      } else if (p.type === reqType && p.category) {
        setCategory(p.category)
      } else if (p.type && p.type !== reqType) {
        ui.toast('info', `AI 분석 완료: ${getType(p.type).name} 유형으로 판정되었습니다`)
      } else {
        ui.toast('ok', 'AI 분석을 완료하고 추천 자원을 갱신했습니다')
      }
    } catch (e: any) { ui.toast('error', e.message) } finally { setAnalyzing(false) }
  }

  const toggleSelectResource = (item: MatchPreviewItem) => {
    setSelectedMap(prev => {
      const next = new Map(prev)
      if (next.has(item.resource.id)) next.delete(item.resource.id)
      else next.set(item.resource.id, { item, qty: 1 })
      return next
    })
  }

  const changeResourceQty = (resourceId: number, qty: number) => {
    setSelectedMap(prev => {
      const cur = prev.get(resourceId)
      if (!cur) return prev
      const next = new Map(prev)
      next.set(resourceId, { ...cur, qty: Math.max(1, Math.min(cur.item.resource.qty_free, qty)) })
      return next
    })
  }

  const executeWorkflow = async (mode: 'request_only' | 'draft' | 'confirm', overrideNote = '') => {
    if (!hasPerson) return ui.toast('error', '대상자를 먼저 조회하거나 신규 등록 정보를 입력하세요')
    if (!activeRequest && !detail.trim()) return ui.toast('error', '요청 내용을 입력하세요')
    if (mode !== 'request_only' && selectedList.length === 0) return ui.toast('error', '배정할 보유 자원을 하나 이상 선택하세요')
    const resolvedType = reqType || aiPreview?.type || selectedList[0]?.item.resource.type || ''
    if (!activeRequest && !resolvedType) return ui.toast('error', '등록 유형을 선택하거나 AI 분석을 실행해 주세요')

    if (mode !== 'request_only' && !overrideNote.trim()) {
      const preViolations: { code: string; message: string }[] = []
      const seen = new Set<string>()
      for (const s of selectedList) {
        for (const v of s.item.violations) {
          const key = `${v.code}:${s.item.resource.id}`
          if (!seen.has(key)) { seen.add(key); preViolations.push({ code: v.code, message: `[${s.item.resource.description}] ${v.message}` }) }
        }
      }
      if (mode === 'draft' && selectedList.length > 1) {
        preViolations.push({ code: 'REQUEST_DRAFTED', message: `한 요청에 초안 ${selectedList.length}건을 동시에 올립니다 (예외 사유가 기록됩니다)` })
      }
      if (summary && summary.month_count + selectedList.length > summary.max_monthly_allocations && !preViolations.some(v => v.code === 'MONTH_LIMIT')) {
        preViolations.push({ code: 'MONTH_LIMIT', message: `${summary.month} 월 최대 ${summary.max_monthly_allocations}건을 초과합니다 (현재 ${summary.month_count}건 + 신규 ${selectedList.length}건)` })
      }
      if (preViolations.length > 0) {
        const who = summary?.person.name ?? newPerson.name.trim()
        setPendingOverride({
          title: `${who}님 ← ${selectedList.map(s => `${s.item.resource.description} ×${s.qty}`).join(', ')}`,
          violations: preViolations,
          run: async (note) => { setPendingOverride(null); await executeWorkflow(mode, note) },
        })
        return
      }
    }

    setSubmitting(true)
    try {
      let req: PersonCardData
      if (activeRequest) {
        req = activeRequest
      } else {
        const payload: any = {
          ...(personId !== null ? { person_id: personId } : {
            person: {
              name: newPerson.name.trim(), gender: newPerson.gender, protection_class: newPerson.protection_class,
              district: newPerson.district.trim(), birth_date: newPerson.birth_date || null,
              phone: newPerson.phone.trim(), household_note: newPerson.household_note.trim(),
            },
          }),
          type: resolvedType, category: category || null, detail: detail.trim(),
        }
        if (aiPreview) {
          payload.ai_preview = {
            source: aiPreview.source, needs: aiPreview.needs, urgency: aiPreview.urgency,
            tags: aiPreview.tags, summary: aiPreview.summary, confidence: aiPreview.confidence,
          }
        }
        req = await api.post<PersonCardData>('/api/requests', payload)
        if (personId === null) { setPersonId(req.person_id); setPersonMode('lookup') }
      }

      const createdAllocs: AllocationData[] = []
      const conflicts: string[] = []
      if (mode !== 'request_only') {
        for (const sel of selectedList) {
          try {
            const draft = await api.post<AllocationData>('/api/allocations/drafts', {
              request_id: req.id, resource_id: sel.item.resource.id, qty: sel.qty,
              rule_override_note: overrideNote, month: ui.month,
            })
            if (mode === 'confirm') {
              const cm = await api.post<{ confirmed: number[]; conflicts: { draft_id: number; problems: { message: string }[] }[] }>(
                '/api/allocations/commit', { draft_ids: [draft.id], month: ui.month, expected_versions: { [sel.item.resource.id]: sel.item.resource.version } })
              if (cm.confirmed.includes(draft.id)) createdAllocs.push({ ...draft, status: 'confirmed' })
              else {
                conflicts.push(`${sel.item.resource.description}: ${cm.conflicts.flatMap(c => c.problems.map(p => p.message)).join(', ') || '확정 충돌'}`)
                createdAllocs.push(draft)
              }
            } else {
              createdAllocs.push(draft)
            }
          } catch (err) {
            if (err instanceof ApiError && err.isOverride && !overrideNote.trim()) {
              setActiveRequestId(req.id)
              setPendingOverride({
                title: `${req.name}님 ← ${sel.item.resource.description} ×${sel.qty}`,
                violations: err.violations,
                run: async (note) => { setPendingOverride(null); await executeWorkflow(mode, note) },
              })
              await invalidateAll()
              return
            }
            conflicts.push(`${sel.item.resource.description}: ${(err as Error).message}`)
          }
        }
      }

      let finalReq = req
      try {
        const sum = await api.get<PersonSummary>(`/api/persons/${req.person_id}/summary?month=${ui.month}`)
        const found = sum.open_requests.find(r => r.id === req.id)
        if (found) finalReq = found
        else if (mode === 'confirm' && createdAllocs.some(a => a.status === 'confirmed')) finalReq = { ...req, status: 'fulfilled' }
      } catch { /* 무시 */ }

      setCompleted({ personId: req.person_id, personName: req.name, request: finalReq, mode, allocations: createdAllocs, conflicts })
      if (mode === 'request_only') ui.toast('ok', `${req.name}님의 요청(#${req.id})을 등록했습니다`)
      else if (mode === 'draft') ui.toast('ok', `초안 ${createdAllocs.length}건을 매칭 보드에 올렸습니다`)
      else {
        const confCount = createdAllocs.filter(a => a.status === 'confirmed').length
        if (confCount > 0) ui.toast('ok', `${req.name}님에게 자원 ${confCount}건을 즉시 확정했습니다`)
      }
      conflicts.forEach(m => ui.toast('error', m))
      setSelectedMap(new Map()); setDetail(''); setDebouncedDetail(''); setAiPreview(null); setAiStale(false); setCategory(''); setActiveRequestId(null)
      await invalidateAll()
    } catch (e: any) { ui.toast('error', e.message) } finally { setSubmitting(false) }
  }

  const markDelivered = async (allocId: number) => {
    setDeliveringId(allocId)
    try {
      const updated = await api.post<AllocationData>(`/api/allocations/${allocId}/deliver`)
      setCompleted(prev => prev ? { ...prev, allocations: prev.allocations.map(a => a.id === allocId ? { ...a, status: updated.status } : a) } : prev)
      ui.toast('ok', '현장 배부완료 처리했습니다')
      await invalidateAll()
    } catch (e: any) { ui.toast('error', e.message) } finally { setDeliveringId(null) }
  }

  const personLabel = summary
    ? `${summary.person.name}${summary.person.gender ? `(${summary.person.gender})` : ''} (${summary.person.protection_class}${summary.person.district ? ` · ${summary.person.district}` : ''})`
    : newPerson.name.trim()
      ? `신규: ${newPerson.name.trim()}${newPerson.gender ? `(${newPerson.gender})` : ''} (${newPerson.protection_class}${newPerson.district ? ` · ${newPerson.district}` : ''})`
      : '대상자 미선택'

  return (
    <div className="space-y-4 pb-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-extrabold tracking-tight">
            <Icon as={ClipboardPen} size={22} style={{ color: 'var(--sage)' }} />
            지원 상담 · AI 자원 매칭
          </h1>
          <p className="mt-0.5 text-sm" style={{ color: 'var(--muted)' }}>
            방문·전화 민원인을 조회하거나 신규 등록한 뒤, AI 분석의 도움으로 보유 자원을 즉시 매칭·확정하세요.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ol className="hidden items-center gap-1.5 text-xs font-semibold sm:flex" aria-label="진행 단계">
            <li className="chip" style={hasPerson ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' } : undefined}>
              {hasPerson ? <Icon as={Check} size={12} /> : '①'} 대상자
            </li>
            <Icon as={ArrowRight} size={12} style={{ color: 'var(--muted)' }} />
            <li className="chip" style={hasRequest ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' } : undefined}>
              {hasRequest ? <Icon as={Check} size={12} /> : '②'} 요청·AI분석
            </li>
            <Icon as={ArrowRight} size={12} style={{ color: 'var(--muted)' }} />
            <li className="chip" style={selectedList.length > 0 ? { background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' } : undefined}>
              {selectedList.length > 0 ? <Icon as={Check} size={12} /> : '③'} 자원 매칭{selectedList.length > 0 ? ` (${selectedList.length})` : ''}
            </li>
          </ol>
          <button type="button" className="btn btn-sm" onClick={resetAll} title="입력 내용을 모두 비우고 새 민원을 접수합니다">
            <Icon as={RotateCcw} size={14} />새 민원
          </button>
        </div>
      </div>

      {completed && (
        <IntakeCompletedBanner completed={completed} deliveringId={deliveringId}
          onDeliver={markDelivered} onClose={() => setCompleted(null)}
          onMatchJustCreated={() => { setPersonId(completed.personId); setPersonMode('lookup'); setActiveRequestId(completed.request.id); setCompleted(null) }}
          onGoBoard={() => ui.set({ page: 'board', focusRequest: completed.request.status === 'fulfilled' ? null : completed.request.id, selectedResource: null, filterType: '', filterProtection: '', filterTag: '', filterText: '' })}
          onAddAnotherRequest={resetRequestOnly} onResetAll={resetAll} />
      )}

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(21rem,25rem)_minmax(0,1fr)] xl:grid-cols-[26rem_minmax(0,1fr)]">
        <div className="space-y-4">
          <PersonPanel mode={personMode} onModeChange={setPersonMode} personId={personId}
            onSelectPerson={p => { setPersonId(p.id); setActiveRequestId(null); setSelectedMap(new Map()); setCompleted(null) }}
            onClearPerson={() => { setPersonId(null); setActiveRequestId(null); setSelectedMap(new Map()) }}
            summary={summary} summaryLoading={summaryQ.isLoading} newPerson={newPerson}
            onChangeNewPerson={patch => setNewPerson(s => ({ ...s, ...patch }))}
            activeRequestId={activeRequestId} onSelectExistingRequest={reqId => { setActiveRequestId(reqId); setSelectedMap(new Map()) }} />

          <RequestComposer activeRequest={activeRequest}
            onClearActiveRequest={() => { setActiveRequestId(null); setSelectedMap(new Map()) }}
            detail={detail} onDetailChange={v => { setDetail(v); if (aiPreview) setAiStale(true) }}
            reqType={reqType} onTypeChange={t => { setReqType(t); setCategory('') }}
            category={category} onCategoryChange={setCategory}
            analyzing={analyzing} onAnalyze={analyze} aiPreview={aiPreview} aiStale={aiStale}
            onApplyAiType={(t, c) => { setReqType(t); setCategory(c) }} />
        </div>

        <div className="space-y-4">
          <ResourceMatcher preview={previewQ.data} previewLoading={previewQ.isLoading} activeRequest={activeRequest}
            hasPerson={hasPerson} hasTypeFilter={hasTypeFilter} strategy={ui.strategy}
            onStrategyChange={v => ui.set({ strategy: v })} selectedMap={selectedMap}
            onToggleSelect={toggleSelectResource} onChangeQty={changeResourceQty} />

          <IntakeDock personLabel={personLabel}
            typeLabel={activeRequest ? `기존 요청 #${activeRequest.id}` : reqType ? getType(reqType).short : '유형 미선택'}
            hasType={Boolean(reqType || activeRequest)} activeRequest={activeRequest}
            selectedList={selectedList} selectedTotalAmount={selectedTotalAmount}
            submitting={submitting} canSubmit={hasPerson && (activeRequest !== null || detail.trim().length > 0)}
            onExecute={mode => executeWorkflow(mode)} />
        </div>
      </div>

      {pendingOverride && (
        <OverrideDialog title={pendingOverride.title} violations={pendingOverride.violations}
          onCancel={() => setPendingOverride(null)} onConfirm={note => pendingOverride.run(note)} />
      )}
    </div>
  )
}
