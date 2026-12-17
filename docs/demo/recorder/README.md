# 시연 영상 녹화 스크립트

화면이 바뀌면 영상을 다시 만들 수 있도록 남겨 둔 녹화 도구입니다(실행 대상: 이 프로젝트의 Python 백엔드 + 빌드된 프런트).

- `lib.mjs`  : Playwright(playwright-core)로 앱을 iframe에 띄우고, 가짜 커서·빨간 하이라이트 테두리·하단 자막 띠를 얹은 뒤 CDP 스크린캐스트를 H.264로 변환합니다.
- `demo.mjs` : 5분 시연 대본(장면·자막·클릭/입력 순서). 자막 길이는 글자 수에 비례해 자동으로 정해집니다(`caption()`의 `cps`).
- `env.mjs`  : 매번 같은 상태로 녹화하도록 AI 분석이 끝난 데모 DB를 복사해 서버를 띄웁니다.

사용 전 준비(경로는 파일 안의 절대경로를 환경에 맞게 고치세요):
1. `npm i playwright-core`, 크롬 실행 파일 경로(`CHROME`), ffmpeg 실행 파일 경로(`ffpath.mjs`, 예: pip의 imageio-ffmpeg 바이너리).
2. 데모 DB 만들기: 빈 DB에 `data/*.xlsx` 4종(또는 `load_demo_data.bat`)을 가져온 뒤 서버를 켜 AI 분석 큐가 끝날 때까지 기다리고(약 10분), DB를 `baked.db`로 저장.
3. `node demo.mjs ./out.mp4`
