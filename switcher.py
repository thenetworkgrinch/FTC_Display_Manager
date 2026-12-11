"""Listens to FTC Live and switches OBS scenes, with a web control panel.

- match loads/starts in an event  -> that event's scene
- video shown on the primary event's audience display -> Primary Audience Display scene
- while a match is running, the scene is locked to that match until the timer
  runs out or the match is aborted (a manual switch from the web page releases it)

Modes (set from the web page):
  auto   triggers from FTC Live switch scenes
  hold   nothing switches automatically; only the web page buttons do
  lunch  rotates between each event's FTC Live display (where the scorekeeper shows
         "Ranks and Results") every lunch_rotate_seconds; goes back to auto when
         matches resume

In auto, when every event's display is on Inspection Status (rotate_views), OBS
alternates between them every rotate_views_seconds; when only one is, it shows that one.

Web pages (http://<this computer>:<web_port>/):
  /                control panel
  /preview         read-only view of what OBS is showing and every scene
These pages are for the operator only; nothing the switcher makes goes on air.
"""
import asyncio
import base64
import json
import logging
import mimetypes
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from collections import deque

import obsws_python as obs
import websockets
from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from common import HERE, load_config, save_config

cfg = load_config()
WEB = HERE / "web"
# obsws-python and websocket-client print a traceback for every failed OBS
# connection attempt; the switcher reports the outage itself, once.
for _name in ("obsws_python", "websocket"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)
loop = None  # the asyncio loop, for logging from worker threads

# Trigger lists the web page can edit, and the settings it can change
TRIGGER_LISTS = ("switch_on", "display_switch_on", "primary_switch_on", "lunch_resume_on", "rotate_views")
SETTINGS = {  # key -> (type, default)
    "match_lock_seconds": (int, 160),
    "seconds_after_post_to_standby": (int, -1),
    "lunch_rotate_seconds": (int, 180),
    "rotate_views_seconds": (int, 180),
}
for _k, (_t, _d) in SETTINGS.items():
    cfg.setdefault(_k, _d)
cfg.setdefault("lunch_resume_on", ["SHOW_MATCH", "MATCH_START"])
cfg.setdefault("rotate_views", ["SHOW_INSPECTION_STATUS"])

# Types always offered in the trigger table, even before FTC Live has sent them
KNOWN_MATCH = ["MATCH_LOAD", "MATCH_START", "MATCH_ABORT", "MATCH_COMMIT", "MATCH_POST"]
KNOWN_DISPLAY = ["SHOW_SETUP", "SHOW_PREVIEW", "SHOW_MATCH", "START_MATCH", "SHOW_RESULTS",
                 "SHOW_RANKINGS", "SHOW_INSPECTION_STATUS", "SHOW_VIDEO", "PLAY_VIDEO"]

state = {
    "mode": "auto",
    "phase": None,
    "rotation": None,       # {"label", "next", "at"} while alternating scenes
    "program": None,   # scene OBS is showing
    "wanted": None,    # scene the switcher is asking OBS for
    "reason": "",      # why we last switched
    "since": time.time(),
    "obs_ok": False,
    "obs_error": "",
    "scenes": [],      # OBS scenes, in OBS's order
}
conn = {}       # "code/match" or "code/display" -> connected?
now = {code: {"match": None, "display": None} for code in cfg["events"]}
seen = {"match": {}, "display": {}}  # message type -> last time seen
history = deque(maxlen=400)
clients = set()


# ---------------------------------------------------------------- feedback

def log(msg, kind="info"):
    entry = {"at": time.time(), "msg": msg, "kind": kind}
    print(f"{time.strftime('%H:%M:%S')}  {msg}", flush=True)
    history.append(entry)
    if loop:
        loop.call_soon_threadsafe(_send_all, {"t": "log", "entry": entry})


def _send_all(msg):
    data = json.dumps(msg)
    for ws in list(clients):
        asyncio.ensure_future(_send(ws, data))


async def _send(ws, data):
    try:
        await ws.send(data)
    except Exception:
        clients.discard(ws)


_dirty = None  # asyncio.Event: state changed, send a snapshot


def changed():
    if loop:
        loop.call_soon_threadsafe(_dirty.set)


async def state_pusher():
    while True:
        await _dirty.wait()
        _dirty.clear()
        _send_all(snapshot())
        await asyncio.sleep(0.1)  # coalesce bursts


def snapshot():
    return {
        "t": "state",
        "server_time": time.time(),
        **state,
        "locks": [{"code": c, "name": cfg["events"].get(c, c), "scene": s, "ends_at": end, "match": m}
                  for c, (s, _tok, end, m) in running.items()],
        "events": [{
            "code": code, "name": scene, "scene": scene,
            "match_conn": conn.get(f"{code}/match", False),
            "display_conn": conn.get(f"{code}/display", False),
            "last_match": now[code]["match"], "last_display": now[code]["display"],
        } for code, scene in cfg["events"].items()],
        "primary_event": cfg.get("primary_event"),
        "primary_scene": cfg.get("primary_scene"),
        "standby_scene": cfg.get("standby_scene"),
        "triggers": {k: cfg.get(k, []) for k in TRIGGER_LISTS},
        "known": {"match": KNOWN_MATCH, "display": KNOWN_DISPLAY},
        "seen": seen,
        "settings": {k: cfg[k] for k in SETTINGS},
        "ftc_host": cfg["ftc_host"],
        "lan": [f"http://{ip}:{cfg.get('web_port', 8080)}" for ip in LAN],
    }


# ---------------------------------------------------------------- OBS
# One shared OBS connection, used from worker threads under a lock.
# Scene changes are queued and retried until OBS accepts them, so a dropped
# OBS connection never loses a switch.

_obs = None
_obs_lock = threading.Lock()


def obs_call(fn):
    global _obs
    with _obs_lock:
        try:
            if _obs is None:
                _obs = obs.ReqClient(host=cfg["obs_host"], port=cfg["obs_port"],
                                     password=cfg["obs_password"], timeout=3)
            return fn(_obs)
        except obs.error.OBSSDKRequestError:
            raise  # OBS answered; the connection is fine
        except Exception:
            _obs = None
            raise


def obs_status(ok, err=""):
    if ok != state["obs_ok"]:
        log("OBS connected" if ok else f"OBS disconnected: {err}", "ok" if ok else "error")
    state["obs_ok"], state["obs_error"] = ok, "" if ok else str(err)
    changed()


_wake = None  # asyncio.Event


def _apply(cl, scene):
    if cl.get_current_program_scene().scene_name != scene:
        cl.set_current_program_scene(scene)
        return True
    return False


async def obs_worker():
    while True:
        await _wake.wait()
        _wake.clear()
        while state["wanted"]:
            target = state["wanted"]
            try:
                if await asyncio.to_thread(obs_call, lambda c: _apply(c, target)):
                    log(f"OBS -> '{target}'", "switch")
                state["program"] = target
                obs_status(True)
            except obs.error.OBSSDKRequestError as e:
                log(f"OBS refused to show '{target}': {e}", "error")
                if state["wanted"] == target:
                    state["wanted"] = state["program"]
                changed()
                break
            except Exception as e:
                obs_status(False, e)
                await asyncio.sleep(2)
                continue
            if state["wanted"] == target:
                break


async def obs_monitor():
    """Keeps the scene list and the on-air scene up to date, and notices
    when someone switches scenes in OBS itself."""
    while True:
        try:
            r = await asyncio.to_thread(obs_call, lambda c: c.get_scene_list())
            # configured scenes first (events, primary, standby), then the rest in OBS's order
            names = [x["sceneName"] for x in sorted(r.scenes, key=lambda x: x["sceneIndex"])]
            mine = [n for n in [*cfg["events"].values(), cfg.get("primary_scene"), cfg.get("standby_scene")]
                    if n in names]
            scenes = list(dict.fromkeys(mine + names))
            prog = r.current_program_scene_name
            obs_status(True)
            if scenes != state["scenes"]:
                state["scenes"] = scenes
                changed()
            if prog != state["program"]:
                state["program"] = prog
                if state["wanted"] is None:
                    log(f"OBS is showing '{prog}'")
                    state["wanted"] = prog
                elif prog != state["wanted"]:
                    log(f"OBS switched to '{prog}' from OBS itself", "warn")
                    state["wanted"], state["reason"], state["since"] = prog, "changed in OBS", time.time()
                changed()
        except Exception as e:
            obs_status(False, e)
        await asyncio.sleep(1)


# Screenshots for the web previews: only taken while a page is asking for them
shots = {}       # scene name -> jpeg bytes
shot_time = {}   # scene name -> when taken
shot_want = {}   # scene name (or "") -> when last requested; "" = program


def _grab(cl, name, w, h):
    data = cl.get_source_screenshot(name, "jpg", w, h, 70).image_data
    return base64.b64decode(data.split(",", 1)[1])


async def screenshot_worker():
    while True:
        await asyncio.sleep(0.25)
        if not state["obs_ok"]:
            continue
        t = time.time()
        wanted = {n for n, at in shot_want.items() if t - at < 5}
        jobs = []
        prog = state["program"]
        if "" in wanted and prog and t - shot_time.get(prog, 0) > 0.5:
            jobs.append((prog, 960, 540))
        else:
            stale = [n for n in wanted if n and n in state["scenes"] and t - shot_time.get(n, 0) > 3]
            if stale:
                jobs.append((min(stale, key=lambda n: shot_time.get(n, 0)), 480, 270))
        for name, w, h in jobs:
            try:
                shots[name] = await asyncio.to_thread(obs_call, lambda c: _grab(c, name, w, h))
            except Exception:
                pass
            shot_time[name] = time.time()


# ---------------------------------------------------------------- switching

running = {}  # event code -> (scene, token, ends_at, match name), oldest first


def active_scene():
    return next(iter(running.values()))[0] if running else None


def switch_scene(scene, reason, manual=False):
    """Ask OBS for `scene`. Automatic switches respect the match lock;
    manual ones (from the web page) release it."""
    locked = active_scene()
    if locked and scene != locked:
        if not manual:
            log(f"  (match running on '{locked}'; not switching to '{scene}')", "muted")
            return
        log(f"Match lock on '{locked}' released by manual switch", "warn")
        running.clear()
    if scene != state["wanted"]:
        log(f"Switch to '{scene}': {reason}", "switch")
    state["wanted"], state["reason"], state["since"] = scene, reason, time.time()
    changed()
    _wake.set()


def trigger(scene, reason, kind):
    """An automatic switch caused by FTC Live; obeys the mode."""
    if state["mode"] == "lunch":
        if kind not in cfg.get("lunch_resume_on", []):
            return
        set_mode("auto", f"{kind}: lunch over")
    if state["mode"] != "auto":
        log(f"  (holding; not switching to '{scene}' for {kind})", "muted")
        return
    switch_scene(scene, reason)


def lunch_scenes():
    """Scenes to rotate through at lunch: each event's display, in config order."""
    return [s for s in cfg["events"].values() if s in state["scenes"]] or \
        [s for s in [cfg.get("primary_scene")] if s]


def display_scene(code, kind):
    """The scene a display command on event `code` switches to, or None."""
    if code == cfg.get("primary_event") and cfg.get("primary_scene") and kind in cfg.get("primary_switch_on", []):
        return cfg["primary_scene"]
    if kind in cfg.get("display_switch_on", []):
        return cfg["events"][code]
    return None


def shared_view_scenes():
    """Scenes of the events whose display is on a "rotate_views" view (e.g.
    Inspection Status), in config order."""
    out = []
    for code in cfg["events"]:
        d = now[code]["display"]
        if d and d["type"] in cfg.get("rotate_views", []):
            sc = display_scene(code, d["type"]) or cfg["events"][code]
            if sc not in out:
                out.append(sc)
    return out


# ---------------------------------------------------------------- rotation
# One rotation at a time: "lunch" (every event's display) or "views" (the
# displays that are all on e.g. Inspection Status).

ROTATIONS = {
    "lunch": ("Lunch", lunch_scenes, "lunch_rotate_seconds", True),
    "views": ("Inspection status", shared_view_scenes, "rotate_views_seconds", False),
}
_rot = {"kind": None, "token": None}


def next_in(scenes):
    if state["wanted"] in scenes:
        return scenes[(scenes.index(state["wanted"]) + 1) % len(scenes)]
    return scenes[0] if scenes else None


def start_rotation(kind):
    if _rot["kind"] == kind:
        return
    stop_rotation()
    _rot["kind"], _rot["token"] = kind, object()
    asyncio.get_running_loop().create_task(_rotation(kind, _rot["token"]))


def stop_rotation(kind=None):
    if _rot["kind"] is None or (kind and _rot["kind"] != kind):
        return
    _rot["kind"] = _rot["token"] = None
    state["rotation"] = None
    changed()


async def _rotation(kind, token):
    """Put the next scene on air every <seconds_key> seconds (re-read each
    time, so a change on the web page applies right away)."""
    label, scenes_fn, seconds_key, manual = ROTATIONS[kind]
    alive = lambda: _rot["token"] is token
    while alive():
        secs, scenes = cfg[seconds_key], scenes_fn()
        if secs <= 0 or len(scenes) < 2:
            state["rotation"] = None
            changed()
            await asyncio.sleep(2)
            continue
        end = time.time() + secs
        state["rotation"] = {"label": label, "next": next_in(scenes), "at": end}
        changed()
        while alive() and time.time() < end and cfg[seconds_key] == secs:
            await asyncio.sleep(0.5)
            nxt = next_in(scenes_fn())  # keep "next" right after a manual switch
            if alive() and state["rotation"] and nxt != state["rotation"]["next"]:
                state["rotation"]["next"] = nxt
                changed()
        if alive() and time.time() >= end:
            nxt = next_in(scenes_fn())
            if nxt:
                switch_scene(nxt, f"{label.lower()}: alternating events", manual=manual)


def check_shared_views(code=None, kind=None):
    """After a display command: if two or more displays are on Inspection
    Status (rotate_views), alternate between them; if just one is, show it
    (unless the command that just came in switched somewhere itself)."""
    if state["mode"] != "auto":
        stop_rotation("views")
        return
    scenes = shared_view_scenes()
    if len(scenes) >= 2:
        if _rot["kind"] != "views":
            log(f"Displays all on {', '.join(cfg.get('rotate_views', []))}: "
                f"alternating {' / '.join(scenes)} every {cfg['rotate_views_seconds']}s", "mode")
        start_rotation("views")
        return
    stop_rotation("views")
    if len(scenes) == 1 and kind is not None and display_scene(code, kind) is None \
            and state["wanted"] != scenes[0]:
        trigger(scenes[0], "only display still on inspection status", "SHARED_VIEW")


def set_mode(mode, why):
    if mode not in ("auto", "hold", "lunch"):
        return
    state["mode"] = mode
    stop_rotation()
    log(f"Mode: {mode.upper()} ({why})", "mode")
    if mode == "lunch":
        scenes = lunch_scenes()
        if scenes:
            first = state["wanted"] if state["wanted"] in scenes else scenes[0]
            switch_scene(first, "lunch", manual=True)
        start_rotation("lunch")
    elif mode == "auto":
        if running:
            switch_scene(active_scene(), "match in progress")
        else:
            check_shared_views()
    changed()


def match_started(code, scene, match):
    token = object()
    running.pop(code, None)
    running[code] = (scene, token, time.time() + cfg["match_lock_seconds"], match)
    changed()
    if "MATCH_START" in cfg.get("switch_on", []):
        trigger(scene, f"{match} started in {scene}", "MATCH_START")
    elif state["mode"] == "lunch" and "MATCH_START" in cfg.get("lunch_resume_on", []):
        set_mode("auto", "MATCH_START: lunch over")
    asyncio.get_running_loop().create_task(match_timer(code, token))


async def match_timer(code, token):
    await asyncio.sleep(cfg["match_lock_seconds"])
    if code in running and running[code][1] is token:
        match_ended(code, "timer done")


def match_ended(code, why):
    if code not in running:
        return
    del running[code]
    log(f"[{code}] match over ({why}); switching unlocked")
    changed()
    if running and state["mode"] == "auto":  # another event's match is still going: show it
        switch_scene(active_scene(), "other event's match still running")


# ---------------------------------------------------------------- FTC Live

async def listen(key, label, url, handle):
    while True:
        try:
            async with websockets.connect(url, open_timeout=10,
                                          ping_interval=10, ping_timeout=10) as ws:
                conn[key] = True
                changed()
                log(f"[{label}] connected", "ok")
                async for raw in ws:
                    try:
                        handle(json.loads(raw))
                    except ValueError:
                        continue
                    except Exception as e:
                        log(f"[{label}] error handling message: {e}", "error")
        except Exception as e:
            if conn.get(key, True):
                log(f"[{label}] disconnected ({type(e).__name__}: {e}); retrying every 3s", "error")
        conn[key] = False
        changed()
        await asyncio.sleep(3)


post_tokens = {}  # event code -> latest message marker, so newer events cancel old timers


async def standby_later(code, token, delay):
    await asyncio.sleep(delay)
    if post_tokens.get(code) == token:
        trigger(cfg["standby_scene"], f"{delay}s after results posted", "STANDBY")


def match_handler(code, scene):
    def handle(msg):
        kind = msg.get("updateType")
        p = msg.get("payload") or {}
        match = p.get("shortName", "")
        log(f"[{code}] {kind}  {match}  field {p.get('field', '?')}", "ftc")
        seen["match"][kind] = time.time()
        now[code]["match"] = {"type": kind, "match": match, "at": time.time()}
        post_tokens[code] = object()
        changed()
        if kind == "MATCH_START":
            match_started(code, scene, match)
        elif kind == "MATCH_ABORT":
            match_ended(code, "aborted")
        elif kind in cfg.get("switch_on", []):
            trigger(scene, f"{kind} {match} in {scene}", kind)
        elif state["mode"] == "lunch" and kind in cfg.get("lunch_resume_on", []):
            set_mode("auto", f"{kind}: lunch over")
        delay = cfg.get("seconds_after_post_to_standby", -1)
        if kind == "MATCH_POST" and delay >= 0:
            asyncio.get_running_loop().create_task(standby_later(code, post_tokens[code], delay))
    return handle


def display_handler(code, scene):
    def handle(msg):
        if msg.get("init"):  # replay of current state on connect; not a new command
            return
        kind = msg.get("type")
        if kind in ("MATCH_TIMING", "SCORE_UPDATE", "PIT_UPDATE", "TIMEOUT_UPDATE"):  # data, not a new view
            return
        log(f"[{code} display] {kind}", "ftc")
        seen["display"][kind] = time.time()
        now[code]["display"] = {"type": kind, "at": time.time()}
        changed()
        target = display_scene(code, kind)
        if target:
            trigger(target, f"{kind} on {scene} display", kind)
        elif state["mode"] == "lunch" and kind in cfg.get("lunch_resume_on", []):
            set_mode("auto", f"{kind}: lunch over")
        check_shared_views(code, kind)
    return handle


# ---------------------------------------------------------------- web server

PAGES = {"/": "index.html", "/preview": "preview.html"}


def respond(status, body, ctype="text/plain; charset=utf-8"):
    if isinstance(body, str):
        body = body.encode()
    reason = {200: "OK", 400: "Bad Request", 404: "Not Found", 503: "Service Unavailable"}.get(status, "")
    return Response(status, reason, Headers([
        ("Content-Type", ctype), ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"), ("Connection", "close"),
    ]), body)


async def http(connection, request):
    path, _, qs = request.path.partition("?")
    q = {k: v[0] for k, v in urllib.parse.parse_qs(qs).items()}
    if path == "/ws":
        return None  # WebSocket for the control panel
    if path == "/shot":
        name = q.get("scene", "")
        shot_want[name] = time.time()
        img = shots.get(name or state["program"] or "")
        return respond(200, img, "image/jpeg") if img else respond(503, "no preview yet")
    name = PAGES.get(path, path.lstrip("/"))
    files = {f.name: f for f in WEB.iterdir()}  # only files in web/, no ../
    if name in files:
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        return respond(200, files[name].read_bytes(), ctype)
    return respond(404, "not found")


async def panel(ws):
    clients.add(ws)
    try:
        await ws.send(json.dumps(snapshot()))
        await ws.send(json.dumps({"t": "history", "entries": list(history)}))
        async for raw in ws:
            try:
                handle_action(json.loads(raw))
            except Exception as e:
                log(f"Bad request from web page: {e}", "error")
    except websockets.ConnectionClosed:
        pass  # tab closed or network dropped
    finally:
        clients.discard(ws)


def handle_action(m):
    a = m.get("a")
    if a == "scene":
        if m["scene"] not in state["scenes"]:
            raise ValueError(f"no OBS scene '{m['scene']}'")
        switch_scene(m["scene"], "manual switch from web page", manual=True)
    elif a == "mode":
        set_mode(m["mode"], "set from web page")
    elif a == "phase":
        state["phase"] = m.get("id")
        log(f"Event phase: {m.get('label', m.get('id'))}", "mode")
        if m.get("mode"):
            set_mode(m["mode"], "phase")
        if m.get("scene") in state["scenes"]:
            switch_scene(m["scene"], f"phase: {m.get('label', '')}", manual=True)
        changed()
    elif a == "release":
        if running:
            running.clear()
            log("Match lock released from web page", "warn")
            changed()
    elif a == "trigger":
        lst, kind = m["list"], str(m["type"])
        if lst not in TRIGGER_LISTS:
            raise ValueError(f"unknown list {lst}")
        cur = [k for k in cfg.get(lst, []) if k != kind]
        if m.get("on"):
            cur.append(kind)
        cfg[lst] = cur
        save_config({lst: cur})
        log(f"Trigger {kind} {'on' if m.get('on') else 'off'} for {lst}", "mode")
        changed()
        check_shared_views()
    elif a == "settings":
        upd = {}
        for k, v in m.get("values", {}).items():
            if k in SETTINGS:
                upd[k] = SETTINGS[k][0](v)
        cfg.update(upd)
        save_config(upd)
        log(f"Settings saved: {', '.join(f'{k}={v}' for k, v in upd.items())}", "mode")
        changed()


# ---------------------------------------------------------------- main

LAN = []


def lan_addresses():
    """This computer's IPv4 addresses, so the log can say what to type on a phone or laptop."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


async def main():
    global _wake, _dirty, loop
    loop = asyncio.get_running_loop()
    _wake, _dirty = asyncio.Event(), asyncio.Event()
    host = cfg["ftc_host"]
    port = cfg.get("web_port", 8080)
    log(f"FTC Live: {host}   OBS: {cfg['obs_host']}:{cfg['obs_port']}")
    tasks = [obs_worker(), obs_monitor(), screenshot_worker(), state_pusher()]
    for code, scene in cfg["events"].items():
        log(f"  {code} -> '{scene}'")
        tasks.append(listen(f"{code}/match", code, f"ws://{host}/api/v2/stream/?code={code}",
                            match_handler(code, scene)))
        tasks.append(listen(f"{code}/display", f"{code} display",
                            f"ws://{host}/stream/display/command/?code={code}",
                            display_handler(code, scene)))
    async with serve(panel, cfg.get("web_host", "0.0.0.0"), port, process_request=http,
                     ping_interval=20):
        log(f"Control panel: http://localhost:{port}/   Preview: http://localhost:{port}/preview")
        LAN[:] = lan_addresses()
        for ip in LAN:
            log(f"  from other devices: http://{ip}:{port}/   (preview: /preview)")
        if "--open" in sys.argv:
            webbrowser.open(f"http://localhost:{port}/")
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
