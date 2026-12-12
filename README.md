# FTC_Display_Manager
**Repos:** FTC_Display_Manager (this one: OBS switcher) · [FTC_Pi_setup](https://github.com/thenetworkgrinch/FTC_Pi_setup) (Raspberry Pi field displays)

Manages a primary display and useful scripts for my events

**New here? Follow [SETUP.md](SETUP.md)** to set everything up from start to finish: OBS, the switcher
and the Raspberry Pi field displays.

## Setup
1. **Setup This Computer.bat**: asks for the scoring system's IP (press Enter to keep the one in
   config.json; the answer is saved there), installs the Python packages, turns on the OBS WebSocket
   server, opens Windows Firewall for the web panel (and for FTC Live's port 80 when FTC Live runs on this
   computer; asks for admin once), and builds the OBS scenes
   (one per event, Primary Audience Display, Standby). Run it again whenever the scoring system's IP
   changes. To skip the question, give the IP when you run it:
   ```
   .\setup_computer.ps1 -ScoringIp 192.168.6.198
   ```
2. **Start Switcher.bat**: starts switching and opens the control panel.

## Changing the scoring system IP
When FTC Live moves to a new address (e.g. a new scoring computer or network):

1. **This computer**: close the switcher, then run **Setup This Computer.bat** and type the new IP at the
   `Scoring system IP` question, or run it in one command:
   ```
   .\setup_computer.ps1 -ScoringIp 192.168.6.198
   ```
   This saves the IP as `ftc_host` in `config.json` and points the OBS scenes at it. If the event codes
   changed too, the setup warns you; fix `events` and `primary_event` in `config.json` and run it again.
2. Start **Start Switcher.bat** again. It reads the IP only when it starts.
3. **Each Pi display**: run the Pi setup again with the new IP (see below). You can set up several Pis in one run:
   ```
   .\display_pi\setup_display_pi.ps1 -PiHost display1,display2 -ScoringIp 192.168.6.198 -EventCode ustxcensm2
   ```

You can also type `http://192.168.6.198/`; the `http://` and trailing slash are removed.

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
  A video shown or played on any event's display switches OBS to that display (the primary event's
  goes to the Primary Audience Display).
  When every event's display is on **Inspection Status**, OBS alternates between them every 3 minutes
  (`rotate_views_seconds`); when only one is, OBS shows that one.
- **Hold**: nothing switches by itself; use the scene buttons (awards, ceremonies).
- **Lunch**: switches between each event's FTC Live display every 3 minutes (`lunch_rotate_seconds`,
  also under Timing on the panel); show rankings on each with **Ranks and Results** in
  Match Control → Video Switch. Goes back to Auto when a trigger ticked under "Ends lunch" arrives
  (Show Match / Match Start by default).

The event-flow steps and their "what to show" notes live in `web/flow.js`. Edit it to suit your event.

## Field displays (Raspberry Pi)
`display_pi/` turns a Raspberry Pi into a full-screen audience display for one event. The Pi opens
`http://<scoring system>/event/<event code>/display` in Chromium kiosk mode every time it boots.

`display_pi/` is a git submodule: its own repository, [FTC_Pi_setup](https://github.com/thenetworkgrinch/FTC_Pi_setup),
which you can also use on its own if you only need the Pi displays. Clone this repository with
`git clone --recursive`, or run `git submodule update --init` if `display_pi` is empty
(see [SETUP.md](SETUP.md#1-get-the-files)). A daily workflow (`.github/workflows/update-pi-setup.yml`)
moves the submodule to FTC_Pi_setup's latest commit, so run `git pull --recurse-submodules` to get updates.

1. Image the Pi with Raspberry Pi OS (with desktop), turn on SSH, and put it on the scoring network.
   We recommend the **Raspberry Pi 400** (see [SETUP.md](SETUP.md#what-you-need)).
2. Double-click **display_pi/Setup Display Pi.bat**. It asks for the scoring system IP (default from
   `config.json`), the Pis' username (default `ftc`), the first Pi's hostname or IP (e.g. `display2`), a
   new hostname for it (Enter to keep its name), its event code, and its password. Then it sets up that
   Pi, renames it if asked, and reboots it.
3. It then asks **Set up another Pi?** Answer `y` to give the next Pi's hostname or IP, its new hostname,
   its event code (Enter keeps the last one), and whether its password is different from the last Pi's. Repeat for
   every Pi; answer `n` (or just Enter) when done. A Pi that fails doesn't stop the rest, and a summary
   at the end shows which worked.

Or start in one command. Pis listed together share the event code and password, and it asks only for
the password (and at the end, whether there's another Pi):
```
.\display_pi\setup_display_pi.ps1 -PiHost display1,display2 -ScoringIp 192.168.6.198 -EventCode ustxcensm2
```
Add `-User <name>` if the Pis' username isn't `ftc`, and `-NoReboot` to skip the reboot. To rename a Pi
in the same command, give one `-PiHost` and `-NewHostname display4`.

**What the setup does on each Pi**
- Turns on automatic login to the desktop, so the Pi starts the display without a keyboard.
- Turns off screen blanking, so the display never goes to sleep.
- Installs Chromium if it's missing.
- Saves the display address in `~/ftc-display.conf` and installs the launcher `~/ftc-display.sh`.
- Adds the launcher to desktop autostart (`~/.config/autostart/ftc-display.desktop`).
- Reboots the Pi (unless `-NoReboot`).

**What the Pi display does every time it boots**
- Waits until the scoring system answers, so it never gets stuck on an error page.
- Opens `http://<scoring system>/event/<event code>/display` full screen in Chromium kiosk mode
  (no address bar, tabs or pop-ups).
- Plays the display's sounds without anyone clicking first.
- Reopens the display a couple of seconds after Chromium closes or crashes.
- Skips Chromium's "restore pages?" prompt after a power cut.
- Writes what it's doing to `~/ftc-display.log`.

Run the setup again to change a Pi's event or scoring IP; it only updates `~/ftc-display.conf` and the
launcher. To stop the kiosk on a Pi, delete `~/.config/autostart/ftc-display.desktop` and reboot.

If SSH refuses to connect after a Pi has been re-imaged, run `ssh-keygen -R <pi hostname>` and try again.

## Thanks
Thank you to [obs.vens.co](https://obs.vens.co) for the inspiration.

## AI disclaimer
Much of this project, including its code, scripts and this README, was written with the help of an AI
assistant (Claude) and may contain mistakes. Review it and try it out before relying on it at your
event. It comes with no warranty (see LICENSE).
