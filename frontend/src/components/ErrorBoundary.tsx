import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Icon, TriangleAlert } from './icons'

/** 한 화면의 렌더 오류가 앱 전체를 빈 화면으로 만들지 않게 막는다. resetKey 가 바뀌면(메뉴 이동) 다시 시도한다. */
export class ErrorBoundary extends Component<{ resetKey: string; children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) { return { error } }

  componentDidCatch(error: Error, info: ErrorInfo) { console.error('화면 렌더 오류', error, info.componentStack) }

  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="card mx-auto mt-8 max-w-xl p-6 text-center">
        <h2 className="mb-2 flex items-center justify-center gap-2 text-lg font-bold"><Icon as={TriangleAlert} size={20} style={{ color: 'var(--danger)' }} />이 화면을 표시하지 못했습니다</h2>
        <p className="mb-4 text-sm" style={{ color: 'var(--muted)' }}>{this.state.error.message}</p>
        <div className="flex justify-center gap-2">
          <button className="btn" onClick={() => this.setState({ error: null })}>다시 시도</button>
          <button className="btn btn-primary" onClick={() => location.reload()}>새로고침</button>
        </div>
      </div>
    )
  }
}
