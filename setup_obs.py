"""One-time OBS setup: creates a scene per FTC event (with that event's
audience display), a Primary Audience Display scene and a Standby scene.
Safe to run again; it updates existing sources instead of duplicating them."""
import obsws_python as obs
from common import load_config

cfg = load_config()
cl = obs.ReqClient(host=cfg["obs_host"], port=cfg["obs_port"], password=cfg["obs_password"])

W, H = 1920, 1080

DISPLAY_PARAMS = (
    "type=audience&bindToField=all&scoringBarLocation=bottom"
    "&allianceOrientation=standard&mute=false&muteRandomizationResults=false"
    "&fieldStyleTimer=false&overlay=false&overlayColor=transparent"
    "&allianceSelectionStyle=classic&awardsStyle=overlay"
    "&dualDivisionRankingStyle=sideBySide&rankingsFontSize=larger"
    "&showMeetRankings=false&rankingsAllTeams=true"
)

cl.set_video_settings(numerator=30, denominator=1, base_width=W, base_height=H,
                      out_width=W, out_height=H)

scenes = {s["sceneName"] for s in cl.get_scene_list().scenes}
inputs = {i["inputName"] for i in cl.get_input_list().inputs}
kinds = cl.get_input_kind_list(False).input_kinds
text_kind = next((k for k in kinds if k.startswith("text_gdiplus")), None)


def ensure_scene(name):
    if name not in scenes:
        cl.create_scene(name)
        scenes.add(name)
        print(f"Created scene: {name}")


def ensure_input(scene, name, kind, settings):
    if name in inputs:
        cl.set_input_settings(name, settings, True)
        print(f"  Updated source: {name}")
    else:
        cl.create_input(scene, name, kind, settings, True)
        inputs.add(name)
        print(f"  Created source: {name}")


# One scene per event, each showing that event's audience display
for code, scene in cfg["events"].items():
    ensure_scene(scene)
    url = f"http://{cfg['ftc_host']}/event/{code}/display/?{DISPLAY_PARAMS}"
    ensure_input(scene, f"{scene} - Audience Display", "browser_source", {
        "url": url, "width": W, "height": H, "fps": 30,
        "reroute_audio": True, "restart_when_active": False, "shutdown": False,
    })
    print(f"  {url}")

# Primary Audience Display: same display source as the primary event's scene
# (shared, so there's only one browser and one copy of the audio)
primary = cfg.get("primary_scene")
if primary:
    ensure_scene(primary)
    src = f"{cfg['events'][cfg['primary_event']]} - Audience Display"
    names = {i["sourceName"] for i in cl.get_scene_item_list(primary).scene_items}
    if src not in names:
        cl.create_scene_item(primary, src, True)
        print(f"  Added source: {src}")

# Standby scene
standby = cfg.get("standby_scene") or "Standby"
ensure_scene(standby)
ensure_input(standby, "Standby Background", "color_source_v3",
             {"color": 0xFF1E1E1E, "width": W, "height": H})
if text_kind:
    ensure_input(standby, "Standby Text", text_kind, {
        "text": "Matches will resume shortly",
        "font": {"face": "Arial", "size": 96, "style": "Bold"},
        "align": "center", "valign": "center",
        "extents": True, "extents_cx": W, "extents_cy": H,
    })

# Remove the empty default "Scene" that a fresh OBS install has
if "Scene" in scenes and "Scene" not in cfg["events"].values():
    items = cl.get_scene_item_list("Scene").scene_items
    if not items:
        cl.set_current_program_scene(standby)
        cl.remove_scene("Scene")
        print("Removed empty default scene")

cl.set_current_program_scene(standby)
print("\nOBS setup complete.")
