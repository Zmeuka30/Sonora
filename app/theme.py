"""Theme / palette for Sonora."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import BASE_DIR

THEME_ORDER = ["midnight", "graphite", "ocean", "aubergine", "nord", "daylight"]

THEMES: dict[str, dict[str, Any]] = {
    "midnight":  {"name": "Полночь",  "hint": "Классический тёмный", "is_light": False, "bg": "#121212", "sidebar": "#0B0B0B", "card": "#181818", "card_hover": "#242424", "elevated": "#202020", "elevated_hover": "#2A2A2A", "player": "#0A0A0A", "border": "#2A2A2A", "text": "#FFFFFF", "muted": "#A7A7A7", "faint": "#747474", "input": "#1E1E1E", "preview": "#121212"},
    "graphite":  {"name": "Графит",   "hint": "Спокойный серый",    "is_light": False, "bg": "#17181B", "sidebar": "#0F1012", "card": "#1E2024", "card_hover": "#2A2D33", "elevated": "#25282D", "elevated_hover": "#30343A", "player": "#101113", "border": "#30343A", "text": "#F3F4F6", "muted": "#A8ADB7", "faint": "#767C87", "input": "#23262B", "preview": "#17181B"},
    "ocean":     {"name": "Океан",    "hint": "Холодный синий",     "is_light": False, "bg": "#0F1722", "sidebar": "#09111A", "card": "#162232", "card_hover": "#1E2D42", "elevated": "#1A2940", "elevated_hover": "#24354F", "player": "#0B1420", "border": "#29405A", "text": "#EDF4FF", "muted": "#9FB2C9", "faint": "#6E829A", "input": "#18283A", "preview": "#0F1722"},
    "aubergine": {"name": "Баклажан", "hint": "Тёплый фиолетовый",  "is_light": False, "bg": "#17131A", "sidebar": "#100C13", "card": "#211A26", "card_hover": "#2C2333", "elevated": "#281F2F", "elevated_hover": "#34283D", "player": "#120E15", "border": "#3A2E45", "text": "#F7F2FA", "muted": "#B9AFC2", "faint": "#85798F", "input": "#241C2A", "preview": "#17131A"},
    "nord":      {"name": "Норд",     "hint": "Северный холод",     "is_light": False, "bg": "#1E2430", "sidebar": "#181D27", "card": "#262D3A", "card_hover": "#313A4A", "elevated": "#2C3443", "elevated_hover": "#374153", "player": "#191F2A", "border": "#3C475A", "text": "#ECEFF4", "muted": "#B7C0CE", "faint": "#7F8A9A", "input": "#2A3240", "preview": "#1E2430"},
    "daylight":  {"name": "Дневной",  "hint": "Светлая тема",       "is_light": True,  "bg": "#F5F5F3", "sidebar": "#ECECEA", "card": "#FFFFFF", "card_hover": "#F0F0EE", "elevated": "#F7F7F5", "elevated_hover": "#ECECEA", "player": "#F2F2F0", "border": "#DADAD7", "text": "#1D1D1F", "muted": "#5E5E63", "faint": "#8A8A8F", "input": "#F0F0EE", "preview": "#F5F5F3"},
}

ACCENT_PALETTE = [
    ("Spotify Green", "#1DB954"),
    ("Violet", "#7C5CFF"),
    ("Azure", "#3B82F6"),
    ("Coral", "#FF5C7A"),
    ("Sunset", "#FF8A3D"),
    ("Gold", "#F5C542"),
    ("Teal", "#2DD4BF"),
    ("Orchid", "#E879F9"),
]

DANGER = "#F2555A"
SUCCESS = "#3DD68C"
WARNING = "#F5B942"


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def to_rgb(color: str) -> tuple[int, int, int]:
    c = str(color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0)
    try:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except ValueError:
        return (0, 0, 0)


def to_hex(rgb: tuple[float, float, float] | tuple[int, int, int]) -> str:
    r, g, b = rgb
    return f"#{int(clamp(r, 0, 255)):02X}{int(clamp(g, 0, 255)):02X}{int(clamp(b, 0, 255)):02X}"


def mix(c1: str, c2: str, t: float) -> str:
    t = clamp(t)
    a = to_rgb(c1)
    b = to_rgb(c2)
    return to_hex((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t))


def scale(color: str, factor: float) -> str:
    r, g, b = to_rgb(color)
    return to_hex((r * factor, g * factor, b * factor))


def luminance(color: str) -> float:
    def ch(v: int) -> float:
        x = v / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = to_rgb(color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(c1: str, c2: str) -> float:
    l1 = luminance(c1)
    l2 = luminance(c2)
    lo, hi = (l1, l2) if l1 < l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def contrast_text(background: str) -> str:
    return "#FFFFFF" if contrast_ratio("#FFFFFF", background) >= contrast_ratio("#121212", background) else "#121212"


def with_contrast(color: str, background: str, minimum: float = 3.0) -> str:
    if contrast_ratio(color, background) >= minimum:
        return color
    target = "#FFFFFF" if contrast_ratio("#FFFFFF", background) >= contrast_ratio("#000000", background) else "#000000"
    for i in range(1, 21):
        cur = mix(color, target, i / 20)
        if contrast_ratio(cur, background) >= minimum:
            return cur
    return target


def valid_hex(value: str) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if not s.startswith("#"):
        s = "#" + s
    if len(s) == 4:
        s = "#" + "".join(ch * 2 for ch in s[1:])
    if len(s) != 7:
        return None
    try:
        int(s[1:], 16)
    except ValueError:
        return None
    return s.upper()


def resolve_asset(path: str) -> str:
    p = str(path or "").strip()
    if not p:
        return ""
    try:
        pp = Path(p)
        if not pp.is_absolute():
            pp = (BASE_DIR / pp).resolve()
        return str(pp) if pp.exists() else ""
    except Exception:
        return ""


@dataclass
class Palette:
    theme_id: str
    theme_name: str
    is_light: bool
    has_bg: bool
    bg: str
    page_bg: str
    sidebar_bg: str
    card: str
    card_hover: str
    elevated: str
    elevated_hover: str
    player_bg: str
    border: str
    border_strong: str
    input_bg: str
    text: str
    text_muted: str
    text_faint: str
    accent: str
    on_accent: str
    accent_hover: str
    accent_text: str
    accent_sidebar_text: str
    accent_soft: str
    accent_soft_hover: str
    seek_track: str
    danger: str
    danger_soft: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    chip_bg: str
    chip_text: str
    sidebar_hover: str
    player_hover: str
    scrollbar: str


def build_palette(config: dict[str, Any], ambient: str | None = None) -> Palette:
    theme_id = str(config.get("theme") or "midnight")
    theme = THEMES.get(theme_id, THEMES["midnight"])
    accent = valid_hex(str(config.get("accent") or "#1DB954")) or "#1DB954"
    bg_conf = config.get("background") or {}
    bg_path = str(bg_conf.get("path") or "")
    has_bg = bool(resolve_asset(bg_path))
    try:
        dim = max(0, min(90, int(bg_conf.get("dim", 55))))
    except Exception:
        dim = 55
    try:
        transp = max(0, min(80, int(bg_conf.get("card_transparency", 0))))
    except Exception:
        transp = 0

    is_light = bool(theme.get("is_light", False))
    bg = str(theme.get("bg", "#121212"))
    sidebar_bg = str(theme.get("sidebar", "#0B0B0B"))
    card = str(theme.get("card", "#181818"))
    card_hover = str(theme.get("card_hover", "#242424"))
    elevated = str(theme.get("elevated", "#202020"))
    elevated_hover = str(theme.get("elevated_hover", "#2A2A2A"))
    player_bg = str(theme.get("player", "#0A0A0A"))
    border = str(theme.get("border", "#2A2A2A"))
    text = str(theme.get("text", "#FFFFFF"))
    muted = str(theme.get("muted", "#A7A7A7"))
    faint = str(theme.get("faint", "#747474"))
    input_bg = str(theme.get("input", "#1E1E1E"))

    if ambient and valid_hex(ambient):
        tint = ambient
        strength = 0.06 if not is_light else 0.04
        bg = mix(bg, tint, strength)
        sidebar_bg = mix(sidebar_bg, tint, strength)
        card = mix(card, tint, strength * 0.8)
        elevated = mix(elevated, tint, strength * 0.8)
        player_bg = mix(player_bg, tint, strength)

    page_bg = bg
    if has_bg:
        overlay_target = "#000000"
        factor = dim / 100.0
        page_bg = mix(bg, overlay_target, factor * 0.25)
        card = mix(card, overlay_target, factor * 0.15)
        elevated = mix(elevated, overlay_target, factor * 0.10)
        player_bg = mix(player_bg, overlay_target, factor * 0.20)
        t = transp / 100.0
        card = mix(card, page_bg, t * 0.35)
        elevated = mix(elevated, page_bg, t * 0.25)

    border_strong = mix(border, text, 0.18 if not is_light else 0.10)
    on_accent = contrast_text(accent)
    accent_hover = mix(accent, "#FFFFFF" if not is_light else "#000000", 0.12)
    accent_text = with_contrast(accent, card, 3.0)
    accent_sidebar_text = with_contrast(accent, sidebar_bg, 3.0)
    accent_soft = mix(accent, card, 0.82 if not is_light else 0.88)
    accent_soft_hover = mix(accent, card, 0.74 if not is_light else 0.82)
    seek_track = mix(border, text, 0.10) if not is_light else mix(border, "#000000", 0.05)
    danger = DANGER
    danger_soft = mix(DANGER, card, 0.84)
    success = SUCCESS
    success_soft = mix(SUCCESS, card, 0.84)
    warning = WARNING
    warning_soft = mix(WARNING, card, 0.84)
    chip_bg = mix(elevated, card, 0.4)
    chip_text = muted
    sidebar_hover = mix(sidebar_bg, text, 0.08 if not is_light else 0.05)
    player_hover = mix(player_bg, text, 0.08 if not is_light else 0.05)
    scrollbar = mix(border, text, 0.15)

    return Palette(
        theme_id=theme_id,
        theme_name=str(theme.get("name", theme_id)),
        is_light=is_light,
        has_bg=has_bg,
        bg=bg,
        page_bg=page_bg,
        sidebar_bg=sidebar_bg,
        card=card,
        card_hover=card_hover,
        elevated=elevated,
        elevated_hover=elevated_hover,
        player_bg=player_bg,
        border=border,
        border_strong=border_strong,
        input_bg=input_bg,
        text=text,
        text_muted=muted,
        text_faint=faint,
        accent=accent,
        on_accent=on_accent,
        accent_hover=accent_hover,
        accent_text=accent_text,
        accent_sidebar_text=accent_sidebar_text,
        accent_soft=accent_soft,
        accent_soft_hover=accent_soft_hover,
        seek_track=seek_track,
        danger=danger,
        danger_soft=danger_soft,
        success=success,
        success_soft=success_soft,
        warning=warning,
        warning_soft=warning_soft,
        chip_bg=chip_bg,
        chip_text=chip_text,
        sidebar_hover=sidebar_hover,
        player_hover=player_hover,
        scrollbar=scrollbar,
    )


def theme_patch(name: str) -> dict[str, Any]:
    return dict(THEMES.get(name, THEMES["midnight"]))
