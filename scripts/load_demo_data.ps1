<#
.SYNOPSIS
  테스트 데이터(명부 114가구 258명 / 요청 120 / 자원 40 / 배부 80)를 현재 DB 에 가져옵니다. (load_demo_data.bat 이 실행)
#>
[CmdletBinding()]
param()

. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location $Root

if (-not (Test-BackendReady)) {
    Write-Host '실행 환경을 먼저 준비합니다...' -ForegroundColor Yellow
    & (Join-Path $PSScriptRoot 'setup.ps1') -FromStart -NoAI
    if (-not (Test-BackendReady)) { Write-Fail '실행 환경이 준비되지 않았습니다. setup.bat 을 실행하세요.'; exit 1 }
}

$files = @('roster_test_data.xlsx', 'beneficiaries_test_data.xlsx', 'resources_test_data.xlsx', 'allocations_test_data.xlsx') |
    ForEach-Object { Join-Path $Root "data\$_" }
# 정상 xlsx 는 ZIP(PK) 로 시작한다. 없거나 문서보안(DRM)이 걸린 파일은 건너뛰고 알려 준다.
$usable = @()
foreach ($f in $files) {
    $name = Split-Path -Leaf $f
    if (-not (Test-Path $f)) { Write-Warn "$name 파일이 없어 건너뜁니다."; continue }
    $head = New-Object byte[] 16
    $fs = [IO.File]::OpenRead($f); try { [void]$fs.Read($head, 0, 16) } finally { $fs.Close() }
    if ($head[0] -ne 0x50 -or $head[1] -ne 0x4B) { Write-Warn "$name 파일은 열 수 없어(DRM 암호화 등) 건너뜁니다."; continue }
    $usable += $f
}
if ($usable.Count -eq 0) { Write-Fail '가져올 수 있는 테스트 데이터 파일이 없습니다.'; exit 1 }
$files = $usable

Write-Host '테스트 데이터(명부 114가구 258명 / 요청 120 / 자원 40 / 배부 80)를 현재 DB 에 가져옵니다.'
Write-Host '이미 데이터가 있어도 같은 행은 중복되지 않습니다. 가져오기 전에 자동으로 백업합니다.'
Write-Host ''

Push-Location $BackendDir
try {
    $code = Invoke-Live $VenvPy (@('-m', 'app.cli', 'import') + $files)
} finally { Pop-Location }
if ($code -eq 0) { Write-Host ''; Write-Host '가져오기 완료. start.bat 으로 서비스를 실행해 확인하세요.' -ForegroundColor Green }
exit $code
