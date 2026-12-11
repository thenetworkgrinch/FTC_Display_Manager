"""Listens to FTC Live and switches OBS scenes:
- match loads/starts in an event  -> that event's scene
- video shown on the primary event's audience display -> Primary Audience Display scene

While a match is running, the scene is locked to that match. Nothing else can
switch OBS until the match ends (timer runs out) or is aborted.
"""
import asyncio
import json
import time

import obsws_python as obs
import websockets

from common import load_config

cfg = load_config()


def log(msg):
    print(f"{time.strftime('%H:%M:%S')}  {msg}", flush=True)


# ---------------------------------------------------------------- OBS
# Scene changes are queued and retried until OBS accepts them, so a dropped
# OBS connection never loses a switch.

_obs = None
_wanted = None
_wake = None  # asyncio.Event, created in main()


def _apply(scene):
    """Runs in a worker thread. Returns True once OBS shows `scene`."""
    global _obs
    try:
        if _obs is None:
            _obs = obs.ReqClient(host=cfg["obs_host"], port=cfg["obs_port"],
                                 password=cfg["obs_password"], timeout=3)
        if _obs.get_current_program_scene().scene_name != scene:
            _obs.set_current_program_scene(scene)
            log(f"  -> OBS switched to '{scene}'")
        return True
    except Exception as e:
        log(f"  OBS error: {e}; retrying in 2s")
        _obs = None
        return False


async def obs_worker():
    while True:
        await _wake.wait()
        _wake.clear()
        while True:
            target = _wanted
            ok = await asyncio.to_thread(_apply, target)
            if ok and _wanted == target:
                break
            if not ok:
                await asyncio.sleep(2)


# ---------------------------------------------------------------- match lock

running = {}  # event code -> (scene, token) for matches in progress, oldest first


def active_scene():
    return next(iter(running.values()))[0] if running else None


def switch_scene(scene):
    global _wanted
    locked = active_scene()
    if locked and scene != locked:
        log(f"  (match running on '{locked}'; not switching to '{scene}')")
        return
    _wanted = scene
    _wake.set()


def match_started(code, scene):
    token = object()
    running.pop(code, None)
    running[code] = (scene, token)
    switch_scene(scene)  # ignored if another event's match is already running
    asyncio.get_running_loop().create_task(match_timer(code, token))


async def match_timer(code, token):
    await asyncio.sleep(cfg.get("match_lock_seconds", 160))
    if running.get(code, (None, None))[1] is token:
        match_ended(code, "timer done")


def match_ended(code, why):
    if code not in running:
        return
    del running[code]
    log(f"[{code}] match over ({why}); switching unlocked")
    if running:  # another event's match is still going: show it
        switch_scene(active_scene())


# ---------------------------------------------------------------- FTC Live

async def listen(label, url, handle):
    while True:
        try:
            async with websockets.connect(url, open_timeout=10,
                                          ping_interval=10, ping_timeout=10) as ws:
                log(f"[{label}] connected")
                async for raw in ws:
                    try:
                        handle(json.loads(raw))
                    except ValueError:
                        continue
                    except Exception as e:
                        log(f"[{label}] error handling message: {e}")
        except Exception as e:
            log(f"[{label}] disconnected ({type(e).__name__}: {e}); retrying in 3s")
        await asyncio.sleep(3)


post_tokens = {}  # event code -> latest message marker, so newer events cancel old timers


async def standby_later(code, token, delay):
    await asyncio.sleep(delay)
    if post_tokens.get(code) == token:
        switch_scene(cfg["standby_scene"])


def match_handler(code, scene):
    def handle(msg):
        kind = msg.get("updateType")
        p = msg.get("payload") or {}
        log(f"[{code}] {kind}  {p.get('shortName', '')}  field {p.get('field', '?')}")
        post_tokens[code] = object()
        if kind == "MATCH_START":
            match_started(code, scene)
        elif kind == "MATCH_ABORT":
            match_ended(code, "aborted")
        elif kind in cfg["switch_on"]:
            switch_scene(scene)
        delay = cfg.get("seconds_after_post_to_standby", -1)
        if kind == "MATCH_POST" and delay >= 0:
            asyncio.get_running_loop().create_task(standby_later(code, post_tokens[code], delay))
    return handle


def display_handler(code, scene):
    is_primary = code == cfg.get("primary_event") and cfg.get("primary_scene")

    def handle(msg):
        if msg.get("init"):  # replay of current state on connect; not a new command
            return
        kind = msg.get("type")
        if kind in ("MATCH_TIMING", "SCORE_UPDATE", "PIT_UPDATE"):
            return
        log(f"[{code} display] {kind}")
        if is_primary and kind in cfg.get("primary_switch_on", []):
            switch_scene(cfg["primary_scene"])
        elif kind in cfg.get("display_switch_on", []):
            switch_scene(scene)
    return handle


async def main():
    global _wake
    _wake = asyncio.Event()
    host = cfg["ftc_host"]
    log(f"FTC Live: {host}   OBS: {cfg['obs_host']}:{cfg['obs_port']}")
    tasks = [obs_worker()]
    for code, scene in cfg["events"].items():
        log(f"  {code} -> '{scene}'")
        tasks.append(listen(code, f"ws://{host}/api/v2/stream/?code={code}", match_handler(code, scene)))
        tasks.append(listen(f"{code} display", f"ws://{host}/stream/display/command/?code={code}",
                            display_handler(code, scene)))
    pe = cfg.get("primary_event")
    if pe and cfg.get("primary_scene"):
        log(f"  videos on {pe} display -> '{cfg['primary_scene']}'")
    log(f"  scene locked for {cfg.get('match_lock_seconds', 160)}s after each match start")
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
