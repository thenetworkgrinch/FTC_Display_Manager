# Sets up this computer: installs Python packages, turns on the OBS WebSocket
# server, and builds the OBS scenes. Safe to run more than once.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "== Checking Python"
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python is not installed. Install it from python.org (check 'Add python.exe to PATH'), then run this again." -ForegroundColor Red
    exit 1
}
python -m pip install --quiet -U websockets obsws-python

Write-Host "== Checking OBS"
$obsExe = "C:\Program Files\obs-studio\bin\64bit\obs64.exe"
$wsCfg  = "$env:APPDATA\obs-studio\plugin_config\obs-websocket\config.json"
if (-not (Test-Path $obsExe)) { Write-Host "OBS is not installed." -ForegroundColor Red; exit 1 }
if (-not (Test-Path $wsCfg)) {
    Write-Host "Open OBS once (finish or cancel the first-run wizard), close it, then run this again." -ForegroundColor Red
    exit 1
}

$j = Get-Content $wsCfg -Raw | ConvertFrom-Json
if (-not $j.server_enabled) {
    Write-Host "Turning on the OBS WebSocket server (OBS will restart)"
    $p = Get-Process obs64 -ErrorAction SilentlyContinue
    if ($p) { $p.CloseMainWindow() | Out-Null; $p.WaitForExit(20000) | Out-Null }
    if (Get-Process obs64 -ErrorAction SilentlyContinue) { Write-Host "Please close OBS and run this again." -ForegroundColor Red; exit 1 }
    $j = Get-Content $wsCfg -Raw | ConvertFrom-Json
    $j.server_enabled = $true
    [IO.File]::WriteAllText($wsCfg, ($j | ConvertTo-Json))
}

if (-not (Get-Process obs64 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $obsExe -WorkingDirectory (Split-Path $obsExe)
}
Write-Host "Waiting for OBS..."
for ($i = 0; $i -lt 30; $i++) {
    if (Test-NetConnection localhost -Port 4455 -InformationLevel Quiet -WarningAction SilentlyContinue) { break }
    Start-Sleep 1
}

Write-Host "== Checking FTC Live"
$cfg = Get-Content config.json -Raw | ConvertFrom-Json
try {
    $ev = Invoke-RestMethod -TimeoutSec 5 "http://$($cfg.ftc_host)/api/v1/events/"
    Write-Host "FTC Live reachable. Events: $($ev.eventCodes -join ', ')"
} catch {
    Write-Host "Can't reach FTC Live at $($cfg.ftc_host). Check this computer is on the scoring network." -ForegroundColor Yellow
}

Write-Host "== Building OBS scenes"
python setup_obs.py
Write-Host "`nDone. Double-click 'Start Switcher.bat' to start automatic switching." -ForegroundColor Green
