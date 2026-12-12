# Sets up this computer: installs Python packages, turns on the OBS WebSocket
# server, and builds the OBS scenes. Safe to run more than once.
#
# Usage: .\setup_computer.ps1 [-ScoringIp 192.168.6.198]
# Without -ScoringIp it asks, offering the one in config.json. The answer is saved to config.json.
param([string]$ScoringIp)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "== Scoring system"
$cfgText = Get-Content config.json -Raw
$current = ($cfgText | ConvertFrom-Json).ftc_host
if (-not $ScoringIp) {
    $ScoringIp = Read-Host "Scoring system IP [$current]"
    if (-not $ScoringIp) { $ScoringIp = $current }
}
$ScoringIp = $ScoringIp.Trim() -replace '^https?://', '' -replace '/+$', ''
if ($ScoringIp -notmatch '^[A-Za-z0-9.:-]+$') { Write-Host "Bad scoring system IP: $ScoringIp" -ForegroundColor Red; exit 1 }
if ($ScoringIp -ne $current) {
    # Change just that line, keeping the rest of config.json as written
    $cfgText = [regex]::Replace($cfgText, '("ftc_host"\s*:\s*)"[^"]*"', "`${1}`"$ScoringIp`"")
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot "config.json"), $cfgText)
    Write-Host "Saved $ScoringIp to config.json (was $current)."
}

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
    $missing = $cfg.events.PSObject.Properties.Name | Where-Object { $ev.eventCodes -notcontains $_ }
    if ($missing) {
        Write-Host "config.json lists events FTC Live doesn't have: $($missing -join ', '). Fix 'events' in config.json." -ForegroundColor Yellow
    }
} catch {
    Write-Host "Can't reach FTC Live at $($cfg.ftc_host). Check this computer is on the scoring network." -ForegroundColor Yellow
}

$port = if ($cfg.web_port) { $cfg.web_port } else { 8080 }
Write-Host "== Opening the firewall"
# Rules to add: name -> (port, what it's for)
$rules = [ordered]@{ "FTC OBS Switcher web panel" = @($port, "the control panel") }
# If FTC Live runs on this computer too (the scoring IP is one of its own addresses), open
# its web server, or field displays and other devices on a "Public" network can't reach it.
$scoringHost = $ScoringIp -replace ':\d+$', ''
$myIps = @("localhost", "127.0.0.1") + (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue).IPAddress
if ($myIps -contains $scoringHost) { $rules["FTC Live web server (TCP 80)"] = @(80, "FTC Live (field displays)") }

$missing = @($rules.Keys | Where-Object { -not (Get-NetFirewallRule -DisplayName $_ -ErrorAction SilentlyContinue) })
if ($missing) {
    # Needs administrator rights: ask Windows for them once, just for these commands
    $cmd = ($missing | ForEach-Object {
        "New-NetFirewallRule -DisplayName '$_' -Direction Inbound -Protocol TCP -LocalPort $($rules[$_][0]) -Action Allow -Profile Any | Out-Null"
    }) -join "; "
    try {
        Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile -Command $cmd"
    } catch {}
}
foreach ($name in $rules.Keys) {
    $what = $rules[$name][1]
    if (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue) {
        Write-Host "Firewall open for $what (port $($rules[$name][0]))."
    } else {
        Write-Host "Couldn't add the firewall rule for $what. Other devices may not reach it." -ForegroundColor Yellow
    }
}

Write-Host "== Building OBS scenes"
python setup_obs.py
Write-Host "`nDone. Double-click 'Start Switcher.bat' to start automatic switching." -ForegroundColor Green
Write-Host "The control panel opens at http://localhost:$port/ (from other devices: http://<this computer's IP>:$port/)."
