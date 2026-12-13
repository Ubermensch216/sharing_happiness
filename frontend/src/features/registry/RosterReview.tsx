import { useState } from 'react'
import { Modal } from '../../components/ui'
import { Icon, TriangleAlert } from '../../components/icons'

export interface FieldChange { field: string; label: string; before: string; after: string }
interface ChangedPerson { person_id: number; row: number; name: string; rrn_display: string; linked_existing: boolean; changes: FieldChange[]; dropped_reason?: string }
interface MissingPerson {
  person_id: number; name: string; rrn_display: string; district: string; qualification: string
  in_file_district: boolean; open_requests: number; drafts: number; confirmed: number
}
export interface RosterDiff {
  added: number; updated: number; restored: number; unchanged: number; skipped: number; missing: number
  linked_existing: number; duplicates_in_file: number
  added_list: { row: number; name: string; rrn_display: string; district: string; qualification: string }[]
  changed_list: ChangedPerson[]; restored_list: ChangedPerson[]; missing_list: MissingPerson[]
  errors: { row: number; reason: string }[]; warnings: { row: number; reason: string }[]
  safeguard: {
    active_roster: number; missing_all: number; missing_in_file_districts: number; file_districts: string[]
    has_district_column: boolean; missing_ratio: number; large_drop: boolean
  }
}
export type DropScope = 'none' | 'districts' | 'all'

/** 사용자가 고른 범위에서 실제로 '명단 제외'될 인원(서버가 같은 수인지 다시 확인한다). */
export function scopeCount(d: RosterDiff, scope: DropScope): number {
  return scope === 'all' ? d.safeguard.missing_all : scope === 'districts' ? d.safeguard.missing_in_file_districts : 0
}

/** 기본 범위: 없어진 사람이 없거나 일부 시트 의심(대량 누락)이면 '알리기만', 관리행정동 열이 있으면 그 동 범위만. */
export function defaultScope(d: RosterDiff): DropScope {
  if (d.missing === 0 || d.safeguard.large_drop) return 'none'
  return d.safeguard.has_district_column ? 'districts' : 'all'
}

function Changes({ list }: { list: FieldChange[] }) {
  return (
    <ul className="mt-0.5 space-y-0.5">
      {list.map(c => (
        <li key={c.field}><span style={{ color: 'var(--muted)' }}>{c.label}:</span>{' '}
          <span className="line-through opacity-70">{c.before || '(빈 값)'}</span> → <b>{c.after || '(빈 값)'}</b></li>
      ))}
    </ul>
  )
}

/** 대상자 명부 업로드 비교 결과 확인 창. 적용 전에 추가·변경·복원·없어짐을 보여 주고 명단 제외 범위를 확인받는다. */
export function RosterReviewDialog({ fileName, diff, onCancel, onApply }: {
  fileName: string; diff: RosterDiff; onCancel: () => void; onApply: (scope: DropScope, expected: number) => void
}) {
  const [scope, setScope] = useState<DropScope>(() => defaultScope(diff))
  const [ack, setAck] = useState(false)
  const sg = diff.safeguard
  const n = scopeCount(diff, scope)
  const needAck = scope !== 'none' && sg.large_drop
  const outOfScope = diff.missing_list.filter(m => scope === 'districts' && !m.in_file_district).length
  const pendingConfirmed = diff.missing_list.filter(m => scope === 'all' || (scope === 'districts' && m.in_file_district)).reduce((s, m) => s + m.confirmed, 0)
  const stat = (label: string, v: number, color?: string) => (
    <div className="rounded-xl p-2 text-center" style={{ background: 'var(--surface-2)' }}>
      <div className="text-xl font-bold" style={color && v ? { color } : undefined}>{v}</div><div className="text-xs">{label}</div>
    </div>
  )
  return (
    <Modal title={`대상자 명부 비교: ${fileName}`} wide="xl" onClose={onCancel}>
      <div className="space-y-3 text-sm">
        <p style={{ color: 'var(--muted)' }}>현재 등록된 대상자와 비교한 결과입니다. 확인 후 <b>적용</b>을 눌러야 반영됩니다.</p>
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
          {stat('추가', diff.added, 'var(--sage)')}{stat('변경', diff.updated, 'var(--accent)')}{stat('복원', diff.restored, 'var(--sage)')}
          {stat('변경 없음', diff.unchanged)}{stat('없어짐', diff.missing, 'var(--warn)')}{stat('오류 행', diff.skipped, 'var(--danger)')}
        </div>

        {diff.changed_list.length > 0 && (
          <details open className="rounded-xl p-2" style={{ border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer font-semibold">달라진 대상자 {diff.changed_list.length}명</summary>
            <ul className="mt-2 max-h-56 space-y-1.5 overflow-auto text-xs">
              {diff.changed_list.map(c => (
                <li key={c.person_id} className="rounded-lg p-2" style={{ background: 'var(--surface-2)' }}>
                  <b>{c.name}</b> <span className="font-mono">{c.rrn_display}</span>
                  {c.linked_existing && <span className="chip ml-1" title="주민번호 없이 등록돼 있던 대상자와 이름·생년월일로 연결">기존 대상자와 연결</span>}
                  <Changes list={c.changes} />
                </li>
              ))}
            </ul>
          </details>
        )}
        {diff.restored_list.length > 0 && (
          <details open className="rounded-xl p-2" style={{ border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer font-semibold">다시 등장해 자동 복원될 대상자 {diff.restored_list.length}명</summary>
            <ul className="mt-2 max-h-40 space-y-1.5 overflow-auto text-xs">
              {diff.restored_list.map(c => (
                <li key={c.person_id} className="rounded-lg p-2" style={{ background: 'var(--surface-2)' }}>
                  <b>{c.name}</b> <span className="font-mono">{c.rrn_display}</span>
                  {c.dropped_reason && <span className="ml-1" style={{ color: 'var(--muted)' }}>(제외 사유: {c.dropped_reason})</span>}
                  {c.changes.length > 0 && <Changes list={c.changes} />}
                </li>
              ))}
            </ul>
          </details>
        )}
        {diff.added_list.length > 0 && (
          <details className="rounded-xl p-2" style={{ border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer font-semibold">새 대상자 {diff.added_list.length}명</summary>
            <ul className="mt-2 max-h-40 space-y-0.5 overflow-auto text-xs">
              {diff.added_list.map(a => <li key={a.rrn_display + a.row}>{a.row}행 · <b>{a.name}</b> <span className="font-mono">{a.rrn_display}</span> · {a.district || '-'} · {a.qualification || '-'}</li>)}
            </ul>
          </details>
        )}

        {diff.missing > 0 && (
          <section className="space-y-2 rounded-xl p-3" style={{ background: 'var(--accent-soft)' }}>
            <h4 className="font-bold">엑셀에서 없어진 대상자 {diff.missing}명</h4>
            <ul className="max-h-48 space-y-0.5 overflow-auto text-xs">
              {diff.missing_list.map(m => (
                <li key={m.person_id} style={scope === 'districts' && !m.in_file_district ? { opacity: 0.55 } : undefined}>
                  <b>{m.name}</b> <span className="font-mono">{m.rrn_display}</span> · {m.district || '-'} · {m.qualification || '-'}
                  {m.open_requests > 0 && <span className="chip ml-1">진행 중 요청 {m.open_requests}</span>}
                  {m.drafts > 0 && <span className="chip ml-1">초안 {m.drafts}</span>}
                  {m.confirmed > 0 && <span className="chip ml-1" style={{ color: 'var(--warn)' }}>확정 대기 {m.confirmed}</span>}
                  {sg.has_district_column && !m.in_file_district && <span className="ml-1" style={{ color: 'var(--muted)' }}>(파일에 없는 동)</span>}
                </li>
              ))}
            </ul>
            {sg.large_drop && (
              <p role="alert" className="font-semibold" style={{ color: 'var(--danger)' }}>
                <Icon as={TriangleAlert} size={15} /> 기존 지원 대상 {sg.active_roster}명 중 {sg.missing_all}명({Math.round(sg.missing_ratio * 100)}%)이 파일에 없습니다. 일부 시트(일부 동)만 올린 것은 아닌지 확인하세요.
              </p>
            )}
            <fieldset className="space-y-1">
              <legend className="mb-1 font-semibold">없어진 대상자 처리</legend>
              <label className="flex items-center gap-2"><input type="radio" name="drop-scope" checked={scope === 'none'} onChange={() => setScope('none')} />알리기만 하고 그대로 둠</label>
              <label className="flex items-center gap-2" style={!sg.has_district_column ? { opacity: 0.5 } : undefined}>
                <input type="radio" name="drop-scope" disabled={!sg.has_district_column} checked={scope === 'districts'} onChange={() => setScope('districts')} />
                파일에 있는 관리행정동({sg.file_districts.join(', ') || '없음'}) 소속만 명단 제외 ({sg.missing_in_file_districts}명)
              </label>
              <label className="flex items-center gap-2"><input type="radio" name="drop-scope" checked={scope === 'all'} onChange={() => setScope('all')} />없어진 대상자 모두 명단 제외 ({sg.missing_all}명)</label>
            </fieldset>
            {scope !== 'none' && (
              <p className="text-xs" style={{ color: 'var(--muted)' }}>
                명단 제외는 삭제가 아닙니다. 요청·배부 이력은 남고 매칭 보드·AI 자동 배치·상담 추천에서만 빠지며, [대상자] 목록의 ‘명단 제외’에서 언제든 복원할 수 있습니다.
                아직 확정 전인 초안 배부는 지워집니다.{pendingConfirmed > 0 && <b style={{ color: 'var(--warn)' }}> 확정됐지만 아직 배부 완료 전인 {pendingConfirmed}건은 그대로 두니 [배부 현황]에서 완료·취소를 직접 정하세요.</b>}
                {outOfScope > 0 && ` 범위 밖 ${outOfScope}명은 그대로 둡니다.`}
              </p>
            )}
            {needAck && (
              <label className="flex items-center gap-2 font-semibold"><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />전체 명단 파일이 맞고, {n}명을 명단 제외로 분류합니다</label>
            )}
          </section>
        )}

        {(diff.errors.length > 0 || diff.warnings.length > 0) && (
          <details className="rounded-xl p-2" style={{ border: '1px solid var(--line)' }}>
            <summary className="cursor-pointer font-semibold" style={{ color: diff.errors.length ? 'var(--danger)' : 'var(--warn)' }}>오류 {diff.errors.length}행(건너뜀) · 확인 필요 {diff.warnings.length}건</summary>
            <ul className="mt-1 max-h-40 space-y-0.5 overflow-auto text-xs">
              {diff.errors.map((e, i) => <li key={`e${i}`} style={{ color: 'var(--danger)' }}>{e.row}행: {e.reason}</li>)}
              {diff.warnings.map((w, i) => <li key={`w${i}`} style={{ color: 'var(--warn)' }}>{w.row}행: {w.reason}</li>)}
            </ul>
          </details>
        )}

        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onCancel}>취소</button>
          <button className="btn btn-primary" disabled={needAck && !ack} onClick={() => onApply(scope, n)}>
            적용 (추가 {diff.added} · 변경 {diff.updated} · 복원 {diff.restored}{scope !== 'none' ? ` · 명단 제외 ${n}` : ''})
          </button>
        </div>
      </div>
    </Modal>
  )
}
