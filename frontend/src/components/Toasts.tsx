import { useUi } from '../store'

export function Toasts() {
  const { toasts, dismissToast } = useUi()
  return (
    <div className="fixed bottom-4 left-1/2 z-[70] flex w-[min(92vw,28rem)] -translate-x-1/2 flex-col gap-2" role="status" aria-live="polite">
      {toasts.map(t => (
        <div key={t.id} className="card appear flex items-start justify-between gap-3 px-4 py-3 text-sm"
          style={{ borderColor: t.kind === 'error' ? 'var(--danger)' : t.kind === 'ok' ? 'var(--sage)' : 'var(--line)' }}>
          <span>{t.kind === 'error' ? '⚠️ ' : t.kind === 'ok' ? '✅ ' : ''}{t.text}</span>
          <button className="font-bold" aria-label="알림 닫기" onClick={() => dismissToast(t.id)}>✕</button>
        </div>
      ))}
    </div>
  )
}
