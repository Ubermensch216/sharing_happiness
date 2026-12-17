# 행복나눔 AI 매칭 서비스 - setup / start 공용 함수
# 이 파일은 반드시 "UTF-8 (BOM 포함)" 으로 저장해야 합니다. (Windows PowerShell 5.1 이 한글을 올바로 읽도록)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest 진행 표시가 다운로드를 크게 느리게 만드는 문제 방지

# 오래된 Windows 10 의 PowerShell 5.1 은 기본이 TLS 1.0 이라 python.org / nodejs.org 접속이 실패한다.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }

# ------------------------------------------------------------------
# 경로 · 버전 설정
# ------------------------------------------------------------------
$script:Root        = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:BackendDir  = Join-Path $Root 'backend'
$script:FrontendDir = Join-Path $Root 'frontend'
$script:VenvDir     = Join-Path $BackendDir '.venv'
$script:VenvPy      = Join-Path $VenvDir 'Scripts\python.exe'
$script:Requirements = Join-Path $BackendDir 'requirements.txt'
$script:MarkerFile  = Join-Path $VenvDir 'happy_setup.json'
$script:DistIndex   = Join-Path $FrontendDir 'dist\index.html'
$script:ToolsDir    = Join-Path $Root 'tools'
$script:LogDir      = Join-Path $Root 'var\logs'

$script:PyMinor     = @(12, 13, 14)          # 지원하는 Python 3.x (패키지 휠이 모두 제공되는 범위)
$script:PyVersion   = '3.12.10'
$script:PyUrl       = "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe"
$script:NodeVersion = '22.14.0'
$script:NodeMinMajor = 20
$script:NodeBase    = "https://nodejs.org/dist/v$NodeVersion"
$script:NodeZipName = "node-v$NodeVersion-win-x64.zip"
$script:OllamaUrl   = 'https://ollama.com/download/OllamaSetup.exe'

$script:OllamaApi   = if ($env:HAPPY_OLLAMA_URL) { $env:HAPPY_OLLAMA_URL.TrimEnd('/') } else { 'http://127.0.0.1:11434' }
$script:LlmModel    = if ($env:HAPPY_LLM_MODEL) { $env:HAPPY_LLM_MODEL } else { 'gemma4:e2b' }
$script:EmbedModel  = if ($env:HAPPY_EMBED_MODEL) { $env:HAPPY_EMBED_MODEL } else { 'bge-m3' }
$script:RequiredImports = 'fastapi, uvicorn, sqlalchemy, openpyxl, httpx, multipart, cryptography'

# ------------------------------------------------------------------
# 화면 출력
# ------------------------------------------------------------------
function Write-Banner([string]$Text) {
    Write-Host ''
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host " $Text" -ForegroundColor Cyan
    Write-Host '============================================================' -ForegroundColor Cyan
}
function Write-Step([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Cyan }
function Write-Info([string]$Text) { Write-Host "       $Text" }
function Write-Ok([string]$Text)   { Write-Host "       [완료] $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "       [주의] $Text" -ForegroundColor Yellow }
function Write-Fail([string]$Text) { Write-Host "       [오류] $Text" -ForegroundColor Red }

# ------------------------------------------------------------------
# 외부 프로그램 실행 도우미
#  - PowerShell 5.1 은 $ErrorActionPreference='Stop' 상태에서 외부 프로그램의 stderr 를
#    리다이렉트하면 예외를 던지므로, 출력 캡처 시에는 잠시 Continue 로 바꾼다.
# ------------------------------------------------------------------
function Invoke-Capture {
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Arguments = @())
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $Exe @Arguments 2>$null
        return [pscustomobject]@{ Code = $LASTEXITCODE; Output = (@($out) -join "`n").Trim() }
    } catch {
        return [pscustomobject]@{ Code = 9999; Output = '' }
    } finally {
        $ErrorActionPreference = $old
    }
}

function ConvertTo-ArgString([string]$Arg) {
    # Windows 명령줄 인수 규칙에 맞게 따옴표 처리 (공백·한글 경로 대비)
    if ($Arg -eq '') { return '""' }
    if ($Arg -notmatch '[\s"]') { return $Arg }
    $s = $Arg -replace '(\\*)"', '$1$1\"'
    $s = $s -replace '(\\+)$', '$1$1'
    return '"' + $s + '"'
}

function Invoke-Live {
    # 출력을 그대로 이 창에 보여 주며 실행하고 종료 코드를 돌려준다.
    # (함수 안에서 & 로 실행하면 출력이 반환값에 섞이고, 진행 표시줄도 깨지므로 Process 로 직접 실행)
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Arguments = @())
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $Exe
        $psi.Arguments = (@($Arguments | ForEach-Object { ConvertTo-ArgString $_ }) -join ' ')
        $psi.UseShellExecute = $false
        $psi.WorkingDirectory = (Get-Location).ProviderPath
        $p = [System.Diagnostics.Process]::Start($psi)
        $p.WaitForExit()
        return $p.ExitCode
    } catch {
        Write-Fail "$Exe 실행 실패: $($_.Exception.Message)"
        return 9999
    }
}

function Add-ToPath([string]$Dir) {
    if ($Dir -and (Test-Path $Dir) -and -not (($env:PATH -split ';') -contains $Dir)) {
        $env:PATH = "$Dir;$env:PATH"
    }
}

function Update-SessionPath {
    # 설치 프로그램이 등록한 PATH 를 지금 창에도 반영 (새 창을 열지 않아도 되도록)
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:PATH = (@($env:PATH, $user, $machine) -join ';')
}

# ------------------------------------------------------------------
# 다운로드 (curl.exe → Invoke-WebRequest 순서로 시도, 각 2회)
# ------------------------------------------------------------------
function Get-Download {
    param([Parameter(Mandatory)][string]$Url, [Parameter(Mandatory)][string]$Dest)
    $dir = Split-Path -Parent $Dest
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    if (Test-Path $Dest) { Remove-Item -Force $Dest }

    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    if (Test-Path $curl) {
        $code = Invoke-Live $curl @('-L', '--fail', '--ssl-revoke-best-effort', '--retry', '3', '--retry-delay', '3', '--connect-timeout', '30', '-o', $Dest, $Url)
        if ($code -eq 2) { $code = Invoke-Live $curl @('-L', '--fail', '--retry', '3', '--retry-delay', '3', '--connect-timeout', '30', '-o', $Dest, $Url) }
        if ($code -eq 0 -and (Test-Path $Dest) -and (Get-Item $Dest).Length -gt 0) { return $true }
        Write-Warn 'curl 다운로드 실패, 다른 방법으로 다시 시도합니다...'
    }
    for ($i = 1; $i -le 2; $i++) {
        try {
            Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing -TimeoutSec 600
            if ((Test-Path $Dest) -and (Get-Item $Dest).Length -gt 0) { return $true }
        } catch {
            Write-Warn "다운로드 실패($i/2): $($_.Exception.Message)"
            Start-Sleep -Seconds 3
        }
    }
    return $false
}

function Get-TempDir {
    $d = Join-Path ([IO.Path]::GetTempPath()) 'happy_setup'
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
    return $d
}

# ------------------------------------------------------------------
# Python
# ------------------------------------------------------------------
function Test-PythonExe([string]$Exe) {
    # 사용 가능한 Python(3.12~3.14, venv 모듈 포함)이면 "3.12" 같은 버전 문자열, 아니면 $null
    if (-not $Exe) { return $null }
    if ($Exe -like '*\WindowsApps\*') { return $null }   # Microsoft Store 의 빈 바로가기
    if (-not (Test-Path -LiteralPath $Exe)) { return $null }
    $r = Invoke-Capture $Exe @('-c', "import sys, venv; print('%d.%d' % sys.version_info[:2])")
    if ($r.Code -ne 0 -or $r.Output -notmatch '^3\.(\d+)$') { return $null }
    if ($PyMinor -notcontains [int]$Matches[1]) { return $null }
    return $r.Output
}

function Find-Python {
    $candidates = New-Object System.Collections.Generic.List[string]
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    foreach ($m in $PyMinor) {
        $candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python3$m\python.exe"))
        if ($env:ProgramFiles) { $candidates.Add((Join-Path $env:ProgramFiles "Python3$m\python.exe")) }
        if ($py) {
            $r = Invoke-Capture $py.Source @("-3.$m", '-c', 'import sys; print(sys.executable)')
            if ($r.Code -eq 0 -and $r.Output) { $candidates.Add(($r.Output -split "`n")[-1].Trim()) }
        }
    }
    foreach ($c in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) { $candidates.Add($c.Source) }

    foreach ($c in $candidates) {
        $v = Test-PythonExe $c
        if ($v) { return [pscustomobject]@{ Exe = $c; Version = $v } }
    }
    return $null
}

function Install-Python {
    $tmp = Get-TempDir
    $setup = Join-Path $tmp "python-$PyVersion-amd64.exe"
    Write-Info "Python $PyVersion 설치 파일을 내려받습니다..."
    if (Get-Download $PyUrl $setup) {
        $sig = Get-AuthenticodeSignature -FilePath $setup
        if ($sig.Status -ne 'Valid') {
            Write-Warn "내려받은 설치 파일의 서명이 올바르지 않아 사용하지 않습니다 ($($sig.Status))."
        } else {
            Write-Info 'Python 설치 중... 1~3분 정도 걸립니다. (관리자 권한 필요 없음)'
            $installArgs = @('/quiet', 'InstallAllUsers=0', 'InstallLauncherAllUsers=0', 'Include_launcher=1',
                             'PrependPath=1', 'Include_test=0', 'Include_doc=0', 'Include_pip=1', 'Shortcuts=0')
            $p = Start-Process -FilePath $setup -ArgumentList $installArgs -Wait -PassThru
            Remove-Item -Force $setup -ErrorAction SilentlyContinue
            if ($p.ExitCode -notin @(0, 3010, 1638)) { Write-Warn "Python 설치 프로그램 종료 코드: $($p.ExitCode)" }
            Update-SessionPath
            $found = Find-Python
            if ($found) { return $found }
        }
    }
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if ($winget) {
        Write-Info 'winget 으로 Python 3.12 설치를 시도합니다...'
        Invoke-Live $winget.Source @('install', '-e', '--id', 'Python.Python.3.12', '--source', 'winget', '--scope', 'user',
            '--silent', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity') | Out-Null
        Update-SessionPath
        return Find-Python
    }
    return $null
}

function Get-RequirementsHash {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Requirements).Hash
}

function Test-BackendReady {
    # 가상환경이 이 PC에서 동작하고, requirements.txt 가 바뀌지 않았고, 필수 패키지가 모두 import 되면 $true
    if (-not (Test-Path $VenvPy) -or -not (Test-Path $MarkerFile)) { return $false }
    try {
        $m = Get-Content -Raw -Encoding UTF8 $MarkerFile | ConvertFrom-Json
        if ($m.requirements_sha256 -ne (Get-RequirementsHash)) { return $false }
    } catch { return $false }
    $r = Invoke-Capture $VenvPy @('-c', "import $RequiredImports")
    return ($r.Code -eq 0)
}

# ------------------------------------------------------------------
# Node.js (화면 빌드용, 소스에서 설치할 때만 필요)
# ------------------------------------------------------------------
function Test-NodeExe([string]$Exe) {
    if (-not $Exe -or -not (Test-Path -LiteralPath $Exe)) { return $null }
    $npm = Join-Path (Split-Path -Parent $Exe) 'npm.cmd'
    if (-not (Test-Path $npm)) { return $null }
    $r = Invoke-Capture $Exe @('-v')
    if ($r.Code -ne 0 -or $r.Output -notmatch '^v(\d+)\.') { return $null }
    if ([int]$Matches[1] -lt $NodeMinMajor) { return $null }
    return [pscustomobject]@{ Exe = $Exe; Npm = $npm; Version = $r.Output; Dir = (Split-Path -Parent $Exe) }
}

function Find-Node {
    $candidates = @((Join-Path $ToolsDir 'node\node.exe'))
    $candidates += @(Get-Command node.exe -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'nodejs\node.exe') }
    foreach ($c in $candidates) {
        $n = Test-NodeExe $c
        if ($n) { return $n }
    }
    return $null
}

function Install-NodePortable {
    # 관리자 권한이 필요한 MSI 대신, 프로젝트 안 tools\node 에 압축 파일을 풀어 쓴다.
    $tmp = Get-TempDir
    $zip = Join-Path $tmp $NodeZipName
    $sums = Join-Path $tmp 'node-SHASUMS256.txt'
    Write-Info "Node.js $NodeVersion (설치 없이 쓰는 압축판)을 내려받습니다..."
    if (-not (Get-Download "$NodeBase/$NodeZipName" $zip)) { return $null }
    if (Get-Download "$NodeBase/SHASUMS256.txt" $sums) {
        $line = Get-Content $sums | Where-Object { $_ -match [regex]::Escape($NodeZipName) + '$' } | Select-Object -First 1
        $expected = if ($line) { ($line -split '\s+')[0] } else { '' }
        $actual = (Get-FileHash -Algorithm SHA256 $zip).Hash
        if (-not $expected -or $expected -ne $actual) {
            Write-Fail 'Node.js 압축 파일 검증(SHA-256)에 실패했습니다. 다운로드가 손상되었을 수 있습니다.'
            return $null
        }
    }
    Write-Info '압축을 푸는 중...'
    $extract = Join-Path $ToolsDir '_node_extract'
    $target = Join-Path $ToolsDir 'node'
    foreach ($d in @($extract, $target)) { if (Test-Path $d) { Remove-Item -Recurse -Force $d } }
    New-Item -ItemType Directory -Force -Path $extract | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $extract)
    $inner = Get-ChildItem -Directory $extract | Select-Object -First 1
    Move-Item -LiteralPath $inner.FullName -Destination $target
    Remove-Item -Recurse -Force $extract
    Remove-Item -Force $zip, $sums -ErrorAction SilentlyContinue
    return Test-NodeExe (Join-Path $target 'node.exe')
}

# ------------------------------------------------------------------
# Ollama (선택: 로컬 AI)
# ------------------------------------------------------------------
function Find-Ollama {
    $candidates = @()
    $candidates += @(Get-Command ollama.exe -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe')
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'Ollama\ollama.exe') }
    foreach ($c in $candidates) { if ($c -and (Test-Path -LiteralPath $c)) { return $c } }
    return $null
}

function Test-OllamaAlive {
    try {
        Invoke-RestMethod -Uri "$OllamaApi/api/version" -TimeoutSec 3 -UseBasicParsing | Out-Null
        return $true
    } catch { return $false }
}

function Start-OllamaServer([string]$Exe, [int]$WaitSeconds = 30) {
    if (Test-OllamaAlive) { return $true }
    if (-not $Exe) { return $false }
    $env:OLLAMA_NUM_PARALLEL = '1'
    $env:OLLAMA_MAX_LOADED_MODELS = '2'
    try { Start-Process -FilePath $Exe -ArgumentList 'serve' -WindowStyle Hidden | Out-Null } catch { return $false }
    for ($i = 0; $i -lt $WaitSeconds; $i++) {
        Start-Sleep -Seconds 1
        if (Test-OllamaAlive) { return $true }
    }
    return $false
}

function Get-OllamaModels {
    try {
        $tags = Invoke-RestMethod -Uri "$OllamaApi/api/tags" -TimeoutSec 10 -UseBasicParsing
        return @($tags.models | ForEach-Object { $_.name })
    } catch { return @() }
}

function Format-ModelName([string]$Name) {
    if ($Name -notmatch ':') { return "${Name}:latest" }
    return $Name
}

function Test-PortServedByUs([int]$Port = 8000) {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2 -UseBasicParsing
        return [bool]$r.ok
    } catch { return $false }
}
