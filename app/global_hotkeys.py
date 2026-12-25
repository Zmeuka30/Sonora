"""Глобальные медиаклавиши Windows (Play/Pause, Next, Prev) через RegisterHotKey."""
from __future__ import annotations

import os
import threading
from typing import Callable

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


class GlobalMediaKeys:
    """Слушает медиаклавиши в фоне и вызывает callback('toggle'|'next'|'prev').

    callback вызывается из фонового потока, поэтому он должен быть потокобезопасным
    (например, класть событие в queue.Queue).
    """

    def __init__(self, callback: Callable[[str], None]) -> None:
        self._callback = callback
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._stop = threading.Event()
        self.active = False

    def start(self) -> None:
        if os.name != "nt":
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="sonora-media-keys")
        self._thread.start()

    def _run(self) -> None:
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._thread_id = int(kernel32.GetCurrentThreadId())

            keys = {
                1: (VK_MEDIA_PLAY_PAUSE, "toggle"),
                2: (VK_MEDIA_NEXT_TRACK, "next"),
                3: (VK_MEDIA_PREV_TRACK, "prev"),
            }
            registered: list[int] = []
            for hid, (vk, _cmd) in keys.items():
                try:
                    if user32.RegisterHotKey(None, hid, MOD_NOREPEAT, vk):
                        registered.append(hid)
                except Exception:
                    pass
            self.active = bool(registered)
            if not registered:
                return

            msg = wintypes.MSG()
            while not self._stop.is_set():
                try:
                    ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                except Exception:
                    break
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    hid = int(msg.wParam)
                    entry = keys.get(hid)
                    if entry is not None:
                        try:
                            self._callback(entry[1])
                        except Exception:
                            pass
                try:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                except Exception:
                    pass
            for hid in registered:
                try:
                    user32.UnregisterHotKey(None, hid)
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            self.active = False

    def stop(self) -> None:
        self._stop.set()
        tid = self._thread_id
        if os.name == "nt" and tid:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._thread_id = None
