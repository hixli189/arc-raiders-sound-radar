"""Ses giriş cihazı ve kalibrasyon ayarlarını dosyaya kaydeder / yükler."""
from __future__ import annotations

import json
import os

CONFIG_NAME = "sesviz_ayar.json"
KEY_DEVICE = "device"
KEY_SUPPRESS_FOOTSTEPS = "suppress_footsteps"
KEY_FOOTSTEP_RMS_PCT = "footstep_rms_pct"
KEY_DISTANCE_NEAR_PCT = "distance_near_pct"


def _config_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_NAME)


def load_calibration() -> dict:
    """Ayak sesi bastırma ve yakın/uzak kalibrasyonunu yükler."""
    try:
        with open(_config_path(), encoding="utf-8") as f:
            d = json.load(f)
        return {
            "suppress_footsteps": bool(d.get(KEY_SUPPRESS_FOOTSTEPS, False)),
            "footstep_rms_pct": max(0, min(100, float(d.get(KEY_FOOTSTEP_RMS_PCT, 50)))),
            "distance_near_pct": max(0, min(100, float(d.get(KEY_DISTANCE_NEAR_PCT, 50)))),
        }
    except Exception:
        return {"suppress_footsteps": False, "footstep_rms_pct": 50, "distance_near_pct": 50}


def save_calibration(suppress_footsteps: bool, footstep_rms_pct: float, distance_near_pct: float) -> None:
    """Kalibrasyon ayarlarını kaydeder; cihaz seçimini korur."""
    try:
        data = {}
        if os.path.isfile(_config_path()):
            with open(_config_path(), encoding="utf-8") as f:
                data = json.load(f)
        data[KEY_SUPPRESS_FOOTSTEPS] = suppress_footsteps
        data[KEY_FOOTSTEP_RMS_PCT] = max(0, min(100, footstep_rms_pct))
        data[KEY_DISTANCE_NEAR_PCT] = max(0, min(100, distance_near_pct))
        with open(_config_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def load_device() -> str | int | None:
    """Kaydedilmiş cihaz anahtarını döner (örn. 'loopback:0' veya 'sd:2'); yoksa None."""
    try:
        with open(_config_path(), encoding="utf-8") as f:
            d = json.load(f)
        v = d.get(KEY_DEVICE)
        if v is None:
            return None
        if isinstance(v, int):
            return f"sd:{v}"
        return str(v)
    except Exception:
        return None


def save_device(device_key: str | int | None) -> None:
    """Cihaz anahtarını kaydeder; diğer ayarları korur."""
    try:
        v = device_key
        if isinstance(v, int):
            v = f"sd:{v}"
        data = {}
        if os.path.isfile(_config_path()):
            with open(_config_path(), encoding="utf-8") as f:
                data = json.load(f)
        data[KEY_DEVICE] = v
        with open(_config_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass
