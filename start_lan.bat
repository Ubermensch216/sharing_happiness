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

echo ============================================================
echo  [경고] LAN 공유 모드
echo  - 같은 네트워크의 모든 PC 가 로그인 없이 접속해 개인정보를 볼 수 있습니다.
echo  - 사내 신뢰 가능한 망에서만 사용하세요. 공용 Wi-Fi 에서는 사용하지 마세요.
echo  - 다른 PC 에서는 아래 IPv4 주소 뒤에 :8000 을 붙여 접속합니다.
echo ============================================================
ipconfig | findstr /i "IPv4"
echo.
choice /m "LAN 공유 모드로 시작할까요"
if errorlevel 2 exit /b 0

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

REM Windows 방화벽 허용 창이 뜨면 '개인 네트워크'만 허용하세요.
cd backend
.venv\Scripts\python.exe -m app.cli serve --lan --open
pause