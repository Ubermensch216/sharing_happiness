import type { TypeCode } from '../types'

/** 유형 6색 고정: 색 + 아이콘 + 글자 3중 표기(색만으로 구분하지 않음) */
export const TYPE_META: Record<TypeCode, { icon: string; name: string; short: string }> = {
  MF: { icon: '🍚', name: '식사식품지원', short: '식품' },
  HS: { icon: '🏠', name: '주거관련지원', short: '주거' },
  CS: { icon: '💳', name: '현금상품권지원', short: '현금' },
  ES: { icon: '🧴', name: '생필품지원', short: '생필품' },
  MD: { icon: '🏥', name: '의료관련지원', short: '의료' },
  OS: { icon: '✨', name: '기타서비스지원', short: '기타' },
}
export const TYPE_ORDER: TypeCode[] = ['MF', 'HS', 'CS', 'ES', 'MD', 'OS']

export const typeVar = (t: string) => `var(--t-${t})`
export const typeBg = (t: string) => `var(--t-${t}-bg)`

export const PROTECTION_STYLE: Record<string, string> = {
  기초수급: 'bg-[var(--prot-1)] text-[var(--prot-1-fg)]',
  차상위: 'bg-[var(--prot-2)] text-[var(--prot-2-fg)]',
  일반: 'bg-[var(--prot-3)] text-[var(--prot-3-fg)]',
}

export const VIOLATION_LABEL: Record<string, string> = {
  COOLDOWN: '쿨다운', MONTH_LIMIT: '월 최대', NO_STOCK: '재고 없음', EXPIRED: '유통기한 만료',
  TYPE_MISMATCH: '유형 불일치', REQUEST_CLOSED: '처리된 요청', REQUEST_DRAFTED: '이미 초안 있음', DUPLICATE_TYPE_DRAFT: '같은 유형 초안',
  VERSION_CONFLICT: '다른 사용자가 변경', MISSING: '삭제됨',
}

/** 적합도 0~100 → 발광 세기(0~1) */
export const glow = (score: number) => Math.max(0, Math.min(1, (score - 30) / 60))
