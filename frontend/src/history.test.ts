import { describe, expect, it } from 'vitest'
import { History } from './history'

function counterCmd(state: { n: number }, label: string, by: number) {
  return { label, undo: async () => { state.n -= by }, redo: async () => { state.n += by } }
}

describe('History', () => {
  it('undo/redo 는 순서대로 되돌리고 다시 적용한다', async () => {
    const h = new History(); const s = { n: 0 }
    s.n += 1; h.push(counterCmd(s, 'a', 1))
    s.n += 2; h.push(counterCmd(s, 'b', 2))
    expect(h.size).toBe(2); expect(h.lastLabel).toBe('b')
    await h.undo(); expect(s.n).toBe(1)
    await h.undo(); expect(s.n).toBe(0)
    expect(await h.undo()).toBeNull()
    await h.redo(); await h.redo(); expect(s.n).toBe(3)
    expect(h.canRedo).toBe(false)
  })

  it('새 명령을 쌓으면 redo 스택이 비워진다', async () => {
    const h = new History(); const s = { n: 0 }
    s.n += 1; h.push(counterCmd(s, 'a', 1))
    await h.undo()
    expect(h.canRedo).toBe(true)
    s.n += 5; h.push(counterCmd(s, 'c', 5))
    expect(h.canRedo).toBe(false)
  })

  it('undo 가 실패하면 스택이 유지된다(서버 충돌 시 상태 보존)', async () => {
    const h = new History()
    h.push({ label: 'x', undo: async () => { throw new Error('conflict') }, redo: async () => {} })
    await expect(h.undo()).rejects.toThrow('conflict')
    expect(h.size).toBe(1); expect(h.canRedo).toBe(false)
  })

  it('동시에 호출해도 한 번만 실행된다', async () => {
    const h = new History(); let calls = 0
    h.push({ label: 'x', undo: async () => { calls++; await new Promise(r => setTimeout(r, 10)) }, redo: async () => {} })
    await Promise.all([h.undo(), h.undo()])
    expect(calls).toBe(1)
  })

  it('무제한: 수백 개 쌓고 모두 되돌릴 수 있다', async () => {
    const h = new History(); const s = { n: 0 }
    for (let i = 0; i < 300; i++) { s.n += 1; h.push(counterCmd(s, `c${i}`, 1)) }
    for (let i = 0; i < 300; i++) await h.undo()
    expect(s.n).toBe(0)
  })
})
