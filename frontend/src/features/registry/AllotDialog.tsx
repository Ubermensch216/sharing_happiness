import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, won } from '../../api'
import { VIOLATION_LABEL, resourceCode } from '../../design/tokens'
import { useUi } from '../../store'
import type { AllocationData, Candidate, PersonCardData, ResourceCardData } from '../../types'
import { Empty, Modal, ProtChip, QtyStepper, TypeChip } from '../../components/ui'
import { Check, Icon, Truck, TriangleAlert, Zap } from '../../components/icons'

type Cand = Candidate & { request_id: number; request: PersonCardData }
interface Out { items: Cand[]; resource: ResourceCardData }

/**
 * 입고 즉시 배분: 자원 하나를 기다리는 요청자들에게 바로 나눠 확정한다.
 * 적격 후보를 점수순으로 보여 주고, 남은 수량만큼 위에서부터 미리 체크해 둔다.
 */
export function AllotDialog({ resourceId, onClose }: { resourceId: number; onClose: () => void }) {
  const ui = useUi(); const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['allot', resourceId, ui.month, ui.strategy],
    queryFn: () => api.post<Out>('/api/match/candidates', { resource_id: resourceId, month: ui.month, strategy: ui.strategy, with_requests: true }),
    staleTime: 0,
  })
  const [showBlocked, setShowBlocked] = useState(false)
  const [picked, setPicked] = useState<Record<number, number> | null>(null)   // request_id → 수량
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<{ allocs: AllocationData[]; failed: string[] } | null>(null)
  const [delivered, setDelivered] = useState<Set<number>>(new Set())

  const res = q.data?.resource
  const free = res?.qty_free ?? 0
  const eligible = useMemo(() => (q.data?.items ?? []).filter(c => c.eligible), [q.data])
  const blocked = useMemo(() => (q.data?.items ?? []).filter(c => !c.eligible && c.overridable && !c.violations.some(v => v.code === 'TYPE_MISMATCH')), [q.data])   // 다른 유형을 원하는 요청은 제외

  // 처음 열 때: 점수 높은 적격 후보부터 남은 수량만큼 1개씩 미리 선택
  const sel = picked ?? Object.fromEntries(eligible.slice(0, free).map(c => [c.request_id, 1]))
  const total = Object.values(sel).reduce((a, b) => a + b, 0)
  const byId = useMemo(() => new Map((q.data?.items ?? []).map(c => [c.request_id, c])), [q.data])
  const needsNote = Object.keys(sel).some(id => !byId.get(+id)?.eligible)
  const over = total > free

  const toggle = (id: number) => setPicked(() => {
    const n = { ...sel }
    if (n[id]) delete n[id]; else n[id] = 1
    return n
  })
  const setQty = (id: number, v: number) => setPicked({ ...sel, [id]: v })

  const run = async () => {
    if (!res) return
    setBusy(true)
    const failed: string[] = []
    const drafts: AllocationData[] = []
    try {
      for (const [rid, qty] of Object.entries(sel)) {
        const c = byId.get(+rid)!
        try {
          const d = await api.post<AllocationData>('/api/allocations/drafts', {
            request_id: +rid, resource_id: res.id, qty, month: ui.month,
            rule_override_note: c.eligible ? '' : note.trim(),
          })
          drafts.push(d)
        } catch (e: any) {
          failed.push(`${c.request.name}: ${e instanceof ApiError && e.violations.length ? e.violations.map(v => v.message).join(', ') : e.message}`)
        }
      }
      const allocs: AllocationData[] = []
      if (drafts.length) {
        const cm = await api.post<{ confirmed: number[]; conflicts: { draft_id: number; problems: { message: string }[] }[] }>(
          '/api/allocations/commit', { draft_ids: drafts.map(d => d.id), month: ui.month, expected_versions: { [res.id]: res.version } })
        for (const c of cm.conflicts) {
          await api.del(`/api/allocations/drafts/${c.draft_id}`).catch(() => {})   // 확정 못 한 건은 남기지 않는다
          failed.push(`${drafts.find(d => d.id === c.draft_id)?.person_name}: ${c.problems.map(p => p.message).join(', ')}`)
        }
        allocs.push(...drafts.filter(d => cm.confirmed.includes(d.id)).map(d => ({ ...d, status: 'confirmed' })))
      }
      setDone({ allocs, failed })
      if (allocs.length) ui.toast('ok', `${allocs.length}명에게 배부를 확정했습니다`)
    } catch (e: any) {
      ui.toast('error', e.message)
    } finally {
      setBusy(false)
      qc.invalidateQueries({ queryKey: ['manage'] }); qc.invalidateQueries({ queryKey: ['board'] }); qc.invalidateQueries({ queryKey: ['dashboard'] })
    }
  }

  const deliverAll = async () => {
    if (!done) return
    setBusy(true)
    try {
      for (const a of done.allocs.filter(a => !delivered.has(a.id))) {
        await api.post(`/api/allocations/${a.id}/deliver`)
        setDelivered(s => new Set(s).add(a.id))
      }
      ui.toast('ok', '배부완료로 처리했습니다')
      qc.invalidateQueries({ queryKey: ['manage'] })
    } catch (e: any) { ui.toast('error', e.message) } finally { setBusy(false) }
  }

  const title = res ? `받을 사람 고르기 · ${res.description}` : '받을 사람 고르기'

  if (done) {
    return (
      <Modal title={title} wide onClose={onClose}>
        <p className="mb-3 text-sm font-bold">{done.allocs.length ? `${done.allocs.length}명에게 배부를 확정했습니다.` : '확정된 배부가 없습니다.'}</p>
        {done.allocs.length > 0 && (
          <ul className="mb-3 space-y-1.5">
            {done.allocs.map(a => (
              <li key={a.id} className="flex items-center justify-between rounded-xl px-3 py-2 text-sm" style={{ border: '1px solid var(--line)' }}>
                <span><b>{a.person_name}</b> <span style={{ color: 'var(--muted)' }}>· {a.district} · ×{a.qty}</span></span>
                {delivered.has(a.id) && <span className="chip"><Icon as={Check} size={12} />배부완료</span>}
              </li>
            ))}
          </ul>
        )}
        {done.failed.length > 0 && (
          <div className="mb-3 rounded-lg p-2 text-xs font-semibold" style={{ background: 'var(--accent-soft)', color: 'var(--warn)' }}>
            {done.failed.map((f, i) => <div key={i}><Icon as={TriangleAlert} size={13} /> {f}</div>)}
          </div>
        )}
        <div className="flex justify-end gap-2">
          {done.allocs.length > 0 && delivered.size < done.allocs.length && (
            <button className="btn btn-sage" disabled={busy} onClick={deliverAll}><Icon as={Truck} size={15} />모두 배부완료 처리</button>
          )}
          <button className="btn btn-primary" onClick={onClose}>닫기</button>
        </div>
      </Modal>
    )
  }

  const row = (c: Cand) => {
    const on = !!sel[c.request_id]
    const r = c.request
    return (
      <li key={c.request_id} className="flex flex-wrap items-center gap-3 rounded-xl px-3 py-2"
        style={{ border: `1px solid ${on ? 'var(--sage)' : 'var(--line)'}`, background: on ? 'var(--sage-soft)' : undefined }}>
        <input type="checkbox" className="h-4 w-4" checked={on} onChange={() => toggle(c.request_id)} aria-label={`${r.name} 선택`} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5 text-sm">
            <b>{r.name}</b><ProtChip value={r.protection_class} />
            <span className="text-xs" style={{ color: 'var(--muted)' }}>{r.district} · {r.wait_days}일 대기</span>
            {!c.eligible && c.violations.map(v => (
              <span key={v.code} className="chip" style={{ color: 'var(--warn)' }} title={v.message}><Icon as={TriangleAlert} size={12} />{VIOLATION_LABEL[v.code] ?? v.code}</span>
            ))}
          </div>
          <div className="truncate text-xs" style={{ color: 'var(--muted)' }}>{r.detail || '요청 내용 없음'}</div>
        </div>
        <span className="chip">{Math.round(c.score)}점</span>
        {on && <QtyStepper value={sel[c.request_id]} max={free} onChange={v => setQty(c.request_id, v)} />}
      </li>
    )
  }

  return (
    <Modal title={title} wide onClose={onClose}>
      {q.isLoading && <p className="text-sm">후보를 계산하는 중…</p>}
      {q.isError && <p className="text-sm" style={{ color: 'var(--warn)' }}>{(q.error as Error).message}</p>}
      {res && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="code-id">{resourceCode(res.id)}</span><TypeChip type={res.type} />
            <span>남은 수량 <b>{free}</b></span>
            {res.unit_price > 0 && <span style={{ color: 'var(--muted)' }}>· 개당 {won(res.unit_price)}</span>}
            <span style={{ color: 'var(--muted)' }}>· 받을 수 있는 대기자 <b>{eligible.length}</b>명</span>
          </div>
          {free === 0 ? (
            <Empty>남은 수량이 없습니다.</Empty>
          ) : eligible.length === 0 && !showBlocked ? (
            <Empty>
              <p className="mb-2">지금 이 자원을 받을 수 있는 대기 요청이 없습니다.</p>
              {blocked.length > 0 && <button className="btn btn-sm" onClick={() => setShowBlocked(true)}>규칙에 걸리는 요청 {blocked.length}건 보기</button>}
            </Empty>
          ) : (
            <>
              <p className="mb-2 text-xs" style={{ color: 'var(--muted)' }}>적합도 높은 순으로, 남은 수량만큼 미리 선택해 두었습니다. 체크를 바꿔 조정하세요.</p>
              <ul className="max-h-[52vh] space-y-1.5 overflow-y-auto pr-1">
                {eligible.map(row)}
                {showBlocked && blocked.map(row)}
              </ul>
              {!showBlocked && blocked.length > 0 && (
                <button className="mt-2 text-xs underline" style={{ color: 'var(--muted)' }} onClick={() => setShowBlocked(true)}>
                  규칙(쿨다운·월 한도 등)에 걸리는 요청 {blocked.length}건도 보기
                </button>
              )}
            </>
          )}
          {needsNote && (
            <div className="mt-3">
              <label className="block text-sm font-semibold" htmlFor="allot-note">규칙 예외 사유 (필수)</label>
              <input id="allot-note" className="input mt-1" value={note} onChange={e => setNote(e.target.value)} placeholder="예: 방문 확인 결과 긴급 상황" />
            </div>
          )}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm" style={{ color: over ? 'var(--warn)' : 'var(--muted)' }}>
              선택 <b>{Object.keys(sel).length}</b>명 · {total}개 / 남은 {free}개{over && ' — 남은 수량보다 많습니다'}
            </span>
            <div className="flex gap-2">
              <button className="btn" onClick={onClose}>나중에</button>
              <button className="btn btn-primary" disabled={busy || total === 0 || over || (needsNote && !note.trim())} onClick={run}>
                <Icon as={Zap} size={15} />{busy ? '확정 중…' : `${Object.keys(sel).length}명에게 배부 확정`}
              </button>
            </div>
          </div>
        </>
      )}
    </Modal>
  )
}
