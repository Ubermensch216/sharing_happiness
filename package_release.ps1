<#
.SYNOPSIS
  행복나눔 AI 매칭 서비스 경량 배포 패키지 생성 스크립트.
.DESCRIPTION
  프런트엔드 프로덕션 빌드와 백엔드 전체 테스트를 검증한 뒤,
  최종 사용자 PC에서 Node.js 없이 setup.bat -> start.bat 만으로 실행할 수 있는
  최소 구성 배포 폴더(release\sharing_happiness)와 ZIP(release\sharing_happiness_deploy.zip)을 생성합니다.
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [string]$Version = "1.0.0"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$ReleaseRoot = Join-Path $Root "release"
$StageDir    = Join-Path $ReleaseRoot "sharing_happiness"
$ZipPath     = Join-Path $ReleaseRoot "sharing_happiness_deploy.zip"
$HashPath    = Join-Path $ReleaseRoot "SHA256SUMS.txt"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " 행복나눔 AI 매칭 서비스 v$Version 배포 패키징" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. 프런트엔드 테스트 & 프로덕션 빌드
Write-Host "`n[1/4] 프런트엔드 빌드 중..." -ForegroundColor Yellow
Push-Location (Join-Path $Root "frontend")
try {
    if (-not $SkipTests) {
        npm test
        if ($LASTEXITCODE -ne 0) { throw "프런트엔드 테스트 실패" }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "프런트엔드 빌드 실패" }
} finally {
    Pop-Location
}

# 2. 백엔드 전체 테스트
if (-not $SkipTests) {
    Write-Host "`n[2/4] 백엔드 테스트 실행 중..." -ForegroundColor Yellow
    Push-Location (Join-Path $Root "backend")
    try {
        $Py = Join-Path (Get-Location) ".venv\Scripts\python.exe"
        if (-not (Test-Path $Py)) { $Py = "python" }
        & $Py -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw "백엔드 테스트 실패" }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "`n[2/4] 백엔드 테스트 건너뜀 (-SkipTests)" -ForegroundColor DarkGray
}

# 3. 최소 런타임 파일 스테이징
Write-Host "`n[3/4] 배포 파일 스테이징 중..." -ForegroundColor Yellow
if (Test-Path $StageDir) { Remove-Item -Recurse -Force $StageDir }
if (Test-Path $ZipPath)  { Remove-Item -Force $ZipPath }
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

# 루트 실행 스크립트 & 매뉴얼
foreach ($f in @("README.md", "setup.bat", "start.bat", "start_lan.bat", "load_demo_data.bat")) {
    Copy-Item (Join-Path $Root $f) (Join-Path $StageDir $f) -Force
}

# 백엔드 런타임 (app/ + requirements.txt 만, __pycache__/*.pyc 제외)
$StageBackend = Join-Path $StageDir "backend"
New-Item -ItemType Directory -Force -Path $StageBackend | Out-Null
Copy-Item (Join-Path $Root "backend\requirements.txt") (Join-Path $StageBackend "requirements.txt") -Force

$AppSrc = Join-Path $Root "backend\app"
$AppDst = Join-Path $StageBackend "app"
Get-ChildItem -Path $AppSrc -Recurse -File | Where-Object {
    $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -notin @('.pyc', '.pyo')
} | ForEach-Object {
    $rel = $_.FullName.Substring($AppSrc.Length + 1)
    $target = Join-Path $AppDst $rel
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
    Copy-Item $_.FullName $target -Force
}

# 프런트엔드 사전 빌드 결과(dist/ 만)
$DistSrc = Join-Path $Root "frontend\dist"
$DistDst = Join-Path $StageDir "frontend\dist"
New-Item -ItemType Directory -Force -Path $DistDst | Out-Null
Copy-Item (Join-Path $DistSrc "*") $DistDst -Recurse -Force

# 체험용 샘플 엑셀
$DataDst = Join-Path $StageDir "data"
New-Item -ItemType Directory -Force -Path $DataDst | Out-Null
Copy-Item (Join-Path $Root "data\*.xlsx") $DataDst -Force

# 매뉴얼 문서 & 스크린샷
$DocsDst = Join-Path $StageDir "docs"
New-Item -ItemType Directory -Force -Path (Join-Path $DocsDst "screenshots") | Out-Null
Copy-Item (Join-Path $Root "docs\USER_GUIDE.md") (Join-Path $DocsDst "USER_GUIDE.md") -Force
if (Test-Path (Join-Path $Root "docs\screenshots")) {
    Copy-Item (Join-Path $Root "docs\screenshots\*.png") (Join-Path $DocsDst "screenshots") -Force
}

# 4. 스테이징 스모크 검증 & ZIP 압축
Write-Host "`n[4/4] 패키지 스모크 검증 및 ZIP 압축 중..." -ForegroundColor Yellow
$Py = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$TmpDb = Join-Path ([System.IO.Path]::GetTempPath()) "happiness_pkg_smoke.db"
if (Test-Path $TmpDb) { Remove-Item $TmpDb -Force }
$env:HAPPY_DB = $TmpDb
$env:HAPPY_FRONTEND_DIST = $DistDst
$env:HAPPY_AI = "0"
try {
    & $Py -B -c "import sys; sys.path.insert(0, r'$StageBackend'); from fastapi.testclient import TestClient; from app.main import create_app; c = TestClient(create_app(start_ai=False)); r1 = c.get('/api/health'); r2 = c.get('/'); assert r1.status_code == 200 and r1.json().get('ok'); assert r2.status_code == 200 and 'root' in r2.text; print('Smoke check OK: /api/health=200, /=200')"
    if ($LASTEXITCODE -ne 0) { throw "패키지 스모크 검증 실패" }
} finally {
    Remove-Item Env:HAPPY_DB, Env:HAPPY_FRONTEND_DIST, Env:HAPPY_AI -ErrorAction SilentlyContinue
    if (Test-Path $TmpDb) { Remove-Item $TmpDb -Force -ErrorAction SilentlyContinue }
    if (Test-Path "$TmpDb-wal") { Remove-Item "$TmpDb-wal" -Force -ErrorAction SilentlyContinue }
    if (Test-Path "$TmpDb-shm") { Remove-Item "$TmpDb-shm" -Force -ErrorAction SilentlyContinue }
}

Compress-Archive -Path $StageDir -DestinationPath $ZipPath -CompressionLevel Optimal -Force
$Hash = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash
"$Hash  sharing_happiness_deploy.zip" | Set-Content -Path $HashPath -Encoding ASCII

$StageFiles = Get-ChildItem -Recurse -File $StageDir
$StageMB    = [math]::Round(($StageFiles | Measure-Object Length -Sum).Sum / 1MB, 2)
$ZipMB      = [math]::Round((Get-Item $ZipPath).Length / 1MB, 2)

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " 배포 패키징 완료!" -ForegroundColor Green
Write-Host "  - 스테이징 폴더 : $StageDir ($($StageFiles.Count) files, $StageMB MB)"
Write-Host "  - 배포 압축파일 : $ZipPath ($ZipMB MB)"
Write-Host "  - SHA-256       : $Hash"
Write-Host "============================================================" -ForegroundColor Green
