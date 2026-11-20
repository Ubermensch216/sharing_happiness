@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo 최초 실행입니다. setup.bat 을 먼저 실행합니다...
  call setup.bat
) else (
  "backend\.venv\Scripts\python.exe" -c "import fastapi, uvicorn, sqlalchemy, openpyxl, httpx" >nul 2>nul
  if errorlevel 1 (
    echo 실행 환경을 점검하고 복구합니다...
    call setup.bat
  )
)
if not exist "frontend\dist\index.html" (
  echo 화면 파일을 준비합니다...
  call setup.bat
)
if not exist "frontend\dist\index.html" (
  echo [오류] 화면 파일 frontend\dist 가 없습니다. setup.bat 을 다시 실행하세요.
  pause & exit /b 1
)

REM Ollama 가 설치되어 있고 꺼져 있으면 백그라운드로 자동 기동합니다[없어도 정상 동작].
set OLLAMA_NUM_PARALLEL=1
set OLLAMA_MAX_LOADED_MODELS=2
set "OLLAMA_EXE="
for /f "delims=" %%I in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%I"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
if defined OLLAMA_EXE (
  "%OLLAMA_EXE%" list >nul 2>nul
  if errorlevel 1 start "" /min "%OLLAMA_EXE%" serve
)

echo ============================================================
echo  행복나눔 AI 매칭 서비스   http://127.0.0.1:8000
echo  서버가 준비되면 브라우저가 자동으로 열립니다. [보통 3~10초]
echo  종료하려면 이 창을 닫거나 Ctrl+C 를 누르세요.
echo  이 PC에서만 접속됩니다. [같은 건물 PC와 공유하려면 start_lan.bat]
echo ============================================================
cd backend
.venv\Scripts\python.exe -m app.cli serve --open
pause