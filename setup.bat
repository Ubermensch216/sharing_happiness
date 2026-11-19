@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo  행복나눔 AI 매칭 서비스 - 최초 설치
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
  echo [오류] Python 3.12 이상이 필요합니다. https://www.python.org 에서 설치한 뒤 다시 실행하세요.
  pause & exit /b 1
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/3] 가상환경 만드는 중...
  python -m venv backend\.venv || (echo [오류] 가상환경 생성 실패 & pause & exit /b 1)
)
echo [2/3] 패키지 설치 중...
backend\.venv\Scripts\python.exe -m pip install -q -r backend\requirements.txt || (echo [오류] 패키지 설치 실패 & pause & exit /b 1)

if exist "frontend\dist\index.html" (
  echo [3/3] 화면 파일이 이미 있습니다. frontend\dist
) else (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo [경고] Node.js 가 없어 화면을 빌드할 수 없습니다. frontend\dist 폴더를 복사해 넣거나 Node.js 를 설치하세요.
  ) else (
    echo [3/3] 화면 빌드 중...
    pushd frontend
    call npm install --no-audit --no-fund && call npm run build
    popd
  )
)

echo.
echo AI 기능(선택): Ollama 를 설치하고 아래 두 모델을 받으면 AI 매칭이 켜집니다.
echo    ollama pull gemma4:e2b
echo    ollama pull bge-m3
echo (없어도 규칙 기반 매칭 보드는 정상 동작합니다)
echo.
echo 설치 완료. start.bat 을 실행하세요.
pause
