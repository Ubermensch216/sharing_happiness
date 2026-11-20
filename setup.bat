@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ============================================================
echo  행복나눔 AI 매칭 서비스 - 최초 통합 설치
echo  필요한 환경[Python / 패키지 / 화면 / Ollama AI]을 자동 준비합니다.
echo ============================================================

REM 사용할 AI 모델. 환경변수로 덮어쓸 수 있으며 기본값은 backend\app\config.py 와 같습니다.
set "LLM_MODEL=%HAPPY_LLM_MODEL%"
if not defined LLM_MODEL set "LLM_MODEL=gemma4:e2b"
set "EMBED_MODEL=%HAPPY_EMBED_MODEL%"
if not defined EMBED_MODEL set "EMBED_MODEL=bge-m3"
set "AI_FAIL="
set "PY_INSTALLER_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "NODE_MSI_URL=https://nodejs.org/dist/v22.14.0/node-v22.14.0-x64.msi"

REM ------------------------------------------------------------
REM [1/6] Python 3.12 이상 확인 및 자동 설치
REM ------------------------------------------------------------
echo [1/6] Python 3.12 이상 확인 중...
call :find_python
if defined PYTHON_EXE (
  echo        Python 확인 완료: %PYTHON_EXE%
  goto :python_ready
)

echo        Python 3.12 이상이 없어 자동 설치를 시작합니다...
where winget >nul 2>nul
if errorlevel 1 goto :python_download
echo        winget 으로 Python 3.12 설치 중...
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :find_python
if defined PYTHON_EXE goto :python_installed

:python_download
echo        공식 설치 파일을 내려받습니다: %PY_INSTALLER_URL%
set "PY_SETUP=%TEMP%\python-3.12.10-amd64.exe"
curl.exe -L --fail -o "%PY_SETUP%" "%PY_INSTALLER_URL%"
if errorlevel 1 goto :python_fail
echo        Python 3.12 설치 중... 잠시만 기다려 주세요 [약 1~2분].
start /wait "" "%PY_SETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_doc=0 SimpleInstall=1
del /q "%PY_SETUP%" >nul 2>nul
call :find_python
if not defined PYTHON_EXE goto :python_fail

:python_installed
echo        Python 3.12 설치 완료: %PYTHON_EXE%

:python_ready
REM ------------------------------------------------------------
REM [2/6] 가상환경(backend\.venv) 준비
REM 다른 PC에서 복사해 온 깨진 가상환경이면 지우고 다시 만듭니다.
REM ------------------------------------------------------------
if exist "backend\.venv\Scripts\python.exe" (
  "backend\.venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>nul
  if errorlevel 1 (
    echo [2/6] 기존 가상환경이 현재 PC와 맞지 않아 다시 만듭니다...
    rmdir /s /q "backend\.venv" >nul 2>nul
  )
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [2/6] 가상환경 만드는 중...
  "%PYTHON_EXE%" -m venv backend\.venv
  if errorlevel 1 (
    echo [오류] 가상환경 생성에 실패했습니다.
    pause & exit /b 1
  )
) else (
  echo [2/6] 가상환경이 이미 준비되어 있어 건너뜁니다.
)

"backend\.venv\Scripts\python.exe" -m pip --version >nul 2>nul
if errorlevel 1 (
  "backend\.venv\Scripts\python.exe" -m ensurepip --upgrade >nul 2>nul
)

REM ------------------------------------------------------------
REM [3/6] 백엔드 패키지 설치
REM ------------------------------------------------------------
echo [3/6] 백엔드 필수 패키지 설치 중... 이미 설치된 패키지는 건너뜁니다.
"backend\.venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 (
  echo [오류] 백엔드 패키지 설치에 실패했습니다. 인터넷 연결을 확인하세요.
  pause & exit /b 1
)

REM ------------------------------------------------------------
REM [4/6] 화면 파일(frontend\dist) 확인 및 필요 시 Node.js 설치 후 빌드
REM 배포 패키지(sharing_happiness_deploy.zip)는 frontend\dist 가 이미 들어 있어 건너뜁니다.
REM ------------------------------------------------------------
if exist "frontend\dist\index.html" (
  echo [4/6] 화면 파일이 이미 준비되어 있어 건너뜁니다: frontend\dist
  goto :after_frontend
)

echo [4/6] 화면 파일 빌드 준비 중...
call :find_npm
if defined NPM_CMD goto :build_frontend

echo        Node.js 가 없어 자동 설치를 시작합니다...
where winget >nul 2>nul
if errorlevel 1 goto :node_download
echo        winget 으로 Node.js LTS 설치 중...
winget install -e --id OpenJS.NodeJS.LTS --silent --accept-package-agreements --accept-source-agreements
call :find_npm
if defined NPM_CMD goto :build_frontend

:node_download
echo        Node.js 공식 설치 파일을 내려받습니다: %NODE_MSI_URL%
set "NODE_MSI=%TEMP%\node-lts-x64.msi"
curl.exe -L --fail -o "%NODE_MSI%" "%NODE_MSI_URL%"
if errorlevel 1 goto :node_fail
echo        Node.js 설치 중... 관리자 권한 승인 창이 뜨면 [예]를 눌러 주세요.
msiexec.exe /i "%NODE_MSI%" /qn /norestart
del /q "%NODE_MSI%" >nul 2>nul
call :find_npm
if not defined NPM_CMD goto :node_fail

:build_frontend
echo        화면 빌드 중...
pushd frontend
call "%NPM_CMD%" install --no-audit --no-fund && call "%NPM_CMD%" run build
set "BUILD_ERR=%errorlevel%"
popd
if not "%BUILD_ERR%"=="0" goto :node_fail
goto :after_frontend

:node_fail
echo [경고] 화면을 빌드하지 못했습니다. 배포 패키지[frontend\dist 포함]를 사용하거나 https://nodejs.org 에서 Node.js 설치 후 다시 실행하세요.

:after_frontend
REM ------------------------------------------------------------
REM [5/6] Ollama 설치 (선택 기능 - 실패해도 설치는 계속 진행)
REM ------------------------------------------------------------
echo [5/6] Ollama 확인 중...
call :find_ollama
if not defined OLLAMA_EXE goto :install_ollama
echo        Ollama 가 이미 설치되어 있어 건너뜁니다.
goto :ollama_ready

:install_ollama
echo        Ollama 가 없어 자동 설치합니다...
where winget >nul 2>nul
if errorlevel 1 goto :ollama_download
echo        winget 으로 설치 중...
winget install -e --id Ollama.Ollama --silent --accept-package-agreements --accept-source-agreements
call :find_ollama
if defined OLLAMA_EXE goto :ollama_ready

:ollama_download
echo        설치 파일을 직접 내려받습니다: https://ollama.com/download/OllamaSetup.exe
set "OLLAMA_SETUP=%TEMP%\OllamaSetup.exe"
curl.exe -L --fail -o "%OLLAMA_SETUP%" https://ollama.com/download/OllamaSetup.exe
if errorlevel 1 goto :ollama_fail
start /wait "" "%OLLAMA_SETUP%" /SILENT
del /q "%OLLAMA_SETUP%" >nul 2>nul
call :find_ollama
if not defined OLLAMA_EXE goto :ollama_fail
echo        Ollama 설치 완료.

:ollama_ready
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
REM ------------------------------------------------------------
REM [6/6] AI 모델 확인 및 다운로드
REM ------------------------------------------------------------
echo [6/6] AI 모델 확인 중...
call :pull_model "%LLM_MODEL%"
call :pull_model "%EMBED_MODEL%"

:after_ollama
echo.
if defined AI_FAIL (
  echo AI 기능을 완전히 준비하지 못했습니다. 나중에 Ollama 설치 후 아래 두 명령을 실행하면 AI 매칭이 켜집니다.
  echo    ollama pull %LLM_MODEL%
  echo    ollama pull %EMBED_MODEL%
  echo AI가 없어도 규칙 기반 매칭 보드와 모든 기능은 정상 동작합니다.
) else (
  echo AI 기능 준비 완료: %LLM_MODEL% / %EMBED_MODEL%
)
echo.
echo ============================================================
echo  설치 완료! 이제 start.bat 을 실행하세요.
echo ============================================================
pause
exit /b 0

:python_fail
echo [오류] Python 3.12 자동 설치에 실패했습니다.
echo        인터넷 연결을 확인하거나 https://www.python.org/downloads/ 에서 Python 3.12 이상을 설치해 주세요.
pause
exit /b 1

REM ============================================================
REM 서브루틴
REM ============================================================

:find_python
REM Microsoft Store 스텁(WindowsApps\python.exe)이나 구버전을 걸러내고 실제 Python 3.12+ 실행 파일을 찾습니다.
set "PYTHON_EXE="
where py >nul 2>nul
if not errorlevel 1 (
  for /f "delims=" %%I in ('py -3.14 -c "import sys; print(sys.executable)" 2^>nul') do if not defined PYTHON_EXE call :check_py "%%I"
for /f "delims=" %%I in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do if not defined PYTHON_EXE call :check_py "%%I"
  for /f "delims=" %%I in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do if not defined PYTHON_EXE call :check_py "%%I"
)
for /f "delims=" %%I in ('where python 2^>nul') do if not defined PYTHON_EXE call :check_py "%%I"
for %%P in (
  "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  "%ProgramFiles%\Python314\python.exe"
  "%ProgramFiles%\Python313\python.exe"
  "%ProgramFiles%\Python312\python.exe"
) do if not defined PYTHON_EXE if exist "%%~P" call :check_py "%%~P"
exit /b 0

:check_py
"%~1" -c "import sys; raise SystemExit(0 if sys.hexversion >= 0x030c0000 else 1)" >nul 2>nul
if not errorlevel 1 set "PYTHON_EXE=%~1"
exit /b 0

:find_npm
set "NPM_CMD="
for /f "delims=" %%I in ('where npm.cmd 2^>nul') do if not defined NPM_CMD set "NPM_CMD=%%I"
if not defined NPM_CMD if exist "%ProgramFiles%\nodejs\npm.cmd" set "NPM_CMD=%ProgramFiles%\nodejs\npm.cmd"
if not defined NPM_CMD if exist "%LOCALAPPDATA%\Programs\nodejs\npm.cmd" set "NPM_CMD=%LOCALAPPDATA%\Programs\nodejs\npm.cmd"
if defined NPM_CMD (
  for %%D in ("%NPM_CMD%") do set "PATH=%%~dpD;%PATH%"
)
exit /b 0

:find_ollama
set "OLLAMA_EXE="
for /f "delims=" %%I in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%I"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
exit /b 0

:ollama_alive
"%OLLAMA_EXE%" list >nul 2>nul
exit /b %errorlevel%

:pull_model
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