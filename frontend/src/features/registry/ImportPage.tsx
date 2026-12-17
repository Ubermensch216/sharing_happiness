import { useUi, type Page } from '../../store'
import { Icon, ArrowLeft } from '../../components/icons'
import { ExcelImport } from './IntakeForms'

const BACK_LABEL: Partial<Record<Page, string>> = { persons: '대상자', resources: '자원', allocations: '배부 현황', board: '매칭 보드' }

/** 엑셀 가져오기. 메뉴 항목이 아니라 목록 화면의 버튼으로 열고, 열었던 화면으로 돌아간다. */
export default function ImportPage() {
  const ui = useUi()
  return (
    <div>
      <button type="button" className="btn btn-sm mb-3" onClick={() => ui.set({ page: ui.importFrom, registryFilter: null })}>
        <Icon as={ArrowLeft} size={16} />{BACK_LABEL[ui.importFrom] ?? '이전 화면'}(으)로 돌아가기
      </button>
      <ExcelImport />
    </div>
  )
}
