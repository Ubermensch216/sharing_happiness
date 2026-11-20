import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { resourceCode } from '../../design/tokens'
import { useTypeMeta } from '../../lib/useCodes'
import { useUi } from '../../store'
import type { PersonCardData, ResourceCardData, TypeCode } from '../../types'
import { Empty, TypeChip } from '../../components/ui'
import { Icon, CircleCheck, TriangleAlert } from '../../components/icons'

interface Item { kind: 'request' | 'resource'; id: number; reason: string; detail: PersonCardData & ResourceCardData }

/** 코드(예: MD_BILL) 대신 이해하기 쉬운 한글 분류명과 이유 문장을 만든다. */
function buildExplanation(it: Item, getType: (c: string) => { short: string }, catLabel: (code: string) => string) {
  if (it.kind === 'resource') {
    const curType = getType(it.detail.type).short
    const curCat = it.detail.category_label || catLabel(it.detail.category)
    const aiCode = it.detail.ai_category
    const aiTypeCode = (aiCode ? aiCode.split('_')[0] : '') as TypeCode | ''
    const aiType = aiTypeCode ? getType(aiTypeCode).short : ''
    const aiCat = it.detail.ai_category_label || (aiCode ? catLabel(aiCode) : '')
    const typeChanged = !!aiType && aiType !== curType
    const aiDisplay = typeChanged ? `${aiType} · ${aiCat}` : aiCat
    const summary = aiCat && aiCode !== it.detail.category
      ? `자원 내용('${it.detail.description}')을 보면 현재 분류 '${curCat}'보다 '${aiDisplay}'에 더 가깝습니다.${typeChanged ? ` (적용 시 유형도 '${curType}'에서 '${aiType}'로 함께 바뀝니다.)` : ''}`
      : it.reason
    return { curDisplay: curCat, aiDisplay, summary }
  }
  const curType = getType(it.detail.type).short
  const firstNeed = it.detail.ai_needs?.[0]
  const aiType = firstNeed ? getType(firstNeed.type).short : ''
  const aiCat = firstNeed?.category ? catLabel(firstNeed.category) : ''
  const aiDisplay = firstNeed ? (aiCat ? `${aiType} · ${aiCat}` : aiType) : ''
  return { curDisplay: curType, aiDisplay, summary: it.reason }
}

/** AI 가 확신하지 못했거나 원본과 판정이 다른 항목. 원본은 사람이 확인해야만 바뀐다. */
export default function ReviewPage() {
  const ui = useUi(); const qc = useQueryClient()
  const { getType, catLabel } = useTypeMeta()
  const q = useQuery({ queryKey: ['review'], queryFn: () => api.get<{ count: number; items: Item[] }>('/api/review') })
  const resolve = async (it: Item, action: 'accept_ai' | 'keep') => {
    try {
      await api.post(`/api/review/${it.kind}/${it.id}/resolve`, { action })
      ui.toast('ok', action === 'accept_ai' ? 'AI 제안을 적용했습니다' : '원본을 유지했습니다')
      qc.invalidateQueries({ queryKey: ['review'] }); qc.invalidateQueries({ queryKey: ['board'] })
    } catch (e: any) { ui.toast('error', e.message) }
  }
  if (q.isLoading) return <p role="status">불러오는 중…</p>
  const items = q.data?.items ?? []
  return (
    <div>
      <h2 className="mb-1 text-lg font-bold">AI 검토함 <span className="chip">{items.length}</span></h2>
      <p className="mb-4 text-sm" style={{ color: 'var(--muted)' }}>신뢰도가 낮거나, 등록된 분류와 AI 판정이 어긋난 항목입니다. AI는 원본을 바꾸지 않았고, 아래에서 선택한 경우에만 반영됩니다.</p>
      {items.length === 0 ? <Empty><Icon as={CircleCheck} size={28} style={{ color: 'var(--sage)' }} /><span className="mt-2">검토할 항목이 없습니다.</span><span className="text-xs">AI 분석이 끝나면 의심 항목이 여기에 모입니다.</span></Empty> : (
        <ul className="space-y-3">
          {items.map(it => {
            const info = buildExplanation(it, getType, catLabel)
            return (
              <li key={`${it.kind}${it.id}`} className="card appear px-5 py-4">
                <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between md:gap-6">
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="chip font-mono">{it.kind === 'resource' ? resourceCode(it.id) : `요청 #${it.id}`}</span>
                      <TypeChip type={it.detail.type} />
                      <b className="text-base">{it.kind === 'request' ? it.detail.name : it.detail.description}</b>
                    </div>
                    {it.kind === 'request' && (
                      <div className="space-y-1 text-sm">
                        <p>“{it.detail.detail}”</p>
                        <p>현재 유형: <b>{info.curDisplay}</b>{info.aiDisplay && <> → AI 제안: <b>{info.aiDisplay}</b></>}</p>
                      </div>
                    )}
                    {it.kind === 'resource' && (
                      <p className="text-sm">현재 분류: <b>{info.curDisplay}</b>{info.aiDisplay && <> → AI 제안: <b>{info.aiDisplay}</b></>}</p>
                    )}
                    <p className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm" style={{ background: 'var(--accent-soft)' }}>
                      <Icon as={TriangleAlert} size={15} style={{ color: 'var(--warn)' }} />
                      <span>{info.summary}</span>
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center justify-end gap-2">
                    <button className="btn btn-primary whitespace-nowrap" onClick={() => resolve(it, 'accept_ai')}>AI 제안 적용</button>
                    <button className="btn whitespace-nowrap" onClick={() => resolve(it, 'keep')}>원본 유지</button>
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
