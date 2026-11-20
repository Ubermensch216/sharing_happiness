import { useMemo, useState } from 'react'
import { won } from '../../api'
import { colorVar, glow, resourceCode, VIOLATION_LABEL } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import type { MatchPreviewItem, MatchPreviewResponse, PersonCardData, RequestAiPreview, TypeCode } from '../../types'
import { Empty, TypeChip } from '../../components/ui'
import {
  Check, ChipView, Hourglass, Icon, Lock, Minus, Package, Plus, Search, Sparkles, TriangleAlert, TypeIcon,
} from '../../components/icons'
import { Gauge } from '../board/DeckCard'
import { Explain } from '../board/Explain'

type FilterMode = 'eligible' | 'overridable' | 'all'

export interface SelectedResource {
  item: MatchPreviewItem
  qty: number
}

const STRATEGIES: { label: string; value: number; title: string }[] = [
  { label: '긴급 우선', value: 0.15, title: '긴급도·취약도 가중치를 높입니다' },
  { label: '균형', value: 0.5, title: '설정에 지정된 기본 가중치를 사용합니다' },
  { label: '공평 분배', value: 0.85, title: '최근 수혜가 적은 분에게 우선 가중치를 줍니다' },
]

function UrgencyMeter({ value }: { value: number }) {
  const high = value >= 4
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-bold" aria-label={`긴급도 5점 만점에 ${value}점`}>
      <span style={{ color: high ? 'var(--danger)' : 'var(--muted)' }}>긴급도 {value}/5</span>
      <span className="inline-flex gap-0.5" aria-hidden="true">
        {[1, 2, 3, 4, 5].map(n => (
          <span key={n} className="h-2.5 w-2 rounded-sm"
            style={{ background: n <= value ? (high ? 'var(--accent)' : 'var(--sage)') : 'var(--line)' }} />
        ))}
      </span>
    </span>
  )
}

export function ResourceMatcher({
  preview,
  previewLoading,
  aiPreview,
  activeRequest,
  selectedType,
  onApplyAiType,
  strategy,
  onStrategyChange,
  selectedMap,
  onToggleSelect,
  onChangeQty,
}: {
  preview?: MatchPreviewResponse
  previewLoading: boolean
  aiPreview: RequestAiPreview | null
  activeRequest: PersonCardData | null
  selectedType: TypeCode
  onApplyAiType: (type: TypeCode, category: string) => void
  strategy: number
  onStrategyChange: (v: number) => void
  selectedMap: Map<number, SelectedResource>
  onToggleSelect: (item: MatchPreviewItem) => void
  onChangeQty: (resourceId: number, qty: number) => void
}) {
  const { codes, types: allTypes, getType } = useTypeMeta()
  const [filterMode, setFilterMode] = useState<FilterMode>('eligible')
  const [resSearch, setResSearch] = useState('')
  const [resTypeFilter, setResTypeFilter] = useState<TypeCode | ''>('')
  const [explainIds, setExplainIds] = useState<Record<number, boolean>>({})

  const items = preview?.items ?? []
  const eligCount = preview?.summary.eligible ?? 0
  const overCount = preview?.summary.overridable ?? 0
  const totalCount = preview?.summary.total ?? 0

  // 적격 자원이 0건인데 예외 가능 자원이 있으면 사용자가 바로 볼 수 있게 안내
  const effectiveMode: FilterMode = filterMode === 'eligible' && eligCount === 0 && totalCount > 0 && !resSearch && !resTypeFilter
    ? (overCount > 0 ? 'overridable' : 'all')
    : filterMode

  const filtered = useMemo(() => {
    const q = resSearch.trim().toLowerCase()
    return items.filter(it => {
      if (effectiveMode === 'eligible' && !it.eligible) return false
      if (effectiveMode === 'overridable' && !it.eligible && !it.overridable) return false
      if (resTypeFilter && it.resource.type !== resTypeFilter) return false
      if (q) {
        const r = it.resource
        const hay = `${resourceCode(r.id)} ${r.description} ${r.category_label} ${r.donor?.name ?? ''} ${r.donor?.district ?? ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [items, effectiveMode, resSearch, resTypeFilter])

  const needs = activeRequest ? activeRequest.ai_needs : (aiPreview?.needs ?? [])
  const urgency = activeRequest ? activeRequest.ai_urgency : (aiPreview?.urgency ?? null)
  const tags = activeRequest ? activeRequest.ai_tags : (aiPreview?.tags ?? [])
  const summaryText = activeRequest ? activeRequest.ai_summary : (aiPreview?.summary ?? '')
  const hasAnalysis = Boolean(aiPreview || (activeRequest && (activeRequest.ai_needs.length > 0 || activeRequest.ai_urgency)))
  const multiNeedTypes = Array.from(new Set(needs.map(n => n.type)))

  return (
    <div className="space-y-3">
      {/* AI 분석 인사이트 패널 */}
      <section className="card p-4" aria-label="AI 분석 결과" aria-live="polite">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-bold">
            <Icon as={Sparkles} size={17} style={{ color: 'var(--sage)' }} />
            AI 분석 인사이트
            {aiPreview && (
              <span className="chip" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>
                {aiPreview.source === 'llm' ? 'AI(Ollama)' : '규칙 분석'} · 신뢰도 {Math.round(aiPreview.confidence * 100)}%
              </span>
            )}
            {activeRequest && !aiPreview && (
              <span className="chip">기존 요청 #{activeRequest.id}</span>
            )}
          </h2>
          {urgency !== null && <UrgencyMeter value={urgency} />}
        </div>

        {hasAnalysis ? (
          <div className="mt-2.5 space-y-2">
            {summaryText && (
              <p className="rounded-lg px-3 py-2 text-sm font-medium" style={{ background: 'var(--surface-2)' }}>
                “{summaryText}”
              </p>
            )}
            <div className="flex flex-wrap items-center gap-1.5">
              {needs.map((n, i) => {
                const catLabel = codes?.categories[n.type]?.find(c => c.code === n.category)?.label ?? n.category
                return (
                  <span key={i} className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs"
                    style={{ background: 'var(--sage-soft)', color: 'var(--text)', border: '1px solid color-mix(in srgb, var(--sage) 40%, transparent)' }}>
                    <TypeIcon type={n.type} size={13} />
                    <b>{getType(n.type).short}</b>
                    {catLabel && <span style={{ color: 'var(--muted)' }}>· {catLabel}</span>}
                    {n.item && <span className="font-semibold" style={{ color: 'var(--sage)' }}>“{n.item}”</span>}
                  </span>
                )
              })}
              {tags.map(t => (
                <span key={t} className="chip">#{t}</span>
              ))}
            </div>

            {multiNeedTypes.length > 1 && (
              <p className="text-xs font-semibold" style={{ color: 'var(--sage)' }}>
                복합 욕구 {multiNeedTypes.length}개 유형({multiNeedTypes.map(t => getType(t).short).join(' · ')})이 감지되어 관련 보유 자원을 모두 추천합니다.
              </p>
            )}

            {aiPreview && aiPreview.type && aiPreview.type !== selectedType && !activeRequest && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs"
                style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
                <span>
                  <Icon as={TriangleAlert} size={13} /> AI가 판정한 주 유형(<b>{getType(aiPreview.type).name}</b>)이 현재 등록 유형(<b>{getType(selectedType).name}</b>)과 다릅니다.
                </span>
                <button type="button" className="btn btn-sm !min-h-7 !px-2.5 text-xs btn-primary"
                  onClick={() => onApplyAiType(aiPreview.type, aiPreview.category)}>
                  AI 제안 유형으로 변경
                </button>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--muted)' }}>
            현재 선택한 <b style={{ color: 'var(--text)' }}>{getType(selectedType).name}</b> 기준으로 보유 자원을 실시간 추천 중입니다.
            좌측에 상담 내용을 입력하고 <b style={{ color: 'var(--text)' }}>[AI로 분석]</b>을 누르면 복합 욕구·긴급도·취약 태그까지 자동 반영됩니다.
          </p>
        )}
      </section>

      {/* 보유 자원 실시간 매칭 추천 */}
      <section className="card space-y-3 p-4" aria-label="3단계: 보유 자원 매칭 추천">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="flex items-center gap-2 text-base font-bold">
              <span className="grid h-6 w-6 place-items-center rounded-full text-xs font-extrabold"
                style={{ background: selectedMap.size > 0 ? 'var(--sage)' : 'var(--surface-2)', color: selectedMap.size > 0 ? '#fff' : 'var(--text)' }}>
                {selectedMap.size > 0 ? <Icon as={Check} size={13} /> : '3'}
              </span>
              보유 자원 매칭 추천
            </h2>
            <span className="chip" style={{ background: eligCount > 0 ? 'var(--sage-soft)' : 'var(--surface-2)', color: eligCount > 0 ? 'var(--sage)' : 'var(--muted)', borderColor: 'transparent' }}>
              적격 {eligCount}건
            </span>
            {selectedMap.size > 0 && (
              <span className="chip" style={{ background: 'var(--accent)', color: 'var(--accent-fg)', borderColor: 'transparent' }}>
                선택 {selectedMap.size}건
              </span>
            )}
          </div>

          {/* 전략 빠른 전환 */}
          <div className="inline-flex items-center gap-1 rounded-xl p-0.5" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}
            role="group" aria-label="매칭 전략">
            {STRATEGIES.map(s => {
              const active = Math.abs(strategy - s.value) < 0.2
              return (
                <button key={s.label} type="button" title={s.title}
                  className="btn btn-sm !min-h-7 !border-0 !px-2 text-xs"
                  style={active ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
                  onClick={() => onStrategyChange(s.value)}>
                  {s.label}
                </button>
              )
            })}
          </div>
        </div>

        {/* 필터 & 검색 툴바 */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1" role="tablist" aria-label="자원 필터">
            <button type="button" role="tab" aria-selected={effectiveMode === 'eligible'}
              className="chip min-h-8 cursor-pointer px-2.5 text-xs"
              style={effectiveMode === 'eligible' ? { background: 'var(--sage)', color: '#fff', borderColor: 'var(--sage)' } : undefined}
              onClick={() => setFilterMode('eligible')}>
              추천 적격만 ({eligCount})
            </button>
            <button type="button" role="tab" aria-selected={effectiveMode === 'overridable'}
              className="chip min-h-8 cursor-pointer px-2.5 text-xs"
              style={effectiveMode === 'overridable' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}
              onClick={() => setFilterMode('overridable')}>
              예외 가능 포함 ({eligCount + overCount})
            </button>
            <button type="button" role="tab" aria-selected={effectiveMode === 'all'}
              className="chip min-h-8 cursor-pointer px-2.5 text-xs"
              style={effectiveMode === 'all' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}
              onClick={() => setFilterMode('all')}>
              전체 보유 ({totalCount})
            </button>
          </div>

          <div className="ml-auto flex min-w-0 flex-1 items-center justify-end gap-1.5 sm:flex-initial">
            <div className="relative min-w-36 flex-1 sm:w-48 sm:flex-initial">
              <Icon as={Search} size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
              <input type="search" className="input !min-h-8 !pl-8 text-xs" placeholder="자원명·기탁자 검색"
                aria-label="보유 자원 검색" value={resSearch} onChange={e => setResSearch(e.target.value)} />
            </div>
            <select className="input !min-h-8 !w-auto text-xs" aria-label="자원 유형 필터"
              value={resTypeFilter} onChange={e => setResTypeFilter(e.target.value as TypeCode | '')}>
              <option value="">전체 유형</option>
              {allTypes.map(t => <option key={t.code} value={t.code}>{t.short}</option>)}
            </select>
          </div>
        </div>

        {/* 적격 0건 안내 배너 */}
        {!previewLoading && eligCount === 0 && totalCount > 0 && (
          <div className="rounded-xl px-3 py-2 text-xs" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
            <Icon as={Package} size={13} /> 현재 조건에 바로 적격인 자원은 없지만, <b>예외 가능 자원 {overCount}건</b>을 포함해 총 {totalCount}건의 보유 자원을 표시합니다.
            적합한 자원이 없으면 자원을 선택하지 않고 <b>[요청만 등록]</b>한 뒤 추후 기탁 자원이 들어오면 매칭할 수 있습니다.
          </div>
        )}

        {/* 자원 매칭 카드 목록 */}
        {previewLoading && !preview ? (
          <p className="py-10 text-center text-sm" style={{ color: 'var(--muted)' }}>보유 자원 적합도를 계산하는 중…</p>
        ) : totalCount === 0 ? (
          <Empty>
            <p className="font-semibold">현재 배분 가능한 재고 자원이 없습니다.</p>
            <p className="mt-1 text-xs">자원을 선택하지 않고 <b>[요청만 등록]</b>하거나, [등록/관리 → 자원]에서 보유 자원을 등록하세요.</p>
          </Empty>
        ) : filtered.length === 0 ? (
          <Empty>
            <p>현재 필터 조건에 맞는 보유 자원이 없습니다.</p>
            <button type="button" className="btn btn-sm mt-2" onClick={() => { setFilterMode('all'); setResSearch(''); setResTypeFilter('') }}>
              전체 보유 자원 보기
            </button>
          </Empty>
        ) : (
          <div className="grid grid-cols-1 gap-2.5 xl:grid-cols-2" role="list">
            {filtered.map((it, idx) => {
              const r = it.resource
              const sel = selectedMap.get(r.id)
              const isSelected = !!sel
              const hardBlocked = (!it.eligible && !it.overridable) || r.qty_free <= 0 || r.expired
              const g = it.eligible ? glow(it.score) : 0
              const topRank = it.eligible && idx === 0 && !resSearch && !resTypeFilter
              const showExplain = !!explainIds[r.id]

              return (
                <article
                  key={r.id}
                  role="listitem"
                  className={`match-card card relative flex flex-col justify-between p-3 pl-5 ${isSelected ? 'selected' : ''} ${!it.eligible ? 'ineligible' : ''} ${hardBlocked ? 'disabled-hard' : ''}`}
                  style={{ ['--g' as string]: g }}>
                  {/* 자원 컬러 바 */}
                  <span aria-hidden className="absolute bottom-2.5 left-2 top-2.5 w-1.5 rounded-full" style={{ background: colorVar(r.color) }} />

                  <div>
                    {/* 1행: 자원명 + 적합도 점수 */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[11px] font-semibold" style={{ color: 'var(--muted)' }}>{resourceCode(r.id)}</span>
                          {topRank && (
                            <span className="chip !py-0 !text-[10px]" style={{ background: 'var(--sage)', color: '#fff', borderColor: 'transparent' }}>
                              최적 추천
                            </span>
                          )}
                          {it.category_match && (
                            <span className="chip !py-0 !text-[10px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>
                              세부분류 일치
                            </span>
                          )}
                        </div>
                        <h3 className="mt-0.5 flex items-center gap-1 text-sm font-extrabold leading-snug">
                          <TypeIcon type={r.type} size={15} />
                          <span className="truncate" title={r.description}>{r.description || r.category_label}</span>
                        </h3>
                        <div className="mt-1 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
                          <TypeChip type={r.type} label={r.category_label} />
                          {r.donor && (
                            <span className="truncate">
                              {r.donor.name}{r.donor.district ? ` (${r.donor.district})` : ''}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="shrink-0 text-right">
                        {it.eligible ? (
                          <span className="inline-flex flex-col items-end">
                            <span className="chip text-sm font-extrabold"
                              style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'color-mix(in srgb, var(--sage) 40%, transparent)' }}>
                              {Math.round(it.score)}점
                            </span>
                          </span>
                        ) : (
                          <span className="chip" style={{ color: hardBlocked ? 'var(--muted)' : 'var(--warn)' }}
                            title={it.violations.map(v => v.message).join(' / ')}>
                            <Icon as={Lock} size={12} />
                            {VIOLATION_LABEL[it.violations[0]?.code] ?? '제한'}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* 2행: 추천 근거 칩 또는 규칙 위반 사유 */}
                    {it.eligible ? (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {it.chips.map(c => (
                          <ChipView key={c.key} c={c}
                            style={{ background: 'var(--surface-2)', fontSize: '.72rem' }} />
                        ))}
                      </div>
                    ) : (
                      <div className="mt-2 rounded-lg px-2 py-1.5 text-xs" style={{ background: 'var(--surface-2)', color: hardBlocked ? 'var(--muted)' : 'var(--warn)' }}>
                        {it.violations.map((v, vi) => (
                          <div key={vi} className="flex items-start gap-1">
                            <Icon as={hardBlocked ? Lock : TriangleAlert} size={12} className="mt-0.5 shrink-0" />
                            <span>
                              <b>{VIOLATION_LABEL[v.code] ?? v.code}</b>: {v.message}
                              {v.overridable && ' (예외 가능)'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* 3행: 재고 게이지 + 단가 + 유통기한 */}
                    <div className="mt-2.5">
                      <Gauge r={r} />
                      <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-xs">
                        <span className="font-semibold">
                          남은 {r.qty_free} / {r.qty_total}
                          {r.unit_price > 0 && <span className="ml-1.5 font-normal" style={{ color: 'var(--muted)' }}>· 개당 {won(r.unit_price)}</span>}
                        </span>
                        <span className="flex items-center gap-1">
                          {r.expiry_days !== null && (
                            <span className="chip !py-0 !text-[11px]"
                              style={{ color: r.expired ? 'var(--danger)' : r.expiring_soon ? 'var(--warn)' : undefined }}>
                              <Icon as={Hourglass} size={11} />{r.expired ? '만료' : `D-${r.expiry_days}`}
                            </span>
                          )}
                        </span>
                      </div>
                    </div>

                    {/* 기존 요청일 때 AI 한 줄 추천 설명 펼치기 */}
                    {activeRequest && (
                      <div className="mt-2">
                        {showExplain ? (
                          <div className="rounded-lg p-2" style={{ background: 'var(--surface-2)' }}>
                            <Explain requestId={activeRequest.id} resourceId={r.id} />
                          </div>
                        ) : (
                          <button type="button" className="text-xs underline" style={{ color: 'var(--muted)' }}
                            onClick={() => setExplainIds(s => ({ ...s, [r.id]: true }))}>
                            <Icon as={Sparkles} size={11} /> AI 추천 이유 보기
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  {/* 4행: 선택 & 수량 조절 */}
                  <div className="mt-3 flex items-center justify-between gap-2 border-t pt-2.5" style={{ borderColor: 'var(--line)' }}>
                    {isSelected ? (
                      <>
                        <div className="flex items-center gap-1">
                          <span className="text-xs font-semibold" style={{ color: 'var(--muted)' }}>수량</span>
                          <button type="button" className="btn btn-sm !min-h-7 !w-7 !p-0" aria-label="수량 줄이기"
                            disabled={sel.qty <= 1} onClick={() => onChangeQty(r.id, sel.qty - 1)}>
                            <Icon as={Minus} size={13} />
                          </button>
                          <span className="min-w-6 text-center text-sm font-extrabold">{sel.qty}</span>
                          <button type="button" className="btn btn-sm !min-h-7 !w-7 !p-0" aria-label="수량 늘리기"
                            disabled={sel.qty >= r.qty_free} onClick={() => onChangeQty(r.id, sel.qty + 1)}>
                            <Icon as={Plus} size={13} />
                          </button>
                          {r.unit_price > 0 && (
                            <span className="ml-1 text-xs font-semibold" style={{ color: 'var(--sage)' }}>
                              {won(r.unit_price * sel.qty)}
                            </span>
                          )}
                        </div>
                        <button type="button" className="btn btn-sm btn-sage !min-h-8 !px-3 text-xs"
                          onClick={() => onToggleSelect(it)}>
                          <Icon as={Check} size={14} />선택됨
                        </button>
                      </>
                    ) : (
                      <>
                        <span className="text-xs" style={{ color: 'var(--muted)' }}>
                          {hardBlocked ? '재고 없음 / 만료' : !it.eligible ? '사유 입력 후 예외 배정' : '클릭해 배정 자원 선택'}
                        </span>
                        <button type="button"
                          className={`btn btn-sm !min-h-8 !px-3 text-xs ${it.eligible ? '' : ''}`}
                          disabled={hardBlocked}
                          onClick={() => onToggleSelect(it)}>
                          <Icon as={Plus} size={13} />{it.eligible ? '자원 선택' : '예외 선택'}
                        </button>
                      </>
                    )}
                  </div>
                </article>
              )
            })}
          </div>
        )}
      </section>
    </div>
  )
}
