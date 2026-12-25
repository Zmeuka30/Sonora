"""Config and path helpers for Sonora."""
from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path
from typing import Any

from .equalizer import EQ_PRESETS, clamp_band

# ------------------------------------------------------------------ paths
import sys as _sys

if getattr(_sys, "frozen", False):
    # Running as PyInstaller bundle: keep each user's profile
    # (library, settings, cache) in their own folder so the app
    # can be shared with other people without carrying the author's music.
    if _sys.platform == "win32":
        _local_appdata = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        BASE_DIR = Path(_local_appdata) / "Sonora"
    elif _sys.platform == "darwin":
        BASE_DIR = Path.home() / "Library" / "Application Support" / "Sonora"
    else:
        _xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        BASE_DIR = Path(_xdg_data) / "Sonora"
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    BUNDLE_DIR = Path(getattr(_sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = BASE_DIR

CONFIG_PATH = BASE_DIR / "config.json"
LIBRARY_PATH = BASE_DIR / "library.json"
PLAYLISTS_PATH = BASE_DIR / "playlists.json"
CACHE_DIR = BASE_DIR / "cache"
AUDIO_DIR = CACHE_DIR / "audio"
THUMB_DIR = CACHE_DIR / "thumbs"
TMP_DIR = CACHE_DIR / "tmp"
LYRICS_DIR = CACHE_DIR / "lyrics"
ASSETS_DIR = BASE_DIR / "assets"
BACKGROUNDS_DIR = ASSETS_DIR / "backgrounds"
AVATARS_DIR = ASSETS_DIR / "avatars"

for _p in (AUDIO_DIR, THUMB_DIR, TMP_DIR, LYRICS_DIR, BACKGROUNDS_DIR, AVATARS_DIR):
    _p.mkdir(parents=True, exist_ok=True)

# When frozen, copy bundled default assets (icon, backgrounds, default avatars)
# into the user's profile folder if they are not there yet.
if BUNDLE_DIR != BASE_DIR:
    try:
        import shutil as _shutil
        _bundled_assets = BUNDLE_DIR / "assets"
        if _bundled_assets.exists():
            for _src in _bundled_assets.rglob("*"):
                if not _src.is_file():
                    continue
                _rel = _src.relative_to(_bundled_assets)
                if _rel.parts and _rel.parts[0] in ("avatars",):
                    continue  # never copy user avatars from the bundle
                _dst = ASSETS_DIR / _rel
                if not _dst.exists():
                    _dst.parent.mkdir(parents=True, exist_ok=True)
                    _shutil.copy2(_src, _dst)
    except Exception:
        pass

DEFAULT_CONFIG: dict[str, Any] = {
    "theme": "midnight",
    "accent": "#1DB954",
    "background": {
        "path": "",
        "dim": 55,
        "card_transparency": 0,
    },
    "profile": {
        "nickname": "Меломан",
        "avatar_path": "",
        "avatar_preset": 0,
    },
    "network": {
        "proxy_url": "",
        "auto_proxy": True,
        "download_limit_kbps": 150,
    },
    "player": {
        "volume": 70,
        "shuffle": False,
        "repeat": "off",
        "eq_preset": "off",
        "eq_bass": 0,
        "eq_mid": 0,
        "eq_treble": 0,
    },
    "window": {
        "width": 1400,
        "height": 880,
        "fullscreen": False,
    },
    "festive": {
        "holiday": True,
        "animations": True,
    },
    "history": {
        "recent": [],
        "searches": [],
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _sanitize(cfg: dict[str, Any]) -> dict[str, Any]:
    d = _deep_merge(DEFAULT_CONFIG, cfg if isinstance(cfg, dict) else {})
    # window
    win = d.setdefault("window", {})
    try:
        win["width"] = max(1120, min(7680, int(win.get("width", 1400))))
    except (TypeError, ValueError):
        win["width"] = 1400
    try:
        win["height"] = max(720, min(4320, int(win.get("height", 880))))
    except (TypeError, ValueError):
        win["height"] = 880
    win["fullscreen"] = bool(win.get("fullscreen", False))
    # player
    p = d.setdefault("player", {})
    try:
        p["volume"] = max(0, min(100, int(p.get("volume", 70))))
    except (TypeError, ValueError):
        p["volume"] = 70
    p["shuffle"] = bool(p.get("shuffle", False))
    if p.get("repeat") not in ("off", "all", "one"):
        p["repeat"] = "off"
    if p.get("eq_preset") not in EQ_PRESETS and p.get("eq_preset") != "custom":
        p["eq_preset"] = "off"
    for _eq_key in ("eq_bass", "eq_mid", "eq_treble"):
        p[_eq_key] = clamp_band(p.get(_eq_key, 0))
    # network
    net = d.setdefault("network", {})
    net["proxy_url"] = str(net.get("proxy_url") or "")
    net["auto_proxy"] = bool(net.get("auto_proxy", True))
    try:
        net["download_limit_kbps"] = max(32, min(1024, int(net.get("download_limit_kbps", 150))))
    except (TypeError, ValueError):
        net["download_limit_kbps"] = 150
    # background
    bg = d.setdefault("background", {})
    bg["path"] = str(bg.get("path") or "")
    try:
        bg["dim"] = max(0, min(90, int(bg.get("dim", 55))))
    except (TypeError, ValueError):
        bg["dim"] = 55
    try:
        bg["card_transparency"] = max(0, min(80, int(bg.get("card_transparency", 0))))
    except (TypeError, ValueError):
        bg["card_transparency"] = 0
    # profile
    prof = d.setdefault("profile", {})
    prof["nickname"] = str(prof.get("nickname") or "Меломан")[:32]
    prof["avatar_path"] = str(prof.get("avatar_path") or "")
    try:
        prof["avatar_preset"] = max(0, min(5, int(prof.get("avatar_preset", 0))))
    except (TypeError, ValueError):
        prof["avatar_preset"] = 0
    # theme/accent
    d["theme"] = str(d.get("theme") or "midnight")
    d["accent"] = str(d.get("accent") or "#1DB954")
    # новогоднее оформление и анимации
    fest = d.setdefault("festive", {})
    fest["holiday"] = bool(fest.get("holiday", True))
    fest["animations"] = bool(fest.get("animations", True))
    # недавно прослушанные треки (не больше 60, без повторов)
    hist = d.setdefault("history", {})
    raw_recent = hist.get("recent", [])
    recent: list[str] = []
    if isinstance(raw_recent, list):
        for item in raw_recent:
            tid = str(item or "").strip()
            if tid and tid not in recent:
                recent.append(tid)
            if len(recent) >= 60:
                break
    hist["recent"] = recent
    # недавние поисковые запросы (до 12, без повторов)
    raw_searches = hist.get("searches", [])
    searches: list[str] = []
    if isinstance(raw_searches, list):
        for item in raw_searches:
            q = " ".join(str(item or "").split())[:200]
            if q and q.lower() not in {s.lower() for s in searches}:
                searches.append(q)
            if len(searches) >= 12:
                break
    hist["searches"] = searches
    return d


class ConfigManager:
    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = Path(path)
        self._data: dict[str, Any] = {}
        self.load()

    def load(self) -> None:
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = {}
        self._data = _sanitize(data)
        # persist normalized structure
        try:
            self.save()
        except Exception:
            pass

    def save(self) -> None:
        self._data = _sanitize(self._data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    def snapshot(self) -> dict[str, Any]:
        # return a deep-ish copy
        return json.loads(json.dumps(self._data, ensure_ascii=False))

    def get(self, section: str, key: str | None = None, default: Any = None) -> Any:
        sec = self._data.get(section, default if key is None else {})
        if key is None:
            return sec if sec is not None else default
        if isinstance(sec, dict):
            return sec.get(key, default)
        return default

    def effective_proxy(self, *, force: bool = False) -> str:
        """Ручной прокси из настроек или автоматически найденный локальный."""
        from .proxy import effective_proxy
        return effective_proxy(self, force=force)

    def set(self, value: Any, section: str, key: str | None = None, save: bool = True) -> None:
        if key is None:
            self._data[section] = value
        else:
            if section not in self._data or not isinstance(self._data[section], dict):
                self._data[section] = {}
            self._data[section][key] = value
        if save:
            self.save()


# ------------------------------- formatting / helpers

def safe_id(value: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]", "", str(value or ""))
    return s[:64] or "track"


def audio_path(track_id: str) -> Path:
    return AUDIO_DIR / f"{safe_id(track_id)}.mp3"


def thumb_path(track_id: str) -> Path:
    return THUMB_DIR / f"{safe_id(track_id)}.jpg"


def is_cached(track_id: str) -> bool:
    p = audio_path(track_id)
    try:
        return p.is_file() and p.stat().st_size > 1024
    except Exception:
        return False


def cache_size_bytes() -> int:
    total = 0
    for p in (AUDIO_DIR, THUMB_DIR, TMP_DIR, LYRICS_DIR):
        try:
            for f in p.rglob("*"):
                if f.is_file():
                    try:
                        total += f.stat().st_size
                    except Exception:
                        pass
        except Exception:
            pass
    return total


def format_bytes(n: float | int) -> str:
    n = float(max(0, n))
    units = ["Б", "КБ", "МБ", "ГБ"]
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    if i == 0:
        return f"{int(n)} {units[i]}"
    return f"{n:.1f} {units[i]}"


def format_duration(seconds: Any) -> str:
    try:
        s = int(float(seconds or 0))
    except (TypeError, ValueError):
        s = 0
    if s < 0:
        s = 0
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    if h > 0:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


def plural_ru(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    n100 = n % 100
    if 11 <= n100 <= 19:
        return many
    n10 = n % 10
    if n10 == 1:
        return one
    if 2 <= n10 <= 4:
        return few
    return many
