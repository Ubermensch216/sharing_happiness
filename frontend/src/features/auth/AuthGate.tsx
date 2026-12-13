import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AUTH_REQUIRED_EVENT, api } from '../../api'
import { useUi } from '../../store'
import { Field } from '../../components/ui'
import { Icon, Leaf } from '../../components/icons'

interface AuthStatus { configured: boolean; authenticated: boolean; setup_allowed: boolean; min_length: number }

const KEY = ['auth-status']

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
      qc.setQueryData<AuthStatus>(KEY, s => s && { ...s, authenticated: false })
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
    try { await api.post(first ? '/api/auth/setup' : '/api/auth/login', { password }); onDone() }
    catch (err: any) { setError(err.message); setPassword(''); setAgain('') }
    finally { setBusy(false) }
  }

  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-center text-sm" style={{ color: 'var(--muted)' }}>
        {first ? '처음 실행입니다. 사용할 암호를 정해 주세요.' : '암호를 입력하세요.'}
      </p>
      <Field label="암호">
        <input className="input" type="password" autoFocus required value={password} maxLength={128}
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
      <button className="btn btn-primary w-full" disabled={busy || !password}>{busy ? '확인 중…' : first ? '암호 정하고 시작' : '들어가기'}</button>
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
      <h2 className="font-bold">암호 변경</h2>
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

export async function logout() {
  try { await api.post('/api/auth/logout') } finally { window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT)) }
}
