import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api'
import { DEFAULT_PROTECTION_CLASSES, TYPE_META, TYPE_ORDER } from '../design/tokens'
import type { CodeTable } from '../types'

/** 코드표(유형·세부분류·보호구분·행정동). 기준 정보에서 바뀌므로 그쪽에서 이 쿼리를 무효화한다. */
export function useCodes() {
  return useQuery({ queryKey: ['codes'], queryFn: () => api.get<CodeTable>('/api/codes'), staleTime: Infinity }).data
}

/** 동적 자원 유형·세부분류·보호구분 조회용 헬퍼(초기 로딩 전에는 기본 메타데이터로 폴백). */
export function useTypeMeta() {
  const codes = useCodes()
  return useMemo(() => {
    const types = codes?.types?.length
      ? codes.types.map(t => ({ ...t, short: t.short || TYPE_META[t.code]?.short || t.name }))
      : TYPE_ORDER.map(code => ({ code, name: TYPE_META[code].name, short: TYPE_META[code].short, icon: '' }))
    const typeMap = new Map(types.map(t => [t.code, t]))
    const catMap = new Map<string, string>()
    if (codes) Object.values(codes.categories).flat().forEach(c => catMap.set(c.code, c.label))
    return {
      codes,
      types,
      typeOrder: types.map(t => t.code),
      protectionClasses: codes?.protection_classes?.length ? codes.protection_classes : DEFAULT_PROTECTION_CLASSES,
      getType: (code: string) => typeMap.get(code) ?? TYPE_META[code] ?? { name: String(code || ''), short: String(code || '?'), icon: '' },
      catLabel: (code: string) => catMap.get(code) ?? code,
    }
  }, [codes])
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

/** 유형에 따른 세부분류 선택 상자. */
export function CategorySelect({ codes, type, value, onChange, emptyLabel = '(자동: 기타)', disabled }: {
  codes?: CodeTable; type: string; value: string; onChange: (v: string) => void; emptyLabel?: string; disabled?: boolean
}) {
  const opts = codes?.categories[type] ?? []
  return (
    <select className="input" value={value} disabled={disabled} onChange={e => onChange(e.target.value)} aria-label="세부분류">
      <option value="">{emptyLabel}</option>
      {opts.map(o => <option key={o.code} value={o.code}>{o.label}</option>)}
    </select>
  )
}
