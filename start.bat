@echo off
setlocal
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo 최초 실행입니다. setup.bat 을 먼저 실행합니다...
  call setup.bat
)
if not exist "frontend\dist\index.html" (
  echo [오류] 화면 파일 frontend\dist 가 없습니다. setup.bat 을 다시 실행하세요.
  pause & exit /b 1
)

REM Ollama 는 켜져 있으면 자동으로 사용합니다(없어도 동작). OLLAMA_NUM_PARALLEL=1: 16GB PC 에서 모델 1개만 동시 실행
set OLLAMA_NUM_PARALLEL=1
set OLLAMA_MAX_LOADED_MODELS=2

echo ============================================================
echo  행복나눔 AI 매칭 서비스   http://127.0.0.1:8000
echo  서버가 준비되면 브라우저가 자동으로 열립니다. (보통 3~10초)
echo  종료하려면 이 창을 닫거나 Ctrl+C 를 누르세요.
echo  이 PC에서만 접속됩니다. (같은 건물 PC와 공유하려면 start_lan.bat)
echo ============================================================
cd backend
.venv\Scripts\python.exe -m app.cli serve --open
pause
