"""Art helpers for Sonora (icons, covers, banners, previews)."""
from __future__ import annotations

import functools
import hashlib
import math
import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .config import BASE_DIR, THUMB_DIR, is_cached, safe_id, thumb_path

# --------------------------- fonts
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    # Try Segoe UI on Windows
    candidates = []
    if bold:
        candidates += ["segoeuib.ttf", "SegoeUI-Bold.ttf", "arialbd.ttf"]
    else:
        candidates += ["segoeui.ttf", "SegoeUI.ttf", "arial.ttf"]
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:
            pass
        # try in Windows fonts dir
        try:
            p = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / name
            if p.exists():
                return ImageFont.truetype(str(p), size=size)
        except Exception:
            pass
    return ImageFont.load_default()


# --------------------------- color helpers
def _rgb(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = str(hex_color or "#888888").lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    try:
        r = int(h[0:2], 16); g = int(h[2:4], 16); b = int(h[4:6], 16)
    except Exception:
        r, g, b = 120, 120, 120
    return (r, g, b, alpha)


def _mix(c1: str, c2: str, t: float) -> str:
    def parse(x):
        h = x.lstrip("#"); 
        return tuple(int(h[i:i+2],16) for i in (0,2,4))
    a = parse(c1); b = parse(c2)
    t = max(0.0, min(1.0, t))
    v = tuple(int(a[i] + (b[i]-a[i])*t) for i in range(3))
    return f"#{v[0]:02X}{v[1]:02X}{v[2]:02X}"


def _luminance(hex_color: str) -> float:
    r,g,b = _rgb(hex_color)[:3]
    def ch(v): 
        x=v/255.0
        return x/12.92 if x <= 0.03928 else ((x+0.055)/1.055)**2.4
    return 0.2126*ch(r)+0.7152*ch(g)+0.0722*ch(b)


# --------------------------- app icon (new, matches reference)
@functools.lru_cache(maxsize=None)
def _render_app_icon(size: int) -> Image.Image:
    """Render app icon: light rounded tile with 5 black equalizer bars."""
    S = size
    ss = 2
    base = S * ss

    # tile geometry
    margin = int(S * 0.04)
    x0 = y0 = margin
    x1 = y1 = S - margin
    side = x1 - x0
    radius = int(side * 0.29)

    # canvas
    img = Image.new("RGBA", (base, base), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # shadow
    sh = Image.new("RGBA", (base, base), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    off = int(S * 0.01) * ss
    sd.rounded_rectangle([x0*ss, y0*ss+off, x1*ss, y1*ss+off], radius=radius*ss, fill=(8,14,10,70))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=S*0.012*ss))
    img.alpha_composite(sh)

    # tile background with subtle vertical gradient
    tile = Image.new("RGBA", (side*ss, side*ss), (0,0,0,0))
    td = ImageDraw.Draw(tile)
    top = (240, 243, 235, 255)
    bot = (224, 230, 220, 255)
    for yy in range(side*ss):
        t = yy / max(1, side*ss - 1)
        col = tuple(int(top[i] + (bot[i]-top[i])*t) for i in range(4))
        td.line([(0, yy), (side*ss, yy)], fill=col)
    # mask to rounded rect
    mask = Image.new("L", (side*ss, side*ss), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0,0,side*ss-1,side*ss-1], radius=radius*ss, fill=255)
    img.paste(tile, (x0*ss, y0*ss), mask)

    # sheen top/bottom
    sheen = Image.new("RGBA", (side*ss, side*ss), (0,0,0,0))
    sdd = ImageDraw.Draw(sheen)
    sdd.rounded_rectangle([0,0,side*ss-1, int(side*ss*0.45)], radius=radius*ss, fill=(255,255,255,28))
    img.alpha_composite(sheen, (x0*ss, y0*ss))

    # thin white rim
    rim = Image.new("RGBA", (base, base), (0,0,0,0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle([x0*ss, y0*ss, x1*ss-1, y1*ss-1], radius=radius*ss, outline=(255,255,255,90), width=max(1, ss))
    img.alpha_composite(rim)

    # 5 equalizer bars
    bar_w = side * 0.087
    centers = [0.26, 0.40, 0.54, 0.68, 0.82]
    heights = [0.159, 0.425, 0.270, 0.511, 0.197]
    for cx, fh in zip(centers, heights):
        bw = bar_w
        bh = side * fh
        bx0 = x0 + side*cx - bw/2
        by0 = y0 + side*0.5 - bh/2
        bx1 = bx0 + bw
        by1 = by0 + bh
        r = bw * 0.45
        draw.rounded_rectangle([bx0*ss, by0*ss, bx1*ss, by1*ss], radius=r*ss, fill=(8,11,12,255))

    return img.resize((S, S), Image.LANCZOS)


@functools.lru_cache(maxsize=None)
def make_app_icon(size: int = 512) -> Image.Image:
    return _render_app_icon(size).copy()


def make_logo(accent: str | None = None, size: int = 38) -> Image.Image:
    # logo uses the same icon mark
    return make_app_icon(size)

# --------------------------- covers / thumbnails

def make_thumb_from_bytes(data: bytes, w: int, h: int) -> Image.Image:
    """Decode image bytes and return a fitted RGBA thumbnail."""
    import io
    img = Image.open(io.BytesIO(data))
    img.load()
    img = img.convert("RGBA")
    img = ImageOps.fit(img, (int(w), int(h)), Image.LANCZOS, centering=(0.5, 0.5))
    return img


def _open_image_safe(path: str | Path) -> Image.Image | None:
    try:
        p = Path(path)
        if not p.exists():
            return None
        img = Image.open(p)
        img.load()
        return img.convert("RGBA")
    except Exception:
        return None


def _thumb_for_track(track: dict[str, Any]) -> Image.Image | None:
    tid = str(track.get("id") or "")
    if not tid:
        return None
    p = thumb_path(tid)
    return _open_image_safe(p)


def make_cover(track: dict[str, Any], size: int = 56) -> Image.Image:
    """Square cover image for a track (uses cached thumb or gradient placeholder)."""
    tid = str((track or {}).get("id") or "")
    title = str((track or {}).get("title") or "")
    img = _thumb_for_track(track or {})
    if img is not None:
        # center crop to square
        img = ImageOps.fit(img, (size, size), Image.LANCZOS, centering=(0.5, 0.5))
        # rounded corners
        mask = Image.new("L", (size, size), 0)
        d = ImageDraw.Draw(mask)
        d.rounded_rectangle([0,0,size-1,size-1], radius=max(6, size//6), fill=255)
        out = Image.new("RGBA", (size, size), (0,0,0,0))
        out.paste(img, (0,0), mask)
        return out
    # placeholder
    h = int(hashlib.md5((tid or title).encode("utf-8", "ignore")).hexdigest()[:6], 16)
    hue = h % 360
    # simple gradient based on hash
    c1 = _hsl_to_rgb(hue, 0.35, 0.28)
    c2 = _hsl_to_rgb((hue + 40) % 360, 0.45, 0.18)
    out = Image.new("RGBA", (size, size), (0,0,0,0))
    d = ImageDraw.Draw(out)
    for y in range(size):
        t = y / max(1, size-1)
        col = tuple(int(c1[i] + (c2[i]-c1[i])*t) for i in range(3)) + (255,)
        d.line([(0,y),(size,y)], fill=col)
    # mask
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0,0,size-1,size-1], radius=max(6, size//6), fill=255)
    out.putalpha(mask)
    # note glyph
    dd = ImageDraw.Draw(out)
    note_col = (255,255,255,180)
    # simple music note
    cx = size*0.52; cy = size*0.55; r = size*0.14
    dd.ellipse([cx-r, cy-r*0.8, cx+r, cy+r*0.8], fill=note_col)
    dd.rectangle([cx+r-r*0.25, cy-r*1.9, cx+r, cy], fill=note_col)
    return out


def _hsl_to_rgb(h: float, s: float, l: float) -> tuple[int,int,int]:
    h = h % 360 / 360.0
    def hue2rgb(p, q, t):
        if t < 0: t += 1
        if t > 1: t -= 1
        if t < 1/6: return p + (q-p)*6*t
        if t < 1/2: return q
        if t < 2/3: return p + (q-p)*(2/3-t)*6
        return p
    if s == 0:
        r=g=b=l
    else:
        q = l*(1+s) if l < 0.5 else l+s-l*s
        p = 2*l-q
        r = hue2rgb(p,q,h+1/3); g=hue2rgb(p,q,h); b=hue2rgb(p,q,h-1/3)
    return (int(r*255), int(g*255), int(b*255))


def make_video_thumb(item: dict[str, Any], w: int, h: int, palette: Any = None) -> Image.Image:
    """Thumbnail for search results (16:9-ish)."""
    track = dict(item or {})
    tid = str(track.get("id") or "")
    img = _thumb_for_track(track)
    out = Image.new("RGBA", (w, h), (0,0,0,0))
    if img is not None:
        img = ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.5))
    else:
        # placeholder
        hue = int(hashlib.md5((tid or str(track.get('title',''))).encode('utf-8','ignore')).hexdigest()[:4], 16) % 360
        c1 = _hsl_to_rgb(hue, 0.25, 0.22)
        c2 = _hsl_to_rgb((hue+30)%360, 0.35, 0.12)
        img = Image.new("RGBA", (w, h), c2+(255,))
        d = ImageDraw.Draw(img)
        for y in range(h):
            t = y/max(1,h-1)
            col = tuple(int(c1[i]+(c2[i]-c1[i])*t) for i in range(3))+(255,)
            d.line([(0,y),(w,y)], fill=col)
        # play triangle
        d.polygon([(w*0.45,h*0.35),(w*0.60,h*0.5),(w*0.45,h*0.65)], fill=(255,255,255,170))
    # rounded mask
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0,0,w-1,h-1], radius=10, fill=255)
    out.paste(img.convert("RGBA"), (0,0), mask)

    # duration label
    dur_text = str(item.get("duration_text") or "")
    if dur_text:
        dd = ImageDraw.Draw(out)
        font = _font(max(10, h//7), bold=True)
        bbox = dd.textbbox((0,0), dur_text, font=font)
        tw = bbox[2]-bbox[0]; th = bbox[3]-bbox[1]
        pad_x, pad_y = 6, 3
        x1 = w - 8; y1 = h - 6
        x0 = x1 - tw - pad_x*2; y0 = y1 - th - pad_y*2
        dd.rounded_rectangle([x0,y0,x1,y1], radius=5, fill=(0,0,0,160))
        dd.text((x0+pad_x, y0+pad_y-1), dur_text, font=font, fill=(255,255,255,235))
    return out


# --------------------------- banner / empty / avatar / previews

def ambient_color(image_path: str) -> str | None:
    img = _open_image_safe(image_path)
    if img is None:
        return None
    small = img.resize((16, 16), Image.LANCZOS).convert("RGB")
    pixels = list(small.getdata())
    if not pixels:
        return None
    r = sum(p[0] for p in pixels) / len(pixels)
    g = sum(p[1] for p in pixels) / len(pixels)
    b = sum(p[2] for p in pixels) / len(pixels)
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


def make_banner_with_dim(p: Any, bg_path: str | None, width: int, height: int, eyebrow: str, title: str, subtitle: str,
                         dim: float, transparency: float, right_reserved: int = 0) -> Image.Image:
    w, h = max(200, int(width)), max(120, int(height))
    base = Image.new("RGBA", (w, h), _rgb(p.page_bg))
    bg = _open_image_safe(bg_path) if bg_path else None
    if bg is not None:
        bg = ImageOps.fit(bg, (w, h), Image.LANCZOS, centering=(0.5,0.4))
        base.alpha_composite(bg, (0,0))
        # dim overlay
        d = max(0.0, min(1.0, float(dim)))
        overlay = Image.new("RGBA", (w, h), (0,0,0,int(255 * d * 0.75)))
        base.alpha_composite(overlay)
        # subtle accent glow
        glow = Image.new("RGBA", (w, h), (0,0,0,0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([-w*0.1, -h*0.3, w*0.6, h*1.1], fill=_rgb(p.accent, 35))
        base.alpha_composite(glow)
    else:
        # gradient banner
        c1 = _rgb(p.page_bg)
        c2 = _rgb(_mix(p.page_bg, p.accent, 0.18))
        d = ImageDraw.Draw(base)
        for y in range(h):
            t = y/max(1,h-1)
            col = tuple(int(c1[i] + (c2[i]-c1[i])*t) for i in range(4))
            d.line([(0,y),(w,y)], fill=col)
        # decorative circles
        gd = ImageDraw.Draw(base)
        gd.ellipse([w*0.55, -h*0.2, w*1.05, h*0.9], outline=_rgb(p.border, 120), width=2)
        gd.ellipse([w*0.62, -h*0.05, w*0.98, h*0.75], outline=_rgb(p.accent, 70), width=2)

    # text
    draw = ImageDraw.Draw(base)
    pad = 32
    max_text_w = w - pad*2 - max(0, int(right_reserved))
    ey_font = _font(12, bold=True)
    t_font = _font(40, bold=True)
    s_font = _font(14, bold=False)
    # eyebrow
    draw.text((pad, 34), (eyebrow or "").upper(), font=ey_font, fill=_rgb(p.accent_text, 240))
    # title
    title = str(title or "")
    draw.text((pad, 62), title, font=t_font, fill=_rgb(p.text, 245))
    # subtitle (wrap)
    subtitle = str(subtitle or "")
    lines = _wrap_text(draw, subtitle, s_font, max_text_w)
    y = 122
    for line in lines[:2]:
        draw.text((pad, y), line, font=s_font, fill=_rgb(p.text_muted, 235))
        y += 24
    # bottom fade into page
    fade_h = 28
    for i in range(fade_h):
        a = int(255 * (i / max(1, fade_h-1)) * 0.55)
        draw.line([(0, h-fade_h+i), (w, h-fade_h+i)], fill=_rgb(p.page_bg, a))
    return base.convert("RGBA")


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> list[str]:
    words = str(text or "").split()
    if not words:
        return []
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        bbox = draw.textbbox((0,0), test, font=font)
        if bbox[2]-bbox[0] <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def make_empty_art(kind: str, palette: Any, size: int = 160) -> Image.Image:
    s = size
    img = Image.new("RGBA", (s, s), (0,0,0,0))
    d = ImageDraw.Draw(img)
    p = palette
    # background circle
    d.ellipse([s*0.08, s*0.08, s*0.92, s*0.92], fill=_rgb(p.elevated, 255), outline=_rgb(p.border, 255), width=2)
    d.ellipse([s*0.18, s*0.18, s*0.82, s*0.82], fill=_rgb(p.card, 255), outline=_rgb(p.border, 120), width=2)
    if kind == "search":
        # magnifier
        d.ellipse([s*0.34, s*0.30, s*0.62, s*0.58], outline=_rgb(p.accent, 255), width=4)
        d.line([(s*0.58,s*0.54),(s*0.72,s*0.70)], fill=_rgb(p.accent, 255), width=4)
    else:
        # music note
        d.ellipse([s*0.38, s*0.56, s*0.54, s*0.70], fill=_rgb(p.accent, 255))
        d.rectangle([s*0.52, s*0.30, s*0.56, s*0.62], fill=_rgb(p.accent, 255))
        d.ellipse([s*0.58, s*0.50, s*0.74, s*0.64], fill=_rgb(p.accent, 220))
        d.rectangle([s*0.72, s*0.26, s*0.76, s*0.56], fill=_rgb(p.accent, 220))
        d.line([(s*0.54,s*0.30),(s*0.76,s*0.24)], fill=_rgb(p.accent,255), width=4)
    return img


def make_avatar(preset: int, nickname: str, avatar_path: str, size: int = 104, ring: str | None = None) -> Image.Image:
    s = size
    img = Image.new("RGBA", (s, s), (0,0,0,0))
    # try custom avatar
    custom = _open_image_safe(avatar_path) if avatar_path else None
    if custom is not None:
        custom = ImageOps.fit(custom, (s-8, s-8), Image.LANCZOS, centering=(0.5,0.4))
        mask = Image.new("L", (s-8, s-8), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse([0,0,s-9,s-9], fill=255)
        img.paste(custom, (4,4), mask)
    else:
        # preset gradient
        presets = [
            ("#FF6B6B", "#845EF7"),
            ("#4DABF7", "#1DB954"),
            ("#FFA94D", "#F06595"),
            ("#63E6BE", "#339AF0"),
            ("#9775FA", "#4DABF7"),
            ("#74C0FC", "#845EF7"),
        ]
        c1, c2 = presets[preset % len(presets)]
        bg = Image.new("RGBA", (s-8, s-8), (0,0,0,0))
        bd = ImageDraw.Draw(bg)
        for y in range(s-8):
            t = y/max(1,s-9)
            col = _rgb(_mix(c1,c2,t))
            bd.line([(0,y),(s-8,y)], fill=col)
        mask = Image.new("L", (s-8, s-8), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse([0,0,s-9,s-9], fill=255)
        img.paste(bg,(4,4),mask)
        # initial
        initial = (nickname or "M").strip()[:1].upper() or "M"
        dd = ImageDraw.Draw(img)
        font = _font(max(18, int(s*0.36)), bold=True)
        bbox = dd.textbbox((0,0), initial, font=font)
        tw, th = bbox[2]-bbox[0], bbox[3]-bbox[1]
        dd.text(((s-tw)/2, (s-th)/2 - 2), initial, font=font, fill=(255,255,255,240))
    # ring
    d = ImageDraw.Draw(img)
    ring_col = ring or "#3A3A3A"
    d.ellipse([2,2,s-3,s-3], outline=_rgb(ring_col, 255), width=3)
    return img


def make_theme_preview(theme_id: str, accent: str, w: int, h: int) -> Image.Image:
    # simple preview card
    t = THEMES_FALLBACK.get(theme_id, THEMES_FALLBACK["midnight"])
    img = Image.new("RGBA", (w, h), _rgb(t["bg"]))
    d = ImageDraw.Draw(img)
    # sidebar
    d.rectangle([0,0,int(w*0.28),h], fill=_rgb(t["sidebar"]))
    # top bar
    d.rectangle([int(w*0.28),0,w,int(h*0.22)], fill=_rgb(t["card"]))
    # content blocks
    bx = int(w*0.33)
    by = int(h*0.32)
    d.rounded_rectangle([bx,by,w-12,int(h*0.56)], radius=6, fill=_rgb(t["card"]))
    d.rounded_rectangle([bx,int(h*0.62),w-12,int(h*0.86)], radius=6, fill=_rgb(t["card"]))
    # accent button
    d.rounded_rectangle([w-70,int(h*0.30),w-12,int(h*0.48)], radius=6, fill=_rgb(accent))
    # player
    d.rectangle([0,int(h*0.82),w,h], fill=_rgb(t["player"]))
    d.rounded_rectangle([int(w*0.35),int(h*0.88),int(w*0.78),int(h*0.93)], radius=3, fill=_rgb(t["border"]))
    d.rounded_rectangle([int(w*0.35),int(h*0.88),int(w*0.55),int(h*0.93)], radius=3, fill=_rgb(accent))
    # border
    d.rounded_rectangle([0,0,w-1,h-1], radius=10, outline=_rgb(t["border"]), width=1)
    # round mask
    mask = Image.new("L", (w,h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0,0,w-1,h-1], radius=10, fill=255)
    img.putalpha(mask)
    return img


THEMES_FALLBACK = {
    "midnight":  {"bg":"#121212","sidebar":"#0B0B0B","card":"#181818","player":"#0A0A0A","border":"#2A2A2A"},
    "graphite":  {"bg":"#17181B","sidebar":"#0F1012","card":"#1E2024","player":"#101113","border":"#30343A"},
    "ocean":     {"bg":"#0F1722","sidebar":"#09111A","card":"#162232","player":"#0B1420","border":"#29405A"},
    "aubergine": {"bg":"#17131A","sidebar":"#100C13","card":"#211A26","player":"#120E15","border":"#3A2E45"},
    "nord":      {"bg":"#1E2430","sidebar":"#181D27","card":"#262D3A","player":"#191F2A","border":"#3C475A"},
    "daylight":  {"bg":"#F5F5F3","sidebar":"#ECECEA","card":"#FFFFFF","player":"#F2F2F0","border":"#DADAD7"},
}


def make_swatch(hex_color: str, size: int = 34, selected: bool = False, ring_color: str = "#FFFFFF") -> Image.Image:
    s = size
    img = Image.new("RGBA", (s,s), (0,0,0,0))
    d = ImageDraw.Draw(img)
    pad = 4 if selected else 5
    d.ellipse([pad,pad,s-pad-1,s-pad-1], fill=_rgb(hex_color))
    if selected:
        d.ellipse([2,2,s-3,s-3], outline=_rgb(ring_color), width=2)
    return img


def make_mock_preview(palette: Any, bg_abs: str, dim: float, transparency: float, w: int = 420, h: int = 230) -> Image.Image:
    img = make_banner_with_dim(palette, bg_abs, w, h, "ПРЕВЬЮ", "Как выглядит плеер", "Фон, затемнение и прозрачность карточек", dim, transparency, 0)
    # overlay a fake mini card to show transparency
    d = ImageDraw.Draw(img)
    card_alpha = int(255 * (1.0 - max(0.0, min(0.8, float(transparency))) * 0.45))
    card_col = _rgb(palette.card, max(80, card_alpha))
    # draw on separate layer for alpha
    layer = Image.new("RGBA", (w,h), (0,0,0,0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle([24, h-86, w-24, h-20], radius=12, fill=card_col, outline=_rgb(palette.border, 200))
    # fake row
    ld.rounded_rectangle([36, h-74, 72, h-38], radius=8, fill=_rgb(palette.accent_soft, 220))
    ld.rounded_rectangle([84, h-68, w-170, h-58], radius=4, fill=_rgb(palette.text, 90))
    ld.rounded_rectangle([84, h-52, w-250, h-44], radius=4, fill=_rgb(palette.text_muted, 80))
    img.alpha_composite(layer)
    return img
