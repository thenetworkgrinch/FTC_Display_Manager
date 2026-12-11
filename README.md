# FTC_Display_Manager
Manages a primary display and useful scripts for my events

## Setup
1. **Setup This Computer.bat**: asks for the scoring system's IP (press Enter to keep the one in
   config.json; the answer is saved there), installs the Python packages, turns on the OBS WebSocket
   server, opens Windows Firewall for the web panel (asks for admin once), and builds the OBS scenes
   (one per event, Primary Audience Display, Standby). Run it again whenever the scoring system's IP
   changes. To skip the question, give the IP when you run it:
   ```
   .\setup_computer.ps1 -ScoringIp 192.168.6.198
   ```
2. **Start Switcher.bat**: starts switching and opens the control panel.

## Web pages
The switcher only switches between FTC Live's own displays; these pages are for the operator and never go on air.
It serves them on port 8080 (`web_port` in config.json). Open them from any device on the
scoring network at `http://<this computer's IP>:8080/`. The control panel and the switcher's window
both show the address.

![Control panel with both event displays on Inspection Status: OBS alternates between them every 3 minutes](docs/control-panel.png)

| Page | What it's for |
|---|---|
| `/` | Control panel: event-flow steps, Auto/Hold/Lunch mode, scene buttons, trigger table, status and log |
| `/preview` | Read-only view of what OBS is putting out, plus every scene (good for a phone or second screen) |

![Preview page: what OBS is putting out, the next switch, FTC Live status and every scene](docs/preview.png)

**Modes**
- **Auto**: FTC Live switches scenes (see the Triggers table). The scene is locked to a running match.
  When every event's display is on **Inspection Status**, OBS alternates between them every 3 minutes
  (`rotate_views_seconds`); when only one is, OBS shows that one.
- **Hold**: nothing switches by itself; use the scene buttons (awards, ceremonies).
- **Lunch**: switches between each event's FTC Live display every 3 minutes (`lunch_rotate_seconds`,
  also under Timing on the panel); show rankings on each with **Ranks and Results** in
  Match Control → Video Switch. Goes back to Auto when a trigger ticked under "Ends lunch" arrives
  (Show Match / Match Start by default).

The event-flow steps and their "what to show" notes live in `web/flow.js`. Edit it to suit your event.

## Field displays (Raspberry Pi)
`Display Pi/` turns a Raspberry Pi into a full-screen audience display for one event. The Pi opens
`http://<scoring system>/event/<event code>/display` in Chromium kiosk mode every time it boots.

1. Image the Pi with Raspberry Pi OS (with desktop), turn on SSH, and put it on the scoring network.
2. Double-click **Display Pi/Setup Display Pi.bat**. It asks for the scoring system IP (default from
   `config.json`), the Pis' username (default `ftc`), the first Pi's hostname or IP (e.g. `display2`), its
   event code, and its password. Then it sets up that Pi and reboots it.
3. It then asks **Set up another Pi?** Answer `y` to give the next Pi's hostname or IP, its event code
   (Enter keeps the last one), and whether its password is different from the last Pi's. Repeat for
   every Pi; answer `n` (or just Enter) when done. A Pi that fails doesn't stop the rest, and a summary
   at the end shows which worked.

Or start in one command. Pis listed together share the event code and password, and it asks only for
the password (and at the end, whether there's another Pi):
```
& ".\Display Pi\setup_display_pi.ps1" -PiHost display1,display2 -ScoringIp 192.168.6.198 -EventCode ustxcensm2
```
Add `-User <name>` if the Pis' username isn't `ftc`, and `-NoReboot` to skip the reboot.

On the Pi it turns on desktop autologin, turns off screen blanking, installs Chromium if it's missing, and
adds `~/ftc-display.sh` to desktop autostart. That launcher waits for the scoring system, opens the display,
and reopens it if Chromium closes or crashes. Run the setup again to change the event or scoring IP
(it only updates `~/ftc-display.conf` and the launcher). The log is `~/ftc-display.log`.
To stop the kiosk on a Pi, delete `~/.config/autostart/ftc-display.desktop` and reboot.

If SSH refuses to connect after a Pi has been re-imaged, run `ssh-keygen -R <pi hostname>` and try again.

## Thanks
Thank you to [obs.vens.co](https://obs.vens.co) for the inspiration.

## AI disclaimer
Much of this project, including its code, scripts and this README, was written with the help of an AI
assistant (Claude) and may contain mistakes. Review it and try it out before relying on it at your
event. It comes with no warranty (see LICENSE).
