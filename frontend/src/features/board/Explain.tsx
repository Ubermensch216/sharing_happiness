import { useQuery } from '@tanstack/react-query'
import { api } from '../../api'
import { Icon, Sparkles } from '../../components/icons'

interface Explanation { text: string; source: 'rule' | 'llm' | 'none'; pending: boolean }

/** 추천 사유 한 줄. 즉시 규칙 문장을 보여 주고, gemma 문장이 준비되면 SSE 로 자동 교체된다. */
export function Explain({ requestId, resourceId }: { requestId: number; resourceId: number }) {
  const q = useQuery({
    queryKey: ['explain', requestId, resourceId],
    queryFn: () => api.get<Explanation>(`/api/ai/explain?request_id=${requestId}&resource_id=${resourceId}`),
    staleTime: 120_000,
  })
  if (q.isLoading) return <p className="text-xs" style={{ color: 'var(--muted)' }}>사유 불러오는 중…</p>
  if (!q.data?.text) return null
  return (
    <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
      <span className="chip mr-1" style={{ fontSize: '.68rem' }}>{q.data.source === 'llm' ? <><Icon as={Sparkles} size={11} />AI 설명</> : '규칙 설명'}</span>
      {q.data.text}
      {q.data.pending && <span aria-live="polite"> · AI가 다듬는 중…</span>}
    </p>
  )
}
