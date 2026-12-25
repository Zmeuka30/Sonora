"""Аудиодвижок на pygame.mixer."""
from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from .config import TMP_DIR
from .equalizer import render_filtered_wav


class AudioEngine:
    def __init__(self, volume: float = 0.7):
        self._volume = max(0.0, min(1.0, float(volume)))
        self.available = False
        self.state = "stopped"  # stopped | playing | paused
        self.path: str | None = None
        self.duration = 0.0
        self.last_error = ""
        self._offset = 0.0
        self._started_at = 0.0
        self._paused_pos = 0.0
        self._restart_on_resume = False
        self._eq_filter = ""
        self._source_path: str | None = None
        self._eq_file = TMP_DIR / "eq_current.wav"
        self._init()

    def _init(self) -> None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
            self.available = True
            pygame.mixer.music.set_volume(self._volume)
        except Exception as exc:  # noqa: BLE001
            self.available = False
            self.last_error = str(exc)

    def _load(self, path: str) -> None:
        if not self.available:
            self._init()
            if not self.available:
                raise RuntimeError(self.last_error or "Аудиосистема недоступна")
        pygame.mixer.music.load(path)
        pygame.mixer.music.set_volume(self._volume)

    def _safe_unload(self) -> None:
        try:
            pygame.mixer.music.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            pygame.mixer.music.unload()
        except Exception:  # noqa: BLE001
            pass

    def _remove_eq_file(self) -> None:
        try:
            if self._eq_file.exists():
                self._eq_file.unlink()
        except Exception:  # noqa: BLE001
            pass

    def _prepare_eq_path(self, source_path: str) -> str:
        if not self._eq_filter:
            return source_path
        self._safe_unload()
        if render_filtered_wav(source_path, self._eq_filter, self._eq_file):
            return str(self._eq_file)
        return source_path

    def _play_at(self, start: float) -> None:
        start = max(0.0, float(start))
        try:
            pygame.mixer.music.play(loops=0, start=start)
        except Exception:
            pygame.mixer.music.play(loops=0)
            start = 0.0
        self._offset = start
        self._started_at = time.monotonic()
        self._paused_pos = start
        self._restart_on_resume = False
        self.state = "playing"

    def load(self, path: str, duration: float | None = None, start: float = 0.0) -> bool:
        """Load a track without starting playback (compat with shell.py)."""
        try:
            original = str(path)
            self._source_path = original
            if self._eq_filter:
                play_path = self._prepare_eq_path(original)
            else:
                self._safe_unload()
                self._remove_eq_file()
                play_path = original
            self._load(play_path)
            self.path = play_path
            if duration is not None:
                self.duration = max(0.1, float(duration or 0.1))
            else:
                # try to detect duration via mutagen/pygame? fallback: keep existing or 0
                self.duration = self._detect_duration(original)
            self._offset = max(0.0, float(start))
            self._paused_pos = self._offset
            self.last_error = ""
            return True
        except Exception as exc:  # noqa: BLE001
            self.state = "stopped"
            self.path = None
            self.last_error = str(exc)
            return False

    def _detect_duration(self, path: str) -> float:
        # Try mutagen if available
        try:
            from mutagen import File as MutagenFile  # type: ignore
            mf = MutagenFile(path)
            if mf is not None and getattr(mf, "info", None) is not None:
                d = float(mf.info.length)
                if d > 0:
                    return d
        except Exception:
            pass
        # Fallback: pygame Sound can give length for some formats, but not mp3 reliably; skip.
        # Keep previous duration if same file, else 0.
        same = (self._source_path == str(path)) or (self.path == str(path))
        return self.duration if same and self.duration > 0 else 0.0

    def play(self, path: str | None = None, duration: float | None = None, start: float = 0.0) -> bool:
        """Play a track. Supports both:
        - play(path, duration, start)  (original API)
        - load(path); play()           (shell.py API)
        """
        try:
            if path is not None:
                # original style: load + play
                if not self.load(path, duration=duration, start=start):
                    return False
            else:
                # no-arg play: must have been loaded
                if not self.path:
                    raise RuntimeError("Трек не загружен")
                if not self.available:
                    self._init()
                    if not self.available:
                        raise RuntimeError(self.last_error or "Аудиосистема недоступна")
                # ensure mixer has the music loaded
                try:
                    # if we were stopped after unload, reload
                    # pygame doesn't expose "is loaded", so reload is safe
                    pygame.mixer.music.load(self.path)
                    pygame.mixer.music.set_volume(self._volume)
                except Exception:
                    # maybe already loaded
                    pass
            self._play_at(max(0.0, min(float(start), max(0.0, self.duration - 0.05) if self.duration > 0 else float(start))))
            self.last_error = ""
            return True
        except Exception as exc:  # noqa: BLE001
            self.state = "stopped"
            self.last_error = str(exc)
            return False

    def pause(self) -> None:
        if self.state != "playing":
            return
        self._paused_pos = self.position
        try:
            pygame.mixer.music.pause()
        except Exception:  # noqa: BLE001
            pass
        self.state = "paused"

    def resume(self) -> bool:
        if self.state != "paused":
            return False
        try:
            if self._restart_on_resume:
                self._play_at(self._paused_pos)
            else:
                pygame.mixer.music.unpause()
                self._started_at = time.monotonic() - max(0.0, self._paused_pos - self._offset)
                self._restart_on_resume = False
                self.state = "playing"
            return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            return False

    def seek(self, seconds: float) -> None:
        seconds = max(0.0, min(float(seconds), max(0.0, self.duration) if self.duration > 0 else float(seconds)))
        if self.state == "playing":
            try:
                pygame.mixer.music.play(loops=0, start=seconds)
                self._offset = seconds
                self._started_at = time.monotonic()
                self._paused_pos = seconds
                self._restart_on_resume = False
            except Exception:  # noqa: BLE001
                pass
        elif self.state == "paused":
            self._paused_pos = seconds
            self._restart_on_resume = True

    def stop(self) -> None:
        try:
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        except Exception:  # noqa: BLE001
            pass
        self.state = "stopped"
        self.path = None
        self._source_path = None
        self._offset = 0.0
        self._paused_pos = 0.0
        self._restart_on_resume = False
        self._remove_eq_file()

    @property
    def position(self) -> float:
        if self.state == "playing":
            pos = self._offset + (time.monotonic() - self._started_at)
            if self.duration > 0:
                return max(0.0, min(self.duration, pos))
            return max(0.0, pos)
        if self.state == "paused":
            if self.duration > 0:
                return max(0.0, min(self.duration, self._paused_pos))
            return max(0.0, self._paused_pos)
        return 0.0

    def is_finished(self) -> bool:
        if self.state != "playing":
            return False
        if self.duration > 0 and self.position >= self.duration - 0.08:
            return True
        try:
            busy = pygame.mixer.music.get_busy()
        except Exception:  # noqa: BLE001
            busy = False
        # if mixer reports not busy but we haven't reached known duration, treat as finished
        if not busy:
            # guard: if duration unknown and we just started, don't false-finish
            if self.duration <= 0 and (time.monotonic() - self._started_at) < 1.0:
                return False
            return True
        return False

    def set_volume(self, value: float) -> None:
        self._volume = max(0.0, min(1.0, float(value)))
        try:
            if self.available:
                pygame.mixer.music.set_volume(self._volume)
        except Exception:  # noqa: BLE001
            pass

    @property
    def volume(self) -> float:
        return self._volume

    @property
    def eq_filter(self) -> str:
        return self._eq_filter

    def set_eq_filter(self, filter_str: str) -> None:
        """Применить/сменить эквалайзер. Играющий трек перезапускается с той же позиции."""
        new = str(filter_str or "").strip()
        if new == self._eq_filter:
            return
        self._eq_filter = new
        src = self._source_path
        if not src:
            return
        state = self.state
        pos = self.position
        dur = self.duration
        try:
            self._safe_unload()
            if new:
                play_path = self._prepare_eq_path(src)
            else:
                self._remove_eq_file()
                play_path = src
            self._load(play_path)
            self.path = play_path
            self.duration = dur
            self._offset = pos
            self._paused_pos = pos
            self._started_at = time.monotonic()
            self._restart_on_resume = False
            if state == "playing":
                self._play_at(pos)
            elif state == "paused":
                try:
                    pygame.mixer.music.play(loops=0, start=pos)
                except Exception:  # noqa: BLE001
                    pygame.mixer.music.play(loops=0)
                try:
                    pygame.mixer.music.pause()
                except Exception:  # noqa: BLE001
                    pass
                self.state = "paused"
                self._offset = pos
                self._paused_pos = pos
                self._started_at = time.monotonic()
            else:
                self.state = "stopped"
            self.last_error = ""
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)

    def shutdown(self) -> None:
        try:
            if self.available:
                pygame.mixer.music.stop()
                pygame.mixer.quit()
        except Exception:  # noqa: BLE001
            pass
        self._remove_eq_file()
        self.available = False
        self.state = "stopped"
