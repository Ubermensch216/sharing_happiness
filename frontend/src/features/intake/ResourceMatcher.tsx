import { useMemo, useState } from 'react'
import { resourceCode } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import type { MatchPreviewItem, MatchPreviewResponse, PersonCardData, TypeCode } from '../../types'
import { Empty, StepBadge } from '../../components/ui'
import { Hourglass, Icon, Package, Search, Sparkles } from '../../components/icons'
import { MatchResourceCard } from './MatchResourceCard'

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

export function ResourceMatcher({
  preview, previewLoading, activeRequest, hasPerson, hasTypeFilter,
  strategy, onStrategyChange, selectedMap, onToggleSelect, onChangeQty,
}: {
  preview?: MatchPreviewResponse
  previewLoading: boolean
  activeRequest: PersonCardData | null
  hasPerson: boolean
  hasTypeFilter: boolean
  strategy: number
  onStrategyChange: (v: number) => void
  selectedMap: Map<number, SelectedResource>
  onToggleSelect: (item: MatchPreviewItem) => void
  onChangeQty: (resourceId: number, qty: number) => void
}) {
  const { types: allTypes } = useTypeMeta()
  const [filterMode, setFilterMode] = useState<FilterMode>('eligible')
  const [resSearch, setResSearch] = useState('')
  const [resTypeFilter, setResTypeFilter] = useState<TypeCode | ''>('')
  const [explainIds, setExplainIds] = useState<Record<number, boolean>>({})

  const items = preview?.items ?? []
  const eligCount = preview?.summary.eligible ?? 0
  const overCount = preview?.summary.overridable ?? 0
  const totalCount = preview?.summary.total ?? 0

  const browseMode = !hasPerson && !hasTypeFilter && !activeRequest
  const availableCount = useMemo(() => items.filter(it => it.resource.qty_free > 0 && !it.resource.expired).length, [items])
  const expiringCount = useMemo(() => items.filter(it => it.resource.qty_free > 0 && !it.resource.expired && it.resource.expiring_soon).length, [items])

  const effectiveMode: FilterMode = browseMode
    ? (filterMode === 'all' ? 'all' : availableCount === 0 && totalCount > 0 && !resSearch && !resTypeFilter ? 'all' : 'eligible')
    : (filterMode === 'eligible' && eligCount === 0 && totalCount > 0 && !resSearch && !resTypeFilter
        ? (overCount > 0 ? 'overridable' : 'all') : filterMode)

  const filtered = useMemo(() => {
    const q = resSearch.trim().toLowerCase()
    return items.filter(it => {
      if (browseMode) {
        if (effectiveMode === 'eligible' && (it.resource.qty_free <= 0 || it.resource.expired)) return false
      } else {
        if (effectiveMode === 'eligible' && !it.eligible) return false
        if (effectiveMode === 'overridable' && !it.eligible && !it.overridable) return false
      }
      if (resTypeFilter && it.resource.type !== resTypeFilter) return false
      if (q) {
        const r = it.resource
        const hay = `${resourceCode(r.id)} ${r.description} ${r.category_label} ${r.donor?.name ?? ''} ${r.donor?.district ?? ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [items, browseMode, effectiveMode, resSearch, resTypeFilter])

  return (
    <section className="card space-y-3 p-4" aria-label={browseMode ? '3단계: 현재 보유 자원 현황' : '3단계: 보유 자원 매칭 추천'}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="flex items-center gap-2 text-base font-bold">
            <StepBadge step={3} done={selectedMap.size > 0} />
            {browseMode ? '현재 보유 자원 현황' : '보유 자원 매칭 추천'}
          </h2>
          {browseMode ? (
            <>
              <span className="chip" style={{ background: availableCount > 0 ? 'var(--sage-soft)' : 'var(--surface-2)', color: availableCount > 0 ? 'var(--sage)' : 'var(--muted)', borderColor: 'transparent' }}>
                배분 가능 {availableCount}건
              </span>
              {expiringCount > 0 && (
                <span className="chip" style={{ background: 'var(--accent-soft)', color: 'var(--warn)', borderColor: 'transparent' }}>
                  <Icon as={Hourglass} size={11} /> 임박 {expiringCount}건
                </span>
              )}
            </>
          ) : (
            <span className="chip" style={{ background: eligCount > 0 ? 'var(--sage-soft)' : 'var(--surface-2)', color: eligCount > 0 ? 'var(--sage)' : 'var(--muted)', borderColor: 'transparent' }}>
              적격 {eligCount}건
            </span>
          )}
          {selectedMap.size > 0 && (
            <span className="chip" style={{ background: 'var(--accent)', color: 'var(--accent-fg)', borderColor: 'transparent' }}>선택 {selectedMap.size}건</span>
          )}
        </div>

        {!browseMode && (
          <div className="inline-flex items-center gap-1 rounded-xl p-0.5" style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}
            role="group" aria-label="매칭 전략">
            {STRATEGIES.map(s => {
              const active = Math.abs(strategy - s.value) < 0.2
              return (
                <button key={s.label} type="button" title={s.title} className="btn btn-sm !min-h-7 !border-0 !px-2 text-xs"
                  style={active ? { background: 'var(--surface)', boxShadow: 'var(--shadow)' } : { background: 'transparent', color: 'var(--muted)' }}
                  onClick={() => onStrategyChange(s.value)}>{s.label}</button>
              )
            })}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1" role="tablist" aria-label="자원 필터">
          {browseMode ? (
            <>
              <button type="button" role="tab" aria-selected={effectiveMode === 'eligible'} className="chip min-h-8 cursor-pointer px-2.5 text-xs"
                style={effectiveMode === 'eligible' ? { background: 'var(--sage)', color: '#fff', borderColor: 'var(--sage)' } : undefined}
                onClick={() => setFilterMode('eligible')}>배분 가능 ({availableCount})</button>
              <button type="button" role="tab" aria-selected={effectiveMode === 'all'} className="chip min-h-8 cursor-pointer px-2.5 text-xs"
                style={effectiveMode === 'all' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}
                onClick={() => setFilterMode('all')}>전체 보유 ({totalCount})</button>
            </>
          ) : (
            <>
              <button type="button" role="tab" aria-selected={effectiveMode === 'eligible'} className="chip min-h-8 cursor-pointer px-2.5 text-xs"
                style={effectiveMode === 'eligible' ? { background: 'var(--sage)', color: '#fff', borderColor: 'var(--sage)' } : undefined}
                onClick={() => setFilterMode('eligible')}>추천 적격만 ({eligCount})</button>
              <button type="button" role="tab" aria-selected={effectiveMode === 'overridable'} className="chip min-h-8 cursor-pointer px-2.5 text-xs"
                style={effectiveMode === 'overridable' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}
                onClick={() => setFilterMode('overridable')}>예외 가능 포함 ({eligCount + overCount})</button>
              <button type="button" role="tab" aria-selected={effectiveMode === 'all'} className="chip min-h-8 cursor-pointer px-2.5 text-xs"
                style={effectiveMode === 'all' ? { background: 'var(--text)', color: 'var(--bg)', borderColor: 'var(--text)' } : undefined}
                onClick={() => setFilterMode('all')}>전체 보유 ({totalCount})</button>
            </>
          )}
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

      {browseMode ? (
        <div className="rounded-xl px-3 py-2 text-xs leading-relaxed" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
          <Icon as={Package} size={13} /> 대상자를 조회·등록하거나 상담 내용을 입력하면 맞춤 적합도와 쿨다운·월 한도가 실시간으로 계산됩니다.
          현재는 배분 가능한 보유 자원을 <b>유통기한 임박 → 잔여 수량 많은 순</b>으로 보여줍니다.
        </div>
      ) : !hasPerson && hasTypeFilter ? (
        <div className="rounded-xl px-3 py-2 text-xs leading-relaxed" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
          <Icon as={Sparkles} size={13} /> 선택한 유형 기준으로 추천 중입니다. <b>1단계에서 대상자를 선택</b>하면 쿨다운·월 배부 한도·지역 근접성이 함께 반영됩니다.
        </div>
      ) : hasPerson && !hasTypeFilter && !activeRequest ? (
        <div className="rounded-xl px-3 py-2 text-xs leading-relaxed" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
          <Icon as={Package} size={13} /> 대상자의 배분규칙(쿨다운·월 한도)과 점수 가중치가 반영된 전체 보유 자원입니다. <b>2단계 입력 없이 바로 자원을 선택해 배부 확정</b>하거나, 필요 시 2단계에서 유형·AI 분석으로 좁혀 볼 수 있습니다.
        </div>
      ) : !previewLoading && eligCount === 0 && totalCount > 0 ? (
        <div className="rounded-xl px-3 py-2 text-xs" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
          <Icon as={Package} size={13} /> 현재 조건에 바로 적격인 자원은 없지만, <b>예외 가능 자원 {overCount}건</b>을 포함해 총 {totalCount}건의 보유 자원을 표시합니다.
          적합한 자원이 없으면 자원을 선택하지 않고 <b>[요청만 등록]</b>한 뒤 추후 기탁 자원이 들어오면 매칭할 수 있습니다.
        </div>
      ) : null}

      {previewLoading && !preview ? (
        <p className="py-10 text-center text-sm" style={{ color: 'var(--muted)' }}>보유 자원을 불러오는 중…</p>
      ) : totalCount === 0 ? (
        <Empty>
          <p className="font-semibold">현재 배분 가능한 재고 자원이 없습니다.</p>
          <p className="mt-1 text-xs">자원을 선택하지 않고 <b>[요청만 등록]</b>하거나, [자원] 메뉴에서 보유 자원을 등록하세요.</p>
        </Empty>
      ) : filtered.length === 0 ? (
        <Empty>
          <p>현재 필터 조건에 맞는 보유 자원이 없습니다.</p>
          <button type="button" className="btn btn-sm mt-2" onClick={() => { setFilterMode('all'); setResSearch(''); setResTypeFilter('') }}>전체 보유 자원 보기</button>
        </Empty>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-3" role="list">
          {filtered.map((it, idx) => (
            <MatchResourceCard key={it.resource.id} item={it} browseMode={browseMode}
              topRank={!browseMode && it.eligible && idx === 0 && !resSearch && !resTypeFilter}
              activeRequest={activeRequest} selectedQty={selectedMap.get(it.resource.id)?.qty}
              showExplain={!!explainIds[it.resource.id]}
              onShowExplain={() => setExplainIds(s => ({ ...s, [it.resource.id]: true }))}
              onToggleSelect={() => onToggleSelect(it)}
              onChangeQty={q => onChangeQty(it.resource.id, q)} />
          ))}
        </div>
      )}
    </section>
  )
}
