# 행복나눔 AI 매칭 서비스

자원 카드를 사람 카드 위에 끌어다 놓는 **매칭 보드**와, 로컬 LLM(Ollama)이 돕는 3단계 하이브리드 매칭 엔진을 갖춘 복지 자원 연계 웹 서비스. 이 PC에서 `start.bat` 한 번으로 실행하며 로그인이 없습니다.

- 사용법: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- 설계: [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) · 세부 구현계획과 결과: [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)

## 빠른 시작
```
setup.bat        # 최초 1회 (Python 3.12+, 화면 빌드에는 Node.js)
start.bat        # 실행 → http://127.0.0.1:8000
```

## 3단계 하이브리드 매칭
1. **규칙 엔진** — 하드 제약(요청 상태·유형·유형별 쿨다운·월 최대·재고·유통기한)과 5요소 점수. 드래그 시작 시 즉시(<100ms).
2. **의미 유사도(bge-m3)** — 요청 문장 ↔ 자원 설명 임베딩 코사인으로 필요 적합도 보정, 분류/내용 불일치 탐지.
3. **추론(gemma4:e2b)** — 등록 시 백그라운드로 요청·자원을 구조화(enum 스키마 강제 + 서버 검증), 추천 사유 문장 생성(수치는 엔진 값만 사용, 어긋나면 폐기).

LLM은 DB를 직접 바꾸지 않습니다(제안 → 사람 확인 → 확정). Ollama가 꺼져도 1단계는 그대로 동작합니다.

## 구조
```
backend/app/
  matching/   context(사전 집계) · eligibility(제외 사유) · scoring(5요소) · engine(후보) · optimizer(flow/greedy)
  services/   allocation(초안·확정·낙관적 잠금) · autopilot · settings · audit · backup
  ai/         ollama_client · schemas(enum) · enrich · assist(설명·명령·헤더) · queue(직렬 큐+SSE) · fallback_rules · prompts/
  io/         excel_import(이관 리포트) · excel_export
  api/        board · manage · data_io · ai_routes · system
frontend/src/features/  board(dnd-kit) · registry(등록/관리) · review · dashboard · settings
legacy/       기존 단일 HTML 보존     data/  테스트 엑셀 3종     var/  DB·백업(저장소 제외)
```

## 개발
```
cd backend
.venv\Scripts\python -m pytest                          # 전체 테스트 (Ollama 불필요)
.venv\Scripts\python -m pytest -m live tests/test_ai_eval.py -s   # 실제 모델 정확도 평가
.venv\Scripts\python -m app.cli import ..\data\*.xlsx   # 엑셀 이관 + 리포트
cd ..\frontend && npm run dev                           # 개발 서버(5173, /api 는 8000 으로 프록시)
npm test && npm run build
```
환경변수: `HAPPY_DATA_DIR` `HAPPY_DB` `HAPPY_AI=0`(AI 끄기) `HAPPY_OLLAMA_URL` `HAPPY_LLM_MODEL` `HAPPY_EMBED_MODEL` `HAPPY_TODAY=YYYY-MM-DD`
