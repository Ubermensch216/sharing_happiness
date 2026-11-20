@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ============================================================
echo  행복나눔 AI 매칭 서비스 - 최초 설치
echo ============================================================

REM 사용할 모델. 환경변수(HAPPY_LLM_MODEL, HAPPY_EMBED_MODEL)로 바꿀 수 있고 기본값은 backend\app\config.py 와 같습니다.
set "LLM_MODEL=%HAPPY_LLM_MODEL%"
if not defined LLM_MODEL set "LLM_MODEL=gemma4:e2b"
set "EMBED_MODEL=%HAPPY_EMBED_MODEL%"
if not defined EMBED_MODEL set "EMBED_MODEL=bge-m3"
set "AI_FAIL="

where python >nul 2>nul
if errorlevel 1 (
  echo [오류] Python 3.12 이상이 필요합니다. https://www.python.org 에서 설치한 뒤 다시 실행하세요.
  pause & exit /b 1
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/5] 가상환경 만드는 중...
  python -m venv backend\.venv || (echo [오류] 가상환경 생성 실패 & pause & exit /b 1)
) else (
  echo [1/5] 가상환경이 이미 있어 건너뜁니다.
)
echo [2/5] 패키지 설치 중... 이미 설치된 패키지는 건너뜁니다.
backend\.venv\Scripts\python.exe -m pip install -q -r backend\requirements.txt || (echo [오류] 패키지 설치 실패 & pause & exit /b 1)

if exist "frontend\dist\index.html" (
  echo [3/5] 화면 파일이 이미 있어 건너뜁니다. frontend\dist
) else (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo [경고] Node.js 가 없어 화면을 빌드할 수 없습니다. frontend\dist 폴더를 복사해 넣거나 Node.js 를 설치하세요.
  ) else (
    echo [3/5] 화면 빌드 중...
    pushd frontend
    call npm install --no-audit --no-fund && call npm run build
    popd
  )
)

REM ------------------------------------------------------------
REM [4/5] Ollama 설치 - 이미 설치되어 있으면 건너뜁니다.
REM AI 는 선택 기능이므로 여기서 실패해도 설치는 계속 진행합니다.
REM ------------------------------------------------------------
echo [4/5] Ollama 확인 중...
call :find_ollama
if not defined OLLAMA_EXE goto :install_ollama
echo        Ollama 가 이미 설치되어 있어 건너뜁니다.
goto :ollama_ready

:install_ollama
echo        Ollama 가 없어 설치합니다.
where winget >nul 2>nul
if errorlevel 1 goto :ollama_download
echo        winget 으로 설치 중...
winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
call :find_ollama
if defined OLLAMA_EXE goto :ollama_ready

:ollama_download
echo        설치 파일을 직접 내려받습니다. https://ollama.com/download/OllamaSetup.exe
set "OLLAMA_SETUP=%TEMP%\OllamaSetup.exe"
curl.exe -L --fail -o "%OLLAMA_SETUP%" https://ollama.com/download/OllamaSetup.exe
if errorlevel 1 goto :ollama_fail
start /wait "" "%OLLAMA_SETUP%" /SILENT
del /q "%OLLAMA_SETUP%" >nul 2>nul
call :find_ollama
if not defined OLLAMA_EXE goto :ollama_fail
echo        Ollama 설치 완료.

:ollama_ready
REM Ollama 서버가 꺼져 있으면 띄웁니다.
call :ollama_alive
if not errorlevel 1 goto :models
echo        Ollama 서버를 시작합니다...
start "" /min "%OLLAMA_EXE%" serve
for /l %%N in (1,1,30) do (
  timeout /t 1 /nobreak >nul
  call :ollama_alive
  if not errorlevel 1 goto :models
)
echo [경고] Ollama 서버가 응답하지 않아 모델 설치를 건너뜁니다.
set "AI_FAIL=1"
goto :after_ollama

:ollama_fail
echo [경고] Ollama 설치에 실패했습니다. https://ollama.com/download 에서 직접 설치해 주세요.
set "AI_FAIL=1"
goto :after_ollama

:models
echo [5/5] AI 모델 확인 중...
call :pull_model "%LLM_MODEL%"
call :pull_model "%EMBED_MODEL%"

:after_ollama
echo.
if defined AI_FAIL (
  echo AI 기능을 완전히 준비하지 못했습니다. Ollama 설치 후 아래 두 명령을 실행하면 AI 매칭이 켜집니다.
  echo    ollama pull %LLM_MODEL%
  echo    ollama pull %EMBED_MODEL%
  echo 없어도 규칙 기반 매칭 보드는 정상 동작합니다.
) else (
  echo AI 기능 준비 완료: %LLM_MODEL% / %EMBED_MODEL%
)
echo.
echo 설치 완료. start.bat 을 실행하세요.
pause
exit /b 0

REM ============================================================
REM 서브루틴
REM ============================================================

:find_ollama
REM PATH 또는 기본 설치 위치에서 ollama.exe 를 찾아 OLLAMA_EXE 에 담습니다.
REM 방금 설치한 경우 이 창의 PATH 는 갱신되지 않아 기본 위치도 확인합니다.
set "OLLAMA_EXE="
for /f "delims=" %%I in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%I"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
exit /b 0

:ollama_alive
REM 서버가 응답하면 0, 아니면 1
"%OLLAMA_EXE%" list >nul 2>nul
exit /b %errorlevel%

:pull_model
REM 이미 받아둔 모델이면 건너뜁니다.
"%OLLAMA_EXE%" show %~1 >nul 2>nul
if not errorlevel 1 (
  echo        %~1 이미 설치되어 있어 건너뜁니다.
  exit /b 0
)
echo        %~1 내려받는 중... 용량이 커서 시간이 걸릴 수 있습니다.
"%OLLAMA_EXE%" pull %~1
if errorlevel 1 (
  echo [경고] %~1 내려받기에 실패했습니다. 나중에 ollama pull %~1 로 다시 시도하세요.
  set "AI_FAIL=1"
)
exit /b 0
