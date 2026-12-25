"""Основные страницы: библиотека и поиск YouTube."""
from __future__ import annotations

import tkinter as tk
from typing import Any, Callable

import customtkinter as ctk

from . import art
from .config import cache_size_bytes, format_bytes, format_duration, is_cached, plural_ru
from .theme import Palette, mix, resolve_asset
from .widgets import attach_tooltip, make_button, make_chip, make_entry, make_icon_button


# --------------------------------------------------------------------------- #
#  Базовая страница с hero-баннером и прокручиваемым содержимым
# --------------------------------------------------------------------------- #
class BasePage(ctk.CTkFrame):
    def __init__(self, app, master, *, eyebrow: str, title: str, subtitle: str, height: int = 210,
                 right_reserved: int = 0, width: int = 900, buttons: list[dict[str, Any]] | None = None):
        p: Palette = app.palette
        self.app = app
        self.p = p
        super().__init__(master, fg_color=p.page_bg, corner_radius=0)
        self.banner_height = int(height)
        self._width = max(420, int(width))
        self._banner_text = (eyebrow, title, subtitle)
        self._right_reserved = int(right_reserved)
        self._button_specs: list[dict[str, Any]] = []
        self._action_buttons: dict[str, ctk.CTkButton] = {}
        self._banner_pil = None
        self._banner_img = None
        self._resize_job = None

        self.grid(row=0, column=0, sticky="nsew")
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.banner = ctk.CTkLabel(self, text="", fg_color=p.page_bg, corner_radius=0, height=self.banner_height)
        self.banner.grid(row=0, column=0, sticky="ew")
        self.body = ctk.CTkScrollableFrame(
            self, fg_color=p.page_bg, corner_radius=0,
            scrollbar_button_color=p.scrollbar, scrollbar_button_hover_color=p.border_strong,
            scrollbar_fg_color=p.page_bg,
        )
        self.body.grid(row=1, column=0, sticky="nsew")
        self._set_buttons(buttons or [], right_reserved)
        self.reload_banner()

    # ------------------------------------------------------------------ баннер
    def reload_banner(self) -> None:
        eyebrow, title, subtitle = self._banner_text
        cfg = self.app.cfg.snapshot()
        bg_cfg = cfg.get("background", {})
        bg_abs = resolve_asset(str(bg_cfg.get("path", "")))
        dim = float(bg_cfg.get("dim", 55)) / 100.0
        transp = float(bg_cfg.get("card_transparency", 0)) / 100.0
        img = art.make_banner_with_dim(
            self.p, bg_abs, self._width, self.banner_height, eyebrow, title, subtitle,
            dim, transp, right_reserved=self._right_reserved,
        )
        self._banner_pil = img
        self._banner_img = ctk.CTkImage(light_image=img, dark_image=img, size=(self._width, self.banner_height))
        self.banner.configure(image=self._banner_img, text="")

    def set_banner(self, eyebrow: str | None = None, title: str | None = None, subtitle: str | None = None,
                   right_reserved: int | None = None) -> None:
        e, t, s = self._banner_text
        if right_reserved is not None:
            self._right_reserved = int(right_reserved)
        self._banner_text = (eyebrow if eyebrow is not None else e, title if title is not None else t,
                             subtitle if subtitle is not None else s)
        self.reload_banner()

    def _set_buttons(self, specs: list[dict[str, Any]], right_reserved: int) -> None:
        for btn in self._action_buttons.values():
            try:
                btn.place_forget()
                btn.destroy()
            except Exception:  # noqa: BLE001
                pass
        self._action_buttons = {}
        self._button_specs = list(specs)
        self._right_reserved = int(right_reserved)
        offset = 0
        for spec in reversed(self._button_specs):
            width = int(spec.get("width", 150))
            btn = make_button(
                self.app, self, spec.get("text", ""), spec.get("command"), style=spec.get("style", "primary"),
                icon=spec.get("icon"), width=width, height=40, font_size=13, corner_radius=12,
                tooltip=spec.get("tooltip"),
            )
            btn.place(relx=1.0, rely=0.0, x=-32 - offset, y=self.banner_height - 22, anchor="se")
            btn.lift()
            self._action_buttons[spec.get("key", spec.get("text", ""))] = btn
            offset += width + 10
        if hasattr(self, "body"):
            self.reload_banner()

    def set_buttons(self, specs: list[dict[str, Any]], right_reserved: int) -> None:
        self._set_buttons(specs, right_reserved)

    # ------------------------------------------------------------------ размеры
    def on_resize(self, width: int) -> None:
        width = max(420, int(width))
        if abs(width - self._width) < 4:
            return
        self._width = width
        self.reload_banner()

    def _restore_scroll(self, top: float) -> None:
        def apply():
            try:
                self.body._parent_canvas.yview_moveto(max(0.0, min(1.0, top)))
            except Exception:  # noqa: BLE001
                pass
        self.after_idle(apply)

    def _clear_body(self) -> None:
        for child in self.body.winfo_children():
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass

    def destroy(self) -> None:
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<KeyPress-Shift_L>", "<KeyPress-Shift_R>",
                    "<KeyRelease-Shift_L>", "<KeyRelease-Shift_R>"):
            try:
                self.unbind_all(seq)
            except Exception:  # noqa: BLE001
                pass
        super().destroy()


def build_empty_state(app, parent, kind: str, title: str, text: str, *,
                      button_text: str | None = None, command: Callable | None = None,
                      button_icon: str = "search",
                      chips: list[tuple[str, Callable]] | None = None) -> ctk.CTkFrame:
    p: Palette = app.palette
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    art_label = ctk.CTkLabel(
        frame, text="", image=ctk.CTkImage(light_image=art.make_empty_art(kind, p, 164), dark_image=art.make_empty_art(kind, p, 164), size=(164, 164)),
        fg_color="transparent",
    )
    art_label.pack(pady=(8, 4))
    ctk.CTkLabel(frame, text=title, font=app.font(22, "bold"), text_color=p.text, fg_color="transparent").pack(pady=(2, 6))
    ctk.CTkLabel(frame, text=text, font=app.font(13), text_color=p.text_muted, fg_color="transparent",
                 wraplength=460, justify="center").pack()
    if button_text and command:
        make_button(app, frame, button_text, command, style="primary", icon=button_icon, height=42, width=174).pack(pady=(20, 6))
    if chips:
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(pady=(18, 6))
        ctk.CTkLabel(row, text="Попробуйте:", font=app.font(12), text_color=p.text_faint, fg_color="transparent").pack(side="left", padx=(0, 10))
        for label, cmd in chips:
            make_button(app, row, label, cmd, style="outline", height=32, width=0, font_size=12, corner_radius=16, bold=False).pack(side="left", padx=4)
    return frame


# --------------------------------------------------------------------------- #
#  Библиотека
# --------------------------------------------------------------------------- #
class TrackRow(ctk.CTkFrame):
    def __init__(self, app, master, track: dict[str, Any], index: int, page_width: int, *,
                 mode: str = "library", playlist_id: str | None = None, view=None):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self.track = track
        self.track_id = str(track["id"])
        self.mode = mode
        self.playlist_id = playlist_id
        self.view = view
        self._page_width = page_width
        self._press_origin: tuple[int, int] | None = None
        self._dragging = False
        self._order_hover: str | None = None
        super().__init__(master, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border, height=78)
        self.grid_propagate(False)
        self.pack_propagate(False)
        self.grid_columnconfigure(2, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.left_controls = ctk.CTkFrame(self, fg_color="transparent")
        self.left_controls.grid(row=0, column=0, padx=(12, 4))
        self.play_btn = make_icon_button(
            app, self.left_controls, "play", self._on_play, size=36, icon_size=17, color=p.text_muted,
            hover_color=p.card_hover, fg_color="transparent",
        )
        self.play_btn.pack(side="left")
        attach_tooltip(self.play_btn, app, "Воспроизвести")
        self.preview_btn = make_icon_button(
            app, self.left_controls, "headphones", self._on_preview, size=36, icon_size=17,
            color=p.text_muted, hover_color=p.card_hover, fg_color="transparent",
            tooltip="Предпрослушать 30 сек",
        )
        self._preview_visible = False

        cover_pil = art.make_cover(track, 52)
        self.cover_img = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(52, 52))
        self.cover = ctk.CTkLabel(self, text="", image=self.cover_img, fg_color="transparent", cursor="hand2")
        self.cover.grid(row=0, column=1, padx=(4, 14))

        self.title_label = ctk.CTkLabel(self, text="", font=app.font(15, "bold"), text_color=p.text,
                                        fg_color="transparent", anchor="w", justify="left")
        self.title_label.grid(row=0, column=2, sticky="sw", pady=(0, 37))
        self.author_label = ctk.CTkLabel(self, text="", font=app.font(12), text_color=p.text_muted,
                                         fg_color="transparent", anchor="w", justify="left")
        self.author_label.grid(row=0, column=2, sticky="sw", pady=(0, 17))

        self.chip = ctk.CTkLabel(self, text="", fg_color="transparent", text_color=p.text_muted,
                                 corner_radius=11, height=24, font=app.font(11, "bold"), padx=0)
        self.chip.grid(row=0, column=3, padx=(8, 4), sticky="e")

        self.fav_btn = make_icon_button(
            app, self, "heart_outline", self._on_favorite, size=34, icon_size=17, color=p.text_faint,
            hover_color=p.card_hover, fg_color="transparent", tooltip="Мне нравится",
        )
        self.fav_btn.grid(row=0, column=4, padx=(2, 0))

        self.duration_label = ctk.CTkLabel(self, text=format_duration(track.get("duration")), font=app.font(12),
                                           text_color=p.text_muted, fg_color="transparent", width=44)
        self.duration_label.grid(row=0, column=5, padx=(4, 4))

        self.playlist_btn = make_icon_button(
            app, self, "playlist", self._on_add_to_playlist, size=34, icon_size=17, color=p.text_faint,
            hover_color=p.card_hover, fg_color="transparent", tooltip="Добавить в плейлист",
        )
        self.playlist_btn.grid(row=0, column=6, padx=(2, 0))

        self.tail_btn: ctk.CTkButton | None = None
        if mode == "library":
            self.tail_btn = make_icon_button(
                app, self, "trash", self._on_delete, size=34, icon_size=17, color=p.text_faint,
                hover_color=p.danger_soft, fg_color="transparent", tooltip="Удалить трек и файл из кэша",
            )
        elif mode == "playlist":
            self.tail_btn = make_icon_button(
                app, self, "minus", self._on_remove_from_playlist, size=34, icon_size=17, color=p.text_faint,
                hover_color=p.danger_soft, fg_color="transparent", tooltip="Убрать из плейлиста",
            )
        if self.tail_btn is not None:
            self.tail_btn.grid(row=0, column=7, padx=(2, 10))
        self.delete_btn = self.tail_btn

        # тонкая линия-подсказка, куда встанет трек при перетаскивании
        self.drop_line = ctk.CTkFrame(self, height=3, fg_color=p.accent, corner_radius=2)

        for w in (self.cover, self.title_label, self.author_label):
            w.bind("<ButtonPress-1>", self._on_press, add="+")
            w.bind("<B1-Motion>", self._on_drag_motion, add="+")
            w.bind("<ButtonRelease-1>", self._on_release, add="+")
        self.bind("<ButtonPress-1>", self._on_press, add="+")
        self.bind("<B1-Motion>", self._on_drag_motion, add="+")
        self.bind("<ButtonRelease-1>", self._on_release, add="+")

        self._sync_preview_button()
        self.set_width(page_width)
        self.update_status(app.downloads.status(self.track_id))
        self.set_play_state(app.row_state(self.track_id))
        self.set_preview_state(app.preview_state_for(self.track_id))
        self.set_favorite(app.is_favorite(self.track_id))

    # ------------------------------------------------------ клик и перетаскивание
    def _on_press(self, event):
        self._press_origin = (int(event.x_root), int(event.y_root))
        self._dragging = False

    def _on_drag_motion(self, event):
        if self._press_origin is None:
            return
        dx = int(event.x_root) - self._press_origin[0]
        dy = int(event.y_root) - self._press_origin[1]
        if not self._dragging and (dx * dx + dy * dy) >= 144:
            self._dragging = True
            self.app.begin_track_drag(self.track_id, self.view)
        if self._dragging:
            self.app.update_track_drag(int(event.x_root), int(event.y_root))

    def _on_release(self, event):
        if self._press_origin is None:
            return
        dragging = self._dragging
        self._press_origin = None
        self._dragging = False
        if dragging:
            self.app.finish_track_drag(int(event.x_root), int(event.y_root), self.track_id)
        else:
            self._on_play()

    def update_cover(self) -> None:
        """Перерисовать обложку (например, когда превью с YouTube докачалось в кэш)."""
        cover_pil = art.make_cover(self.track, 52)
        self.cover_img = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(52, 52))
        self.cover.configure(image=self.cover_img)

    def set_order_hover(self, pos: str | None) -> None:
        """Подсветить строку как место вставки при перетаскивании (before/after/None)."""
        if pos not in ("before", "after"):
            pos = None
        if self._order_hover == pos:
            return
        self._order_hover = pos
        try:
            if pos is None:
                self.drop_line.place_forget()
                self.configure(border_color=self.p.border)
            else:
                if pos == "before":
                    self.drop_line.place(relx=0.02, rely=0.0, relwidth=0.96, height=3, anchor="nw")
                else:
                    self.drop_line.place(relx=0.02, rely=1.0, relwidth=0.96, height=3, anchor="sw")
                self.drop_line.lift()
                self.configure(border_color=self.p.accent)
        except Exception:  # noqa: BLE001
            pass

    def _on_play(self):
        self.app.track_row_clicked(self.track_id)

    def _on_preview(self):
        self.app.toggle_preview(self.track)

    def _sync_preview_button(self) -> None:
        """Кнопка предпросмотра нужна только для ещё не скачанных треков."""
        want = not is_cached(self.track_id)
        if want == self._preview_visible:
            return
        self._preview_visible = want
        try:
            if want:
                self.preview_btn.pack(side="left", padx=(2, 0))
            else:
                self.preview_btn.pack_forget()
        except Exception:  # noqa: BLE001
            pass
        self.set_width(self._page_width)

    def set_preview_state(self, state: str | None) -> None:
        if not hasattr(self, "preview_btn"):
            return
        p = self.p
        if state == "loading":
            icon, color, tip, fg = "dots", p.accent_text, "Загрузка фрагмента…", p.accent_soft
        elif state == "playing":
            icon, color, tip, fg = "pause", p.accent_text, "Пауза (предпросмотр)", p.accent_soft
        elif state == "paused":
            icon, color, tip, fg = "play", p.accent_text, "Продолжить предпросмотр", p.accent_soft
        else:
            icon, color, tip, fg = "headphones", p.text_muted, "Предпрослушать 30 сек", "transparent"
        try:
            self.preview_btn.configure(
                image=self.app.icon(icon, 17, color),
                fg_color=fg,
                hover_color=p.accent_soft_hover if state else p.card_hover,
            )
        except Exception:  # noqa: BLE001
            return
        tip_obj = getattr(self.preview_btn, "_sonora_tooltip", None)
        if tip_obj:
            tip_obj.text = tip

    def _on_delete(self):
        self.app.remove_track(self.track_id)

    def _on_remove_from_playlist(self):
        if self.playlist_id:
            self.app.remove_from_playlist(self.playlist_id, self.track_id)

    def _on_favorite(self):
        self.app.toggle_favorite(self.track_id)

    def _on_add_to_playlist(self):
        self.app.open_playlist_picker(self.track_id)

    def set_favorite(self, favorite: bool) -> None:
        p = self.p
        self.fav_btn.configure(
            image=self.app.icon("heart" if favorite else "heart_outline", 17, p.danger if favorite else p.text_faint),
            hover_color=p.danger_soft if favorite else p.card_hover,
        )
        tip_obj = getattr(self.fav_btn, "_sonora_tooltip", None)
        if tip_obj:
            tip_obj.text = "Убрать из «Мне нравится»" if favorite else "Мне нравится"

    def set_width(self, page_width: int) -> None:
        self._page_width = page_width
        extra = 38 if getattr(self, "_preview_visible", False) else 0
        max_px = max(150, page_width - 64 - 444 - extra)
        self.title_label.configure(text=self.app.elide(str(self.track.get("title", "")), max_px, 15, "bold"))
        self.author_label.configure(text=self.app.elide(str(self.track.get("uploader", "")), max(110, max_px - 60), 12))

    def set_play_state(self, state: str | None) -> None:
        p = self.p
        is_current = state is not None
        if state == "playing":
            icon, color, tip = "pause", p.accent_text, "Пауза"
        elif state == "loading":
            icon, color, tip = "dots", p.accent_text, "Трек загружается…"
        else:
            icon, color, tip = "play", p.accent_text if is_current else p.text_muted, "Воспроизвести"
        self.play_btn.configure(
            image=self.app.icon(icon, 17, color),
            fg_color=p.accent_soft if is_current else "transparent",
            hover_color=p.accent_soft_hover if is_current else p.card_hover,
        )
        tip_obj = getattr(self.play_btn, "_sonora_tooltip", None)
        if tip_obj:
            tip_obj.text = tip
        try:
            self.title_label.configure(text_color=p.accent_text if is_current else p.text)
        except Exception:  # noqa: BLE001
            pass

    def update_status(self, status: dict[str, Any] | None) -> None:
        p = self.p
        state = (status or {}).get("state")
        text, fg, color = "", "transparent", p.text_muted
        if state == "queued":
            text, fg, color = "В очереди", p.chip_bg, p.chip_text
        elif state == "downloading":
            pct = int(float((status or {}).get("progress", 0)))
            text, fg, color = f"Загрузка {pct}%", p.accent_soft, p.accent_text
        elif state == "processing":
            text, fg, color = "Конвертация…", p.accent_soft, p.accent_text
        elif state == "error":
            text, fg, color = "Ошибка загрузки", p.danger_soft, p.danger
        elif is_cached(self.track_id):
            text, fg, color = "В кэше", p.success_soft, p.success
        if text:
            self.chip.configure(text=text, fg_color=fg, text_color=color)
            self.chip.grid()
        else:
            self.chip.grid_remove()
        self._sync_preview_button()


class ReorderRowsMixin:
    """Показ «живого» места вставки при перетаскивании строк списка."""

    def _order_base_ids(self) -> list[str]:
        return [str(k) for k in getattr(self, "rows", {}).keys()]

    def _order_parent(self):
        rows = getattr(self, "rows", {}) or {}
        for row in rows.values():
            try:
                return row.master
            except Exception:  # noqa: BLE001
                continue
        return None

    def _ensure_order_placeholder(self):
        ph = getattr(self, "_order_placeholder", None)
        if ph is not None:
            try:
                if ph.winfo_exists():
                    return ph
            except Exception:  # noqa: BLE001
                pass
        parent = self._order_parent()
        if parent is None:
            return None
        p = self.p
        ph = ctk.CTkFrame(
            parent, fg_color=p.accent_soft, border_width=2, border_color=p.accent,
            corner_radius=14, height=78,
        )
        try:
            ph.pack_propagate(False)
            ctk.CTkLabel(
                ph, text="Трек встанет сюда", font=self.app.font(13, "bold"),
                text_color=p.accent_text, fg_color="transparent",
            ).pack(expand=True)
        except Exception:  # noqa: BLE001
            pass
        self._order_placeholder = ph
        return ph

    def begin_order_preview(self, track_id: str) -> None:
        self._order_base_order = self._order_base_ids()
        self._order_dragged = str(track_id)
        self._order_preview_index = None
        self._order_preview_active = False

    def _pack_rows_plain(self, order: list[str]) -> None:
        rows = getattr(self, "rows", {}) or {}
        ph = getattr(self, "_order_placeholder", None)
        if ph is not None:
            try:
                ph.pack_forget()
            except Exception:  # noqa: BLE001
                pass
        for tid in order:
            row = rows.get(tid)
            if row is not None:
                try:
                    row.pack_forget()
                except Exception:  # noqa: BLE001
                    pass
        for tid in order:
            row = rows.get(tid)
            if row is not None:
                try:
                    row.pack(fill="x", pady=(0, 8))
                except Exception:  # noqa: BLE001
                    pass

    def update_order_preview(self, track_id: str, new_index: int | None) -> None:
        rows = getattr(self, "rows", {}) or {}
        dragged = str(track_id)
        base = list(getattr(self, "_order_base_order", None) or self._order_base_ids())
        if dragged not in base or dragged not in rows:
            self.end_order_preview()
            return
        if new_index is None:
            self.end_order_preview()
            return
        remaining = [tid for tid in base if tid != dragged]
        idx = max(0, min(len(remaining), int(new_index)))
        if getattr(self, "_order_preview_active", False) and self._order_preview_index == idx:
            return
        ph = self._ensure_order_placeholder()
        if ph is None:
            return
        for tid in base:
            row = rows.get(tid)
            if row is not None:
                try:
                    row.pack_forget()
                except Exception:  # noqa: BLE001
                    pass
        try:
            ph.pack_forget()
        except Exception:  # noqa: BLE001
            pass
        for i, tid in enumerate(remaining):
            if i == idx:
                try:
                    ph.pack(fill="x", pady=(0, 8))
                except Exception:  # noqa: BLE001
                    pass
            row = rows.get(tid)
            if row is not None:
                try:
                    row.pack(fill="x", pady=(0, 8))
                except Exception:  # noqa: BLE001
                    pass
        if idx >= len(remaining):
            try:
                ph.pack(fill="x", pady=(0, 8))
            except Exception:  # noqa: BLE001
                pass
        self._order_dragged = dragged
        self._order_preview_index = idx
        self._order_preview_active = True

    def end_order_preview(self) -> None:
        base = list(getattr(self, "_order_base_order", None) or self._order_base_ids())
        had_preview = bool(getattr(self, "_order_preview_active", False))
        ph = getattr(self, "_order_placeholder", None)
        if ph is not None:
            try:
                ph.pack_forget()
            except Exception:  # noqa: BLE001
                pass
        if had_preview and base:
            self._pack_rows_plain(base)
        self._order_preview_active = False
        self._order_preview_index = None
        self._order_dragged = None
        self._order_base_order = None


class LibraryView(ReorderRowsMixin, BasePage):
    def __init__(self, app, master, width: int = 900):
        self.app = app
        self.p = app.palette
        self.rows: dict[str, TrackRow] = {}
        tracks = app.library.all()
        self._has_tracks = bool(tracks)
        specs = self._action_specs() if tracks else []
        right = sum(int(s["width"]) for s in specs) + max(0, len(specs) - 1) * 10 + 58 if specs else 0
        super().__init__(
            app, master, eyebrow="БИБЛИОТЕКА", title="Моя библиотека", subtitle=self._subtitle(),
            height=238, right_reserved=right, width=width, buttons=specs,
        )
        self._build_body(reset_scroll=False)
        self._active = True
        self._dirty = False
        self._state_sig_cache = self._state_sig()

    def _action_specs(self) -> list[dict[str, Any]]:
        return [
            {"key": "play_all", "text": "Слушать всё", "icon": "play", "style": "primary",
             "command": self.app.play_all, "width": 154, "tooltip": "Воспроизвести библиотеку"},
            {"key": "shuffle_all", "text": "Перемешать", "icon": "shuffle", "style": "secondary",
             "command": self.app.shuffle_play_all, "width": 160, "tooltip": "Перемешать все треки"},
        ]

    def _subtitle(self) -> str:
        tracks = self.app.library.all()
        n = len(tracks)
        if not n:
            return "Здесь появится музыка, которую вы добавите из поиска"
        cached = sum(1 for t in tracks if is_cached(str(t["id"])))
        return f"{n} {plural_ru(n, 'трек', 'трека', 'треков')} · {cached} в кэше · {format_bytes(cache_size_bytes())}"

    def _build_body(self, reset_scroll: bool = False) -> None:
        top = 0.0
        try:
            top = self.body._parent_canvas.yview()[0]
        except Exception:  # noqa: BLE001
            pass
        self._clear_body()
        self.rows = {}
        tracks = self.app.library.all()
        self._has_tracks = bool(tracks)
        if not tracks:
            empty = build_empty_state(
                self.app, self.body, "library", "Библиотека пока пуста",
                "Найдите треки в YouTube и добавьте их сюда. Они сохранятся в library.json, "
                "а аудио — в кэше, чтобы запускаться с диска мгновенно.",
                button_text="Найти музыку", command=lambda: self.app.go_home(focus_search=True),
            )
            empty.pack(anchor="center", pady=(26, 20))
            self._restore_scroll(0.0)
            return
        header = ctk.CTkFrame(self.body, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(18, 12))
        ctk.CTkLabel(header, text="Треки", font=self.app.font(19, "bold"), text_color=self.p.text,
                     fg_color="transparent").pack(side="left")
        make_chip(self.app, header, str(len(tracks)), fg=self.p.accent_soft, color=self.p.accent_text,
                  font_size=11, height=24).pack(side="left", padx=(10, 0))
        ctk.CTkLabel(header, text="Клик — играть · тяните строку, чтобы изменить порядок или добавить в плейлист",
                     font=self.app.font(12), text_color=self.p.text_faint, fg_color="transparent").pack(side="right")
        container = ctk.CTkFrame(self.body, fg_color="transparent")
        container.pack(fill="x", padx=28, pady=(0, 26))
        for i, track in enumerate(tracks):
            row = TrackRow(self.app, container, track, i, self._width, view=self)
            row.pack(fill="x", pady=(0, 8))
            self.rows[str(track["id"])] = row
        self._restore_scroll(top if not reset_scroll else 0.0)

    def can_reorder(self) -> bool:
        return True

    def reorder_track(self, track_id: str, new_index: int) -> bool:
        if not self.app.move_library_track(str(track_id), int(new_index)):
            return False
        self._sync_row_order()
        return True

    def _sync_row_order(self) -> None:
        order = [str(t["id"]) for t in self.app.library.all()]
        ordered = [(tid, self.rows[tid]) for tid in order if tid in self.rows]
        for _tid, row in ordered:
            try:
                row.pack_forget()
            except Exception:  # noqa: BLE001
                pass
        for _tid, row in ordered:
            try:
                row.pack(fill="x", pady=(0, 8))
            except Exception:  # noqa: BLE001
                pass
        self.rows = {tid: row for tid, row in ordered}

    def refresh(self, preserve_scroll: bool = True) -> None:
        top = 0.0
        if preserve_scroll:
            try:
                top = self.body._parent_canvas.yview()[0]
            except Exception:  # noqa: BLE001
                pass
        tracks = self.app.library.all()
        specs = self._action_specs() if tracks else []
        right = sum(int(s["width"]) for s in specs) + max(0, len(specs) - 1) * 10 + 58 if specs else 0
        self.set_buttons(specs, right)
        self.set_banner(eyebrow="БИБЛИОТЕКА", title="Моя библиотека", subtitle=self._subtitle(), right_reserved=right)
        self._build_body()
        self._restore_scroll(top)
        self._state_sig_cache = self._state_sig()

    def _state_sig(self) -> tuple[Any, ...]:
        app = self.app
        tracks = app.library.all()
        try:
            favs = tuple(str(i) for i in app.playlists.favorites())
        except Exception:  # noqa: BLE001
            favs = ()
        return (
            tuple(
                (str(t.get("id") or ""), str(t.get("title") or ""), str(t.get("uploader") or ""),
                 str(t.get("duration") or 0), str(t.get("thumbnail") or ""), str(t.get("added_at") or 0))
                for t in tracks
            ),
            tuple(bool(is_cached(str(t.get("id") or ""))) for t in tracks),
            favs,
        )

    def on_deactivate(self) -> None:
        self._active = False

    def on_activate(self, width: int | None = None) -> None:
        self._active = True
        if width is not None:
            self.on_resize(width)
        if self._dirty or self._state_sig_cache != self._state_sig():
            self._dirty = False
            self.refresh(preserve_scroll=True)
        else:
            self.on_playback_changed()

    # ------------------------------------------------------------- события
    def on_library_changed(self, action: str, track_id: str) -> None:
        if not getattr(self, "_active", True):
            self._dirty = True
            return
        self.refresh(preserve_scroll=(action != "added"))

    def on_playback_changed(self) -> None:
        for tid, row in self.rows.items():
            row.set_play_state(self.app.row_state(tid))
            row.set_preview_state(self.app.preview_state_for(tid))

    def on_cover_ready(self, track_id: str) -> None:
        row = self.rows.get(track_id)
        if row is not None:
            try:
                row.update_cover()
            except Exception:  # noqa: BLE001
                pass

    def on_favorite_changed(self, track_id: str) -> None:
        row = self.rows.get(str(track_id))
        if row is not None:
            row.set_favorite(self.app.is_favorite(track_id))

    def on_download_event(self, track_id: str, status: dict[str, Any]) -> None:
        row = self.rows.get(track_id)
        if row:
            row.update_status(status)
        if status.get("state") in ("done", "error", "cancelled"):
            if status.get("state") == "done" and row:
                row.update_cover()
            self.set_banner(subtitle=self._subtitle())
            if row:
                row.set_play_state(self.app.row_state(track_id))

    def on_resize(self, width: int) -> None:
        super().on_resize(width)
        for row in self.rows.values():
            row.set_width(self._width)


# --------------------------------------------------------------------------- #
#  Поиск в YouTube
# --------------------------------------------------------------------------- #
class SearchRow(ctk.CTkFrame):
    def __init__(self, app, master, result: dict[str, Any], page_width: int):
        p: Palette = app.palette
        self.app = app
        self.p = p
        self.result = result
        self.result_id = str(result["id"])
        self._page_width = page_width
        super().__init__(master, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border, height=94)
        self.grid_propagate(False)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self._thumb_size = (120, 68)
        self.thumb_img = None
        self.thumb_label = ctk.CTkLabel(self, text="", fg_color="transparent")
        self.thumb_label.grid(row=0, column=0, padx=(12, 16))
        self.update_thumb()

        text_wrap = ctk.CTkFrame(self, fg_color="transparent")
        text_wrap.grid(row=0, column=1, sticky="w")
        self.title_label = ctk.CTkLabel(text_wrap, text="", font=app.font(14, "bold"), text_color=p.text,
                                        fg_color="transparent", anchor="w")
        self.title_label.pack(anchor="w")
        self.author_label = ctk.CTkLabel(text_wrap, text="", font=app.font(12), text_color=p.text_muted,
                                         fg_color="transparent", anchor="w")
        self.author_label.pack(anchor="w", pady=(3, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=0, column=2, padx=(12, 14))
        self.preview_btn = make_icon_button(
            app, actions, "headphones", self._preview, size=38, icon_size=18,
            color=p.text_muted, hover_color=p.card_hover, fg_color=p.card,
            tooltip="Предпрослушать 30 сек",
        )
        self.preview_btn.pack(side="left", padx=(0, 8))
        self.add_btn = make_button(app, actions, "Добавить", self._add, style="soft", icon="plus",
                                   width=150, height=38, font_size=12, corner_radius=11)
        self.add_btn.pack(side="left")
        self.set_width(page_width)
        self.set_added(app.is_in_library(self.result_id))
        self.set_preview_state(app.preview_state_for(self.result_id))

    def update_thumb(self) -> None:
        w, h = self._thumb_size
        item_for_art = dict(self.result, duration_text=format_duration(self.result.get("duration")))
        thumb_pil = art.make_video_thumb(item_for_art, w, h, palette=self.p)
        self.thumb_img = ctk.CTkImage(light_image=thumb_pil, dark_image=thumb_pil, size=(w, h))
        self.thumb_label.configure(image=self.thumb_img)

    def _add(self):
        if self.app.is_in_library(self.result_id):
            self.app.switch_view("library")
        else:
            self.app.add_from_search(self.result)

    def _preview(self):
        self.app.toggle_preview(self.result)

    def set_preview_state(self, state: str | None) -> None:
        p = self.p
        if state == "loading":
            icon, color, tip, fg = "dots", p.accent_text, "Загрузка фрагмента…", p.accent_soft
        elif state == "playing":
            icon, color, tip, fg = "pause", p.accent_text, "Пауза (предпросмотр)", p.accent_soft
        elif state == "paused":
            icon, color, tip, fg = "play", p.accent_text, "Продолжить предпросмотр", p.accent_soft
        else:
            icon, color, tip, fg = "headphones", p.text_muted, "Предпрослушать 30 сек", p.card
        try:
            self.preview_btn.configure(
                image=self.app.icon(icon, 18, color),
                fg_color=fg,
                hover_color=p.accent_soft_hover if state else p.card_hover,
            )
        except Exception:  # noqa: BLE001
            return
        tip_obj = getattr(self.preview_btn, "_sonora_tooltip", None)
        if tip_obj:
            tip_obj.text = tip

    def set_width(self, page_width: int) -> None:
        self._page_width = page_width
        max_px = max(150, page_width - 64 - 120 - 16 - 150 - 8 - 38 - 14 - 44)
        self.title_label.configure(text=self.app.elide(str(self.result.get("title", "")), max_px, 14, "bold"))
        self.author_label.configure(text=self.app.elide(str(self.result.get("uploader", "")), max_px, 12))

    def set_added(self, added: bool) -> None:
        p = self.p
        if added:
            self.add_btn.configure(
                text="В библиотеке", image=self.app.icon("check", 16, p.success),
                fg_color=p.success_soft, hover_color=p.success_soft, text_color=p.success,
            )
            self.add_btn.configure(command=lambda: self.app.switch_view("library"))
        else:
            self.add_btn.configure(
                text="Добавить", image=self.app.icon("plus", 16, p.accent_text),
                fg_color=p.accent_soft, hover_color=p.accent_soft_hover, text_color=p.accent_text,
            )
            self.add_btn.configure(command=self._add)


class SearchView(BasePage):
    QUICK = ["Daft Punk — Instant Crush", "Кино — Группа крови", "lo-fi beats for coding"]

    def __init__(self, app, master, width: int = 900):
        self.rows: dict[str, SearchRow] = {}
        self._results_wrap = None
        super().__init__(
            app, master, eyebrow="YOUTUBE", title="Поиск в YouTube",
            subtitle="Топ-10 результатов · фоновое скачивание с защитой от просадки пинга",
            height=198, right_reserved=0, width=width, buttons=[],
        )
        self._build_search_bar()
        self._results_wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        self._results_wrap.pack(fill="both", expand=True)
        self._render_state()

    def _build_search_bar(self) -> None:
        p = self.p
        wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        wrap.pack(fill="x", padx=28, pady=(22, 8))
        self.query_var = tk.StringVar(value=str(self.app.search_state.get("query", "")))
        self.entry = make_entry(self.app, wrap, placeholder="Название трека, исполнитель или ссылка…", height=48,
                                font_size=14, textvariable=self.query_var)
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.entry.bind("<Return>", lambda _e: self._submit())
        self.search_btn = make_button(self.app, wrap, "Найти", self._submit, style="primary", icon="search",
                                      width=118, height=48, font_size=14, corner_radius=12)
        self.search_btn.pack(side="left")

    def _submit(self, query: str | None = None) -> None:
        q = (self.query_var.get() if query is None else query).strip()
        if not q:
            self.app.show_toast("Введите поисковый запрос", "error")
            return
        self.query_var.set(q)
        self.app.start_search(q)

    def on_search_updated(self) -> None:
        st = self.app.search_state
        try:
            if self.query_var.get() != st.get("query", ""):
                self.query_var.set(st.get("query", ""))
        except Exception:  # noqa: BLE001
            pass
        self._render_state()

    def _render_state(self) -> None:
        if self._results_wrap is None:
            return
        for child in self._results_wrap.winfo_children():
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.rows = {}
        st = self.app.search_state
        loading = bool(st.get("loading"))
        error = str(st.get("error") or "")
        results = list(st.get("results") or [])
        searched = bool(st.get("searched"))

        if loading:
            info = ctk.CTkFrame(self._results_wrap, fg_color="transparent")
            info.pack(fill="x", padx=28, pady=(14, 10))
            ctk.CTkLabel(info, text="Ищем на YouTube…", font=self.app.font(16, "bold"), text_color=self.p.accent_text,
                         fg_color="transparent").pack(side="left")
            ctk.CTkLabel(info, text="обычно это занимает 2–5 секунд", font=self.app.font(12), text_color=self.p.text_faint,
                         fg_color="transparent").pack(side="left", padx=(12, 0), pady=(3, 0))
            for _ in range(6):
                self._skeleton_row().pack(fill="x", padx=28, pady=(0, 8))
            return

        if error:
            frame = ctk.CTkFrame(self._results_wrap, fg_color="transparent")
            frame.pack(anchor="center", pady=(36, 24))
            img_pil = art.make_empty_art("search", self.p, 148)
            img = ctk.CTkImage(light_image=img_pil, dark_image=img_pil, size=(148, 148))
            ctk.CTkLabel(frame, text="", image=img, fg_color="transparent").pack()
            ctk.CTkLabel(frame, text="Не удалось выполнить поиск", font=self.app.font(21, "bold"),
                         text_color=self.p.text, fg_color="transparent").pack(pady=(6, 6))
            ctk.CTkLabel(frame, text=error[:300], font=self.app.font(13), text_color=self.p.text_muted,
                         fg_color="transparent", wraplength=500, justify="center").pack()
            make_button(self.app, frame, "Повторить", lambda: self._submit(st.get("query", "")), style="soft",
                        icon="reset", width=150, height=40).pack(pady=(18, 6))
            return

        if results:
            header = ctk.CTkFrame(self._results_wrap, fg_color="transparent")
            header.pack(fill="x", padx=28, pady=(14, 10))
            ctk.CTkLabel(header, text="Результаты поиска", font=self.app.font(18, "bold"), text_color=self.p.text,
                         fg_color="transparent").pack(side="left")
            make_chip(self.app, header, str(len(results)), fg=self.p.accent_soft, color=self.p.accent_text).pack(side="left", padx=(10, 0))
            ctk.CTkLabel(header, text="аудио скачается в фоне после добавления", font=self.app.font(12),
                         text_color=self.p.text_faint, fg_color="transparent").pack(side="right")
            container = ctk.CTkFrame(self._results_wrap, fg_color="transparent")
            container.pack(fill="x", padx=28, pady=(0, 26))
            for res in results[:10]:
                row = SearchRow(self.app, container, res, self._width)
                row.pack(fill="x", pady=(0, 8))
                self.rows[str(res["id"])] = row
            try:
                self.body._parent_canvas.yview_moveto(0.0)
            except Exception:  # noqa: BLE001
                pass
            return

        if searched:
            empty = build_empty_state(
                self.app, self._results_wrap, "search", "Ничего не найдено",
                "Попробуйте изменить запрос: добавьте имя исполнителя или уточните название трека.",
            )
            empty.pack(anchor="center", pady=(26, 20))
            return

        chips = [(q, (lambda query=q: self._submit(query))) for q in self.QUICK]
        empty = build_empty_state(
            self.app, self._results_wrap, "search", "Найдите что-нибудь для своей библиотеки",
            "Введите название трека или исполнителя. Мы покажем 10 лучших результатов YouTube "
            "с превью, автором и длительностью. Скачивание идёт только в фоне и не мешает игре.",
            chips=chips,
        )
        empty.pack(anchor="center", pady=(12, 20))

    def _skeleton_row(self) -> ctk.CTkFrame:
        p = self.p
        row = ctk.CTkFrame(self._results_wrap, fg_color=p.card, corner_radius=14, border_width=1, border_color=p.border, height=94)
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
        ctk.CTkFrame(bars, width=int(w * 0.55), height=9, corner_radius=4, fg_color=p.elevated).pack(anchor="w", pady=(10, 0))
        ctk.CTkFrame(row, width=118, height=36, corner_radius=10, fg_color=p.elevated).grid(row=0, column=2, padx=(12, 14))
        return row

    def on_resize(self, width: int) -> None:
        super().on_resize(width)
        for row in self.rows.values():
            row.set_width(self._width)

    def on_search_thumb(self, track_id: str) -> None:
        row = self.rows.get(track_id)
        if row is not None:
            try:
                row.update_thumb()
            except Exception:  # noqa: BLE001
                pass

    def on_library_changed(self, action: str, track_id: str) -> None:
        row = self.rows.get(track_id)
        if row:
            row.set_added(self.app.is_in_library(track_id))

    def on_playback_changed(self) -> None:
        for tid, row in self.rows.items():
            try:
                row.set_preview_state(self.app.preview_state_for(tid))
            except Exception:  # noqa: BLE001
                pass
