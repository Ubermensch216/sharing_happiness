# 행복나눔 AI 매칭 서비스 — 세부 구현계획서

> `BUILD_PLAN.md`(전략·설계)를 구현 가능한 단위로 쪼갠 실행 문서. 작성일 2026-11-19.

## 0. 확정된 결정 (2026-11-19, 사용자 확인)

| 항목 | 결정 | 계획서 대비 변경점 |
|---|---|---|
| 운영 | 이 PC에서 `start.bat` 원클릭 실행, 필요 시 LAN 공유 | Windows 서비스(NSSM) 제외. `start.bat`(127.0.0.1 전용) / `start_lan.bat`(0.0.0.0) 두 개 제공 |
| AI | **3단계 하이브리드**: ① 규칙(하드 제약·점수) → ② bge-m3 의미 유사도 → ③ gemma4:e2b 추론·사유 생성 | 기존 5.1~5.6과 동일 구조, 단계 명칭만 확정 |
| 인증 | **로그인 없음** *(2026-12-13 공용 암호 → 2026-12-18 경량 RBAC `admin`/`staff`/`viewer`로 확장, 7·8장 참고)* | 초기 단일 공용 암호(7장)에서 다중 계정 RBAC(`auth_user`)로 확장(활성 계정 1명일 때는 암호만 입력 하위 호환). 감사로그 작성자는 로그인 아이디(`username@IP`). 주민등록번호는 DB에 AES-256-GCM 암호화 저장하고 화면 기본 마스킹(`mask_rrn=True`), 성명·연락처는 실명 표시. LAN 모드 실행 시 HTTP 주의 경고 표시 |

### 구현상 현실 조정 (근거 포함)

| 계획서 | 구현 | 이유 |
|---|---|---|
| Alembic | `create_all` + `schema_version` 설정값 | 단일 PC·SQLite 파일 DB, 마이그레이션 도구 부담이 이득보다 큼. 스키마 변경 시 `db/migrations.py`에 함수 추가 |
| Framer Motion | CSS 트랜지션/키프레임 | 의존성·번들 축소, `prefers-reduced-motion` 대응이 단순 |
| Playwright E2E | pytest API 시나리오 + 브라우저 실사용 검증 | 로컬 단일 사용자 환경, 설치 부담 대비 효과 낮음 |
| OR-Tools | networkx `max_flow_min_cost` + 탐욕 폴백 | Python 3.14 휠 호환성 불확실, networkx로 충분(40×120) |
| 사하구 16개 동 인접표 | 설정(JSON)으로 외부화, 기본은 "동일동 1.0 / 그 외 0.3" | 테스트 데이터의 행정동이 가상 이름(15개)이라 실제 인접표가 맞지 않음. 기관이 인접표를 입력하면 0.6 단계 활성화 |

## 1. 실데이터 분석 결과 (설계 반영 사항)

- 대상자 120행 = **사람 120명**(성명+행정동+보호구분으로 구분, 한 사람이 요청 2건 이상인 경우 없음). 같은 이름 13쌍(107개 고유 성명) → **자동 병합하지 않고** "동명이인 후보"로 리포트.
- 요청 세부내용은 "○○ 필요" 정형문 6종, 세부분류 없음 → 규칙 폴백만으론 유형 수준 매칭. 자유문장은 AI/키워드 분류가 담당.
- 해결여부 Y 68 / N 52 → 미해결 52건이 열린 요청, 68건은 `fulfilled`로 이관.
- 자원 40건: **`자원분류`와 `자원내용`이 어긋난 행이 다수**(예: `MF_RICE` + "라면 1박스"). → 의미 유사도로 불일치를 탐지해 AI 검토함에 올림(분류는 자동 변경하지 않음).
- 배부 80건: 기탁자+분류+내용으로 자원에 100% 연결 가능(모호 연결은 리포트). 배부 행에는 사람 ID가 없으므로 (성명, 행정동, 보호구분)으로 사람을 찾고, 없으면 "이력 전용 사람" 생성.
- 자원에 유통기한 열 없음 → 선택 필드로 두고 가져오기 시 비움.

## 2. 단계별 작업 분해

각 단계 = 구현 → 자동 테스트 → 다음 단계. 완료 기준은 계획서 7장을 따름.

### P0 기반
1. 폴더 구조, `backend/.venv`, 의존성 고정(`requirements.txt`), `pytest.ini`
2. `app/codes.py` — 유형 6종·세부분류 29종, 한글 라벨, 한글 유형명 ↔ 코드 변환, 키워드 사전
3. `app/db/models.py` — person / request / donor / resource / allocation / proposal_batch / setting / audit_log / ai_job (+ 설명 캐시 `explanation`)
4. `app/io/excel_import.py` — 헤더 매핑(기존 `headerMap` 유지), 날짜·월 정규화, 사람 식별, 배부→자원/요청 연결, **이관 리포트**(연결률·동명이인·초과 배부·분류/내용 불일치)
5. 설정 서비스(쿨다운·월 최대·가중치·전략) + 감사로그 서비스

### P1 매칭 보드 MVP (규칙 엔진 + API + 화면)
1. `matching/context.py` — 배분 월 단위 사전 집계(이력·초안·재고를 한 번에 로드해 N+1 제거)
2. `matching/eligibility.py` — 하드 제약 + **제외 사유 반환**: 요청 open / 유형 일치 / 유형별 쿨다운(person_id) / 월 최대(확정+초안) / 재고(초안 반영) / 유통기한
3. `matching/scoring.py` — 5요소(필요 적합도·긴급도·취약도·공평성·근접성) 0~1, 요소별 기여도 반환
4. 초안 CRUD(`draft`), 확정 트랜잭션(`commit`: 재고·월 최대 재검증, 규칙 예외 사유 필수, 낙관적 잠금), 취소/되돌리기
5. API: board, candidates(자원→사람 / 사람→자원), drafts, commit, CRUD(persons/requests/resources/donors/allocations), import/export, settings, audit
6. 프런트: 자원 덱 · 사람 보드 · 확정 트레이 · dnd-kit(마우스·터치·키보드) · undo/redo · 적합도 발광/🔒 사유

### P2 AI 이해 (하이브리드 2·3단계)
1. `ai/ollama_client.py` — 헬스체크, JSON Schema `format`, 타임아웃·재시도, 미실행 시 `OllamaUnavailable`
2. `ai/schemas.py` — 코드표 enum 강제 스키마, 응답 검증
3. `ai/fallback_rules.py` — 키워드 분류기(유형·세부분류·긴급 키워드·취약태그)
4. `ai/queue.py` — 단일 asyncio 작업 큐(우선순위: 설명·명령 > 신규 분석 > 일괄), 상태 SSE(`/api/events`)
5. 임베딩(bge-m3) 저장·코사인, 요청/자원 enrichment(`ai_*` 컬럼, 원본 불변, 모델명·프롬프트 버전 기록), 분류 불일치·저신뢰 → **AI 검토함**
6. 빠른 등록(문장 → 구조화 미리보기 → 확인 후 저장)

### P3 자동 배치
1. `matching/optimizer.py` — 탐욕(희소 자원 우선) + min-cost flow(사람×유형 노드 용량 1로 "동일 유형 중복 방지", 사람 용량 = 월 최대 잔여), 전략 슬라이더(긴급↔공평)
2. `proposal_batch` 저장, 제안 카드(source=`ai`), 수정 시 `ai_modified`, 수락률 통계
3. 설명 한 줄: 엔진 수치만 사실 목록으로 gemma에 전달 → 캐시. LLM 불가 시 규칙 기반 문장 폴백

### P4 확장 AI (백엔드 중심)
1. 자연어 명령 — gemma tool calling, 화이트리스트 도구(`set_filter`, `set_weights`, `run_autopilot`, …) → "적용할 변경" 제안만 반환
2. 사진 등록(vision) 엔드포인트, 엑셀 헤더 자동 매핑(미지 헤더만 LLM)
3. 대시보드 지표 + 브리핑 문장

### P5 운영 품질
1. `start.bat` / `start_lan.bat` / `setup.bat`(최초 설치), 프런트 빌드 정적 서빙
2. 자동 백업(시작 시 + 확정 후 SQLite `backup`, 최근 N개 보관), 감사로그 화면
3. 사용자 가이드(`docs/USER_GUIDE.md`)

## 3. 테스트 계획

| 영역 | 테스트 |
|---|---|
| 이관 | 3종 엑셀 → 사람 120 · 요청 120 · 자원 40 · 배부 80, 연결률, 멱등(재가져오기 중복 없음) |
| 자격 | 쿨다운 경계(정확히 N개월), 월 최대(확정+초안 합산), 재고 소진, 유통기한 만료/임박, 동명이인 쿨다운 비오염 |
| 점수 | 요소별 0~1 범위, 가중합 = 100×Σ, 같은 조건 동점 감소(변별력), 임베딩 유무 |
| 확정 | 재고 초과 거부, 동시 확정(버전 충돌), 규칙 예외 사유 필수, 요청 상태·재고 갱신 |
| 최적화 | **제약 위반 0건**(속성 기반 반복 시행), 40×120 < 2초, 전략 슬라이더 방향성 |
| AI | 스키마 검증, 장애/타임아웃 폴백, 키워드 분류 평가셋 정확도, 실제 Ollama 라이브 테스트(`-m live`) |
| API | FastAPI TestClient 시나리오(가져오기 → 후보 → 자동 배치 → 확정 → 내보내기) |
| 프런트 | `tsc` 타입체크 + Vitest(undo 스택·드래프트 스토어) + 빌드 + 브라우저 실사용 확인 |

## 4. 위험 및 대응 (추가분)

- LAN 공유 + 무로그인 → 기본 실행은 `127.0.0.1`만 열고, LAN 실행은 별도 배치파일·경고 문구.
- 분류/내용 불일치 데이터 → 점수에는 **분류와 내용 임베딩을 함께** 사용하고, 불일치는 자동 수정하지 않고 검토함에 노출.
- 16GB RAM → LLM 호출 직렬화(`num_parallel=1`), 테스트는 기본적으로 Ollama를 호출하지 않음(모의 클라이언트).

---

## 5. 구현 결과 (2026-11-19)

### 5.1 단계별 상태

| 단계 | 상태 | 비고 |
|---|---|---|
| P0 기반 | ✅ | 스키마(사람≠요청, ID 연결), 엑셀 3종 손실 없이 이관(사람 120 · 요청 120 · 자원 40 · 배부 80), 멱등 재가져오기, 이관 리포트(CLI·화면), 자동 백업 |
| P1 매칭 보드 | ✅ | 규칙 필터(월 최대·유형별 쿨다운·재고·유통기한, **제외 사유 반환**), 5요소 점수, 초안·확정·취소·낙관적 잠금, dnd-kit(마우스·터치·키보드), 되돌리기/다시하기, 예외 사유 |
| P2 AI 이해 | ✅ | 작업 큐+SSE, enum 스키마 강제+서버 검증, 키워드 폴백, bge-m3 임베딩, AI 검토함, 빠른 등록(문장) |
| P3 자동 배치 | ✅ | networkx min-cost flow + 탐욕 폴백, 전략 슬라이더, 제안 카드(수락/수정/거절), 수락률 KPI, 설명 한 줄 |
| P4 확장 AI | ✅ | 자연어 명령, 사진 등록(vision), 엑셀 헤더 매핑(미리보기·확인), 대시보드·브리핑(규칙 기반) |
| P5 운영 품질 | ◐ | `start.bat`/`start_lan.bat`/`setup.bat`, 자동 백업, 감사로그 화면, 사용자 가이드. **로그인·역할은 결정에 따라 제외**, Windows 서비스·Playwright는 제외(0장 참고) |

### 5.2 계획서 완료 기준 대비 (실측)

| 기준(BUILD_PLAN 7장) | 목표 | 실측 |
|---|---|---|
| 드래그 피드백 / 후보 점수 | < 100 ms | 후보 산출 평균 < 100 ms (테스트 강제), 실서버 자동 배치 52건 약 0.5 s |
| 40×120 자동 배치 | < 2 s, 제약 위반 0건 | < 2 s (테스트 강제), 무작위 8회×2 솔버 반복에서 위반 0건 |
| 유형 분류 정확도(평가셋 39건) | ≥ 90 % | **97.4 %** (38/39) — 실모델 gemma4:e2b, 39건 모두 LLM 응답(폴백 0), 건당 약 3.8 s |
| 세부분류 정확도 | ≥ 75 % | **94.9 %** (37/39), 긴급도 구간 일치 100 % |
| 테스트 이관 손실 | 0 | 0 (배부→자원 연결 80/80, 요청 연결 66/80 — 나머지 14건은 같은 유형 요청이 없는 사람) |
| 명령 시나리오 | 10종 | 모의 클라이언트 단위 테스트 + 실모델 4종 확인(아래). 10종 시나리오 전수 실측은 미실시 |
| 사내 PC 2대 동시 사용 | 통과 | **미검증**(실제 2대 접속 시험 없음). 동시 쓰기·낙관적 잠금은 단위 테스트로 검증 |

### 5.3 테스트 현황
- 백엔드 pytest **105개** (일반 103 + 실모델 `live` 2): 이관 10 · 매칭 20 · 확정 11 · 최적화 9 · API 22 · AI 27 · 동시성 4 · 평가 2
- 프런트엔드 Vitest 5개(되돌리기 스택) + `tsc` 오류 0 + 프로덕션 빌드
- 브라우저 실사용 확인: 보드 렌더, 적합도 발광/🔒, 마우스 드래그 배정, **키보드만으로 배정**, 자동 배치 → 수락 → 확정(52건, 진행률 100 %), 엑셀 헤더 매핑 창, 태블릿·휴대폰 폭에서 가로 넘침 없음

### 5.4 검증 중 발견해 고친 결함 (테스트만으로는 못 잡은 것 포함)
1. **`database is locked`**: AI 분석이 LLM 응답을 기다리는 동안 SQLite 쓰기 잠금을 잡아 사용자의 드롭이 500으로 실패. 실서버에서 AI가 백그라운드로 돌 때만 발생(AI를 끈 테스트는 통과). → LLM 대기 중 트랜잭션을 모두 닫고 응답 후 짧게 기록, 회귀 테스트(`test_concurrency.py`)와 busy_timeout 15 s.
2. **드롭 대상 어긋남**: 자원을 집는 순간 카드가 재정렬·높이 변경되어 dnd-kit이 측정한 위치와 어긋남. → 드래그 중 순서 고정, 사유/이유 칩이 레이아웃을 밀지 않게, 위치 재측정.
3. SQLite가 삭제된 마지막 행의 ID를 재사용 → `AUTOINCREMENT` 적용(감사로그의 삭제된 초안 ID가 다른 행을 가리킬 수 있었음).
4. LLM 계층의 예기치 못한 예외가 폴백이 아니라 `failed`로 끝남 → LLM·임베딩 구간은 모든 예외를 규칙 폴백으로.
5. 수량 파싱이 `10kg`을 수량으로 읽음, 검토함이 `*_ETC` 제안을 불일치로 표시하던 노이즈.
6. 엑셀 헤더 매핑: AI가 "담당자 메모"를 이미 채워진 "세부 내용"/"성명"/"월"에 연결해 **실제 데이터를 덮어쓰거나** 가져오기가 충돌 → 채워진 항목 제외, 한 항목에 열 하나만, 값 타당성 검사(날짜·숫자), 화면에서 중복 경고.
7. 배치 파일: `chcp 65001`+UTF-8 한글은 cmd가 줄을 잘못 읽음 → CP949 저장, `if` 블록 안 `echo`의 `)` 제거.
8. **`start.bat` 실행 시 "연결할 수 없음"/빈 화면**: 서버 기동에 약 3.3초가 걸리는데 `start ""` 로 브라우저를 동시에 열어 서버보다 먼저 접속했음. → 서버가 `/api/health` 로 응답할 때까지 기다렸다가 여는 `--open` 으로 교체(실제 `start.bat` 실행으로 확인: 3.8초 뒤 열림, 그 시점 health 200). 함께 막은 것: 옛 `index.html` 캐시로 인한 빈 화면(index 는 `no-cache`, 해시된 assets 는 immutable), `dist` 없을 때 JSON 404 대신 안내 페이지, 이미 실행 중인 서버/포트 충돌 감지.
9. 사진 인식이 `10kg`을 수량으로 읽고 유통기한을 비움 → 프롬프트로 수량(개수 단위)·유통기한 규칙 명시 후 재측정(수량 12·유통기한 2027-05-31·백미 10kg 정확).

### 5.5 계획서와 달라진 점과 한계
- **자연어 명령**: 계획서의 "gemma4 tool calling" 대신 **도구 이름·인자를 enum으로 묶은 JSON Schema 구조화 출력**을 사용. 실측에서 네이티브 tool calling은 인자를 비우거나 조건("의료만")을 빠뜨렸고, 구조화 출력은 의도대로 나옴. 화이트리스트·인자 검증·사용자 [적용] 승인은 그대로.
- **키워드 폴백 정확도는 낙관적**: 사전과 평가셋을 같은 사람이 만들어 100 %에 가깝게 나옴. 의미 있는 측정은 LLM 쪽 수치.
- **소형 모델 한계**: 헤더 추천은 틀릴 수 있어 항상 사람 확인 단계를 둠. 사진 인식은 깨끗한 합성 이미지 1장으로만 확인(실제 기탁서 사진은 미검증).
- 행정동 인접표는 비어 있음(테스트 데이터의 동 이름이 가상). 기관이 설정 화면에 입력해야 근접성 0.6 단계가 켜짐.
- 이름·연락처는 **실명 그대로 표시**(마스킹 제거). 로그인이 없으므로 LAN 공유 시 같은 망의 누구나 볼 수 있음.
- 대시보드 브리핑은 규칙 기반 문장(야간 LLM 브리핑은 미구현).
- 프런트 E2E 자동화(Playwright)는 없고 브라우저 수동 확인으로 대체.

---

## 6. 기능 확장 · 경량화 · 리팩토링 및 배포 패키징 (2026-11-20)

### 6.1 추가된 주요 기능 (5장 이후)
- **지원 상담 워크벤치 (`frontend/src/features/intake/`)**: 창구 민원 접수 → 기존 대상자 360° 브리핑(월 한도·1년 수혜·쿨다운·진행 중 요청) → 자유 문장 AI 분석 → 보유 자원 실시간 매칭 시뮬레이션(`/api/match/preview`) → 원스톱 등록/초안/즉시 확정/현장 배부완료.
- **기준 정보 동적 관리 (`/api/catalog`)**: 자원 유형·세부분류(이름·줄임말·아이콘), 보호구분 및 취약도 점수, 행정동 및 인접 행정동 표를 설정 화면에서 CRUD 관리.
- **기관 브랜딩 (`/api/branding`)**: 헤더 기관 로고(256px PNG 자동 리사이즈, DB 저장) 및 기관명 설정.
- **대상자 성별·생년월일(주민번호 파싱 포함)** 및 **자원 카드 색상 태그(8색)** 추가.

### 6.2 배포 경량화 결과
- **백엔드 런타임 의존성 대폭 축소 (`backend/requirements.txt`)**:
  - `numpy` 제거 → `app/ai/vectors.py` 를 Python 표준 라이브러리 `array('f')` + `math`/`operator` 로 대체(기존 SQLite float32 BLOB 100% 호환).
  - `networkx` 제거 → `app/matching/optimizer.py` `solve_flow` 를 순수 Python Successive Shortest Path(Dijkstra + Johnson 포텐셜) Min-Cost Max-Flow 로 대체(동일 전역 최적해, 40×120 최적화 통과).
  - `uvicorn[standard]` → `uvicorn` (불필요한 `websockets`/`watchfiles`/`PyYAML`/`python-dotenv` 제거).
  - 테스트 전용 `pytest`/`pytest-asyncio` 를 `backend/requirements-dev.txt` 로 분리.
  - 최종 런타임 패키지 **6종**: `fastapi`, `uvicorn`, `sqlalchemy`, `openpyxl`, `httpx`, `python-multipart`.
- **프런트엔드 프로덕션 번들 축소 (`frontend/dist`)**:
  - `pretendard` 다이나믹 서브셋(92개 `.woff2` 파일, 2.82 MB + CSS 55 KB) → KS X 1001 정적 서브셋 3종(`Regular`/`SemiBold`/`Bold`, 0.78 MB + CSS ~0.5 KB)으로 교체.
  - `Gauge`·`Explain`·`OverrideDialog` 를 `components/` 공용 위치로 이동해 `IntakePage` 로 새어 들어가던 `@dnd-kit/core` (~48 KB) 를 `BoardPage` 청크로 완전 격리(`Explain` 청크 48.7 KB → 2.65 KB).
  - 미사용 컴포넌트(`RequestForm`), 미사용 CSS 변수·키프레임, 미사용 아이콘 재내보내기 제거.
  - **총 `frontend/dist` 크기: 3.33 MB (105개 파일) → 1.24 MB (18개 파일, -63%)**.

### 6.3 코드 리팩토링 요약
- **백엔드**: `api/manage.py`(572줄)를 도메인별 5개 모듈(`manage_common`/`manage_persons`/`manage_requests`/`manage_resources`/`manage_allocations`) + 통합 라우터로 분해, `services/dashboard.py` 및 `matching/engine.py:preview_for_request` 분리, `db/kv.py` 공용 설정 헬퍼·`eligibility.active_cooldown`·`allocation.recompute_resource_allocated`/`sync_request_status`·`excel_import._upsert_person` 중복 제거, `autopilot.run` 중복 `MatchContext.build` 제거, 업로드 크기 제한 사전 적용.
- **프런트엔드**: `PersonFields`·`QtyStepper`·`StepBadge`·`CategorySelect`·중앙 상태 라벨(`design/tokens.ts`) 공용화, 대형 페이지(`IntakePage`, `PersonPanel`, `ResourceMatcher`, `SettingsPage`, `BoardPage`, `RegistryPage`) 모듈 분해, `IntakePage` 요청 내용 미리보기 250ms 디바운스 및 `BoardPage` 단축키 리스너 의존성 수정.

### 6.4 검증 및 배포 패키징
- 백엔드 pytest **133개 전체 통과** (`numpy`/`networkx` 의존성 0건), 프런트엔드 Vitest **5개 통과** + `tsc --noEmit` 오류 0 + `vite build` 성공.
- 브라우저 1440×900 실화면 검증(현황·지원 상담·매칭 보드·등록/관리·AI 검토함·설정 6개 화면 콘솔 오류 0건, 네트워크 오류 0건) 및 매뉴얼용 스크린샷 6종(`docs/screenshots/`) 생성.
- 재현 가능한 배포 패키징 스크립트(`package_release.ps1`) 작성 및 `release/sharing_happiness_deploy.zip` 생성.

---

## 7. 운영 반영 개선 (2026-11-27 ~ 2026-12-18)

### 7.1 변경 내용
| 날짜 | 영역 | 내용 |
|---|---|---|
| 11-27 | 화면 | 대비 개선, 자원 번호(`자원-00001`) 표기, 현황 대시보드 정리 |
| 12-13 | 명부 | 대상자 명부 현행화(자격분류·자격명·가구·장애·의료급여 등), **대상자를 가구주(본인)로 한정**하고 가구원은 가구주 아래에서 관리, 테스트 데이터를 가구 단위(114가구 258명)로 재생성 |
| 12-13 | 설치 | 새 PC 설치 안정화(`setup.ps1`/`start.ps1` 로직 분리, Python·Node.js 자동 준비) |
| 12-13 | 보안 | **암호만 입력하는 로그인**(최초 암호는 서버 PC에서만 설정, 해시 저장, 실패 시 잠금, 1시간 무조작 시 재로그인, CSRF·보안 헤더). 0장의 "로그인 없음" 결정을 대체 |
| 12-17 | 개인정보 | 주민등록번호를 화면에서 숨김(저장·가구 연결에만 사용) |
| 12-17 | 메뉴 | 등록/관리 해체 → 주 메뉴 `현황 ┃ 지원 상담 · 매칭 보드 · 배부 현황 ┃ 대상자 · 자원`, AI 검토함은 헤더 버튼 |
| 12-17 | 업무 흐름 | 지원 상담에서 초안 단계 없이 바로 배부 확정, **입고 즉시 배분**(자원 등록 직후 '받을 사람 고르기'로 확정) |
| 12-18 | 현황 | '재고 부족' 경고를 **오래 남은 자원**(들어온 지 7일 이상 남은 자원, 설정 가능)으로 교체, 매칭 보드는 대량 입고용으로 안내 |
| 12-18 | 목록 | 대상자 '배부 내역'(정렬 가능)·자원 '배부 현황'(상태 아이콘·수량·전달 막대), 내역 팝업에서 대상자·자원으로 이동 |
| 12-18 | 헤더 | 자연어 명령창(`Ctrl+K`)과 헤더 월 선택 제거(배분은 늘 이번 달), '잠그기' → '로그아웃' |
| 12-18 | 지원 상담 | 최근 수혜 이력 항목을 펼쳐 자원 정보 확인·자원 수정 창으로 이동 |
| 12-18 | 업데이트 | **설정 → 시스템 → 프로그램 업데이트**: GitHub 공개 저장소(`main`)를 로그인 없이 확인·적용, 바뀐 파일로 재실행/새로고침 필요 여부 판단, 적용 전 DB 백업·실패 시 되돌리기, 화면 변경 시 자동 재빌드. 서버 PC(127.0.0.1 접속)에서만 실행 가능 |

### 7.2 업데이트 기능 설계 요점
- 비교 기준은 `git` 커밋. 받을 때는 저장소 주소(`HAPPY_UPDATE_REPO`, 기본 공개 HTTPS)를 직접 지정하고 자격 증명 관리자를 꺼서, 로그인 창이나 PC에 남은 로그인 정보의 영향을 받지 않음.
- fast-forward로만 적용. 다른 브랜치, push 안 한 커밋, 직접 고친 파일이 있으면 적용하지 않고 이유를 보여 줌.
- 재실행 판단: `backend/app/**`·`requirements.txt` → 재실행, `frontend/**` → 화면 재빌드 후 새로고침, 실행 스크립트 → 다음 실행부터 적용, 그 밖(문서·테스트) → 없음. 서버가 켜질 때의 커밋을 기억해 두어 재실행 전까지 안내가 남음.
- 화면 재빌드는 `var/update_dist`에 먼저 만든 뒤 `index.html`을 마지막에 바꿔 넣어, 도중에 깨진 화면이 나가지 않음.
- 한계: 배포 ZIP 설치본(`.git` 없음)은 화면에서 업데이트할 수 없음.

### 7.3 검증
- 백엔드 pytest **205개 통과**(실모델 `live` 2개 제외, 2026-12-18 당시), 프런트엔드 Vitest **11개 통과** + `tsc --noEmit` 오류 0 + `vite build` 성공.
- 업데이트: 로컬 bare 저장소로 확인·적용·되돌리기·차단 조건 테스트, 실제 공개 저장소에 자격 증명 없이 확인 성공, 복사본 설치본에서 화면 변경(새로고침 안내)·서버 변경(재실행 안내 → 재실행 후 해제) 실사용 확인.
- 매뉴얼용 스크린샷 7종(`docs/screenshots/`, 업데이트 화면 추가)을 테스트 데이터로 최신 화면에 맞춰 다시 찍음(1440×900, 헤드리스 Chrome).

---

## 8. P0 보안·정합성 정비 및 대상자 폼 UI/UX 개편 (2026-12-18)

### 8.1 보안·프라이버시·RBAC 정비
- **주민등록번호 DB 암호화 (`backend/app/db/crypto.py`, 스키마 v9)**: `Person.rrn` / `Person.head_rrn`에 `EncryptedRRN` `TypeDecorator`(AES-256-GCM, 랜덤 논스) 적용. 키는 `HAPPY_RRN_KEY` 또는 `var/.rrn.key`에 백업 폴더와 분리 보관. 정확 일치·중복 검사·가구주 매칭을 위해 결정적 HMAC-SHA256 인덱스(`rrn_hash`, `head_rrn_hash`)와 ORM 동기화 리스너를 도입하고, `migrations.py` v9 마이그레이션에서 기존 평문 주민번호를 자동 암호화.
- **프라이버시 기본값 및 의존성**: `mask_rrn` 기본값을 `True`로 전환. `requirements.txt` 및 `scripts/common.ps1`에 `cryptography>=42.0` 추가(백엔드 런타임 패키지 7종).
- **경량 RBAC (`services/auth.py`, `api/auth.py`, `api/deps.py`, `AuthGate.tsx`)**: `auth_user` 테이블 신설(`admin` · `staff` · `viewer`). 활성 계정이 1명일 때는 암호만으로 로그인하는 하위 호환을 유지하고, 2명 이상이면 아이디+암호로 전환. 마지막 활성 관리자 강등·비활성화·삭제 차단, `scrypt` 연산을 `_lock` 밖으로 분리해 로그인 직렬화 DoS 해소, `audit_log.actor`에 실제 로그인 계정 기록.
- **운영 웹/입출력 보안**: `HAPPY_DEV=1`일 때만 Vite 개발 서버(`5173`) CORS/Origin 허용(`main.py`, `api/auth.py`), HTTPS 프록시(`X-Forwarded-Proto: https`) 시 쿠키 `Secure` 적용, `excel_export.py` 셀 수식 인젝션(`=`, `+`, `-`, `@`, 탭/개행) 무력화, `/api/ai/parse/resource-photo` 매직바이트 검증(`sniff_image`).

### 8.2 정합성·AI 직렬화·동시성·성능 정비
- **동적 카탈로그 Split-Brain 해소**: `catalog.ai_taxonomy()` · `type_icons()` · `type_of_category()`를 추가해 AI 스키마(`schemas.py`), 키워드 폴백(`fallback_rules.py`), 보강(`enrich.py`), 설명(`explain.py`), 직렬화(`serializers.py`), 검토 적용(`system.py`), 엑셀 가져오기(`excel_import.py`)가 모두 DB 기준 정보를 동적으로 참조하도록 통일. `Request`/`Resource`/`Allocation.type` 컬럼을 `String(8)`으로 확장.
- **Ollama 단일 슬롯 직렬화 & 설명 캐시 무효화**: `ai/queue.py`의 `ollama_slot()` 락을 백그라운드 큐와 대화형 엔드포인트(`parse/*`, `map-headers`, `io/preview`)가 공유해 `OLLAMA_NUM_PARALLEL=1` 준수. `ExplanationCache.facts_hash`를 도입해 날짜·대기일수·수혜이력·요청 내용 변경 시 오래된 LLM 설명을 자동 무효화.
- **원자적 일괄 확정 & 동시 커밋 경합 차단**: `allocation.py`에 SQLite 쓰기 락 선점(`_acquire_write_lock`)과 단일 트랜잭션 `batch_confirm()`(`POST /api/allocations/batch-confirm`) 구현, `IntakePage.tsx` 전환으로 다중 자원 확정 시 부분 확정 방지.
- **최적화기·성능·설정·감사로그 보완**: `optimizer.solve_flow`에서 복합 요청(다중 `ai_needs`)이 한 배치에 2회 이상 배정되지 않도록 반복 재최적화, `GET /api/board` `with_vectors=False`, `GET /api/persons/{pid}/summary` 전용 `MatchContext.for_person()`, 누락 인덱스 6종(`request.ai_status/reviewed`, `resource.ai_status/reviewed`, `allocation.batch_id`, `audit_log(entity, entity_id)`), `backup_keep` DB 설정 실제 연동, `PATCH /api/resources/{rid}` 422 검증 및 `deliver`/`logout`/`PATCH` 감사로그 보완.
- **의료급여 표준 정규화 (스키마 v10)**: `codes.py:normalize_medical_aid` · `MEDICAL_AID_TYPES = ["1종", "2종"]` 및 `roster.ts:normalizeMedicalAid`를 도입해 `'의료급여1종'` / `'의료급여 2종'` / `'1'` / `'해당없음'` 등을 표준 `'1종'` / `'2종'` / `''`으로 정규화하고, `excel_import.py` · `manage_common.py` · `catalog.py` 일관 적용 및 `migrations.py` v10 마이그레이션으로 기존 DB를 자동 정비.

### 8.3 대상자 추가/수정 UI/UX 개편
- **3개 섹션 통합 폼 (`frontend/src/components/PersonFields.tsx:PersonForm`)**: ① 기본 인적사항(연락처·거주지 통합) · ② 복지 자격/보호구분/장애(`.qual-pill` 복수 선택 토글 칩·의료급여 세그먼트·장애 정보) · ③ 가구·메모(소속 가구원이 있는 경우 가구원 조회 표시·가구 메모)로 재구성. `modal`(2열 균형 카드)과 `compact`(360px 사이드바용 1열+접이식 요약 카드) 두 레이아웃 제공.
- **주민등록번호 단일 입력 및 엑셀 명부 연계 (`PersonFields.tsx`, `roster.ts:parseRrn`, `RegistryEditors.tsx`, `PersonSummaryCard.tsx`, `manage_persons.py`, `manage_common.py`)**: `대상자 추가/수정` 폼의 중복 `생년월일` 입력란을 제거하고 `주민등록번호` 단일 입력으로 통합해 입력 즉시 생년월일·만 나이·성별을 실시간 추출 표시하고, 수정 시 기존 `birth_date`를 전송하지 않아 주민번호 변경 시 서버에서 생년월일·성별을 재산출하며, `본인` 등록·수정 시 `head_rrn` 자동 연계로 엑셀 명부 업로드와 1:1 정합성을 유지(`지원 상담 → 신규 등록`의 간편 `BirthDateInput`은 유지). `보유자격 (명부 원문)` 입력칸은 `AutoGrowTextarea`로 긴 원문도 내용 길이에 맞춰 자동 줄바꿈·높이 확장 표시.
- **기준 정보 동적 관리 확장 (`services/catalog.py`, `api/catalog.py`, `CatalogPanel.tsx`, `codes.py`, `roster.py`, `manage_common.py`, `excel_import.py`)**: `설정 → 기준 정보`에서 자원 유형·보호구분·행정동 외에 **복지 자격명(`수급자`·`차상위`)**, **장애유형**, **장애정도**를 추가·이름 변경·삭제할 수 있도록 확장하고 대상자 등록·수정·엑셀 명부 가져오기까지 동적 코드표로 일관 연동.
- **소속 가구원 조회 및 가구주↔가구원 상호 전환 (`manage_persons.py`, `serializers.py`, `roster.ts:fetchPersonDetail`, `PersonFields.tsx`, `RegistryEditors.tsx`, `RegistryTables.tsx`, `RegistryPage.tsx`, `PersonSummaryCard.tsx`)**: 단건 상세 엔드포인트 `GET /api/persons/{pid}`(404 시 `/summary` 자동 폴백 지원) 및 확장된 `member_out`을 추가해 가구주의 `대상자 수정` 창(`3. 가구 · 메모`)과 `대상자` 목록 `가구원(관계)` 열·상담 브리핑 카드에서 소속 가구원의 인적·자격·장애·연락처 정보를 바로 조회하고, 클릭 한 번으로 가구원 상세 창 ↔ 가구주 상세 창을 상호 전환·수정할 수 있도록 구현.
- **매칭 보드 개편: 2열 자원 덱 및 배분규칙·가중치 기반 일반 배분 (`BoardPage.tsx`, `DeckCard.tsx`, `GeneralPersonCard.tsx`, `AutopilotPanel.tsx`, `Tray.tsx`, `board.py`, `allocation.py`, `eligibility.py`, `scoring.py`, `engine.py`, `optimizer.py`, `autopilot.py`)**: 자원 덱 폭을 1.5배(`28.5rem`)로 확장하고 자원 카드를 2열로 배치. 중앙 패널을 **도움 요청**(기본 우선)과 **일반 배분 · 전체 대상자** 탭으로 구분해, 무요청 대상자도 배분규칙(`check_person`: 명단 제외·가구원·쿨다운·중복·월 한도·재고·유통기한)과 점수 가중치(`score_person`: 보호구분 취약도+장애·공평성·근접성) 기준으로 조회·정렬·드래그/원클릭 배정(`request_id=None`) 및 2단계 AI 자동 배치가 가능하도록 확장.
- **고정 헤더/푸터 모달 및 컨트롤 정돈 (`ui.tsx`, `index.css`, `RegistryEditors.tsx`, `PersonSummaryCard.tsx`, `PersonPanel.tsx`)**: `.modal-shell`/`.modal-head`/`.modal-body`/`.modal-foot` 도입으로 스크롤 시 제목·실시간 요약 배지·저장 버튼 고정, 모달 오픈 시 본문 첫 입력칸 자동 포커스, `BirthDateInput`의 `직접 선택` 접이식 드롭다운화, `PersonEditor` `saving` 중복 저장 가드.
- **지원 상담 2단계 선택사항화 (`IntakePage.tsx`, `RequestComposer.tsx`, `ResourceMatcher.tsx`, `IntakeDock.tsx`, `IntakeCompletedBanner.tsx`, `engine.py`, `allocation.py`, `board.py`)**: 2단계("어떤 도움이 필요한가요?")의 모든 항목을 선택사항으로 전환해 대상자 선택만으로 `preview_for_request` 가중치 기반 자원 추천과 `batch_confirm(person_id)` 무요청 즉시 배부 확정을 지원.

### 8.4 검증
- 백엔드 pytest **226개 전체 통과**(신규 `tests/test_security_p0.py`, `test_catalog.py`, `test_household.py`, `test_roster.py`, `test_allocation.py`, `test_migration.py` 포함, 실모델 `live` 2개 제외).
- 프런트엔드 Vitest **13개 통과** + `tsc --noEmit` 오류 0 + `vite build` 성공.
