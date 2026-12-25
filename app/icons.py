from typing import Optional
import customtkinter as ctk


def make_icon(pen, name: str, size: int, color: str) -> "ctk.CTkImage":
    img = pen.draw(name, size, size)
    return ctk.CTkImage(img, size=(size, size))


def icon(app, name: str, size: int = 18, color: str | None = None) -> ctk.CTkImage:
    """Render an icon from app palette or given color."""
    col = color or getattr(getattr(app, "palette", None), "text", "#FFFFFF")
    pen = _Pen(1.0, None, stroke=col, fill=col)
    return make_icon(pen, name, size, col)


class _Pen:
    __slots__ = ("k", "d", "stroke", "fill")

    def __init__(self, k: float, d: object, stroke: str = "black", fill: Optional[str] = None) -> None:
        self.k = k
        self.d = d
        self.stroke = stroke
        self.fill = fill

    def p(self, x: float, y: float) -> tuple[float, float]:
        return (x * self.k, y * self.k)

    def pts(self, points) -> list[tuple[float, float]]:
        return [self.p(x, y) for x, y in points]

    def line(self, points, width: float | None = None, fill=None, caps: bool = True):
        w = max(1, round((width or 2.0) * self.k))
        pts = self.pts(points)
        col = fill or self.fill
        self.d.line(pts, fill=col, width=w, joint="curve")
        if caps:
            r = w / 2.0
            for x, y in (pts[0], pts[-1]):
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=col)

    def poly(self, points, fill=None, outline: bool = False):
        col = fill or self.fill
        pts = self.pts(points)
        self.d.polygon(pts, fill=col)

    def ellipse(self, box, outline=None, width=1, fill=None):
        x0, y0, x1, y1 = box
        p0 = self.p(x0, y0); p1 = self.p(x1, y1)
        self.d.ellipse([p0, p1], outline=outline or self.stroke, width=max(1, round(width*self.k)), fill=fill)

    def rect(self, box, fill=None, outline=None, width=1, radius=0):
        x0,y0,x1,y1 = box
        p0 = self.p(x0,y0); p1 = self.p(x1,y1)
        r = radius * self.k
        if r > 0:
            self.d.rounded_rectangle([p0,p1], radius=r, fill=fill, outline=outline, width=max(1, round(width*self.k)))
        else:
            self.d.rectangle([p0,p1], fill=fill, outline=outline, width=max(1, round(width*self.k)))

    def draw(self, name: str, w: int, h: int):
        from PIL import Image, ImageDraw
        S = 24  # design units
        canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        self.d = draw
        self.k = 1.0  # work in design units on 24x24 then scale
        col = self.fill

        def ln(pts, width=2.0, fill=None, caps=True):
            f = fill or col
            wdt = max(1, round(width))
            draw.line(pts, fill=f, width=wdt, joint="curve")
            if caps:
                r = wdt/2
                for x,y in (pts[0], pts[-1]):
                    draw.ellipse((x-r,y-r,x+r,y+r), fill=f)

        def pg(pts, fill=None):
            draw.polygon(pts, fill=fill or col)

        def el(box, outline=None, width=1.8, fill=None):
            draw.ellipse(box, outline=outline or col, width=max(1,round(width)), fill=fill)

        if name == "expand":
            ln([(5, 9), (5, 5), (9, 5)], 2.0)
            ln([(15, 5), (19, 5), (19, 9)], 2.0)
            ln([(5, 15), (5, 19), (9, 19)], 2.0)
            ln([(19, 15), (19, 19), (15, 19)], 2.0)
        elif name == "collapse":
            ln([(9, 5), (9, 9), (5, 9)], 2.0)
            ln([(15, 5), (15, 9), (19, 9)], 2.0)
            ln([(5, 15), (9, 15), (9, 19)], 2.0)
            ln([(19, 15), (15, 15), (15, 19)], 2.0)
        elif name == "chevron_left":
            ln([(15, 6), (9, 12), (15, 18)], 2.0)
        elif name == "chevron_right":
            ln([(9, 6), (15, 12), (9, 18)], 2.0)
        elif name == "chevron_up":
            ln([(6, 15), (12, 9), (18, 15)], 2.0)
        elif name == "chevron_down":
            ln([(6, 9), (12, 15), (18, 9)], 2.0)
        elif name == "lyrics":
            draw.rounded_rectangle((4, 4, 20, 20), radius=2.5, outline=col, width=1.8)
            ln([(8, 9), (16, 9)], 1.6)
            ln([(8, 12.5), (16, 12.5)], 1.6)
            ln([(8, 16), (13, 16)], 1.6)
        elif name == "lyrics_a":
            # крупная буква «A» — сразу понятно, что это текст песни
            ln([(6.2, 19.0), (12.0, 5.0), (17.8, 19.0)], 2.4)
            ln([(8.5, 14.0), (15.5, 14.0)], 2.2)
        elif name == "equalizer":
            # вертикальные ползунки эквалайзера
            for x in (6.0, 12.0, 18.0):
                ln([(x, 5.5), (x, 18.5)], 1.6, caps=False)
            for x, y in ((6.0, 9.0), (12.0, 15.0), (18.0, 7.5)):
                draw.ellipse((x - 2.3, y - 2.3, x + 2.3, y + 2.3), fill=col)
        elif name == "clock":
            el((4.5, 4.5, 19.5, 19.5), width=1.8)
            ln([(12, 7.5), (12, 12), (15.5, 14)], 1.8)
        elif name == "moon":
            from PIL import Image as _Image
            mask = _Image.new("L", (S, S), 0)
            md = ImageDraw.Draw(mask)
            md.ellipse((4.0, 3.5, 19.5, 19.0), fill=255)
            md.ellipse((9.5, 1.5, 22.5, 14.5), fill=0)
            canvas.paste(col, (0, 0), mask)
            draw.ellipse((16.6, 15.6, 18.8, 17.8), fill=col)
        elif name == "play":
            pg([(7,5),(19,12),(7,19)])
        elif name == "headphones":
            # наушники — короткое предпрослушивание
            ln([(5, 13), (5, 11), (7, 7), (12, 5), (17, 7), (19, 11), (19, 13)], 1.9, caps=False)
            draw.rounded_rectangle((3.6, 12, 7.4, 18.4), radius=1.8, fill=col)
            draw.rounded_rectangle((16.6, 12, 20.4, 18.4), radius=1.8, fill=col)
        elif name == "pause":
            draw.rounded_rectangle((6,5,10,19), radius=1.5, fill=col)
            draw.rounded_rectangle((14,5,18,19), radius=1.5, fill=col)
        elif name == "next":
            pg([(5,6),(14,12),(5,18)])
            draw.rounded_rectangle((15,6,18,18), radius=1, fill=col)
        elif name == "prev":
            draw.rounded_rectangle((6,6,9,18), radius=1, fill=col)
            pg([(19,6),(10,12),(19,18)])
        elif name == "shuffle":
            ln([(4,7),(8,7),(16,17),(20,17)], 1.8)
            ln([(16,7),(20,7)], 1.8); ln([(18,5),(20,7),(18,9)], 1.8)
            ln([(4,17),(8,17),(11,14)], 1.8)
            ln([(13,10),(16,7)], 1.8)
            ln([(18,15),(20,17),(18,19)], 1.8)
        elif name == "repeat" or name == "repeat_one":
            ln([(7,7),(17,7),(17,11)], 1.8)
            ln([(17,7),(15,5)], 1.6, caps=False); ln([(17,7),(15,9)], 1.6, caps=False)
            ln([(17,17),(7,17),(7,13)], 1.8)
            ln([(7,17),(9,15)], 1.6, caps=False); ln([(7,17),(9,19)], 1.6, caps=False)
            if name == "repeat_one":
                ln([(12,10),(12,15)], 1.8)
        elif name == "volume":
            pg([(4,9),(8,9),(12,5),(12,19),(8,15),(4,15)])
            ln([(15,9),(17,12),(15,15)], 1.7, caps=False)
            ln([(18,6),(21,12),(18,18)], 1.5, caps=False)
        elif name == "mute":
            pg([(4,9),(8,9),(12,5),(12,19),(8,15),(4,15)])
            ln([(15,9),(20,15)], 1.8); ln([(20,9),(15,15)], 1.8)
        elif name == "home":
            ln([(4, 11), (12, 4), (20, 11)], 1.9)
            ln([(6, 10), (6, 20), (18, 20), (18, 10)], 1.9, caps=False)
            draw.rounded_rectangle((10, 14, 14, 20), radius=1.2, outline=col, width=2)
        elif name == "music":
            el((5,14,11,19), width=1.8)
            el((13,12,19,17), width=1.8)
            ln([(11,16),(11,5),(19,3),(19,14)], 1.8, caps=False)
        elif name == "search":
            el((5,5,15,15), width=1.8)
            ln([(14,14),(20,20)], 2.0)
        elif name == "user":
            el((8,5,16,13), width=1.8)
            ln([(5,20),(5,17),(8,15),(16,15),(19,17),(19,20)], 1.8, caps=False)
        elif name == "palette":
            el((4,4,20,20), width=1.8)
            draw.ellipse((7,8,9.5,10.5), fill=col)
            draw.ellipse((11,6.5,13.5,9), fill=col)
            draw.ellipse((15,9,17.5,11.5), fill=col)
            draw.ellipse((13,14,16,17), fill=col)
        elif name == "check":
            ln([(5,12),(10,17),(19,7)], 2.2)
        elif name == "plus":
            ln([(12,5),(12,19)], 2.0); ln([(5,12),(19,12)], 2.0)
        elif name == "close":
            ln([(6,6),(18,18)], 2.0); ln([(18,6),(6,18)], 2.0)
        elif name == "trash":
            ln([(7,7),(17,7)], 1.8)
            ln([(10,5),(14,5)], 1.8)
            ln([(8,7),(9,19),(15,19),(16,7)], 1.8, caps=False)
        elif name == "dots":
            for cx in (7,12,17):
                draw.ellipse((cx-1.5,10.5,cx+1.5,13.5), fill=col)
        elif name == "image":
            draw.rounded_rectangle((4,5,20,19), radius=2, outline=col, width=1)
            draw.ellipse((7,8,10,11), fill=col)
            ln([(5,17),(10,12),(13,15),(16,10),(20,15)], 1.6, caps=False)
        elif name == "reset":
            ln([(7,7),(7,4),(10,7),(7,10),(7,7)], 1.5, caps=False)
            # simple arc-ish
            el((6,6,18,18), width=1.8)
            ln([(7,6),(4,6),(4,9)], 1.8)
        elif name == "sliders":
            for y in (7,12,17):
                ln([(4,y),(20,y)], 1.5)
            for (x,y) in [(8,7),(15,12),(10,17)]:
                draw.ellipse((x-2,y-2,x+2,y+2), fill=col, outline=col)
        elif name == "heart":
            draw.ellipse((4.2, 5.2, 12.2, 13.2), fill=col)
            draw.ellipse((11.8, 5.2, 19.8, 13.2), fill=col)
            draw.polygon([(4.9, 11.0), (19.1, 11.0), (12.0, 19.8)], fill=col)
        elif name == "heart_outline":
            ln([(12, 19.6), (5, 12.8), (5, 9.4), (7.4, 6.2), (10.1, 6.2), (12, 8.7),
                (13.9, 6.2), (16.6, 6.2), (19, 9.4), (19, 12.8), (12, 19.6)], 1.8)
        elif name == "playlist":
            ln([(4, 7), (14, 7)], 1.8)
            ln([(4, 12), (11, 12)], 1.8)
            ln([(4, 17), (8, 17)], 1.8)
            ln([(17, 7), (17, 16)], 1.8)
            draw.ellipse((13.4, 15.2, 17, 18.8), fill=col)
            ln([(17, 9.2), (20, 7.8)], 1.8, caps=False)
        elif name == "edit":
            ln([(5, 19), (6, 15), (16, 5), (19, 8), (9, 18), (5, 19)], 1.7, caps=False)
            ln([(14, 7), (17, 10)], 1.5, caps=False)
        elif name == "minus":
            ln([(5, 12), (19, 12)], 2.0)
        else:
            # fallback dot
            draw.ellipse((9,9,15,15), fill=col)

        return canvas.resize((w, h), Image.LANCZOS)
