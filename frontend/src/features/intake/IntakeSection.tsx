import { useUi, type IntakeTab } from '../../store'
import { Icon, ClipboardPen, Plus, type LucideIcon } from '../../components/icons'
import RegistryPage, { useCount } from '../registry/RegistryPage'
import IntakePage from './IntakePage'

const TABS: [IntakeTab, LucideIcon, string][] = [['new', Plus, '새 상담'], ['requests', ClipboardPen, '요청 내역']]

/** '지원 상담' 메뉴: 접수(새 상담)와 접수된 요청 목록(요청 내역)을 탭으로 묶는다. */
export default function IntakeSection() {
  const ui = useUi()
  const tab = ui.intakeTab
  const count = useCount('requests')
  return (
    <div>
      <div role="tablist" aria-label="지원 상담 항목" className="mb-3 flex flex-wrap gap-1.5">
        {TABS.map(([k, TabIcon, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`btn ${tab === k ? 'btn-primary' : ''}`}
            onClick={() => ui.set({ intakeTab: k, registryFilter: null })}>
            <Icon as={TabIcon} size={16} />{label}
            {k === 'requests' && count !== undefined && <span className="chip" style={tab === k ? { background: 'transparent', color: 'inherit', borderColor: 'currentColor' } : undefined}>{count.toLocaleString()}</span>}
          </button>
        ))}
      </div>
      {/* 요청 내역을 보고 돌아와도 작성 중인 상담이 남도록 감추기만 한다 */}
      <div hidden={tab !== 'new'}><IntakePage /></div>
      {tab === 'requests' && <RegistryPage kind="requests" />}
    </div>
  )
}
