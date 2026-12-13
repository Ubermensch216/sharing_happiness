import { describe, expect, it } from 'vitest'
import { protectionForQualification, qualificationClass, rosterBody, rosterFormFrom, withCurrent } from './roster'

describe('대상자 명부 헬퍼', () => {
  it('자격명 목록으로 자격분류와 보호구분을 정한다(수급자 우선)', () => {
    expect(qualificationClass(['기초생계급여'])).toBe('수급자')
    expect(qualificationClass(['차상위계층확인'])).toBe('차상위')
    expect(qualificationClass(['모자가족', '기초주거급여'])).toBe('수급자')
    expect(qualificationClass(['없는자격'])).toBe('')
    expect(qualificationClass([])).toBe('')
    expect(protectionForQualification(['모자가족'], ['기초수급', '차상위', '일반'])).toBe('차상위')
    expect(protectionForQualification(['모자가족', '기초의료급여'], ['기초수급', '차상위', '일반'])).toBe('기초수급')
    expect(protectionForQualification(['기초의료급여'], ['일반'])).toBeNull()
  })

  it('주민번호 칸이 비어 있으면 보내지 않아 기존 값을 유지한다', () => {
    const f = rosterFormFrom({ qualifications: ['모자가족'], household_size: 3, rrn_display: '850505-2******' })
    expect(f.rrn).toBe('')
    const body = rosterBody(f)
    expect('rrn' in body).toBe(false)
    expect('head_rrn' in body).toBe(false)
    expect(body.household_size).toBe(3)
    expect(rosterBody({ ...f, rrn: '850505-2345678', household_size: '' })).toMatchObject({ rrn: '850505-2345678', household_size: null })
  })

  it('목록 밖 기존 값을 선택지에 남긴다', () => {
    expect(withCurrent(['a', 'b'], 'x')).toEqual(['a', 'b', 'x'])
    expect(withCurrent(['a', 'b'], 'a')).toEqual(['a', 'b'])
    expect(withCurrent(['a'], '')).toEqual(['a'])
  })
})
