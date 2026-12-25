"""Окна функций: текст песни и эквалайзер."""
from __future__ import annotations

import re
import time
import tkinter as tk
from typing import Any, Callable

import customtkinter as ctk

from . import art
from .config import format_duration
from .equalizer import EQ_ORDER, EQ_PRESETS, MAX_BAND, MIN_BAND, clamp_band, find_matching_preset, preset_values
from .theme import Palette, mix
from .widgets import attach_tooltip, make_button, make_chip, make_icon_button


# --------------------------------------------------------------------------- #
#  Общие помощники окон
# --------------------------------------------------------------------------- #
def _place_window(win: ctk.CTkToplevel, app, width: int, height: int, offset_x: int = 0, offset_y: int = 0) -> None:
    try:
        # дочернее окно приложения: всегда остаётся поверх основного окна
        win.transient(app)
    except Exception:  # noqa: BLE001
        pass
    try:
        win.update_idletasks()
        aw = max(600, app.winfo_width())
        ah = max(500, app.winfo_height())
        ax = app.winfo_rootx()
        ay = app.winfo_rooty()
        x = ax + (aw - width) // 2 + offset_x
        y = ay + max(30, (ah - height) // 2) + offset_y
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        x = max(0, min(x, max(0, sw - width - 8)))
        y = max(0, min(y, max(0, sh - height - 60)))
        win.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:  # noqa: BLE001
        try:
            win.geometry(f"{width}x{height}")
        except Exception:
            pass


def _bind_click(widget, callback: Callable[[], None]) -> None:
    """Повесить клик на CTkLabel (включая внутренние виджеты)."""
    def handler(_event=None):
        try:
            callback()
        except Exception:  # noqa: BLE001
            pass
        return "break"

    for w in (widget, getattr(widget, "_label", None), getattr(widget, "_canvas", None)):
        if w is None:
            continue
        try:
            w.bind("<Button-1>", handler)
        except Exception:  # noqa: BLE001
            pass
        try:
            w.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass


def _destroy_safely(widget) -> None:
    try:
        if widget is not None and widget.winfo_exists():
            widget.destroy()
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
#  Окно текста песни
# --------------------------------------------------------------------------- #
class LyricsWindow(ctk.CTkToplevel):
    """Окно текста песни: синхрон по словам, плавная прокрутка и переход по строке."""

    _FADE_RADIUS = 7

    def __init__(self, app, track: dict[str, Any] | None, on_close: Callable[[], None]):
        p: Palette = app.palette
        super().__init__(app, fg_color=p.page_bg)
        self.app = app
        self.p = p
        self._on_close_cb = on_close
        self.title("Текст песни — Sonora")
        self.configure(fg_color=p.page_bg)
        self.minsize(460, 470)
        _place_window(self, app, 620, 740, offset_x=110, offset_y=-30)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        self.track_id: str | None = None
        self.synced_lines: list[list[Any]] = []
        self._word_sync: list[list[list[float]]] = []
        self.plain_text: str = ""
        self.instrumental = False
        self._line_widgets: list[Any] = []
        self._line_times: list[float] = []
        self._line_ranges: list[tuple[str, str]] = []
        self._line_words: list[list[dict[str, Any]]] = []
        self._line_exact: list[bool] = []
        self._word_tags_all: list[str] = []
        self._word_states: dict[str, tuple[str, bool]] = {}
        self._active_index = -1
        self._hover_index = -1
        self._auto_follow = True
        self._tick_job = None
        self._scroll_job = None
        self._scroll_gen = 0
        self._scroll_from = 0.0
        self._scroll_target = 0.0
        self._scroll_t0 = 0.0
        self._scroll_dur = 0.5
        self._scroll_kind = ""
        self._manual_scroll_at = 0.0
        self._loading = False
        self._cover_img = None
        self._message_img = None
        self._follow_visible = False
        self._last_time_text = ""
        self._last_mode_text = ""
        self._last_chip_state = ""

        self._font_normal = app.font(15)
        self._font_active = self._font_normal
        self._font_plain = app.font(14)

        # ---- шапка с обложкой и деталями трека
        self.hero = ctk.CTkFrame(
            self, fg_color=p.card, corner_radius=22, border_width=1, border_color=p.border,
        )
        self.hero.pack(fill="x", padx=18, pady=(16, 12))

        actions = ctk.CTkFrame(self.hero, fg_color="transparent")
        actions.pack(side="right", anchor="n", padx=(4, 12), pady=(12, 0))
        self.retry_btn = make_icon_button(
            app, actions, "reset", self._retry, size=34, icon_size=17, color=p.text_muted,
            hover_color=p.card_hover, fg_color="transparent", tooltip="Найти текст заново",
        )
        self.retry_btn.pack(side="left", padx=(0, 2))
        make_icon_button(
            app, actions, "close", self._close, size=34, icon_size=17, color=p.text_muted,
            hover_color=p.danger_soft, fg_color="transparent", tooltip="Закрыть",
        ).pack(side="left")

        self.cover_label = ctk.CTkLabel(self.hero, text="", fg_color="transparent")
        self.cover_label.pack(side="left", padx=(16, 14), pady=14)

        meta = ctk.CTkFrame(self.hero, fg_color="transparent")
        meta.pack(side="left", fill="x", expand=True, pady=14, padx=(0, 6))
        ctk.CTkLabel(meta, text="ТЕКСТ ПЕСНИ", font=app.font(11, "bold"), text_color=p.accent_text,
                     fg_color="transparent", anchor="w").pack(fill="x")
        self.title_label = ctk.CTkLabel(meta, text="Ничего не играет", font=app.font(19, "bold"),
                                        text_color=p.text, fg_color="transparent", anchor="w",
                                        justify="left")
        self.title_label.pack(fill="x", pady=(2, 0))
        self.artist_label = ctk.CTkLabel(meta, text="Включите трек в Sonora", font=app.font(12),
                                         text_color=p.text_muted, fg_color="transparent", anchor="w",
                                         justify="left")
        self.artist_label.pack(fill="x", pady=(2, 0))

        badges = ctk.CTkFrame(meta, fg_color="transparent")
        badges.pack(anchor="w", pady=(9, 0))
        self.time_chip = ctk.CTkLabel(
            badges, text="0:00 / 0:00", font=app.font(11, "bold"), text_color=p.accent_text,
            fg_color=p.accent_soft, corner_radius=9, height=24, padx=10,
        )
        self.time_chip.pack(side="left")

        # ---- область текста
        self.card = ctk.CTkFrame(
            self, fg_color=p.card, corner_radius=22, border_width=1, border_color=p.border,
        )
        self.card.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        self.card.grid_rowconfigure(0, weight=1)
        self.card.grid_columnconfigure(0, weight=1)
        self.body = self.card

        self.text = tk.Text(
            self.card, wrap="word", bg=p.card, fg=p.text, bd=0, relief="flat",
            highlightthickness=0, padx=30, pady=24, insertwidth=0, cursor="arrow",
            takefocus=0, state="disabled", font=self._font_normal,
            selectbackground=p.card, selectforeground=p.text, inactiveselectbackground=p.card,
            exportselection=False, width=1, height=1,
        )
        self.text.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=8)
        self.scrollbar = ctk.CTkScrollbar(
            self.card, command=self._on_scrollbar_move, button_color=p.scrollbar,
            button_hover_color=p.border_strong, fg_color=p.card,
        )
        self.scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=12)
        self.text.configure(yscrollcommand=self._on_text_scroll)

        # теги оформления текста (порядок создания задаёт приоритет)
        self.text.tag_configure(
            "lyr_layout", font=self._font_normal, foreground=p.text_muted, justify="center",
            spacing1=10, spacing3=10, spacing2=4, lmargin1=26, lmargin2=26, rmargin=26,
        )
        self.text.tag_configure("plain", font=self._font_plain, foreground=p.text, justify="left",
                                spacing1=3, spacing3=7, lmargin1=8, lmargin2=8, rmargin=8)
        # Активная строка не рисует прямоугольник — выделяются только слова.
        self.text.tag_configure("lyr_active", foreground=p.accent_text)

        self.message_box = ctk.CTkFrame(self.card, fg_color="transparent")

        # ---- нижняя строка с источником и кнопкой возврата
        footer_row = ctk.CTkFrame(self, fg_color="transparent")
        footer_row.pack(fill="x", padx=22, pady=(0, 12))
        self.footer = ctk.CTkLabel(
            footer_row, text="", font=app.font(11), text_color=p.text_faint,
            fg_color="transparent", anchor="w", justify="left",
        )
        self.footer.pack(side="left", fill="x", expand=True)
        self.follow_btn = make_button(
            app, footer_row, "К текущей строке", self._follow_current, style="ghost",
            icon="music", width=178, height=30, font_size=11, corner_radius=9,
            tooltip="Вернуться к строке, которая звучит сейчас",
        )

        # ---- события
        self.bind("<Configure>", self._on_configure)
        self.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.bind("<Button-4>", self._on_mousewheel, add="+")
        self.bind("<Button-5>", self._on_mousewheel, add="+")
        self.text.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.text.bind("<Button-4>", self._on_mousewheel, add="+")
        self.text.bind("<Button-5>", self._on_mousewheel, add="+")
        self.text.bind("<Button-1>", self._on_text_click, add="+")
        self.text.bind("<Motion>", self._on_text_motion, add="+")
        self.text.bind("<Leave>", lambda _e: self._set_hover(None), add="+")
        self.text.bind("<Key>", lambda _e: "break", add="+")

        self._update_heading_cover(None)
        self.set_track(track)
        self._schedule_tick()

    # ------------------------------------------------------------- утилиты
    def _set_text_editable(self, editable: bool) -> None:
        try:
            self.text.configure(state="normal" if editable else "disabled")
        except Exception:  # noqa: BLE001
            pass

    def _set_mode_chip(self, text: str) -> None:
        """Режим текста больше не показываем отдельной надписью в шапке."""
        self._last_mode_text = str(text or "")

    def _set_follow_visible(self, visible: bool) -> None:
        visible = bool(visible)
        if visible == self._follow_visible:
            return
        self._follow_visible = visible
        try:
            if visible:
                self.follow_btn.pack(side="right", padx=(8, 0))
            else:
                self.follow_btn.pack_forget()
            self._update_wraplengths()
        except Exception:  # noqa: BLE001
            pass

    def _update_wraplengths(self) -> None:
        try:
            w = max(320, int(self.winfo_width()))
        except Exception:  # noqa: BLE001
            w = 620
        title_wrap = max(220, w - 250)
        try:
            self.title_label.configure(wraplength=title_wrap)
            self.artist_label.configure(wraplength=title_wrap)
        except Exception:  # noqa: BLE001
            pass
        footer_wrap = max(240, w - (250 if self._follow_visible else 70))
        try:
            self.footer.configure(wraplength=footer_wrap)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------- шапка
    def _update_heading_cover(self, track: dict[str, Any] | None) -> None:
        if not track:
            title, artist = "Ничего не играет", "Включите трек в Sonora"
            cover_track = {"id": "", "title": "Sonora", "uploader": ""}
        else:
            title = str(track.get("title") or "Без названия")
            artist = str(track.get("uploader") or "")
            cover_track = track
        self.title_label.configure(text=title[:120] + ("…" if len(title) > 120 else ""))
        self.artist_label.configure(text=artist[:80] + ("…" if len(artist) > 80 else ""))
        self._set_cover(cover_track)

    def _set_cover(self, track: dict[str, Any]) -> None:
        try:
            pil = art.make_cover(track, 76)
            img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(76, 76))
            self._cover_img = img
            self.cover_label.configure(image=img)
        except Exception:  # noqa: BLE001
            self._cover_img = None

    def update_cover(self) -> None:
        track = self.app.current_track()
        if track and str(track.get("id") or "") == str(self.track_id or ""):
            self._set_cover(track)

    def _set_heading(self, track: dict[str, Any] | None) -> None:
        self._update_heading_cover(track)
        self._update_wraplengths()

    # ------------------------------------------------------------- состояния
    def _position(self) -> float:
        try:
            return float(self.app.audio.position or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def _track_duration(self) -> float:
        try:
            track = self.app.current_track()
            dur = float((track or {}).get("duration") or 0.0)
        except Exception:  # noqa: BLE001
            dur = 0.0
        if dur <= 0:
            try:
                dur = float(self.app.audio.duration or 0.0)
            except Exception:  # noqa: BLE001
                dur = 0.0
        return max(0.0, dur)

    def _update_time_chip(self) -> None:
        pos = self._position()
        dur = self._track_duration()
        text = f"{format_duration(pos)} / {format_duration(dur)}"
        if text != self._last_time_text:
            self._last_time_text = text
            try:
                self.time_chip.configure(text=text)
            except Exception:  # noqa: BLE001
                pass
        state = str(getattr(self.app, "playback_state", "stopped") or "stopped")
        if state == self._last_chip_state:
            return
        self._last_chip_state = state
        try:
            if state == "playing":
                self.time_chip.configure(text_color=self.p.accent_text, fg_color=self.p.accent_soft)
            elif state == "paused":
                self.time_chip.configure(text_color=self.p.text_muted, fg_color=self.p.chip_bg)
            else:
                self.time_chip.configure(text_color=self.p.text_faint, fg_color=self.p.chip_bg)
        except Exception:  # noqa: BLE001
            pass

    def _clear_body(self) -> None:
        self._cancel_scroll_anim()
        self._hide_message()
        for child in self.message_box.winfo_children():
            _destroy_safely(child)
        try:
            self.message_box.grid_remove()
        except Exception:  # noqa: BLE001
            pass
        self._set_text_editable(True)
        try:
            self.text.delete("1.0", "end")
        except Exception:  # noqa: BLE001
            pass
        for tag in self._word_tags_all:
            try:
                self.text.tag_delete(tag)
            except Exception:  # noqa: BLE001
                pass
        self._set_text_editable(False)
        self._word_tags_all = []
        self._word_states = {}
        self._line_widgets = []
        self._line_times = []
        self._line_ranges = []
        self._line_words = []
        self._line_exact = []
        self._active_index = -1
        self._hover_index = -1
        try:
            self.text.yview_moveto(0.0)
        except Exception:  # noqa: BLE001
            pass

    def _hide_text(self) -> None:
        try:
            self.text.grid_remove()
            self.scrollbar.grid_remove()
        except Exception:  # noqa: BLE001
            pass

    def _show_text(self) -> None:
        try:
            self.message_box.grid_remove()
            self.text.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=8)
            self.scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=12)
        except Exception:  # noqa: BLE001
            pass

    def _hide_message(self) -> None:
        try:
            self.message_box.grid_remove()
        except Exception:  # noqa: BLE001
            pass

    def _show_message(self, title: str, subtitle: str = "", *, retry: bool = False) -> None:
        self._clear_body()
        self._hide_text()
        p = self.p
        self._set_follow_visible(False)
        for child in self.message_box.winfo_children():
            _destroy_safely(child)
        try:
            self.message_box.grid(row=0, column=0, columnspan=2, sticky="nsew")
        except Exception:  # noqa: BLE001
            return
        inner = ctk.CTkFrame(self.message_box, fg_color="transparent")
        inner.place(relx=0.5, rely=0.5, anchor="center")
        try:
            art_pil = art.make_empty_art("lyrics", p, 132)
            self._message_img = ctk.CTkImage(light_image=art_pil, dark_image=art_pil, size=(132, 132))
            ctk.CTkLabel(inner, text="", image=self._message_img, fg_color="transparent").pack(pady=(0, 6))
        except Exception:  # noqa: BLE001
            pass
        ctk.CTkLabel(inner, text=title, font=self.app.font(19, "bold"), text_color=p.text,
                     fg_color="transparent", justify="center").pack()
        if subtitle:
            ctk.CTkLabel(inner, text=subtitle, font=self.app.font(12), text_color=p.text_muted,
                         fg_color="transparent", justify="center", wraplength=390).pack(pady=(8, 0))
        if retry:
            make_button(self.app, inner, "Найти ещё раз", self._retry, style="soft", icon="search",
                        width=184, height=40, font_size=12, corner_radius=11).pack(pady=(18, 0))

    # ------------------------------------------------------------- загрузка
    def set_track(self, track: dict[str, Any] | None) -> None:
        tid = str(track.get("id")) if track else None
        if tid == self.track_id and track is not None and not self._loading:
            return
        self.track_id = tid
        self._set_heading(track)
        self._clear_body()
        self.synced_lines = []
        self._word_sync = []
        self.plain_text = ""
        self.instrumental = False
        self.footer.configure(text="")
        self._set_mode_chip("")
        self._update_time_chip()
        if not track:
            self._loading = False
            self._show_message("Включите трек", "Текст появится здесь автоматически, когда заиграет музыка.")
            self.retry_btn.configure(state="disabled")
            return
        try:
            self.retry_btn.configure(state="normal")
        except Exception:  # noqa: BLE001
            pass
        self._loading = True
        self._set_mode_chip("ЗАГРУЗКА")
        self._show_message("Ищем текст…", "Обычно это занимает пару секунд")
        self.app.request_lyrics(tid)

    def show_lyrics(self, track_id: str, data: dict[str, Any] | None) -> None:
        if str(track_id) != str(self.track_id):
            return
        self._loading = False
        if not data or not data.get("found"):
            self._set_mode_chip("НЕ НАЙДЕН")
            self._show_message(
                "Текст не найден",
                "Попробуйте нажать «Найти ещё раз» — иногда сервис отвечает не с первого раза. "
                "Для редких треков и ремиксов текста может не быть в базе.",
                retry=True,
            )
            self.footer.configure(text="")
            return

        normalized: list[list[Any]] = []
        raw_synced = list(data.get("synced") or [])
        for item in raw_synced:
            try:
                t = float(item[0])
                text = str(item[1] if len(item) > 1 else "")
                normalized.append([t, text])
            except Exception:  # noqa: BLE001
                continue
        self.synced_lines = normalized
        self._word_sync = list(data.get("word_sync") or [])
        self.plain_text = str(data.get("plain") or "")
        self.instrumental = bool(data.get("instrumental"))
        source = str(data.get("source") or "LRCLIB")

        if self.synced_lines:
            self._set_mode_chip("СИНХРО ПО СЛОВАМ")
            self._render_synced()
            has_exact = any(self._line_exact)
            hint = ("клик по слову — начать песню с него" if has_exact
                    else "клик по строке — начать песню с этого места")
            self.footer.configure(text=f"Источник: {source} · {hint} · колесо мыши — прокрутка")
            self._update_highlight(force=True)
            self._update_time_chip()
        elif self.plain_text.strip():
            self._set_mode_chip("ОБЫЧНЫЙ ТЕКСТ")
            self.footer.configure(text=f"Источник: {source} · обычный текст без синхронизации")
            self._render_plain()
        elif self.instrumental:
            self._set_mode_chip("ИНСТРУМЕНТАЛ")
            self._show_message("Инструментальная композиция", "В этом треке нет текста — только музыка.")
            self.footer.configure(text=f"Источник: {source}")
        else:
            self._set_mode_chip("НЕ НАЙДЕН")
            self._show_message("Текст не найден", "В базе нет текста для этого трека.", retry=True)
            self.footer.configure(text="")

    def _render_plain(self) -> None:
        self._clear_body()
        text = self.plain_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        self._set_text_editable(True)
        try:
            self.text.insert("1.0", text + ("\n" if text else ""))
            self.text.tag_add("plain", "1.0", "end")
        except Exception:  # noqa: BLE001
            pass
        self._set_text_editable(False)
        self._show_text()
        self._set_follow_visible(False)
        self.text.yview_moveto(0.0)

    def _render_synced(self) -> None:
        self._clear_body()
        p = self.p
        self._set_text_editable(True)
        for i, item in enumerate(self.synced_lines):
            try:
                t = float(item[0])
                text = str(item[1] if len(item) > 1 else "")
            except Exception:  # noqa: BLE001
                continue
            text = " ".join(text.replace("\r", " ").replace("\n", " ").split())
            shown = text if text else "♪"
            line_no = i + 1
            start_idx = f"{line_no}.0"
            end_idx = f"{line_no}.{len(shown)}"
            self.text.insert("end", shown + "\n")
            self.text.tag_add("lyr_layout", start_idx, end_idx)
            line_tag = f"line_{i}"
            self.text.tag_add(line_tag, start_idx, end_idx)
            self._line_ranges.append((start_idx, end_idx))
            line_words: list[dict[str, Any]] = []
            for j, match in enumerate(re.finditer(r"\S+", shown)):
                tag = f"word_{i}_{j}"
                cs, ce = match.start(), match.end()
                self.text.tag_add(tag, f"{line_no}.{cs}", f"{line_no}.{ce}")
                self.text.tag_configure(tag, foreground=p.text_muted)
                self._word_tags_all.append(tag)
                self._word_states[tag] = (p.text_muted, False)
                line_words.append({
                    "tag": tag, "text": match.group(0), "start": 0.0, "end": 0.0,
                    "char_start": cs, "char_end": ce,
                })
            self._line_words.append(line_words)
            self._apply_word_sync(i, line_words)
            self._line_exact.append(bool(line_words) and all(w.get("exact") for w in line_words))
            self._line_times.append(t)
            self._line_widgets.append({
                "tag": line_tag, "start": start_idx, "end": end_idx,
                "text": shown, "words": len(line_words),
            })
        self._set_text_editable(False)
        self._compute_word_timings(self._track_duration())
        self._auto_follow = True
        self._manual_scroll_at = 0.0
        self._show_text()
        self._set_follow_visible(True)
        try:
            self.after(35, self._initial_scroll)
        except Exception:  # noqa: BLE001
            pass

    def _initial_scroll(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except Exception:  # noqa: BLE001
            return
        idx = self._active_index if self._active_index >= 0 else 0
        self._scroll_to(idx, smooth=False)

    def _apply_word_sync(self, index: int, line_words: list[dict[str, Any]]) -> None:
        """Подставить точные времена слов из расширенной синхронизации LRCLIB."""
        if not line_words or not (0 <= index < len(self._word_sync)):
            return
        sync = self._word_sync[index]
        if not isinstance(sync, list) or len(sync) != len(line_words):
            return
        pairs: list[tuple[float, float]] = []
        try:
            for item in sync:
                start, end = float(item[0]), float(item[1])
                if start < 0 or end <= start:
                    return
                pairs.append((start, end))
        except Exception:  # noqa: BLE001
            return
        for word, (start, end) in zip(line_words, pairs):
            word["start"] = start
            word["end"] = end
            word["exact"] = True

    def _compute_word_timings(self, track_duration: float) -> None:
        n = len(self._line_times)
        for i, words in enumerate(self._line_words):
            if not words:
                continue
            if all(word.get("exact") for word in words):
                continue
            t = self._line_times[i]
            next_t = self._line_times[i + 1] if i + 1 < n else 0.0
            gap = next_t - t if next_t > t else 0.0
            total_chars = sum(max(2, len(str(w.get("text") or "")) + 1) for w in words)
            est = max(1.3, min(9.0, 0.45 + total_chars * 0.075))
            if gap > 0:
                dur = min(gap, max(est, 1.0))
            elif track_duration > t:
                dur = min(track_duration - t, max(est * 1.2, 1.5))
            else:
                dur = est
            dur = max(0.25, float(dur))
            weights = [max(2, len(str(w.get("text") or "")) + 1) for w in words]
            total_w = float(sum(weights)) or 1.0
            acc = t
            for weight, word in zip(weights, words):
                span = dur * weight / total_w
                word["start"] = acc
                word["end"] = acc + span
                acc += span
            if words:
                words[-1]["end"] = t + dur

    # ------------------------------------------------------------- подсветка
    def _style_word(self, tag: str, color: str, underline: bool = False, *, force: bool = False) -> None:
        # Никаких подчёркиваний и подложек: только цвет текста.
        val = (str(color), False)
        if not force and self._word_states.get(tag) == val:
            return
        try:
            self.text.tag_configure(tag, foreground=val[0], underline=0, background="")
        except Exception:  # noqa: BLE001
            pass
        self._word_states[tag] = val

    def _word_base_color(self, line_index: int, active: int) -> str:
        return self.p.text_muted

    def _apply_active(self, index: int, *, force: bool = False) -> None:
        prev = self._active_index
        if prev == index and not force:
            return
        if 0 <= prev < len(self._line_ranges):
            start, end = self._line_ranges[prev]
            try:
                self.text.tag_remove("lyr_active", start, end)
            except Exception:  # noqa: BLE001
                pass
        self._active_index = index if 0 <= index < len(self._line_ranges) else -1
        if self._active_index >= 0:
            start, end = self._line_ranges[self._active_index]
            try:
                self.text.tag_remove("lyr_hover", start, end)
                self.text.tag_add("lyr_active", start, end)
            except Exception:  # noqa: BLE001
                pass
        # Плавная «глубина»: строки рядом с активной ярче, дальние — тише.
        affected: set[int] = set()
        if self._active_index < 0:
            affected = set(range(len(self._line_words)))
        else:
            for center in (prev, self._active_index):
                if 0 <= center < len(self._line_words):
                    lo = max(0, center - self._FADE_RADIUS)
                    hi = min(len(self._line_words), center + self._FADE_RADIUS + 1)
                    affected.update(range(lo, hi))
        for j in affected:
            if j == self._active_index:
                continue
            color = self._word_base_color(j, self._active_index)
            for word in self._line_words[j]:
                self._style_word(word["tag"], color, False)
        if self._active_index >= 0:
            self._update_word_progress(self._active_index, self._position(), force=True)
        if self._active_index == self._hover_index:
            self._hover_index = -1
            try:
                self.text.configure(cursor="hand2" if self._active_index >= 0 else "arrow")
            except Exception:  # noqa: BLE001
                pass

    def _set_active(self, index: int) -> None:
        self._apply_active(index)

    def _update_word_progress(self, index: int, pos: float, *, force: bool = False) -> None:
        if not (0 <= index < len(self._line_words)):
            return
        words = self._line_words[index]
        if not words:
            return
        p = self.p
        exact = index < len(self._line_exact) and self._line_exact[index]
        if not exact:
            # Точных времён слов у этой строки нет: не гадаем, какое слово
            # сейчас поёт, а подсвечиваем строку целиком, пока она звучит.
            for word in words:
                self._style_word(word["tag"], p.accent_text, False, force=force)
            return
        for word in words:
            start, end = float(word["start"]), float(word["end"])
            if pos >= end:
                color = p.accent_text
            elif pos >= start and end > start:
                frac = max(0.0, min(1.0, (pos - start) / (end - start)))
                color = mix(p.text, p.accent_text, frac)
            else:
                color = p.text
            self._style_word(word["tag"], color, False, force=force)

    def _update_highlight(self, force: bool = False) -> None:
        if not self.synced_lines:
            return
        if str(self.app.current_id or "") != str(self.track_id or ""):
            if self._active_index != -1:
                self._apply_active(-1, force=True)
            return
        try:
            pos = float(self.app.audio.position or 0.0)
        except Exception:  # noqa: BLE001
            pos = 0.0
        idx = -1
        for i, item in enumerate(self.synced_lines):
            try:
                t = float(item[0])
            except Exception:  # noqa: BLE001
                continue
            if t <= pos + 0.05:
                idx = i
            else:
                break
        if idx != self._active_index:
            self._apply_active(idx)
            if idx >= 0 and self._should_auto_follow():
                self._scroll_to(idx, smooth=True)
        else:
            if idx >= 0:
                self._update_word_progress(idx, pos, force=force)
            elif force and self._active_index == -1:
                # сбросить возможные старые цвета слов у неактивных строк
                for words in self._line_words:
                    for word in words:
                        self._style_word(word["tag"], self.p.text_muted, False)

    def _seek_to(self, index: int, word_index: int | None = None) -> None:
        if index < 0 or index >= len(self._line_times):
            return
        # Время строки точное. Время слова берём только если для него есть
        # точная пословная синхронизация (иначе перематываем на начало строки,
        # чтобы приблизительное время слова не сбивало синхронизацию).
        target_time = float(self._line_times[index])
        if word_index is not None and 0 <= index < len(self._line_words):
            words = self._line_words[index]
            if 0 <= word_index < len(words) and words[word_index].get("exact"):
                target_time = float(words[word_index]["start"])
        app = self.app
        same = str(app.current_id or "") == str(self.track_id or "")
        self._auto_follow = True
        self._manual_scroll_at = 0.0
        if same:
            state = str(getattr(app, "playback_state", "stopped") or "stopped")
            app.seek_seconds(target_time)
            if state == "paused":
                app.toggle_play()
            elif state == "stopped":
                app.toggle_play()
                self.after(140, lambda t=target_time: self._seek_after_start(t))
            self._apply_active(index, force=True)
            self._update_word_progress(index, target_time, force=True)
            self._scroll_to(index, smooth=True)
            self._update_time_chip()
            return
        track = app.library.get(str(self.track_id or "")) if getattr(app, "library", None) is not None else None
        if track:
            app._play_track(str(self.track_id))
            self.after(160, lambda t=target_time: self._seek_after_start(t))

    def _seek_after_start(self, target_time: float) -> None:
        try:
            if not self.winfo_exists():
                return
            if str(self.app.current_id or "") != str(self.track_id or ""):
                return
            self.app.seek_seconds(float(target_time))
            self._update_highlight(force=True)
            self._update_time_chip()
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------- прокрутка
    def _on_text_scroll(self, first: str, last: str) -> None:
        try:
            self.scrollbar.set(first, last)
        except Exception:  # noqa: BLE001
            pass

    def _on_scrollbar_move(self, *args) -> None:
        self._auto_follow = False
        self._manual_scroll_at = time.monotonic()
        self._cancel_scroll_anim()
        try:
            self.text.yview(*args)
        except Exception:  # noqa: BLE001
            pass

    def _on_mousewheel(self, event):
        if not self.synced_lines and not self.plain_text.strip():
            return "break"
        num = int(getattr(event, "num", 0) or 0)
        delta = float(getattr(event, "delta", 0) or 0)
        if num == 4:
            steps = -3.0
        elif num == 5:
            steps = 3.0
        else:
            if delta == 0:
                return "break"
            steps = -delta / 120.0 * 3.0
            if abs(steps) < 0.08:
                steps = -0.08 if delta > 0 else 0.08
        now = time.monotonic()
        self._auto_follow = False
        self._manual_scroll_at = now
        max_frac = self._max_yview()
        if self._scroll_job is not None and self._scroll_kind == "wheel":
            base = self._scroll_target
        else:
            try:
                base = float(self.text.yview()[0])
            except Exception:  # noqa: BLE001
                base = 0.0
        total = max(1, self._count_display_lines("1.0", "end-1c"))
        target = max(0.0, min(max_frac, base + steps / float(total)))
        self._animate_scroll(target, duration=0.26, kind="wheel", ease="out")
        return "break"

    def _should_auto_follow(self) -> bool:
        return bool(self._auto_follow)

    def _count_display_lines(self, start: str, end: str) -> int:
        try:
            res = self.text.count(start, end, "displaylines")
            if isinstance(res, (tuple, list)):
                return int(res[0]) if res else 0
            return int(res or 0)
        except Exception:  # noqa: BLE001
            return 0

    def _line_height(self) -> float:
        try:
            base = float(self._font_normal.metrics("linespace"))
        except Exception:  # noqa: BLE001
            return 38.0
        return max(24.0, base + 10 + 10)

    def _max_yview(self) -> float:
        try:
            self.text.update_idletasks()
            total = max(1, self._count_display_lines("1.0", "end-1c"))
            view_h = max(1.0, float(self.text.winfo_height()))
            visible = max(1.0, view_h / max(1.0, self._line_height()))
            if total <= visible + 0.5:
                return 0.0
            return max(0.0, (total - visible) / float(total))
        except Exception:  # noqa: BLE001
            return 1.0

    def _target_yview(self, index: int) -> float | None:
        if not (0 <= index < len(self._line_ranges)):
            return 0.0
        try:
            self.text.update_idletasks()
            total = max(1, self._count_display_lines("1.0", "end-1c"))
            before = self._count_display_lines("1.0", f"{index + 1}.0")
            max_frac = self._max_yview()
            if max_frac <= 0.0:
                return 0.0
            view_h = max(1.0, float(self.text.winfo_height()))
            visible = max(1.0, view_h / max(1.0, self._line_height()))
            top = before - visible * 0.44
            return max(0.0, min(max_frac, top / float(total)))
        except Exception:  # noqa: BLE001
            return None

    def _cancel_scroll_anim(self) -> None:
        self._scroll_gen += 1
        job = self._scroll_job
        self._scroll_job = None
        self._scroll_kind = ""
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass

    def _animate_scroll(self, target: float, *, duration: float = 0.5, kind: str = "follow",
                        ease: str = "inout", from_frac: float | None = None) -> None:
        self._cancel_scroll_anim()
        try:
            current = float(self.text.yview()[0]) if from_frac is None else float(from_frac)
        except Exception:  # noqa: BLE001
            return
        target = max(0.0, min(1.0, float(target)))
        if abs(target - current) < 0.0008 or duration <= 0:
            try:
                self.text.yview_moveto(target)
            except Exception:  # noqa: BLE001
                pass
            return
        self._scroll_gen += 1
        gen = self._scroll_gen
        self._scroll_kind = kind
        self._scroll_from = current
        self._scroll_target = target
        self._scroll_t0 = time.monotonic()
        self._scroll_dur = max(0.05, float(duration))

        def step() -> None:
            self._scroll_job = None
            if gen != self._scroll_gen:
                return
            try:
                if not self.winfo_exists():
                    return
            except Exception:  # noqa: BLE001
                return
            t = min(1.0, (time.monotonic() - self._scroll_t0) / max(0.01, self._scroll_dur))
            if ease == "out":
                eased = 1.0 - (1.0 - t) ** 3
            else:
                eased = 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0
            frac = self._scroll_from + (self._scroll_target - self._scroll_from) * eased
            try:
                self.text.yview_moveto(frac)
            except Exception:  # noqa: BLE001
                return
            if t < 1.0:
                try:
                    self._scroll_job = self.after(15, step)
                except Exception:  # noqa: BLE001
                    self._scroll_job = None

        try:
            self._scroll_job = self.after(15, step)
        except Exception:  # noqa: BLE001
            self._scroll_job = None

    def _scroll_to(self, index: int, smooth: bool = True) -> None:
        target = self._target_yview(index)
        if target is None:
            return
        if not smooth:
            self._cancel_scroll_anim()
            try:
                self.text.yview_moveto(target)
            except Exception:  # noqa: BLE001
                pass
            return
        self._animate_scroll(target, duration=0.55, kind="follow", ease="inout")

    def _follow_current(self) -> None:
        self._auto_follow = True
        self._manual_scroll_at = 0.0
        idx = self._active_index if self._active_index >= 0 else 0
        self._scroll_to(idx, smooth=True)

    # ------------------------------------------------------------- мышь
    def _line_at_point(self, x: int, y: int) -> int | None:
        if not self.synced_lines:
            return None
        try:
            index = self.text.index(f"@{int(x)},{int(y)}")
            line_no = int(str(index).split(".")[0]) - 1
        except Exception:  # noqa: BLE001
            return None
        if 0 <= line_no < len(self._line_times):
            return line_no
        return None

    def _word_at_point(self, x: int, y: int) -> tuple[int | None, int | None]:
        if not self.synced_lines:
            return None, None
        try:
            index = self.text.index(f"@{int(x)},{int(y)}")
            parts = str(index).split(".")
            line_no = int(parts[0]) - 1
            col = int(parts[1])
        except Exception:  # noqa: BLE001
            return None, None
        if not (0 <= line_no < len(self._line_times)):
            return None, None
        word_idx: int | None = None
        if 0 <= line_no < len(self._line_words):
            for wi, word in enumerate(self._line_words[line_no]):
                cs = int(word.get("char_start", 0))
                ce = int(word.get("char_end", 0))
                if cs <= col < ce:
                    word_idx = wi
                    break
                if col < cs:
                    word_idx = wi
                    break
        return line_no, word_idx

    def _set_hover(self, index: int | None) -> None:
        if index == self._hover_index:
            return
        try:
            self.text.tag_remove("lyr_hover", "1.0", "end")
        except Exception:  # noqa: BLE001
            pass
        self._hover_index = -1 if index is None else int(index)
        if (self._hover_index is not None and 0 <= self._hover_index < len(self._line_ranges)
                and self._hover_index != self._active_index):
            start, end = self._line_ranges[self._hover_index]
            try:
                self.text.tag_add("lyr_hover", start, end)
            except Exception:  # noqa: BLE001
                pass
            try:
                self.text.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass
        elif self._active_index >= 0:
            try:
                self.text.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass
        else:
            try:
                self.text.configure(cursor="arrow")
            except Exception:  # noqa: BLE001
                pass

    def _on_text_click(self, event):
        line_idx, word_idx = self._word_at_point(int(event.x), int(event.y))
        if line_idx is not None:
            self._seek_to(line_idx, word_idx)
        try:
            self.text.tag_remove("sel", "1.0", "end")
        except Exception:  # noqa: BLE001
            pass
        return "break"

    def _on_text_motion(self, event):
        self._set_hover(self._line_at_point(int(event.x), int(event.y)))
        return "break"

    # ------------------------------------------------------------- сервис
    def _retry(self) -> None:
        if not self.track_id:
            return
        self._loading = True
        self._set_mode_chip("ЗАГРУЗКА")
        self.footer.configure(text="")
        self._show_message("Ищем текст…", "Пробуем ещё раз")
        self.app.request_lyrics(self.track_id, force=True)

    def on_track_changed(self) -> None:
        track = self.app.current_track()
        tid = str(track.get("id")) if track else None
        if tid != self.track_id:
            self.set_track(track)

    def _on_configure(self, event=None) -> None:
        if event is not None and getattr(event, "widget", None) is not self:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:  # noqa: BLE001
            return
        self._update_wraplengths()
        if self.synced_lines and self._active_index >= 0 and self._should_auto_follow():
            try:
                self.after(90, lambda: self._scroll_to(self._active_index, smooth=False))
            except Exception:  # noqa: BLE001
                pass

    def _schedule_tick(self) -> None:
        try:
            if not self.winfo_exists():
                return
            self._tick_job = self.after(55, self._tick)
        except Exception:  # noqa: BLE001
            self._tick_job = None

    def _tick(self) -> None:
        self._tick_job = None
        try:
            if not self.winfo_exists():
                return
            self.on_track_changed()
            self._update_highlight()
            self._update_time_chip()
        except Exception:  # noqa: BLE001
            pass
        self._schedule_tick()

    def _close(self) -> None:
        try:
            self._on_close_cb()
        except Exception:  # noqa: BLE001
            pass
        _destroy_safely(self)

    def destroy(self) -> None:
        self._cancel_scroll_anim()
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except Exception:  # noqa: BLE001
                pass
            self._tick_job = None
        super().destroy()


# --------------------------------------------------------------------------- #
#  Окно эквалайзера
# --------------------------------------------------------------------------- #
class EqualizerWindow(ctk.CTkToplevel):
    def __init__(self, app, on_close: Callable[[], None]):
        p: Palette = app.palette
        super().__init__(app, fg_color=p.page_bg)
        self.app = app
        self.p = p
        self._on_close_cb = on_close
        self.title("Эквалайзер — Sonora")
        self.configure(fg_color=p.page_bg)
        self.resizable(False, False)
        _place_window(self, app, 540, 610, offset_x=160, offset_y=30)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        self._preset_btns: dict[str, ctk.CTkButton] = {}
        self._sliders: dict[str, ctk.CTkSlider] = {}
        self._value_labels: dict[str, ctk.CTkLabel] = {}
        self._loading = False
        self._apply_job = None

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=20)

        head = ctk.CTkFrame(wrap, fg_color="transparent")
        head.pack(fill="x")
        head_left = ctk.CTkFrame(head, fg_color="transparent")
        head_left.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(head_left, text="ЗВУК", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(fill="x")
        ctk.CTkLabel(head_left, text="Эквалайзер", font=app.font(21, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(fill="x", pady=(2, 0))
        ctk.CTkLabel(head_left, text="Пресеты и ручная настройка низких, средних и высоких частот",
                     font=app.font(12), text_color=p.text_muted, fg_color="transparent", anchor="w",
                     wraplength=410, justify="left").pack(fill="x", pady=(2, 0))
        make_icon_button(
            app, head, "close", self._close, size=34, icon_size=17, color=p.text_muted,
            hover_color=p.danger_soft, fg_color="transparent", tooltip="Закрыть",
        ).pack(side="right", anchor="n")

        ctk.CTkLabel(wrap, text="ПРЕСЕТЫ", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(fill="x", pady=(18, 8))
        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x")
        for col in range(3):
            grid.grid_columnconfigure(col, weight=1)
        for i, pid in enumerate(EQ_ORDER):
            name = EQ_PRESETS[pid]["name"]
            btn = make_button(
                app, grid, name, lambda p_id=pid: self._choose_preset(p_id), style="soft",
                width=150, height=40, font_size=13, corner_radius=11,
            )
            btn.grid(row=i // 3, column=i % 3, sticky="ew", padx=4, pady=4)
            self._preset_btns[pid] = btn

        self.status_label = ctk.CTkLabel(wrap, text="", font=app.font(12), text_color=p.text_muted,
                                         fg_color="transparent", anchor="w")
        self.status_label.pack(fill="x", pady=(10, 2))

        ctk.CTkLabel(wrap, text="РУЧНАЯ НАСТРОЙКА", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(fill="x", pady=(14, 6))
        bands = [
            ("bass", "Низкие (басы)"),
            ("mid", "Средние"),
            ("treble", "Высокие"),
        ]
        for key, label in bands:
            row = ctk.CTkFrame(wrap, fg_color="transparent")
            row.pack(fill="x", pady=(6, 2))
            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(top, text=label, font=app.font(13, "bold"), text_color=p.text,
                         fg_color="transparent", anchor="w").pack(side="left")
            val_lbl = ctk.CTkLabel(top, text="0 дБ", font=app.font(12, "bold"), text_color=p.accent_text,
                                   fg_color="transparent", anchor="e", width=60)
            val_lbl.pack(side="right")
            self._value_labels[key] = val_lbl
            slider = ctk.CTkSlider(
                row, from_=MIN_BAND, to=MAX_BAND, number_of_steps=(MAX_BAND - MIN_BAND), height=18,
                fg_color=p.seek_track, progress_color=p.accent, button_color=p.text,
                button_hover_color=p.text, button_corner_radius=9,
                command=lambda value, k=key: self._on_slider(k, value),
            )
            slider.pack(fill="x", pady=(6, 2))
            slider.bind("<ButtonRelease-1>", lambda _e: self._flush_slider(), add="+")
            self._sliders[key] = slider
        scale = ctk.CTkFrame(wrap, fg_color="transparent")
        scale.pack(fill="x", pady=(2, 0))
        ctk.CTkLabel(scale, text=f"{MIN_BAND} дБ", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left")
        ctk.CTkLabel(scale, text="0", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left", expand=True)
        ctk.CTkLabel(scale, text=f"+{MAX_BAND} дБ", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="right")

        bottom = ctk.CTkFrame(wrap, fg_color="transparent")
        bottom.pack(fill="x", pady=(18, 0))
        make_button(app, bottom, "Сбросить", lambda: self._choose_preset("off"), style="outline",
                    icon="reset", width=140, height=38, font_size=12, corner_radius=10).pack(side="left")
        ctk.CTkLabel(bottom, text="Звук применяется сразу", font=app.font(11),
                     text_color=p.text_faint, fg_color="transparent").pack(side="right")
        self.refresh()

    def refresh(self) -> None:
        if not self.winfo_exists():
            return
        app, p = self.app, self.p
        self._loading = True
        try:
            active = str(getattr(app, "eq_preset", "off"))
            vals = {
                "bass": clamp_band(getattr(app, "eq_bass", 0)),
                "mid": clamp_band(getattr(app, "eq_mid", 0)),
                "treble": clamp_band(getattr(app, "eq_treble", 0)),
            }
            for pid, btn in self._preset_btns.items():
                is_active = pid == active
                try:
                    btn.configure(
                        fg_color=p.accent if is_active else p.card,
                        hover_color=p.accent_hover if is_active else p.card_hover,
                        text_color=p.on_accent if is_active else p.text,
                    )
                except Exception:  # noqa: BLE001
                    pass
            for key in ("bass", "mid", "treble"):
                v = vals[key]
                try:
                    self._sliders[key].set(v)
                except Exception:  # noqa: BLE001
                    pass
                self._update_value_label(key, v)
            if active == "off":
                self.status_label.configure(text="Эквалайзер выключен — звук как в оригинале")
            elif active in EQ_PRESETS:
                self.status_label.configure(text=f"Активен пресет: {EQ_PRESETS[active]['name']}")
            else:
                self.status_label.configure(text="Активен свой набор настроек")
        finally:
            self._loading = False

    def _update_value_label(self, key: str, value: float) -> None:
        v = clamp_band(value)
        text = f"+{v} дБ" if v > 0 else f"{v} дБ"
        try:
            self._value_labels[key].configure(text=text)
        except Exception:  # noqa: BLE001
            pass

    def _on_slider(self, key: str, value: float) -> None:
        if self._loading:
            return
        self._update_value_label(key, value)
        if self._apply_job is not None:
            try:
                self.after_cancel(self._apply_job)
            except Exception:  # noqa: BLE001
                pass
        try:
            self._apply_job = self.after(450, self._apply_custom)
        except Exception:  # noqa: BLE001
            self._apply_job = None

    def _flush_slider(self) -> None:
        if self._loading:
            return
        if self._apply_job is not None:
            try:
                self.after_cancel(self._apply_job)
            except Exception:  # noqa: BLE001
                pass
            self._apply_job = None
        self._apply_custom()

    def _read_sliders(self) -> tuple[int, int, int]:
        vals: list[int] = []
        for key in ("bass", "mid", "treble"):
            try:
                vals.append(clamp_band(round(float(self._sliders[key].get()))))
            except Exception:  # noqa: BLE001
                vals.append(0)
        return vals[0], vals[1], vals[2]

    def _apply_custom(self) -> None:
        self._apply_job = None
        if not self.winfo_exists() or self._loading:
            return
        b, m, t = self._read_sliders()
        if (b, m, t) == (clamp_band(getattr(self.app, "eq_bass", 0)),
                         clamp_band(getattr(self.app, "eq_mid", 0)),
                         clamp_band(getattr(self.app, "eq_treble", 0))):
            return
        self.app.apply_equalizer_values(b, m, t)
        self.refresh()

    def _choose_preset(self, preset_id: str) -> None:
        if self._apply_job is not None:
            try:
                self.after_cancel(self._apply_job)
            except Exception:  # noqa: BLE001
                pass
            self._apply_job = None
        self.app.apply_equalizer_preset(preset_id)
        self.refresh()

    def _close(self) -> None:
        if self._apply_job is not None:
            try:
                self.after_cancel(self._apply_job)
            except Exception:  # noqa: BLE001
                pass
            self._apply_job = None
        try:
            self._on_close_cb()
        except Exception:  # noqa: BLE001
            pass
        _destroy_safely(self)
