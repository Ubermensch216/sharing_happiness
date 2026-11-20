import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, won } from '../../api'
import { useUi } from '../../store'
import { useTypeMeta } from '../../lib/useCodes'
import type {
  AllocationData, MatchPreviewItem, MatchPreviewResponse, PersonCardData, PersonSummary, RequestAiPreview, TypeCode,
} from '../../types'
import { Field, TypeChip } from '../../components/ui'
import {
  ArrowRight, Check, ClipboardCheck, ClipboardPen, Columns3, Icon, Plus, RotateCcw, Sparkles, TriangleAlert, Truck, Zap,
} from '../../components/icons'
import { OverrideDialog } from '../board/OverrideDialog'
import { PersonPanel, type NewPersonDraft } from './PersonPanel'
import { ResourceMatcher, type SelectedResource } from './ResourceMatcher'

const EMPTY_PERSON: NewPersonDraft = {
  name: '', protection_class: '일반', district: '', birth_date: '', phone: '', household_note: '',
}

const REQ_STATUS_LABEL: Record<string, string> = {
  open: '대기', matched: '매칭됨', fulfilled: '해결', closed: '종료',
}

interface CompletedState {
  personId: number
  personName: string
  request: PersonCardData
  mode: 'request_only' | 'draft' | 'confirm'
  allocations: AllocationData[]
  conflicts: string[]
}

interface PendingOverride {
  title: string
  violations: { code: string; message: string }[]
  run: (note: string) => Promise<void>
}

export default function IntakePage() {
  const ui = useUi()
  const qc = useQueryClient()
  const { codes, types: allTypes, getType } = useTypeMeta()

  // 1단계: 대상자 상태
  const [personMode, setPersonMode] = useState<'lookup' | 'new'>('lookup')
  const [personId, setPersonId] = useState<number | null>(null)
  const [newPerson, setNewPerson] = useState<NewPersonDraft>(EMPTY_PERSON)

  // 2단계: 요청 & AI 분석 상태
  const [activeRequestId, setActiveRequestId] = useState<number | null>(null)
  const [reqType, setReqType] = useState<TypeCode>('MF')
  const [category, setCategory] = useState('')
  const [detail, setDetail] = useState('')
  const [aiPreview, setAiPreview] = useState<RequestAiPreview | null>(null)
  const [aiStale, setAiStale] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)

  // 3단계: 보유 자원 매칭 & 실행 상태
  const [selectedMap, setSelectedMap] = useState<Map<number, SelectedResource>>(new Map())
  const [submitting, setSubmitting] = useState(false)
  const [pendingOverride, setPendingOverride] = useState<PendingOverride | null>(null)
  const [completed, setCompleted] = useState<CompletedState | null>(null)
  const [deliveringId, setDeliveringId] = useState<number | null>(null)

  // 다른 화면(예: 등록/관리 > 대상자 목록)에서 대상자를 지정해 넘어온 경우 자동 선택
  useEffect(() => {
    if (!ui.intakePerson) return
    setPersonMode('lookup')
    setPersonId(ui.intakePerson.id)
    setActiveRequestId(null)
    setSelectedMap(new Map())
    setCompleted(null)
    ui.set({ intakePerson: null })
  }, [ui.intakePerson, ui])

  // 기존 대상자 360도 요약 조회
  const summaryQ = useQuery({
    queryKey: ['person-summary', personId, ui.month],
    enabled: personId !== null,
    queryFn: () => api.get<PersonSummary>(`/api/persons/${personId}/summary?month=${ui.month}`),
  })
  const summary = summaryQ.data

  const activeRequest = useMemo(() => {
    if (!activeRequestId || !summary) return null
    return summary.open_requests.find(r => r.id === activeRequestId) ?? null
  }, [activeRequestId, summary])

  // 보유 자원 실시간 매칭 미리보기
  const previewBody = useMemo(() => {
    if (activeRequestId) {
      return { request_id: activeRequestId, month: ui.month, strategy: ui.strategy }
    }
    return {
      person_id: personId,
      protection_class: newPerson.protection_class,
      district: newPerson.district,
      type: reqType,
      category: category || null,
      detail: detail.trim(),
      ai_needs: aiPreview?.needs ?? [],
      ai_urgency: aiPreview?.urgency ?? null,
      ai_tags: aiPreview?.tags ?? [],
      month: ui.month,
      strategy: ui.strategy,
    }
  }, [
    activeRequestId, ui.month, ui.strategy, personId,
    newPerson.protection_class, newPerson.district, reqType, category, detail, aiPreview,
  ])

  const previewQ = useQuery({
    queryKey: ['match-preview', previewBody],
    queryFn: () => api.post<MatchPreviewResponse>('/api/match/preview', previewBody),
    placeholderData: prev => prev,
  })

  // 미리보기 갱신 시 선택된 자원들의 최신 정보(점수·재고·위반 여부) 동기화
  useEffect(() => {
    if (!previewQ.data) return
    const byId = new Map(previewQ.data.items.map(it => [it.resource.id, it]))
    setSelectedMap(prev => {
      if (prev.size === 0) return prev
      const next = new Map<number, SelectedResource>()
      let changed = false
      prev.forEach((sel, id) => {
        const fresh = byId.get(id)
        if (!fresh || fresh.resource.qty_free <= 0 || fresh.resource.expired) {
          changed = true
          return
        }
        const qty = Math.min(sel.qty, fresh.resource.qty_free)
        if (fresh !== sel.item || qty !== sel.qty) changed = true
        next.set(id, { item: fresh, qty })
      })
      return changed ? next : prev
    })
  }, [previewQ.data])

  const selectedList = useMemo(() => Array.from(selectedMap.values()), [selectedMap])
  const selectedTotalAmount = useMemo(
    () => selectedList.reduce((acc, s) => acc + s.item.resource.unit_price * s.qty, 0),
    [selectedList],
  )

  const hasPerson = personId !== null || newPerson.name.trim().length > 0
  const hasRequest = activeRequest !== null || detail.trim().length > 0

  // ---------- 핸들러 ----------
  const invalidateAll = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ['board'] }),
      qc.invalidateQueries({ queryKey: ['manage'] }),
      qc.invalidateQueries({ queryKey: ['dashboard'] }),
      qc.invalidateQueries({ queryKey: ['review'] }),
      qc.invalidateQueries({ queryKey: ['person-summary'] }),
      qc.invalidateQueries({ queryKey: ['match-preview'] }),
    ])
  }

  const resetAll = () => {
    setPersonMode('lookup')
    setPersonId(null)
    setNewPerson(EMPTY_PERSON)
    setActiveRequestId(null)
    setReqType('MF')
    setCategory('')
    setDetail('')
    setAiPreview(null)
    setAiStale(false)
    setSelectedMap(new Map())
    setCompleted(null)
  }

  const resetRequestOnly = () => {
    setActiveRequestId(null)
    setCategory('')
    setDetail('')
    setAiPreview(null)
    setAiStale(false)
    setSelectedMap(new Map())
    setCompleted(null)
  }

  const analyze = async () => {
    if (!detail.trim()) return ui.toast('error', '요청 내용을 먼저 입력하세요')
    setAnalyzing(true)
    try {
      const p = await api.post<RequestAiPreview>('/api/ai/parse/request', { text: detail.trim(), type_hint: reqType })
      setAiPreview(p)
      setAiStale(false)
      if (p.type === reqType && p.category) {
        setCategory(p.category)
      } else if (p.type && p.type !== reqType) {
        // 기본값이었고 사용자가 세부 분류를 고르지 않았으면 바로 AI 판정 유형을 안내
        ui.toast('info', `AI 분석 완료: ${getType(p.type).name} 유형으로 판정되었습니다`)
      } else {
        ui.toast('ok', 'AI 분석을 완료하고 추천 자원을 갱신했습니다')
      }
    } catch (e: any) {
      ui.toast('error', e.message)
    } finally {
      setAnalyzing(false)
    }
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
      const clamped = Math.max(1, Math.min(cur.item.resource.qty_free, qty))
      const next = new Map(prev)
      next.set(resourceId, { ...cur, qty: clamped })
      return next
    })
  }

  /** 원스톱 실행: 요청만 등록 / 요청+초안 배정 / 요청+즉시 확정 */
  const executeWorkflow = async (mode: 'request_only' | 'draft' | 'confirm', overrideNote = '') => {
    if (!hasPerson) return ui.toast('error', '대상자를 먼저 조회하거나 신규 등록 정보를 입력하세요')
    if (!activeRequest && !detail.trim()) return ui.toast('error', '요청 내용을 입력하세요')
    if (mode !== 'request_only' && selectedList.length === 0) {
      return ui.toast('error', '배정할 보유 자원을 하나 이상 선택하세요')
    }

    // 예외 사유가 필요한 자원이 포함되어 있고 아직 사유를 받지 않았으면 다이얼로그 먼저 표시
    if (mode !== 'request_only' && !overrideNote.trim()) {
      const preViolations: { code: string; message: string }[] = []
      const seen = new Set<string>()
      for (const s of selectedList) {
        for (const v of s.item.violations) {
          const key = `${v.code}:${s.item.resource.id}`
          if (!seen.has(key)) {
            seen.add(key)
            preViolations.push({ code: v.code, message: `[${s.item.resource.description}] ${v.message}` })
          }
        }
      }
      // 초안 모드에서 한 요청에 자원 2개 이상 선택 시 두 번째 초안에서 REQUEST_DRAFTED 예외가 필요함을 미리 안내
      if (mode === 'draft' && selectedList.length > 1) {
        preViolations.push({
          code: 'REQUEST_DRAFTED',
          message: `한 요청에 초안 ${selectedList.length}건을 동시에 올립니다 (예외 사유가 기록됩니다)`,
        })
      }
      // 월 최대 한도 초과 예정 안내 (기존 대상자)
      if (summary && summary.month_count + selectedList.length > summary.max_monthly_allocations) {
        const alreadyListed = preViolations.some(v => v.code === 'MONTH_LIMIT')
        if (!alreadyListed) {
          preViolations.push({
            code: 'MONTH_LIMIT',
            message: `${summary.month} 월 최대 ${summary.max_monthly_allocations}건을 초과합니다 (현재 ${summary.month_count}건 + 신규 ${selectedList.length}건)`,
          })
        }
      }
      if (preViolations.length > 0) {
        const who = summary?.person.name ?? newPerson.name.trim()
        setPendingOverride({
          title: `${who}님 ← ${selectedList.map(s => `${s.item.resource.description} ×${s.qty}`).join(', ')}`,
          violations: preViolations,
          run: async (note) => {
            setPendingOverride(null)
            await executeWorkflow(mode, note)
          },
        })
        return
      }
    }

    setSubmitting(true)
    try {
      // 1) 요청 확보 (기존 열린 요청 사용 또는 신규 요청 생성)
      let req: PersonCardData
      if (activeRequest) {
        req = activeRequest
      } else {
        const payload: any = {
          ...(personId !== null
            ? { person_id: personId }
            : {
                person: {
                  name: newPerson.name.trim(),
                  protection_class: newPerson.protection_class,
                  district: newPerson.district.trim(),
                  birth_date: newPerson.birth_date || null,
                  phone: newPerson.phone.trim(),
                  household_note: newPerson.household_note.trim(),
                },
              }),
          type: reqType,
          category: category || null,
          detail: detail.trim(),
        }
        if (aiPreview) {
          payload.ai_preview = {
            source: aiPreview.source,
            needs: aiPreview.needs,
            urgency: aiPreview.urgency,
            tags: aiPreview.tags,
            summary: aiPreview.summary,
            confidence: aiPreview.confidence,
          }
        }
        req = await api.post<PersonCardData>('/api/requests', payload)
        // 신규 대상자였다면 생성된 person_id로 전환해 이력이 즉시 연결되게 한다
        if (personId === null) {
          setPersonId(req.person_id)
          setPersonMode('lookup')
        }
      }

      const createdAllocs: AllocationData[] = []
      const conflicts: string[] = []

      // 2) 선택된 보유 자원 배정 (초안 또는 즉시 확정)
      if (mode !== 'request_only') {
        for (const sel of selectedList) {
          try {
            const draft = await api.post<AllocationData>('/api/allocations/drafts', {
              request_id: req.id,
              resource_id: sel.item.resource.id,
              qty: sel.qty,
              rule_override_note: overrideNote,
              month: ui.month,
            })
            if (mode === 'confirm') {
              const cm = await api.post<{
                confirmed: number[]
                conflicts: { draft_id: number; problems: { message: string }[] }[]
              }>('/api/allocations/commit', {
                draft_ids: [draft.id],
                month: ui.month,
                expected_versions: { [sel.item.resource.id]: sel.item.resource.version },
              })
              if (cm.confirmed.includes(draft.id)) {
                createdAllocs.push({ ...draft, status: 'confirmed' })
              } else {
                const msg = cm.conflicts.flatMap(c => c.problems.map(p => p.message)).join(', ') || '확정 충돌'
                conflicts.push(`${sel.item.resource.description}: ${msg}`)
                createdAllocs.push(draft)
              }
            } else {
              createdAllocs.push(draft)
            }
          } catch (err) {
            if (err instanceof ApiError && err.isOverride && !overrideNote.trim()) {
              // 요청은 이미 만들어졌을 수 있으므로 기존 요청 모드로 전환 후 예외 사유 재요청
              setActiveRequestId(req.id)
              setPendingOverride({
                title: `${req.name}님 ← ${sel.item.resource.description} ×${sel.qty}`,
                violations: err.violations,
                run: async (note) => {
                  setPendingOverride(null)
                  await executeWorkflow(mode, note)
                },
              })
              await invalidateAll()
              return
            }
            conflicts.push(`${sel.item.resource.description}: ${(err as Error).message}`)
          }
        }
      }

      // 완료 후 최신 요청 상태 반영
      let finalReq = req
      try {
        const sum = await api.get<PersonSummary>(`/api/persons/${req.person_id}/summary?month=${ui.month}`)
        const found = sum.open_requests.find(r => r.id === req.id)
        if (found) finalReq = found
        else if (mode === 'confirm' && createdAllocs.some(a => a.status === 'confirmed')) {
          finalReq = { ...req, status: 'fulfilled' }
        }
      } catch { /* 무시 */ }

      setCompleted({
        personId: req.person_id,
        personName: req.name,
        request: finalReq,
        mode,
        allocations: createdAllocs,
        conflicts,
      })

      if (mode === 'request_only') {
        ui.toast('ok', `${req.name}님의 요청(#${req.id})을 등록했습니다`)
      } else if (mode === 'draft') {
        ui.toast('ok', `초안 ${createdAllocs.length}건을 매칭 보드에 올렸습니다`)
      } else {
        const confCount = createdAllocs.filter(a => a.status === 'confirmed').length
        if (confCount > 0) ui.toast('ok', `${req.name}님에게 자원 ${confCount}건을 즉시 확정했습니다`)
      }
      conflicts.forEach(m => ui.toast('error', m))

      setSelectedMap(new Map())
      setDetail('')
      setAiPreview(null)
      setAiStale(false)
      setCategory('')
      setActiveRequestId(null)
      await invalidateAll()
    } catch (e: any) {
      ui.toast('error', e.message)
    } finally {
      setSubmitting(false)
    }
  }

  const markDelivered = async (allocId: number) => {
    setDeliveringId(allocId)
    try {
      const updated = await api.post<AllocationData>(`/api/allocations/${allocId}/deliver`)
      setCompleted(prev => prev ? {
        ...prev,
        allocations: prev.allocations.map(a => a.id === allocId ? { ...a, status: updated.status } : a),
      } : prev)
      ui.toast('ok', '현장 배부완료 처리했습니다')
      await invalidateAll()
    } catch (e: any) {
      ui.toast('error', e.message)
    } finally {
      setDeliveringId(null)
    }
  }

  const catOptions = codes?.categories[reqType] ?? []
  const personLabel = summary
    ? `${summary.person.name} (${summary.person.protection_class}${summary.person.district ? ` · ${summary.person.district}` : ''})`
    : newPerson.name.trim()
      ? `신규: ${newPerson.name.trim()} (${newPerson.protection_class}${newPerson.district ? ` · ${newPerson.district}` : ''})`
      : '대상자 미선택'

  return (
    <div className="space-y-4 pb-6">
      {/* 상단 워크플로 헤더 + 3단계 진행 표시 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-extrabold tracking-tight">
            <Icon as={ClipboardPen} size={22} style={{ color: 'var(--sage)' }} />
            요청 등록 · AI 자원 매칭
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

      {/* 처리 완료 결과 카드 (창구 현장 배부완료 / 보드 이동 / 연속 접수) */}
      {completed && (
        <section className="appear card p-4" aria-live="polite"
          style={{ background: 'var(--sage-soft)', borderColor: 'color-mix(in srgb, var(--sage) 55%, var(--line))' }}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Icon as={ClipboardCheck} size={20} style={{ color: 'var(--sage)' }} />
                <h2 className="text-base font-extrabold">
                  {completed.mode === 'request_only' && `${completed.personName}님의 지원 요청이 등록되었습니다`}
                  {completed.mode === 'draft' && `${completed.personName}님의 요청에 초안 ${completed.allocations.length}건을 배정했습니다`}
                  {completed.mode === 'confirm' && `${completed.personName}님 지원 배정이 즉시 확정되었습니다`}
                </h2>
                <span className="chip" style={{ background: 'var(--surface)' }}>
                  요청 #{completed.request.id} · {REQ_STATUS_LABEL[completed.request.status] ?? completed.request.status}
                </span>
              </div>
              <p className="text-xs" style={{ color: 'var(--muted)' }}>
                {completed.mode === 'request_only'
                  ? '지금 바로 보유 자원을 매칭하거나, 매칭 보드에서 다른 대상자와 함께 일괄 배분할 수 있습니다.'
                  : completed.mode === 'draft'
                    ? '매칭 보드 우측 트레이에서 최종 확인 후 확정할 수 있습니다.'
                    : '재고와 수혜 이력이 즉시 반영되었습니다. 창구에서 물품을 바로 전달했다면 아래에서 배부완료 처리하세요.'}
              </p>
            </div>
            <button type="button" className="btn btn-sm" onClick={() => setCompleted(null)}>닫기</button>
          </div>

          {completed.allocations.length > 0 && (
            <ul className="mt-3 space-y-1.5">
              {completed.allocations.map(a => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-sm"
                  style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
                  <div className="flex flex-wrap items-center gap-2">
                    <TypeChip type={a.type} />
                    <b>{a.description}</b>
                    <span>×{a.qty}</span>
                    {a.amount > 0 && <span className="text-xs" style={{ color: 'var(--muted)' }}>({won(a.amount)})</span>}
                    {a.score !== null && <span className="chip">{Math.round(a.score)}점</span>}
                  </div>
                  <div className="flex items-center gap-2">
                    {a.status === 'confirmed' ? (
                      <button type="button" className="btn btn-sm btn-sage !min-h-8 text-xs"
                        disabled={deliveringId === a.id} onClick={() => markDelivered(a.id)}>
                        <Icon as={Truck} size={14} />{deliveringId === a.id ? '처리 중…' : '현장 배부완료 처리'}
                      </button>
                    ) : a.status === 'delivered' ? (
                      <span className="chip" style={{ background: 'var(--sage)', color: '#fff', borderColor: 'transparent' }}>
                        <Icon as={Check} size={12} />배부완료
                      </span>
                    ) : (
                      <span className="chip">초안(보드 대기)</span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {completed.conflicts.length > 0 && (
            <div className="mt-2 rounded-lg p-2 text-xs font-semibold" style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
              {completed.conflicts.map((c, i) => <div key={i}><Icon as={TriangleAlert} size={13} /> {c}</div>)}
            </div>
          )}

          <div className="mt-3 flex flex-wrap gap-2">
            {completed.mode === 'request_only' && (
              <button type="button" className="btn btn-sm btn-sage"
                onClick={() => {
                  setPersonId(completed.personId)
                  setPersonMode('lookup')
                  setActiveRequestId(completed.request.id)
                  setCompleted(null)
                }}>
                <Icon as={Sparkles} size={14} />방금 등록한 요청에 자원 매칭하기
              </button>
            )}
            <button type="button" className="btn btn-sm"
              onClick={() => ui.set({
                page: 'board',
                focusRequest: completed.request.status === 'fulfilled' ? null : completed.request.id,
                selectedResource: null,
                filterType: '', filterProtection: '', filterTag: '', filterText: '',
              })}>
              <Icon as={Columns3} size={14} />매칭 보드에서 보기
            </button>
            <button type="button" className="btn btn-sm" onClick={resetRequestOnly}>
              <Icon as={Plus} size={14} />{completed.personName}님 추가 요청
            </button>
            <button type="button" className="btn btn-sm btn-primary" onClick={resetAll}>
              <Icon as={RotateCcw} size={14} />다음 민원인 접수
            </button>
          </div>
        </section>
      )}

      {/* 메인 2단 워크벤치 */}
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(22rem,28rem)_minmax(0,1fr)] xl:grid-cols-[29rem_minmax(0,1fr)]">
        {/* 좌측: ① 대상자 조회/등록 + ② 요청 내용 & AI 분석 */}
        <div className="space-y-4">
          <PersonPanel
            mode={personMode}
            onModeChange={setPersonMode}
            personId={personId}
            onSelectPerson={p => {
              setPersonId(p.id)
              setActiveRequestId(null)
              setSelectedMap(new Map())
              setCompleted(null)
            }}
            onClearPerson={() => {
              setPersonId(null)
              setActiveRequestId(null)
              setSelectedMap(new Map())
            }}
            summary={summary}
            summaryLoading={summaryQ.isLoading}
            newPerson={newPerson}
            onChangeNewPerson={patch => setNewPerson(s => ({ ...s, ...patch }))}
            activeRequestId={activeRequestId}
            onSelectExistingRequest={reqId => {
              setActiveRequestId(reqId)
              setSelectedMap(new Map())
            }}
          />

          {/* 2단계: 지원 요청 내용 & AI 분석 */}
          <section className="card space-y-3 p-4" aria-label="2단계: 지원 요청 내용 입력 및 AI 분석">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-base font-bold">
                <span className="grid h-6 w-6 place-items-center rounded-full text-xs font-extrabold"
                  style={{ background: hasRequest ? 'var(--sage)' : 'var(--surface-2)', color: hasRequest ? '#fff' : 'var(--text)' }}>
                  {hasRequest ? <Icon as={Check} size={13} /> : '2'}
                </span>
                {activeRequest ? `기존 요청 #${activeRequest.id} 매칭 중` : '어떤 도움이 필요한가요?'}
              </h2>
              {activeRequest && (
                <button type="button" className="btn btn-sm !min-h-8 text-xs"
                  onClick={() => { setActiveRequestId(null); setSelectedMap(new Map()) }}>
                  + 새 요청 작성
                </button>
              )}
            </div>

            {activeRequest ? (
              <div className="space-y-2 rounded-xl p-3" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
                <div className="flex flex-wrap items-center gap-1.5">
                  <TypeChip type={activeRequest.type} />
                  {activeRequest.ai_needs.filter(n => n.type !== activeRequest.type).map((n, i) => <TypeChip key={i} type={n.type} />)}
                  <span className="chip">{activeRequest.wait_days}일 대기</span>
                  <span className="chip">{REQ_STATUS_LABEL[activeRequest.status] ?? activeRequest.status}</span>
                </div>
                <p className="text-sm leading-relaxed">{activeRequest.detail || '(요청 내용 없음)'}</p>
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  오른쪽 보유 자원 목록에서 이 요청에 배정할 자원을 선택해 바로 초안 배정 또는 즉시 확정할 수 있습니다.
                </p>
              </div>
            ) : (
              <>
                <Field label="요청 내용 (상담 내용 자유 문장)"
                  hint="구체적 상황(가구 형태, 긴급 사유, 필요한 품목)을 적으면 AI가 복합 욕구와 긴급도를 정확히 추출합니다">
                  <textarea
                    className="input"
                    rows={4}
                    value={detail}
                    onChange={e => {
                      setDetail(e.target.value)
                      if (aiPreview) setAiStale(true)
                    }}
                    placeholder="예: 혼자 사시는 80대 어르신인데 보일러가 고장 나 난방비도 없고 쌀도 떨어졌어요"
                  />
                </Field>

                <div className="grid grid-cols-2 gap-2">
                  <Field label="등록 유형">
                    <select className="input" value={reqType} onChange={e => { setReqType(e.target.value as TypeCode); setCategory('') }}>
                      {allTypes.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}
                    </select>
                  </Field>
                  <Field label="세부분류">
                    <select className="input" value={category} onChange={e => setCategory(e.target.value)} aria-label="세부분류">
                      <option value="">(자동: 기타)</option>
                      {catOptions.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}
                    </select>
                  </Field>
                </div>

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <button type="button" className="btn btn-sage flex-1" onClick={analyze} disabled={analyzing || !detail.trim()}>
                    <Icon as={Sparkles} size={16} />
                    {analyzing ? 'AI가 요청을 분석하는 중…' : aiPreview ? 'AI로 다시 분석' : 'AI로 분석 & 맞춤 자원 찾기'}
                  </button>
                </div>
                {aiStale && (
                  <p className="text-xs" style={{ color: 'var(--muted)' }}>
                    요청 내용이 수정되었습니다. [AI로 다시 분석]을 누르면 추천 자원에 최신 내용이 반영됩니다.
                  </p>
                )}
              </>
            )}
          </section>
        </div>

        {/* 우측: AI 분석 인사이트 + 보유 자원 실시간 매칭 추천 + 하단 고정 실행 바 */}
        <div className="space-y-4">
          <ResourceMatcher
            preview={previewQ.data}
            previewLoading={previewQ.isLoading}
            aiPreview={aiPreview}
            activeRequest={activeRequest}
            selectedType={reqType}
            onApplyAiType={(t, c) => { setReqType(t); setCategory(c || '') }}
            strategy={ui.strategy}
            onStrategyChange={v => ui.set({ strategy: v })}
            selectedMap={selectedMap}
            onToggleSelect={toggleSelectResource}
            onChangeQty={changeResourceQty}
          />

          {/* 하단 고정 원스톱 실행 바 */}
          <div className="intake-dock flex flex-wrap items-center justify-between gap-3 p-3.5" role="region" aria-label="요청 등록 및 자원 매칭 실행">
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="flex flex-wrap items-center gap-1.5 text-sm font-bold">
                <span className="truncate">{personLabel}</span>
                <span aria-hidden style={{ color: 'var(--muted)' }}>·</span>
                <span style={{ color: 'var(--sage)' }}>
                  {activeRequest ? `기존 요청 #${activeRequest.id}` : getType(reqType).short}
                </span>
              </div>
              <div className="truncate text-xs" style={{ color: 'var(--muted)' }}>
                {selectedList.length > 0 ? (
                  <>
                    선택 자원 <b>{selectedList.map(s => `${s.item.resource.description} ×${s.qty}`).join(', ')}</b>
                    {selectedTotalAmount > 0 && <> · 합계 <b>{won(selectedTotalAmount)}</b></>}
                  </>
                ) : activeRequest ? (
                  '위 보유 자원 목록에서 배정할 자원을 선택하세요.'
                ) : (
                  '자원을 선택하지 않으면 요청만 등록되며, 이후 매칭 보드에서 배분할 수 있습니다.'
                )}
              </div>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {selectedList.length === 0 ? (
                !activeRequest ? (
                  <button type="button" className="btn btn-primary"
                    disabled={submitting || !hasPerson || !detail.trim()}
                    onClick={() => executeWorkflow('request_only')}>
                    <Icon as={ClipboardPen} size={16} />
                    {submitting ? '등록 중…' : '요청만 등록'}
                  </button>
                ) : (
                  <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>자원을 선택해 주세요</span>
                )
              ) : (
                <>
                  <button type="button" className="btn"
                    disabled={submitting || !hasPerson || (!activeRequest && !detail.trim())}
                    onClick={() => executeWorkflow('draft')}
                    title="매칭 보드 트레이에 초안으로 올려 검토 후 확정합니다">
                    {submitting ? '처리 중…' : activeRequest ? '초안 배정' : '요청 등록 + 초안'}
                  </button>
                  <button type="button" className="btn btn-primary"
                    disabled={submitting || !hasPerson || (!activeRequest && !detail.trim())}
                    onClick={() => executeWorkflow('confirm')}
                    title="요청 등록과 동시에 자원 배정을 즉시 확정합니다">
                    <Icon as={Zap} size={16} />
                    {submitting ? '확정 중…' : activeRequest ? '즉시 배정 확정' : '요청 등록 + 즉시 확정'}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* 규칙 예외 배정 사유 다이얼로그 */}
      {pendingOverride && (
        <OverrideDialog
          title={pendingOverride.title}
          violations={pendingOverride.violations}
          onCancel={() => setPendingOverride(null)}
          onConfirm={note => pendingOverride.run(note)}
        />
      )}
    </div>
  )
}
