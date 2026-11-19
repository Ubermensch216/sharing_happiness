/** 무제한 되돌리기/다시하기 스택. 각 명령은 서버 API 를 되돌리는 비동기 함수 쌍이다. */
export interface Command {
  label: string
  undo: () => Promise<void>
  redo: () => Promise<void>
}

export class History {
  private past: Command[] = []
  private future: Command[] = []
  private busy = false
  listeners = new Set<() => void>()

  push(c: Command) {
    this.past.push(c)
    this.future = []
    this.emit()
  }
  get canUndo() { return this.past.length > 0 }
  get canRedo() { return this.future.length > 0 }
  get lastLabel() { return this.past.at(-1)?.label }
  get size() { return this.past.length }
  clear() { this.past = []; this.future = []; this.emit() }

  async undo(): Promise<Command | null> {
    if (this.busy || !this.past.length) return null
    this.busy = true
    const c = this.past[this.past.length - 1]
    try {
      await c.undo()
      this.past.pop()
      this.future.push(c)
      return c
    } finally { this.busy = false; this.emit() }
  }
  async redo(): Promise<Command | null> {
    if (this.busy || !this.future.length) return null
    this.busy = true
    const c = this.future[this.future.length - 1]
    try {
      await c.redo()
      this.future.pop()
      this.past.push(c)
      return c
    } finally { this.busy = false; this.emit() }
  }
  private emit() { this.listeners.forEach(l => l()) }
}

export const history = new History()
