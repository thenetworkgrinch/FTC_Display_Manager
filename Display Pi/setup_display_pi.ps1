# Sets up Raspberry Pis as kiosk displays for FTC events. On each Pi, over SSH, it:
#   - turns on desktop autologin and turns off screen blanking
#   - installs a launcher that waits for the scoring system, then opens Chromium
#     full screen (kiosk) at http://<scoring>/event/<code>/display and restarts it
#     if it closes or crashes
#   - adds it to desktop autostart, then reboots the Pi
# Safe to run more than once (e.g. to change the event code).
#
# After each Pi it asks whether there is another one to set up: give its hostname or IP,
# its event code, and whether its password differs from the last one.
#
# Usage: .\setup_display_pi.ps1 [-PiHost display1,display2] [-ScoringIp 192.168.6.198] [-EventCode ustxcensm2] [-User ftc] [-NoReboot]
# Anything not given is asked for. Pis listed in -PiHost all get -EventCode and the same password.
# The password is asked for (or read from $env:PI_PASS if set).
param(
    [string[]]$PiHost,
    [string]$ScoringIp,
    [string]$EventCode,
    [string]$User,
    [switch]$NoReboot
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Read-Value($prompt, $default) {
    $v = Read-Host $(if ($default) { "$prompt [$default]" } else { $prompt })
    if (-not $v) { $v = $default }
    if (-not $v) { Write-Host "$prompt is required." -ForegroundColor Red; exit 1 }
    return $v.Trim()
}
function Read-YesNo($prompt, [bool]$default) {
    $v = Read-Host "$prompt $(if ($default) { '[Y/n]' } else { '[y/N]' })"
    if (-not $v) { return $default }
    return $v.Trim() -match '^y'
}
function Read-Password($who) {
    $sec = Read-Host "Password for $who" -AsSecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}
function Read-EventCode($default) {
    if ($cfg.events) { $cfg.events.PSObject.Properties | ForEach-Object { Write-Host "  $($_.Name) = $($_.Value)" } }
    $code = (Read-Value "Event code" $default).ToLower()
    if ($code -notmatch '^[a-z0-9_-]+$') { Write-Host "Bad event code: $code" -ForegroundColor Red; exit 1 }
    if ($script:scoringEvents -and ($script:scoringEvents -notcontains $code)) {
        Write-Host "Warning: $code is not one of the scoring system's events: $($script:scoringEvents -join ', ')" -ForegroundColor Yellow
    }
    return $code
}

# Defaults from the switcher's config.json (one folder up), if present
$cfg = $null
$cfgFile = Join-Path $PSScriptRoot "..\config.json"
if (Test-Path $cfgFile) { $cfg = Get-Content $cfgFile -Raw | ConvertFrom-Json }

# --- Settings shared by every Pi ---------------------------------------------
$interactive = -not $PiHost   # given hosts on the command line, the username defaults to ftc without asking
if (-not $ScoringIp) { $ScoringIp = Read-Value "Scoring system IP" $cfg.ftc_host }
$ScoringIp = $ScoringIp.Trim() -replace '^https?://', '' -replace '/+$', ''
if ($ScoringIp -notmatch '^[A-Za-z0-9.:-]+$') { Write-Host "Bad scoring IP: $ScoringIp" -ForegroundColor Red; exit 1 }

$scoringEvents = $null
try {
    $scoringEvents = (Invoke-RestMethod -TimeoutSec 5 "http://$ScoringIp/api/v1/events/").eventCodes
} catch {
    Write-Host "Warning: can't reach the scoring system at $ScoringIp from this computer. Continuing anyway." -ForegroundColor Yellow
}
if (-not $User) { $User = if ($interactive) { Read-Value "Pi username" "ftc" } else { "ftc" } }

# --- Script that runs on the Pi ---------------------------------------------
$remoteTemplate = @'
set -e
PW=$(printf '%s' '__PASS_B64__' | base64 -d)
URL='__URL__'
SCORING='__SCORING__'
as_root() { printf '%s\n' "$PW" | sudo -S -p '' "$@"; }

as_root true || { echo "sudo failed: wrong password?"; exit 1; }
echo "== Pi: $(. /etc/os-release; echo $PRETTY_NAME)"

if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null; then
    echo "== Installing Chromium"
    as_root apt-get update -q
    as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -q chromium
fi

echo "== Desktop autologin, no screen blanking"
as_root raspi-config nonint do_boot_behaviour B4
as_root raspi-config nonint do_blanking 1

echo "== Installing kiosk launcher"
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/ftc-display.sh.new" <<'EOF'
#!/bin/bash
# FTC display kiosk. Settings are in ~/ftc-display.conf
. "$HOME/ftc-display.conf"
exec >>"$HOME/ftc-display.log" 2>&1
exec 9>"/tmp/ftc-display-$USER.lock"
flock -n 9 || { echo "$(date) already running"; exit 0; }
BROWSER=$(command -v chromium || command -v chromium-browser)
PROFILE="$HOME/.config/ftc-display-profile"
OZONE=; [ -n "$WAYLAND_DISPLAY" ] && OZONE=--ozone-platform=wayland
echo "$(date) waiting for $SCORING"
until curl -s -o /dev/null --max-time 3 "http://$SCORING/"; do sleep 3; done
while true; do
    echo "$(date) opening $URL"
    # Stop Chromium offering to "restore pages" after a power cut
    sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' \
        "$PROFILE/Default/Preferences" 2>/dev/null || true
    "$BROWSER" $OZONE --kiosk --user-data-dir="$PROFILE" \
        --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble \
        --disable-features=Translate --password-store=basic \
        --autoplay-policy=no-user-gesture-required \
        --check-for-update-interval=31536000 "$URL"
    sleep 2
done
EOF
chmod +x "$HOME/ftc-display.sh.new"
mv -f "$HOME/ftc-display.sh.new" "$HOME/ftc-display.sh"   # replace, don't overwrite, in case it is running
printf "URL='%s'\nSCORING='%s'\n" "$URL" "$SCORING" > "$HOME/ftc-display.conf"

cat > "$HOME/.config/autostart/ftc-display.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=FTC Display
Exec=$HOME/ftc-display.sh
X-GNOME-Autostart-enabled=true
EOF

echo "== Done: $URL"
if [ "__REBOOT__" = 1 ]; then
    echo "== Rebooting"
    as_root systemd-run --on-active=3 systemctl reboot >/dev/null 2>&1
fi
'@

# Sets up one Pi; returns $true if it worked
function Install-Pi($piHost, $eventCode, $pass) {
    $url = "http://$ScoringIp/event/$eventCode/display"
    Write-Host "`n=== Setting up $User@$piHost to show $url" -ForegroundColor Cyan
    $remote = $remoteTemplate.Replace('__PASS_B64__', [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pass))).
                              Replace('__URL__', $url).
                              Replace('__SCORING__', $ScoringIp).
                              Replace('__REBOOT__', $(if ($NoReboot) { '0' } else { '1' })).
                              Replace("`r", "")
    $env:PI_PASS = $pass   # read by the askpass helper when ssh asks for the password
    try {
        # Upload to a private temp file, then run it (so nothing on the Pi can eat the script from stdin)
        [IO.File]::WriteAllText($scriptFile, $remote)   # UTF-8, no BOM, LF endings
        $run = 'umask 077; f=$(mktemp); cat > $f; bash $f </dev/null; rc=$?; rm -f $f; exit $rc'
        $p = Start-Process ssh -NoNewWindow -Wait -PassThru -RedirectStandardInput $scriptFile `
            -ArgumentList "-o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 $User@$piHost `"$run`""
        $code = $p.ExitCode
    } finally {
        Remove-Item $scriptFile -ErrorAction SilentlyContinue
    }
    if ($code -ne 0) {
        Write-Host "Setup of $piHost failed (exit $code). Check it's on and reachable and the password is right; if it was re-imaged, run: ssh-keygen -R $piHost" -ForegroundColor Red
        return $false
    }
    Write-Host "Done: $piHost will show $url" -ForegroundColor Green
    return $true
}

# --- Set up each Pi -----------------------------------------------------------
$askpass    = Join-Path $env:TEMP "ftc_askpass_$PID.cmd"
$scriptFile = Join-Path $env:TEMP "ftc_pisetup_$PID.sh"
Set-Content -Path $askpass -Encoding ascii -Value '@powershell -NoProfile -Command "[Console]::Out.Write($env:PI_PASS)"'
$env:SSH_ASKPASS = $askpass
$env:SSH_ASKPASS_REQUIRE = "force"
$pass = $env:PI_PASS
$results = @()
try {
    # Pis given on the command line share the event code and password
    $queue = @($PiHost | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if (-not $queue) { $queue = @(Read-Value "Pi hostname or IP" "") }
    if (-not $EventCode) { $EventCode = Read-EventCode "" } else { $EventCode = $EventCode.ToLower() }
    if (-not $pass) { $pass = Read-Password "$User@$($queue[0])" }

    while ($true) {
        foreach ($h in $queue) {
            $ok = Install-Pi $h $EventCode $pass
            $results += [pscustomobject]@{ Pi = $h; Event = $EventCode; Result = $(if ($ok) { "OK" } else { "FAILED" }) }
        }
        Write-Host ""
        if (-not (Read-YesNo "Set up another Pi?" $false)) { break }
        $queue = @(Read-Value "Pi hostname or IP" "")
        $EventCode = Read-EventCode $EventCode
        if (Read-YesNo "Does $($queue[0]) have a different password than the last Pi?" $false) {
            $pass = Read-Password "$User@$($queue[0])"
        }
    }
} finally {
    Remove-Item $askpass, $scriptFile -ErrorAction SilentlyContinue
    Remove-Item Env:PI_PASS, Env:SSH_ASKPASS, Env:SSH_ASKPASS_REQUIRE -ErrorAction SilentlyContinue
}

Write-Host "`n=== Summary"
$results | Format-Table -AutoSize | Out-String | Write-Host
if (-not $NoReboot -and ($results.Result -contains "OK")) {
    Write-Host "The Pis that worked are rebooting; each display opens about a minute after its desktop appears."
}
if ($results.Result -contains "FAILED") { exit 1 }
