[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot ".."))
$PidFile = Join-Path $ProjectRoot "runtime\house-control-demo.pid"

if (-not (Test-Path $PidFile)) {
    Write-Host "관리 대상 YOnLab House Control MVP PID 파일이 없습니다. 실행 중인 프로세스를 변경하지 않았습니다."
    exit 0
}

$pidText = (Get-Content -Raw -Path $PidFile).Trim()
$targetPid = 0
if (-not [int]::TryParse($pidText, [ref]$targetPid) -or $targetPid -le 0) {
    throw "PID 파일 형식이 올바르지 않습니다: $PidFile"
}

$process = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
if ($null -eq $process) {
    Remove-Item -LiteralPath $PidFile -Force
    Write-Host "PID $targetPid 프로세스가 이미 종료되어 PID 파일만 정리했습니다."
    exit 0
}

$commandLine = (Get-CimInstance Win32_Process -Filter "ProcessId = $targetPid" -ErrorAction SilentlyContinue).CommandLine
if ($process.ProcessName -notmatch "^(python|pythonw|py)$" -or $commandLine -notmatch "run\.py") {
    throw "PID $targetPid가 YOnLab House Control run.py 프로세스인지 확인할 수 없어 종료하지 않았습니다."
}

Stop-Process -Id $targetPid -Force
Remove-Item -LiteralPath $PidFile -Force
Write-Host "YOnLab House Control MVP PID $targetPid를 종료했습니다. SQLite 데이터는 삭제하지 않았습니다."
