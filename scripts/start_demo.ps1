[CmdletBinding()]
param(
    [int]$Port = 8080,
    [switch]$Foreground
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot ".."))
$RuntimeDir = Join-Path $ProjectRoot "runtime"
$LogDir = Join-Path $RuntimeDir "logs"
$PidFile = Join-Path $RuntimeDir "house-control-demo.pid"
$StdoutLog = Join-Path $LogDir "house-control-demo.out.log"
$StderrLog = Join-Path $LogDir "house-control-demo.err.log"
$HealthUri = "http://127.0.0.1:$Port/api/health"

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Test-DemoHealth {
    try {
        $response = Invoke-RestMethod -Uri $HealthUri -Method Get -TimeoutSec 2
        return ($response.status -eq "ok" -and $response.service -eq "house-control")
    } catch {
        return $false
    }
}

if (Test-DemoHealth) {
    Write-Host "YOnLab House Control MVP is already healthy at $HealthUri"
    exit 0
}

$pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
if ($null -eq $pythonCommand) {
    $pythonCommand = Get-Command py.exe -ErrorAction SilentlyContinue
}
if ($null -eq $pythonCommand) {
    throw "Python 실행 파일을 찾을 수 없습니다. Python 3.11 이상을 설치한 뒤 다시 실행하세요."
}

$arguments = @("-u", "run.py", "--host", "127.0.0.1", "--port", "$Port")
if ($Foreground) {
    Push-Location $ProjectRoot
    try {
        & $pythonCommand.Source @arguments
    } finally {
        Pop-Location
    }
    exit $LASTEXITCODE
}

$process = Start-Process `
    -FilePath $pythonCommand.Source `
    -ArgumentList $arguments `
    -WorkingDirectory $ProjectRoot `
    -RedirectStandardOutput $StdoutLog `
    -RedirectStandardError $StderrLog `
    -PassThru

Set-Content -Path $PidFile -Value ([string]$process.Id) -Encoding ascii

for ($attempt = 1; $attempt -le 30; $attempt++) {
    if (Test-DemoHealth) {
        Write-Host "YOnLab House Control MVP is healthy at $HealthUri"
        Write-Host "PID: $($process.Id)"
        Write-Host "Cloudflare route target: http://127.0.0.1:$Port"
        exit 0
    }
    if ($process.HasExited) {
        throw "YOnLab House Control MVP가 시작 직후 종료되었습니다. 로그를 확인하세요: $StderrLog"
    }
    Start-Sleep -Seconds 1
}

throw "30초 안에 YOnLab House Control MVP health check가 성공하지 않았습니다. 로그를 확인하세요: $StderrLog"
