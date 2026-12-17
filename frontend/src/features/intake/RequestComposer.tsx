import { REQUEST_STATUS_LABEL } from '../../design/tokens'
import { CategorySelect, useTypeMeta } from '../../lib/useCodes'
import type { PersonCardData, RequestAiPreview, TypeCode } from '../../types'
import { Field, StepBadge, TypeChip } from '../../components/ui'
import { Icon, Sparkles, TriangleAlert } from '../../components/icons'

export function RequestComposer({
  activeRequest, onClearActiveRequest, detail, onDetailChange, reqType, onTypeChange,
  category, onCategoryChange, analyzing, onAnalyze, aiPreview, aiStale, onApplyAiType,
}: {
  activeRequest: PersonCardData | null
  onClearActiveRequest: () => void
  detail: string
  onDetailChange: (v: string) => void
  reqType: TypeCode
  onTypeChange: (t: TypeCode) => void
  category: string
  onCategoryChange: (c: string) => void
  analyzing: boolean
  onAnalyze: () => void
  aiPreview: RequestAiPreview | null
  aiStale: boolean
  onApplyAiType: (type: TypeCode, category: string) => void
}) {
  const { codes, types: allTypes, getType } = useTypeMeta()
  const hasRequest = activeRequest !== null || detail.trim().length > 0

  return (
    <section className="card space-y-3 p-4" aria-label="2단계: 지원 요청 내용 입력 및 AI 분석">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <StepBadge step={2} done={hasRequest} />
          <span>{activeRequest ? `기존 요청 #${activeRequest.id} 매칭 중` : '어떤 도움이 필요한가요?'}</span>
          {!activeRequest && <span className="chip !py-0 !text-[11px]">선택사항</span>}
        </h2>
        {activeRequest && (
          <button type="button" className="btn btn-sm !min-h-8 text-xs" onClick={onClearActiveRequest}>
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
            <span className="chip">{REQUEST_STATUS_LABEL[activeRequest.status] ?? activeRequest.status}</span>
          </div>
          <p className="text-sm leading-relaxed">{activeRequest.detail || '(요청 내용 없음)'}</p>
          <p className="text-xs" style={{ color: 'var(--muted)' }}>
            오른쪽 보유 자원 목록에서 이 요청에 배정할 자원을 선택해 바로 배부 확정할 수 있습니다.
          </p>
        </div>
      ) : (
        <>
          <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
            모두 선택사항입니다. 입력하지 않아도 1단계에서 대상자를 선택하면 오른쪽에서 바로 자원을 찾아 배부 확정할 수 있습니다.
          </p>
          <Field label="요청 내용 (선택 · 상담 내용 자유 문장)"
            hint="구체적 상황(가구 형태, 긴급 사유, 필요한 품목)을 적으면 AI가 복합 욕구와 긴급도를 정확히 추출합니다">
            <textarea className="input" rows={4} value={detail} onChange={e => onDetailChange(e.target.value)}
              placeholder="예: 혼자 사시는 80대 어르신인데 보일러가 고장 나 난방비도 없고 쌀도 떨어졌어요" />
          </Field>

          <div className="grid grid-cols-2 gap-2">
            <Field label="등록 유형 (선택)">
              <select className="input" value={reqType} onChange={e => onTypeChange(e.target.value as TypeCode)}>
                <option value="">유형 선택 (전체 보기)</option>
                {allTypes.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}
              </select>
            </Field>
            <Field label="세부분류 (선택)">
              <CategorySelect codes={codes} type={reqType} value={category} disabled={!reqType}
                emptyLabel={reqType ? '(자동: 기타)' : '유형을 먼저 선택'} onChange={onCategoryChange} />
            </Field>
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button type="button" className="btn btn-sage flex-1" onClick={onAnalyze} disabled={analyzing || !detail.trim()}>
              <Icon as={Sparkles} size={16} />
              {analyzing ? 'AI가 요청을 분석하는 중…' : aiPreview ? 'AI로 다시 분석' : 'AI로 분석 & 맞춤 자원 찾기'}
            </button>
          </div>

          {aiStale && (
            <p className="text-xs" style={{ color: 'var(--muted)' }}>
              요청 내용이 수정되었습니다. [AI로 다시 분석]을 누르면 추천 자원에 최신 내용이 반영됩니다.
            </p>
          )}

          {aiPreview && (
            <div className="space-y-2 rounded-xl p-3 text-xs" aria-live="polite"
              style={{ background: 'var(--surface-2)', border: '1px solid var(--line)' }}>
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="inline-flex items-center gap-1 font-bold" style={{ color: 'var(--sage)' }}>
                  <Icon as={Sparkles} size={13} />
                  {aiPreview.source === 'llm' ? 'AI 분석 결과' : '규칙 분석 결과'} · 신뢰도 {Math.round(aiPreview.confidence * 100)}%
                </span>
                <span className="chip" style={aiPreview.urgency >= 4 ? { background: 'var(--accent-soft)', color: 'var(--warn)', borderColor: 'transparent' } : undefined}>
                  긴급도 {aiPreview.urgency}/5
                </span>
              </div>
              {aiPreview.summary && <p className="text-xs font-medium">“{aiPreview.summary}”</p>}
              <div className="flex flex-wrap items-center gap-1">
                {aiPreview.needs.map((n, i) => {
                  const catLabel = codes?.categories[n.type]?.find(c => c.code === n.category)?.label ?? n.category
                  return (
                    <span key={i} className="inline-flex items-center gap-1">
                      <TypeChip type={n.type} label={catLabel ? `${getType(n.type).short}·${catLabel}` : undefined} />
                      {n.item && <span style={{ color: 'var(--muted)' }}>“{n.item}”</span>}
                    </span>
                  )
                })}
                {aiPreview.tags.map(t => <span key={t} className="chip">#{t}</span>)}
              </div>
              {aiPreview.type && aiPreview.type !== reqType && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-2.5 py-1.5"
                  style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
                  <span><Icon as={TriangleAlert} size={12} /> AI 판정 유형: <b>{getType(aiPreview.type).name}</b></span>
                  <button type="button" className="btn btn-sm !min-h-7 !px-2 text-xs btn-primary"
                    onClick={() => onApplyAiType(aiPreview.type, aiPreview.category || '')}>유형 적용</button>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}
