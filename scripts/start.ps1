<#
.SYNOPSIS
  행복나눔 AI 매칭 서비스 실행 (start.bat / start_lan.bat 이 실행)
.PARAMETER Lan
  같은 네트워크의 다른 PC 에서도 접속할 수 있게 실행합니다.
.PARAMETER Port
  사용할 포트 (기본 8000).
.PARAMETER NoBrowser
  브라우저를 자동으로 열지 않습니다.
.PARAMETER SkipCheck
  setup 직후처럼 이미 점검을 마친 경우 실행 환경 점검을 생략합니다.
#>
[CmdletBinding()]
param(
    [switch]$Lan,
    [int]$Port = 8000,
    [switch]$SkipCheck,
    [switch]$NoBrowser
)

. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location $Root

# 1. 실행 환경 점검 (빠졌거나 requirements.txt 가 바뀌었으면 setup 을 자동 실행)
if (-not $SkipCheck) {
    if (-not (Test-BackendReady) -or -not (Test-Path $DistIndex)) {
        Write-Host '실행 환경을 준비(또는 복구)합니다. 처음 한 번만 몇 분 걸립니다...' -ForegroundColor Yellow
        & (Join-Path $PSScriptRoot 'setup.ps1') -FromStart
        if (-not (Test-BackendReady) -or -not (Test-Path $DistIndex)) {
            Write-Host ''
            Write-Fail '실행 환경이 준비되지 않았습니다. 위 안내를 확인한 뒤 setup.bat 을 실행하세요.'
            exit 1
        }
    }
}

# 2. LAN 모드 안내
if ($Lan) {
    Write-Banner '[경고] LAN 공유 모드'
    Write-Host ' - 암호를 아는 사람은 같은 네트워크의 어느 PC 에서나 접속합니다. 통신은 암호화되지 않습니다(HTTP).' -ForegroundColor Yellow
    Write-Host ' - 사내의 신뢰할 수 있는 망에서만 사용하세요. 공용 Wi-Fi 에서는 사용하지 마세요.' -ForegroundColor Yellow
    Write-Host ' - Windows 방화벽 허용 창이 뜨면 "개인 네트워크"만 허용하세요.' -ForegroundColor Yellow
    Write-Host ''
    Write-Host ' 다른 PC 에서는 아래 주소 중 하나로 접속합니다:'
    $ips = @()
    try {
        $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
            Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } |
            ForEach-Object { $_.IPAddress })
    } catch { }
    if ($ips.Count -gt 0) { $ips | ForEach-Object { Write-Host "   http://${_}:$Port" -ForegroundColor Green } }
    else { ipconfig | Select-String 'IPv4' | ForEach-Object { Write-Host "   $_" } }
    Write-Host ''
    $ans = Read-Host ' LAN 공유 모드로 시작할까요? (Y/N)'
    if ($ans -notmatch '^\s*[yYㅛ]') { exit 0 }
}

# 3. Ollama 가 설치되어 있으면 백그라운드로 켜기 (없어도 정상 동작)
if ($env:HAPPY_AI -ne '0') {
    $ollama = Find-Ollama
    if ($ollama -and -not (Test-OllamaAlive)) { Start-OllamaServer $ollama 0 | Out-Null }
}

# 4. 서버 실행
Write-Banner "행복나눔 AI 매칭 서비스   http://127.0.0.1:$Port"
Write-Host ' 서버가 준비되면 브라우저가 자동으로 열립니다. (보통 3~10초)'
Write-Host ' 끝내려면 이 창을 닫거나 Ctrl+C 를 누르세요.'
if (-not $Lan) { Write-Host ' 이 PC 에서만 접속됩니다. (다른 PC 와 함께 쓰려면 start_lan.bat)' }
Write-Host ''

$serveArgs = @('-m', 'app.cli', 'serve', '--port', "$Port")
if (-not $NoBrowser) { $serveArgs += '--open' }
if ($Lan) { $serveArgs += '--lan' }
Push-Location $BackendDir
try {
    $code = Invoke-Live $VenvPy $serveArgs
} finally { Pop-Location }
exit $code
