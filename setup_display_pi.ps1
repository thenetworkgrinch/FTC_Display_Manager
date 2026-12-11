# Sets up a Raspberry Pi as a kiosk display for one FTC event. Over SSH it:
#   - turns on desktop autologin and turns off screen blanking
#   - installs a launcher that waits for the scoring system, then opens Chromium
#     full screen (kiosk) at http://<scoring>/event/<code>/display and restarts it
#     if it closes or crashes
#   - adds it to desktop autostart, then reboots the Pi
# Safe to run more than once (e.g. to change the event code).
#
# Usage: .\setup_display_pi.ps1 [-PiHost display2] [-ScoringIp 172.20.1.149] [-EventCode ustxcensm1] [-User ftc] [-NoReboot]
# Anything not given is asked for. The Pi's password is always asked for
# (or read from $env:PI_PASS if set).
param(
    [string]$PiHost,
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

# Defaults from config.json, if present
$cfg = $null
if (Test-Path config.json) { $cfg = Get-Content config.json -Raw | ConvertFrom-Json }

if (-not $PiHost)    { $PiHost    = Read-Value "Pi hostname or IP" "" }
if (-not $ScoringIp) { $ScoringIp = Read-Value "Scoring system IP" $cfg.ftc_host }
if (-not $EventCode) {
    if ($cfg.events) { $cfg.events.PSObject.Properties | ForEach-Object { Write-Host "  $($_.Name) = $($_.Value)" } }
    $EventCode = Read-Value "Event code" ""
}
if (-not $User)      { $User      = Read-Value "Pi username" "ftc" }

$EventCode = $EventCode.ToLower()
if ($EventCode -notmatch '^[a-z0-9_-]+$')        { Write-Host "Bad event code: $EventCode" -ForegroundColor Red; exit 1 }
if ($ScoringIp -notmatch '^[A-Za-z0-9.:-]+$')    { Write-Host "Bad scoring IP: $ScoringIp" -ForegroundColor Red; exit 1 }
$url = "http://$ScoringIp/event/$EventCode/display"

$pass = $env:PI_PASS
if (-not $pass) {
    $sec  = Read-Host "Password for $User@$PiHost" -AsSecureString
    $pass = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

Write-Host "Setting up $User@$PiHost to show $url"
try {
    $ev = Invoke-RestMethod -TimeoutSec 5 "http://$ScoringIp/api/v1/events/"
    if ($ev.eventCodes -and ($ev.eventCodes -notcontains $EventCode)) {
        Write-Host "Warning: $EventCode is not one of the scoring system's events: $($ev.eventCodes -join ', ')" -ForegroundColor Yellow
    }
} catch {
    Write-Host "Warning: can't reach the scoring system at $ScoringIp from this computer. Continuing anyway." -ForegroundColor Yellow
}

# --- Script that runs on the Pi ---------------------------------------------
$remote = @'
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
cat > "$HOME/ftc-display.sh" <<'EOF'
#!/bin/bash
# FTC display kiosk. Settings are in ~/ftc-display.conf
. "$HOME/ftc-display.conf"
exec >>"$HOME/ftc-display.log" 2>&1
pgrep -u "$USER" -f "chromium.*ftc-display-profile" >/dev/null && { echo "already running"; exit 0; }
BROWSER=$(command -v chromium || command -v chromium-browser)
PROFILE="$HOME/.config/ftc-display-profile"
echo "$(date) waiting for $SCORING"
until curl -s -o /dev/null --max-time 3 "http://$SCORING/"; do sleep 3; done
while true; do
    echo "$(date) opening $URL"
    # Stop Chromium offering to "restore pages" after a power cut
    sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' \
        "$PROFILE/Default/Preferences" 2>/dev/null || true
    "$BROWSER" --kiosk --user-data-dir="$PROFILE" \
        --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble \
        --disable-features=Translate --password-store=basic \
        --autoplay-policy=no-user-gesture-required \
        --check-for-update-interval=31536000 "$URL"
    sleep 2
done
EOF
chmod +x "$HOME/ftc-display.sh"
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
$remote = $remote.Replace('__PASS_B64__', [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pass))).
                  Replace('__URL__', $url).
                  Replace('__SCORING__', $ScoringIp).
                  Replace('__REBOOT__', $(if ($NoReboot) { '0' } else { '1' })).
                  Replace("`r", "")

# --- Run it over SSH, answering the password prompt automatically -----------
$askpass = Join-Path $env:TEMP "ftc_askpass_$PID.cmd"
$scriptFile = Join-Path $env:TEMP "ftc_pisetup_$PID.sh"
Set-Content -Path $askpass -Encoding ascii -Value '@powershell -NoProfile -Command "[Console]::Out.Write($env:PI_PASS)"'
$env:PI_PASS = $pass
$env:SSH_ASKPASS = $askpass
$env:SSH_ASKPASS_REQUIRE = "force"
try {
    # Upload to a private temp file, then run it (so nothing on the Pi can eat the script from stdin)
    [IO.File]::WriteAllText($scriptFile, $remote)   # UTF-8, no BOM, LF endings
    $run = 'umask 077; f=$(mktemp); cat > $f; bash $f </dev/null; rc=$?; rm -f $f; exit $rc'
    $p = Start-Process ssh -NoNewWindow -Wait -PassThru -RedirectStandardInput $scriptFile `
        -ArgumentList "-o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 $User@$PiHost `"$run`""
    $code = $p.ExitCode
} finally {
    Remove-Item $askpass, $scriptFile -ErrorAction SilentlyContinue
    Remove-Item Env:PI_PASS, Env:SSH_ASKPASS, Env:SSH_ASKPASS_REQUIRE -ErrorAction SilentlyContinue
}

if ($code -ne 0) {
    Write-Host "Setup failed (exit $code). If the Pi was re-imaged, run: ssh-keygen -R $PiHost" -ForegroundColor Red
    exit 1
}
Write-Host "`nDone. $PiHost will show $url" -ForegroundColor Green
if (-not $NoReboot) { Write-Host "It is rebooting now; the display opens about a minute after the desktop appears." }
