"""Пресеты эквалайзера и подготовка отфильтрованного аудио через ffmpeg."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

# bass / mid / treble в дБ (примерно -12..+12)
EQ_PRESETS: dict[str, dict[str, Any]] = {
    "off": {"name": "Выкл", "bass": 0, "mid": 0, "treble": 0},
    "bass": {"name": "Басы", "bass": 8, "mid": 0, "treble": 0},
    "rock": {"name": "Рок", "bass": 4, "mid": -1, "treble": 5},
    "pop": {"name": "Поп", "bass": 2, "mid": 3, "treble": 2},
    "dance": {"name": "Танцы", "bass": 6, "mid": 0, "treble": 4},
    "vocal": {"name": "Голос", "bass": -2, "mid": 5, "treble": 2},
    "soft": {"name": "Мягкий", "bass": 2, "mid": 0, "treble": -2},
}
EQ_ORDER = ["off", "bass", "rock", "pop", "dance", "vocal", "soft"]

MIN_BAND = -12
MAX_BAND = 12


def clamp_band(value: Any) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        v = 0
    return max(MIN_BAND, min(MAX_BAND, v))


def make_filter(bass: Any, mid: Any, treble: Any) -> str:
    """Собрать строку -af для ffmpeg. Пустая строка — эквалайзер выключен."""
    b = clamp_band(bass)
    m = clamp_band(mid)
    t = clamp_band(treble)
    parts: list[str] = []
    if b:
        parts.append(f"bass=g={b:g}")
    if m:
        parts.append(f"equalizer=f=1000:t=q:w=1:g={m:g}")
    if t:
        parts.append(f"treble=g={t:g}")
    return ",".join(parts)


def preset_values(preset_id: str) -> dict[str, Any]:
    return dict(EQ_PRESETS.get(str(preset_id or "off"), EQ_PRESETS["off"]))


def find_matching_preset(bass: int, mid: int, treble: int) -> str:
    b, m, t = clamp_band(bass), clamp_band(mid), clamp_band(treble)
    for pid in EQ_ORDER:
        p = EQ_PRESETS[pid]
        if (int(p["bass"]), int(p["mid"]), int(p["treble"])) == (b, m, t):
            return pid
    return "custom"


def ffmpeg_path() -> str | None:
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe)
    except Exception:
        pass
    return shutil.which("ffmpeg")


def render_filtered_wav(source: str | Path, filter_str: str, target: str | Path) -> bool:
    """Применить фильтр эквалайзера и сохранить WAV. Возвращает True при успехе."""
    src = Path(source)
    dst = Path(target)
    if not src.is_file() or not filter_str:
        return False
    ff = ffmpeg_path()
    if not ff:
        return False
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src), "-vn", "-af", str(filter_str),
            "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(dst),
        ]
        kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "timeout": 180,
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = subprocess.run(cmd, **kwargs)
        if result.returncode == 0 and dst.is_file() and dst.stat().st_size > 1024:
            return True
        try:
            if dst.exists():
                dst.unlink()
        except Exception:
            pass
        return False
    except Exception:
        try:
            if dst.exists():
                dst.unlink()
        except Exception:
            pass
        return False
