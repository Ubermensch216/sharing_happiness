<#
.SYNOPSIS
  행복나눔 AI 매칭 서비스 - 최초 설치 / 복구 (setup.bat 이 실행)
.DESCRIPTION
  새 Windows PC 에서 필요한 것만 찾아 자동으로 준비합니다. 여러 번 실행해도 안전합니다.
    1. Python 3.12~3.14 확인 (없으면 사용자 계정에 Python 3.12 설치, 관리자 권한 불필요)
    2. 가상환경 backend\.venv 준비 (다른 PC에서 복사돼 깨진 가상환경은 다시 만듦)
    3. 백엔드 패키지 설치 및 검증
    4. 화면 파일 frontend\dist 확인 (없으면 Node.js 압축판을 tools\node 에 받아 빌드)
    5. Ollama 확인 및 설치 (선택, 실패해도 서비스는 동작)
    6. AI 모델 내려받기 (선택)
.PARAMETER NoAI
  5~6단계(AI)를 건너뜁니다.  예) setup.bat -NoAI
.PARAMETER Rebuild
  가상환경과 화면 파일을 처음부터 다시 만듭니다.  예) setup.bat -Rebuild
.PARAMETER FromStart
  start.bat 에서 자동 호출될 때 사용 (마지막 "바로 실행" 질문 생략).
#>
[CmdletBinding()]
param(
    [switch]$NoAI,
    [switch]$Rebuild,
    [switch]$FromStart
)

. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location $Root

if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Force -Path $LogDir | Out-Null }
$LogFile = Join-Path $LogDir ("setup_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
try { Start-Transcript -Path $LogFile -Force | Out-Null } catch { }

$result = [ordered]@{ 'Python' = '-'; '가상환경' = '-'; '백엔드 패키지' = '-'; '화면 파일' = '-'; 'Ollama' = '-'; 'AI 모델' = '-' }
$coreOk = $true

function Stop-Setup([string]$Message) {
    Write-Host ''
    Write-Fail $Message
    Write-Host ''
    Write-Host "  설치 기록: $LogFile" -ForegroundColor DarkGray
    try { Stop-Transcript | Out-Null } catch { }
    exit 1
}

Write-Banner '행복나눔 AI 매칭 서비스 - 설치 / 점검'
Write-Info "설치 위치: $Root"
Write-Info '필요한 것만 찾아 자동으로 준비합니다. 창을 닫지 말고 기다려 주세요.'

# 사전 점검 ----------------------------------------------------------
if ($Root.Length -gt 180) {
    Write-Warn '설치 폴더 경로가 매우 깁니다. 오류가 나면 C:\sharing_happiness 처럼 짧은 경로로 옮겨 다시 실행하세요.'
}
try {
    $drive = Get-PSDrive -Name ($Root.Substring(0, 1)) -ErrorAction Stop
    if ($drive.Free -lt 1.5GB) {
        Write-Warn ("설치 드라이브 여유 공간이 {0:N1}GB 뿐입니다. 최소 1.5GB 이상 확보를 권장합니다." -f ($drive.Free / 1GB))
    }
} catch { }
$probe = Join-Path $Root '.write_test'
try { Set-Content -Path $probe -Value 'ok' -ErrorAction Stop; Remove-Item $probe -Force }
catch { Stop-Setup "설치 폴더에 쓸 수 없습니다: $Root`n       압축을 푼 폴더가 읽기 전용이 아닌지(예: ZIP 안에서 바로 실행) 확인하세요." }
if (-not (Test-Path $Requirements)) {
    Stop-Setup "backend\requirements.txt 가 없습니다. 배포 파일의 압축을 '모두' 풀었는지 확인하세요."
}

# [1/6] Python --------------------------------------------------------
Write-Step '[1/6] Python 확인'
$python = Find-Python
if ($python) {
    Write-Ok "Python $($python.Version): $($python.Exe)"
} else {
    Write-Info 'Python 3.12 이상이 없어 자동으로 설치합니다.'
    $python = Install-Python
    if (-not $python) {
        Stop-Setup ("Python 자동 설치에 실패했습니다.`n" +
            "       인터넷 연결을 확인하거나 https://www.python.org/downloads/ 에서 Python 3.12 를 설치한 뒤`n" +
            "       (설치 첫 화면에서 'Add python.exe to PATH' 체크) setup.bat 을 다시 실행하세요.")
    }
    Write-Ok "Python $($python.Version) 설치 완료: $($python.Exe)"
}
$result['Python'] = "OK ($($python.Version))"

# [2/6] 가상환경 --------------------------------------------------------
Write-Step '[2/6] 가상환경(backend\.venv) 준비'
$venvOk = $false
if ((Test-Path $VenvPy) -and -not $Rebuild) {
    $venvOk = [bool](Test-PythonExe $VenvPy)
    if (-not $venvOk) { Write-Info '기존 가상환경이 이 PC와 맞지 않아(다른 PC에서 복사됨 등) 다시 만듭니다.' }
}
if (-not $venvOk) {
    if (Test-Path $VenvDir) {
        if (Test-PortServedByUs) { Stop-Setup '서비스가 실행 중입니다. 실행 중인 검은 창(start.bat)을 닫고 setup.bat 을 다시 실행하세요.' }
        try { Remove-Item -Recurse -Force $VenvDir -ErrorAction Stop }
        catch { Stop-Setup "기존 가상환경을 지우지 못했습니다. 실행 중인 서비스 창을 모두 닫고 다시 실행하세요.`n       ($($_.Exception.Message))" }
    }
    Write-Info '가상환경을 만드는 중...'
    $code = Invoke-Live $python.Exe @('-m', 'venv', $VenvDir)
    if ($code -ne 0 -or -not (Test-Path $VenvPy)) {
        # 드물게 ensurepip 단계에서 실패하는 환경 대비: pip 없이 만든 뒤 따로 설치
        if (Test-Path $VenvDir) { Remove-Item -Recurse -Force $VenvDir -ErrorAction SilentlyContinue }
        $code = Invoke-Live $python.Exe @('-m', 'venv', '--without-pip', $VenvDir)
        if ($code -ne 0 -or -not (Test-Path $VenvPy)) { Stop-Setup '가상환경 생성에 실패했습니다.' }
    }
    Write-Ok '가상환경 생성 완료'
} else {
    Write-Ok '기존 가상환경을 그대로 사용합니다.'
}
if ((Invoke-Capture $VenvPy @('-m', 'pip', '--version')).Code -ne 0) {
    Write-Info 'pip 를 준비하는 중...'
    Invoke-Live $VenvPy @('-m', 'ensurepip', '--upgrade') | Out-Null
    if ((Invoke-Capture $VenvPy @('-m', 'pip', '--version')).Code -ne 0) { Stop-Setup 'pip 준비에 실패했습니다. setup.bat -Rebuild 로 다시 시도하세요.' }
}
$result['가상환경'] = 'OK'

# [3/6] 백엔드 패키지 ----------------------------------------------------
Write-Step '[3/6] 백엔드 패키지 설치'
if (-not $Rebuild -and (Test-BackendReady)) {
    Write-Ok '필요한 패키지가 이미 모두 설치되어 있습니다.'
} else {
    $pipLog = Join-Path $LogDir 'pip.log'
    $pipArgs = @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '--prefer-binary',
                 '--timeout', '60', '--retries', '5', '--log', $pipLog, '-r', $Requirements)
    $ok = $false
    for ($i = 1; $i -le 2 -and -not $ok; $i++) {
        if ($i -gt 1) { Write-Warn '패키지 설치를 한 번 더 시도합니다...'; Start-Sleep -Seconds 3 }
        Write-Info '패키지를 내려받아 설치하는 중... (보통 1분 이내)'
        $ok = ((Invoke-Live $VenvPy $pipArgs) -eq 0)
    }
    if (-not $ok) {
        Stop-Setup ("백엔드 패키지 설치에 실패했습니다. 인터넷 연결(회사 방화벽·프록시)을 확인하세요.`n" +
                    "       자세한 내용: $pipLog")
    }
    $check = Invoke-Capture $VenvPy @('-c', "import $RequiredImports")
    if ($check.Code -ne 0) { Stop-Setup '패키지는 설치됐지만 불러오기 검증에 실패했습니다. setup.bat -Rebuild 로 다시 시도하세요.' }
    $marker = [ordered]@{
        requirements_sha256 = (Get-RequirementsHash)
        python              = $python.Version
        created             = (Get-Date).ToString('s')
    }
    $marker | ConvertTo-Json | Set-Content -Path $MarkerFile -Encoding UTF8
    Write-Ok '백엔드 패키지 설치 및 검증 완료'
}
$result['백엔드 패키지'] = 'OK'

# [4/6] 화면 파일 --------------------------------------------------------
Write-Step '[4/6] 화면 파일(frontend\dist) 확인'
if ((Test-Path $DistIndex) -and -not $Rebuild) {
    Write-Ok '화면 파일이 이미 준비되어 있습니다.'
    $result['화면 파일'] = 'OK'
} elseif (-not (Test-Path (Join-Path $FrontendDir 'package.json'))) {
    $result['화면 파일'] = '실패'
    $coreOk = $false
    Write-Fail '화면 파일(frontend\dist)도, 빌드할 소스(frontend\package.json)도 없습니다. 배포 ZIP 의 압축을 다시 모두 푸세요.'
} else {
    $node = Find-Node
    if ($node) {
        Write-Info "Node.js $($node.Version) 사용: $($node.Exe)"
    } else {
        Write-Info "화면을 만들 Node.js($NodeMinMajor 이상)가 없어 프로젝트 안(tools\node)에 준비합니다."
        $node = Install-NodePortable
    }
    if (-not $node) {
        $result['화면 파일'] = '실패'
        $coreOk = $false
        Write-Fail 'Node.js 를 준비하지 못했습니다. 인터넷 연결을 확인하거나, 화면 파일이 포함된 배포 ZIP 을 사용하세요.'
    } else {
        Add-ToPath $node.Dir
        $env:npm_config_fund = 'false'
        $env:npm_config_audit = 'false'
        $env:npm_config_update_notifier = 'false'
        Push-Location $FrontendDir
        try {
            Write-Info '화면 빌드 도구를 설치하는 중... (처음엔 1~3분)'
            $code = 1
            if (Test-Path 'package-lock.json') { $code = Invoke-Live $node.Npm @('ci') }
            if ($code -ne 0) {
                Write-Warn '정확한 버전 설치(npm ci)에 실패해 일반 설치로 다시 시도합니다...'
                if (Test-Path 'node_modules') { Remove-Item -Recurse -Force 'node_modules' -ErrorAction SilentlyContinue }
                $code = Invoke-Live $node.Npm @('install')
            }
            if ($code -eq 0) {
                Write-Info '화면을 빌드하는 중...'
                $code = Invoke-Live $node.Npm @('run', 'build')
            }
        } finally { Pop-Location }
        if ($code -eq 0 -and (Test-Path $DistIndex)) {
            Write-Ok '화면 빌드 완료'
            $result['화면 파일'] = 'OK'
        } else {
            $result['화면 파일'] = '실패'
            $coreOk = $false
            Write-Fail '화면 빌드에 실패했습니다. 위 오류 메시지를 확인하세요.'
        }
    }
}

# [5/6] Ollama / [6/6] AI 모델 ------------------------------------------
$skipAI = $NoAI -or ($env:HAPPY_AI -eq '0')
if ($skipAI) {
    Write-Step '[5/6] Ollama - 건너뜀 (-NoAI 또는 HAPPY_AI=0)'
    Write-Step '[6/6] AI 모델 - 건너뜀'
    $result['Ollama'] = '건너뜀'
    $result['AI 모델'] = '건너뜀'
} else {
    Write-Step '[5/6] Ollama(로컬 AI 실행기) 확인 - 선택 사항'
    $ollama = Find-Ollama
    if ($ollama) {
        Write-Ok "Ollama 설치됨: $ollama"
    } else {
        Write-Info 'Ollama 가 없어 설치합니다. (약 1GB, 관리자 권한 불필요)'
        $setupExe = Join-Path (Get-TempDir) 'OllamaSetup.exe'
        if (Get-Download $OllamaUrl $setupExe) {
            Write-Info 'Ollama 설치 중...'
            try {
                Start-Process -FilePath $setupExe -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait | Out-Null
            } catch { Write-Warn "Ollama 설치 프로그램 실행 실패: $($_.Exception.Message)" }
            Remove-Item -Force $setupExe -ErrorAction SilentlyContinue
            Update-SessionPath
            $ollama = Find-Ollama
        }
        if (-not $ollama) {
            $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
            if ($winget) {
                Write-Info 'winget 으로 Ollama 설치를 시도합니다...'
                Invoke-Live $winget.Source @('install', '-e', '--id', 'Ollama.Ollama', '--source', 'winget', '--silent',
                    '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity') | Out-Null
                Update-SessionPath
                $ollama = Find-Ollama
            }
        }
        if ($ollama) { Write-Ok "Ollama 설치 완료: $ollama" }
    }

    if (-not $ollama) {
        Write-Warn 'Ollama 설치에 실패했습니다. AI 없이도 규칙 기반 매칭은 모두 동작합니다.'
        $result['Ollama'] = '실패(선택)'
        $result['AI 모델'] = '건너뜀'
    } elseif (-not (Start-OllamaServer $ollama 45)) {
        Write-Warn 'Ollama 서버가 응답하지 않아 모델 설치를 건너뜁니다. 나중에 setup.bat 을 다시 실행하세요.'
        $result['Ollama'] = '설치됨(응답 없음)'
        $result['AI 모델'] = '건너뜀'
    } else {
        $result['Ollama'] = 'OK'
        Write-Step '[6/6] AI 모델 확인 - 선택 사항'
        if ($OllamaApi -notmatch '127\.0\.0\.1|localhost') { $env:OLLAMA_HOST = $OllamaApi }
        try {
            $mem = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
            if ($mem -lt 8GB) { Write-Warn ("이 PC의 메모리가 {0:N0}GB 입니다. AI 기능이 느릴 수 있습니다(16GB 권장)." -f ($mem / 1GB)) }
        } catch { }
        $have = @(Get-OllamaModels | ForEach-Object { Format-ModelName $_ })
        $missing = @(@($LlmModel, $EmbedModel) | Where-Object { $have -notcontains (Format-ModelName $_) })
        $modelFail = $false
        if ($missing.Count -gt 0) {
            $modelsDir = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE '.ollama' }
            try {
                $free = (Get-PSDrive -Name $modelsDir.Substring(0, 1)).Free
                if ($free -lt 8GB) { Write-Warn ("모델 저장 드라이브 여유 공간이 {0:N1}GB 입니다. 약 6GB 가 필요합니다." -f ($free / 1GB)) }
            } catch { }
        }
        foreach ($m in @($LlmModel, $EmbedModel)) {
            if ($have -contains (Format-ModelName $m)) { Write-Ok "$m 이미 설치됨"; continue }
            Write-Info "$m 내려받는 중... 용량이 커서 몇 분~수십 분 걸릴 수 있습니다. (중간에 끊겨도 다시 실행하면 이어받습니다)"
            $ok = $false
            for ($i = 1; $i -le 2 -and -not $ok; $i++) {
                $ok = ((Invoke-Live $ollama @('pull', $m)) -eq 0)
                if (-not $ok -and $i -eq 1) { Write-Warn "$m 다시 시도합니다..."; Start-Sleep -Seconds 3 }
            }
            if ($ok) { Write-Ok "$m 설치 완료" } else { Write-Warn "$m 내려받기 실패 (나중에: ollama pull $m)"; $modelFail = $true }
        }
        $result['AI 모델'] = if ($modelFail) { '일부 실패(선택)' } else { 'OK' }
    }
}

# 결과 요약 -----------------------------------------------------------
Write-Banner '설치 결과'
foreach ($k in $result.Keys) {
    $v = $result[$k]
    $color = if ($v -like 'OK*') { 'Green' } elseif ($v -like '실패' ) { 'Red' } elseif ($v -like '*실패*' -or $v -like '*응답*') { 'Yellow' } else { 'Gray' }
    Write-Host ("   - {0} : {1}" -f $k, $v) -ForegroundColor $color
}
Write-Host ''
Write-Host "  설치 기록: $LogFile" -ForegroundColor DarkGray

if (-not $coreOk) {
    Write-Host ''
    Write-Fail '필수 항목 설치에 실패했습니다. 위 안내를 확인한 뒤 setup.bat 을 다시 실행하세요.'
    try { Stop-Transcript | Out-Null } catch { }
    exit 1
}

if ($result['AI 모델'] -ne 'OK') {
    Write-Host ''
    Write-Host '  AI 기능은 준비되지 않았지만, 규칙 기반 매칭·엑셀 입출력 등 핵심 기능은 모두 쓸 수 있습니다.' -ForegroundColor Yellow
    Write-Host '  AI 를 나중에 준비하려면 setup.bat 을 다시 실행하세요.' -ForegroundColor Yellow
}
Write-Host ''
Write-Host '  설치가 끝났습니다! 앞으로는 start.bat 을 실행하세요.' -ForegroundColor Green
try { Stop-Transcript | Out-Null } catch { }

if (-not $FromStart) {
    Write-Host ''
    $ans = Read-Host '  지금 바로 서비스를 시작할까요? (Y/N)'
    if ($ans -match '^\s*[yYㅛ]') {
        & (Join-Path $PSScriptRoot 'start.ps1') -SkipCheck
        exit $LASTEXITCODE
    }
}
exit 0
