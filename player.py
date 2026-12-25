"""Sonora — современный музыкальный плеер для Windows 11.

Запуск:  python player.py
Зависимости:  pip install -r requirements.txt
"""
from __future__ import annotations

import ctypes
import os
import sys
import traceback

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def _enable_dpi_awareness() -> None:
    """Чёткий рендер на HiDPI-экранах Windows."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def _set_app_user_model_id() -> None:
    """Отдельная группа на панели задач Windows со своей иконкой, а не «Python»."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Sonora.MusicPlayer.1")
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    _enable_dpi_awareness()
    _set_app_user_model_id()
    try:
        import customtkinter as ctk
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        from app.shell import SonoraApp
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        try:
            import tkinter.messagebox as mb
            mb.showerror(
                "Sonora — ошибка запуска",
                "Не удалось загрузить зависимости.\n\n"
                "Установите их командой:\n    pip install -r requirements.txt\n\n"
                + traceback.format_exc(limit=2),
            )
        except Exception:  # noqa: BLE001
            pass
        return 1

    try:
        app = SonoraApp()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        try:
            import tkinter.messagebox as mb
            mb.showerror("Sonora — ошибка запуска", traceback.format_exc(limit=4))
        except Exception:  # noqa: BLE001
            pass
        return 1

    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
