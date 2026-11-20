import { useQuery } from '@tanstack/react-query'
import { api } from '../api'
import type { CodeTable } from '../types'

/** 코드표(유형·세부분류·보호구분·행정동). 보호구분·행정동은 설정 > 기준 정보에서 바뀌므로 그쪽에서 이 쿼리를 무효화한다. */
export function useCodes() {
  return useQuery({ queryKey: ['codes'], queryFn: () => api.get<CodeTable>('/api/codes'), staleTime: Infinity }).data
}

/** 기준 정보의 행정동 목록에서 고르는 선택 상자. 목록에 없는 기존 값(예전 데이터)도 잃지 않도록 그대로 보여 준다. */
export function DistrictSelect({ value, districts, onChange, disabled }: { value: string; districts: string[]; onChange: (v: string) => void; disabled?: boolean }) {
  const opts = value && !districts.includes(value) ? [...districts, value] : districts
  return (
    <select className="input" value={value} disabled={disabled} onChange={e => onChange(e.target.value)}>
      <option value="">선택 안 함</option>
      {opts.map(d => <option key={d} value={d}>{d}</option>)}
    </select>
  )
}
