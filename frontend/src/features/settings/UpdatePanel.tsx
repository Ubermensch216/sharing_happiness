import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import { useUi } from '../../store'
import { Icon, CircleCheck, RotateCcw, TriangleAlert } from '../../components/icons'

type Level = 'none' | 'refresh' | 'restart'
type Impact = { level: Level; reasons: string[] }
type Commit = { sha: string; date: string; subject: string }
type Status = {
  supported: boolean; reason: string; local: boolean; current: Commit | null; restart_required: boolean
  job: { state: 'idle' | 'running' | 'done' | 'failed'; step: string; error: string; result: Impact | null }
}
type Check = { available: boolean; behind: number; target: string; commits: Commit[]; impact: Impact | null; blockers: string[] }

const AFTER: Record<Level, string> = {
  restart: '업데이트 후 프로그램 재실행이 필요합니다',
  refresh: '재실행 없이, 업데이트 후 화면 새로고침만 하면 됩니다',
  none: '업데이트 후 재실행이 필요 없습니다',
}

function RestartGuide() {
  return (
    <div role="alert" className="space-y-1.5 rounded-xl border p-3 text-sm" style={{ borderColor: 'var(--warn)' }}>
      <b className="flex items-center gap-1.5" style={{ color: 'var(--warn)' }}><Icon as={TriangleAlert} size={16} />프로그램을 재실행해 주세요</b>
      <p>업데이트를 받았지만, 지금 켜져 있는 프로그램은 아직 이전 버전입니다.</p>
      <ol className="list-decimal space-y-0.5 pl-5">
        <li>하던 작업을 저장하고, 프로그램을 켤 때 열린 <b>검은 창을 닫습니다.</b></li>
        <li>설치 폴더의 <code>start.bat</code> (함께 쓰는 중이면 <code>start_lan.bat</code>)을 다시 실행합니다.</li>
        <li>화면이 열리면 업데이트가 끝난 것입니다. 이 안내는 자동으로 사라집니다.</li>
      </ol>
    </div>
  )
}

export function UpdatePanel() {
  const ui = useUi(); const qc = useQueryClient()
  const status = useQuery({
    queryKey: ['update-status'], queryFn: () => api.get<Status>('/api/update/status'),
    refetchInterval: q => q.state.data?.job.state === 'running' ? 2000 : false,
  })
  const [check, setCheck] = useState<Check | null>(null)
  const [busy, setBusy] = useState<'check' | 'apply' | null>(null)
  const [error, setError] = useState('')

  const s = status.data
  const job = s?.job
  const running = job?.state === 'running' || busy === 'apply'

  const runCheck = async () => {
    setBusy('check'); setError(''); setCheck(null)
    try { setCheck(await api.post<Check>('/api/update/check')) }
    catch (e: any) { setError(e.message) } finally { setBusy(null) }
  }
  const apply = async (target: string) => {
    setBusy('apply'); setError('')
    try {
      await api.post('/api/update/apply', { target })
      setCheck(null)
      await status.refetch()
      qc.invalidateQueries({ queryKey: ['audit'] })
    } catch (e: any) { setError(e.message); ui.toast('error', e.message) } finally { setBusy(null) }
  }

  if (status.isError) return (
    <section className="card max-w-2xl space-y-2 p-4">
      <h2 className="font-bold">프로그램 업데이트</h2>
      <p className="text-sm" style={{ color: 'var(--warn)' }}>업데이트 상태를 불러오지 못했습니다. 프로그램을 재실행한 뒤 다시 열어 주세요.</p>
    </section>
  )
  if (!s) return <div role="status" aria-busy="true" className="skeleton h-40 max-w-2xl" />

  const muted = { color: 'var(--muted)' }
  return (
    <section className="card max-w-2xl space-y-3 p-4" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">프로그램 업데이트</h2>
        {s.supported && s.local &&
          <button className="btn btn-sm" disabled={!!busy || running} onClick={runCheck}>
            <Icon as={RotateCcw} size={15} className={busy === 'check' ? 'animate-spin' : ''} />{busy === 'check' ? '확인하는 중…' : '업데이트 확인'}
          </button>}
      </div>

      {s.current && <div className="text-sm">
        <span style={muted}>현재 버전</span> <code>{s.current.sha}</code> <span style={muted}>({s.current.date})</span>
        <p className="text-xs" style={muted}>{s.current.subject}</p>
      </div>}

      {!s.supported && <p className="text-sm" style={{ color: 'var(--warn)' }}>{s.reason}</p>}
      {s.supported && !s.local && <p className="text-sm" style={muted}>업데이트는 프로그램이 설치된 PC에서 진행할 수 있습니다.</p>}

      {running && <p role="status" className="flex items-center gap-2 text-sm font-semibold">
        <Icon as={RotateCcw} size={16} className="animate-spin" />{job?.state === 'running' && job.step ? job.step : '업데이트를 시작하는 중'}…
      </p>}

      {!running && job?.state === 'failed' && <div role="alert" className="text-sm" style={{ color: 'var(--warn)' }}>
        <b>업데이트하지 못했습니다.</b>
        <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap font-sans text-xs">{job.error}</pre>
      </div>}

      {!running && s.restart_required && <RestartGuide />}
      {!running && !s.restart_required && !check?.available && job?.state === 'done' && job.result && <div className="space-y-2 rounded-xl border p-3 text-sm" style={{ borderColor: 'var(--sage)' }}>
        <b className="flex items-center gap-1.5" style={{ color: 'var(--sage)' }}><Icon as={CircleCheck} size={16} />업데이트를 마쳤습니다</b>
        {job.result.level === 'refresh'
          ? <><p>재실행은 필요 없습니다. 화면을 새로고침하면 새 버전이 보입니다.</p>
            <button className="btn btn-sm btn-primary" onClick={() => location.reload()}>지금 새로고침</button></>
          : <p>재실행할 필요 없이 그대로 사용하시면 됩니다.</p>}
      </div>}

      {error && <p role="alert" className="text-sm" style={{ color: 'var(--warn)' }}>{error}</p>}

      {!running && check && !check.available && <p className="flex items-center gap-1.5 text-sm" style={{ color: 'var(--sage)' }}>
        <Icon as={CircleCheck} size={16} />최신 버전입니다.
      </p>}

      {!running && check?.available && check.impact && <div className="space-y-3 rounded-xl border p-3 text-sm" style={{ borderColor: 'var(--line)' }}>
        <b>새 업데이트 {check.behind}건</b>
        <ul className="max-h-48 space-y-1 overflow-auto">
          {check.commits.map(c => <li key={c.sha} className="flex gap-2"><span className="shrink-0 text-xs tabular-nums" style={muted}>{c.date}</span><span>{c.subject}</span></li>)}
          {check.behind > check.commits.length && <li className="text-xs" style={muted}>외 {check.behind - check.commits.length}건</li>}
        </ul>
        <div className="space-y-1 rounded-lg p-2.5" style={{ background: 'var(--surface-2)' }}>
          <b style={{ color: check.impact.level === 'restart' ? 'var(--warn)' : 'var(--sage)' }}>{AFTER[check.impact.level]}</b>
          <ul className="list-disc space-y-0.5 pl-5 text-xs">{check.impact.reasons.map(r => <li key={r}>{r}</li>)}</ul>
        </div>
        {check.blockers.map(b => <p key={b} className="flex gap-1.5 text-xs" style={{ color: 'var(--warn)' }}><Icon as={TriangleAlert} size={14} />{b}</p>)}
        <button className="btn btn-primary" disabled={!!busy || check.blockers.length > 0} onClick={() => apply(check.target)}>지금 업데이트</button>
      </div>}

      <p className="text-xs" style={muted}>GitHub 저장소의 최신 버전을 확인합니다. 대상자·자원·배부 데이터는 그대로 두며, 업데이트 직전에 자동으로 백업합니다.</p>
    </section>
  )
}
