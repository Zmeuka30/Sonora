"""Страницы настроек: «Мой аккаунт» и «Внешний вид»."""
from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog
from typing import Any

import customtkinter as ctk

from . import art
from .theme import (ACCENT_PALETTE, THEME_ORDER, THEMES, Palette, build_palette, mix, resolve_asset, valid_hex)
from .views_core import BasePage
from .widgets import attach_tooltip, make_button, make_card, make_chip, make_entry, make_icon_button
from .yt import validate_proxy_url


def _elide_simple(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


# --------------------------------------------------------------------------- #
#  Мой аккаунт
# --------------------------------------------------------------------------- #
class AccountView(BasePage):
    def __init__(self, app, master, width: int = 900):
        cfg = app.cfg.snapshot()
        prof = cfg.get("profile", {})
        self.nickname = str(prof.get("nickname") or "Меломан")
        self.draft_preset = int(prof.get("avatar_preset") or 0) % 6
        self.draft_avatar_rel = str(prof.get("avatar_path") or "")
        self._preset_imgs: list[ctk.CTkImage] = []
        self._preset_btns: list[ctk.CTkButton] = []
        self._custom_avatar_btn: ctk.CTkButton | None = None
        self._avatar_img = None
        self._limit_job = None
        self._pending_limit: int | None = None
        super().__init__(
            app, master, eyebrow="ПРОФИЛЬ", title="Мой аккаунт",
            subtitle="Локальный профиль, PROXY_URL для YouTube и лимит скорости загрузок",
            height=204, width=width, buttons=[],
        )
        self._build_body()

    # ------------------------------------------------------------------ вёрстка
    def _build_body(self) -> None:
        wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        wrap.pack(fill="x", padx=28, pady=(22, 28))
        self._build_profile_card(wrap)
        self._build_network_card(wrap)
        p = self.p
        footer = ctk.CTkLabel(
            wrap, text="Sonora 1.0 · Все настройки хранятся локально в config.json, музыка — в library.json и папке cache",
            font=self.app.font(11), text_color=p.text_faint, fg_color="transparent", wraplength=max(420, self._width - 120),
            justify="center",
        )
        footer.pack(pady=(4, 6))

    def _build_profile_card(self, parent) -> None:
        app, p = self.app, self.p
        card = make_card(app, parent)
        card.pack(fill="x", pady=(0, 16))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=24, pady=22)
        inner.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(inner, fg_color="transparent")
        left.grid(row=0, column=0, sticky="n", padx=(0, 26))
        self.avatar_label = ctk.CTkLabel(left, text="", fg_color="transparent")
        self.avatar_label.pack()
        ctk.CTkLabel(left, text="Аватар профиля", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(pady=(6, 0))

        right = ctk.CTkFrame(inner, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(right, text="Профиль", font=app.font(17, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(right, text="Никнейм и аватар показываются только в этом приложении.", font=app.font(12),
                     text_color=p.text_muted, fg_color="transparent", anchor="w").pack(anchor="w", pady=(2, 14))

        ctk.CTkLabel(right, text="НИКНЕЙМ", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(anchor="w", pady=(0, 6))
        self.nick_var = tk.StringVar(value=self.nickname)
        self.nick_entry = make_entry(app, right, placeholder="Ваш никнейм", height=42, font_size=13,
                                     textvariable=self.nick_var)
        self.nick_entry.pack(fill="x", anchor="w")
        self.nick_entry.bind("<KeyRelease>", self._on_nickname_change, add="+")
        self.nick_error = ctk.CTkLabel(right, text="", font=app.font(11), text_color=p.danger,
                                       fg_color="transparent", anchor="w")
        self.nick_error.pack(anchor="w", pady=(4, 0))

        ctk.CTkLabel(right, text="АВАТАР", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(anchor="w", pady=(10, 6))
        preset_row = ctk.CTkFrame(right, fg_color="transparent")
        preset_row.pack(anchor="w")
        for i in range(6):
            btn = ctk.CTkButton(
                preset_row, text="", width=48, height=48, corner_radius=24, fg_color="transparent",
                hover_color=p.card_hover, border_width=0, command=lambda idx=i: self._select_preset(idx),
            )
            btn.pack(side="left", padx=(0, 6))
            attach_tooltip(btn, app, f"Готовый аватар №{i + 1}")
            self._preset_btns.append(btn)

        actions = ctk.CTkFrame(right, fg_color="transparent")
        actions.pack(fill="x", pady=(14, 0))
        make_button(app, actions, "Загрузить фото", self._pick_avatar, style="secondary", icon="image",
                    width=168, height=38, font_size=12, corner_radius=11,
                    tooltip="PNG, JPG или WEBP — фото обрежется по кругу").pack(side="left")
        self._reset_avatar_btn = make_button(app, actions, "Сбросить фото", self._reset_avatar, style="ghost",
                                             icon="close", width=142, height=38, font_size=12, corner_radius=11)
        self._save_btn = make_button(app, actions, "Сохранить профиль", self._save_profile, style="primary",
                                     icon="check", width=188, height=38, font_size=12, corner_radius=11)
        self._save_btn.pack(side="right")
        self._profile_status = ctk.CTkLabel(right, text="", font=app.font(12), text_color=p.text_muted,
                                            fg_color="transparent", anchor="w")
        self._profile_status.pack(anchor="w", pady=(10, 0))
        self._refresh_profile_widgets()

    def _build_network_card(self, parent) -> None:
        app, p = self.app, self.p
        cfg = app.cfg.snapshot()
        net = cfg.get("network", {})
        card = make_card(app, parent)
        card.pack(fill="x", pady=(0, 16))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=24, pady=22)

        ctk.CTkLabel(inner, text="Сеть и загрузки", font=app.font(17, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(inner, text="YouTube может быть замедлен у провайдера. Прокси и ограничение скорости помогают "
                                 "качать музыку незаметно для пинга в играх.", font=app.font(12), text_color=p.text_muted,
                     fg_color="transparent", anchor="w", justify="left", wraplength=max(400, self._width - 150)).pack(anchor="w", pady=(2, 12))

        auto_row = ctk.CTkFrame(inner, fg_color="transparent")
        auto_row.pack(fill="x")
        self.auto_proxy_switch = ctk.CTkSwitch(
            auto_row, text="Автоподхват локального прокси", font=app.font(13, "bold"), text_color=p.text,
            fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text,
            command=self._toggle_auto_proxy,
        )
        self.auto_proxy_switch.pack(side="left")
        if bool(net.get("auto_proxy", True)):
            self.auto_proxy_switch.select()
        make_button(app, auto_row, "Найти", self._find_proxy, style="ghost", icon="search",
                    width=108, height=34, font_size=12, corner_radius=10,
                    tooltip="Ещё раз проверить типичные порты локальных прокси-клиентов").pack(side="right")
        self.proxy_auto_status = ctk.CTkLabel(
            inner, text="", font=app.font(12), text_color=p.text_muted, fg_color="transparent",
            anchor="w", justify="left", wraplength=max(400, self._width - 150),
        )
        self.proxy_auto_status.pack(anchor="w", pady=(6, 12))

        ctk.CTkLabel(inner, text="РУЧНОЙ PROXY_URL (ВАЖНЕЕ АВТОПОДХВАТА)", font=app.font(11, "bold"),
                     text_color=p.text_faint, fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(inner, text="Свой HTTP или SOCKS5-прокси для поиска и загрузки. Если поле заполнено, "
                                 "используется именно оно. Пример: socks5://127.0.0.1:1080 "
                                 "или http://user:pass@host:8080", font=app.font(12), text_color=p.text_muted,
                     fg_color="transparent", anchor="w", justify="left", wraplength=max(400, self._width - 150)).pack(anchor="w", pady=(4, 8))
        proxy_row = ctk.CTkFrame(inner, fg_color="transparent")
        proxy_row.pack(fill="x")
        self.proxy_var = tk.StringVar(value=str(net.get("proxy_url") or ""))
        self.proxy_entry = make_entry(app, proxy_row, placeholder="socks5://127.0.0.1:1080", height=42, font_size=13,
                                      textvariable=self.proxy_var)
        self.proxy_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.proxy_entry.bind("<Return>", lambda _e: self._save_proxy())
        make_button(app, proxy_row, "Сохранить", self._save_proxy, style="primary", icon="check",
                    width=132, height=42, font_size=12, corner_radius=11).pack(side="left")
        make_button(app, proxy_row, "Очистить", lambda: self._save_proxy(True), style="ghost",
                    icon="close", width=118, height=42, font_size=12, corner_radius=11).pack(side="left", padx=(8, 0))
        self.proxy_error = ctk.CTkLabel(inner, text="", font=app.font(12), text_color=p.danger,
                                        fg_color="transparent", anchor="w")
        self.proxy_error.pack(anchor="w", pady=(6, 0))
        self.proxy_status = ctk.CTkLabel(inner, text="", font=app.font(12), text_color=p.success,
                                         fg_color="transparent", anchor="w")
        self.proxy_status.pack(anchor="w", pady=(2, 0))
        self.on_proxy_status(self.app.proxy_ui_state())

        divider = ctk.CTkFrame(inner, height=1, fg_color=p.border)
        divider.pack(fill="x", pady=18)

        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")
        ctk.CTkLabel(head, text="Лимит скорости скачивания", font=app.font(15, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")
        try:
            limit = int(net.get("download_limit_kbps") or 150)
        except (TypeError, ValueError):
            limit = 150
        limit = max(32, min(1024, limit))
        self.limit_chip = ctk.CTkLabel(head, text=f"{limit} КБ/с", font=app.font(12, "bold"),
                                       text_color=p.accent_text, fg_color=p.accent_soft, corner_radius=13,
                                       height=28, padx=0)
        self.limit_chip.pack(side="right", ipadx=8)
        ctk.CTkLabel(inner, text="Жёсткий потолок для фоновых загрузок. По умолчанию — 150 КБ/с. Один воркер и "
                                 "небольшие блоки не дают загрузке «съесть» канал и поднять пинг.",
                     font=app.font(12), text_color=p.text_muted, fg_color="transparent", anchor="w",
                     justify="left", wraplength=max(400, self._width - 150)).pack(anchor="w", pady=(4, 10))
        self.limit_slider = ctk.CTkSlider(
            inner, from_=32, to=1024, number_of_steps=496, height=20, corner_radius=10,
            fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text,
            button_corner_radius=9, command=self._on_limit_change,
        )
        self.limit_slider.set(limit)
        self.limit_slider.pack(fill="x", pady=(2, 2))
        self.limit_slider.bind("<ButtonRelease-1>", self._flush_limit, add="+")
        scale_row = ctk.CTkFrame(inner, fg_color="transparent")
        scale_row.pack(fill="x")
        ctk.CTkLabel(scale_row, text="32 КБ/с", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left")
        ctk.CTkLabel(scale_row, text="1024 КБ/с", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="right")
        ctk.CTkLabel(inner, text="Изменение применяется к новым загрузкам; уже идущая завершится с прежним лимитом.",
                     font=app.font(11), text_color=p.text_faint, fg_color="transparent", anchor="w",
                     justify="left", wraplength=max(400, self._width - 150)).pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------- профиль
    def _nickname_value(self) -> str:
        try:
            return self.nick_var.get()
        except Exception:  # noqa: BLE001
            return self.nickname

    def _refresh_profile_widgets(self) -> None:
        app, p = self.app, self.p
        nick = self._nickname_value().strip() or "Меломан"
        abs_avatar = resolve_asset(self.draft_avatar_rel)
        has_custom = bool(self.draft_avatar_rel)
        big = art.make_avatar(self.draft_preset, nick, abs_avatar, 104,
                              ring=p.accent if has_custom else p.border_strong)
        self._avatar_img = ctk.CTkImage(light_image=big, dark_image=big, size=(104, 104))
        self.avatar_label.configure(image=self._avatar_img)
        self._preset_imgs = []
        for i, btn in enumerate(self._preset_btns):
            ring = p.accent if (i == self.draft_preset and not has_custom) else None
            pil = art.make_avatar(i, nick, "", 42, ring=ring)
            img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(42, 42))
            self._preset_imgs.append(img)
            btn.configure(image=img, fg_color=p.accent_soft if (i == self.draft_preset and not has_custom) else "transparent")
        if has_custom:
            self._reset_avatar_btn.pack(side="left", padx=(8, 0), before=self._save_btn)
        else:
            try:
                self._reset_avatar_btn.pack_forget()
            except Exception:  # noqa: BLE001
                pass
        if has_custom and not abs_avatar:
            self.draft_avatar_rel = ""
            self._refresh_profile_widgets()

    def _on_nickname_change(self, _event=None) -> None:
        self.nick_error.configure(text="")
        try:
            self.nick_entry.configure(border_color=self.p.border)
        except Exception:  # noqa: BLE001
            pass
        self._refresh_profile_widgets()

    def _select_preset(self, idx: int) -> None:
        self.draft_preset = idx % 6
        self.draft_avatar_rel = ""
        self._set_profile_status("")
        self._refresh_profile_widgets()

    def _pick_avatar(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.app, title="Выберите аватар",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp"), ("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg"), ("WEBP", "*.webp")],
        )
        if not path:
            return
        rel = self.app.copy_avatar(path)
        if not rel:
            self._set_profile_status("Не удалось открыть изображение. Выберите PNG, JPG или WEBP.", error=True)
            self.app.show_toast("Не удалось открыть изображение", "error")
            return
        self.draft_avatar_rel = rel
        self._set_profile_status("Фото выбрано — нажмите «Сохранить профиль».")
        self._refresh_profile_widgets()

    def _reset_avatar(self) -> None:
        self.draft_avatar_rel = ""
        self._set_profile_status("Фото сброшено — используется готовый аватар.")
        self._refresh_profile_widgets()

    def _set_profile_status(self, text: str, error: bool = False) -> None:
        self._profile_status.configure(text=text, text_color=self.p.danger if error else self.p.text_muted)

    def _save_profile(self) -> None:
        nick = self._nickname_value().strip()
        if not nick:
            self.nick_error.configure(text="Введите никнейм — он не может быть пустым")
            try:
                self.nick_entry.configure(border_color=self.p.danger)
            except Exception:  # noqa: BLE001
                pass
            return
        if len(nick) > 32:
            nick = nick[:32].rstrip()
            self.nick_var.set(nick)
        self.nickname = nick
        self.nick_error.configure(text="")
        self.app.update_profile(nick, self.draft_preset, self.draft_avatar_rel)
        self._set_profile_status("Профиль сохранён")
        self._profile_status.configure(text_color=self.p.success)
        self.app.show_toast("Профиль сохранён", "success")
        self._refresh_profile_widgets()

    # ------------------------------------------------------------- сеть
    def _toggle_auto_proxy(self) -> None:
        value = bool(self.auto_proxy_switch.get())
        self.app.set_auto_proxy(value)
        self.app.show_toast("Автоподхват прокси включён" if value else "Автоподхват прокси выключен", "info")

    def _find_proxy(self) -> None:
        self.app.find_local_proxy()

    def on_proxy_status(self, payload: dict[str, Any]) -> None:
        try:
            if not self.winfo_exists():
                return
        except Exception:  # noqa: BLE001
            return
        colors = {
            "success": self.p.success,
            "accent": self.p.accent_text,
            "muted": self.p.text_muted,
            "faint": self.p.text_faint,
            "danger": self.p.danger,
        }
        tone = str((payload or {}).get("tone") or "muted")
        text = str((payload or {}).get("message") or "")
        try:
            self.proxy_auto_status.configure(text=text, text_color=colors.get(tone, self.p.text_muted))
        except Exception:  # noqa: BLE001
            pass

    def _save_proxy(self, clear: bool = False) -> None:
        value = "" if clear else self.proxy_var.get().strip()
        err = validate_proxy_url(value)
        if err:
            self.proxy_error.configure(text=err)
            self.proxy_status.configure(text="")
            try:
                self.proxy_entry.configure(border_color=self.p.danger)
            except Exception:  # noqa: BLE001
                pass
            return
        self.proxy_error.configure(text="")
        try:
            self.proxy_entry.configure(border_color=self.p.border)
        except Exception:  # noqa: BLE001
            pass
        if clear:
            self.proxy_var.set("")
        self.app.set_proxy(value)
        self.proxy_status.configure(text="Прокси сохранён — применится к следующему поиску и загрузке" if value else "Прокси отключён")
        self.app.show_toast("Прокси сохранён" if value else "Прокси отключён", "success")

    def _on_limit_change(self, value: float) -> None:
        val = int(round(float(value) / 2.0) * 2)  # шаг 2 КБ/с — значение по умолчанию 150 остаётся ровным
        val = max(32, min(1024, val))
        self._pending_limit = val
        self.limit_chip.configure(text=f"{val} КБ/с")
        # сохраняем в память и откладываем запись на диск, чтобы не дёргать файл на каждый пиксель
        self.app.cfg.set(val, "network", "download_limit_kbps", save=False)
        if self._limit_job:
            try:
                self.after_cancel(self._limit_job)
            except Exception:  # noqa: BLE001
                pass
        self._limit_job = self.after(280, self._flush_limit)

    def _flush_limit(self, _event=None) -> None:
        if self._limit_job:
            try:
                self.after_cancel(self._limit_job)
            except Exception:  # noqa: BLE001
                pass
            self._limit_job = None
        if self._pending_limit is not None:
            self.app.cfg.set(int(self._pending_limit), "network", "download_limit_kbps", save=True)
            self._pending_limit = None

    def destroy(self) -> None:
        if self._limit_job:
            try:
                self.after_cancel(self._limit_job)
            except Exception:  # noqa: BLE001
                pass
            self._limit_job = None
        self._flush_limit()
        super().destroy()


# --------------------------------------------------------------------------- #
#  Внешний вид
# --------------------------------------------------------------------------- #
class AppearanceView(BasePage):
    def __init__(self, app, master, width: int = 900):
        cfg = app.cfg.snapshot()
        bg = cfg.get("background", {})
        self.draft_dim = int(bg.get("dim", 55))
        self.draft_transp = int(bg.get("card_transparency", 0))
        self._preview_pil = None
        self._preview_img = None
        self._preview_job = None
        self._preview_size = (420, 230)
        self._bg_has = False
        self._dim_job = None
        self._transp_job = None
        self.hex_error = None
        super().__init__(
            app, master, eyebrow="КАСТОМИЗАЦИЯ", title="Внешний вид",
            subtitle="Палитра, акцентный цвет, свой фон и прозрачность карточек — всё сохраняется в config.json",
            height=194, width=width, buttons=[],
        )
        self._build_body()

    # ------------------------------------------------------------------ вёрстка
    def _build_body(self) -> None:
        app, p = self.app, self.p
        content = ctk.CTkFrame(self.body, fg_color="transparent")
        content.pack(fill="x", padx=28, pady=(20, 28))

        head = ctk.CTkFrame(content, fg_color="transparent")
        head.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(head, text="Тема оформления", font=app.font(19, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")
        ctk.CTkLabel(head, text="Пресеты применяются сразу", font=app.font(12), text_color=p.text_faint,
                     fg_color="transparent").pack(side="right", pady=(5, 0))

        content_w = max(520, self._width - 56)
        gap = 12
        cols = 3
        card_w = (content_w - gap * (cols - 1)) / cols
        prev_w = max(150, int(card_w - 20))
        prev_h = max(92, min(128, int(prev_w * 0.50)))
        grid = ctk.CTkFrame(content, fg_color="transparent")
        grid.pack(fill="x", pady=(4, 0))
        for c in range(cols):
            grid.grid_columnconfigure(c, weight=1, uniform="theme")
        for i, theme_id in enumerate(THEME_ORDER):
            theme = THEMES[theme_id]
            selected = theme_id == p.theme_id
            card = ctk.CTkFrame(grid, fg_color=p.card, corner_radius=16, border_width=2 if selected else 1,
                                border_color=p.accent if selected else p.border)
            card.grid(row=i // cols, column=i % cols, sticky="nsew", padx=gap // 2, pady=gap // 2)
            preview_pil = art.make_theme_preview(theme_id, p.accent, prev_w, prev_h)
            preview_img = ctk.CTkImage(light_image=preview_pil, dark_image=preview_pil, size=(prev_w, prev_h))
            preview = ctk.CTkLabel(card, text="", image=preview_img, fg_color="transparent", cursor="hand2")
            preview.pack(padx=10, pady=(10, 6))
            foot = ctk.CTkFrame(card, fg_color="transparent")
            foot.pack(fill="x", padx=14, pady=(0, 10))
            names = ctk.CTkFrame(foot, fg_color="transparent")
            names.pack(side="left", fill="x", expand=True)
            name_lbl = ctk.CTkLabel(names, text=theme["name"], font=app.font(14, "bold"), text_color=p.text,
                                    fg_color="transparent", anchor="w", cursor="hand2")
            name_lbl.pack(anchor="w")
            hint_lbl = ctk.CTkLabel(names, text=theme["hint"], font=app.font(11), text_color=p.text_muted,
                                    fg_color="transparent", anchor="w", cursor="hand2")
            hint_lbl.pack(anchor="w")
            clickables: list[Any] = [card, preview, foot, names, name_lbl, hint_lbl]
            if selected:
                chip = make_chip(app, foot, "Активна", fg=p.accent_soft, color=p.accent_text, font_size=10, height=24)
                chip.pack(side="right")
                clickables.append(chip)
            for widget in clickables:
                widget.bind("<Button-1>", lambda _e, t=theme_id: self._choose_theme(t), add="+")
            try:
                card.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

        # нижний блок: акцент + фон
        lower = ctk.CTkFrame(content, fg_color="transparent")
        lower.pack(fill="x", pady=(18, 0))
        lower.grid_columnconfigure(0, weight=4, uniform="lower")
        lower.grid_columnconfigure(1, weight=6, uniform="lower")
        self._build_accent_card(lower)
        self._build_background_card(lower)
        self._build_festive_card(content)

        reset_row = ctk.CTkFrame(content, fg_color="transparent")
        reset_row.pack(fill="x", pady=(18, 0))
        make_button(app, reset_row, "Сбросить оформление", self.app.reset_appearance, style="secondary",
                    icon="reset", width=214, height=38, font_size=12, corner_radius=11,
                    tooltip="Тема «Полночь», зелёный акцент, без фона").pack(side="left")
        ctk.CTkLabel(reset_row, text="Вернуть тёмную тему по умолчанию, акцент #1DB954 и убрать фон",
                     font=app.font(12), text_color=p.text_faint, fg_color="transparent").pack(side="left", padx=(14, 0))

    def _build_accent_card(self, parent) -> None:
        app, p = self.app, self.p
        card = make_card(app, parent)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=20)
        ctk.CTkLabel(inner, text="Акцентный цвет", font=app.font(17, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(inner, text="Кнопка Play, прогресс, активные пункты и ссылки", font=app.font(12),
                     text_color=p.text_muted, fg_color="transparent", anchor="w").pack(anchor="w", pady=(2, 14))

        swatch_grid = ctk.CTkFrame(inner, fg_color="transparent")
        swatch_grid.pack(anchor="w")
        cols = 4
        for i, (name, hx) in enumerate(ACCENT_PALETTE):
            selected = hx.upper() == p.accent.upper()
            pil = art.make_swatch(hx, 34, selected=selected, ring_color=p.text)
            img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(34, 34))
            btn = ctk.CTkButton(
                swatch_grid, text="", image=img, width=46, height=46, corner_radius=23, fg_color="transparent",
                hover_color=p.card_hover, border_width=0, command=lambda c=hx: self._set_accent(c),
            )
            btn.grid(row=i // cols, column=i % cols, padx=(0, 4), pady=2)
            attach_tooltip(btn, app, f"{name} · {hx}")

        ctk.CTkLabel(inner, text="СВОЙ ЦВЕТ (HEX)", font=app.font(11, "bold"), text_color=p.text_faint,
                     fg_color="transparent", anchor="w").pack(anchor="w", pady=(14, 6))
        self.hex_var = tk.StringVar(value=p.accent.upper())
        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x")
        self.hex_entry = make_entry(app, row, placeholder="#1DB954", height=40, font_size=13,
                                    textvariable=self.hex_var)
        self.hex_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.hex_entry.bind("<Return>", lambda _e: self._apply_hex())
        make_button(app, row, "Применить", self._apply_hex, style="soft", width=112, height=40,
                    font_size=12, corner_radius=11).pack(side="left")
        row2 = ctk.CTkFrame(inner, fg_color="transparent")
        row2.pack(fill="x", pady=(8, 0))
        make_button(app, row2, "Выбрать цвет…", self._pick_color, style="secondary", icon="sliders",
                    width=164, height=36, font_size=12, corner_radius=11).pack(side="left")
        ctk.CTkLabel(row2, text=f"Сейчас: {p.accent.upper()}", font=app.font(11), text_color=p.text_faint,
                     fg_color="transparent").pack(side="left", padx=(10, 0))
        self.hex_error = ctk.CTkLabel(inner, text="", font=app.font(11), text_color=p.danger,
                                      fg_color="transparent", anchor="w")
        self.hex_error.pack(anchor="w", pady=(6, 0))

    def _build_background_card(self, parent) -> None:
        app, p = self.app, self.p
        cfg = app.cfg.snapshot()
        bg_cfg = cfg.get("background", {})
        bg_rel = str(bg_cfg.get("path") or "")
        bg_abs = resolve_asset(bg_rel)
        self._bg_has = bool(bg_abs)
        self._bg_name = Path(bg_abs).name if bg_abs else ""
        draft_pal = self._draft_palette()

        card = make_card(app, parent)
        card.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=20)

        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")
        title_box = ctk.CTkFrame(head, fg_color="transparent")
        title_box.pack(side="left")
        ctk.CTkLabel(title_box, text="Фон и стекло", font=app.font(17, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_box, text="Своё изображение в шапке, оттенок страницы и прозрачность карточек",
                     font=app.font(12), text_color=p.text_muted, fg_color="transparent", anchor="w").pack(anchor="w", pady=(2, 0))
        make_chip(app, head, "Свой фон" if self._bg_has else "Тема", fg=p.accent_soft if self._bg_has else p.chip_bg,
                  color=p.accent_text if self._bg_has else p.chip_text, font_size=10, height=24).pack(side="right", pady=(4, 0))

        card_w = (max(520, self._width - 56) - 18) * 0.6 - 44
        prev_w = max(250, int(card_w))
        prev_h = max(140, int(prev_w * 0.53))
        self._preview_size = (prev_w, prev_h)
        self.preview_label = ctk.CTkLabel(inner, text="", fg_color="transparent")
        self.preview_label.pack(pady=(14, 12))
        self._render_preview(draft_pal, bg_abs)

        btn_row = ctk.CTkFrame(inner, fg_color="transparent")
        btn_row.pack(fill="x")
        make_button(app, btn_row, "Загрузить свой фон", self._upload_background, style="soft", icon="image",
                    width=194, height=38, font_size=12, corner_radius=11,
                    tooltip="Поддерживаются PNG и JPG").pack(side="left")
        self._remove_btn = make_button(app, btn_row, "Убрать фон", self._remove_background, style="secondary",
                                       icon="trash", width=132, height=38, font_size=12, corner_radius=11)
        self._remove_btn.pack(side="left", padx=(8, 0))
        if not self._bg_has:
            self._remove_btn.configure(state="disabled")
        file_text = f"Файл: {_elide_simple(self._bg_name, 42)}" if self._bg_has else "Фон не выбран — используется оформление темы"
        ctk.CTkLabel(inner, text=file_text, font=app.font(11), text_color=p.text_faint, fg_color="transparent",
                     anchor="w").pack(anchor="w", pady=(8, 0))

        self._build_slider_block(inner, "Затемнение фона", "dim")
        self._build_slider_block(inner, "Прозрачность карточек", "transp")
        hint = ("Двигайте ползунки — превью обновится сразу, а интерфейс применится после отпускания."
                if self._bg_has else "Загрузите фон, чтобы настроить затемнение и прозрачность карточек поверх него.")
        ctk.CTkLabel(inner, text=hint, font=app.font(11), text_color=p.text_faint, fg_color="transparent",
                     anchor="w", justify="left", wraplength=prev_w).pack(anchor="w", pady=(10, 0))

    def _build_festive_card(self, parent) -> None:
        app, p = self.app, self.p
        holiday = bool(getattr(app, "holiday", True))
        animations = bool(getattr(app, "animations", True))
        card = make_card(app, parent)
        card.pack(fill="x", pady=(18, 0))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=22, pady=18)
        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.pack(fill="x")
        title_box = ctk.CTkFrame(head, fg_color="transparent")
        title_box.pack(side="left")
        ctk.CTkLabel(title_box, text="Новогоднее настроение", font=app.font(17, "bold"), text_color=p.text,
                     fg_color="transparent", anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_box, text="Падающий снег и снежинки, плавные анимации плеера",
                     font=app.font(12), text_color=p.text_muted, fg_color="transparent", anchor="w").pack(anchor="w", pady=(2, 0))
        make_chip(app, head, "❄ Включено" if holiday else "Выключено",
                  fg=p.accent_soft if holiday else p.chip_bg,
                  color=p.accent_text if holiday else p.chip_text,
                  font_size=10, height=24).pack(side="right", pady=(4, 0))

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x", pady=(14, 0))
        self.holiday_switch = ctk.CTkSwitch(
            row, text="Снег и снежинки", font=app.font(13, "bold"), text_color=p.text,
            fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text,
            command=self._toggle_holiday,
        )
        self.holiday_switch.pack(side="left", padx=(0, 24))
        if holiday:
            self.holiday_switch.select()
        self.anim_switch = ctk.CTkSwitch(
            row, text="Анимации интерфейса", font=app.font(13, "bold"), text_color=p.text,
            fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text,
            command=self._toggle_animations,
        )
        self.anim_switch.pack(side="left")
        if animations:
            self.anim_switch.select()
        ctk.CTkLabel(
            inner,
            text="Снежинки плавно падают поверх окна и не мешают нажимать кнопки. Если анимации выключены, снег "
                 "остаётся неподвижным, а полоски эквалайзера в плеере — статичными.",
            font=app.font(11), text_color=p.text_faint, fg_color="transparent", anchor="w", justify="left",
            wraplength=max(420, self._width - 120),
        ).pack(anchor="w", pady=(10, 0))

    def _toggle_holiday(self) -> None:
        value = bool(self.holiday_switch.get())
        self.app.after(30, lambda: self.app.set_holiday(value))

    def _toggle_animations(self) -> None:
        value = bool(self.anim_switch.get())
        self.app.set_animations(value)
        self.app.show_toast("Анимации включены" if value else "Анимации выключены", "info")

    def _build_slider_block(self, parent, title: str, key: str) -> None:
        p = self.p
        block = ctk.CTkFrame(parent, fg_color="transparent")
        block.pack(fill="x", pady=(14, 0))
        head = ctk.CTkFrame(block, fg_color="transparent")
        head.pack(fill="x")
        ctk.CTkLabel(head, text=title, font=self.app.font(13, "bold"), text_color=p.text,
                     fg_color="transparent").pack(side="left")
        init_val = self.draft_dim if key == "dim" else self.draft_transp
        value_lbl = ctk.CTkLabel(head, text=f"{init_val} %", font=self.app.font(12, "bold"),
                                 text_color=p.accent_text, fg_color="transparent")
        value_lbl.pack(side="right")
        top = 90 if key == "dim" else 80
        slider = ctk.CTkSlider(
            block, from_=0, to=top, number_of_steps=top, height=18, corner_radius=9,
            fg_color=p.seek_track, progress_color=p.accent, button_color=p.text, button_hover_color=p.text,
            button_corner_radius=8,
            command=(lambda v: self._on_slider("dim", v)) if key == "dim" else (lambda v: self._on_slider("transp", v)),
        )
        slider.set(init_val)
        slider.pack(fill="x", pady=(6, 0))
        if not self._bg_has:
            slider.configure(state="disabled")
        else:
            slider.bind("<ButtonRelease-1>", lambda _e, k=key: self._commit_slider(k), add="+")
        if key == "dim":
            self.dim_slider, self.dim_value_lbl = slider, value_lbl
        else:
            self.transp_slider, self.transp_value_lbl = slider, value_lbl

    # ------------------------------------------------------------- превью
    def _draft_palette(self) -> Palette:
        cfg = self.app.cfg.snapshot()
        bg = cfg.setdefault("background", {})
        bg["dim"] = int(self.draft_dim)
        bg["card_transparency"] = int(self.draft_transp)
        bg_abs = resolve_asset(str(bg.get("path") or ""))
        ambient = art.ambient_color(bg_abs) if bg_abs else None
        return build_palette(cfg, ambient)

    def _render_preview(self, palette: Palette | None = None, bg_abs: str | None = None) -> None:
        if palette is None:
            palette = self._draft_palette()
        if bg_abs is None:
            bg_abs = resolve_asset(str(self.app.cfg.get("background", "path", default="")))
        w, h = self._preview_size
        try:
            pil = art.make_mock_preview(palette, bg_abs, self.draft_dim / 100.0, self.draft_transp / 100.0, w=w, h=h)
        except Exception:  # noqa: BLE001
            pil = art.make_mock_preview(palette, "", self.draft_dim / 100.0, self.draft_transp / 100.0, w=w, h=h)
        self._preview_pil = pil
        self._preview_img = ctk.CTkImage(light_image=pil, dark_image=pil, size=(w, h))
        self.preview_label.configure(image=self._preview_img)

    # ------------------------------------------------------------- действия
    def _choose_theme(self, theme_id: str) -> None:
        if theme_id == self.p.theme_id:
            return
        self.app.set_theme(theme_id)

    def _set_accent(self, color: str) -> None:
        hx = valid_hex(color)
        if not hx:
            if self.hex_error is not None:
                self.hex_error.configure(text="Введите цвет в формате #RRGGBB, например #7C5CFF")
            return
        if self.hex_error is not None:
            self.hex_error.configure(text="")
        if hx == self.p.accent.upper():
            return
        self.app.set_accent(hx)

    def _apply_hex(self) -> None:
        self._set_accent(self.hex_var.get().strip())

    def _pick_color(self) -> None:
        result = colorchooser.askcolor(color=self.p.accent, parent=self.app, title="Выберите акцентный цвет")
        if result and result[1]:
            self._set_accent(str(result[1]).upper())

    def _upload_background(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.app, title="Выберите фоновое изображение",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg"), ("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg")],
        )
        if path:
            self.app.set_background_file(path)

    def _remove_background(self) -> None:
        if self._bg_has:
            self.app.remove_background()

    def _on_slider(self, key: str, value: float) -> None:
        if not self._bg_has:
            return
        val = max(0, int(round(float(value))))
        if key == "dim":
            self.draft_dim = min(90, val)
            self.dim_value_lbl.configure(text=f"{self.draft_dim} %")
        else:
            self.draft_transp = min(80, val)
            self.transp_value_lbl.configure(text=f"{self.draft_transp} %")
        if self._preview_job:
            try:
                self.after_cancel(self._preview_job)
            except Exception:  # noqa: BLE001
                pass
        self._preview_job = self.after(35, self._refresh_preview_async)

    def _refresh_preview_async(self) -> None:
        self._preview_job = None
        try:
            self._render_preview()
        except Exception:  # noqa: BLE001
            pass

    def _commit_slider(self, key: str) -> None:
        if self._preview_job:
            try:
                self.after_cancel(self._preview_job)
            except Exception:  # noqa: BLE001
                pass
            self._preview_job = None
        cfg_bg = self.app.cfg.get("background", default={}) or {}
        if int(cfg_bg.get("dim", 55)) == self.draft_dim and int(cfg_bg.get("card_transparency", 0)) == self.draft_transp:
            return
        self.app.apply_background_tuning(self.draft_dim, self.draft_transp)

    def on_resize(self, width: int) -> None:
        if abs(width - self._width) < 24:
            return
        super().on_resize(width)
        # Перестраиваем страницу, чтобы сетка тем и превью подстроились под новую ширину
        self.after(140, self.app.rebuild_current_view)

    def destroy(self) -> None:
        if self._preview_job:
            try:
                self.after_cancel(self._preview_job)
            except Exception:  # noqa: BLE001
                pass
            self._preview_job = None
        super().destroy()
