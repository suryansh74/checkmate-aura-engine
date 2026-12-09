"""Renderer A: Pillow draws every frame, raw RGB is piped into ffmpeg."""

import io
import math
import subprocess
import time

import cairosvg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import scene as S

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
_fonts: dict[int, ImageFont.FreeTypeFont] = {}


def font(size: int):
    size = max(8, int(round(size / 2) * 2))
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(FONT, size)
    return _fonts[size]


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def clamp01(x):
    return max(0.0, min(1.0, x))


def build_static(sc: dict):
    W, H, SQ, BX, BY = sc["w"], sc["h"], sc["sq"], sc["bx"], sc["by"]
    th = sc["theme"]
    top, bot = hex_rgb(th["bg1"]), hex_rgb(th["bg2"])
    grad = Image.new("RGB", (1, H))
    grad.putdata([tuple(int(top[c] + (bot[c] - top[c]) * y / (H - 1)) for c in range(3)) for y in range(H)])
    bg = grad.resize((W, H)).convert("RGBA")
    shadow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shadow).rectangle([BX - 6, BY + 8, BX + SQ * 8 + 6, BY + SQ * 8 + 22], fill=150)
    bg.alpha_composite(Image.merge("RGBA", (Image.new("L", (W, H), 0),) * 3 + (shadow.filter(ImageFilter.GaussianBlur(18)),)))
    d = ImageDraw.Draw(bg)
    light, dark = hex_rgb(th["light"]), hex_rgb(th["dark"])
    for f in range(8):
        for r in range(8):
            x, y = sc["square_xy"][chr(97 + f) + str(r + 1)]
            d.rectangle([x, y, x + SQ - 1, y + SQ - 1], fill=dark if (f + r) % 2 == 0 else light)
    pieces = {}
    for sym in "KQRBNPkqrbnp":
        png = cairosvg.svg2png(bytestring=S.piece_svg(sym).encode(), output_width=SQ, output_height=SQ)
        pieces[sym] = Image.open(io.BytesIO(png)).convert("RGBA")
    return bg, pieces


def render_frame(sc: dict, t: float, bg: Image.Image, pieces: dict) -> Image.Image:
    W, H, SQ = sc["w"], sc["h"], sc["sq"]
    sqxy = sc["square_xy"]
    world = bg.copy()
    # last-move highlight (fades in)
    cur = None
    for m in sc["moves"]:
        if t >= m["t"]:
            cur = m
    if cur:
        a = clamp01((t - cur["t"]) / 0.15)
        tile = Image.new("RGBA", (SQ, SQ), tuple(sc["theme"]["hl"]) + (int(150 * a),))
        for sq in (cur["from"], cur["to"]):
            world.alpha_composite(tile, tuple(map(int, sqxy[sq])))
    # pieces
    for p in sc["pieces"]:
        x, y, vis, sym = S.piece_xy(p, t, sqxy)
        if vis:
            world.alpha_composite(pieces[sym], (int(round(x)), int(round(y))))
    # badge pop on the destination of the latest move
    if cur and cur["cls"] in sc["cls_colors"]:
        u = (t - cur["t"] - cur["dur"]) / 0.30
        if u >= 0:
            s = S.ease_out_back(clamp01(u))
            r = max(1, int(30 * s))
            x, y = sqxy[cur["to"]]
            cx, cy = int(x + SQ - 20), int(y + 20)
            box = Image.new("RGBA", (r * 2 + 8, r * 2 + 8), (0, 0, 0, 0))
            bd = ImageDraw.Draw(box)
            bd.ellipse([2, 2, r * 2 + 5, r * 2 + 5], fill=hex_rgb(sc["cls_colors"][cur["cls"]]) + (255,), outline=(255, 255, 255, 255), width=3)
            txt = sc["cls_text"][cur["cls"]]
            f = font(int(r * (0.95 if len(txt) == 1 else 0.8)))
            bd.text((r + 4, r + 4), txt, font=f, fill=(255, 255, 255, 255), anchor="mm")
            world.alpha_composite(box, (cx - r - 4, cy - r - 4))
    # expanding ring on the brilliant move
    rg = sc["ring"]
    u = (t - rg["t"]) / rg["dur"]
    if 0 <= u <= 1:
        x, y = sqxy[rg["sq"]]
        cx, cy = x + SQ / 2, y + SQ / 2
        rad = SQ * (0.4 + 1.9 * S.ease_out_cubic(u))
        size = int(rad * 2 + 20)
        box = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(box).ellipse([10, 10, size - 10, size - 10], outline=tuple(rg["color"]) + (int(255 * (1 - u)),), width=10)
        world.alpha_composite(box, (int(cx - size / 2), int(cy - size / 2)))
    # camera zoom around the focus square
    c = sc["camera"]
    z = 1.0
    if c["t0"] <= t <= c["t1"] + c["t_out"]:
        if t < c["t0"] + c["t_in"]:
            z = 1 + (c["zoom"] - 1) * S.ease_out_cubic((t - c["t0"]) / c["t_in"])
        elif t <= c["t1"]:
            z = c["zoom"]
        else:
            z = c["zoom"] - (c["zoom"] - 1) * S.ease_out_cubic((t - c["t1"]) / c["t_out"])
    if z > 1.001:
        fx, fy = sqxy[c["focus"]]
        fx, fy = fx + SQ / 2, fy + SQ / 2
        cw, ch = W / z, H / z
        x0 = min(max(fx - (fx / W) * cw, 0), W - cw)
        y0 = min(max(fy - (fy / H) * ch, 0), H - ch)
        world = world.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.BILINEAR)
    # flashes
    for fl in sc["flashes"]:
        u = (t - fl["t"]) / fl["dur"]
        if 0 <= u <= 1:
            a = int(255 * fl["strength"] * (1 - u) ** 2)
            world.alpha_composite(Image.new("RGBA", (W, H), tuple(fl["color"]) + (a,)))
    # captions (not zoomed)
    d = ImageDraw.Draw(world)
    for cap in sc["captions"]:
        if cap["t0"] <= t <= cap["t1"]:
            ain = clamp01((t - cap["t0"]) / 0.2)
            aout = clamp01((cap["t1"] - t) / 0.15)
            s = 0.75 + 0.25 * S.ease_out_back(ain)
            col = hex_rgb(cap.get("color", "#ffffff"))
            a = int(255 * min(ain * 1.5, aout))
            size = int(cap["size"] * s)
            lines = cap.get("lines") or [cap["text"]]
            lh = size * 1.12
            layer = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            for i, line in enumerate(lines):
                ld.text((W // 2, 150 + (i - (len(lines) - 1) / 2) * lh), line, font=font(size), fill=col + (a,), anchor="mm",
                        stroke_width=max(4, size // 14), stroke_fill=(0, 0, 0, a))
            world.alpha_composite(layer, (0, 230))
    d.text((W // 2, sc["h"] - 150), sc["footer"], font=font(40), fill=(255, 255, 255, 190), anchor="mm")
    return world.convert("RGB")


def render(sc: dict, audio_path: str, out_path: str) -> dict:
    bg, pieces = build_static(sc)
    n = int(round(sc["duration"] * sc["fps"]))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{sc['w']}x{sc['h']}",
           "-r", str(sc["fps"]), "-i", "-", "-i", audio_path, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", out_path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    for i in range(n):
        p.stdin.write(render_frame(sc, i / sc["fps"], bg, pieces).tobytes())
    p.stdin.close()
    p.wait()
    return {"frames": n, "seconds": time.time() - t0}
