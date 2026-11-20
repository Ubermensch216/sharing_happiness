import { useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'

/** 서버 이벤트(SSE): AI 분석 진행률, 검토함 변경, 설명 생성 완료, 다른 사용자의 확정. 끊기면 자동 재연결(브라우저 기본). */
export function useServerEvents() {
  const qc = useQueryClient()
  useEffect(() => {
    if (typeof EventSource === 'undefined') return
    const es = new EventSource('/api/events')
    es.onmessage = (m) => {
      let ev: any
      try { ev = JSON.parse(m.data) } catch { return }
      switch (ev.type) {
        case 'ai_progress':
          qc.setQueryData(['ai-queue'], ev)
          break
        case 'review_changed':
          qc.invalidateQueries({ queryKey: ['review'] })
          qc.invalidateQueries({ queryKey: ['dashboard'] })
          qc.invalidateQueries({ queryKey: ['board'] })
          break
        case 'explanation':
          qc.invalidateQueries({ queryKey: ['explain', ev.request_id, ev.resource_id] })
          break
        case 'allocations_changed':
          qc.invalidateQueries({ queryKey: ['board'] })
          qc.invalidateQueries({ queryKey: ['dashboard'] })
          qc.invalidateQueries({ queryKey: ['match-preview'] })
          qc.invalidateQueries({ queryKey: ['person-summary'] })
          break
      }
    }
    return () => es.close()
  }, [qc])
}
