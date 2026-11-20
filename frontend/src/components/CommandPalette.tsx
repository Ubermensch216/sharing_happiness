import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import { useUi } from '../store'
import { Modal } from './ui'

interface Action { tool: string; args: Record<string, any>; label: string }
interface CommandResult { source: string; actions: Action[]; message: string }

/** Ctrl+K 자연어 명령: AI 는 '변경 제안'만 만들고, 사용자가 [적용]을 눌러야 반영된다. */
export function CommandPalette() {
  const ui = useUi()
  const qc = useQueryClient()
  const [text, setText] = useState('')
  const [res, setRes] = useState<CommandResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [applied, setApplied] = useState<number[]>([])
  if (!ui.paletteOpen) return null

  const close = () => { ui.set({ paletteOpen: false }); setRes(null); setText(''); setApplied([]) }
  const run = async () => {
    if (!text.trim()) return
    setBusy(true)
    try { setRes(await api.post<CommandResult>('/api/ai/command', { text })); setApplied([]) }
    catch (e: any) { ui.toast('error', e.message) }
    finally { setBusy(false) }
  }

  const apply = async (a: Action, i: number) => {
    try {
      switch (a.tool) {
        case 'set_filter':
          ui.set({ page: 'board', filterType: a.args.type ?? '', filterProtection: a.args.protection_class ?? '',
            filterTag: a.args.tag ?? '', filterText: a.args.text ?? '' })
          break
        case 'set_weights':
          await api.put('/api/settings', { weights: { ...((await api.get<any>('/api/settings')).weights), ...a.args } })
          qc.invalidateQueries({ queryKey: ['settings'] }); qc.invalidateQueries({ queryKey: ['board'] })
          break
        case 'set_strategy':
          ui.set({ strategy: a.args.value })
          await api.put('/api/settings', { strategy: a.args.value })
          qc.invalidateQueries({ queryKey: ['settings'] })
          break
        case 'run_autopilot': {
          ui.set({ page: 'board' })
          const out = await api.post<any>('/api/match/autopilot', { month: ui.month, types: a.args.types, strategy: a.args.strategy ?? ui.strategy })
          ui.toast('ok', `AI 제안 ${out.stats.assigned}건을 보드에 깔았습니다`)
          qc.invalidateQueries({ queryKey: ['board'] })
          break
        }
        case 'find_people':
          ui.set({ page: 'board', filterText: a.args.query }); break
        case 'find_resources':
          ui.set({ page: 'registry', registryTab: 'resources' }); ui.toast('info', `자원 검색: ${a.args.query}`); break
      }
      setApplied(p => [...p, i])
    } catch (e: any) { ui.toast('error', e.message) }
  }

  return (
    <Modal title="무엇을 도와드릴까요?" onClose={close}>
      <form onSubmit={e => { e.preventDefault(); run() }} className="flex gap-2">
        <input autoFocus className="input" placeholder="예: 이번 달 쌀은 기초수급 어르신 먼저" value={text} onChange={e => setText(e.target.value)} />
        <button className="btn btn-primary" disabled={busy}>{busy ? '해석 중…' : '해석'}</button>
      </form>
      <p className="mt-2 text-xs" style={{ color: 'var(--muted)' }}>AI 는 화면 설정 변경만 제안합니다. 아래 칩의 [적용]을 눌러야 반영됩니다.</p>
      {res && (
        <div className="mt-4 space-y-2">
          {res.message && <p className="text-sm">{res.message}</p>}
          {res.actions.map((a, i) => (
            <div key={i} className="card flex items-center justify-between gap-3 p-3">
              <span className="text-sm font-semibold">{a.label}</span>
              <button className="btn btn-sm btn-primary" disabled={applied.includes(i)} onClick={() => apply(a, i)}>{applied.includes(i) ? '적용됨' : '적용'}</button>
            </div>
          ))}
          <p className="text-xs" style={{ color: 'var(--muted)' }}>해석 방식: {res.source === 'llm' ? 'AI(gemma4)' : '규칙 기반'}</p>
        </div>
      )}
    </Modal>
  )
}
