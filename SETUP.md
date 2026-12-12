# Setup: start to finish

This walks through setting up everything for an event: the computer that runs OBS and the switcher, and the
Raspberry Pi field displays. For what each part does once it's running, see the [README](README.md).

## What you need
- **The scoring system** (FTC Live) running, and its IP address on the scoring network.
- **A Windows computer** on the scoring network for OBS and the switcher.
- **Raspberry Pis** (optional), one per field display, each with a screen, power and a network
  connection to the scoring network. We recommend the **Raspberry Pi 400**: the keyboard is built in, so
  you have one at hand at the field if something needs fixing, and it has an Ethernet port for a wired
  connection to the scoring network. It connects to the screen with a micro-HDMI to HDMI cable.

## 1. Get the files
On the Windows computer, clone the repository with `--recursive`, so you also get the `display_pi` folder
(the Raspberry Pi setup, which lives in its own repository,
[FTC_Pi_setup](https://github.com/thenetworkgrinch/FTC_Pi_setup)):
```
git clone --recursive https://github.com/thenetworkgrinch/FTC_Display_Manager.git
```
If you already cloned without `--recursive` and `display_pi` is empty, run this in the folder:
```
git submodule update --init
```
You can also download it from GitHub (**Code → Download ZIP**) and extract it, for example to your Desktop.
The ZIP leaves `display_pi` empty: download [FTC_Pi_setup](https://github.com/thenetworkgrinch/FTC_Pi_setup)
the same way and extract its files into `display_pi`.

Only need the Pi displays, without OBS and the switcher? Just use
[FTC_Pi_setup](https://github.com/thenetworkgrinch/FTC_Pi_setup); its README covers everything.

## 2. Install OBS and Python
1. Install **OBS Studio** from [obsproject.com](https://obsproject.com) to its default folder
   (`C:\Program Files\obs-studio`).
2. Open OBS once, finish or cancel the first-run wizard, then close it. This creates the settings the
   setup needs.
3. Install **Python 3** from [python.org](https://www.python.org/downloads/). On the first screen of the
   installer, tick **Add python.exe to PATH**.

## 3. Find the scoring system's IP and event codes
1. Get the scoring system's IP from the scorekeeper (for example `192.168.6.198`). The scoring system's
   web page is at `http://<that IP>/`.
2. Open `http://<that IP>/api/v1/events/` in a browser. It lists the event codes, such as
   `{"eventCodes":["ustxcehcm2","ustxcensm2"]}`.

## 4. Fill in config.json
Open `config.json` in a text editor and set:
- `events`: each event code and the name to use for its OBS scene, for example:
  ```json
  "events": {
    "ustxcehcm2": "Hill Country",
    "ustxcensm2": "North San Antonio"
  },
  ```
- `primary_event`: the event code whose display is used for the **Primary Audience Display** scene.

You don't need to type the scoring system's IP here (`ftc_host`); the setup in the next step asks for it
and saves it. The other settings can stay as they are; most can be changed later on the control panel.

## 5. Set up this computer
Double-click **Setup This Computer.bat**. It:
1. Asks for the **scoring system IP** (press Enter to keep the one in `config.json`) and saves it there.
2. Installs the Python packages the switcher needs.
3. Turns on OBS's WebSocket server, restarting OBS if needed, and starts OBS.
4. Checks it can reach FTC Live and warns you if `config.json` lists event codes FTC Live doesn't have.
5. Opens Windows Firewall for the control panel, and, if FTC Live runs on this same computer (the
   scoring system IP is one of its own addresses), for FTC Live's web server (port 80) too, so the Pi
   displays and other devices can reach it. Windows asks for administrator rights once; say **Yes**.
6. Builds the OBS scenes: one per event (showing that event's audience display), **Primary Audience
   Display**, and **Standby**.

To skip the IP question, run it from PowerShell in this folder instead:
```
.\setup_computer.ps1 -ScoringIp 192.168.6.198
```
It's safe to run again at any time; it updates what's there instead of duplicating it.

## 6. Start the switcher
1. Double-click **Start Switcher.bat**. It connects to OBS and FTC Live and opens the control panel in
   your browser. Leave its window open while the event runs.
2. The control panel is at `http://localhost:8080/` on this computer, and at
   `http://<this computer's IP>:8080/` from any other device on the scoring network (the control panel
   and the switcher's window both show the address). The read-only preview is at `/preview`.
3. See the [README](README.md#web-pages) for the modes (Auto, Hold, Lunch) and what each page does.

## 7. Prepare each Raspberry Pi
Do this once per Pi, using **Raspberry Pi Imager** ([raspberrypi.com/software](https://www.raspberrypi.com/software/)):
1. Choose your Pi model (**Raspberry Pi 400**, recommended) and **Raspberry Pi OS (64-bit)**, the
   version with the desktop.
2. When it offers OS customisation, edit the settings:
   - **Hostname**: a different name for each display, such as `display1`, `display2`. If you write the
     same image to every card, the setup can rename each Pi for you instead (step 8). Then turn on
     **one new Pi at a time**, set it up and rename it, before turning on the next.
   - **Username and password**: username `ftc` (the setup's default) and a password.
   - **Wi-Fi**: only if the Pi isn't wired to the scoring network.
   - **Services**: tick **Enable SSH** and use password authentication.
3. Write the card, put it in the Pi, connect the screen and network, and power it on. Wait for the desktop
   to appear the first time.

## 8. Set up the Pi displays
1. Double-click **display_pi\Setup Display Pi.bat**. It asks for:
   - the **scoring system IP** (Enter keeps the one in `config.json`),
   - the Pis' **username** (Enter for `ftc`),
   - the first Pi's **hostname or IP** (e.g. `display2`),
   - a **new hostname** for it, such as `display4` (press Enter to keep its name),
   - its **event code** (the codes from `config.json` are listed),
   - its **password**.
2. It sets up that Pi, renames it if you gave a new name, and reboots it. About a minute after the desktop
   appears, the Pi shows the event's display full screen. From then on, use its new name.
3. It then asks **Set up another Pi?** Answer `y`, then give the next Pi's hostname or IP, its new hostname
   (Enter to keep), its event code (Enter keeps the last one), and whether its password differs from the
   last Pi's. Repeat for every Pi; press Enter when done.
4. Check the summary at the end. Run the setup again for any Pi marked **FAILED**.

Or set up several Pis in one command, from PowerShell in this folder. Pis listed together share the
event code and password:
```
.\display_pi\setup_display_pi.ps1 -PiHost display1,display2 -ScoringIp 192.168.6.198 -EventCode ustxcensm2
```
Add `-User <name>` if the Pis' username isn't `ftc`. To rename a Pi in the same command, give one
`-PiHost` and `-NewHostname`:
```
.\display_pi\setup_display_pi.ps1 -PiHost display2 -NewHostname display4 -ScoringIp 192.168.6.198 -EventCode ustxcehcm2
```
More detail (what it changes on the Pi, troubleshooting) is in the
[FTC_Pi_setup README](https://github.com/thenetworkgrinch/FTC_Pi_setup#readme).

## 9. Check everything
- [ ] The control panel shows OBS and FTC Live as connected.
- [ ] Each event's OBS scene shows that event's audience display.
- [ ] Loading or starting a match in FTC Live switches OBS to that event's scene (in **Auto** mode).
- [ ] Each Pi shows its event's display full screen, and still does after you unplug it and plug it back in.

## If the scoring system's IP changes
Follow [Changing the scoring system IP](README.md#changing-the-scoring-system-ip) in the README: run
the computer setup with the new IP, restart the switcher, and run the Pi setup again for each Pi.

## Troubleshooting
- **"Python was not found; run without arguments to install from the Microsoft Store"**: Python isn't
  installed, and Windows' Store shortcut is answering instead. Install Python (step 2). If it still
  happens, turn off the `python.exe` and `python3.exe` entries in **Settings → Apps → Advanced app
  settings → App execution aliases**.
- **"Open OBS once … then run this again"**: open and close OBS once (step 2), then run the setup again.
- **"Can't reach FTC Live"**: check this computer is on the scoring network and the IP is right; open
  `http://<scoring IP>/` in a browser to test.
- **Other devices can't open the control panel**: run **Setup This Computer.bat** again and say **Yes**
  to the administrator prompt, so it can add the firewall rule.
- **A Pi fails to set up**: check it's powered on and on the network, and the hostname and password are
  right. If the Pi was re-imaged, run `ssh-keygen -R <pi hostname>` and try again.
- **A Pi shows the desktop but no display**: it waits until the scoring system answers. Check its log
  with `ssh ftc@<pi hostname> cat ~/ftc-display.log`; if it keeps saying `waiting for <scoring IP>`:
  - Check the Pi and the scoring computer are on the same network (the Pi's IP should start the same way).
  - **Check the firewall on the scoring computer.** If Windows marks its network as **Public**, Windows
    Firewall blocks other devices from FTC Live unless port 80 is allowed. On the scoring computer, run
    **Setup This Computer.bat** (when it also runs the switcher), or add the rule yourself in an
    administrator PowerShell:
    ```
    New-NetFirewallRule -DisplayName "FTC Live web server (TCP 80)" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow -Profile Any
    ```
    The Pis open their displays within a few seconds once they can reach it; nothing needs rerunning.
