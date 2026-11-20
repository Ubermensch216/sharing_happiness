import { useUi } from '../store'
import { Icon, TriangleAlert, CircleCheck, X } from './icons'

export function Toasts() {
  const { toasts, dismissToast } = useUi()
  return (
    <div className="fixed bottom-4 left-1/2 z-[70] flex w-[min(92vw,28rem)] -translate-x-1/2 flex-col gap-2" role="status" aria-live="polite">
      {toasts.map(t => (
        <div key={t.id} className="card appear flex items-start justify-between gap-3 px-4 py-3 text-sm"
          style={{ borderColor: t.kind === 'error' ? 'var(--danger)' : t.kind === 'ok' ? 'var(--sage)' : 'var(--line)' }}>
          <span className="flex items-start gap-2">
            {t.kind === 'error' && <Icon as={TriangleAlert} size={18} className="mt-0.5" style={{ color: 'var(--danger)' }} />}
            {t.kind === 'ok' && <Icon as={CircleCheck} size={18} className="mt-0.5" style={{ color: 'var(--sage)' }} />}
            <span>{t.text}</span>
          </span>
          <button aria-label="알림 닫기" onClick={() => dismissToast(t.id)}><Icon as={X} size={16} /></button>
        </div>
      ))}
    </div>
  )
}
