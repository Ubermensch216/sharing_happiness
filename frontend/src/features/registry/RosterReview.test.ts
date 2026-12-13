import { describe, expect, it } from 'vitest'
import { defaultScope, scopeCount, type RosterDiff } from './RosterReview'

function diff(missing: number, inDistricts: number, large: boolean, hasDistrict = true): RosterDiff {
  return {
    added: 0, updated: 0, restored: 0, unchanged: 0, skipped: 0, missing, linked_existing: 0, duplicates_in_file: 0,
    added_list: [], changed_list: [], restored_list: [], missing_list: [], errors: [], warnings: [],
    safeguard: {
      active_roster: 10, missing_all: missing, missing_in_file_districts: inDistricts, file_districts: hasDistrict ? ['가동'] : [],
      has_district_column: hasDistrict, missing_ratio: missing / 10, large_drop: large,
    },
  }
}

describe('명부 비교 안전장치', () => {
  it('대량 누락(일부 시트 의심)이면 기본은 알리기만', () => {
    expect(defaultScope(diff(6, 1, true))).toBe('none')
    expect(defaultScope(diff(0, 0, false))).toBe('none')
  })
  it('관리행정동 열이 있으면 기본은 파일의 동 범위만, 없으면 전체', () => {
    expect(defaultScope(diff(2, 1, false))).toBe('districts')
    expect(defaultScope(diff(2, 0, false, false))).toBe('all')
  })
  it('범위별 분류 인원', () => {
    const d = diff(3, 1, false)
    expect([scopeCount(d, 'none'), scopeCount(d, 'districts'), scopeCount(d, 'all')]).toEqual([0, 1, 3])
  })
})
