import json
import os
import pathlib

HERE = pathlib.Path(__file__).parent
CONFIG = HERE / "config.json"


def load_config():
    cfg = json.loads(CONFIG.read_text())
    # "auto" = read the password from this computer's OBS WebSocket settings
    if cfg.get("obs_password") == "auto":
        f = pathlib.Path(os.environ["APPDATA"]) / "obs-studio/plugin_config/obs-websocket/config.json"
        cfg["obs_password"] = json.loads(f.read_text())["server_password"]
    return cfg


def save_config(updates):
    """Write the given keys into config.json, leaving every other key
    (and "obs_password": "auto") as it is in the file."""
    raw = json.loads(CONFIG.read_text())
    raw.update(updates)
    tmp = CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(raw, indent=2) + "\n")
    tmp.replace(CONFIG)
