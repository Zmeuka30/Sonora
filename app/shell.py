"""Main app shell for Sonora."""
from __future__ import annotations

import math
import os
import queue
import random
import re
import shutil
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image, ImageTk

from . import art
from .audio import AudioEngine
from .config import (
    ASSETS_DIR, AVATARS_DIR, BACKGROUNDS_DIR, BASE_DIR, CACHE_DIR, CONFIG_PATH, LIBRARY_PATH,
    LYRICS_DIR, PLAYLISTS_PATH, ConfigManager, audio_path, format_bytes, format_duration, is_cached,
    plural_ru, safe_id, thumb_path,
)
from .equalizer import EQ_PRESETS, clamp_band, find_matching_preset, make_filter, preset_values
from .festive import SnowOverlay, SnowflakeIcon
from .global_hotkeys import GlobalMediaKeys
from .icons import icon as render_icon
from .lyrics import LYRICS_FORMAT_VERSION, fetch_lyrics, load_cached_lyrics, save_cached_lyrics
from .playlists import PlaylistManager
from .proxy import detect_local_proxy_cached
from .theme import Palette, build_palette, mix, resolve_asset, theme_patch, valid_hex
from .views_core import LibraryView, SearchView
from .views_features import EqualizerWindow, LyricsWindow
from .views_home import HomeView
from .views_playlists import ConfirmDialog, PlaylistNameDialog, PlaylistPicker, PlaylistView
from .views_settings import AccountView, AppearanceView
from .widgets import attach_tooltip, make_icon_button
from .yt import (
    PREVIEW_SECONDS, DownloadManager, PreviewManager, cleanup_preview_files, preview_mp3_path, search_youtube,
)


# ----------------------------- small helpers

def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except Exception:
        return default


class LibraryManager:
    def __init__(self, path: Path = LIBRARY_PATH) -> None:
        self.path = Path(path)
        self._tracks: list[dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        data = {"version": 1, "tracks": []}
        if self.path.exists():
            try:
                import json
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = {"version": 1, "tracks": []}
        tracks = data.get("tracks") if isinstance(data, dict) else []
        if not isinstance(tracks, list):
            tracks = []
        cleaned: list[dict[str, Any]] = []
        seen: set[str] = set()
        for t in tracks:
            if not isinstance(t, dict):
                continue
            tid = str(t.get("id") or "").strip()
            if not tid or tid in seen:
                continue
            seen.add(tid)
            cleaned.append({
                "id": tid,
                "title": str(t.get("title") or "Без названия"),
                "uploader": str(t.get("uploader") or "Unknown"),
                "duration": _safe_int(t.get("duration"), 0),
                "url": str(t.get("url") or f"https://www.youtube.com/watch?v={tid}"),
                "thumbnail": str(t.get("thumbnail") or ""),
                "added_at": float(t.get("added_at") or time.time()),
            })
        self._tracks = cleaned

    def save(self) -> None:
        import json
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "tracks": self._tracks}, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def all(self) -> list[dict[str, Any]]:
        return list(self._tracks)

    def get(self, track_id: str) -> dict[str, Any] | None:
        tid = str(track_id)
        for t in self._tracks:
            if str(t.get("id")) == tid:
                return t
        return None

    def has(self, track_id: str) -> bool:
        return self.get(track_id) is not None

    def add(self, track: dict[str, Any]) -> bool:
        tid = str(track.get("id") or "").strip()
        if not tid or self.has(tid):
            return False
        self._tracks.insert(0, {
            "id": tid,
            "title": str(track.get("title") or "Без названия"),
            "uploader": str(track.get("uploader") or "Unknown"),
            "duration": _safe_int(track.get("duration"), 0),
            "url": str(track.get("url") or f"https://www.youtube.com/watch?v={tid}"),
            "thumbnail": str(track.get("thumbnail") or ""),
            "added_at": time.time(),
        })
        self.save()
        return True

    def remove(self, track_id: str) -> dict[str, Any] | None:
        tid = str(track_id)
        for i, t in enumerate(self._tracks):
            if str(t.get("id")) == tid:
                removed = self._tracks.pop(i)
                self.save()
                return removed
        return None

    def move_track(self, track_id: str, new_index: int) -> bool:
        """Переставить трек на позицию new_index (0..len-1) и сохранить порядок."""
        tid = str(track_id)
        n = len(self._tracks)
        if n < 2:
            return False
        try:
            idx = next(i for i, t in enumerate(self._tracks) if str(t.get("id")) == tid)
            target = max(0, min(n - 1, int(new_index)))
        except (StopIteration, TypeError, ValueError):
            return False
        if target == idx:
            return False
        item = self._tracks.pop(idx)
        self._tracks.insert(target, item)
        self.save()
        return True

    def update(self, track_id: str, **fields: Any) -> None:
        t = self.get(track_id)
        if not t:
            return
        t.update(fields)
        self.save()


# ----------------------------- Sidebar

class Sidebar(ctk.CTkFrame):
    def __init__(self, app: "SonoraApp"):
        self.app = app
        p = app.palette
        self._drop_flash_job = None
        self.snow_label = None
        super().__init__(app, width=256, corner_radius=0, fg_color=p.sidebar_bg, border_width=0)
        self.pack_propagate(False)
        self._build()
        if app.holiday:
            self._start_snow_spin()

    def _build(self) -> None:
        app = self.app
        p = app.palette
        # brand row
        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(18, 10))

        logo = ctk.CTkLabel(brand, text="", image=app.logo_img, fg_color="transparent")
        logo.pack(side="left", padx=(0, 10))
        box = ctk.CTkFrame(brand, fg_color="transparent")
        box.pack(side="left", fill="x", expand=True)
        title_row = ctk.CTkFrame(box, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(title_row, text="Sonora", font=app.font(21, "bold"), text_color=p.text,
                     fg_color="transparent", height=26).pack(side="left")
        if app.holiday:
            self.snow_label = SnowflakeIcon(title_row, bg=p.sidebar_bg, color=p.accent, size=20)
            self.snow_label.pack(side="left", padx=(6, 0), pady=(2, 0))
        ctk.CTkLabel(box, text="твоя музыка рядом", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent", height=16).pack(anchor="w")

        # fullscreen button on the right of brand row
        self.fs_btn = make_icon_button(
            app, brand, "expand", app.toggle_fullscreen, size=32, icon_size=18,
            color=p.text_muted, hover_color=p.sidebar_hover, fg_color="transparent",
            tooltip="Полноэкранный режим (F11)",
        )
        self.fs_btn.pack(side="right")

        # nav
        nav = ctk.CTkFrame(self, fg_color="transparent")
        nav.pack(fill="x", padx=12, pady=(10, 4))
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        items = [
            ("home", "Главная", "home"),
            ("library", "Моя библиотека", "music"),
            ("favorites", "Мне нравится", "heart_outline"),
            ("account", "Мой аккаунт", "user"),
            ("appearance", "Внешний вид", "palette"),
        ]
        for key, label, icon_name in items:
            btn = ctk.CTkButton(
                nav, text=f"  {label}", anchor="w", height=40, corner_radius=10,
                fg_color="transparent", hover_color=p.sidebar_hover, text_color=p.text_muted,
                font=app.font(13, "bold"),
                command=lambda k=key: (app.go_home() if k == "home" else app.switch_view(k)),
            )
            btn.pack(fill="x", pady=2)
            # try to attach icon if available
            try:
                btn.configure(image=app.icon(icon_name, 18, p.text_muted), compound="left")
            except Exception:
                pass
            if key == "favorites":
                # на эту кнопку можно перетаскивать треки из списков
                btn._drop_target = ("favorites", None, "Мне нравится")
            self._nav_buttons[key] = btn

        # playlists section
        pl_head = ctk.CTkFrame(self, fg_color="transparent")
        pl_head.pack(fill="x", padx=18, pady=(8, 2))
        ctk.CTkLabel(pl_head, text="ПЛЕЙЛИСТЫ", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left")
        make_icon_button(
            app, pl_head, "plus", app.prompt_create_playlist, size=26, icon_size=14,
            color=p.text_muted, hover_color=p.sidebar_hover, fg_color="transparent",
            tooltip="Создать плейлист",
        ).pack(side="right")
        self._pl_container = ctk.CTkScrollableFrame(
            self, fg_color="transparent", scrollbar_button_color=p.scrollbar,
            scrollbar_button_hover_color=p.border_strong, scrollbar_fg_color=p.sidebar_bg,
        )
        self._pl_container.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        self._playlist_buttons: dict[str, ctk.CTkButton] = {}
        self.refresh_playlists()

        # profile/stats at bottom
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(fill="x", padx=14, pady=(8, 16))
        self.stats_label = ctk.CTkLabel(bottom, text="", font=app.font(11), text_color=p.text_faint,
                                         fg_color="transparent", anchor="w", justify="left")
        self.stats_label.pack(anchor="w")
        self.refresh_stats()

    def set_active(self, name: str) -> None:
        p = self.app.palette
        icon_names = {"home": "home", "library": "music", "recent": "clock", "search": "search", "account": "user", "appearance": "palette"}
        for key, btn in self._nav_buttons.items():
            active = key == name
            btn.configure(
                fg_color=p.accent_soft if active else "transparent",
                hover_color=p.accent_soft_hover if active else p.sidebar_hover,
                text_color=p.accent_sidebar_text if active else p.text_muted,
                border_width=0,
            )
            if key == "favorites":
                icon_name = "heart" if active else "heart_outline"
            else:
                icon_name = icon_names.get(key, "music")
            try:
                btn.configure(image=self.app.icon(
                    icon_name, 18, p.accent_sidebar_text if active else p.text_muted,
                ))
            except Exception:
                pass
        self._style_playlists()

    def refresh_playlists(self) -> None:
        if not getattr(self, "_pl_container", None):
            return
        for child in self._pl_container.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        self._playlist_buttons = {}
        p = self.app.palette
        playlists = self.app.playlists.playlists()
        if not playlists:
            ctk.CTkLabel(
                self._pl_container, text="Пока нет плейлистов.\nНажмите +, чтобы создать.",
                font=self.app.font(11), text_color=p.text_faint, fg_color="transparent",
                justify="left", anchor="w",
            ).pack(fill="x", padx=6, pady=(4, 0))
        else:
            for pl in reversed(playlists):
                pid = str(pl["id"])
                name = str(pl["name"])
                count = len(pl.get("track_ids") or [])
                key = f"playlist:{pid}"
                btn = ctk.CTkButton(
                    self._pl_container, text="  " + self.app.elide(name, 148, 12, "bold"), anchor="w",
                    height=34, corner_radius=9, fg_color="transparent", hover_color=p.sidebar_hover,
                    text_color=p.text_muted, font=self.app.font(12, "bold"),
                    command=lambda k=key: self.app.switch_view(k),
                )
                btn.pack(fill="x", pady=2)
                try:
                    btn.configure(image=self.app.icon("playlist", 16, p.text_muted), compound="left")
                except Exception:
                    pass
                btn._drop_target = ("playlist", pid, name)
                attach_tooltip(btn, self.app, f"{name} · {count} {self._tracks_word(count)}")
                self._playlist_buttons[key] = btn
        self._style_playlists()

    @staticmethod
    def _tracks_word(count: int) -> str:
        return plural_ru(count, "трек", "трека", "треков")

    def _style_playlists(self) -> None:
        p = self.app.palette
        active_name = getattr(self.app, "current_view_name", "")
        for key, btn in self._playlist_buttons.items():
            active = key == active_name
            try:
                btn.configure(
                    fg_color=p.accent_soft if active else "transparent",
                    hover_color=p.accent_soft_hover if active else p.sidebar_hover,
                    text_color=p.accent_sidebar_text if active else p.text_muted,
                    image=self.app.icon("playlist", 16, p.accent_sidebar_text if active else p.text_muted),
                    border_width=0,
                )
            except Exception:
                pass

    # ---------------------------------------------------------- подсветка при перетаскивании
    def _apply_drop_highlight(self, widget, target, phase: float = 0.0) -> None:
        """Подсветить плейлист/избранное под курсором во время перетаскивания трека.

        phase — плавная величина от 0 до 1: рамка и фон мягко пульсируют.
        """
        p = self.app.palette
        k = max(0.0, min(1.0, float(phase)))
        border = mix(p.accent, p.text, 0.38 * k)
        fg = mix(p.accent_soft, p.accent_soft_hover, k)
        if target and target[0] == "favorites":
            text_color = p.accent_sidebar_text
            icon_name, icon_size = "heart", 18
        else:
            text_color = p.accent_text
            icon_name, icon_size = "plus", 16
        opts: dict[str, Any] = {
            "border_width": 2, "border_color": border, "fg_color": fg, "hover_color": fg,
            "text_color": text_color,
        }
        icon_key = (icon_name, icon_size, p.accent_text)
        if getattr(widget, "_drop_icon_key", None) != icon_key:
            try:
                opts["image"] = self.app.icon(icon_name, icon_size, p.accent_text)
                widget._drop_icon_key = icon_key
            except Exception:
                pass
        try:
            widget.configure(**opts)
        except Exception:
            pass

    def clear_drop_highlight(self) -> None:
        if self._drop_flash_job is not None:
            try:
                self.app.after_cancel(self._drop_flash_job)
            except Exception:
                pass
            self._drop_flash_job = None
        for btn in self._nav_buttons.values():
            try:
                btn.configure(border_width=0)
                btn._drop_icon_key = None
            except Exception:
                pass
        for btn in getattr(self, "_playlist_buttons", {}).values():
            try:
                btn.configure(border_width=0)
                btn._drop_icon_key = None
            except Exception:
                pass
        self.set_active(getattr(self.app, "current_view_name", "library"))

    def flash_drop_success(self, widget, target) -> None:
        """Короткая зелёная вспышка на плейлисте после успешного добавления трека."""
        p = self.app.palette
        if self._drop_flash_job is not None:
            try:
                self.app.after_cancel(self._drop_flash_job)
            except Exception:
                pass
        try:
            if target and target[0] == "favorites":
                widget.configure(
                    border_width=2, border_color=p.success, fg_color=p.success_soft, hover_color=p.success_soft,
                    text_color=p.success, image=self.app.icon("heart", 18, p.success),
                )
            else:
                widget.configure(
                    border_width=2, border_color=p.success, fg_color=p.success_soft, hover_color=p.success_soft,
                    text_color=p.success, image=self.app.icon("check", 16, p.success),
                )
        except Exception:
            pass
        self._drop_flash_job = self.app.after(750, self._end_drop_flash)

    def _end_drop_flash(self) -> None:
        self._drop_flash_job = None
        if getattr(self.app, "_drag_track_id", None) is None:
            self.clear_drop_highlight()

    def _start_snow_spin(self) -> None:
        icon = self.snow_label
        if icon is None:
            return
        try:
            icon.set_animated(bool(getattr(self.app, "animations", True)))
        except Exception:
            pass

    def refresh_stats(self) -> None:
        n = len(self.app.library.all())
        cached = sum(1 for t in self.app.library.all() if is_cached(str(t.get("id"))))
        self.stats_label.configure(text=f"Треков: {n} • В кэше: {cached}")

    def update_fullscreen_button(self) -> None:
        app = self.app
        p = app.palette
        full = bool(getattr(app, "_fullscreen", False))
        try:
            self.fs_btn.configure(image=app.icon("collapse" if full else "expand", 18, p.text_muted))
        except Exception:
            pass
        tip = getattr(self.fs_btn, "_sonora_tooltip", None)
        if tip is not None:
            tip.text = "Выйти из полноэкранного режима (F11)" if full else "Полноэкранный режим (F11)"


# ----------------------------- Player bar

class PlayerBar(ctk.CTkFrame):
    def __init__(self, app: "SonoraApp"):
        self.app = app
        p = app.palette
        self._anim_job = None
        self._anim_t0 = time.perf_counter()
        self._eq_bars: list[int] = []
        self._eq_heights: list[int] = []
        self._eq_playing: bool | None = None
        self._play_glow = False
        self._play_color: str | None = None
        super().__init__(app, height=96, corner_radius=0, fg_color=p.player_bg, border_width=1, border_color=p.border)
        self.pack_propagate(False)
        self._build()
        self._start_anim()

    def _build(self) -> None:
        app = self.app
        p = app.palette
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=(18, 10), pady=10)
        self.cover_label = ctk.CTkLabel(left, text="", image=app.default_cover_img, fg_color="transparent")
        self.cover_label.pack(side="left", padx=(0, 12))
        meta = ctk.CTkFrame(left, fg_color="transparent")
        meta.pack(side="left")
        title_row = ctk.CTkFrame(meta, fg_color="transparent")
        title_row.pack(anchor="w")
        self.eq_canvas = tk.Canvas(title_row, width=28, height=16, bg=p.player_bg, highlightthickness=0, bd=0)
        self.eq_canvas.pack(side="left", padx=(0, 8))
        self._eq_bars = []
        for _ in range(5):
            self._eq_bars.append(self.eq_canvas.create_rectangle(0, 0, 0, 0, fill=p.accent, outline=""))
        self.title_label = ctk.CTkLabel(title_row, text="Ничего не играет", font=app.font(14, "bold"), text_color=p.text, anchor="w")
        self.title_label.pack(side="left")
        self.author_label = ctk.CTkLabel(meta, text="Выберите трек в библиотеке", font=app.font(11), text_color=p.text_muted, anchor="w")
        self.author_label.pack(anchor="w", pady=(2, 0))

        center = ctk.CTkFrame(self, fg_color="transparent")
        center.grid(row=0, column=1, sticky="ew", padx=10, pady=8)
        center.grid_columnconfigure(0, weight=1)
        controls = ctk.CTkFrame(center, fg_color="transparent")
        controls.pack()
        self.shuffle_btn = make_icon_button(app, controls, "shuffle", app.toggle_shuffle, size=32, icon_size=16,
                                            color=p.text_muted, hover_color=p.player_hover, fg_color="transparent", tooltip="Перемешать")
        self.shuffle_btn.pack(side="left", padx=4)
        self.prev_btn = make_icon_button(app, controls, "prev", app.play_prev, size=34, icon_size=18,
                                         color=p.text, hover_color=p.player_hover, fg_color="transparent", tooltip="Предыдущий")
        self.prev_btn.pack(side="left", padx=4)
        self.play_btn = make_icon_button(app, controls, "play", app.toggle_play, size=44, icon_size=20,
                                         color=p.on_accent, hover_color=p.accent_hover, fg_color=p.accent, tooltip="Воспроизвести")
        self.play_btn.pack(side="left", padx=8)
        self.next_btn = make_icon_button(app, controls, "next", app.play_next, size=34, icon_size=18,
                                         color=p.text, hover_color=p.player_hover, fg_color="transparent", tooltip="Следующий")
        self.next_btn.pack(side="left", padx=4)
        self.repeat_btn = make_icon_button(app, controls, "repeat", app.cycle_repeat, size=32, icon_size=16,
                                           color=p.text_muted, hover_color=p.player_hover, fg_color="transparent", tooltip="Повтор")
        self.repeat_btn.pack(side="left", padx=4)
        # кнопки текста и эквалайзера — в общей аккуратной «капсуле»
        ctk.CTkFrame(controls, width=1, height=22, fg_color=p.border).pack(side="left", padx=(10, 8))
        extras = ctk.CTkFrame(controls, fg_color=p.card, corner_radius=19, border_width=1,
                              border_color=p.border)
        extras.pack(side="left")
        self.lyrics_btn = make_icon_button(app, extras, "lyrics_a", app.open_lyrics, size=32, icon_size=17,
                                           color=p.text_muted, hover_color=p.player_hover, fg_color="transparent",
                                           tooltip="Текст песни (L)")
        self.lyrics_btn.pack(side="left", padx=(3, 0), pady=2)
        self.eq_btn = make_icon_button(app, extras, "equalizer", app.open_equalizer, size=32, icon_size=17,
                                       color=p.text_muted, hover_color=p.player_hover, fg_color="transparent",
                                       tooltip="Эквалайзер (E)")
        self.eq_btn.pack(side="left", padx=(0, 3), pady=2)

        seek_row = ctk.CTkFrame(center, fg_color="transparent")
        seek_row.pack(fill="x", padx=40, pady=(6, 0))
        seek_row.grid_columnconfigure(1, weight=1)
        self.time_now = ctk.CTkLabel(seek_row, text="0:00", font=app.font(11), text_color=p.text_muted, width=42)
        self.time_now.grid(row=0, column=0, padx=(0, 8))
        self.seek = ctk.CTkSlider(seek_row, from_=0, to=1000, number_of_steps=1000, height=16,
                                  command=self._on_seek, fg_color=p.seek_track, progress_color=p.accent,
                                  button_color=p.text, button_hover_color=p.text)
        self.seek.grid(row=0, column=1, sticky="ew")
        self.seek.set(0)
        self.time_total = ctk.CTkLabel(seek_row, text="0:00", font=app.font(11), text_color=p.text_muted, width=42)
        self.time_total.grid(row=0, column=2, padx=(8, 0))

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e", padx=(10, 18), pady=10)
        self.sleep_btn = make_icon_button(app, right, "moon", app.open_sleep_menu, size=32, icon_size=17,
                                          color=p.text_muted, hover_color=p.player_hover, fg_color="transparent",
                                          tooltip="Таймер сна")
        self.sleep_btn.pack(side="left", padx=(0, 4))
        self.vol_btn = make_icon_button(app, right, "volume", app.toggle_mute, size=32, icon_size=18,
                                        color=p.text_muted, hover_color=p.player_hover, fg_color="transparent", tooltip="Громкость")
        self.vol_btn.pack(side="left", padx=(0, 6))
        self.vol_slider = ctk.CTkSlider(right, from_=0, to=100, width=130, height=16, command=self._on_volume,
                                        fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text)
        self.vol_slider.pack(side="left")
        self.vol_slider.set(int(app.volume * 100))

    # ------------------------------------------------------- анимации плеера
    def _start_anim(self) -> None:
        self.stop_animation()
        if not bool(getattr(self.app, "animations", True)):
            playing = self.app.playback_state == "playing"
            self._draw_eq(playing, 0.0)
            if not playing:
                self._reset_play_glow()
            return
        self._anim_t0 = time.perf_counter()
        self._anim_tick()

    def stop_animation(self) -> None:
        job = self._anim_job
        self._anim_job = None
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass

    def _kick_anim(self) -> None:
        """Сразу запустить/остановить анимацию после смены состояния плеера."""
        if not bool(getattr(self.app, "animations", True)):
            return
        playing = self.app.playback_state == "playing"
        if not playing and not self._eq_playing:
            return
        job = self._anim_job
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._anim_job = None
        self._anim_tick()

    def _anim_tick(self) -> None:
        self._anim_job = None
        t0 = time.perf_counter()
        try:
            if not self.winfo_exists() or getattr(self.app, "_closing", False):
                return
            if not bool(getattr(self.app, "animations", True)):
                return
            playing = self.app.playback_state == "playing"
            t = t0 - self._anim_t0
            self._draw_eq(playing, t)
            if playing:
                self._pulse_play(t)
                elapsed = time.perf_counter() - t0
                delay = max(8, int(33 - elapsed * 1000.0))  # ~30 кадров/с
            else:
                if self._play_glow:
                    self._reset_play_glow()
                delay = 300  # в паузе не крутим цикл вхолостую
            self._anim_job = self.after(delay, self._anim_tick)
        except Exception:
            self._anim_job = None

    def _draw_eq(self, playing: bool, t: float) -> None:
        p = self.app.palette
        if self._eq_playing is not playing:
            self._eq_playing = playing
            color = p.accent if playing else p.text_faint
            try:
                for item in self._eq_bars:
                    self.eq_canvas.itemconfigure(item, fill=color)
            except Exception:
                return
        n = len(self._eq_bars)
        if playing:
            heights: list[int] = []
            for i in range(n):
                a = abs(math.sin(t * (2.5 + i * 0.33) + i * 1.07))
                b = 0.5 + 0.5 * math.sin(t * (1.45 + i * 0.21) + i * 0.63)
                v = 0.72 * a + 0.28 * b
                heights.append(max(3, int(round(2.5 + v * 11.5))))
        else:
            static = (3, 5, 3, 5, 3)
            heights = [static[i % len(static)] for i in range(n)]
        if heights == self._eq_heights:
            return
        self._eq_heights = heights
        try:
            for i, item in enumerate(self._eq_bars):
                x0 = 2 + i * 5
                h = heights[i]
                self.eq_canvas.coords(item, x0, 15 - h, x0 + 4, 15)
        except Exception:
            pass

    def _pulse_play(self, t: float) -> None:
        p = self.app.palette
        wave = 0.5 + 0.5 * math.sin(t * 2.4)
        color = mix(p.accent, "#FFFFFF", 0.04 + 0.11 * wave)
        if color == self._play_color:
            return
        try:
            self.play_btn.configure(fg_color=color)
            self._play_color = color
            self._play_glow = True
        except Exception:
            pass

    def _reset_play_glow(self) -> None:
        try:
            self.play_btn.configure(fg_color=self.app.palette.accent)
        except Exception:
            pass
        self._play_color = self.app.palette.accent
        self._play_glow = False

    def _on_seek(self, value: float) -> None:
        self.app.seek_ratio(float(value) / 1000.0)

    def _on_volume(self, value: float) -> None:
        self.app.set_volume(float(value) / 100.0)

    def update_playback(self) -> None:
        app = self.app
        p = app.palette
        track = app.display_track()
        preview_active = app.is_preview_active()
        if track:
            self.title_label.configure(text=app.elide(str(track.get("title", "")), 260, 14, "bold"))
            author_text = str(track.get("uploader", ""))
            if preview_active:
                author_text = (author_text + " · " if author_text else "") + "предпросмотр 30 сек"
            self.author_label.configure(text=app.elide(author_text, 260, 11))
            try:
                cover = art.make_cover(track, 56)
                self._cover_img = ctk.CTkImage(light_image=cover, dark_image=cover, size=(56, 56))
                self.cover_label.configure(image=self._cover_img)
            except Exception:
                self.cover_label.configure(image=app.default_cover_img)
        else:
            self.title_label.configure(text="Ничего не играет")
            self.author_label.configure(text="Выберите трек в библиотеке")
            self.cover_label.configure(image=app.default_cover_img)

        playing = app.playback_state == "playing"
        self.play_btn.configure(image=app.icon("pause" if playing else "play", 20, p.on_accent))
        if not bool(getattr(app, "animations", True)):
            self._draw_eq(playing, 0.0)
            if not playing:
                self._reset_play_glow()
        else:
            self._kick_anim()
        tip = getattr(self.play_btn, "_sonora_tooltip", None)
        if tip:
            tip.text = "Пауза (Пробел)" if playing else "Воспроизвести (Пробел)"

        # кнопки текста, эквалайзера и таймера сна
        self.update_feature_buttons()

        # shuffle/repeat colors
        shuf_on = bool(app.cfg.get("player", "shuffle", default=False))
        rep = str(app.cfg.get("player", "repeat", default="off"))
        self.shuffle_btn.configure(image=app.icon("shuffle", 16, p.accent_text if shuf_on else p.text_muted))
        rep_icon = "repeat_one" if rep == "one" else "repeat"
        rep_on = rep != "off"
        self.repeat_btn.configure(image=app.icon(rep_icon, 16, p.accent_text if rep_on else p.text_muted))

        vol = int(round(app.volume * 100))
        self.vol_slider.set(vol)
        self.vol_btn.configure(image=app.icon("mute" if (app.muted or vol == 0) else "volume", 18, p.text_muted))

    def update_feature_buttons(self) -> None:
        """Подсветить кнопку, окно которой сейчас открыто, и кнопку активного эквалайзера."""
        app = self.app
        p = app.palette
        windows = (
            ("lyrics_btn", "lyrics_a", getattr(app, "_lyrics_window", None)),
            ("eq_btn", "equalizer", getattr(app, "_eq_window", None)),
        )
        eq_on = str(getattr(app, "eq_preset", "off")) != "off"
        for attr, icon_name, win in windows:
            btn = getattr(self, attr, None)
            if btn is None:
                continue
            open_now = False
            if win is not None:
                try:
                    open_now = bool(win.winfo_exists())
                except Exception:
                    open_now = False
            if attr == "eq_btn":
                color = p.accent_text if (open_now or eq_on) else p.text_muted
            else:
                color = p.accent_text if open_now else p.text_muted
            try:
                btn.configure(
                    image=app.icon(icon_name, 17, color),
                    fg_color=p.accent_soft if open_now else "transparent",
                    hover_color=p.accent_soft_hover if open_now else p.player_hover,
                )
            except Exception:
                pass
        self.update_sleep_button()

    def update_sleep_button(self) -> None:
        app = self.app
        p = app.palette
        deadline = getattr(app, "_sleep_deadline", None)
        after_track = bool(getattr(app, "_sleep_after_track", False))
        active = deadline is not None or after_track
        try:
            self.sleep_btn.configure(
                image=app.icon("moon", 17, p.accent_text if active else p.text_muted),
                fg_color=p.accent_soft if active else "transparent",
                hover_color=p.accent_soft_hover if active else p.player_hover,
            )
        except Exception:
            pass
        tip = getattr(self.sleep_btn, "_sonora_tooltip", None)
        if tip is not None:
            if deadline is not None:
                left = max(0.0, float(deadline) - time.monotonic())
                mins = int(left // 60)
                secs = int(left % 60)
                tip.text = f"Таймер сна: осталось {mins}:{secs:02d}"
            elif after_track:
                tip.text = "Таймер сна: после текущего трека"
            else:
                tip.text = "Таймер сна"

    def update_progress(self, pos: float, dur: float) -> None:
        dur = max(0.0, float(dur or 0.0))
        pos = max(0.0, min(float(pos or 0.0), dur if dur > 0 else float(pos or 0.0)))
        self.time_now.configure(text=format_duration(pos))
        self.time_total.configure(text=format_duration(dur))
        ratio = (pos / dur) if dur > 0 else 0.0
        # avoid fighting user drag: only update when not dragging
        try:
            if not getattr(self, "_dragging", False):
                self.seek.set(max(0.0, min(1.0, ratio)) * 1000)
        except Exception:
            pass

# ----------------------------- App

class SonoraApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = ConfigManager(CONFIG_PATH)
        self.library = LibraryManager(LIBRARY_PATH)
        self.playlists = PlaylistManager(PLAYLISTS_PATH)
        self.audio = AudioEngine()
        self.holiday: bool = bool(self.cfg.get("festive", "holiday", default=True))
        self.animations: bool = bool(self.cfg.get("festive", "animations", default=True))
        self._snow: SnowOverlay | None = None
        self.eq_preset: str = str(self.cfg.get("player", "eq_preset", default="off") or "off")
        if self.eq_preset not in EQ_PRESETS and self.eq_preset != "custom":
            self.eq_preset = "off"
        self.eq_bass: int = clamp_band(self.cfg.get("player", "eq_bass", default=0))
        self.eq_mid: int = clamp_band(self.cfg.get("player", "eq_mid", default=0))
        self.eq_treble: int = clamp_band(self.cfg.get("player", "eq_treble", default=0))
        try:
            self.audio.set_eq_filter(make_filter(self.eq_bass, self.eq_mid, self.eq_treble))
        except Exception:
            pass
        self.ui_queue: queue.Queue = queue.Queue()
        self._proxy_scan_seq = 0
        self._proxy_scanning = False
        self._proxy_ui: dict[str, Any] = {"state": "idle", "url": "", "message": "", "tone": "muted"}
        self.downloads = DownloadManager(self.cfg, self._emit_event)
        self.preview_manager = PreviewManager(self.cfg, self._emit_event)
        self._preview: dict[str, Any] | None = None
        self._preview_seq = 0

        self.playback_state = "stopped"  # stopped | playing | paused | loading
        self.current_id: str | None = None
        self.queue: list[str] = []
        self.queue_index: int = -1
        self.queue_scope: str = "library"  # library | view (плейлист или избранное)
        self._dialog = None
        self._lyrics_window = None
        self._eq_window = None
        self._lyrics_pending: set[str] = set()
        self._media_keys: GlobalMediaKeys | None = None
        self._drag_track_id: str | None = None
        self._drag_source_view = None
        self._drag_ghost = None
        self._drag_ghost_label = None
        self._drag_title = ""
        self._list_hover_row = None
        self._list_hover_index: int | None = None
        self._list_hover_pos: str | None = None
        self._drop_hover_widget = None
        self._drop_hover_target = None
        self._drop_pulse_job = None
        self._drop_pulse_t0 = 0.0
        self.volume: float = max(0.0, min(1.0, self.cfg.get("player", "volume", default=70) / 100.0))
        self.muted: bool = False
        self._volume_before_mute: float = self.volume

        self.search_state: dict[str, Any] = {
            "query": "",
            "loading": False,
            "error": "",
            "results": [],
            "searched": False,
            "request_id": 0,
        }

        self._closing = False
        self._toast_job = None
        self._toast_anim_job = None
        self._toast_y = 18.0
        self._toast_from = 18.0
        self._toast_to = 18.0
        self._toast_done: Callable[[], None] | None = None
        self._toast_t0 = 0.0
        self._toast_dur = 0.24
        self._toast_ease_out = True
        self._content_resize_job = None
        self._pump_job = None
        self._tick_job = None
        self._fullscreen = False
        self._windowed_geometry: str | None = None
        # таймер сна
        self._sleep_deadline: float | None = None
        self._sleep_after_track = False
        self._sleep_tip_last = 0.0

        self._build_palette_and_assets()
        self._apply_initial_geometry()
        self._build_window_icon()
        self.title("Sonora — музыкальный плеер")
        self.configure(fg_color=self.palette.page_bg)
        self.minsize(1120, 720)

        # layout
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.sidebar = Sidebar(self)
        self.sidebar.grid(row=0, column=0, sticky="nsw")

        self.main = ctk.CTkFrame(self, fg_color=self.palette.page_bg, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(0, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.content_host = ctk.CTkFrame(self.main, fg_color=self.palette.page_bg, corner_radius=0)
        self.content_host.grid(row=0, column=0, sticky="nsew")
        self.content_host.grid_rowconfigure(0, weight=1)
        self.content_host.grid_columnconfigure(0, weight=1)

        self.player_bar = PlayerBar(self)
        self.player_bar.grid(row=1, column=0, columnspan=2, sticky="ew")

        self.toast_label = ctk.CTkLabel(self.main, text="", font=self.font(12), fg_color=self.palette.elevated,
                                        text_color=self.palette.text, corner_radius=10, padx=14, pady=8)

        self.current_view_name = "home"
        self.current_view = None
        self._home_view = None
        self._library_view = None
        self.switch_view("home", force=True)

        # bindings / loops
        self.bind("<F11>", self._on_fullscreen_key)
        self.bind("<Alt-Return>", self._on_fullscreen_key)
        self.bind("<Escape>", self._on_escape)
        self.bind("<space>", self._on_space)
        self.bind("<Configure>", self._on_configure)
        self._bind_hotkeys()
        self._start_global_media_keys()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self._pump_job = self.after(50, self._pump_events)
        self._tick_job = self.after(160, self._tick)
        self._sync_snow()
        self.after(280, lambda: self._refresh_proxy_status(force=False, announce=False))

        # restore fullscreen after layout
        if bool(self.cfg.get("window", "fullscreen", default=False)):
            self.after(120, lambda: self.set_fullscreen(True, persist=False))

        # apply volume
        try:
            self.audio.set_volume(self.volume)
        except Exception:
            pass

    # --------------------- appearance / assets
    def _build_palette_and_assets(self) -> None:
        snap = self.cfg.snapshot()
        ambient = None
        bg_path = resolve_asset(str(snap.get("background", {}).get("path") or ""))
        if bg_path:
            try:
                ambient = art.ambient_color(bg_path)
            except Exception:
                ambient = None
        self.palette: Palette = build_palette(snap, ambient)
        # logo / default cover
        try:
            logo = art.make_logo(self.palette.accent, 38)
            self.logo_img = ctk.CTkImage(light_image=logo, dark_image=logo, size=(38, 38))
        except Exception:
            self.logo_img = None
        try:
            cover = art.make_cover({"id": "", "title": "Sonora", "uploader": ""}, 56)
            self.default_cover_img = ctk.CTkImage(light_image=cover, dark_image=cover, size=(56, 56))
        except Exception:
            self.default_cover_img = None

    def _build_window_icon(self) -> None:
        try:
            ico = BASE_DIR / "assets" / "sonora.ico"
            png = BASE_DIR / "assets" / "sonora.png"
            if ico.exists():
                # iconbitmap works best on Windows
                self.iconbitmap(default=str(ico))
            if png.exists():
                img = Image.open(png)
                self._iconphoto_img = ImageTk.PhotoImage(img)
                self.iconphoto(True, self._iconphoto_img)
        except Exception:
            pass

    def _apply_initial_geometry(self) -> None:
        w = int(self.cfg.get("window", "width", default=1400))
        h = int(self.cfg.get("window", "height", default=880))
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w = max(1120, min(w, sw))
        h = max(720, min(h, sh))
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self._windowed_geometry = f"{w}x{h}+{x}+{y}"

    # --------------------- fonts / icons / text
    def font(self, size: int, weight: str = "normal"):
        return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)

    def icon(self, name: str, size: int = 18, color: str | None = None):
        # render_icon signature in our stub: icon(app, name, size, color)
        try:
            return render_icon(self, name, size, color or self.palette.text)
        except Exception:
            # fallback: tiny blank
            img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))

    def elide(self, text: str, max_px: int, font_size: int = 13, weight: str = "normal") -> str:
        text = " ".join(str(text or "").split())
        if not text:
            return ""
        # rough estimate: average char width ~0.55*font_size for Segoe UI
        char_w = max(6, int(font_size * 0.58))
        max_chars = max(6, int(max_px / char_w))
        if len(text) <= max_chars:
            return text
        return text[: max(1, max_chars - 1)].rstrip() + "…"

    # --------------------- view switching
    def switch_view(self, name: str, force: bool = False) -> None:
        if not force and getattr(self, "current_view_name", None) == name and self.current_view is not None:
            return
        old_view = self.current_view
        if old_view is not None:
            cached_home = getattr(self, "_home_view", None)
            cached_library = getattr(self, "_library_view", None)
            keep = (not force) and (
                (old_view is cached_home and name != "home")
                or (old_view is cached_library and name != "library")
            )
            if keep:
                # главную и библиотеку не пересобираем заново: прячем и покажем в следующий раз
                try:
                    old_view.on_deactivate()
                except Exception:
                    pass
                try:
                    old_view.grid_remove()
                except Exception:
                    pass
            else:
                if old_view is cached_home:
                    self._home_view = None
                if old_view is cached_library:
                    self._library_view = None
                try:
                    old_view.destroy()
                except Exception:
                    pass
            self.current_view = None
        self.current_view_name = name
        width = max(420, self.content_host.winfo_width() or (self.winfo_width() - 256))
        if name == "home":
            view = self._home_view if not force else None
            if view is not None:
                try:
                    alive = bool(view.winfo_exists())
                except Exception:
                    alive = False
                if alive:
                    self.current_view = view
                    try:
                        view.grid()
                        view.on_activate(width=width)
                    except Exception:
                        self._home_view = None
                        self.current_view = None
                        try:
                            view.destroy()
                        except Exception:
                            pass
                else:
                    self._home_view = None
            if self.current_view is None:
                self.current_view = HomeView(self, self.content_host, width=width)
                self._home_view = self.current_view
        elif name == "library":
            view = self._library_view if not force else None
            if view is not None:
                try:
                    alive = bool(view.winfo_exists())
                except Exception:
                    alive = False
                if alive:
                    self.current_view = view
                    try:
                        view.grid()
                        view.on_activate(width=width)
                    except Exception:
                        self._library_view = None
                        self.current_view = None
                        try:
                            view.destroy()
                        except Exception:
                            pass
                else:
                    self._library_view = None
            if self.current_view is None:
                self.current_view = LibraryView(self, self.content_host, width=width)
                self._library_view = self.current_view
        elif name == "favorites":
            self.current_view = PlaylistView(self, self.content_host, width=width, mode="favorites")
        elif name == "recent":
            self.current_view = PlaylistView(self, self.content_host, width=width, mode="recent")
        elif name.startswith("playlist:"):
            pid = name.split(":", 1)[1]
            if self.playlists.get(pid) is not None:
                self.current_view = PlaylistView(self, self.content_host, width=width, mode="playlist",
                                                 playlist_id=pid)
            else:
                self.current_view_name = "library"
                self.current_view = LibraryView(self, self.content_host, width=width)
        elif name == "search":
            self.current_view = SearchView(self, self.content_host, width=width)
        elif name == "account":
            self.current_view = AccountView(self, self.content_host, width=width)
        elif name == "appearance":
            self.current_view = AppearanceView(self, self.content_host, width=width)
        else:
            self.current_view = LibraryView(self, self.content_host, width=width)
            self.current_view_name = "library"
        try:
            self.sidebar.set_active(self.current_view_name)
        except Exception:
            pass
        # prefetch missing thumbnails for visible content
        if self.current_view_name in ("library", "favorites", "recent") \
                or self.current_view_name.startswith("playlist:"):
            self._prefetch_library_thumbs()
        elif self.current_view_name in ("search", "home"):
            self._prefetch_search_thumbs(self.search_state.get("results") or [])

    def rebuild_current_view(self) -> None:
        name = getattr(self, "current_view_name", "library")
        self.switch_view(name, force=True)

    def go_home(self, *, focus_search: bool = False) -> None:
        """Перейти на главную; повторный клик по «Главная» возвращает к подборкам."""
        view = self.current_view
        if getattr(self, "current_view_name", "") == "home" and view is not None:
            if focus_search:
                if hasattr(view, "focus_search"):
                    try:
                        view.focus_search()
                    except Exception:  # noqa: BLE001
                        pass
            elif hasattr(view, "exit_search"):
                try:
                    view.exit_search()
                except Exception:  # noqa: BLE001
                    pass
            return
        # с другой страницы открываем главную без старого поиска
        self._reset_search_state()
        self.switch_view("home")
        if focus_search:
            view = self.current_view
            if view is not None and hasattr(view, "focus_search"):
                try:
                    view.focus_search()
                except Exception:  # noqa: BLE001
                    pass

    def _on_configure(self, _event=None) -> None:
        # debounce resize updates to current view
        if self._closing:
            return
        if self._content_resize_job is not None:
            try:
                self.after_cancel(self._content_resize_job)
            except Exception:
                pass
        self._content_resize_job = self.after(80, self._apply_content_resize)

    def _apply_content_resize(self) -> None:
        self._content_resize_job = None
        if self._closing or self.current_view is None:
            return
        try:
            w = max(420, self.content_host.winfo_width())
            if hasattr(self.current_view, "on_resize"):
                self.current_view.on_resize(w)
        except Exception:
            pass

    # --------------------- fullscreen
    def toggle_fullscreen(self) -> None:
        self.set_fullscreen(not self._fullscreen)

    def set_fullscreen(self, enabled: bool, persist: bool = True) -> None:
        if self._closing:
            return
        enabled = bool(enabled)
        if enabled == self._fullscreen:
            self._update_fullscreen_button()
            return
        if enabled:
            # save windowed geometry
            try:
                w, h = self.winfo_width(), self.winfo_height()
                x, y = self.winfo_rootx(), self.winfo_rooty()
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
                if 400 <= w <= sw + 8 and 300 <= h <= sh + 8 and x > -100 and y > -100:
                    self._windowed_geometry = f"{w}x{h}+{max(0,x)}+{max(0,y)}"
            except Exception:
                pass
            self._fullscreen = True
            try:
                self.attributes("-fullscreen", True)
            except Exception:
                self._fullscreen = False
        else:
            self._fullscreen = False
            try:
                self.attributes("-fullscreen", False)
            except Exception:
                pass
            geom = self._windowed_geometry
            if geom:
                try:
                    self.after(40, lambda g=geom: self._restore_windowed_geometry(g))
                except Exception:
                    pass
        if persist:
            try:
                self.cfg.set(bool(self._fullscreen), "window", "fullscreen")
                self.cfg.save()
            except Exception:
                pass
        self._update_fullscreen_button()
        try:
            self.update_idletasks()
        except Exception:
            pass

    def _restore_windowed_geometry(self, geom: str) -> None:
        if self._fullscreen or self._closing:
            return
        try:
            self.geometry(geom)
            self.update_idletasks()
            m = re.match(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", geom)
            if m:
                w, h, tx, ty = (int(v) for v in m.groups())
                dx = self.winfo_rootx() - tx
                dy = self.winfo_rooty() - ty
                if (dx or dy) and abs(dx) <= 40 and abs(dy) <= 80:
                    self.geometry(f"{w}x{h}+{tx - dx}+{ty - dy}")
                    self.update_idletasks()
        except Exception:
            pass

    def _update_fullscreen_button(self) -> None:
        side = getattr(self, "sidebar", None)
        if side is not None and hasattr(side, "update_fullscreen_button"):
            try:
                side.update_fullscreen_button()
            except Exception:
                pass

    def _on_fullscreen_key(self, event=None):
        self.toggle_fullscreen()
        return "break"

    def _on_escape(self, event=None):
        if not self._fullscreen:
            return None
        try:
            cls = event.widget.winfo_class()
        except Exception:
            cls = ""
        if cls in ("Entry", "TEntry", "Text", "TCombobox"):
            return None
        self.set_fullscreen(False)
        return "break"

    def _on_space(self, event=None):
        try:
            cls = event.widget.winfo_class()
        except Exception:
            cls = ""
        if cls in ("Entry", "TEntry", "Text", "TCombobox"):
            return None
        self.toggle_play()
        return "break"

    # --------------------- горячие клавиши
    def _hotkey_allowed(self, event) -> bool:
        try:
            widget = event.widget
            if widget.winfo_toplevel() is not self:
                return False
            cls = widget.winfo_class()
            if isinstance(widget, ctk.CTkSlider):
                return False
        except Exception:
            return False
        if cls in ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox", "Scale", "TScale",
                   "Scrollbar", "TScrollbar"):
            return False
        return True

    def _bind_hotkeys(self) -> None:
        mapping = {
            "<Left>": lambda: self._seek_relative(-5),
            "<Right>": lambda: self._seek_relative(5),
            "<Control-Left>": lambda: self._seek_relative(-5),
            "<Control-Right>": lambda: self._seek_relative(5),
            "<Up>": lambda: self._change_volume(0.05),
            "<Down>": lambda: self._change_volume(-0.05),
            "<m>": self.toggle_mute, "<M>": self.toggle_mute,
            "<l>": self.open_lyrics, "<L>": self.open_lyrics,
            "<e>": self.open_equalizer, "<E>": self.open_equalizer,
        }
        for seq, action in mapping.items():
            try:
                self.bind_all(seq, lambda e, a=action: self._on_hotkey(e, a), add="+")
            except Exception:
                pass

    def _on_hotkey(self, event, action):
        if not self._hotkey_allowed(event):
            return None
        try:
            action()
        except Exception:
            traceback.print_exc()
        return "break"

    def _seek_relative(self, delta: float) -> None:
        track = self.current_track()
        if not track or self.playback_state not in ("playing", "paused"):
            return
        dur = float(track.get("duration") or 0) or float(self.audio.duration or 0)
        if dur <= 0:
            return
        pos = max(0.0, min(dur, float(self.audio.position or 0.0) + float(delta)))
        try:
            self.audio.seek(pos)
        except Exception:
            pass
        try:
            self.player_bar.update_progress(pos, dur)
        except Exception:
            pass
        sign = "+" if delta > 0 else "−"
        self.show_toast(f"{sign}{abs(int(delta))} с", "info")

    def _change_volume(self, delta: float) -> None:
        self.set_volume(max(0.0, min(1.0, self.volume + float(delta))))

    def _start_global_media_keys(self) -> None:
        try:
            self._media_keys = GlobalMediaKeys(lambda cmd: self.ui_queue.put(("media_key", cmd, {})))
            self._media_keys.start()
        except Exception:
            self._media_keys = None

    # --------------------- playback
    def current_track(self) -> dict[str, Any] | None:
        if not self.current_id:
            return None
        return self.library.get(self.current_id)

    # --------------------- предпросмотр 30 секунд
    def is_preview_active(self) -> bool:
        return self._preview is not None

    def preview_track(self) -> dict[str, Any] | None:
        p = self._preview
        return p.get("track") if p else None

    def display_track(self) -> dict[str, Any] | None:
        p = self._preview
        if p is not None:
            return p.get("track")
        return self.current_track()

    def preview_state_for(self, track_id: str) -> str | None:
        p = self._preview
        if p is not None and str(p.get("track_id")) == str(track_id):
            return str(p.get("state") or "")
        return None

    def _snapshot_main_playback(self) -> dict[str, Any]:
        state = str(self.playback_state or "stopped")
        tid = str(self.current_id) if self.current_id else None
        snap: dict[str, Any] = {"state": state, "track_id": tid, "position": 0.0}
        if tid and state in ("playing", "paused"):
            try:
                snap["position"] = float(self.audio.position or 0.0)
            except Exception:
                snap["position"] = 0.0
        return snap

    def _preview_refresh(self) -> None:
        self._refresh_after_playback_change()

    def toggle_preview(self, track: dict[str, Any]) -> None:
        tid = str(track.get("id") or "").strip()
        if not tid:
            return
        cur = self._preview
        if cur is not None and str(cur.get("track_id")) == tid:
            state = str(cur.get("state") or "")
            if state == "playing":
                try:
                    self.audio.pause()
                except Exception:
                    pass
                cur["state"] = "paused"
                self.playback_state = "paused"
                self._preview_refresh()
                return
            if state == "paused":
                try:
                    ok = self.audio.resume()
                except Exception:
                    ok = False
                if ok:
                    cur["state"] = "playing"
                    self.playback_state = "playing"
                self._preview_refresh()
                return
            if state == "loading":
                # повторный клик по ещё загружающемуся фрагменту — отменяем
                self._stop_preview(restore=True)
                return
        self._start_preview(track)

    def _start_preview(self, track: dict[str, Any]) -> None:
        tid = str(track.get("id") or "").strip()
        if not tid:
            return
        cur = self._preview
        if cur is not None:
            resume = cur.get("resume") or {}
        else:
            resume = self._snapshot_main_playback()
        self._preview_seq += 1
        req = self._preview_seq
        try:
            self.preview_manager.cancel()
        except Exception:
            pass
        try:
            self.audio.stop()
        except Exception:
            pass
        try:
            dur = float(track.get("duration") or 0) or 0.0
        except (TypeError, ValueError):
            dur = 0.0
        pv_dur = min(float(PREVIEW_SECONDS), dur) if dur > 0 else float(PREVIEW_SECONDS)
        if pv_dur <= 0.5:
            pv_dur = float(PREVIEW_SECONDS)
        self._preview = {
            "track_id": tid,
            "track": dict(track),
            "state": "loading",
            "resume": resume,
            "path": None,
            "request_id": req,
            "duration": pv_dur,
        }
        self.playback_state = "loading"
        try:
            self.preview_manager.start(self._preview["track"], req)
        except Exception as exc:
            self._fail_preview(str(exc))
            return
        try:
            self.player_bar.update_progress(0.0, pv_dur)
        except Exception:
            pass
        self._preview_refresh()

    def _on_preview_event(self, track_id: str, payload: dict[str, Any]) -> None:
        p = self._preview
        if p is None or str(p.get("track_id")) != str(track_id):
            return
        try:
            req = int(payload.get("request_id") or 0)
        except (TypeError, ValueError):
            req = 0
        if req != int(p.get("request_id") or 0):
            return
        state = str(payload.get("state") or "")
        if state == "error":
            self._fail_preview(str(payload.get("error") or "Не удалось загрузить фрагмент"))
            return
        if state != "ready":
            return
        path = str(payload.get("path") or "")
        if not path or not Path(path).is_file():
            self._fail_preview("Файл предпросмотра не найден")
            return
        dur = float(p.get("duration") or PREVIEW_SECONDS)
        try:
            ok = self.audio.load(path, duration=dur)
            if not ok:
                raise RuntimeError(self.audio.last_error or "Не удалось открыть фрагмент")
            self.audio.set_volume(0.0 if self.muted else self.volume)
            ok = self.audio.play()
            if not ok:
                raise RuntimeError(self.audio.last_error or "Не удалось воспроизвести фрагмент")
            if self._preview is not p:
                return
            p.update(state="playing", path=path)
            self.playback_state = "playing"
            self._preview_refresh()
        except Exception as exc:
            self._fail_preview(str(exc))

    def _fail_preview(self, message: str) -> None:
        p = self._preview
        self._preview = None
        self._preview_seq += 1
        try:
            self.preview_manager.cancel()
        except Exception:
            pass
        try:
            self.audio.stop()
        except Exception:
            pass
        self.playback_state = "stopped"
        self.show_toast(f"Предпросмотр: {message}", "error")
        resume = p.get("resume") if p else None
        if resume:
            self._restore_main_playback(resume)
        else:
            self._preview_refresh()

    def _stop_preview(self, *, restore: bool = True) -> None:
        p = self._preview
        if p is None:
            return
        resume = p.get("resume") if restore else None
        self._preview = None
        self._preview_seq += 1
        try:
            self.preview_manager.cancel()
        except Exception:
            pass
        try:
            self.audio.stop()
        except Exception:
            pass
        self.playback_state = "stopped"
        if restore and resume:
            self._restore_main_playback(resume)
        else:
            self._preview_refresh()

    def _finish_preview(self) -> None:
        if getattr(self, "_sleep_after_track", False):
            self._sleep_after_track = False
            self._sleep_deadline = None
            self._stop_preview(restore=False)
            try:
                self.player_bar.update_sleep_button()
            except Exception:
                pass
            self.show_toast("Таймер сна: воспроизведение остановлено", "info")
            return
        self._stop_preview(restore=True)

    def _restore_main_playback(self, resume: dict[str, Any]) -> None:
        state = str(resume.get("state") or "stopped")
        tid = str(resume.get("track_id") or "")
        if state == "loading" and tid and self.library.has(tid):
            if is_cached(tid):
                self._play_track(tid)
                return
            self.current_id = tid
            self.playback_state = "loading"
            self._preview_refresh()
            return
        if state in ("playing", "paused") and tid and self.library.has(tid) and is_cached(tid):
            track = self.library.get(tid) or {}
            pos = 0.0
            try:
                dur = float(track.get("duration") or 0) or 0.0
                pos = float(resume.get("position") or 0.0)
                if dur > 0:
                    pos = max(0.0, min(pos, max(0.0, dur - 0.05)))
                else:
                    pos = max(0.0, pos)
                self.audio.load(str(audio_path(tid)), duration=dur if dur > 0 else None)
                self.audio.set_volume(0.0 if self.muted else self.volume)
                ok = self.audio.play(start=pos)
                if not ok:
                    raise RuntimeError(self.audio.last_error or "Не удалось вернуть трек")
                if state == "paused":
                    self.audio.pause()
                    self.playback_state = "paused"
                else:
                    self.playback_state = "playing"
            except Exception:
                self.playback_state = "stopped"
            self._preview_refresh()
            try:
                d = float((self.library.get(tid) or {}).get("duration") or 0) or float(self.audio.duration or 0)
                if d > 0:
                    cur_pos = self.audio.position if self.playback_state == "playing" else pos
                    self.player_bar.update_progress(cur_pos, d)
            except Exception:
                pass
            return
        self.playback_state = "stopped"
        self._preview_refresh()

    # --------------------- недавно прослушанные
    def recent_ids(self) -> list[str]:
        raw = self.cfg.get("history", "recent", default=[])
        out: list[str] = []
        if isinstance(raw, list):
            for item in raw:
                tid = str(item or "")
                if tid and tid not in out and self.library.has(tid):
                    out.append(tid)
        return out

    def recent_tracks(self) -> list[dict[str, Any]]:
        return [t for tid in self.recent_ids() if (t := self.library.get(tid))]

    def _remember_recent(self, track_id: str) -> None:
        tid = str(track_id or "")
        if not tid:
            return
        raw = self.cfg.get("history", "recent", default=[])
        ids: list[str] = []
        if isinstance(raw, list):
            ids = [str(item) for item in raw if str(item or "")]
        ids = [item for item in ids if item != tid]
        ids.insert(0, tid)
        ids = ids[:60]
        try:
            self.cfg.set(ids, "history", "recent", save=True)
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_history_changed"):
            try:
                view.on_history_changed()
            except Exception:
                pass

    def clear_recent(self) -> None:
        try:
            self.cfg.set([], "history", "recent", save=True)
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_history_changed"):
            try:
                view.on_history_changed()
            except Exception:
                pass
        self.show_toast("История прослушивания очищена", "info")

    def row_state(self, track_id: str) -> str | None:
        if self._preview is not None:
            return None
        if str(track_id) != str(self.current_id):
            return None
        if self.playback_state == "playing":
            return "playing"
        if self.playback_state == "loading":
            return "loading"
        if self.playback_state == "paused":
            return "paused"
        return "current"

    def _ensure_queue(self) -> None:
        ids = [str(t["id"]) for t in self.library.all()]
        if not ids:
            self.queue = []
            self.queue_index = -1
            return
        if getattr(self, "queue_scope", "library") == "view":
            # очередь ограничена текущим плейлистом/избранным
            idset = set(ids)
            self.queue = [i for i in self.queue if i in idset]
            if self.current_id and self.current_id in self.queue:
                self.queue_index = self.queue.index(self.current_id)
            elif self.queue:
                self.queue_index = max(0, min(self.queue_index, len(self.queue) - 1))
            else:
                self.queue_index = -1
            return
        if not self.queue:
            self.queue = ids
        else:
            # keep the user's order and manual edits, only drop tracks removed from the library
            self.queue = [i for i in self.queue if i in ids]
        if self.current_id and self.current_id in self.queue:
            self.queue_index = self.queue.index(self.current_id)
        elif self.queue:
            self.queue_index = max(0, min(self.queue_index, len(self.queue) - 1))
        else:
            self.queue_index = -1

    def _resync_queue_index(self) -> None:
        if self.current_id and self.current_id in self.queue:
            self.queue_index = self.queue.index(self.current_id)
        elif self.queue:
            self.queue_index = max(0, min(self.queue_index, len(self.queue) - 1))
        else:
            self.queue_index = -1

    def move_library_track(self, track_id: str, new_index: int) -> bool:
        old_ids = [str(t["id"]) for t in self.library.all()]
        if not self.library.move_track(track_id, new_index):
            return False
        new_ids = [str(t["id"]) for t in self.library.all()]
        if getattr(self, "queue_scope", "library") == "library" and self.queue == old_ids:
            self.queue = list(new_ids)
            self._resync_queue_index()
        return True

    def move_view_track(self, mode: str, playlist_id: str | None, track_id: str, new_index: int) -> bool:
        view = self.current_view
        old_ids = None
        if view is not None and hasattr(view, "queue_ids"):
            try:
                old_ids = [str(i) for i in view.queue_ids()]
            except Exception:
                old_ids = None
        mode = str(mode)
        if mode == "favorites":
            ok = self.playlists.move_favorite(track_id, new_index)
        elif mode == "playlist" and playlist_id:
            ok = self.playlists.move_track(str(playlist_id), track_id, new_index)
        else:
            return False
        if not ok:
            return False
        if old_ids is not None and getattr(self, "queue_scope", "library") == "view" and self.queue == old_ids:
            try:
                new_ids = [str(i) for i in view.queue_ids()]
            except Exception:
                new_ids = None
            if new_ids is not None:
                self.queue = list(new_ids)
                self._resync_queue_index()
        return True

    def _play_track(self, track_id: str, *, autoplay: bool = False) -> None:
        if self._preview is not None:
            self._stop_preview(restore=False)
        tid = str(track_id)
        track = self.library.get(tid)
        if not track:
            return
        self._ensure_queue()
        if tid in self.queue:
            self.queue_index = self.queue.index(tid)
        else:
            self.queue.insert(0, tid)
            self.queue_index = 0
        self.current_id = tid
        if is_cached(tid):
            path = audio_path(tid)
            try:
                dur = float(track.get("duration") or 0) or 0.0
                self.audio.load(str(path), duration=dur if dur > 0 else None)
                self.audio.set_volume(self.volume if not self.muted else 0.0)
                ok = self.audio.play()
                if not ok:
                    raise RuntimeError(self.audio.last_error or "Не удалось запустить воспроизведение")
                if self.audio.duration <= 0 and dur > 0:
                    self.audio.duration = dur
                self.playback_state = "playing"
                self._remember_recent(tid)
            except Exception as e:
                self.playback_state = "stopped"
                self.show_toast(f"Не удалось воспроизвести: {e}", "error")
        else:
            # start download, mark loading
            self.playback_state = "loading"
            self.downloads.enqueue(track)
            if not autoplay:
                self.show_toast("Трек загружается, воспроизведение начнётся автоматически", "info")
        self._refresh_after_playback_change()

    def toggle_play(self) -> None:
        if self._preview is not None:
            p = self._preview
            state = str(p.get("state") or "")
            if state in ("playing", "paused"):
                self.toggle_preview(p.get("track") or {})
            elif state == "loading":
                self._stop_preview(restore=True)
            return
        if self.playback_state == "playing":
            try:
                self.audio.pause()
            except Exception:
                pass
            self.playback_state = "paused"
            self._refresh_after_playback_change()
            return
        if self.playback_state == "paused":
            try:
                self.audio.resume()
                self.playback_state = "playing"
            except Exception:
                self.playback_state = "paused"
            self._refresh_after_playback_change()
            return
        # stopped/loading
        if self.current_id:
            if is_cached(self.current_id):
                self._play_track(self.current_id)
            else:
                # already loading or trigger
                track = self.library.get(self.current_id)
                if track:
                    self.playback_state = "loading"
                    self.downloads.enqueue(track)
                    self._refresh_after_playback_change()
            return
        # no current: play first
        tracks = self.library.all()
        if tracks:
            self._play_track(str(tracks[0]["id"]))

    def play_prev(self) -> None:
        if self._preview is not None:
            self._stop_preview(restore=False)
        self._ensure_queue()
        if not self.queue:
            return
        if self.queue_index <= 0:
            self.queue_index = 0
        else:
            self.queue_index -= 1
        self._play_track(self.queue[self.queue_index])

    def play_next(self, *, manual: bool = True) -> None:
        if self._preview is not None:
            self._stop_preview(restore=False)
        self._ensure_queue()
        if not self.queue:
            return
        repeat = str(self.cfg.get("player", "repeat", default="off"))
        shuffle = bool(self.cfg.get("player", "shuffle", default=False))
        if shuffle and len(self.queue) > 1:
            choices = [i for i in range(len(self.queue)) if i != self.queue_index]
            self.queue_index = random.choice(choices)
        else:
            nxt = self.queue_index + 1
            if nxt >= len(self.queue):
                if repeat == "all":
                    nxt = 0
                else:
                    # end
                    if not manual:
                        self.playback_state = "stopped"
                        try:
                            self.audio.stop()
                        except Exception:
                            pass
                        self._refresh_after_playback_change()
                    return
            self.queue_index = nxt
        self._play_track(self.queue[self.queue_index])

    def _handle_track_end(self) -> None:
        # таймер сна «после текущего трека»: останавливаемся, не включая следующий
        if getattr(self, "_sleep_after_track", False):
            self._sleep_after_track = False
            self._sleep_deadline = None
            try:
                self.audio.stop()
            except Exception:
                pass
            self.playback_state = "stopped"
            self._refresh_after_playback_change()
            try:
                self.player_bar.update_sleep_button()
            except Exception:
                pass
            self.show_toast("Таймер сна: воспроизведение остановлено", "info")
            return
        repeat = str(self.cfg.get("player", "repeat", default="off"))
        if repeat == "one" and self.current_id:
            self._play_track(self.current_id)
            return
        self.play_next(manual=False)

    def seek_ratio(self, ratio: float) -> None:
        if self._preview is not None:
            p = self._preview
            dur = float(p.get("duration") or PREVIEW_SECONDS)
            pos = max(0.0, min(dur, dur * max(0.0, min(1.0, ratio))))
            try:
                self.audio.seek(pos)
            except Exception:
                pass
            try:
                self.player_bar.update_progress(pos, dur)
            except Exception:
                pass
            return
        track = self.current_track()
        if not track:
            return
        dur = float(track.get("duration") or 0) or float(self.audio.duration or 0)
        if dur <= 0:
            return
        pos = max(0.0, min(dur, dur * max(0.0, min(1.0, ratio))))
        try:
            self.audio.seek(pos)
        except Exception:
            pass
        try:
            self.player_bar.update_progress(pos, dur)
        except Exception:
            pass

    def seek_seconds(self, seconds: float) -> None:
        if self._preview is not None:
            p = self._preview
            dur = float(p.get("duration") or PREVIEW_SECONDS)
            pos = max(0.0, min(dur, float(seconds or 0.0)))
            try:
                self.audio.seek(pos)
            except Exception:
                pass
            try:
                self.player_bar.update_progress(pos, dur)
            except Exception:
                pass
            return
        track = self.current_track()
        if not track:
            return
        dur = float(track.get("duration") or 0) or float(self.audio.duration or 0)
        if dur <= 0:
            return
        pos = max(0.0, min(dur, float(seconds or 0.0)))
        try:
            self.audio.seek(pos)
        except Exception:
            pass
        try:
            self.player_bar.update_progress(pos, dur)
        except Exception:
            pass

    def set_volume(self, value: float) -> None:
        self.volume = max(0.0, min(1.0, float(value)))
        if self.volume > 0:
            self._volume_before_mute = self.volume
        try:
            self.audio.set_volume(0.0 if self.muted else self.volume)
        except Exception:
            pass
        try:
            self.cfg.set(int(round(self.volume * 100)), "player", "volume", save=False)
        except Exception:
            pass
        try:
            self.player_bar.update_playback()
        except Exception:
            pass

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        if not self.muted and self.volume <= 0:
            self.volume = self._volume_before_mute or 0.5
        try:
            self.audio.set_volume(0.0 if self.muted else self.volume)
        except Exception:
            pass
        try:
            self.player_bar.update_playback()
        except Exception:
            pass

    def toggle_shuffle(self) -> None:
        cur = bool(self.cfg.get("player", "shuffle", default=False))
        self.cfg.set(not cur, "player", "shuffle")
        self._refresh_after_playback_change()

    def cycle_repeat(self) -> None:
        cur = str(self.cfg.get("player", "repeat", default="off"))
        order = ["off", "all", "one"]
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "off"
        self.cfg.set(nxt, "player", "repeat")
        self._refresh_after_playback_change()

    def _refresh_after_playback_change(self) -> None:
        try:
            self.player_bar.update_playback()
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_playback_changed"):
            try:
                view.on_playback_changed()
            except Exception:
                pass

    # --------------------- library / search actions
    def is_in_library(self, track_id: str) -> bool:
        return self.library.has(str(track_id))

    def add_from_search(self, result: dict[str, Any]) -> None:
        track = {
            "id": str(result.get("id") or ""),
            "title": str(result.get("title") or "Без названия"),
            "uploader": str(result.get("uploader") or "Unknown"),
            "duration": _safe_int(result.get("duration"), 0),
            "url": str(result.get("url") or ""),
            "thumbnail": str(result.get("thumbnail") or ""),
        }
        if not track["id"]:
            return
        if self.library.has(track["id"]):
            self.show_toast("Этот трек уже есть в библиотеке", "info")
            return
        self.library.add(track)
        self.sidebar.refresh_stats()
        # download in background
        self.downloads.enqueue(track)
        # update views
        view = self.current_view
        if hasattr(view, "on_library_changed"):
            try:
                view.on_library_changed("added", track["id"])
            except Exception:
                pass
        if getattr(self, "current_view_name", "") == "search" and hasattr(view, "rows"):
            row = view.rows.get(track["id"])
            if row:
                try:
                    row.set_added(True)
                except Exception:
                    pass
        self.show_toast("Трек добавлен в библиотеку, загрузка началась", "success")

    def remove_track(self, track_id: str) -> None:
        tid = str(track_id)
        track = self.library.get(tid) or {"id": tid, "title": "Трек"}
        # stop if playing this track (important for Windows file locks)
        was_current = (str(self.current_id) == tid)
        if was_current:
            try:
                self.audio.stop()
            except Exception:
                pass
            self.playback_state = "stopped"
            self.current_id = None
        # remove files
        try:
            p = audio_path(tid)
            if p.exists():
                p.unlink()
        except Exception:
            pass
        try:
            t = thumb_path(tid)
            if t.exists():
                t.unlink()
        except Exception:
            pass
        # remove from library
        self.library.remove(tid)
        # remove from favorites/playlists
        try:
            valid_ids = {str(t["id"]) for t in self.library.all()}
            self.playlists.cleanup(valid_ids)
            self.sidebar.refresh_playlists()
        except Exception:
            pass
        # queue cleanup
        if tid in self.queue:
            idx = self.queue.index(tid)
            self.queue.pop(idx)
            if idx < self.queue_index:
                self.queue_index -= 1
            if self.queue:
                self.queue_index = max(0, min(self.queue_index, len(self.queue) - 1))
            else:
                self.queue_index = -1
        self.sidebar.refresh_stats()
        view = self.current_view
        if view is not None and hasattr(view, "on_library_changed"):
            try:
                view.on_library_changed("removed", tid)
            except Exception:
                pass
        self._refresh_after_playback_change()
        short = self.elide(track.get("title", ""), 250, 12)
        self.show_toast(f"«{short}» удалён из библиотеки и кэша", "success")

    def prompt_remove_track(self, track_id: str) -> None:
        """Удаление трека из библиотеки с подтверждением (контекстное меню карточек)."""
        tid = str(track_id)
        track = self.library.get(tid)
        if not track:
            return
        title = self.elide(str(track.get("title") or "Трек"), 330, 13)

        def confirm():
            self.remove_track(tid)

        self._dialog = ConfirmDialog(
            self, "Удалить трек?",
            f"Трек «{title}» будет убран из библиотеки, избранного и плейлистов, "
            "а скачанный файл — из кэша.",
            confirm_text="Удалить", on_confirm=confirm,
        )

    def track_row_clicked(self, track_id: str) -> None:
        tid = str(track_id)
        if self.current_id == tid and self.playback_state == "playing":
            self.toggle_play()
            return
        if self.current_id == tid and self.playback_state == "paused":
            self.toggle_play()
            return
        view = self.current_view
        ids: list[str] | None = None
        if view is not None and hasattr(view, "queue_ids"):
            try:
                ids = [str(i) for i in view.queue_ids()]
            except Exception:
                ids = None
        if ids:
            # играем в пределах открытого плейлиста/избранного
            self.queue = ids
            self.queue_scope = "view"
        else:
            self.queue_scope = "library"
            self.queue = [str(t["id"]) for t in self.library.all()]
        self._play_track(tid)

    def play_all(self) -> None:
        tracks = self.library.all()
        if not tracks:
            return
        self.queue_scope = "library"
        self.queue = [str(t["id"]) for t in tracks]
        self.queue_index = 0
        self._play_track(self.queue[0])

    def shuffle_play_all(self) -> None:
        tracks = self.library.all()
        if not tracks:
            return
        ids = [str(t["id"]) for t in tracks]
        random.shuffle(ids)
        self.queue_scope = "library"
        self.queue = ids
        self.queue_index = 0
        self.cfg.set(True, "player", "shuffle")
        self._play_track(self.queue[0])

    def play_collection(self, ids: list[str], *, shuffle: bool = False) -> None:
        """Запустить подборку (плейлист или избранное) в её собственной очереди."""
        valid = [str(i) for i in ids if self.library.has(str(i))]
        if not valid:
            self.show_toast("В подборке пока нет треков", "info")
            return
        if shuffle:
            random.shuffle(valid)
            self.cfg.set(True, "player", "shuffle")
        self.queue = valid
        self.queue_scope = "view"
        self.queue_index = 0
        self._play_track(self.queue[0])

    # --------------------- очередь воспроизведения
    def _present_window(self, win) -> None:
        """Показать окно поверх основного приложения с первого же нажатия."""
        if win is None:
            return

        def raise_now() -> None:
            try:
                if not win.winfo_exists():
                    return
                win.deiconify()
                win.lift()
                win.focus_force()
            except Exception:
                pass

        def drop_topmost() -> None:
            try:
                if not win.winfo_exists():
                    return
                win.attributes("-topmost", False)
            except Exception:
                pass
            raise_now()

        try:
            win.deiconify()
            win.lift()
            win.focus_force()
            # коротко «приподнимаем» окно, чтобы клик по кнопке в основном окне
            # не успел снова убрать его на задний план
            win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            win.after(40, raise_now)
            win.after(140, drop_topmost)
        except Exception:
            pass

    # --------------------- избранное и плейлисты
    def is_favorite(self, track_id: str) -> bool:
        return self.playlists.is_favorite(str(track_id))

    def _notify_favorite_changed(self, track_id: str) -> None:
        view = self.current_view
        if view is not None and hasattr(view, "on_favorite_changed"):
            try:
                view.on_favorite_changed(str(track_id))
            except Exception:
                pass
        cached_library = getattr(self, "_library_view", None)
        if cached_library is not None and cached_library is not view:
            try:
                cached_library.on_favorite_changed(str(track_id))
            except Exception:
                pass

    def toggle_favorite(self, track_id: str, *, quiet: bool = False) -> bool:
        tid = str(track_id)
        if not self.library.has(tid):
            return False
        state = self.playlists.toggle_favorite(tid)
        self._notify_favorite_changed(tid)
        if not quiet:
            if state:
                self.show_toast("Добавлено в «Мне нравится»", "success")
            else:
                self.show_toast("Убрано из «Мне нравится»", "info")
        return state

    def add_to_favorites(self, track_id: str, *, quiet: bool = False) -> bool:
        tid = str(track_id)
        if not self.library.has(tid):
            return False
        if self.playlists.is_favorite(tid):
            if not quiet:
                self.show_toast("Трек уже в «Мне нравится»", "info")
            return False
        self.playlists.add_favorite(tid)
        self._notify_favorite_changed(tid)
        if not quiet:
            self.show_toast("Добавлено в «Мне нравится»", "success")
        return True

    def open_playlist_picker(self, track_id: str) -> None:
        tid = str(track_id)
        if not self.library.has(tid):
            return
        self._dialog = PlaylistPicker(self, tid)

    def prompt_create_playlist(self) -> None:
        def submit(name: str):
            pl = self.create_playlist(name, quiet=True)
            if pl is None:
                return False
            self.switch_view(f"playlist:{pl['id']}")
            self.show_toast(f"Плейлист «{self.elide(pl['name'], 220, 12)}» создан", "success")
            return True

        self._dialog = PlaylistNameDialog(
            self, "Новый плейлист", placeholder="Например: Дорога в школу",
            submit_text="Создать", on_submit=submit,
        )

    def create_playlist(self, name: str, *, quiet: bool = False) -> dict[str, Any] | None:
        clean = " ".join(str(name or "").split())
        if not clean:
            if not quiet:
                self.show_toast("Введите название плейлиста", "error")
            return None
        pl = self.playlists.create(clean)
        self.sidebar.refresh_playlists()
        self._notify_playlist_changed(str(pl["id"]))
        if not quiet:
            self.show_toast(f"Плейлист «{self.elide(pl['name'], 220, 12)}» создан", "success")
        return pl

    def prompt_rename_playlist(self, playlist_id: str) -> None:
        pid = str(playlist_id)
        pl = self.playlists.get(pid)
        if not pl:
            return

        def submit(name: str):
            return self.rename_playlist(pid, name)

        self._dialog = PlaylistNameDialog(
            self, "Переименовать плейлист", initial=str(pl.get("name") or ""),
            placeholder="Название плейлиста", submit_text="Сохранить", on_submit=submit,
        )

    def rename_playlist(self, playlist_id: str, name: str, *, quiet: bool = False) -> bool:
        pid = str(playlist_id)
        clean = " ".join(str(name or "").split())
        pl = self.playlists.get(pid)
        if not pl:
            return False
        if not clean:
            if not quiet:
                self.show_toast("Введите название плейлиста", "error")
            return False
        if clean == pl["name"]:
            return True
        if not self.playlists.rename(pid, clean):
            return False
        self.sidebar.refresh_playlists()
        self._notify_playlist_changed(pid)
        if not quiet:
            self.show_toast("Плейлист переименован", "success")
        return True

    def prompt_delete_playlist(self, playlist_id: str) -> None:
        pid = str(playlist_id)
        pl = self.playlists.get(pid)
        if not pl:
            return
        name = str(pl.get("name") or "плейлист")

        def confirm():
            self.delete_playlist(pid)

        self._dialog = ConfirmDialog(
            self, "Удалить плейлист?",
            f"Плейлист «{self.elide(name, 330, 13)}» будет удалён. Треки останутся в библиотеке и кэше.",
            confirm_text="Удалить", on_confirm=confirm,
        )

    def delete_playlist(self, playlist_id: str, *, quiet: bool = False) -> bool:
        pid = str(playlist_id)
        removed = self.playlists.delete(pid)
        if not removed:
            return False
        self.sidebar.refresh_playlists()
        if getattr(self, "current_view_name", "") == f"playlist:{pid}":
            self.switch_view("library")
        self._notify_playlist_changed(pid)
        if not quiet:
            name = self.elide(str(removed.get("name") or "Плейлист"), 220, 12)
            self.show_toast(f"Плейлист «{name}» удалён", "info")
        return True

    def _notify_playlist_changed(self, playlist_id: str) -> None:
        pid = str(playlist_id)
        try:
            self.sidebar.refresh_stats()
        except Exception:
            pass
        view = self.current_view
        if view is None:
            return
        if getattr(self, "current_view_name", "") == f"playlist:{pid}":
            if hasattr(view, "on_playlist_updated"):
                try:
                    view.on_playlist_updated()
                except Exception:
                    pass
        if hasattr(view, "on_playlist_changed"):
            try:
                view.on_playlist_changed()
            except Exception:
                pass

    def add_to_playlist(self, playlist_id: str, track_id: str, *, quiet: bool = False) -> bool:
        pid = str(playlist_id)
        tid = str(track_id)
        if not self.library.has(tid):
            return False
        pl = self.playlists.get(pid)
        if not pl:
            if not quiet:
                self.show_toast("Плейлист не найден", "error")
            return False
        name = str(pl.get("name") or "Плейлист")
        if self.playlists.contains(pid, tid):
            if not quiet:
                self.show_toast(f"Трек уже в плейлисте «{self.elide(name, 200, 12)}»", "info")
            return False
        self.playlists.add_track(pid, tid)
        self._notify_playlist_changed(pid)
        if not quiet:
            self.show_toast(f"Добавлено в плейлист «{self.elide(name, 200, 12)}»", "success")
        return True

    def remove_from_playlist(self, playlist_id: str, track_id: str, *, quiet: bool = False) -> bool:
        pid = str(playlist_id)
        tid = str(track_id)
        if not self.playlists.remove_track(pid, tid):
            return False
        self._notify_playlist_changed(pid)
        if not quiet:
            self.show_toast("Трек убран из плейлиста", "info")
        return True

    # --------------------- перетаскивание: порядок в списке и плейлист
    def begin_track_drag(self, track_id: str, source_view=None) -> None:
        tid = str(track_id)
        track = self.library.get(tid)
        if not track:
            return
        self._stop_drop_pulse()
        self._clear_list_hover()
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            try:
                sidebar.clear_drop_highlight()
            except Exception:
                pass
        self._drop_hover_widget = None
        self._drop_hover_target = None
        view = source_view if source_view is not None else getattr(self, "current_view", None)
        can_reorder = False
        if view is not None:
            try:
                can_reorder = bool(view.can_reorder()) and tid in getattr(view, "rows", {})
            except Exception:
                can_reorder = False
        self._drag_source_view = view if can_reorder else None
        self._drag_track_id = tid
        if can_reorder and view is not None:
            try:
                view.begin_order_preview(tid)
            except Exception:  # noqa: BLE001
                pass
        try:
            self.configure(cursor="fleur")
        except Exception:
            pass
        self._show_drag_ghost(track)

    def _show_drag_ghost(self, track: dict[str, Any]) -> None:
        self._destroy_drag_ghost()
        try:
            p = self.palette
            ghost = ctk.CTkToplevel(self)
            ghost.overrideredirect(True)
            try:
                ghost.attributes("-topmost", True)
            except Exception:
                pass
            try:
                ghost.attributes("-alpha", 0.96)
            except Exception:
                pass
            self._drag_title = str(track.get("title") or "Трек")
            title = self.elide(self._drag_title, 190, 12, "bold")
            lbl = ctk.CTkLabel(
                ghost, text=f"  {title}  ↕ порядок  →  плейлист  ", font=self.font(12, "bold"),
                text_color=p.text, fg_color=p.elevated, corner_radius=10, padx=10, pady=6,
                border_width=0,
            )
            lbl.pack()
            self._drag_ghost_label = lbl
            self._drag_ghost = ghost
            try:
                ghost.lift()
            except Exception:
                pass
        except Exception:
            self._drag_ghost = None
            self._drag_ghost_label = None

    def _find_drop_target(self, x_root: int, y_root: int) -> tuple[Any, Any]:
        """Найти кнопку-цель (плейлист или «Мне нравится») под курсором.

        Проверяем координаты кнопок напрямую: так на результат не влияет
        прозрачный слой со снегом и внутренние canvas-виджеты CustomTkinter.
        """
        sidebar = getattr(self, "sidebar", None)
        if sidebar is None:
            return None, None
        candidates: list[Any] = []
        candidates.extend(getattr(sidebar, "_nav_buttons", {}).values())
        candidates.extend(getattr(sidebar, "_playlist_buttons", {}).values())
        for btn in candidates:
            if getattr(btn, "_drop_target", None) is None:
                continue
            try:
                if not btn.winfo_exists() or not btn.winfo_ismapped():
                    continue
                bx, by = btn.winfo_rootx(), btn.winfo_rooty()
                bw, bh = btn.winfo_width(), btn.winfo_height()
                if bx <= x_root <= bx + bw and by <= y_root <= by + bh:
                    return btn, btn._drop_target
            except Exception:
                continue
        return None, None

    def _find_list_drop_target(self, x_root: int, y_root: int):
        """Найти строку списка под курсором и позицию вставки перетаскиваемого трека."""
        view = getattr(self, "_drag_source_view", None)
        dragged = getattr(self, "_drag_track_id", None)
        if view is None or dragged is None:
            return None
        try:
            if not view.winfo_exists():
                return None
        except Exception:
            return None
        rows = getattr(view, "rows", None) or {}
        order = [str(k) for k in rows.keys()]
        if dragged not in order:
            return None
        orig = order.index(dragged)
        # Курсор над видимой «щелью» — цель прямо задана позицией вставки.
        ph = getattr(view, "_order_placeholder", None)
        if ph is not None and getattr(view, "_order_preview_active", False):
            try:
                if ph.winfo_exists() and ph.winfo_ismapped():
                    px, py = ph.winfo_rootx(), ph.winfo_rooty()
                    pw, phh = ph.winfo_width(), ph.winfo_height()
                    if px <= x_root <= px + pw and py <= y_root <= py + phh:
                        return ph, int(view._order_preview_index or 0), "before"
            except Exception:  # noqa: BLE001
                pass
        for rid, row in rows.items():
            rid = str(rid)
            try:
                if not row.winfo_exists() or not row.winfo_ismapped():
                    continue
                rx, ry = row.winfo_rootx(), row.winfo_rooty()
                rw, rh = row.winfo_width(), row.winfo_height()
            except Exception:
                continue
            if rx <= x_root <= rx + rw and (ry - 5) <= y_root <= (ry + rh + 5):
                if rid == dragged:
                    return None
                remaining = [i for i in order if i != dragged]
                if rid not in remaining:
                    continue
                ti = remaining.index(rid)
                if y_root < ry + rh / 2.0:
                    new_index, pos = ti, "before"
                else:
                    new_index, pos = ti + 1, "after"
                if new_index == orig:
                    return None
                return row, int(new_index), pos
        return None

    def _update_list_hover(self, info) -> None:
        if info is None:
            self._clear_list_hover()
            return
        row, new_index, pos = info
        if row is self._list_hover_row and new_index == self._list_hover_index and pos == self._list_hover_pos:
            return
        self._clear_list_hover()
        try:
            row.set_order_hover(pos)
        except Exception:
            pass
        self._list_hover_row = row
        self._list_hover_index = new_index
        self._list_hover_pos = pos
        view = getattr(self, "_drag_source_view", None)
        if view is not None:
            try:
                view.update_order_preview(str(self._drag_track_id or ""), int(new_index))
            except Exception:  # noqa: BLE001
                pass

    def _clear_list_hover(self) -> None:
        row = getattr(self, "_list_hover_row", None)
        if row is not None:
            try:
                row.set_order_hover(None)
            except Exception:
                pass
        view = getattr(self, "_drag_source_view", None)
        if view is not None:
            try:
                view.end_order_preview()
            except Exception:  # noqa: BLE001
                pass
        self._list_hover_row = None
        self._list_hover_index = None
        self._list_hover_pos = None

    def _set_drag_ghost_hover(self, target, list_info=None) -> None:
        lbl = self._drag_ghost_label
        if lbl is None:
            return
        p = self.palette
        try:
            if list_info is not None:
                _row, new_index, _pos = list_info
                lbl.configure(
                    text=f"  Отпустите — поставить на место {int(new_index) + 1}  ",
                    fg_color=p.accent_soft, text_color=p.accent_text,
                    border_width=2, border_color=p.accent,
                )
            elif target:
                name = str(target[2] or "плейлист")
                lbl.configure(
                    text=f"  Отпустите → «{self.elide(name, 150, 12, 'bold')}»  ",
                    fg_color=p.accent_soft, text_color=p.accent_text,
                    border_width=2, border_color=p.accent,
                )
            else:
                title = self.elide(self._drag_title, 190, 12, "bold")
                lbl.configure(
                    text=f"  {title}  ↕ порядок  →  плейлист  ",
                    fg_color=p.elevated, text_color=p.text, border_width=0,
                )
        except Exception:
            pass

    def _update_drop_hover(self, x_root: int, y_root: int) -> tuple[Any, Any]:
        widget, target = self._find_drop_target(x_root, y_root)
        if widget is self._drop_hover_widget and target == self._drop_hover_target:
            return widget, target
        self._stop_drop_pulse()
        self._drop_hover_widget = widget
        self._drop_hover_target = target
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            try:
                sidebar.clear_drop_highlight()
            except Exception:
                pass
        if widget is not None and target is not None and sidebar is not None:
            try:
                sidebar._apply_drop_highlight(widget, target, 0.0)
            except Exception:
                pass
            self._start_drop_pulse()
        return widget, target

    def _start_drop_pulse(self) -> None:
        self._stop_drop_pulse()
        self._drop_pulse_t0 = time.perf_counter()
        try:
            self._drop_pulse_job = self.after(33, self._pulse_drop_tick)
        except Exception:
            self._drop_pulse_job = None

    def _pulse_drop_tick(self) -> None:
        self._drop_pulse_job = None
        t0 = time.perf_counter()
        if self._drag_track_id is None or self._drop_hover_widget is None:
            return
        t = t0 - self._drop_pulse_t0
        # плавная волна 0..1 (период ~1.3 с), а не резкое переключение цветов
        k = 0.5 - 0.5 * math.cos(t * (math.tau / 1.3))
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            try:
                sidebar._apply_drop_highlight(
                    self._drop_hover_widget, self._drop_hover_target, k,
                )
            except Exception:
                pass
        try:
            elapsed = time.perf_counter() - t0
            self._drop_pulse_job = self.after(max(8, int(33 - elapsed * 1000.0)), self._pulse_drop_tick)
        except Exception:
            self._drop_pulse_job = None

    def _stop_drop_pulse(self) -> None:
        job = self._drop_pulse_job
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._drop_pulse_job = None

    def update_track_drag(self, x_root: int, y_root: int) -> None:
        ghost = getattr(self, "_drag_ghost", None)
        if ghost is not None:
            try:
                # lift() здесь сбрасывает позицию окна на Windows, поэтому двигаем только geometry()
                ghost.geometry(f"+{int(x_root) + 16}+{int(y_root) + 16}")
            except Exception:
                pass
        _widget, target = self._update_drop_hover(int(x_root), int(y_root))
        list_info = None
        if target is None:
            list_info = self._find_list_drop_target(int(x_root), int(y_root))
        self._update_list_hover(list_info)
        self._set_drag_ghost_hover(target, list_info)

    def finish_track_drag(self, x_root: int, y_root: int, track_id: str) -> None:
        widget, target = self._find_drop_target(x_root, y_root)
        view = getattr(self, "_drag_source_view", None)
        list_info = None
        if target is None and view is not None:
            list_info = self._find_list_drop_target(x_root, y_root)
        self._stop_drop_pulse()
        self._clear_list_hover()
        self._drop_hover_widget = None
        self._drop_hover_target = None
        self._drag_track_id = None
        self._drag_source_view = None
        self._destroy_drag_ghost()
        sidebar = getattr(self, "sidebar", None)
        if sidebar is not None:
            try:
                sidebar.clear_drop_highlight()
            except Exception:
                pass
        try:
            self.configure(cursor="")
        except Exception:
            pass
        if target:
            kind = target[0]
            ok = False
            if kind == "playlist":
                ok = self.add_to_playlist(str(target[1]), str(track_id))
            elif kind == "favorites":
                ok = self.add_to_favorites(str(track_id))
            if ok and widget is not None and sidebar is not None:
                try:
                    sidebar.flash_drop_success(widget, target)
                except Exception:
                    pass
            return
        if list_info is not None and view is not None:
            _row, new_index, _pos = list_info
            try:
                view.reorder_track(str(track_id), int(new_index))
            except Exception:
                pass

    def _destroy_drag_ghost(self) -> None:
        ghost = getattr(self, "_drag_ghost", None)
        if ghost is not None:
            try:
                ghost.destroy()
            except Exception:
                pass
        self._drag_ghost = None
        self._drag_ghost_label = None

    # --------------------- search
    def recent_searches(self) -> list[str]:
        raw = self.cfg.get("history", "searches", default=[])
        out: list[str] = []
        if isinstance(raw, list):
            for item in raw:
                q = " ".join(str(item or "").split())[:200]
                if q and q.lower() not in {s.lower() for s in out}:
                    out.append(q)
                if len(out) >= 12:
                    break
        return out

    def _remember_search(self, query: str) -> None:
        q = " ".join(str(query or "").split())[:200]
        if not q:
            return
        items = [s for s in self.recent_searches() if s.lower() != q.lower()]
        items.insert(0, q)
        items = items[:12]
        try:
            self.cfg.set(items, "history", "searches", save=True)
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_searches_changed"):
            try:
                view.on_searches_changed()
            except Exception:
                pass

    def clear_searches(self) -> None:
        try:
            self.cfg.set([], "history", "searches", save=True)
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_searches_changed"):
            try:
                view.on_searches_changed()
            except Exception:
                pass
        self.show_toast("Недавние запросы очищены", "info")

    def _reset_search_state(self) -> None:
        self.search_state.update({
            "query": "",
            "loading": False,
            "error": "",
            "results": [],
            "searched": False,
            "request_id": int(self.search_state.get("request_id", 0)) + 1,
        })

    def clear_search(self) -> None:
        self._reset_search_state()
        view = self.current_view
        if view is not None and hasattr(view, "on_search_updated"):
            try:
                view.on_search_updated()
            except Exception:
                pass

    def start_search(self, query: str) -> None:
        q = " ".join(str(query or "").split())
        if not q:
            return
        self._remember_search(q)
        req_id = int(self.search_state.get("request_id", 0)) + 1
        self.search_state.update({"query": q, "loading": True, "error": "", "results": [], "searched": True, "request_id": req_id})
        if getattr(self, "current_view_name", "") != "home" or self.current_view is None:
            self.switch_view("home")
        # notify view
        view = self.current_view
        if hasattr(view, "on_search_updated"):
            try:
                view.on_search_updated()
            except Exception:
                pass

        def worker():
            try:
                proxy = self.cfg.effective_proxy()
                results = search_youtube(q, proxy_url=proxy, limit=10)
                self.ui_queue.put(("search", req_id, {"results": results, "error": ""}))
            except Exception as e:
                self.ui_queue.put(("search", req_id, {"results": [], "error": str(e)}))

        threading.Thread(target=worker, daemon=True).start()

    def _prefetch_library_thumbs(self) -> None:
        proxy = self.cfg.effective_proxy()
        for track in self.library.all():
            tid = str(track.get("id") or "").strip()
            if not tid:
                continue
            tp = thumb_path(tid)
            if tp.exists() and tp.stat().st_size > 1000:
                continue
            remote = str(track.get("thumbnail") or "")

            def worker(tid=tid, remote=remote):
                try:
                    from .yt import _download_thumb
                    path = _download_thumb(tid, remote, proxy)
                    if path:
                        self.ui_queue.put(("cover", tid, {}))
                except Exception:
                    pass

            threading.Thread(target=worker, daemon=True, name="sonora-thumb").start()

    def _prefetch_search_thumbs(self, results: list[dict[str, Any]]) -> None:
        proxy = self.cfg.effective_proxy()
        items = []
        for r in results:
            if not isinstance(r, dict):
                continue
            tid = str(r.get("id") or "").strip()
            if not tid:
                continue
            items.append((tid, str(r.get("thumbnail") or "")))
        if not items:
            return

        def worker(tid: str, remote: str) -> None:
            try:
                from .yt import _download_thumb
                path = _download_thumb(tid, remote, proxy)
                if path:
                    self.ui_queue.put(("search_thumb", tid, {}))
            except Exception:
                pass

        # small bounded fan-out
        for tid, remote in items:
            threading.Thread(target=worker, args=(tid, remote), daemon=True, name="sonora-thumb").start()

    # --------------------- appearance/profile actions (called by settings views)
    def set_theme(self, theme_id: str) -> None:
        self.cfg.set(str(theme_id), "theme")
        self._rebuild_appearance()

    def set_accent(self, hex_color: str) -> None:
        hx = valid_hex(hex_color)
        if not hx:
            return
        self.cfg.set(hx, "accent")
        self._rebuild_appearance()

    def set_background_file(self, path: str) -> None:
        src = Path(path)
        if not src.exists():
            return
        BACKGROUNDS_DIR.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower() or ".png"
        name = f"bg_{int(time.time())}{ext}"
        dst = BACKGROUNDS_DIR / name
        try:
            shutil.copy2(src, dst)
        except Exception as e:
            self.show_toast(f"Не удалось скопировать фон: {e}", "error")
            return
        rel = str(dst.relative_to(BASE_DIR)).replace("\\", "/")
        self.cfg.set(rel, "background", "path")
        self._rebuild_appearance()

    def remove_background(self) -> None:
        self.cfg.set("", "background", "path")
        self._rebuild_appearance()

    def apply_background_tuning(self, dim: int, transp: int) -> None:
        self.cfg.set(int(dim), "background", "dim", save=False)
        self.cfg.set(int(transp), "background", "card_transparency", save=True)
        self._rebuild_appearance()

    def reset_appearance(self) -> None:
        self.cfg.set("midnight", "theme", save=False)
        self.cfg.set("#1DB954", "accent", save=False)
        self.cfg.set("", "background", "path", save=False)
        self.cfg.set(55, "background", "dim", save=False)
        self.cfg.set(0, "background", "card_transparency", save=True)
        self._rebuild_appearance()
        self.show_toast("Оформление сброшено", "success")

    def copy_avatar(self, path: str) -> str | None:
        src = Path(path)
        if not src.exists():
            return None
        AVATARS_DIR.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower() or ".png"
        name = f"avatar_{int(time.time())}{ext}"
        dst = AVATARS_DIR / name
        try:
            shutil.copy2(src, dst)
        except Exception:
            return None
        return str(dst.relative_to(BASE_DIR)).replace("\\", "/")

    def update_profile(self, nickname: str, avatar_preset: int, avatar_path: str) -> None:
        self.cfg.set(str(nickname).strip()[:32] or "Меломан", "profile", "nickname", save=False)
        self.cfg.set(int(avatar_preset) % 6, "profile", "avatar_preset", save=False)
        self.cfg.set(str(avatar_path or ""), "profile", "avatar_path", save=True)
        try:
            self.sidebar.refresh_stats()
        except Exception:
            pass
        view = self.current_view
        if view is not None and hasattr(view, "on_profile_changed"):
            try:
                view.on_profile_changed()
            except Exception:
                pass

    def set_proxy(self, url: str) -> None:
        self.cfg.set(str(url or "").strip(), "network", "proxy_url")
        self._refresh_proxy_status(force=False, announce=False)

    def set_auto_proxy(self, enabled: bool) -> None:
        value = bool(enabled)
        self.cfg.set(value, "network", "auto_proxy")
        self._refresh_proxy_status(force=value, announce=False)

    def proxy_ui_state(self) -> dict[str, Any]:
        return dict(self._proxy_ui)

    def find_local_proxy(self) -> None:
        if self._closing:
            return
        manual = str(self.cfg.get("network", "proxy_url", default="") or "").strip()
        if manual:
            self._refresh_proxy_status(force=False, announce=True)
            return
        if not bool(self.cfg.get("network", "auto_proxy", default=True)):
            self.show_toast("Включите автоподхват, чтобы искать локальный прокси", "info")
            return
        self._refresh_proxy_status(force=True, announce=True)

    def _refresh_proxy_status(self, *, force: bool = False, announce: bool = False) -> None:
        if getattr(self, "_closing", False):
            return
        manual = str(self.cfg.get("network", "proxy_url", default="") or "").strip()
        auto = bool(self.cfg.get("network", "auto_proxy", default=True))
        self._proxy_scan_seq += 1
        seq = self._proxy_scan_seq
        if manual:
            self._proxy_scanning = False
            self._set_proxy_ui_state("manual", manual, announce=announce)
            return
        if not auto:
            self._proxy_scanning = False
            self._set_proxy_ui_state("disabled", "", announce=announce)
            return
        if self._proxy_scanning and not force:
            return
        self._proxy_scanning = True
        self._set_proxy_ui_state("searching", "", announce=False)

        def worker() -> None:
            try:
                url = detect_local_proxy_cached(force=force)
            except Exception:  # noqa: BLE001
                url = ""
            try:
                self.ui_queue.put(("proxy_status", seq, {"url": url, "announce": bool(announce)}))
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=worker, daemon=True, name="sonora-proxy-scan").start()

    def _on_proxy_status_event(self, seq: int, payload: dict[str, Any]) -> None:
        if seq != self._proxy_scan_seq:
            return
        self._proxy_scanning = False
        manual = str(self.cfg.get("network", "proxy_url", default="") or "").strip()
        auto = bool(self.cfg.get("network", "auto_proxy", default=True))
        announce = bool(payload.get("announce"))
        url = str(payload.get("url") or "").strip()
        if manual:
            self._set_proxy_ui_state("manual", manual, announce=announce)
        elif not auto:
            self._set_proxy_ui_state("disabled", "", announce=announce)
        elif url:
            self._set_proxy_ui_state("found", url, announce=announce)
        else:
            self._set_proxy_ui_state("none", "", announce=announce)

    def _set_proxy_ui_state(self, state: str, url: str = "", *, announce: bool = False) -> None:
        url = str(url or "").strip()
        toast: tuple[str, str] | None = None
        if state == "manual":
            message = f"Используется ручной прокси: {url} — он важнее автоподхвата"
            tone = "accent"
            toast = ("Используется ручной прокси — он важнее автоподхвата", "info")
        elif state == "disabled":
            message = "Автоподхват выключен — используется прямое подключение"
            tone = "faint"
            toast = ("Автоподхват выключен", "info")
        elif state == "searching":
            message = "Ищу локальный прокси на компьютере…"
            tone = "muted"
        elif state == "found":
            message = f"Найден локальный прокси: {url} — используется для поиска и загрузок"
            tone = "success"
            toast = (f"Найден локальный прокси: {url}", "success")
        elif state == "none":
            message = "Локальный прокси не найден — прямое подключение. Введите адрес вручную или запустите прокси-клиент."
            tone = "muted"
            toast = ("Локальный прокси не найден", "info")
        else:
            message = ""
            tone = "muted"
        payload = {"state": state, "url": url, "message": message, "tone": tone}
        self._proxy_ui = payload
        view = getattr(self, "current_view", None)
        if view is not None and hasattr(view, "on_proxy_status"):
            try:
                view.on_proxy_status(dict(payload))
            except Exception:  # noqa: BLE001
                pass
        if announce and toast is not None:
            self.show_toast(toast[0], toast[1])

    def _sync_snow(self) -> None:
        if self._snow is not None:
            try:
                self._snow.stop()
            except Exception:
                pass
            self._snow = None
        if self.holiday:
            try:
                self._snow = SnowOverlay(self)
                self._snow.set_animated(self.animations)
            except Exception:
                self._snow = None

    def set_holiday(self, enabled: bool) -> None:
        self.holiday = bool(enabled)
        self.cfg.set(self.holiday, "festive", "holiday")
        self._rebuild_appearance()

    def set_animations(self, enabled: bool) -> None:
        self.animations = bool(enabled)
        self.cfg.set(self.animations, "festive", "animations")
        if self._snow is not None:
            try:
                self._snow.set_animated(self.animations)
            except Exception:
                pass
        try:
            self.player_bar._start_anim()
        except Exception:
            pass
        try:
            icon = getattr(self.sidebar, "snow_label", None)
            if icon is not None:
                icon.set_animated(self.animations)
        except Exception:
            pass

    def _rebuild_appearance(self) -> None:
        # rebuild palette/assets and redraw current view
        self._build_palette_and_assets()
        try:
            self.configure(fg_color=self.palette.page_bg)
            self.main.configure(fg_color=self.palette.page_bg)
            self.content_host.configure(fg_color=self.palette.page_bg)
        except Exception:
            pass
        # rebuild full UI for simplicity/consistency
        try:
            # preserve current view name
            name = getattr(self, "current_view_name", "home")
            # rebuild sidebar and player bar
            try:
                icon = getattr(self.sidebar, "snow_label", None)
                if icon is not None:
                    icon.stop()
            except Exception:
                pass
            try:
                self.player_bar.stop_animation()
            except Exception:
                pass
            try:
                self.sidebar.destroy()
            except Exception:
                pass
            try:
                self.player_bar.destroy()
            except Exception:
                pass
            self.sidebar = Sidebar(self)
            self.sidebar.grid(row=0, column=0, sticky="nsw")
            self.player_bar = PlayerBar(self)
            self.player_bar.grid(row=1, column=0, columnspan=2, sticky="ew")
            if not self.holiday:
                self._sync_snow()
            elif self._snow is None:
                self._sync_snow()
            else:
                self._snow.set_animated(self.animations)
                self._snow.refresh_colors()
            self.switch_view(name, force=True)
            self.player_bar.update_playback()
        except Exception:
            traceback.print_exc()

    # --------------------- текст песни
    def open_lyrics(self) -> None:
        win = self._lyrics_window
        if win is not None:
            try:
                if win.winfo_exists():
                    self._present_window(win)
                    win.on_track_changed()
                    return
            except Exception:
                pass
            self._lyrics_window = None
        self._lyrics_window = LyricsWindow(self, self.current_track(), self._on_lyrics_closed)
        self._present_window(self._lyrics_window)
        try:
            self.player_bar.update_feature_buttons()
        except Exception:
            pass

    def _on_lyrics_closed(self) -> None:
        self._lyrics_window = None
        try:
            self.player_bar.update_feature_buttons()
        except Exception:
            pass

    def request_lyrics(self, track_id: str, *, force: bool = False) -> None:
        tid = str(track_id or "")
        if not tid:
            return
        track = self.library.get(tid)
        if not track:
            try:
                self.ui_queue.put(("lyrics", tid, {"data": None}))
            except Exception:
                pass
            return
        stale_cached: dict | None = None
        if not force:
            cached = load_cached_lyrics(LYRICS_DIR, tid)
            if cached is not None:
                try:
                    cached_ver = int(cached.get("format_version") or 0)
                except (TypeError, ValueError):
                    cached_ver = 0
                if cached_ver >= LYRICS_FORMAT_VERSION:
                    try:
                        self.ui_queue.put(("lyrics", tid, {"data": cached}))
                    except Exception:
                        pass
                    return
                # Старый кэш мог содержать сдвинутые метки времени: сначала
                # пробуем получить свежий текст, а старый показываем только
                # как запасной вариант, если сеть не ответила.
                stale_cached = cached
        if tid in self._lyrics_pending:
            return
        self._lyrics_pending.add(tid)
        proxy = self.cfg.effective_proxy()

        def worker():
            data = None
            try:
                data = fetch_lyrics(track, proxy)
                if data and data.get("found"):
                    save_cached_lyrics(LYRICS_DIR, tid, data)
            except Exception:
                data = None
            if data is None and stale_cached is not None:
                data = stale_cached
            try:
                self.ui_queue.put(("lyrics", tid, {"data": data}))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True, name="sonora-lyrics").start()

    # --------------------- эквалайзер
    def open_equalizer(self) -> None:
        win = self._eq_window
        if win is not None:
            try:
                if win.winfo_exists():
                    self._present_window(win)
                    win.refresh()
                    return
            except Exception:
                pass
            self._eq_window = None
        self._eq_window = EqualizerWindow(self, self._on_eq_closed)
        self._present_window(self._eq_window)
        try:
            self.player_bar.update_feature_buttons()
        except Exception:
            pass

    def _on_eq_closed(self) -> None:
        self._eq_window = None
        try:
            self.player_bar.update_feature_buttons()
        except Exception:
            pass

    # --------------------- таймер сна
    def open_sleep_menu(self) -> None:
        p = self.palette
        btn = getattr(getattr(self, "player_bar", None), "sleep_btn", None)
        old_menu = getattr(self, "_sleep_menu", None)
        if old_menu is not None:
            try:
                old_menu.destroy()
            except Exception:
                pass
        menu = tk.Menu(
            self, tearoff=0, bg=p.elevated, fg=p.text,
            activebackground=p.accent_soft, activeforeground=p.accent_text,
            bd=0, relief="flat", font=("Segoe UI", 10),
        )
        self._sleep_menu = menu
        active = self._sleep_deadline is not None or self._sleep_after_track
        if self._sleep_deadline is not None:
            left = max(0.0, float(self._sleep_deadline) - time.monotonic())
            menu.add_command(
                label=f"Осталось {int(left // 60)}:{int(left % 60):02d}",
                state="disabled",
            )
        elif self._sleep_after_track:
            menu.add_command(label="Остановка после текущего трека", state="disabled")
        if active:
            menu.add_command(label="Выключить таймер", command=lambda: self.set_sleep_timer(None))
            menu.add_separator()
        for minutes, label in (
            (15, "Через 15 минут"),
            (30, "Через 30 минут"),
            (45, "Через 45 минут"),
            (60, "Через 1 час"),
            (120, "Через 2 часа"),
        ):
            menu.add_command(label=label, command=lambda m=minutes: self.set_sleep_timer(m))
        menu.add_separator()
        menu.add_command(label="После текущего трека", command=lambda: self.set_sleep_timer(None, after_track=True))
        try:
            menu.update_idletasks()
            if btn is not None:
                x = int(btn.winfo_rootx())
                y = int(btn.winfo_rooty()) - int(menu.winfo_reqheight())
            else:
                x = int(self.winfo_rootx()) + 200
                y = int(self.winfo_rooty()) + 200
            menu.tk_popup(x, max(0, y))
        except Exception:
            pass
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def set_sleep_timer(self, minutes: int | float | None, *, after_track: bool = False) -> None:
        was_active = self._sleep_deadline is not None or self._sleep_after_track
        self._sleep_deadline = None
        self._sleep_after_track = False
        self._sleep_tip_last = 0.0
        if after_track:
            self._sleep_after_track = True
            self.show_toast("Таймер сна: остановка после текущего трека", "info")
        elif minutes is not None:
            mins = max(0.01, float(minutes))
            self._sleep_deadline = time.monotonic() + mins * 60.0
            if mins >= 60 and abs(mins % 60) < 1e-6:
                label = f"{int(mins // 60)} ч"
            else:
                label = f"{int(round(mins))} мин"
            self.show_toast(f"Таймер сна: выключится через {label}", "info")
        elif was_active:
            self.show_toast("Таймер сна выключен", "info")
        try:
            self.player_bar.update_sleep_button()
        except Exception:
            pass

    def _sleep_tick(self) -> None:
        deadline = self._sleep_deadline
        if deadline is None:
            return
        now = time.monotonic()
        if now >= deadline:
            self._sleep_deadline = None
            self._sleep_after_track = False
            if self.playback_state == "playing":
                try:
                    self.audio.pause()
                except Exception:
                    pass
                self.playback_state = "paused"
                if self._preview is not None:
                    self._preview["state"] = "paused"
                self._refresh_after_playback_change()
            try:
                self.player_bar.update_sleep_button()
            except Exception:
                pass
            self.show_toast("Таймер сна: воспроизведение остановлено", "info")
            return
        if now - self._sleep_tip_last >= 1.0:
            self._sleep_tip_last = now
            try:
                self.player_bar.update_sleep_button()
            except Exception:
                pass

    def apply_equalizer_preset(self, preset_id: str) -> None:
        pid = str(preset_id or "off")
        if pid not in EQ_PRESETS:
            pid = "off"
        vals = preset_values(pid)
        self._apply_equalizer(pid, int(vals["bass"]), int(vals["mid"]), int(vals["treble"]))

    def apply_equalizer_values(self, bass: Any, mid: Any, treble: Any) -> None:
        b, m, t = clamp_band(bass), clamp_band(mid), clamp_band(treble)
        pid = find_matching_preset(b, m, t)
        self._apply_equalizer(pid, b, m, t)

    def _apply_equalizer(self, preset_id: str, bass: int, mid: int, treble: int) -> None:
        b, m, t = clamp_band(bass), clamp_band(mid), clamp_band(treble)
        if (preset_id, b, m, t) == (self.eq_preset, self.eq_bass, self.eq_mid, self.eq_treble):
            return
        if preset_id in EQ_PRESETS or preset_id == "custom":
            self.eq_preset = preset_id
        else:
            self.eq_preset = "custom"
        self.eq_bass, self.eq_mid, self.eq_treble = b, m, t
        filt = make_filter(b, m, t)
        try:
            self.audio.set_eq_filter(filt)
        except Exception as exc:
            self.show_toast(f"Не удалось применить эквалайзер: {exc}", "error")
            return
        try:
            self.cfg.set(self.eq_preset, "player", "eq_preset", save=False)
            self.cfg.set(b, "player", "eq_bass", save=False)
            self.cfg.set(m, "player", "eq_mid", save=False)
            self.cfg.set(t, "player", "eq_treble", save=True)
        except Exception:
            pass
        if getattr(self.audio, "last_error", ""):
            self.show_toast(f"Эквалайзер не применён: {self.audio.last_error}", "error")
        try:
            self.player_bar.update_playback()
        except Exception:
            pass
        win = self._eq_window
        if win is not None:
            try:
                if win.winfo_exists():
                    win.refresh()
            except Exception:
                pass
        if self.eq_preset == "off":
            self.show_toast("Эквалайзер выключен", "info")
        elif self.eq_preset in EQ_PRESETS:
            self.show_toast(f"Эквалайзер: {EQ_PRESETS[self.eq_preset]['name']}", "success")
        else:
            self.show_toast("Эквалайзер: свои настройки", "info")

    # --------------------- download events / UI queue
    def _emit_event(self, kind: str, track_id: str, payload: dict[str, Any]) -> None:
        try:
            self.ui_queue.put((kind, track_id, payload))
        except Exception:
            pass

    def _pump_events(self) -> None:
        if self._closing:
            return
        processed = 0
        while processed < 60:
            try:
                item = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            processed += 1
            try:
                self._handle_ui_event(item)
            except Exception:
                traceback.print_exc()
        if not self._closing:
            try:
                self._pump_job = self.after(45, self._pump_events)
            except Exception:
                self._pump_job = None

    def _handle_ui_event(self, item: tuple) -> None:
        kind = item[0]
        if kind == "download":
            _, track_id, st = item
            self._on_download_event(str(track_id), st or {})
        elif kind == "cover":
            _, track_id, _payload = item
            tid = str(track_id)
            view = self.current_view
            if view is not None and hasattr(view, "on_cover_ready"):
                try:
                    view.on_cover_ready(tid)
                except Exception:
                    pass
            cached_home = getattr(self, "_home_view", None)
            if cached_home is not None and cached_home is not view:
                try:
                    cached_home.on_cover_ready(tid)
                except Exception:
                    pass
            cached_library = getattr(self, "_library_view", None)
            if cached_library is not None and cached_library is not view:
                try:
                    cached_library.on_cover_ready(tid)
                except Exception:
                    pass
            if tid == self.current_id:
                try:
                    self.player_bar.update_playback()
                except Exception:
                    pass
        elif kind == "search_thumb":
            _, track_id, _payload = item
            tid = str(track_id)
            view = self.current_view
            if view is not None and hasattr(view, "on_search_thumb"):
                try:
                    view.on_search_thumb(tid)
                except Exception:
                    pass
        elif kind == "search":
            _, req_id, payload = item
            if int(req_id) != int(self.search_state.get("request_id", 0)):
                return
            self.search_state["loading"] = False
            self.search_state["error"] = str((payload or {}).get("error") or "")
            self.search_state["results"] = list((payload or {}).get("results") or [])
            view = self.current_view
            if hasattr(view, "on_search_updated"):
                try:
                    view.on_search_updated()
                except Exception:
                    pass
            if self.search_state["error"]:
                self.show_toast("Ошибка поиска. Проверьте интернет/прокси.", "error")
            else:
                self._prefetch_search_thumbs(self.search_state["results"])
        elif kind == "lyrics":
            _, track_id, payload = item
            tid = str(track_id)
            self._lyrics_pending.discard(tid)
            win = self._lyrics_window
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.show_lyrics(tid, (payload or {}).get("data"))
                except Exception:
                    traceback.print_exc()
        elif kind == "preview":
            _, track_id, payload = item
            self._on_preview_event(str(track_id), payload or {})
        elif kind == "media_key":
            _, cmd, _payload = item
            cmd = str(cmd or "")
            if cmd == "toggle":
                self.toggle_play()
            elif cmd == "next":
                self.play_next()
            elif cmd == "prev":
                self.play_prev()
        elif kind == "proxy_status":
            _, seq, payload = item
            self._on_proxy_status_event(int(seq), payload or {})

    def _on_download_event(self, track_id: str, status: dict[str, Any]) -> None:
        tid = str(track_id)
        state = str(status.get("state") or "")
        # Update library view row if present
        view = self.current_view
        if view is not None and hasattr(view, "on_download_event"):
            try:
                view.on_download_event(tid, status)
            except Exception:
                pass
        cached_library = getattr(self, "_library_view", None)
        if cached_library is not None and cached_library is not view:
            try:
                cached_library.on_download_event(tid, status)
            except Exception:
                pass
        # If this track finished downloading and it's the one we want to play
        if state == "done":
            try:
                self.sidebar.refresh_stats()
            except Exception:
                pass
            # if it was loading/current, start playback (не мешая предпросмотру)
            if self._preview is None and self.current_id == tid and self.playback_state == "loading":
                try:
                    if is_cached(tid):
                        track = self.library.get(tid) or {}
                        dur = float(track.get("duration") or 0) or 0.0
                        self.audio.load(str(audio_path(tid)), duration=dur if dur > 0 else None)
                        self.audio.set_volume(0.0 if self.muted else self.volume)
                        ok = self.audio.play()
                        if not ok:
                            raise RuntimeError(self.audio.last_error or "Не удалось запустить воспроизведение")
                        if self.audio.duration <= 0 and dur > 0:
                            self.audio.duration = dur
                        self.playback_state = "playing"
                        self._remember_recent(tid)
                        self._refresh_after_playback_change()
                except Exception as e:
                    self.playback_state = "stopped"
                    self.show_toast(f"Ошибка воспроизведения: {e}", "error")
            # notify cover ready
            try:
                self.ui_queue.put(("cover", tid, {}))
            except Exception:
                pass
        elif state == "error":
            if self.current_id == tid and self.playback_state == "loading":
                if self._preview is not None:
                    # запоминаем, что после предпросмотра возвращаться не к чему
                    self._preview.setdefault("resume", {})["state"] = "stopped"
                else:
                    self.playback_state = "stopped"
                    self._refresh_after_playback_change()
            msg = str(status.get("message") or "Ошибка загрузки")
            self.show_toast(msg[:180], "error")

    # --------------------- tick / toast / close
    def _tick(self) -> None:
        if self._closing:
            return
        try:
            if self._preview is not None:
                p = self._preview
                if str(p.get("state") or "") == "playing" and self.playback_state == "playing":
                    if self.audio.is_finished():
                        self._finish_preview()
                    else:
                        dur = float(p.get("duration") or PREVIEW_SECONDS)
                        pos = float(self.audio.position or 0.0)
                        try:
                            self.player_bar.update_progress(pos, dur)
                        except Exception:
                            pass
            elif self.playback_state == "playing":
                if self.audio.is_finished():
                    self._handle_track_end()
                else:
                    track = self.current_track()
                    dur = float((track or {}).get("duration") or 0) or float(self.audio.duration or 0)
                    if track and dur > 0:
                        pos = float(self.audio.position or 0.0)
                        try:
                            self.player_bar.update_progress(pos, dur)
                        except Exception:
                            pass
            self._sleep_tick()
        except Exception:
            traceback.print_exc()
        if not self._closing:
            try:
                self._tick_job = self.after(160, self._tick)
            except Exception:
                self._tick_job = None

    def show_toast(self, message: str, kind: str = "info") -> None:
        if self._closing:
            return
        p = self.palette
        colors = {
            "info": (p.elevated, p.text),
            "success": (p.success_soft, p.success),
            "error": (p.danger_soft, p.danger),
        }
        fg, tc = colors.get(kind, colors["info"])
        try:
            self.toast_label.configure(text=str(message), fg_color=fg, text_color=tc)
            anim = bool(getattr(self, "animations", True))
            if self._toast_anim_job:
                try:
                    self.after_cancel(self._toast_anim_job)
                except Exception:
                    pass
                self._toast_anim_job = None
            if not anim:
                self._toast_y = 18.0
                self.toast_label.place(relx=0.5, rely=0.0, y=18, anchor="n")
                self.toast_label.lift()
            else:
                # если уведомление уже на экране — мягко «подпрыгнет» и встанет на место
                on_screen = bool(self.toast_label.winfo_ismapped()) and self._toast_y >= 0
                self._toast_y = 6.0 if on_screen else -64.0
                self.toast_label.place(relx=0.5, rely=0.0, y=int(round(self._toast_y)), anchor="n")
                self.toast_label.lift()
        except Exception:
            return
        if bool(getattr(self, "animations", True)):
            self._animate_toast(18.0, 0.26, ease_out=True)
        if self._toast_job:
            try:
                self.after_cancel(self._toast_job)
            except Exception:
                pass
        self._toast_job = self.after(2800, self._hide_toast)

    def _animate_toast(self, target_y: float, duration: float = 0.24,
                       done: Callable[[], None] | None = None, ease_out: bool = True) -> None:
        if self._toast_anim_job:
            try:
                self.after_cancel(self._toast_anim_job)
            except Exception:
                pass
            self._toast_anim_job = None
        if not bool(getattr(self, "animations", True)):
            self._toast_y = float(target_y)
            try:
                if target_y >= 0:
                    self.toast_label.place(relx=0.5, rely=0.0, y=int(target_y), anchor="n")
                else:
                    self.toast_label.place_forget()
            except Exception:
                pass
            if done:
                done()
            return
        self._toast_from = float(self._toast_y)
        self._toast_to = float(target_y)
        self._toast_done = done
        self._toast_t0 = time.perf_counter()
        self._toast_dur = max(0.05, float(duration))
        self._toast_ease_out = bool(ease_out)
        self._toast_step()

    def _toast_step(self) -> None:
        self._toast_anim_job = None
        t0 = time.perf_counter()
        try:
            if self._closing or not self.toast_label.winfo_exists():
                return
            p = min(1.0, (t0 - self._toast_t0) / self._toast_dur)
            if self._toast_ease_out:
                k = 1.0 - (1.0 - p) ** 3  # мягкое торможение в конце
            else:
                k = p * p  # плавный разгон при скрытии
            y = self._toast_from + (self._toast_to - self._toast_from) * k
            if p >= 1.0:
                self._toast_y = self._toast_to
                if self._toast_to < 0:
                    self.toast_label.place_forget()
                else:
                    self.toast_label.place(relx=0.5, rely=0.0, y=int(round(self._toast_to)), anchor="n")
                done = self._toast_done
                self._toast_done = None
                if done:
                    done()
                return
            self._toast_y = y
            self.toast_label.place(relx=0.5, rely=0.0, y=int(round(y)), anchor="n")
            elapsed = time.perf_counter() - t0
            self._toast_anim_job = self.after(max(6, int(16 - elapsed * 1000.0)), self._toast_step)
        except Exception:
            self._toast_anim_job = None

    def _hide_toast(self) -> None:
        self._toast_job = None
        if bool(getattr(self, "animations", True)):
            self._animate_toast(-64.0, 0.20, ease_out=False)
        else:
            try:
                self.toast_label.place_forget()
            except Exception:
                pass

    def on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._stop_drop_pulse()
        self._destroy_drag_ghost()
        if self._snow is not None:
            try:
                self._snow.stop()
            except Exception:
                pass
            self._snow = None
        try:
            self.player_bar.stop_animation()
        except Exception:
            pass
        try:
            icon = getattr(self.sidebar, "snow_label", None)
            if icon is not None:
                icon.stop()
        except Exception:
            pass
        if self._media_keys is not None:
            try:
                self._media_keys.stop()
            except Exception:
                pass
            self._media_keys = None
        for attr in ("_lyrics_window", "_eq_window"):
            win = getattr(self, attr, None)
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.destroy()
                except Exception:
                    pass
                setattr(self, attr, None)
        # cancel scheduled jobs
        for attr in ("_pump_job", "_tick_job", "_toast_job", "_toast_anim_job", "_content_resize_job"):
            job = getattr(self, attr, None)
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        # save window geometry (only when windowed)
        try:
            full = bool(self._fullscreen)
            if not full:
                w, h = self.winfo_width(), self.winfo_height()
                if w >= 800 and h >= 600:
                    self.cfg.set(w, "window", "width", save=False)
                    self.cfg.set(h, "window", "height", save=False)
            self.cfg.set(full, "window", "fullscreen", save=False)
            self.cfg.set(int(round(self.volume * 100)), "player", "volume", save=False)
            self.cfg.save()
        except Exception:
            pass
        # stop audio
        try:
            self._preview = None
            self.audio.stop()
        except Exception:
            pass
        try:
            self.preview_manager.shutdown()
        except Exception:
            pass
        try:
            self.downloads.shutdown()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
