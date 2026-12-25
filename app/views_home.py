"""Главная страница Sonora: поиск, недавние запросы, подборки и карточки."""
from __future__ import annotations

import time
import tkinter as tk
from typing import Any, Callable

import customtkinter as ctk

from . import art
from .config import format_duration, is_cached, plural_ru
from .theme import Palette, resolve_asset
from .widgets import attach_tooltip, make_button, make_chip, make_icon_button
from .views_core import SearchRow, build_empty_state

QUICK_QUERIES = ["Daft Punk — Instant Crush", "Кино — Группа крови", "lo-fi beats for coding"]

CARD_W = 164
CARD_H = 212
COVER = 140


def _greeting() -> str:
    hour = time.localtime().tm_hour
    if 5 <= hour < 12:
        return "Доброе утро"
    if 12 <= hour < 18:
        return "Добрый день"
    if 18 <= hour < 23:
        return "Добрый вечер"
    return "Доброй ночи"


def _is_descendant(widget: Any, ancestor: Any) -> bool:
    w = widget
    while w is not None:
        if w is ancestor:
            return True
        w = getattr(w, "master", None)
    return False


class TrackCard(ctk.CTkFrame):
    """Карточка трека для горизонтальных подборок на главной."""

    def __init__(self, app, master, track: dict[str, Any], view, *, width: int = CARD_W):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self.track = track
        self.track_id = str(track["id"])
        self.view = view
        self._hover = False
        self._play_state: str | None = None
        super().__init__(
            master, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border,
            width=CARD_W, height=CARD_H,
        )
        self.pack_propagate(False)
        self.grid_propagate(False)

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=12, pady=(10, 8))

        cover_pil = art.make_cover(track, COVER)
        self.cover_img = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(COVER, COVER))
        self.cover = ctk.CTkLabel(
            wrap, text="", image=self.cover_img, fg_color="transparent", width=COVER, height=COVER, cursor="hand2",
        )
        self.cover.pack()

        self.title_label = ctk.CTkLabel(
            wrap, text="", font=app.font(13, "bold"), text_color=p.text, fg_color="transparent",
            anchor="w", justify="left", cursor="hand2",
        )
        self.title_label.pack(fill="x", pady=(7, 0), anchor="w")
        self.author_label = ctk.CTkLabel(
            wrap, text="", font=app.font(11), text_color=p.text_muted, fg_color="transparent",
            anchor="w", justify="left", cursor="hand2",
        )
        self.author_label.pack(fill="x", pady=(1, 0), anchor="w")
        self.set_width(width)

        self.play_btn = ctk.CTkButton(
            self, text="", image=app.icon("play", 15, p.on_accent), width=34, height=34, corner_radius=17,
            fg_color=p.accent, hover_color=p.accent_hover, command=self._on_play, cursor="hand2",
        )
        self.play_btn.place(x=CARD_W - 12 - 6 - 34, y=10 + COVER - 6 - 34)

        for w in (self, self.cover, self.title_label, self.author_label):
            try:
                w.bind("<Button-1>", self._on_click, add="+")
                w.bind("<Enter>", self._on_enter, add="+")
                w.bind("<Leave>", self._on_leave, add="+")
            except Exception:  # noqa: BLE001
                pass
        for w in (self, self.cover, self.title_label, self.author_label, self.play_btn):
            try:
                w.bind("<Button-3>", self._on_menu, add="+")
            except Exception:  # noqa: BLE001
                pass
        try:
            self.play_btn.bind("<Enter>", self._on_enter, add="+")
            self.play_btn.bind("<Leave>", self._on_leave, add="+")
        except Exception:  # noqa: BLE001
            pass

        self.set_play_state(app.row_state(self.track_id))

    def set_width(self, width: int) -> None:
        text_w = max(80, int(width) - 28)
        self.title_label.configure(text=self.app.elide(str(self.track.get("title", "")), text_w, 13, "bold"))
        self.author_label.configure(text=self.app.elide(str(self.track.get("uploader", "")), text_w, 11))

    def update_cover(self) -> None:
        cover_pil = art.make_cover(self.track, COVER)
        self.cover_img = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(COVER, COVER))
        self.cover.configure(image=self.cover_img)

    def _on_play(self) -> None:
        self.app.track_row_clicked(self.track_id)

    def _on_click(self, _event=None):
        self.app.track_row_clicked(self.track_id)
        return "break"

    def _on_menu(self, event):
        self.view.open_track_menu(self.track, event.x_root, event.y_root)
        return "break"

    def _on_enter(self, _event=None) -> None:
        self._set_hover(True)

    def _on_leave(self, _event=None) -> None:
        try:
            self.after(30, self._check_hover)
        except Exception:  # noqa: BLE001
            pass

    def _check_hover(self) -> None:
        try:
            if not self.winfo_exists():
                return
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            inside = x0 <= px < x0 + self.winfo_width() and y0 <= py < y0 + self.winfo_height()
            self._set_hover(inside)
        except Exception:  # noqa: BLE001
            pass

    def _set_hover(self, on: bool) -> None:
        if on == self._hover:
            return
        self._hover = on
        p = self.p
        try:
            self.configure(fg_color=p.card_hover if on else p.card, border_color=p.border_strong if on else p.border)
        except Exception:  # noqa: BLE001
            pass

    def set_play_state(self, state: str | None) -> None:
        self._play_state = state
        p = self.p
        is_current = state is not None
        if state == "playing":
            icon, title_color = "pause", p.accent_text
        elif state == "loading":
            icon, title_color = "dots", p.accent_text
        else:
            icon, title_color = "play", p.accent_text if is_current else p.text
        try:
            self.play_btn.configure(image=self.app.icon(icon, 15, p.on_accent), fg_color=p.accent,
                                    hover_color=p.accent_hover)
            self.title_label.configure(text_color=title_color)
            tip = getattr(self.play_btn, "_sonora_tooltip", None)
            if tip is not None:
                tip.text = "Пауза" if state == "playing" else "Воспроизвести"
        except Exception:  # noqa: BLE001
            pass


class PlaylistCard(ctk.CTkFrame):
    """Карточка плейлиста на главной."""

    def __init__(self, app, master, playlist: dict[str, Any], view):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self.playlist = playlist
        self.playlist_id = str(playlist.get("id") or "")
        self.view = view
        self._hover = False
        name = str(playlist.get("name") or "Плейлист")
        count = len(playlist.get("track_ids") or [])
        super().__init__(
            master, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border,
            width=CARD_W, height=CARD_H,
        )
        self.pack_propagate(False)
        self.grid_propagate(False)

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=12, pady=(10, 8))
        cover_pil = art.make_cover({"id": f"playlist:{self.playlist_id}", "title": name, "uploader": ""}, COVER)
        self.cover_img = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(COVER, COVER))
        self.cover = ctk.CTkLabel(
            wrap, text="", image=self.cover_img, fg_color="transparent", width=COVER, height=COVER, cursor="hand2",
        )
        self.cover.pack()

        self.title_label = ctk.CTkLabel(
            wrap, text=app.elide(name, COVER - 6, 13, "bold"), font=app.font(13, "bold"),
            text_color=p.text, fg_color="transparent", anchor="w", justify="left", cursor="hand2",
        )
        self.title_label.pack(fill="x", pady=(7, 0), anchor="w")
        self.count_label = ctk.CTkLabel(
            wrap, text=f"{count} {plural_ru(count, 'трек', 'трека', 'треков')}", font=app.font(11),
            text_color=p.text_muted, fg_color="transparent", anchor="w", justify="left", cursor="hand2",
        )
        self.count_label.pack(fill="x", pady=(1, 0), anchor="w")

        for w in (self, self.cover, self.title_label, self.count_label):
            try:
                w.bind("<Button-1>", self._open, add="+")
                w.bind("<Button-3>", self._on_menu, add="+")
                w.bind("<Enter>", self._on_enter, add="+")
                w.bind("<Leave>", self._on_leave, add="+")
            except Exception:  # noqa: BLE001
                pass
        try:
            self._menu_btn = ctk.CTkButton(
                self, text="", image=app.icon("dots", 16, p.on_accent), width=34, height=34, corner_radius=17,
                fg_color=p.accent, hover_color=p.accent_hover, command=self._on_menu_click, cursor="hand2",
            )
            self._menu_btn.place(x=CARD_W - 12 - 6 - 34, y=10 + COVER - 6 - 34)
            self._menu_btn.bind("<Enter>", self._on_enter, add="+")
            self._menu_btn.bind("<Leave>", self._on_leave, add="+")
        except Exception:  # noqa: BLE001
            self._menu_btn = None

    def _open(self, _event=None):
        if self.playlist_id:
            self.app.switch_view(f"playlist:{self.playlist_id}")
        return "break"

    def _on_menu_click(self) -> None:
        try:
            btn = self._menu_btn
            x = btn.winfo_rootx() + 4 if btn is not None else self.winfo_rootx() + 40
            y = btn.winfo_rooty() + btn.winfo_height() + 4 if btn is not None else self.winfo_rooty() + 40
        except Exception:  # noqa: BLE001
            x, y = self.winfo_rootx() + 40, self.winfo_rooty() + 40
        self.view.open_playlist_menu(self.playlist, x, y)

    def _on_menu(self, event):
        self.view.open_playlist_menu(self.playlist, event.x_root, event.y_root)
        return "break"

    def _on_enter(self, _event=None) -> None:
        self._set_hover(True)

    def _on_leave(self, _event=None) -> None:
        try:
            self.after(30, self._check_hover)
        except Exception:  # noqa: BLE001
            pass

    def _check_hover(self) -> None:
        try:
            if not self.winfo_exists():
                return
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            self._set_hover(x0 <= px < x0 + self.winfo_width() and y0 <= py < y0 + self.winfo_height())
        except Exception:  # noqa: BLE001
            pass

    def _set_hover(self, on: bool) -> None:
        if on == self._hover:
            return
        self._hover = on
        p = self.p
        try:
            self.configure(fg_color=p.card_hover if on else p.card, border_color=p.border_strong if on else p.border)
        except Exception:  # noqa: BLE001
            pass


class NewPlaylistCard(ctk.CTkFrame):
    """Карточка «Новый плейлист» в ряду плейлистов."""

    def __init__(self, app, master, view):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self.view = view
        self._hover = False
        super().__init__(
            master, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border,
            width=CARD_W, height=CARD_H,
        )
        self.pack_propagate(False)
        self.grid_propagate(False)
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=12, pady=(10, 8))
        self.cover = ctk.CTkFrame(wrap, fg_color=p.elevated, corner_radius=16, width=COVER, height=COVER)
        self.cover.pack()
        self.cover.pack_propagate(False)
        ctk.CTkLabel(self.cover, text="", image=app.icon("plus", 34, p.accent_text),
                     fg_color="transparent").pack(expand=True)
        self.title_label = ctk.CTkLabel(
            wrap, text="Новый плейлист", font=app.font(13, "bold"), text_color=p.text,
            fg_color="transparent", anchor="w", cursor="hand2",
        )
        self.title_label.pack(fill="x", pady=(7, 0), anchor="w")
        self.sub_label = ctk.CTkLabel(
            wrap, text="Создать свою подборку", font=app.font(11), text_color=p.text_muted,
            fg_color="transparent", anchor="w", cursor="hand2",
        )
        self.sub_label.pack(fill="x", pady=(1, 0), anchor="w")
        for w in (self, self.cover, self.title_label, self.sub_label):
            try:
                w.bind("<Button-1>", self._create, add="+")
                w.bind("<Enter>", self._on_enter, add="+")
                w.bind("<Leave>", self._on_leave, add="+")
            except Exception:  # noqa: BLE001
                pass

    def _create(self, _event=None):
        self.app.prompt_create_playlist()
        return "break"

    def _on_enter(self, _event=None) -> None:
        if self._hover:
            return
        self._hover = True
        try:
            self.configure(fg_color=self.p.card_hover, border_color=self.p.border_strong)
        except Exception:  # noqa: BLE001
            pass

    def _on_leave(self, _event=None) -> None:
        try:
            self.after(30, self._check_hover)
        except Exception:  # noqa: BLE001
            pass

    def _check_hover(self) -> None:
        try:
            if not self.winfo_exists():
                return
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            inside = x0 <= px < x0 + self.winfo_width() and y0 <= py < y0 + self.winfo_height()
            self._hover = inside
            self.configure(fg_color=self.p.card_hover if inside else self.p.card,
                           border_color=self.p.border_strong if inside else self.p.border)
        except Exception:  # noqa: BLE001
            pass


class HomeView(ctk.CTkFrame):
    """Стартовая страница: логотип, поиск, аватар, недавние запросы и подборки."""

    def __init__(self, app, master, width: int = 900):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self._width = max(420, int(width))
        self.rows: dict[str, SearchRow] = {}
        self.cards: dict[str, list[TrackCard]] = {}
        self.playlist_cards: list[PlaylistCard] = []
        self._dropdown_visible = False
        self._click_bind = None
        self._focus_out_job = None
        self._feed_refresh_job = None
        self._menu: tk.Menu | None = None
        self._results_wrap = None
        self._active = True
        self._dirty = False
        self._render_sig: tuple[Any, ...] | None = None
        super().__init__(master, fg_color=p.page_bg, corner_radius=0)
        self.grid(row=0, column=0, sticky="nsew")
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_header()
        self.body = ctk.CTkScrollableFrame(
            self, fg_color=p.page_bg, corner_radius=0,
            scrollbar_button_color=p.scrollbar, scrollbar_button_hover_color=p.border_strong,
            scrollbar_fg_color=p.page_bg,
        )
        self.body.grid(row=1, column=0, sticky="nsew")
        self._build_dropdown()
        self._render_body()
        try:
            self.bind("<Configure>", self._on_configure, add="+")
        except Exception:  # noqa: BLE001
            pass
        try:
            top = self.winfo_toplevel()
            self._click_bind = top.bind("<Button-1>", self._on_top_click, add="+")
        except Exception:  # noqa: BLE001
            self._click_bind = None

    # ------------------------------------------------------------------ шапка
    def _build_header(self) -> None:
        app, p = self.app, self.p
        header = ctk.CTkFrame(self, fg_color=p.page_bg, corner_radius=0)
        header.grid(row=0, column=0, sticky="ew", padx=28, pady=(16, 8))
        header.grid_columnconfigure(1, weight=1)
        self.header = header

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")
        if getattr(app, "logo_img", None) is not None:
            ctk.CTkLabel(brand, text="", image=app.logo_img, fg_color="transparent").pack(side="left", padx=(0, 10))
        ctk.CTkLabel(brand, text="Sonora", font=app.font(23, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")

        self.query_var = tk.StringVar(value=str(app.search_state.get("query", "")))
        box = ctk.CTkFrame(header, fg_color=p.card, corner_radius=23, border_width=1, border_color=p.border)
        box.grid(row=0, column=1, sticky="ew", padx=(26, 20))
        box.grid_columnconfigure(1, weight=1)
        self.search_box = box

        self.search_btn = make_icon_button(
            app, box, "search", self._submit, size=34, icon_size=17, color=p.text_muted,
            hover_color=p.card_hover, fg_color="transparent", tooltip="Найти (Enter)",
        )
        self.search_btn.grid(row=0, column=0, padx=(8, 2), pady=6)

        self.entry = ctk.CTkEntry(
            box, textvariable=self.query_var, placeholder_text="Трек, исполнитель или ссылка…",
            height=40, fg_color=p.card, border_width=0, corner_radius=0,
            text_color=p.text, placeholder_text_color=p.text_faint, font=app.font(14),
        )
        self.entry.grid(row=0, column=1, sticky="ew", pady=3)

        self.clear_btn = make_icon_button(
            app, box, "close", self._clear_search, size=30, icon_size=14, color=p.text_faint,
            hover_color=p.card_hover, fg_color="transparent", tooltip="Очистить поиск",
        )
        self.clear_btn.grid(row=0, column=2, padx=(2, 8), pady=6)
        self._sync_clear_btn()

        self.entry.bind("<Return>", lambda _e: self._submit())
        self.entry.bind("<Escape>", self._on_escape)
        self.entry.bind("<FocusIn>", self._on_search_focus, add="+")
        self.entry.bind("<FocusOut>", self._on_search_blur, add="+")
        try:
            self.entry._entry.bind("<KeyRelease>", lambda _e: self._sync_clear_btn(), add="+")
        except Exception:  # noqa: BLE001
            try:
                self.entry.bind("<KeyRelease>", lambda _e: self._sync_clear_btn(), add="+")
            except Exception:  # noqa: BLE001
                pass

        cfg = app.cfg.snapshot()
        prof = cfg.get("profile", {})
        self.nickname = str(prof.get("nickname") or "Меломан")
        self.avatar_btn = ctk.CTkButton(
            header, text="", width=44, height=44, corner_radius=22, fg_color="transparent",
            hover_color=p.card_hover, border_width=0,
            command=lambda: self.app.switch_view("account"),
        )
        self.avatar_btn.grid(row=0, column=2, sticky="e")
        self._refresh_avatar()
        attach_tooltip(self.avatar_btn, app, f"{self.nickname} · мой аккаунт")

    def _refresh_avatar(self) -> None:
        app = self.app
        cfg = app.cfg.snapshot()
        prof = cfg.get("profile", {})
        self.nickname = str(prof.get("nickname") or "Меломан")
        try:
            preset = int(prof.get("avatar_preset") or 0) % 6
        except (TypeError, ValueError):
            preset = 0
        avatar_abs = resolve_asset(str(prof.get("avatar_path") or ""))
        try:
            pil = art.make_avatar(preset, self.nickname, avatar_abs, 42)
            self._avatar_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(42, 42))
            self.avatar_btn.configure(image=self._avatar_img)
        except Exception:  # noqa: BLE001
            pass
        tip = getattr(self.avatar_btn, "_sonora_tooltip", None)
        if tip is not None:
            tip.text = f"{self.nickname} · мой аккаунт"

    def _sync_clear_btn(self) -> None:
        try:
            if str(self.query_var.get() or "").strip():
                self.clear_btn.grid()
            else:
                self.clear_btn.grid_remove()
        except Exception:  # noqa: BLE001
            pass

    def _on_search_focus(self, _event=None) -> None:
        try:
            if self._focus_out_job is not None:
                self.after_cancel(self._focus_out_job)
                self._focus_out_job = None
        except Exception:  # noqa: BLE001
            pass
        if not self.app._closing:
            self._show_dropdown()

    def _on_search_blur(self, _event=None) -> None:
        try:
            if self._focus_out_job is not None:
                self.after_cancel(self._focus_out_job)
        except Exception:  # noqa: BLE001
            pass

        def check():
            self._focus_out_job = None
            if not self._dropdown_visible:
                return
            try:
                focus = self.focus_get()
            except Exception:  # noqa: BLE001
                focus = None
            if focus is not None and (_is_descendant(focus, self.search_box) or _is_descendant(focus, self.dropdown)):
                return
            self._hide_dropdown()

        try:
            self._focus_out_job = self.after(180, check)
        except Exception:  # noqa: BLE001
            self._focus_out_job = None

    # ------------------------------------------------------------------ недавние запросы
    def _build_dropdown(self) -> None:
        p = self.p
        self.dropdown = ctk.CTkFrame(
            self, fg_color=p.elevated, corner_radius=14, border_width=1, border_color=p.border_strong,
        )
        self.dropdown.bind("<Escape>", lambda _e: self._hide_dropdown())

    def _fill_dropdown(self) -> None:
        p = self.p
        for child in self.dropdown.winfo_children():
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass
        top = ctk.CTkFrame(self.dropdown, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(top, text="НЕДАВНИЕ ЗАПРОСЫ", font=self.app.font(10, "bold"), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left")
        searches = self.app.recent_searches()
        if searches:
            clear_btn = ctk.CTkButton(
                top, text="Очистить", command=self.app.clear_searches, height=24, width=76,
                corner_radius=8, fg_color="transparent", hover_color=p.card_hover,
                text_color=p.text_faint, font=self.app.font(10, "bold"),
            )
            clear_btn.pack(side="right")
        if not searches:
            ctk.CTkLabel(
                self.dropdown, text="Пока пусто — введите запрос и нажмите Enter",
                font=self.app.font(12), text_color=p.text_muted, fg_color="transparent",
                anchor="w", justify="left", wraplength=360,
            ).pack(fill="x", padx=16, pady=(4, 12))
            return
        for q in searches[:8]:
            text = self.app.elide(str(q), max(180, self._width - 340), 12)
            try:
                btn = ctk.CTkButton(
                    self.dropdown, text=f"  {text}", anchor="w", height=34, corner_radius=8,
                    fg_color="transparent", hover_color=p.card_hover, text_color=p.text,
                    font=self.app.font(12), image=self.app.icon("clock", 15, p.text_muted), compound="left",
                    command=lambda query=q: self._choose_recent(query),
                )
                btn.pack(fill="x", padx=8, pady=1)
            except Exception:  # noqa: BLE001
                pass
        ctk.CTkLabel(
            self.dropdown, text="Enter — искать на YouTube прямо на главной",
            font=self.app.font(10), text_color=p.text_faint, fg_color="transparent", anchor="w",
        ).pack(fill="x", padx=16, pady=(6, 8))

    def _show_dropdown(self) -> None:
        try:
            if not self.dropdown.winfo_exists():
                return
        except Exception:  # noqa: BLE001
            return
        self._fill_dropdown()
        self._dropdown_visible = True
        self._position_dropdown()

    def _position_dropdown(self) -> None:
        if not self._dropdown_visible:
            return
        try:
            self.update_idletasks()
            width = max(300, min(self.search_box.winfo_width(), max(260, self.winfo_width() - 16)))
            x = self.search_box.winfo_rootx() - self.winfo_rootx()
            x = max(8, min(x, max(8, self.winfo_width() - width - 8)))
            y = self.search_box.winfo_rooty() - self.winfo_rooty() + self.search_box.winfo_height() + 6
            self.dropdown.configure(width=width)
            self.dropdown.place(x=x, y=y)
            self.dropdown.lift()
        except Exception:  # noqa: BLE001
            pass

    def _hide_dropdown(self) -> None:
        self._dropdown_visible = False
        try:
            self.dropdown.place_forget()
        except Exception:  # noqa: BLE001
            pass

    def _choose_recent(self, query: str) -> None:
        self.query_var.set(query)
        self._sync_clear_btn()
        self._hide_dropdown()
        self._submit(query)

    def on_searches_changed(self) -> None:
        if self._dropdown_visible:
            self._fill_dropdown()
            self._position_dropdown()

    def _on_top_click(self, event) -> None:
        if not self._dropdown_visible:
            return
        try:
            widget = event.widget
        except Exception:  # noqa: BLE001
            widget = None
        if widget is not None and (_is_descendant(widget, self.dropdown) or _is_descendant(widget, self.search_box)):
            return
        self._hide_dropdown()

    def _on_configure(self, event=None) -> None:
        try:
            if event is not None and getattr(event, "widget", None) is not self:
                return
        except Exception:  # noqa: BLE001
            pass
        if self._dropdown_visible:
            self._position_dropdown()

    def _on_escape(self, _event=None):
        if self._dropdown_visible:
            self._hide_dropdown()
            return "break"
        st = self.app.search_state
        if self.query_var.get() or st.get("query") or st.get("searched"):
            self._back_home()
            return "break"
        return None

    # ------------------------------------------------------------------ действия поиска
    def focus_search(self) -> None:
        try:
            self.entry.focus_set()
            if self.query_var.get():
                self.entry.icursor("end")
        except Exception:  # noqa: BLE001
            pass

    def _submit(self, query: str | None = None) -> None:
        q = " ".join(str(self.query_var.get() if query is None else query).split())
        if not q:
            self.app.show_toast("Введите поисковый запрос", "error")
            self.focus_search()
            return
        if self.query_var.get() != q:
            self.query_var.set(q)
        self._sync_clear_btn()
        self._hide_dropdown()
        self.app.start_search(q)

    def _clear_search(self) -> None:
        self.query_var.set("")
        self._sync_clear_btn()
        st = self.app.search_state
        if st.get("query") or st.get("searched") or st.get("loading") or st.get("error") or st.get("results"):
            self.app.clear_search()
        try:
            self.entry.focus_set()
        except Exception:  # noqa: BLE001
            pass

    def _back_home(self) -> None:
        self.query_var.set("")
        self._sync_clear_btn()
        self._hide_dropdown()
        self.app.clear_search()

    def _start_quick(self, query: str) -> None:
        self.query_var.set(query)
        self._sync_clear_btn()
        self._submit(query)

    def _is_searching(self) -> bool:
        st = self.app.search_state
        return bool(st.get("query") or st.get("loading") or st.get("searched") or st.get("error"))

    def exit_search(self) -> bool:
        if self._is_searching() or str(self.query_var.get() or "").strip():
            self.query_var.set("")
            self._sync_clear_btn()
            self.app.clear_search()
            return True
        self.scroll_top()
        return False

    def scroll_top(self) -> None:
        try:
            self.body._parent_canvas.yview_moveto(0.0)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ активация/скрытие
    def on_deactivate(self) -> None:
        """Уходим с главной: она остаётся в памяти, просто прячем лишнее."""
        self._active = False
        self._hide_dropdown()
        job = self._focus_out_job
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass
            self._focus_out_job = None

    def on_activate(self, width: int | None = None) -> None:
        """Возврат на сохранённую главную: пересобираем только то, что изменилось."""
        self._active = True
        if width is not None:
            self.on_resize(width)
        q = str(self.app.search_state.get("query") or "")
        try:
            if self.query_var.get() != q:
                self.query_var.set(q)
        except Exception:  # noqa: BLE001
            pass
        self._sync_clear_btn()
        old_ss, old_ds = self._render_sig if self._render_sig is not None else (None, None)
        ss, ds = self._state_sig()
        if old_ss != ss:
            self._dirty = False
            self._render_body(reset_scroll=True)
        elif old_ds != ds or self._dirty:
            self._dirty = False
            self._render_body(preserve_scroll=True)

    def _search_sig(self) -> tuple[Any, ...]:
        st = self.app.search_state
        return (
            self._is_searching(),
            str(st.get("query") or ""),
            bool(st.get("loading")),
            str(st.get("error") or ""),
            tuple(str(r.get("id") or "") for r in (st.get("results") or [])),
        )

    def _feed_sig(self) -> tuple[Any, ...]:
        app = self.app
        tracks = app.library.all()
        recent = app.recent_tracks()
        fav_ids = tuple(str(i) for i in app.playlists.favorites())
        playlists = app.playlists.playlists()
        return (
            tuple((str(t.get("id") or ""), str(t.get("title") or ""), str(t.get("uploader") or "")) for t in tracks),
            tuple(str(t.get("id") or "") for t in recent[:10]),
            fav_ids,
            tuple(
                (str(p.get("id") or ""), str(p.get("name") or ""), len(p.get("track_ids") or []))
                for p in playlists
            ),
            self.nickname,
        )

    def _state_sig(self) -> tuple[Any, Any]:
        ss = self._search_sig()
        return (ss, None if ss[0] else self._feed_sig())

    # ------------------------------------------------------------------ отрисовка
    def _render_body(self, preserve_scroll: bool = False, reset_scroll: bool = False) -> None:
        top = 0.0
        if preserve_scroll:
            try:
                top = self.body._parent_canvas.yview()[0]
            except Exception:  # noqa: BLE001
                top = 0.0
        for child in self.body.winfo_children():
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.rows = {}
        self.cards = {}
        self.playlist_cards = []
        self._results_wrap = None
        searching = self._is_searching()
        if searching:
            self._render_search_results()
        else:
            self._render_feed()
        try:
            self.body._parent_canvas.update_idletasks()
            target = 0.0 if reset_scroll or searching else top
            self.body._parent_canvas.yview_moveto(max(0.0, min(1.0, target)))
        except Exception:  # noqa: BLE001
            pass
        self._render_sig = self._state_sig()

    def _render_feed(self) -> None:
        app, p = self.app, self.p
        tracks = app.library.all()
        recent = app.recent_tracks()
        fav_ids = [str(i) for i in app.playlists.favorites()]
        fav_tracks = []
        for tid in fav_ids:
            tr = app.library.get(tid)
            if tr:
                fav_tracks.append(tr)
        playlists = app.playlists.playlists()

        hero = ctk.CTkFrame(self.body, fg_color="transparent")
        hero.pack(fill="x", padx=28, pady=(8, 2))
        left = ctk.CTkFrame(hero, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            left, text=f"{_greeting()}, {self.nickname}!", font=app.font(26, "bold"),
            text_color=p.text, fg_color="transparent", anchor="w",
        ).pack(anchor="w")
        subtitle = ("Поиск и подборки — всё на одном экране" if tracks
                    else "Найдите музыку в YouTube — она появится здесь")
        ctk.CTkLabel(left, text=subtitle, font=app.font(13), text_color=p.text_muted,
                     fg_color="transparent", anchor="w").pack(anchor="w", pady=(4, 0))

        actions = ctk.CTkFrame(hero, fg_color="transparent")
        actions.pack(side="right", anchor="e")
        if tracks:
            make_button(
                app, actions, "Слушать всё", app.play_all, style="primary", icon="play",
                height=40, width=148, font_size=13, corner_radius=12, tooltip="Воспроизвести библиотеку",
            ).pack(side="left", padx=(0, 8))
            make_button(
                app, actions, "Перемешать", app.shuffle_play_all, style="soft", icon="shuffle",
                height=40, width=142, font_size=13, corner_radius=12, tooltip="Перемешать все треки",
            ).pack(side="left")
        else:
            make_button(
                app, actions, "Найти музыку", self.focus_search, style="primary", icon="search",
                height=40, width=156, font_size=13, corner_radius=12,
            ).pack(side="left")

        if not tracks:
            empty = build_empty_state(
                app, self.body, "library", "Библиотека пока пуста",
                "Введите название трека или исполнителя в поиске сверху. Результаты появятся "
                "прямо здесь, а добавленные треки — в подборках на этой странице.",
                button_text="Начать поиск", button_icon="search", command=self.focus_search,
                chips=[(q, (lambda query=q: self._start_quick(query))) for q in QUICK_QUERIES],
            )
            empty.pack(anchor="center", pady=(30, 24))
            return

        if recent:
            self._build_track_shelf("Недавние", recent[:10])
        quick = self._quick_picks(tracks, recent)
        if quick:
            self._build_track_shelf("Быстрый выбор", quick[:8], subtitle_text="Начните с этих треков")
        if fav_tracks:
            self._build_track_shelf(
                "Мне нравится", fav_tracks[:10], link_text="Все любимые",
                link_command=lambda: app.switch_view("favorites"),
            )
        self._build_playlist_shelf(playlists)

        ctk.CTkLabel(
            self.body,
            text="Правый клик по карточке — действия с треком · Shift+колесо над рядом — прокрутка вбок",
            font=app.font(11), text_color=p.text_faint, fg_color="transparent",
        ).pack(anchor="w", padx=30, pady=(6, 20))

    def _quick_picks(self, tracks: list[dict[str, Any]], recent: list[dict[str, Any]]) -> list[dict[str, Any]]:
        recent_ids = {str(t.get("id") or "") for t in recent}
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for t in tracks:
            tid = str(t.get("id") or "")
            if tid and tid not in recent_ids and tid not in seen:
                out.append(t)
                seen.add(tid)
            if len(out) >= 8:
                return out
        for t in tracks:
            tid = str(t.get("id") or "")
            if tid and tid not in seen:
                out.append(t)
                seen.add(tid)
            if len(out) >= 8:
                break
        return out

    def _shelf_header(self, parent, title: str, count: int) -> ctk.CTkFrame:
        p = self.p
        head = ctk.CTkFrame(parent, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(0, 8))
        ctk.CTkLabel(head, text=title, font=self.app.font(19, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")
        make_chip(self.app, head, str(count), fg=p.accent_soft, color=p.accent_text,
                  font_size=11, height=22).pack(side="left", padx=(10, 0))
        return head

    def _make_shelf_row(self, section) -> ctk.CTkScrollableFrame:
        p = self.p
        row = ctk.CTkScrollableFrame(
            section, orientation="horizontal", height=232, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=p.scrollbar, scrollbar_button_hover_color=p.border_strong,
            scrollbar_fg_color=p.page_bg,
        )
        row.pack(fill="x", padx=(22, 10), pady=(0, 2))
        return row

    def _shelf_tools(self, head: ctk.CTkFrame, row: ctk.CTkScrollableFrame, *,
                     link_text: str | None = None, link_command: Callable | None = None) -> None:
        p = self.p
        tools = ctk.CTkFrame(head, fg_color="transparent")
        tools.pack(side="right")
        if link_text and link_command:
            make_button(
                self.app, tools, link_text, link_command, style="ghost", icon="chevron_right",
                icon_size=14, height=30, width=0, font_size=12, corner_radius=9, bold=False,
            ).pack(side="left", padx=(0, 6))
        make_icon_button(
            self.app, tools, "chevron_left", lambda: self._scroll_shelf(row, -1), size=28, icon_size=14,
            color=p.text_faint, hover_color=p.card_hover, fg_color="transparent", tooltip="Прокрутить влево",
        ).pack(side="left")
        make_icon_button(
            self.app, tools, "chevron_right", lambda: self._scroll_shelf(row, 1), size=28, icon_size=14,
            color=p.text_faint, hover_color=p.card_hover, fg_color="transparent", tooltip="Прокрутить вправо",
        ).pack(side="left", padx=(2, 0))

    def _scroll_shelf(self, row: ctk.CTkScrollableFrame, direction: int) -> None:
        try:
            cv = row._parent_canvas
            lo, hi = cv.xview()
            span = max(0.01, hi - lo)
            target = max(0.0, min(1.0 - span, lo + direction * span * 0.7))
            cv.xview_moveto(target)
        except Exception:  # noqa: BLE001
            pass

    def _bind_wheel_recursive(self, widget: Any, row: ctk.CTkScrollableFrame) -> None:
        def handler(event, row=row):
            try:
                delta = int(getattr(event, "delta", 0) or 0)
                shift = bool(int(getattr(event, "state", 0) or 0) & 0x0001)
                if shift:
                    if delta:
                        cv = row._parent_canvas
                        lo, hi = cv.xview()
                        span = max(0.01, hi - lo)
                        direction = -1 if delta > 0 else 1
                        target = max(0.0, min(1.0 - span, lo + direction * span * 0.35))
                        cv.xview_moveto(target)
                elif delta:
                    self.body._parent_canvas.yview_scroll(-int(delta / 6), "units")
            except Exception:  # noqa: BLE001
                pass
            return "break"

        try:
            widget.bind("<MouseWheel>", handler, add="+")
        except Exception:  # noqa: BLE001
            pass
        try:
            for child in widget.winfo_children():
                self._bind_wheel_recursive(child, row)
        except Exception:  # noqa: BLE001
            pass

    def _build_track_shelf(self, title: str, tracks: list[dict[str, Any]], *,
                           subtitle_text: str | None = None, link_text: str | None = None,
                           link_command: Callable | None = None) -> None:
        p = self.p
        section = ctk.CTkFrame(self.body, fg_color="transparent")
        section.pack(fill="x", pady=(14, 2))
        head = self._shelf_header(section, title, len(tracks))
        if subtitle_text:
            ctk.CTkLabel(head, text=subtitle_text, font=self.app.font(12), text_color=p.text_faint,
                         fg_color="transparent").pack(side="left", padx=(10, 0), pady=(4, 0))
        row = self._make_shelf_row(section)
        self._shelf_tools(head, row, link_text=link_text, link_command=link_command)
        for track in tracks:
            card = TrackCard(self.app, row, track, self)
            card.pack(side="left", padx=(0, 10), pady=(2, 4))
            self.cards.setdefault(str(track["id"]), []).append(card)
        self._bind_wheel_recursive(row, row)
        try:
            self._bind_wheel_recursive(row._parent_canvas, row)
        except Exception:  # noqa: BLE001
            pass

    def _build_playlist_shelf(self, playlists: list[dict[str, Any]]) -> None:
        p = self.p
        section = ctk.CTkFrame(self.body, fg_color="transparent")
        section.pack(fill="x", pady=(14, 2))
        head = self._shelf_header(section, "Плейлисты", len(playlists))
        row = self._make_shelf_row(section)
        self._shelf_tools(head, row)
        new_card = NewPlaylistCard(self.app, row, self)
        new_card.pack(side="left", padx=(0, 10), pady=(2, 4))
        for pl in reversed(playlists):
            card = PlaylistCard(self.app, row, pl, self)
            card.pack(side="left", padx=(0, 10), pady=(2, 4))
            self.playlist_cards.append(card)
        self._bind_wheel_recursive(row, row)
        try:
            self._bind_wheel_recursive(row._parent_canvas, row)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ поиск на главной
    def _render_search_results(self) -> None:
        app, p = self.app, self.p
        st = app.search_state
        query = str(st.get("query") or "")
        loading = bool(st.get("loading"))
        error = str(st.get("error") or "")
        results = list(st.get("results") or [])
        searched = bool(st.get("searched"))

        head = ctk.CTkFrame(self.body, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(14, 12))
        make_button(
            app, head, "На главную", self._back_home, style="soft", icon="chevron_left",
            height=38, width=154, font_size=12, corner_radius=11, tooltip="Вернуться к подборкам",
        ).pack(side="left")
        title_box = ctk.CTkFrame(head, fg_color="transparent")
        title_box.pack(side="left", padx=(16, 0))
        ctk.CTkLabel(title_box, text="Поиск в YouTube", font=app.font(20, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        if query:
            ctk.CTkLabel(
                title_box, text=f"Запрос: «{app.elide(query, 520, 12)}»", font=app.font(12),
                text_color=p.text_muted, fg_color="transparent", anchor="w",
            ).pack(anchor="w", pady=(1, 0))
        if results and not loading and not error:
            make_chip(app, head, str(len(results)), fg=p.accent_soft, color=p.accent_text).pack(side="right")

        results_wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        results_wrap.pack(fill="x")
        self._results_wrap = results_wrap

        if loading:
            info = ctk.CTkFrame(results_wrap, fg_color="transparent")
            info.pack(fill="x", padx=28, pady=(4, 10))
            ctk.CTkLabel(info, text="Ищем на YouTube…", font=app.font(16, "bold"),
                         text_color=p.accent_text, fg_color="transparent").pack(side="left")
            ctk.CTkLabel(info, text="обычно это занимает 2–5 секунд", font=app.font(12),
                         text_color=p.text_faint, fg_color="transparent").pack(side="left", padx=(12, 0), pady=(3, 0))
            for _ in range(6):
                self._skeleton_row().pack(fill="x", padx=28, pady=(0, 8))
            return

        if error:
            frame = ctk.CTkFrame(results_wrap, fg_color="transparent")
            frame.pack(anchor="center", pady=(34, 24))
            img_pil = art.make_empty_art("search", p, 148)
            img = ctk.CTkImage(light_image=img_pil, dark_image=img_pil, size=(148, 148))
            ctk.CTkLabel(frame, text="", image=img, fg_color="transparent").pack()
            ctk.CTkLabel(frame, text="Не удалось выполнить поиск", font=app.font(21, "bold"),
                         text_color=p.text, fg_color="transparent").pack(pady=(6, 6))
            ctk.CTkLabel(frame, text=error[:300], font=app.font(13), text_color=p.text_muted,
                         fg_color="transparent", wraplength=500, justify="center").pack()
            make_button(app, frame, "Повторить", lambda: app.start_search(query), style="soft",
                        icon="reset", width=150, height=40).pack(pady=(18, 6))
            return

        if results:
            hint = ctk.CTkFrame(results_wrap, fg_color="transparent")
            hint.pack(fill="x", padx=28, pady=(0, 10))
            ctk.CTkLabel(hint, text="Результаты поиска", font=app.font(17, "bold"),
                         text_color=p.text, fg_color="transparent").pack(side="left")
            ctk.CTkLabel(hint, text="аудио скачается в фоне после добавления", font=app.font(12),
                         text_color=p.text_faint, fg_color="transparent").pack(side="right")
            container = ctk.CTkFrame(results_wrap, fg_color="transparent")
            container.pack(fill="x", padx=28, pady=(0, 26))
            for res in results[:10]:
                row = SearchRow(app, container, res, self._width)
                row.pack(fill="x", pady=(0, 8))
                self.rows[str(res["id"])] = row
            return

        if searched:
            empty = build_empty_state(
                app, results_wrap, "search", "Ничего не найдено",
                "Попробуйте изменить запрос: добавьте имя исполнителя или уточните название трека.",
                button_text="Изменить запрос", button_icon="search", command=self.focus_search,
            )
            empty.pack(anchor="center", pady=(24, 20))
            return

        chips = [(q, (lambda query=q: self._start_quick(query))) for q in QUICK_QUERIES]
        empty = build_empty_state(
            app, results_wrap, "search", "Найдите что-нибудь для своей библиотеки",
            "Введите название трека или исполнителя. Здесь появятся 10 лучших результатов YouTube "
            "с превью, автором и длительностью.",
            chips=chips,
        )
        empty.pack(anchor="center", pady=(12, 20))

    def _skeleton_row(self) -> ctk.CTkFrame:
        p = self.p
        row = ctk.CTkFrame(self._results_wrap, fg_color=p.card, corner_radius=14, border_width=1,
                           border_color=p.border, height=94)
        row.grid_propagate(False)
        row.pack_propagate(False)
        row.grid_columnconfigure(1, weight=1)
        ph = ctk.CTkFrame(row, width=120, height=68, corner_radius=9, fg_color=p.elevated)
        ph.grid(row=0, column=0, padx=(12, 16), pady=12)
        ph.grid_propagate(False)
        bars = ctk.CTkFrame(row, fg_color="transparent")
        bars.grid(row=0, column=1, sticky="w")
        w = max(180, int(self._width * 0.42))
        ctk.CTkFrame(bars, width=w, height=13, corner_radius=6, fg_color=p.elevated).pack(anchor="w")
        ctk.CTkFrame(bars, width=int(w * 0.55), height=9, corner_radius=4, fg_color=p.elevated).pack(
            anchor="w", pady=(10, 0))
        ctk.CTkFrame(row, width=118, height=36, corner_radius=10, fg_color=p.elevated).grid(
            row=0, column=2, padx=(12, 14))
        return row

    # ------------------------------------------------------------------ контекстные меню
    def _new_menu(self) -> tk.Menu:
        p = self.p
        old = getattr(self, "_menu", None)
        if old is not None:
            try:
                old.destroy()
            except Exception:  # noqa: BLE001
                pass
        menu = tk.Menu(
            self, tearoff=0, bg=p.elevated, fg=p.text, activebackground=p.accent_soft,
            activeforeground=p.accent_text, disabledforeground=p.text_faint, bd=0,
            relief="flat", font=("Segoe UI", 10),
        )
        self._menu = menu
        return menu

    def _build_track_menu(self, track: dict[str, Any]) -> tk.Menu:
        app = self.app
        tid = str(track.get("id") or "")
        menu = self._new_menu()
        state = app.row_state(tid)
        if state == "playing":
            menu.add_command(label="Пауза", command=app.toggle_play)
        else:
            menu.add_command(label="Воспроизвести", command=lambda: app.track_row_clicked(tid))
        if not is_cached(tid):
            pstate = app.preview_state_for(tid)
            if pstate in ("playing", "loading"):
                menu.add_command(label="Остановить предпросмотр", command=lambda: app.toggle_preview(track))
            else:
                menu.add_command(label="Предпрослушать 30 сек", command=lambda: app.toggle_preview(track))
        menu.add_separator()
        fav = app.is_favorite(tid)
        menu.add_command(
            label="Убрать из «Мне нравится»" if fav else "Мне нравится",
            command=lambda: app.toggle_favorite(tid),
        )
        menu.add_command(label="Добавить в плейлист…", command=lambda: app.open_playlist_picker(tid))
        menu.add_separator()
        menu.add_command(label="Удалить из библиотеки…", command=lambda: app.prompt_remove_track(tid))
        return menu

    def open_track_menu(self, track: dict[str, Any], x_root: int, y_root: int) -> None:
        try:
            menu = self._build_track_menu(track)
            menu.tk_popup(int(x_root), int(y_root))
        except Exception:  # noqa: BLE001
            pass

    def _build_playlist_menu(self, playlist: dict[str, Any]) -> tk.Menu:
        app = self.app
        pid = str(playlist.get("id") or "")
        menu = self._new_menu()
        menu.add_command(label="Открыть плейлист", command=lambda: app.switch_view(f"playlist:{pid}"))
        menu.add_command(label="Переименовать…", command=lambda: app.prompt_rename_playlist(pid))
        menu.add_separator()
        menu.add_command(label="Удалить плейлист…", command=lambda: app.prompt_delete_playlist(pid))
        return menu

    def open_playlist_menu(self, playlist: dict[str, Any], x_root: int, y_root: int) -> None:
        try:
            menu = self._build_playlist_menu(playlist)
            menu.tk_popup(int(x_root), int(y_root))
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ события
    def on_search_updated(self) -> None:
        q = str(self.app.search_state.get("query") or "")
        try:
            if self.query_var.get() != q:
                self.query_var.set(q)
        except Exception:  # noqa: BLE001
            pass
        self._sync_clear_btn()
        self._hide_dropdown()
        if not getattr(self, "_active", True):
            self._dirty = True
            return
        self._render_body(reset_scroll=True)

    def on_search_thumb(self, track_id: str) -> None:
        row = self.rows.get(track_id)
        if row is not None:
            try:
                row.update_thumb()
            except Exception:  # noqa: BLE001
                pass

    def on_library_changed(self, action: str, track_id: str) -> None:
        if self._is_searching():
            row = self.rows.get(str(track_id))
            if row is not None:
                try:
                    row.set_added(self.app.is_in_library(track_id))
                except Exception:  # noqa: BLE001
                    pass
            return
        self._schedule_feed_refresh()

    def on_favorite_changed(self, track_id: str) -> None:
        if not self._is_searching():
            self._schedule_feed_refresh()

    def on_history_changed(self) -> None:
        if not self._is_searching():
            self._schedule_feed_refresh()

    def on_playlist_changed(self) -> None:
        if not self._is_searching():
            self._schedule_feed_refresh()

    def on_profile_changed(self) -> None:
        self._refresh_avatar()
        if not self._is_searching():
            self._schedule_feed_refresh()

    def on_cover_ready(self, track_id: str) -> None:
        for card in self.cards.get(str(track_id), []):
            try:
                card.update_cover()
            except Exception:  # noqa: BLE001
                pass

    def on_playback_changed(self) -> None:
        for tid, cards in self.cards.items():
            state = self.app.row_state(tid)
            for card in cards:
                try:
                    card.set_play_state(state)
                except Exception:  # noqa: BLE001
                    pass
        for tid, row in self.rows.items():
            try:
                row.set_preview_state(self.app.preview_state_for(tid))
            except Exception:  # noqa: BLE001
                pass

    def _schedule_feed_refresh(self) -> None:
        if not getattr(self, "_active", True):
            # главная спрятана — просто запомним, что при возврате её нужно обновить
            self._dirty = True
            return
        if self._feed_refresh_job is not None:
            try:
                self.after_cancel(self._feed_refresh_job)
            except Exception:  # noqa: BLE001
                pass
            self._feed_refresh_job = None

        def run():
            self._feed_refresh_job = None
            if not getattr(self, "_active", True):
                self._dirty = True
                return
            try:
                if self.winfo_exists() and not self._is_searching():
                    self._render_body(preserve_scroll=True)
            except Exception:  # noqa: BLE001
                pass

        try:
            self._feed_refresh_job = self.after(220, run)
        except Exception:  # noqa: BLE001
            self._feed_refresh_job = None

    def on_resize(self, width: int) -> None:
        width = max(420, int(width))
        if abs(width - self._width) < 4:
            if self._dropdown_visible:
                self._position_dropdown()
            return
        self._width = width
        for row in self.rows.values():
            try:
                row.set_width(self._width)
            except Exception:  # noqa: BLE001
                pass
        if self._dropdown_visible:
            self._position_dropdown()

    def destroy(self) -> None:
        self._active = False
        for job_attr in ("_feed_refresh_job", "_focus_out_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:  # noqa: BLE001
                    pass
                setattr(self, job_attr, None)
        if self._click_bind is not None:
            try:
                self.winfo_toplevel().unbind("<Button-1>", self._click_bind)
            except Exception:  # noqa: BLE001
                pass
            self._click_bind = None
        menu = getattr(self, "_menu", None)
        if menu is not None:
            try:
                menu.destroy()
            except Exception:  # noqa: BLE001
                pass
            self._menu = None
        try:
            self.dropdown.destroy()
        except Exception:  # noqa: BLE001
            pass
        super().destroy()
