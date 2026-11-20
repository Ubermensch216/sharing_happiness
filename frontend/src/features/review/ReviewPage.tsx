import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useUi } from '../../store'
import type { PersonCardData, ResourceCardData } from '../../types'
import { Empty, TypeChip } from '../../components/ui'
import { Icon, CircleCheck, TriangleAlert } from '../../components/icons'

interface Item { kind: 'request' | 'resource'; id: number; reason: string; detail: PersonCardData & ResourceCardData }

/** AI 가 확신하지 못했거나 원본과 판정이 다른 항목. 원본은 사람이 확인해야만 바뀐다. */
export default function ReviewPage() {
  const ui = useUi(); const qc = useQueryClient()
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
        <ul className="grid gap-3 md:grid-cols-2">
          {items.map(it => (
            <li key={`${it.kind}${it.id}`} className="card appear p-4">
              <div className="mb-2 flex items-center gap-2">
                <span className="chip">{it.kind === 'request' ? '요청' : '자원'} #{it.id}</span><TypeChip type={it.detail.type} />
                {it.kind === 'request' ? <b>{it.detail.name}</b> : <b>{it.detail.description}</b>}
              </div>
              {it.kind === 'request' && <p className="text-sm">“{it.detail.detail}”</p>}
              {it.kind === 'resource' && <p className="text-sm">현재 분류: <b>{it.detail.category_label}</b> ({it.detail.category}){it.detail.ai_category && <> → AI 제안: <b>{it.detail.ai_category}</b></>}</p>}
              <p className="mt-2 rounded-lg p-2 text-sm" style={{ background: 'var(--accent-soft)' }}><Icon as={TriangleAlert} size={15} style={{ color: 'var(--warn)' }} /> {it.reason}</p>
              <div className="mt-3 flex gap-2">
                <button className="btn btn-primary flex-1" onClick={() => resolve(it, 'accept_ai')}>AI 제안 적용</button>
                <button className="btn flex-1" onClick={() => resolve(it, 'keep')}>원본 유지</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
