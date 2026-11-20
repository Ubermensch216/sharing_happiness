import type { TypeCode } from '../types'

/** 유형은 색이 아니라 아이콘(components/icons.tsx) + 글자로 구분한다. */
export const TYPE_META: Record<string, { name: string; short: string }> = {
  MF: { name: '식사식품지원', short: '식품' },
  HS: { name: '주거관련지원', short: '주거' },
  CS: { name: '현금상품권지원', short: '현금' },
  ES: { name: '생필품지원', short: '생필품' },
  MD: { name: '의료관련지원', short: '의료' },
  OS: { name: '기타서비스지원', short: '기타' },
}
export const TYPE_ORDER: TypeCode[] = ['MF', 'HS', 'CS', 'ES', 'MD', 'OS']

export const DEFAULT_PROTECTION_CLASSES = ['기초수급', '차상위', '일반']

/** 자원 카드 색 선택지(백엔드 codes.RESOURCE_COLORS 와 같은 키). 실제 색값은 index.css 의 --c-* */
export const RESOURCE_COLORS: { key: string; label: string }[] = [
  { key: 'sage', label: '초록' }, { key: 'clay', label: '주황' }, { key: 'amber', label: '황토' }, { key: 'sky', label: '하늘' },
  { key: 'indigo', label: '남색' }, { key: 'plum', label: '자주' }, { key: 'rose', label: '분홍' }, { key: 'slate', label: '회색' },
]
export const colorVar = (key?: string) => `var(--c-${key && RESOURCE_COLORS.some(c => c.key === key) ? key : 'default'})`

export const PROTECTION_STYLE: Record<string, string> = {
  기초수급: 'bg-[var(--prot-1)] text-[var(--prot-1-fg)]',
  차상위: 'bg-[var(--prot-2)] text-[var(--prot-2-fg)]',
  일반: 'bg-[var(--prot-3)] text-[var(--prot-3-fg)]',
}

export const REQUEST_STATUS_LABEL: Record<string, string> = {
  open: '대기', matched: '일부 해결', fulfilled: '해결', closed: '담당자 종결',
}

export const ALLOCATION_STATUS_LABEL: Record<string, string> = {
  draft: '초안', confirmed: '확정', delivered: '배부완료', cancelled: '취소',
}

export const STATUS_LABEL: Record<string, string> = {
  ...REQUEST_STATUS_LABEL, ...ALLOCATION_STATUS_LABEL,
}

export const VIOLATION_LABEL: Record<string, string> = {
  COOLDOWN: '쿨다운', MONTH_LIMIT: '월 최대', NO_STOCK: '재고 없음', EXPIRED: '유통기한 만료',
  TYPE_MISMATCH: '유형 불일치', REQUEST_CLOSED: '처리된 요청', REQUEST_DRAFTED: '이미 초안 있음', DUPLICATE_TYPE_DRAFT: '같은 유형 초안',
  VERSION_CONFLICT: '다른 사용자가 변경', MISSING: '삭제됨',
}

/** 자원 ID 표시 형식 (예: 자원-00001) */
export const resourceCode = (id: number) => `자원-${String(id).padStart(5, '0')}`

/** 적합도 0~100 → 발광 세기(0~1) */
export const glow = (score: number) => Math.max(0, Math.min(1, (score - 30) / 60))
