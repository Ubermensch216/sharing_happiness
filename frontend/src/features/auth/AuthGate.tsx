import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AUTH_REQUIRED_EVENT, api } from '../../api'
import { useUi } from '../../store'
import { Field } from '../../components/ui'
import { Icon, Leaf } from '../../components/icons'

export type UserRole = 'admin' | 'staff' | 'viewer'

export interface AuthUser {
  id: number
  username: string
  display_name: string
  role: UserRole
  active: boolean
  created_at?: string | null
}

export interface AuthStatus {
  configured: boolean
  authenticated: boolean
  multi_user?: boolean
  user?: AuthUser | null
  setup_allowed: boolean
  min_length: number
}

export const ROLE_LABEL: Record<UserRole, string> = { admin: '관리자', staff: '담당자', viewer: '조회자' }
const KEY = ['auth-status']

export function useAuthUser(): AuthUser | null {
  const { data } = useQuery({ queryKey: KEY, queryFn: () => api.get<AuthStatus>('/api/auth/status'), staleTime: Infinity })
  return data?.user ?? null
}

/** 로그인하기 전에는 앱을 아예 띄우지 않는다(데이터 조회가 시작되지 않게). */
export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const theme = useUi(s => s.theme)
  const status = useQuery({ queryKey: KEY, queryFn: () => api.get<AuthStatus>('/api/auth/status'), staleTime: Infinity })

  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  useEffect(() => {
    // 세션이 끝나면 화면에 남은 개인정보를 지우고 로그인 화면으로 돌아간다.
    const lock = () => {
      qc.removeQueries({ predicate: q => q.queryKey[0] !== KEY[0] })
      qc.setQueryData<AuthStatus>(KEY, s => s && { ...s, authenticated: false, user: null })
    }
    window.addEventListener(AUTH_REQUIRED_EVENT, lock)
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, lock)
  }, [qc])

  if (status.data?.authenticated) return <>{children}</>
  return (
    <main className="grid min-h-screen place-items-center px-4">
      <div className="card w-full max-w-sm space-y-4 p-6">
        <h1 className="flex items-center justify-center gap-2.5 text-2xl font-extrabold">
          <span className="brand-icon grid h-9 w-9 place-items-center rounded-xl" style={{ background: 'var(--sage)', color: '#fff' }}><Icon as={Leaf} size={22} /></span>
          <span className="brand-name">행복나눔</span>
        </h1>
        {status.data
          ? <PasswordForm status={status.data} onDone={() => status.refetch()} />
          : status.isError
            ? <p role="alert" className="text-center text-sm">서버에 연결할 수 없습니다. <button type="button" className="underline" onClick={() => status.refetch()}>다시 시도</button></p>
            : <div className="skeleton h-24" role="status" aria-label="불러오는 중" />}
      </div>
    </main>
  )
}

function PasswordForm({ status, onDone }: { status: AuthStatus; onDone: () => void }) {
  const first = !status.configured
  const multi = !!status.multi_user && !first
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (first && !status.setup_allowed) {
    return <p className="text-sm">아직 암호가 없습니다. 서버가 설치된 PC에서 <b>http://127.0.0.1</b> 주소로 접속해 먼저 암호를 정해 주세요.</p>
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (first && password !== again) { setError('두 암호가 서로 다릅니다'); return }
    setBusy(true); setError('')
    try {
      await api.post(first ? '/api/auth/setup' : '/api/auth/login',
        first ? { password } : { password, ...(multi || username.trim() ? { username: username.trim() } : {}) })
      onDone()
    }
    catch (err: any) { setError(err.message); setPassword(''); setAgain('') }
    finally { setBusy(false) }
  }

  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-center text-sm" style={{ color: 'var(--muted)' }}>
        {first ? '처음 실행입니다. 관리자 암호를 정해 주세요.' : multi ? '아이디와 암호를 입력하세요.' : '암호를 입력하세요.'}
      </p>
      {multi && (
        <Field label="아이디">
          <input className="input" type="text" autoFocus required value={username} maxLength={40}
            autoComplete="username" placeholder="예: admin" onChange={e => setUsername(e.target.value)} />
        </Field>
      )}
      <Field label="암호">
        <input className="input" type="password" autoFocus={!multi} required value={password} maxLength={128}
          autoComplete={first ? 'new-password' : 'current-password'} onChange={e => setPassword(e.target.value)} />
      </Field>
      {first && (
        <>
          <Field label="암호 확인">
            <input className="input" type="password" required value={again} maxLength={128} autoComplete="new-password" onChange={e => setAgain(e.target.value)} />
          </Field>
          <p className="text-xs" style={{ color: 'var(--muted)' }}>{status.min_length}자 이상, 글자·숫자·기호 중 두 가지 이상.</p>
        </>
      )}
      {error && <p role="alert" className="text-sm font-semibold" style={{ color: 'var(--accent)' }}>{error}</p>}
      <button className="btn btn-primary w-full" disabled={busy || !password || (multi && !username.trim())}>
        {busy ? '확인 중…' : first ? '암호 정하고 시작' : '들어가기'}
      </button>
    </form>
  )
}

/** 설정 화면의 암호 변경·잠금. */
export function SecuritySection() {
  const ui = useUi()
  const [f, setF] = useState({ current: '', next: '', again: '' })
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (f.next !== f.again) { ui.toast('error', '새 암호 두 칸이 서로 다릅니다'); return }
    setBusy(true)
    try {
      await api.post('/api/auth/password', { current: f.current, new: f.next })
      setF({ current: '', next: '', again: '' })
      ui.toast('ok', '암호를 바꿨습니다. 다른 접속은 모두 해제됩니다')
    } catch (err: any) { ui.toast('error', err.message) } finally { setBusy(false) }
  }
  const input = (k: keyof typeof f, label: string, auto: string) => (
    <Field label={label}>
      <input className="input" type="password" required maxLength={128} autoComplete={auto} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} />
    </Field>
  )
  return (
    <section className="card space-y-3 p-4">
      <h2 className="font-bold">내 암호 변경</h2>
      <form className="space-y-2" onSubmit={submit}>
        {input('current', '현재 암호', 'current-password')}
        {input('next', '새 암호', 'new-password')}
        {input('again', '새 암호 확인', 'new-password')}
        <button className="btn btn-primary" disabled={busy}>암호 변경</button>
      </form>
      <p className="text-xs" style={{ color: 'var(--muted)' }}>
        10자 이상, 글자·숫자·기호 중 두 가지 이상. 1시간 동안 조작이 없으면 자동으로 잠깁니다.
      </p>
    </section>
  )
}

/** 관리자 전용 사용자(RBAC) 관리 섹션. */
export function UserManagementSection() {
  const ui = useUi()
  const qc = useQueryClient()
  const me = useAuthUser()
  const usersQ = useQuery({
    queryKey: ['auth-users'],
    queryFn: () => api.get<{ items: AuthUser[]; roles: UserRole[] }>('/api/auth/users'),
    enabled: me?.role === 'admin',
  })
  const [form, setForm] = useState({ username: '', display_name: '', role: 'staff' as UserRole, password: '' })
  const [busy, setBusy] = useState(false)

  if (me?.role !== 'admin') return null

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['auth-users'] })
    qc.invalidateQueries({ queryKey: KEY })
    qc.invalidateQueries({ queryKey: ['audit'] })
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      await api.post('/api/auth/users', form)
      setForm({ username: '', display_name: '', role: 'staff', password: '' })
      ui.toast('ok', '사용자를 추가했습니다')
      refresh()
    } catch (err: any) { ui.toast('error', err.message) } finally { setBusy(false) }
  }

  async function patch(u: AuthUser, body: Partial<{ role: UserRole; active: boolean; password: string }>, ok: string) {
    setBusy(true)
    try {
      await api.patch(`/api/auth/users/${u.id}`, body)
      ui.toast('ok', ok)
      refresh()
    } catch (err: any) { ui.toast('error', err.message) } finally { setBusy(false) }
  }

  async function remove(u: AuthUser) {
    if (!window.confirm(`${u.display_name}(${u.username}) 계정을 삭제할까요?`)) return
    setBusy(true)
    try {
      await api.del(`/api/auth/users/${u.id}`)
      ui.toast('ok', '사용자를 삭제했습니다')
      refresh()
    } catch (err: any) { ui.toast('error', err.message) } finally { setBusy(false) }
  }

  return (
    <section className="card space-y-3 p-4">
      <div>
        <h2 className="font-bold">사용자 및 권한 관리</h2>
        <p className="text-xs" style={{ color: 'var(--muted)' }}>
          관리자(전체) · 담당자(상담·배분·명부) · 조회자(읽기 전용). 계정이 2명 이상이면 로그인 시 아이디를 입력합니다.
        </p>
      </div>
      <div className="overflow-auto">
        <table className="tbl text-xs">
          <thead><tr><th>아이디</th><th>이름</th><th>권한</th><th>상태</th><th>관리</th></tr></thead>
          <tbody>
            {usersQ.data?.items.map(u => (
              <tr key={u.id}>
                <td className="font-mono">{u.username}</td>
                <td>{u.display_name}</td>
                <td>
                  <select className="input !min-h-8 !py-1 text-xs" value={u.role} disabled={busy}
                    onChange={e => patch(u, { role: e.target.value as UserRole }, '권한을 변경했습니다')}>
                    <option value="admin">관리자</option>
                    <option value="staff">담당자</option>
                    <option value="viewer">조회자</option>
                  </select>
                </td>
                <td>{u.active ? '활성' : '비활성'}</td>
                <td className="space-x-1 whitespace-nowrap">
                  <button type="button" className="btn btn-sm" disabled={busy}
                    onClick={() => patch(u, { active: !u.active }, u.active ? '계정을 비활성화했습니다' : '계정을 활성화했습니다')}>
                    {u.active ? '잠금' : '해제'}
                  </button>
                  {u.id !== me.id && (
                    <button type="button" className="btn btn-sm" disabled={busy} onClick={() => remove(u)}>삭제</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="grid gap-2 sm:grid-cols-2" onSubmit={add}>
        <Field label="아이디"><input className="input" required minLength={2} maxLength={32} placeholder="영문소문자·숫자" value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label="표시 이름"><input className="input" maxLength={60} placeholder="예: 김담당" value={form.display_name} onChange={e => setForm({ ...form, display_name: e.target.value })} /></Field>
        <Field label="권한">
          <select className="input" value={form.role} onChange={e => setForm({ ...form, role: e.target.value as UserRole })}>
            <option value="staff">담당자</option>
            <option value="viewer">조회자</option>
            <option value="admin">관리자</option>
          </select>
        </Field>
        <Field label="초기 암호"><input className="input" type="password" required minLength={10} maxLength={128} value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} /></Field>
        <div className="sm:col-span-2"><button className="btn btn-primary btn-sm" disabled={busy}>사용자 추가</button></div>
      </form>
    </section>
  )
}

export async function logout() {
  try { await api.post('/api/auth/logout') } finally { window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT)) }
}
