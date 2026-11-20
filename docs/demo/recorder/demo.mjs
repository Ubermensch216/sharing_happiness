// 행복나눔 AI 매칭 서비스 — 5분 시연 영상 (한 달 업무 흐름)
import fs from 'node:fs'
import { Demo, sleep } from './lib.mjs'
import { freshServer, PORT } from './env.mjs'
import ff from './ffpath.mjs'

const OUT = process.argv[2] || './demo.mp4'
const DATA = 'D:/Dev/sharing_happiness/data/'
const T0 = Date.now()
const stamp = () => ((Date.now() - T0) / 1000).toFixed(1) + 's'

const srv = await freshServer()
const d = new Demo({ port: PORT, dir: './frames_demo' })
const log = []
let curChapter = ''
const origChapter = d.chapter.bind(d)
d.chapter = async (label, pct) => { curChapter = label; await origChapter(label, pct) }
const scene = async (text, fn, opts) => {
  const c = d.caption(text, opts)
  log.push({ t: d.vtime(), ch: curChapter, text: text.replace(/<\/?b>/g, '').replace(/\n/g, ' ') })
  await fn?.()
  await c.done()
}
const nav = name => d.fl.getByRole('button', { name: new RegExp('^' + name) })
const card = txt => d.fl.locator('.card', { hasText: txt }).first()

try {
  await d.start()
  d.pos = { x: 700, y: 200 }

  // ───────── 오프닝 ─────────
  await d.card('행복나눔 AI 매칭 서비스', '5분 시연', '찾아온 민원에서 월 배분 확정까지, 한 달의 업무 흐름을 따라가 봅니다\n\n현황  →  지원 상담  →  등록/관리  →  AI 검토  →  매칭 보드  →  출력  →  설정', 6000)

  // ───────── ① 현황 ─────────
  await d.chapter('① 현황  ·  오늘의 상황 파악', 6)
  await scene('먼저 <b>현황</b> 화면에서 이번 달 상황을 파악합니다.', async () => {
    await d.click(nav('현황'), '클릭')
    await sleep(900)
  })
  await scene('AI가 이번 달 <b>브리핑</b>을 요약해 줍니다.\n미해결 요청과 장기 대기가 한눈에 보입니다.', async () => {
    await d.point(d.fl.getByLabel('이번 달 브리핑'), '브리핑')
  })
  await scene('핵심 지표 5종: 미해결 요청 · 재고 · 이번 달 확정 · AI 검토 대기 · AI 제안 수락률', async () => {
    await d.point(d.fl.locator('div.grid').filter({ hasText: '미해결 요청' }).filter({ hasText: '수락률' }).first(), '핵심 지표')
  })
  await scene('유형별 <b>수요 대비 재고</b>로 부족한 분야를 바로 확인합니다.', async () => {
    await d.point(card('유형별 수요 vs 재고'), '수요 vs 재고')
  })
  await scene('<b>60일 이상 기다린 대기자</b>와 유통기한 임박 자원은\n먼저 챙겨야 할 목록으로 올라옵니다.', async () => {
    await d.unhl()
    await d.scroll(null, 520, 1100)
    await sleep(300)
    await d.point(d.fl.locator('section', { has: d.fl.locator('h3', { hasText: '60일 이상 장기 대기' }) }).first(), '우선 확인')
  })
  await d.unhl()
  await d.app.evaluate(() => window.scrollTo(0, 0))

  // ───────── ② 지원 상담 ─────────
  await d.chapter('② 지원 상담  ·  창구 민원 접수', 20)
  await scene('창구에 민원인이 오면 <b>지원 상담</b>에서\n접수부터 자원 배정까지 한 번에 처리합니다.', async () => {
    await d.click(nav('지원 상담'), '클릭')
    await sleep(800)
  })
  await scene('이름으로 <b>기존 대상자</b>를 조회하고 선택합니다.', async () => {
    await d.type(d.fl.getByPlaceholder(/이름, 연락처/), '서민성', '이름 입력', { delay: 140 })
    await sleep(500)
    await d.click(d.fl.getByText('서민성').first(), '대상자 선택', { hold: 500 })
  })
  await scene('이번 달 배부 한도와 최근 1년 수혜 이력,\n진행 중인 요청이 즉시 브리핑됩니다.', async () => {
    await sleep(500)
    await d.point(d.fl.locator('div.grid').filter({ hasText: '최근 1년 수혜' }).first(), '대상자 브리핑', { move: false })
  })
  await d.unhl()
  const ta = d.fl.locator('textarea').first()
  await scene('상담 내용은 <b>평소 말하듯 자유 문장</b>으로 적습니다.', async () => {
    await ta.scrollIntoViewIfNeeded()
    await d.hl(ta, '입력')
    await sleep(500)
    const { x, y } = await d.center(ta); await d.glide(x, y)
    await d.page.mouse.down(); await sleep(60); await d.page.mouse.up()
    await ta.pressSequentially('혼자 사시는 70대 어르신인데 병원비가 밀려서 치료를 못 받고 계세요. 급하게 의료비 지원이 필요합니다.', { delay: 38 })
    await sleep(300)
    await d.unhl()
  })
  await scene('<b>AI 분석</b>이 유형·긴급도·취약 태그를 뽑고\n맞는 자원을 점수 순으로 추천합니다.', async () => {
    const b = d.fl.getByRole('button', { name: /AI로 분석/ })
    await d.click(b, 'AI 분석', { hold: 500 })
    await sleep(1600)
    d.pauseRec()   // AI 분석 대기 시간은 영상에서 잘라낸다
    for (let i = 0; i < 80; i++) { await sleep(400); if (!(await d.fl.getByText(/분석하는 중/).count())) break }
    d.resumeRec()
    await sleep(700)
  })
  await scene('결과: <b>의료 유형 · 긴급도 5/5 · #고령 #질병</b>\n신뢰도 95% — 사람은 확인만 하면 됩니다.', async () => {
    await d.point(d.fl.getByText(/AI 분석 결과/).first().locator('xpath=ancestor::div[contains(@class,"rounded-xl")][1]'), 'AI 분석 결과', { move: false })
  })
  await d.unhl()
  await scene('적합도 점수와 <b>추천 근거</b>(세부분류 일치 · 같은 동네 · 쿨다운)가\n카드마다 표시됩니다.', async () => {
    await d.app.evaluate(() => window.scrollTo(0, 0))
    await sleep(500)
    await d.point(d.fl.locator('article.match-card').first(), '79점 · 최적 추천', { move: false })
  })
  await scene('자원을 <b>선택</b>하고 <b>[요청 등록 + 초안]</b>을 누르면\n매칭 보드의 확정 트레이에 올라갑니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /선택/ }).first(), '선택', { hold: 500 })
    await sleep(500)
    await d.click(d.fl.getByRole('button', { name: /요청 등록 \+ 초안/ }), '초안 등록', { hold: 700 })
    await sleep(1200)
  })

  // ───────── ③ 등록/관리 ─────────
  await d.chapter('③ 등록/관리  ·  데이터 등록과 이관', 38)
  await scene('<b>등록/관리</b>에서는 요청·자원·대상자·배부 이력을\n한곳에서 검색하고 수정합니다.', async () => {
    await d.app.evaluate(() => window.scrollTo(0, 0))
    await d.click(nav('등록/관리'), '클릭')
    await sleep(700)
    await d.point(d.fl.getByRole('tab', { name: /^요청/ }).locator('xpath=..'), '요청 · 자원 · 대상자 · 배부', { move: false })
  })
  await d.unhl()
  await scene('기탁받은 물품은 <b>문장으로 입력</b>하면 AI가 항목을 채웁니다.', async () => {
    await d.click(d.fl.getByRole('tab', { name: /^자원/ }), '자원 탭', { hold: 450 })
    await sleep(500)
    await d.click(d.fl.getByRole('button', { name: /자원 등록/ }).first(), '자원 등록', { hold: 450 })
    await sleep(700)
    const t = d.fl.locator('[role=dialog] textarea').first()
    await d.hl(t, '입력'); await sleep(400)
    const { x, y } = await d.center(t); await d.glide(x, y)
    await d.page.mouse.down(); await sleep(60); await d.page.mouse.up()
    await t.pressSequentially('연산동 행복마트에서 쌀 10kg 20포대를 기부했습니다. 유통기한 2027-03-01, 포대당 3만원', { delay: 32 })
    await d.unhl()
  })
  await scene('<b>[문장 분석]</b> — 유형 · 세부분류(쌀·곡류) · 수량 20이\n자동으로 채워집니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /문장 분석/ }), '문장 분석', { hold: 500 })
    await sleep(1200)
    d.pauseRec()
    for (let i = 0; i < 80; i++) { await sleep(400); if (await d.fl.getByText('분석: AI').count()) break }
    d.resumeRec()
    await sleep(500)
    await d.point(d.fl.locator('[role=dialog] .card, [role=dialog] section').filter({ hasText: '자원 정보' }).first(), '자동 입력', { move: false })
  })
  await d.unhl()
  await d.fl.getByRole('button', { name: '닫기' }).click()
  await sleep(500)
  await scene('기존 엑셀 3종(대상자·자원·배부)도 한 번에 끌어다 넣어\n<b>자동 이관</b>합니다.', async () => {
    await d.click(d.fl.getByRole('tab', { name: /엑셀 가져오기/ }), '엑셀 가져오기', { hold: 500 })
    await sleep(600)
    const zone = d.fl.getByText('여기에 .xlsx 파일을 놓거나 클릭해서 선택').first()
    await d.hl(zone, '파일 선택', { spot: false }); await sleep(600)
    const { x, y } = await d.center(zone); await d.glide(x, y)
    const fc = d.page.waitForEvent('filechooser').catch(() => null)
    await d.page.mouse.down(); await sleep(70); await d.page.mouse.up()
    // 파일 선택 창은 headless 에서 열리지 않으므로 파일을 바로 연결한다
    await d.fl.locator('input[type=file]').first().setInputFiles([DATA + 'beneficiaries_test_data.xlsx', DATA + 'resources_test_data.xlsx', DATA + 'allocations_test_data.xlsx'])
    await d.unhl()
    await sleep(2500)
  })
  await scene('같은 파일을 다시 넣어도 <b>중복은 건너뛰고</b>,\n이관 리포트로 연결률과 분류 불일치를 점검합니다.', async () => {
    await d.point(d.fl.locator('.card', { has: d.fl.locator('h3, h2', { hasText: '가져오기 결과' }) }).first(), '가져오기 결과', { move: false })
    await sleep(2500)
    await d.hl(d.fl.locator('.card', { has: d.fl.locator('h3, h2', { hasText: '이관 리포트' }) }).first(), '이관 리포트')
  })
  await d.unhl()

  // ───────── ④ AI 검토함 ─────────
  await d.chapter('④ AI 검토함  ·  사람이 최종 확인', 56)
  await scene('AI가 확신하지 못했거나 분류가 어긋난 항목은\n<b>AI 검토함</b>에 모입니다.', async () => {
    await d.click(nav('AI 검토함'), '클릭')
    await sleep(1000)
  })
  await scene('예) 등록은 \'건강검진\'인데 내용은 \'의료비 지원\' —\nAI가 <b>불일치</b>를 찾아내고 사유를 알려 줍니다.', async () => {
    await d.point(d.fl.locator('li', { has: d.fl.getByRole('button', { name: 'AI 제안 적용' }) }).first(), '불일치 항목', { move: false })
  })
  await scene('AI는 원본을 마음대로 바꾸지 않습니다.\n사람이 <b>[AI 제안 적용]</b> 또는 <b>[원본 유지]</b>를 선택합니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: 'AI 제안 적용' }).first(), '적용', { hold: 700 })
    await sleep(900)
  })
  await d.unhl()

  // ───────── ⑤ 매칭 보드 ─────────
  await d.chapter('⑤ 매칭 보드  ·  월 배분과 확정', 66)
  await scene('이제 이번 달 배분입니다. 왼쪽 <b>자원 덱</b>, 가운데 <b>대상자 보드</b>,\n오른쪽 <b>확정 트레이</b>로 구성됩니다.', async () => {
    await d.click(nav('매칭 보드'), '클릭')
    await sleep(900)
    await d.point(d.fl.getByLabel('확정 트레이'), '확정 트레이', { move: false })
  })
  await d.unhl()
  await d.app.evaluate(() => window.scrollTo(0, 0))
  await scene('자원 카드를 누르면 대상자 카드가\n<b>적합도</b>에 따라 초록색으로 진하게 빛납니다.', async () => {
    await d.click(d.fl.getByLabel(/자원 카드, 남은 수량/).first(), '자원 선택', { hold: 600 })
    await sleep(900)
    await d.point(d.fl.getByLabel(/적합도 \d+점/).first(), '적합도 81점', { move: false })
  })
  await d.unhl()
  await scene('<b>전략 슬라이더</b>로 긴급 우선 ↔ 공평 분배의\n균형을 조절합니다.', async () => {
    const s = d.fl.locator('input#strategy')
    await d.hl(s, '전략 조절'); await sleep(500)
    const { x, y } = await d.center(s); await d.glide(x, y)
    await d.page.mouse.down(); await sleep(60); await d.page.mouse.up()
    for (let i = 0; i < 4; i++) { await s.press('ArrowLeft'); await sleep(220) }
    for (let i = 0; i < 8; i++) { await s.press('ArrowRight'); await sleep(200) }
    for (let i = 0; i < 4; i++) { await s.press('ArrowLeft'); await sleep(200) }
    await d.unhl()
  })
  await scene('<b>AI 자동 배치</b> 한 번이면 재고 · 쿨다운 · 월 한도를 지키며\n전체 배정안이 깔립니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /AI 자동 배치/ }).last(), 'AI 자동 배치', { hold: 700 })
    await sleep(1800)
  })
  await scene('점선 스티커가 <b>AI 제안</b>입니다. 52건이 순식간에 계산되고,\n수락하기 전에는 확정되지 않습니다.', async () => {
    await d.point(d.fl.getByLabel('확정 트레이'), 'AI 제안 52건', { move: false })
    await sleep(500)
  })
  await d.unhl()
  await scene('<b>[왜 추천했나요?]</b> — 점수 구성과 근거를\n바로 열어 확인할 수 있습니다.', async () => {
    const why = d.fl.getByLabel('확정 트레이').getByText('왜 추천했나요?').first()
    await d.click(why, '근거 보기', { hold: 600 })
    await sleep(900)
    await d.fl.getByLabel('확정 트레이').scrollIntoViewIfNeeded().catch(() => {})
  })
  await d.fl.getByLabel('확정 트레이').getByText('왜 추천했나요?').first().click().catch(() => {})
  await sleep(300)
  await scene('마음에 들지 않는 배정은 스티커를 <b>휴지통으로 끌어</b>\n취소하거나 다른 사람에게 옮깁니다.', async () => {
    const st = d.fl.getByLabel(/AI 제안\. 클릭하여 수정/).first()
    const trash = d.fl.getByText('배정 스티커를 여기로 끌면 취소됩니다')
    await d.drag(st, trash, '끌어서 취소', { hold: 800 })
    await sleep(600)
  })
  await scene('점선 제안은 사람이 <b>[모두 수락]</b>해야 확정 대상이 됩니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /모두 수락/ }), '수락', { hold: 600 })
    await sleep(700)
  })
  await scene('<b>[확정]</b>을 누르면 배부 기록이 만들어지고\n재고와 요청 상태가 함께 갱신됩니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /^확정 \(/ }), '확정', { hold: 800 })
    await sleep(1600)
  })
  await scene('확정 내역은 오른쪽 <b>이번 달 확정</b> 목록에 바로 쌓입니다.\n(Ctrl+Z로 되돌리기도 가능)', async () => {
    await d.point(d.fl.getByLabel('확정 트레이').locator('section').nth(1), '이번 달 확정 82건', { move: false })
  })
  await d.unhl()

  // ───────── ⑥ 결과 확인·출력 ─────────
  await d.chapter('⑥ 결과 확인  ·  명단 출력', 84)
  await scene('<b>현황</b>에 확정 건수와 AI 제안 수락률이 반영됩니다.', async () => {
    await d.click(nav('현황'), '클릭')
    await sleep(900)
    await d.point(d.fl.locator('div.grid').filter({ hasText: '미해결 요청' }).filter({ hasText: '수락률' }).first(), '갱신된 지표', { move: false })
  })
  await d.unhl()
  await scene('<b>배부 현황 → 배부 명단(서명용)</b>으로 받아\n현장 서명용으로 인쇄합니다.', async () => {
    await d.click(nav('등록/관리'), '클릭', { hold: 400 })
    await sleep(500)
    await d.click(d.fl.getByRole('tab', { name: /^배부 현황/ }), '배부 현황', { hold: 450 })
    await sleep(1600)   // 표가 다 그려진 뒤(툴바가 다시 그려지기 전)에 강조한다
    await d.point(d.fl.getByRole('link', { name: /배부 명단/ }), '서명용 명단', { move: true })
    await sleep(500)
  })
  await d.unhl()

  // ───────── ⑦ 설정 ─────────
  await d.chapter('⑦ 설정  ·  우리 기관에 맞게', 92)
  await scene('<b>설정</b>은 매칭 기준 · 기준 정보 · 시스템,\n세 메뉴로 나뉘어 있습니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: '설정' }), '설정', { hold: 450 })
    await sleep(700)
    await d.point(d.fl.getByRole('navigation', { name: '설정 메뉴' }), '좌측 하위 메뉴', { move: false })
  })
  await d.unhl()
  await scene('<b>매칭 기준</b> — 점수 가중치와 쿨다운 · 월 최대 건수 같은\n배분 규칙을 기관 방침에 맞게 조정합니다.', async () => {
    await d.point(d.fl.locator('.card', { hasText: '점수 가중치' }).first(), '점수 가중치', { move: false })
    await sleep(900)
    await d.point(d.fl.locator('.card', { hasText: '배분 규칙' }).first(), '배분 규칙', { move: false })
  })
  await d.unhl()
  await scene('<b>기준 정보</b> — 자원 유형 · 세부분류와 대상자 <b>보호구분</b> ·\n<b>행정동</b>을 직접 추가하고 바꿉니다.', async () => {
    await d.click(d.fl.getByRole('button', { name: /^기준 정보/ }), '기준 정보', { hold: 450 })
    await sleep(700)
    await d.point(d.fl.locator('.card', { hasText: '자원 유형 및 세부분류' }).first(), '자원 유형 · 세부분류', { move: false })
    await sleep(1500)
    await d.unhl()
    await d.scroll(null, 760, 1100)
    await sleep(400)
    await d.point(d.fl.locator('.card', { hasText: '지원 대상자 보호구분' }).first(), '보호구분 · 취약도 점수', { move: false })
  })
  await d.unhl()
  await scene('예) 새 등급 <b>\'긴급지원\'</b>을 취약도 점수와 함께 추가하면\n등록 화면의 선택 목록과 점수 계산에 바로 반영됩니다.', async () => {
    await d.type(d.fl.getByLabel('새 보호구분', { exact: true }), '긴급지원', '새 등급 입력', { delay: 130 })
    await d.fl.getByLabel('새 보호구분 취약도 점수').fill('80'); await sleep(300)
    await d.click(d.fl.locator('.card', { hasText: '지원 대상자 보호구분' }).first().getByRole('button', { name: /추가/ }), '추가', { hold: 500 })
    await sleep(900)
    await d.point(d.fl.getByText('긴급지원').first().locator('xpath=ancestor::li[1]'), '추가됨', { move: false })
    await sleep(600)
  })
  await d.unhl()
  await scene('<b>시스템</b> — 기관 로고·이름, 테마와 글자 크기,\nAI 상태 · 백업 · 감사 로그를 관리합니다.', async () => {
    await d.app.evaluate(() => window.scrollTo(0, 0))
    await sleep(400)
    await d.click(d.fl.getByRole('button', { name: /^시스템/ }), '시스템', { hold: 450 })
    await sleep(700)
    await d.point(d.fl.locator('.card', { hasText: '감사 로그' }).first(), '감사 로그', { move: false })
  })
  await d.unhl()
  await scene('테마와 글자 크기는 사용자 환경에 맞게 바꿀 수 있습니다.', async () => {
    await d.app.evaluate(() => window.scrollTo(0, 0))
    await sleep(300)
    await d.click(d.fl.getByRole('button', { name: /라이트|다크/ }).first(), '테마 전환', { hold: 500 })
    await sleep(1800)
    await d.click(d.fl.getByRole('button', { name: /라이트|다크/ }).first(), '테마 전환', { hold: 300 })
    await sleep(500)
  })
  await d.unhl()

  // ───────── 엔딩 ─────────
  await d.clearCaption()
  await d.chapter('', 100)
  await d.card('행복나눔 AI 매칭 서비스', '접수 → 분석 → 배치 → 확정 → 출력', '모든 AI 추론은 이 PC 안에서만 수행됩니다.\n외부로 전송되지 않습니다.', 5200)
} catch (e) {
  console.error('FAILED at', stamp(), e.message.split('\n')[0])
  try { await d.page.screenshot({ path: 'fail.png' }) } catch {}
  process.exitCode = 1
} finally {
  await d.stop().catch(() => {})
  srv.kill()
  fs.writeFileSync('script_log.json', JSON.stringify(log, null, 1))
  if (d.frames.length) {
    const r = d.assemble(OUT, ff)
    console.log('assemble', r.status, 'frames', d.frames.length, 'wall', stamp())
    if (r.status) console.log(r.stderr.slice(-400))
  }
}
