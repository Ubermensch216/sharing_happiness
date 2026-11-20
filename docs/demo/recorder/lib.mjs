// 시연 영상 녹화 라이브러리: 래퍼 페이지(앱 iframe + 자막 띠) + CDP 스크린캐스트 → ffmpeg(H.264)
import { chromium } from 'playwright-core'
import fs from 'node:fs'
import path from 'node:path'
import { spawn, spawnSync } from 'node:child_process'

export const CHROME = 'C:/Users/COMTREE/AppData/Local/ms-playwright/chromium-1234/chrome-win64/chrome.exe'
export const W = 1280, H = 720, BAND = 96, APP_H = H - BAND, DSF = 1.5
export const sleep = ms => new Promise(r => setTimeout(r, ms))

// ---------- 앱 프레임 안에 주입: 가짜 커서 · 하이라이트 테두리 ----------
const FRAME_INIT = () => {
  if (window.__demoInit) return
  window.__demoInit = true
  const css = `
  html{scrollbar-gutter:auto!important}
  #demo-cursor{position:fixed;left:-50px;top:-50px;width:26px;height:26px;z-index:2147483646;pointer-events:none;transition:none;filter:drop-shadow(0 2px 3px rgba(0,0,0,.45))}
  #demo-ripple{position:fixed;z-index:2147483645;pointer-events:none;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;border:3px solid #ff2d55;opacity:0}
  #demo-ripple.go{animation:demoRipple .55s ease-out}
  @keyframes demoRipple{0%{opacity:.95;transform:scale(.6)}100%{opacity:0;transform:scale(4.2)}}
  #demo-hl{position:fixed;z-index:2147483640;pointer-events:none;border:4px solid #ff2d55;border-radius:14px;
    box-shadow:0 0 0 4px rgba(255,255,255,.85),0 0 22px 6px rgba(255,45,85,.55);animation:demoPulse 1.1s ease-in-out infinite}
  #demo-hl.spot{box-shadow:0 0 0 4px rgba(255,255,255,.85),0 0 22px 6px rgba(255,45,85,.55),0 0 0 9999px rgba(25,18,10,.34)}
  @keyframes demoPulse{0%,100%{border-color:#ff2d55}50%{border-color:#ff7a45}}
  #demo-tag{position:absolute;left:-4px;top:-31px;background:#ff2d55;color:#fff;font:700 14px/1 'Malgun Gothic',sans-serif;padding:6px 10px;border-radius:8px 8px 8px 2px;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.35)}
  #demo-tag.below{top:auto;bottom:-31px;border-radius:2px 8px 8px 8px}`
  const st = document.createElement('style'); st.textContent = css
  const boot = () => {
    document.head.appendChild(st)
    const cur = document.createElement('div'); cur.id = 'demo-cursor'
    cur.innerHTML = `<svg viewBox="0 0 24 24" width="26" height="26"><path d="M3 2l7.5 19 2.6-7.4L21 11z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>`
    const rip = document.createElement('div'); rip.id = 'demo-ripple'
    document.body.append(cur, rip)
    window.addEventListener('mousemove', e => { cur.style.left = e.clientX - 3 + 'px'; cur.style.top = e.clientY - 2 + 'px' }, true)
    window.addEventListener('mousedown', e => { rip.style.left = e.clientX + 'px'; rip.style.top = e.clientY + 'px'; rip.classList.remove('go'); void rip.offsetWidth; rip.classList.add('go') }, true)
  }
  if (document.body) boot(); else document.addEventListener('DOMContentLoaded', boot)

  let raf = 0
  window.__hlOff = () => { cancelAnimationFrame(raf); document.getElementById('demo-hl')?.remove() }
  window.__hlOn = (el, label, spot, pad) => {
    window.__hlOff()
    if (!el) return
    const box = document.createElement('div'); box.id = 'demo-hl'; if (spot) box.classList.add('spot')
    const tag = document.createElement('div'); tag.id = 'demo-tag'; tag.textContent = label || ''
    if (label) box.appendChild(tag)
    document.body.appendChild(box)
    const p = pad ?? 6
    const tick = () => {
      if (!el.isConnected) { box.style.display = 'none'; raf = requestAnimationFrame(tick); return }
      const r = el.getBoundingClientRect()
      box.style.display = 'block'
      box.style.left = r.left - p - 4 + 'px'; box.style.top = r.top - p - 4 + 'px'
      box.style.width = r.width + 2 * p + 'px'; box.style.height = r.height + 2 * p + 'px'
      tag.classList.toggle('below', r.top - p < 40)
      raf = requestAnimationFrame(tick)
    }
    tick()
  }
}

const WRAP = port => `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#15130f;overflow:hidden;font-family:'Pretendard Variable','Pretendard','Malgun Gothic',sans-serif}
#app{position:absolute;left:0;top:0;width:${W}px;height:${APP_H}px;border:0;background:#fff}
#band{position:absolute;left:0;bottom:0;width:${W}px;height:${BAND}px;background:linear-gradient(#24211c,#1a1814);color:#fff;display:flex;align-items:center;justify-content:center;text-align:center;box-sizing:border-box;padding:6px 56px 0}
#prog{position:absolute;left:0;top:0;height:4px;background:#ef7a62;width:0;transition:width .6s}
#chap{position:absolute;left:18px;top:12px;font:700 16px/1 'Malgun Gothic',sans-serif;color:#f6c995;letter-spacing:.02em}
#cap{font-size:26px;line-height:1.38;font-weight:700;transition:opacity .22s;opacity:0;white-space:pre-line;text-shadow:0 1px 2px rgba(0,0,0,.4)}
#cap b{color:#ffd37a}
#card{position:absolute;left:0;top:0;width:${W}px;height:${H}px;background:radial-gradient(ellipse at 30% 20%,#33503a,#16231a 70%);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;opacity:0;pointer-events:none;transition:opacity .6s}
#card h1{margin:0 0 14px;font-size:54px;font-weight:800;letter-spacing:-.02em}
#card p{margin:6px 0;font-size:26px;color:#d9ead9;line-height:1.5;white-space:pre-line}
#card .k{font-size:16px;letter-spacing:.2em;color:#a9d3ad;margin-bottom:18px;font-weight:700}
</style></head><body>
<iframe id="app" src="http://127.0.0.1:${port}/"></iframe>
<div id="band"><div id="prog"></div><div id="chap"></div><div id="cap"></div></div>
<div id="card"><div class="k"></div><h1></h1><p></p></div>
</body></html>`

export class Demo {
  constructor({ port, dir }) { this.port = port; this.dir = dir; this.frames = []; this.n = 0; this.paused = false; this.cut = false; this.capEnd = 0 }

  async start() {
    fs.rmSync(this.dir, { recursive: true, force: true }); fs.mkdirSync(this.dir, { recursive: true })
    this.browser = await chromium.launch({ executablePath: CHROME, args: ['--force-device-scale-factor=' + DSF, '--hide-scrollbars=false', '--font-render-hinting=none'] })
    this.ctx = await this.browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: DSF, locale: 'ko-KR', timezoneId: 'Asia/Seoul', acceptDownloads: true })
    await this.ctx.addInitScript(FRAME_INIT)
    this.page = await this.ctx.newPage()
    await this.page.setContent(WRAP(this.port))
    this.fl = this.page.frameLocator('#app')
    // 앱 프레임 로딩 대기
    for (let i = 0; i < 100; i++) { this.app = this.page.frames().find(f => f.url().includes(':' + this.port)); if (this.app) break; await sleep(100) }
    await this.fl.locator('header, nav, button').first().waitFor({ timeout: 20000 })
    await sleep(800)
    this.cdp = await this.ctx.newCDPSession(this.page)
    this.cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
      this.cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {})
      if (this.paused) return
      const i = this.n++
      fs.writeFileSync(path.join(this.dir, `f${String(i).padStart(6, '0')}.jpg`), Buffer.from(data, 'base64'))
      this.frames.push({ i, ts: metadata.timestamp, cut: this.cut }); this.cut = false
    })
    await this.cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: W * DSF, maxHeight: H * DSF, everyNthFrame: 1 })
    this.t0 = Date.now()
  }

  // 녹화에서 빼고 싶은 구간(AI 분석 대기 등). 재개하면 화면이 바로 이어진다.
  vtime() { return (Date.now() - this.t0 - (this.pausedTotal || 0) - (this.paused ? Date.now() - this._ps : 0)) / 1000 }
  pauseRec() { this.paused = true; this._ps = Date.now() }
  resumeRec() { this.paused = false; this.cut = true; this.pausedTotal = (this.pausedTotal || 0) + (Date.now() - this._ps) }

  async stop() {
    await sleep(400)
    await this.cdp.send('Page.stopScreencast').catch(() => {})
    await this.ctx.close(); await this.browser.close()
  }

  // ---- 래퍼(자막 띠·타이틀 카드) ----
  async _w(fn, arg) { return this.page.evaluate(fn, arg) }
  async chapter(label, pct) { await this._w(([l, p]) => { document.getElementById('chap').textContent = l; document.getElementById('prog').style.width = p + '%' }, [label, pct]) }

  /** 자막 표시. 반환 객체의 done() 을 기다리면 최소 읽기 시간이 채워질 때까지 대기한다. */
  caption(text, { min = 0, cps = 5.6 } = {}) {
    const plain = text.replace(/<\/?b>/g, '')
    const ms = Math.max(min, 2300, Math.round(plain.replace(/\s/g, '').length / cps * 1000) + 700)
    const start = Date.now(), p0 = this.pausedTotal || 0
    this._w(t => { const c = document.getElementById('cap'); c.style.opacity = 0; setTimeout(() => { c.innerHTML = t; c.style.opacity = 1 }, 160) }, text.replace(/\n/g, '<br>'))
    return { ms, done: async () => { const left = ms - (Date.now() - start - ((this.pausedTotal || 0) - p0)); if (left > 0) await sleep(left) } }
  }
  async clearCaption() { await this._w(() => { document.getElementById('cap').style.opacity = 0 }) }

  async card(kicker, title, sub, ms) {
    await this._w(([k, t, s]) => { const c = document.getElementById('card'); c.querySelector('.k').textContent = k; c.querySelector('h1').textContent = t; c.querySelector('p').textContent = s; c.style.opacity = 1 }, [kicker, title, sub])
    await sleep(ms)
    await this._w(() => { document.getElementById('card').style.opacity = 0 })
    await sleep(650)
  }

  // ---- 앱 프레임 조작 ----
  loc(sel) { return typeof sel === 'string' ? this.fl.locator(sel) : sel }
  async hl(sel, label = '', { spot = false, pad = 6 } = {}) {
    const l = this.loc(sel).first()
    await l.scrollIntoViewIfNeeded().catch(() => {})
    const h = await l.elementHandle()
    await this.app.evaluate(([el, lb, sp, pd]) => window.__hlOn(el, lb, sp, pd), [h, label, spot, pad])
  }
  async unhl() { await this.app.evaluate(() => window.__hlOff()).catch(() => {}) }

  async center(sel) {
    const l = this.loc(sel).first()
    await l.scrollIntoViewIfNeeded().catch(() => {})
    const b = await l.boundingBox()
    return { x: b.x + b.width / 2, y: b.y + b.height / 2, b }
  }
  async glide(x, y, steps = 22) {
    const cur = this.pos ?? { x: 640, y: 300 }
    for (let i = 1; i <= steps; i++) {
      const t = i / steps, e = t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2
      await this.page.mouse.move(cur.x + (x - cur.x) * e, cur.y + (y - cur.y) * e)
      await sleep(14)
    }
    this.pos = { x, y }
  }
  /** 하이라이트 → 커서 이동 → 클릭 */
  async click(sel, label = '클릭', { hold = 650, spot = false, dx = 0, dy = 0 } = {}) {
    await this.hl(sel, label, { spot })
    await sleep(hold)
    const { x, y } = await this.center(sel)
    await this.glide(x + dx, y + dy)
    await sleep(120)
    await this.page.mouse.down(); await sleep(70); await this.page.mouse.up()
    await sleep(250)
    await this.unhl()
  }
  async type(sel, text, label = '입력', { hold = 600, delay = 85 } = {}) {
    await this.hl(sel, label)
    await sleep(hold)
    const { x, y } = await this.center(sel)
    await this.glide(x, y)
    await this.page.mouse.down(); await sleep(60); await this.page.mouse.up()
    await sleep(200)
    await this.loc(sel).first().pressSequentially(text, { delay })
    await sleep(350)
    await this.unhl()
  }
  /** 하이라이트만 하고 설명 (클릭 없음) */
  async point(sel, label = '', { spot = false, move = true } = {}) {
    await this.hl(sel, label, { spot })
    if (move) { const { x, y, b } = await this.center(sel); await this.glide(Math.min(x, b.x + 60), Math.min(y, b.y + 20)) }
  }
  async drag(from, to, label = '드래그', { hold = 700 } = {}) {
    await this.hl(from, label)
    await sleep(hold)
    const a = await this.center(from)
    await this.glide(a.x, a.y)
    await this.page.mouse.down(); await sleep(150)
    await this.page.mouse.move(a.x + 8, a.y + 8, { steps: 4 }); await sleep(120)
    await this.unhl()
    const b = await this.center(to)
    await this.hl(to, '여기에 놓기')
    await this.glide(b.x, b.y, 38)
    await sleep(500)
    await this.page.mouse.up()
    await sleep(350)
    await this.unhl()
  }
  async scroll(selOrNull, dy, ms = 900) {
    const steps = 18
    for (let i = 0; i < steps; i++) { await this.page.mouse.wheel(0, dy / steps); await sleep(ms / steps) }
  }

  // ---- 영상 만들기 ----
  assemble(out, ffmpegExe) {
    const lines = []
    const f = this.frames
    for (let k = 0; k < f.length; k++) {
      const nxt = f[k + 1]
      let d = nxt ? (nxt.cut ? 0.05 : Math.max(0.001, nxt.ts - f[k].ts)) : 1.5
      lines.push(`file 'f${String(f[k].i).padStart(6, '0')}.jpg'`, `duration ${d.toFixed(4)}`)
    }
    lines.push(`file 'f${String(f[f.length - 1].i).padStart(6, '0')}.jpg'`)
    fs.writeFileSync(path.join(this.dir, 'list.txt'), lines.join('\n'))
    const r = spawnSync(ffmpegExe, ['-y', '-f', 'concat', '-safe', '0', '-i', path.join(this.dir, 'list.txt'),
      '-vf', `fps=30,scale=1920:1080:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p`, '-color_range', 'tv', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-movflags', '+faststart', out], { encoding: 'utf8' })
    return r
  }
}

export function startServer({ port, dbDir, backend, py }) {
  const env = { ...process.env, HAPPY_DATA_DIR: dbDir, HAPPY_DB: path.join(dbDir, 'happiness.db'), HAPPY_BACKUP_DIR: path.join(dbDir, 'backups'), PYTHONIOENCODING: 'utf-8' }
  const p = spawn(py, ['-m', 'app.cli', 'serve', '--port', String(port)], { cwd: backend, env, stdio: 'ignore', windowsHide: true })
  return p
}
export async function waitHttp(url, tries = 80) {
  for (let i = 0; i < tries; i++) { try { const r = await fetch(url); if (r.ok) return true } catch {} await sleep(500) }
  throw new Error('server not up: ' + url)
}
