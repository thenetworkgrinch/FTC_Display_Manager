import json
import os
import pathlib

HERE = pathlib.Path(__file__).parent


def load_config():
    cfg = json.loads((HERE / "config.json").read_text())
    # "auto" = read the password from this computer's OBS WebSocket settings
    if cfg.get("obs_password") == "auto":
        f = pathlib.Path(os.environ["APPDATA"]) / "obs-studio/plugin_config/obs-websocket/config.json"
        cfg["obs_password"] = json.loads(f.read_text())["server_password"]
    return cfg
