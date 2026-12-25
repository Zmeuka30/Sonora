"""Страницы «Мне нравится» и плейлистов, а также диалоги для работы с ними."""
from __future__ import annotations

from typing import Any, Callable

import customtkinter as ctk

from .config import cache_size_bytes, format_bytes, is_cached, plural_ru
from .playlists import MAX_NAME
from .theme import Palette
from .widgets import make_button, make_chip, make_entry, make_icon_button
from .views_core import BasePage, ReorderRowsMixin, TrackRow, build_empty_state


# --------------------------------------------------------------------------- #
#  Диалоги
# --------------------------------------------------------------------------- #
def _setup_modal(win: ctk.CTkToplevel, app, width: int, height: int) -> None:
    win.transient(app)
    win.resizable(False, False)
    try:
        win.update_idletasks()
        wx, wy = app.winfo_rootx(), app.winfo_rooty()
        ww, wh = app.winfo_width(), app.winfo_height()
        x = max(0, wx + (ww - width) // 2)
        y = max(0, wy + (wh - height) // 2)
        win.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:  # noqa: BLE001
        win.geometry(f"{width}x{height}")
    try:
        win.attributes("-topmost", True)
    except Exception:  # noqa: BLE001
        pass

    def grab() -> None:
        try:
            win.lift()
            win.grab_set()
            win.focus_force()
        except Exception:  # noqa: BLE001
            pass

    win.after(60, grab)


def _close_dialog(win: ctk.CTkToplevel) -> None:
    try:
        win.grab_release()
    except Exception:  # noqa: BLE001
        pass
    try:
        win.destroy()
    except Exception:  # noqa: BLE001
        pass


class PlaylistNameDialog(ctk.CTkToplevel):
    """Создание или переименование плейлиста."""

    def __init__(self, app, title: str, *, initial: str = "", placeholder: str = "Название плейлиста",
                 submit_text: str = "Создать", on_submit: Callable[[str], Any] | None = None):
        p: Palette = app.palette
        super().__init__(app, fg_color=p.page_bg)
        self.app = app
        self.p = p
        self._on_submit = on_submit
        self.title(title)
        _setup_modal(self, app, 434, 244)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=20)
        ctk.CTkLabel(wrap, text=title, font=app.font(20, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(fill="x")
        ctk.CTkLabel(wrap, text="Название можно изменить в любой момент", font=app.font(12),
                     text_color=p.text_muted, fg_color="transparent", anchor="w").pack(fill="x", pady=(4, 12))

        self.entry = make_entry(app, wrap, placeholder=placeholder, height=44, font_size=14)
        self.entry.pack(fill="x")
        if initial:
            self.entry.insert(0, initial)
        self.entry.bind("<Return>", lambda _e: self._submit())

        self.error_label = ctk.CTkLabel(wrap, text="", font=app.font(11), text_color=p.danger,
                                        fg_color="transparent", anchor="w")
        self.error_label.pack(fill="x", pady=(6, 0))

        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        make_button(app, row, submit_text, self._submit, style="primary", icon="check",
                    height=38, width=142).pack(side="right")
        make_button(app, row, "Отмена", self._close, style="outline", height=38, width=108,
                    bold=False).pack(side="right", padx=(0, 8))
        self.after(140, self._focus_entry)

    def _focus_entry(self) -> None:
        try:
            self.entry.focus_set()
            if self.entry.get():
                self.entry.icursor("end")
        except Exception:  # noqa: BLE001
            pass

    def _submit(self) -> None:
        name = " ".join(str(self.entry.get() or "").split())
        if not name:
            self.error_label.configure(text="Введите название плейлиста")
            return
        if len(name) > MAX_NAME:
            name = name[:MAX_NAME].rstrip()
        ok: Any = True
        if self._on_submit is not None:
            try:
                ok = self._on_submit(name)
            except Exception:  # noqa: BLE001
                ok = False
        if ok is False:
            self.error_label.configure(text="Не удалось сохранить название")
            return
        self._close()

    def _close(self) -> None:
        _close_dialog(self)


class ConfirmDialog(ctk.CTkToplevel):
    """Небольшое окно подтверждения действия."""

    def __init__(self, app, title: str, text: str, *, confirm_text: str = "Удалить",
                 on_confirm: Callable[[], Any] | None = None):
        p: Palette = app.palette
        super().__init__(app, fg_color=p.page_bg)
        self.app = app
        self.p = p
        self._on_confirm = on_confirm
        self.title(title)
        _setup_modal(self, app, 440, 224)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=20)
        ctk.CTkLabel(wrap, text=title, font=app.font(20, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(fill="x")
        ctk.CTkLabel(wrap, text=text, font=app.font(13), text_color=p.text_muted, fg_color="transparent",
                     anchor="w", justify="left", wraplength=388).pack(fill="x", pady=(10, 0))

        row = ctk.CTkFrame(wrap, fg_color="transparent")
        row.pack(side="bottom", fill="x", pady=(10, 0))
        make_button(app, row, confirm_text, self._confirm, style="danger", icon="trash",
                    height=38, width=142).pack(side="right")
        make_button(app, row, "Отмена", self._close, style="outline", height=38, width=108,
                    bold=False).pack(side="right", padx=(0, 8))
        self.after(140, self._focus)

    def _focus(self) -> None:
        try:
            self.lift()
            self.focus_force()
        except Exception:  # noqa: BLE001
            pass

    def _confirm(self) -> None:
        if self._on_confirm is not None:
            try:
                self._on_confirm()
            except Exception:  # noqa: BLE001
                pass
        self._close()

    def _close(self) -> None:
        _close_dialog(self)


class PlaylistPicker(ctk.CTkToplevel):
    """Диалог «Добавить трек в плейлист»."""

    def __init__(self, app, track_id: str):
        p: Palette = app.palette
        super().__init__(app, fg_color=p.page_bg)
        self.app = app
        self.p = p
        self.track_id = str(track_id)
        self.title("Добавить в плейлист")
        _setup_modal(self, app, 474, 486)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())

        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=20)
        ctk.CTkLabel(wrap, text="Добавить в плейлист", font=app.font(20, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(fill="x")
        track = app.library.get(self.track_id) or {}
        ctk.CTkLabel(wrap, text=app.elide(str(track.get("title") or "Трек"), 400, 12), font=app.font(12),
                     text_color=p.text_muted, fg_color="transparent", anchor="w").pack(fill="x", pady=(4, 12))

        new_row = ctk.CTkFrame(wrap, fg_color="transparent")
        new_row.pack(fill="x")
        self.name_entry = make_entry(app, new_row, placeholder="Название нового плейлиста…", height=42, font_size=13)
        self.name_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.name_entry.bind("<Return>", lambda _e: self._create_and_add())
        make_button(app, new_row, "Создать", self._create_and_add, style="soft", icon="plus",
                    height=42, width=124, font_size=12, corner_radius=11).pack(side="left")

        self.error_label = ctk.CTkLabel(wrap, text="", font=app.font(11), text_color=p.danger,
                                        fg_color="transparent", anchor="w")
        self.error_label.pack(fill="x", pady=(4, 0))

        ctk.CTkLabel(wrap, text="ИЛИ ВЫБЕРИТЕ СУЩЕСТВУЮЩИЙ", font=app.font(11, "bold"),
                     text_color=p.text_faint, fg_color="transparent", anchor="w").pack(fill="x", pady=(8, 4))
        bottom = ctk.CTkFrame(wrap, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        make_button(app, bottom, "Готово", self._close, style="soft", icon="check",
                    height=52, width=240, font_size=14, corner_radius=13).pack(anchor="center")
        self.list_frame = ctk.CTkScrollableFrame(
            wrap, fg_color="transparent", height=236, corner_radius=0,
            scrollbar_button_color=p.scrollbar, scrollbar_button_hover_color=p.border_strong,
            scrollbar_fg_color=p.page_bg,
        )
        self.list_frame.pack(fill="both", expand=True)

        self._render_playlists()
        self.after(140, self._focus_entry)

    def _focus_entry(self) -> None:
        try:
            self.name_entry.focus_set()
            self.lift()
        except Exception:  # noqa: BLE001
            pass

    def _render_playlists(self) -> None:
        for child in self.list_frame.winfo_children():
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass
        p = self.p
        playlists = list(reversed(self.app.playlists.playlists()))
        if not playlists:
            ctk.CTkLabel(
                self.list_frame, text="Пока нет плейлистов — создайте первый в поле выше.",
                font=self.app.font(12), text_color=p.text_faint, fg_color="transparent",
                anchor="w", justify="left", wraplength=390,
            ).pack(fill="x", padx=4, pady=(8, 4))
            return
        for pl in playlists:
            pid = str(pl["id"])
            name = str(pl["name"])
            count = len(pl.get("track_ids") or [])
            has = self.app.playlists.contains(pid, self.track_id)
            btn = make_button(self.app, self.list_frame, "", None, style="soft", height=40,
                              font_size=12, corner_radius=10, bold=False)
            btn.configure(anchor="w")
            btn.pack(fill="x", pady=3, padx=2)
            self._style_row(btn, name, count, pid, has)

    def _style_row(self, btn: ctk.CTkButton, name: str, count: int, pid: str, added: bool) -> None:
        p = self.p
        count_text = f"{count} {plural_ru(count, 'трек', 'трека', 'треков')}"
        if added:
            btn.configure(
                text=f"  {name}  ·  {count_text}  ·  уже в плейлисте",
                image=self.app.icon("check", 16, p.success), compound="left",
                fg_color=p.success_soft, hover_color=p.success_soft, text_color=p.success,
                command=lambda: None,
            )
        else:
            btn.configure(
                text=f"  {name}  ·  {count_text}",
                image=self.app.icon("plus", 16, p.accent_text), compound="left",
                fg_color=p.card, hover_color=p.card_hover, text_color=p.text,
                command=lambda b=btn, i=pid, n=name: self._add_to(i, n, b),
            )

    def _add_to(self, pid: str, name: str, btn: ctk.CTkButton) -> None:
        self.app.add_to_playlist(pid, self.track_id, quiet=True)
        pl = self.app.playlists.get(pid) or {}
        self._style_row(btn, str(pl.get("name") or name), len(pl.get("track_ids") or []), pid, True)
        self.error_label.configure(text="")

    def _create_and_add(self) -> None:
        name = " ".join(str(self.name_entry.get() or "").split())
        if not name:
            self.error_label.configure(text="Введите название плейлиста")
            return
        pl = self.app.create_playlist(name, quiet=True)
        if not pl:
            self.error_label.configure(text="Не удалось создать плейлист")
            return
        self.app.add_to_playlist(str(pl["id"]), self.track_id, quiet=True)
        try:
            self.name_entry.delete(0, "end")
        except Exception:  # noqa: BLE001
            pass
        self.error_label.configure(text="")
        self._render_playlists()

    def _close(self) -> None:
        _close_dialog(self)


# --------------------------------------------------------------------------- #
#  Страница избранного / плейлиста
# --------------------------------------------------------------------------- #
class PlaylistView(ReorderRowsMixin, BasePage):
    def __init__(self, app, master, width: int = 900, *, mode: str = "playlist",
                 playlist_id: str | None = None):
        self.app = app
        self.p = app.palette
        self.mode = mode if mode in ("favorites", "playlist", "recent") else "playlist"
        self.playlist_id = str(playlist_id) if playlist_id else None
        self.rows: dict[str, TrackRow] = {}
        self._refresh_job = None

        tracks = self._tracks()
        specs = self._action_specs(bool(tracks))
        right = self._right_for(specs)
        eyebrow, raw_title = self._titles()
        title = app.elide(raw_title, max(160, int(width) - 64 - right - 20), 40, "bold")
        super().__init__(
            app, master, eyebrow=eyebrow, title=title, subtitle=self._subtitle_for(tracks),
            height=238, right_reserved=right, width=width, buttons=specs,
        )
        self._build_body(reset_scroll=False)

    # ---------------------------------------------------------------- данные
    def _playlist(self) -> dict[str, Any] | None:
        if self.mode != "playlist" or not self.playlist_id:
            return None
        return self.app.playlists.get(self.playlist_id)

    def _track_ids(self) -> list[str]:
        if self.mode == "favorites":
            return self.app.playlists.favorites()
        if self.mode == "recent":
            return self.app.recent_ids()
        pl = self._playlist()
        return [str(i) for i in (pl.get("track_ids") or [])] if pl else []

    def _tracks(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for tid in self._track_ids():
            track = self.app.library.get(tid)
            if track:
                out.append(track)
        return out

    def queue_ids(self) -> list[str]:
        return [str(t["id"]) for t in self._tracks()]

    def _titles(self) -> tuple[str, str]:
        if self.mode == "favorites":
            return "ИЗБРАННОЕ", "Мне нравится"
        if self.mode == "recent":
            return "НЕДАВНО ПРОСЛУШАННЫЕ", "Недавние"
        pl = self._playlist()
        return "ПЛЕЙЛИСТ", str(pl.get("name") if pl else "Плейлист")

    def _subtitle_for(self, tracks: list[dict[str, Any]]) -> str:
        n = len(tracks)
        if self.mode == "favorites":
            if not n:
                return "Треки, которые вам нравятся, появятся здесь — нажмите ♥ на треке"
            cached = sum(1 for t in tracks if is_cached(str(t["id"])))
            return f"{n} {plural_ru(n, 'трек', 'трека', 'треков')} · {cached} в кэше · ♥ убирает трек из избранного"
        if self.mode == "recent":
            if not n:
                return "Здесь появятся треки, которые вы недавно слушали"
            return f"{n} {plural_ru(n, 'трек', 'трека', 'треков')} · последние прослушивания сверху"
        if not n:
            return "Пока пусто — добавьте треки из библиотеки или перетащите их на плейлист слева"
        cached = sum(1 for t in tracks if is_cached(str(t["id"])))
        return (f"{n} {plural_ru(n, 'трек', 'трека', 'треков')} · {cached} в кэше · "
                f"{format_bytes(cache_size_bytes())}")

    # --------------------------------------------------------------- кнопки
    @staticmethod
    def _right_for(specs: list[dict[str, Any]]) -> int:
        if not specs:
            return 0
        return sum(int(s["width"]) for s in specs) + max(0, len(specs) - 1) * 10 + 58

    def _action_specs(self, has_tracks: bool) -> list[dict[str, Any]]:
        if not has_tracks:
            return []
        specs = [
            {"key": "play_all", "text": "Слушать всё", "icon": "play", "style": "primary",
             "command": self._play_all, "width": 154, "tooltip": "Воспроизвести подборку"},
            {"key": "shuffle_all", "text": "Перемешать", "icon": "shuffle", "style": "secondary",
             "command": self._shuffle_all, "width": 160, "tooltip": "Перемешать треки подборки"},
        ]
        if self.mode == "recent":
            specs.append(
                {"key": "clear_recent", "text": "Очистить", "icon": "trash", "style": "outline",
                 "command": self.app.clear_recent, "width": 126, "tooltip": "Очистить историю прослушивания"},
            )
        return specs

    def _play_all(self) -> None:
        self.app.play_collection(self.queue_ids(), shuffle=False)

    def _shuffle_all(self) -> None:
        self.app.play_collection(self.queue_ids(), shuffle=True)

    def _rename(self) -> None:
        if self.playlist_id:
            self.app.prompt_rename_playlist(self.playlist_id)

    def _delete(self) -> None:
        if self.playlist_id:
            self.app.prompt_delete_playlist(self.playlist_id)

    # ---------------------------------------------------------------- вёрстка
    def _build_body(self, reset_scroll: bool = False) -> None:
        top = 0.0
        try:
            top = self.body._parent_canvas.yview()[0]
        except Exception:  # noqa: BLE001
            pass
        self._clear_body()
        self.rows = {}
        tracks = self._tracks()
        app = self.app
        p = self.p

        header = ctk.CTkFrame(self.body, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(18, 12))
        if self.mode == "favorites":
            heading = "Любимые треки"
        elif self.mode == "recent":
            heading = "Последние прослушивания"
        else:
            heading = "Треки плейлиста"
        ctk.CTkLabel(header, text=heading, font=app.font(19, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")
        make_chip(app, header, str(len(tracks)), fg=p.accent_soft, color=p.accent_text,
                  font_size=11, height=24).pack(side="left", padx=(10, 0))
        if self.mode == "playlist":
            make_icon_button(
                app, header, "trash", self._delete, size=34, icon_size=17, color=p.text_faint,
                hover_color=p.danger_soft, fg_color="transparent", tooltip="Удалить плейлист",
            ).pack(side="right", padx=(6, 0))
            make_button(app, header, "Переименовать", self._rename, style="outline", icon="edit",
                        height=34, width=164, font_size=12, corner_radius=10, bold=False,
                        tooltip="Изменить название плейлиста").pack(side="right")
        elif self.mode == "recent" and tracks:
            ctk.CTkLabel(header, text="Сначала новые · клик — включить трек", font=app.font(12),
                         text_color=p.text_faint, fg_color="transparent").pack(side="right")
        elif self.mode == "favorites" and tracks:
            ctk.CTkLabel(header, text="♥ — убрать из избранного · тяните, чтобы менять порядок", font=app.font(12),
                         text_color=p.text_faint, fg_color="transparent").pack(side="right")
        elif tracks:
            ctk.CTkLabel(header, text="Тяните трек, чтобы изменить порядок · − — убрать из плейлиста", font=app.font(12),
                         text_color=p.text_faint, fg_color="transparent").pack(side="right")

        if not tracks:
            if self.mode == "favorites":
                empty = build_empty_state(
                    app, self.body, "library", "Пока нет любимых треков",
                    "Нажмите ♥ на любом треке в библиотеке — он появится здесь, "
                    "и его можно будет слушать одной кнопкой.",
                    button_text="Открыть библиотеку", button_icon="music",
                    command=lambda: app.switch_view("library"),
                )
            elif self.mode == "recent":
                empty = build_empty_state(
                    app, self.body, "library", "Недавних треков пока нет",
                    "Включите любой трек — он появится здесь, чтобы можно было "
                    "быстро вернуться к недавно прослушанному.",
                    button_text="Открыть библиотеку", button_icon="music",
                    command=lambda: app.switch_view("library"),
                )
            else:
                empty = build_empty_state(
                    app, self.body, "library", "Плейлист пока пуст",
                    "Добавьте треки: нажмите значок списка у трека или перетащите строку "
                    "на этот плейлист в меню слева.",
                    button_text="Открыть библиотеку", button_icon="music",
                    command=lambda: app.switch_view("library"),
                )
            empty.pack(anchor="center", pady=(26, 20))
            self._restore_scroll(0.0 if reset_scroll else top)
            return

        container = ctk.CTkFrame(self.body, fg_color="transparent")
        container.pack(fill="x", padx=28, pady=(0, 26))
        for i, track in enumerate(tracks):
            row = TrackRow(app, container, track, i, self._width, mode=self.mode,
                           playlist_id=self.playlist_id, view=self)
            row.pack(fill="x", pady=(0, 8))
            self.rows[str(track["id"])] = row
        self._restore_scroll(0.0 if reset_scroll else top)

    def can_reorder(self) -> bool:
        return self.mode != "recent"

    def reorder_track(self, track_id: str, new_index: int) -> bool:
        if self.mode == "recent":
            return False
        mode = "favorites" if self.mode == "favorites" else "playlist"
        pid = None if mode == "favorites" else self.playlist_id
        if not self.app.move_view_track(mode, pid, str(track_id), int(new_index)):
            return False
        self._sync_row_order()
        return True

    def _sync_row_order(self) -> None:
        order = [str(t["id"]) for t in self._tracks()]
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
        tracks = self._tracks()
        specs = self._action_specs(bool(tracks))
        right = self._right_for(specs)
        eyebrow, raw_title = self._titles()
        title = self.app.elide(raw_title, max(160, self._width - 64 - right - 20), 40, "bold")
        self.set_buttons(specs, right)
        self._banner_text = (eyebrow, title, self._subtitle_for(tracks))
        self._right_reserved = right
        self.reload_banner()
        self._build_body()
        self._restore_scroll(top)

    # ---------------------------------------------------------------- события
    def _schedule_refresh(self) -> None:
        if self._refresh_job is not None:
            return

        def run() -> None:
            self._refresh_job = None
            try:
                if self.winfo_exists():
                    self.refresh()
            except Exception:  # noqa: BLE001
                pass

        try:
            self._refresh_job = self.after_idle(run)
        except Exception:  # noqa: BLE001
            self._refresh_job = None

    def on_favorite_changed(self, track_id: str) -> None:
        if self.mode == "favorites":
            self._schedule_refresh()
            return
        row = self.rows.get(str(track_id))
        if row is not None:
            row.set_favorite(self.app.is_favorite(track_id))

    def on_playlist_updated(self) -> None:
        self._schedule_refresh()

    def on_history_changed(self) -> None:
        if self.mode == "recent":
            self._schedule_refresh()

    def on_library_changed(self, action: str, track_id: str) -> None:
        if action == "removed":
            self._schedule_refresh()

    def on_playback_changed(self) -> None:
        for tid, row in self.rows.items():
            row.set_play_state(self.app.row_state(tid))
            try:
                row.set_preview_state(self.app.preview_state_for(tid))
            except Exception:  # noqa: BLE001
                pass

    def on_cover_ready(self, track_id: str) -> None:
        row = self.rows.get(str(track_id))
        if row is not None:
            try:
                row.update_cover()
            except Exception:  # noqa: BLE001
                pass

    def on_download_event(self, track_id: str, status: dict[str, Any]) -> None:
        row = self.rows.get(str(track_id))
        if row is not None:
            row.update_status(status)
            if status.get("state") in ("done", "error", "cancelled"):
                if status.get("state") == "done":
                    row.update_cover()
                row.set_play_state(self.app.row_state(track_id))
                self._schedule_refresh()

    def on_resize(self, width: int) -> None:
        super().on_resize(width)
        for row in self.rows.values():
            row.set_width(self._width)
        tracks = self._tracks()
        specs = self._action_specs(bool(tracks))
        right = self._right_for(specs)
        eyebrow, raw_title = self._titles()
        title = self.app.elide(raw_title, max(160, self._width - 64 - right - 20), 40, "bold")
        self._banner_text = (eyebrow, title, self._subtitle_for(tracks))
        self._right_reserved = right
        self.reload_banner()

    def destroy(self) -> None:
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:  # noqa: BLE001
                pass
            self._refresh_job = None
        super().destroy()
