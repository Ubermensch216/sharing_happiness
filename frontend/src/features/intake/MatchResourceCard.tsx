import { won } from '../../api'
import { colorVar, glow, resourceCode, VIOLATION_LABEL } from '../../design/tokens'
import type { MatchPreviewItem, PersonCardData } from '../../types'
import { Explain } from '../../components/Explain'
import { Gauge, QtyStepper, TypeChip } from '../../components/ui'
import { Check, ChipView, Hourglass, Icon, Lock, Plus, Sparkles, TriangleAlert, TypeIcon } from '../../components/icons'

export function MatchResourceCard({
  item: it, browseMode, topRank, activeRequest, selectedQty, showExplain,
  onShowExplain, onToggleSelect, onChangeQty,
}: {
  item: MatchPreviewItem
  browseMode: boolean
  topRank: boolean
  activeRequest: PersonCardData | null
  selectedQty?: number
  showExplain: boolean
  onShowExplain: () => void
  onToggleSelect: () => void
  onChangeQty: (qty: number) => void
}) {
  const r = it.resource
  const isSelected = selectedQty !== undefined
  const hardBlocked = browseMode
    ? (r.qty_free <= 0 || r.expired)
    : ((!it.eligible && !it.overridable) || r.qty_free <= 0 || r.expired)
  const g = !browseMode && it.eligible ? glow(it.score) : 0

  return (
    <article role="listitem"
      className={`match-card card relative flex flex-col justify-between p-3 pl-5 ${isSelected ? 'selected' : ''} ${!browseMode && !it.eligible ? 'ineligible' : ''} ${hardBlocked ? 'disabled-hard' : ''}`}
      style={{ ['--g' as string]: g }}>
      <span aria-hidden className="absolute bottom-2.5 left-2 top-2.5 w-1.5 rounded-full" style={{ background: colorVar(r.color) }} />
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-[11px] font-semibold" style={{ color: 'var(--muted)' }}>{resourceCode(r.id)}</span>
              {topRank && <span className="chip !py-0 !text-[10px]" style={{ background: 'var(--sage)', color: '#fff', borderColor: 'transparent' }}>최적 추천</span>}
              {!browseMode && it.category_match && <span className="chip !py-0 !text-[10px]" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>세부분류 일치</span>}
              {browseMode && r.expiring_soon && !r.expired && r.qty_free > 0 && <span className="chip !py-0 !text-[10px]" style={{ background: 'var(--accent-soft)', color: 'var(--warn)', borderColor: 'transparent' }}>유통기한 임박</span>}
            </div>
            <h3 className="mt-0.5 flex items-center gap-1 text-sm font-extrabold leading-snug">
              <TypeIcon type={r.type} size={15} />
              <span className="truncate" title={r.description}>{r.description || r.category_label}</span>
            </h3>
            <div className="mt-1 flex flex-wrap items-center gap-1 text-xs" style={{ color: 'var(--muted)' }}>
              <TypeChip type={r.type} label={r.category_label} />
              {r.donor && <span className="truncate">{r.donor.name}{r.donor.district ? ` (${r.donor.district})` : ''}</span>}
            </div>
          </div>

          <div className="shrink-0 text-right">
            {browseMode ? (
              r.expired ? <span className="chip" style={{ color: 'var(--danger)' }}>만료</span>
                : r.qty_free <= 0 ? <span className="chip" style={{ color: 'var(--muted)' }}>재고 없음</span>
                : <span className="chip" style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'transparent' }}>배분 가능</span>
            ) : it.eligible ? (
              <span className="chip text-sm font-extrabold"
                style={{ background: 'var(--sage-soft)', color: 'var(--sage)', borderColor: 'color-mix(in srgb, var(--sage) 40%, transparent)' }}>
                {Math.round(it.score)}점
              </span>
            ) : (
              <span className="chip" style={{ color: hardBlocked ? 'var(--muted)' : 'var(--warn)' }}
                title={it.violations.map(v => v.message).join(' / ')}>
                <Icon as={Lock} size={12} />{VIOLATION_LABEL[it.violations[0]?.code] ?? '제한'}
              </span>
            )}
          </div>
        </div>

        {!browseMode && (
          it.eligible ? (
            <div className="mt-2 flex flex-wrap gap-1">
              {it.chips.map(c => <ChipView key={c.key} c={c} style={{ background: 'var(--surface-2)', fontSize: '.72rem' }} />)}
            </div>
          ) : (
            <div className="mt-2 rounded-lg px-2 py-1.5 text-xs" style={{ background: 'var(--surface-2)', color: hardBlocked ? 'var(--muted)' : 'var(--warn)' }}>
              {it.violations.map((v, vi) => (
                <div key={vi} className="flex items-start gap-1">
                  <Icon as={hardBlocked ? Lock : TriangleAlert} size={12} className="mt-0.5 shrink-0" />
                  <span><b>{VIOLATION_LABEL[v.code] ?? v.code}</b>: {v.message}{v.overridable && ' (예외 가능)'}</span>
                </div>
              ))}
            </div>
          )
        )}

        <div className="mt-2.5">
          <Gauge r={r} />
          <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-xs">
            <span className="font-semibold">
              남은 {r.qty_free} / {r.qty_total}
              {r.unit_price > 0 && <span className="ml-1.5 font-normal" style={{ color: 'var(--muted)' }}>· 개당 {won(r.unit_price)}</span>}
            </span>
            {r.expiry_days !== null && (
              <span className="chip !py-0 !text-[11px]" style={{ color: r.expired ? 'var(--danger)' : r.expiring_soon ? 'var(--warn)' : undefined }}>
                <Icon as={Hourglass} size={11} />{r.expired ? '만료' : `D-${r.expiry_days}`}
              </span>
            )}
          </div>
        </div>

        {activeRequest && (
          <div className="mt-2">
            {showExplain ? (
              <div className="rounded-lg p-2" style={{ background: 'var(--surface-2)' }}>
                <Explain requestId={activeRequest.id} resourceId={r.id} />
              </div>
            ) : (
              <button type="button" className="text-xs underline" style={{ color: 'var(--muted)' }} onClick={onShowExplain}>
                <Icon as={Sparkles} size={11} /> AI 추천 이유 보기
              </button>
            )}
          </div>
        )}
      </div>

      <div className="mt-2.5 flex items-center justify-between gap-1.5 border-t pt-2" style={{ borderColor: 'var(--line)' }}>
        {isSelected ? (
          <>
            <div className="flex min-w-0 items-center gap-1.5">
              <QtyStepper value={selectedQty} max={r.qty_free} onChange={onChangeQty} size="xs" />
              {r.unit_price > 0 && <span className="truncate text-xs font-semibold" style={{ color: 'var(--sage)' }}>{won(r.unit_price * selectedQty)}</span>}
            </div>
            <button type="button" className="btn btn-sm btn-sage !min-h-8 shrink-0 !px-2.5 text-xs" onClick={onToggleSelect}>
              <Icon as={Check} size={13} />선택됨
            </button>
          </>
        ) : (
          <>
            <span className="truncate text-xs" style={{ color: 'var(--muted)' }}>
              {hardBlocked ? '재고 없음 / 만료' : browseMode ? '대상자 선택 후 배정' : !it.eligible ? '예외 사유 필요' : '배정 자원 선택'}
            </span>
            <button type="button" className="btn btn-sm !min-h-8 shrink-0 !px-2.5 text-xs" disabled={hardBlocked} onClick={onToggleSelect}>
              <Icon as={Plus} size={13} />{browseMode || it.eligible ? '선택' : '예외 선택'}
            </button>
          </>
        )}
      </div>
    </article>
  )
}
