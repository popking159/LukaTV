# -*- coding: utf-8 -*-
import math
import os
import struct
import zlib

from Components.config import config
from enigma import ePoint, eSize, eTimer, loadPNG  # type: ignore

THEME_CONFIG = {
    "cyan": {"hex": "#138FA5", "rgb": (19, 143, 165)},
    "orange": {"hex": "#FF5F1F", "rgb": (255, 95, 31)},
    "green": {"hex": "#39FF14", "rgb": (57, 255, 20)},
    "purple": {"hex": "#BC13FE", "rgb": (188, 19, 254)},
}

# Standard list item sizes used in LukaTV screens (FHD, WQHD, and HD)
STANDARD_SELECTION_SIZES = [
    (510, 50),    # Categories sidebar (Live, Movies, Series)
    (550, 50),    # Alternative categories
    (850, 50),    # Live simple channel list
    (1120, 120),  # Accounts selection, main menu simple
    (1125, 50),   # Hidden items list
    (1770, 60),   # Settings config list
    (1770, 120),  # Add account, Download manager
    # WQHD sizes (scaled by 4/3)
    (680, 67),
    (733, 67),
    (1133, 67),
    (1493, 160),
    (1500, 67),
    (2360, 80),
    (2360, 160),
    # HD sizes (scaled by 2/3)
    (340, 33),
    (367, 33),
    (567, 33),
    (747, 80),
    (750, 33),
    (1180, 40),
    (1180, 80),
]

_PNG_CACHE = {}


def get_skins_dir():
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "skins")


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_theme_rgb(theme=None):
    if not theme:
        theme = get_theme()
    if theme in THEME_CONFIG:
        return THEME_CONFIG[theme]["rgb"]
    # Fallback to cyan
    return (19, 143, 165)


def get_theme_hex(theme=None):
    if not theme:
        theme = get_theme()
    if theme in THEME_CONFIG:
        return THEME_CONFIG[theme]["hex"]
    return "#138FA5"


def get_bg_filename():
    return "bg_strip.png"


def encode_png(width, height, rows_rgba):
    """
    Encode an uncompressed / raw scanline array into a valid 32-bit RGBA PNG.
    Zero external dependencies: uses standard Python zlib and struct.
    """
    raw_scanlines = bytearray()
    for row in rows_rgba:
        raw_scanlines.append(0)  # Filter byte: None
        raw_scanlines.extend(row)

    compressed = zlib.compress(bytes(raw_scanlines), 6)

    def chunk(chunk_type, data):
        c = chunk_type + data
        crc = struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
        return struct.pack(">I", len(data)) + c + crc

    png = bytearray(b"\x89PNG\r\n\x1a\n")
    # IHDR: width(4), height(4), bit_depth(1=8), color_type(1=6 RGBA), comp(0), filter(0), interlace(0)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png.extend(chunk(b"IHDR", ihdr))
    png.extend(chunk(b"IDAT", compressed))
    png.extend(chunk(b"IEND", b""))
    return bytes(png)


def ensure_background(theme=None, force=False):
    """
    Generates a 1920x1080 background image with a colored accent strip at the top
    respecting the active skin color.
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    target_path = os.path.join(theme_dir, "bg_strip.png")
    if os.path.exists(target_path) and not force:
        return target_path

    r, g, b = get_theme_rgb(theme)
    w, h = 1920, 1080

    # Top accent strip (8px solid theme color)
    strip_row = bytes([r, g, b, 255]) * w
    # Glowing edge right beneath the strip
    glow1_row = bytes([r, g, b, 170]) * w
    glow2_row = bytes([r, g, b, 80]) * w
    glow3_row = bytes([r, g, b, 30]) * w

    # Deep dark modern TV UI background
    header_area_row = bytes([16, 21, 29, 255]) * w
    header_divider = bytes([28, 36, 48, 255]) * w
    bg_body_row = bytes([12, 16, 23, 255]) * w

    rows = []
    # Rows 0..7: Solid theme accent strip
    rows.extend([strip_row] * 8)
    # Rows 8..10: Soft glowing transition
    rows.append(glow1_row)
    rows.append(glow2_row)
    rows.append(glow3_row)
    # Rows 11..119: Subtle header area
    rows.extend([header_area_row] * 109)
    # Row 120: Header divider line
    rows.append(header_divider)
    # Rows 121..1079: Deep slate body background
    rows.extend([bg_body_row] * (h - 121))

    png_data = encode_png(w, h, rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png_data)
    except Exception as e:
        print(f"[LukaTV] Failed writing bg_strip.png: {e}")

    return target_path


def ensure_selection_pixmap(width, height, theme=None, force=False):
    """
    Generates a solid opaque selection pixmap matching exact list item dimensions with:
    - Left colored accent strip (6px) in solid theme color
    - Stroke border around (1px) in theme color
    - Solid dark background (alpha = 255) for crisp, readable text
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    base_name = f"sel{width}{height}.png"
    target_path = os.path.join(theme_dir, base_name)

    if not (os.path.exists(target_path) and not force):
        r, g, b = get_theme_rgb(theme)
        strip_w = 6

        # Solid opaque fill with rich theme tone (100% alpha)
        fill_r = int(20 + 0.10 * r)
        fill_g = int(24 + 0.10 * g)
        fill_b = int(34 + 0.10 * b)

        rows = []
        for y in range(height):
            row = bytearray()
            for x in range(width):
                if x < strip_w:
                    # Solid theme color accent bar
                    row.extend([r, g, b, 255])
                elif x == strip_w:
                    # Stroke edge next to strip
                    row.extend([r, g, b, 255])
                elif x == width - 1 or y == 0 or y == height - 1:
                    # Outer stroke border in skin color
                    row.extend([r, g, b, 255])
                else:
                    # Solid opaque dark background (alpha = 255)
                    row.extend([fill_r, fill_g, fill_b, 255])
            rows.append(row)

        png_data = encode_png(width, height, rows)
        try:
            with open(target_path, "wb") as f:
                f.write(png_data)
        except Exception as e:
            print(f"[LukaTV] Failed writing {base_name}: {e}")

    # Generate pulse animation frames (p0, p1, p2, p3) with solid backgrounds
    p2_path = os.path.join(theme_dir, f"sel{width}{height}_p2.png")
    if not os.path.exists(p2_path) or force:
        r, g, b = get_theme_rgb(theme)
        fill_r = int(20 + 0.10 * r)
        fill_g = int(24 + 0.10 * g)
        fill_b = int(34 + 0.10 * b)
        frames_config = [
            (5, [r, g, b, 255], (fill_r, fill_g, fill_b, 255)),
            (7, [r, g, b, 255], (min(255, fill_r + 8),
             min(255, fill_g + 8), min(255, fill_b + 8), 255)),
            (8, [r, g, b, 255], (min(255, fill_r + 14),
             min(255, fill_g + 14), min(255, fill_b + 14), 255)),
            (7, [r, g, b, 255], (min(255, fill_r + 8),
             min(255, fill_g + 8), min(255, fill_b + 8), 255)),
        ]
        for f_idx, (s_w, stroke_col, fill_rgba) in enumerate(frames_config):
            f_rows = []
            for y in range(height):
                row = bytearray()
                for x in range(width):
                    if x < s_w:
                        row.extend([r, g, b, 255])
                    elif x == s_w:
                        row.extend(stroke_col)
                    elif x == width - 1 or y == 0 or y == height - 1:
                        row.extend(stroke_col)
                    else:
                        row.extend(fill_rgba)
                f_rows.append(row)
            f_png = encode_png(width, height, f_rows)
            f_path = os.path.join(
                theme_dir, f"sel{width}{height}_p{f_idx}.png")
            try:
                with open(f_path, "wb") as f:
                    f.write(f_png)
            except Exception:
                pass

    return target_path


def ensure_card_background(theme=None, force=False):
    """
    Generates a modern 300x380 neutral dark card background:
    - Sleek dark slate border [42, 50, 68] with 6px rounded corners
    - Deep dark opaque body [20, 24, 34]
    - Neutral styling (no theme color stroke) so unhighlighted cards sit
      cleanly in the background, making the highlighted card stand out dramatically.
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    target_path = os.path.join(theme_dir, "card_bg.png")
    if os.path.exists(target_path) and not force:
        return target_path

    cw, ch = 300, 380

    card_rows = []
    for y in range(ch):
        row = bytearray()
        for x in range(cw):
            # 4 smooth rounded corners (radius 6)
            corner = False
            if x < 6 and y < 6:
                if (5 - x) ** 2 + (5 - y) ** 2 > 25:
                    corner = True
            elif x >= cw - 6 and y < 6:
                if (x - (cw - 6)) ** 2 + (5 - y) ** 2 > 25:
                    corner = True
            elif x < 6 and y >= ch - 6:
                if (5 - x) ** 2 + (y - (ch - 6)) ** 2 > 25:
                    corner = True
            elif x >= cw - 6 and y >= ch - 6:
                if (x - (cw - 6)) ** 2 + (y - (ch - 6)) ** 2 > 25:
                    corner = True

            if corner:
                row.extend([0, 0, 0, 0])
            elif x <= 1 or x >= cw - 2 or y <= 1 or y >= ch - 2:
                # Subtle neutral dark slate border
                row.extend([42, 50, 68, 255])
            else:
                # Solid dark card body
                row.extend([20, 24, 34, 255])
        card_rows.append(row)

    png_data = encode_png(cw, ch, card_rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png_data)
    except Exception as e:
        print(f"[LukaTV] Failed writing card_bg.png: {e}")

    return target_path


def _render_stylish_default_card_png(w, h, theme=None):
    """Render a sleek rounded dark-cinema gradient default card PNG at any size."""
    sx = w / 200.0
    sy = h / 296.0
    radius = max(6.0, 10.0 * min(sx, sy))
    bar_h = max(3, int(round(4 * sy)))
    glow_end = int(round(17 * sy))
    tr, tg, tb = get_theme_rgb(theme)

    cx_emb, cy_emb = w / 2.0, 40.0 * sy
    ring_r = 14.0 * min(sx, sy)
    tri_len = 9.0 * min(sx, sy)
    tri_off = 3.5 * min(sx, sy)
    div1_y0, div1_y1 = int(round(62 * sy)), int(round(63 * sy))
    div1_half = 26.0 * sx
    div2_y = int(round(244 * sy))
    div2_half = 20.0 * sx
    border_w = max(1.0, 1.35 * min(sx, sy))

    rows = []
    for y in range(h):
        t = y / float(max(1, h - 1))
        if t < 0.5:
            u = t * 2.0
            base_r = 24.0 + (16.0 - 24.0) * u
            base_g = 28.0 + (19.0 - 28.0) * u
            base_b = 42.0 + (29.0 - 42.0) * u
        else:
            u = (t - 0.5) * 2.0
            base_r = 16.0 + (10.0 - 16.0) * u
            base_g = 19.0 + (12.0 - 19.0) * u
            base_b = 29.0 + (18.0 - 29.0) * u

        bar_glow = 0.0
        if bar_h <= y <= glow_end:
            span = max(1.0, float(glow_end - bar_h + 1))
            bar_glow = (((glow_end + 1.0) - y) / span) ** 2 * 0.24

        border_tint = max(0.0, 1.0 - t * 1.8) * 0.40
        br_r = 44.0 * (1.0 - border_tint) + tr * border_tint
        br_g = 52.0 * (1.0 - border_tint) + tg * border_tint
        br_b = 74.0 * (1.0 - border_tint) + tb * border_tint

        row = bytearray()
        for x in range(w):
            dx_c = 0.0
            dy_c = 0.0
            if x < radius:
                dx_c = radius - 0.5 - x
            elif x >= w - radius:
                dx_c = x - (w - radius - 0.5)
            if y < radius:
                dy_c = radius - 0.5 - y
            elif y >= h - radius:
                dy_c = y - (h - radius - 0.5)

            corner_dist = math.hypot(dx_c, dy_c) if (dx_c > 0.0 and dy_c > 0.0) else 0.0
            if corner_dist > radius + 0.5:
                row.extend((0, 0, 0, 0))
                continue

            alpha = 255
            if corner_dist > radius - 0.5:
                alpha = int(max(0.0, min(1.0, radius + 0.5 - corner_dist)) * 255)

            if y < bar_h:
                row.extend((tr, tg, tb, alpha))
                continue

            is_border = (
                x == 0 or x == w - 1 or y == h - 1
                or (corner_dist > 0.0 and corner_dist >= radius - border_w)
            )
            if is_border:
                row.extend((int(br_r), int(br_g), int(br_b), alpha))
                continue

            dist_emb = math.hypot((x - cx_emb) * 0.9 / sx, (y - cy_emb) * 0.72 / sy)
            radial = max(0.0, 1.0 - dist_emb / 128.0)
            radial = (radial * radial) * 0.14
            mix = min(0.38, bar_glow + radial)

            pr = base_r * (1.0 - mix) + tr * mix
            pg = base_g * (1.0 - mix) + tg * mix
            pb = base_b * (1.0 - mix) + tb * mix

            ed = math.hypot(x - cx_emb, y - cy_emb)
            ring_thick = max(1.4, 1.6 * min(sx, sy))
            if ring_r - ring_thick <= ed <= ring_r + 0.4:
                ra = max(0.0, min(1.0, 1.0 - abs(ed - (ring_r - ring_thick * 0.4)) / (ring_thick * 0.7))) * 0.42
                pr = pr * (1.0 - ra) + tr * ra
                pg = pg * (1.0 - ra) + tg * ra
                pb = pb * (1.0 - ra) + tb * ra
            elif ed < ring_r - ring_thick:
                pr *= 0.84
                pg *= 0.84
                pb *= 0.84
                tx = x - (cx_emb - tri_off)
                ty = abs(y - cy_emb)
                if 0.0 <= tx <= tri_len and ty <= (tri_len - tx) * 0.62:
                    pa = 0.40
                    pr = pr * (1.0 - pa) + tr * pa
                    pg = pg * (1.0 - pa) + tg * pa
                    pb = pb * (1.0 - pa) + tb * pa

            if div1_y0 <= y <= div1_y1 and abs(x - cx_emb) <= div1_half:
                df = 1.0 - abs(x - cx_emb) / max(1.0, div1_half)
                da = max(0.0, df) * 0.58
                pr = pr * (1.0 - da) + tr * da
                pg = pg * (1.0 - da) + tg * da
                pb = pb * (1.0 - da) + tb * da

            if y == div2_y and abs(x - cx_emb) <= div2_half:
                df = 1.0 - abs(x - cx_emb) / max(1.0, div2_half)
                da = max(0.0, df) * 0.34
                pr = pr * (1.0 - da) + tr * da
                pg = pg * (1.0 - da) + tg * da
                pb = pb * (1.0 - da) + tb * da

            row.extend((
                max(0, min(255, int(pr))),
                max(0, min(255, int(pg))),
                max(0, min(255, int(pb))),
                alpha,
            ))
        rows.append(row)

    return encode_png(w, h, rows)


def ensure_netflix_default_card(theme=None, force=False):
    """
    Generates a stylish 200x296 theme-matched rounded gradient default card
    used when an item has no poster image yet.
    Pure Python (uses encode_png) so it works on any Enigma2 image without PIL.
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    target_path = os.path.join(theme_dir, "nf_card_default.png")
    if os.path.exists(target_path) and not force:
        return target_path

    png_data = _render_stylish_default_card_png(200, 296, theme)
    try:
        with open(target_path, "wb") as f:
            f.write(png_data)
    except Exception as e:
        print(f"[LukaTV] Failed writing nf_card_default.png: {e}")

    return target_path


def get_default_card_path(theme=None):
    """Returns the resolution-adapted stylish default card PNG path for the active theme."""
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    fhd_path = os.path.join(theme_dir, "nf_card_default.png")
    if not os.path.exists(fhd_path):
        ensure_netflix_default_card(theme)
    try:
        from .list_format import get_icon_path
        resolved = get_icon_path(theme_dir, "nf_card_default.png")
        if resolved and os.path.exists(resolved):
            return resolved
    except Exception:
        pass
    return fhd_path


def ensure_card_highlight(theme=None, force=False):
    """
    Generates a 320x400 solid, sharp, clear card highlight border in theme color:
    - 10px boundary margin corresponding to 300x380 card area (10..309, 10..389)
    - 100% solid, opaque theme color stroke (5px) with crisp rounded corners
    - 100% transparent center so card content shows through
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    target_path = os.path.join(theme_dir, "card_highlight.png")
    p3_path = os.path.join(theme_dir, "card_highlight_p3.png")
    if os.path.exists(target_path) and os.path.exists(p3_path) and not force:
        return target_path

    hw, hh = 320, 400
    r, g, b = get_theme_rgb(theme)

    hl_rows = []
    x0, y0, x1, y1 = 10, 10, 309, 389
    margin_w = 5
    for y in range(hh):
        row = bytearray()
        for x in range(hw):
            dx = max(0, x0 - x, x - x1)
            dy = max(0, y0 - y, y - y1)

            if dx == 0 and dy == 0:
                dist_in = min(x - x0, x1 - x, y - y0, y1 - y)
                if dist_in <= 2:
                    row.extend([r, g, b, 255])
                else:
                    row.extend([0, 0, 0, 0])
            else:
                d_out = (dx * dx + dy * dy) ** 0.5
                if d_out <= margin_w:
                    row.extend([r, g, b, 255])
                elif d_out <= margin_w + 1.0:
                    alpha = int(255 * (margin_w + 1.0 - d_out))
                    row.extend([r, g, b, max(0, min(255, alpha))])
                else:
                    row.extend([0, 0, 0, 0])
        hl_rows.append(row)

    png_data = encode_png(hw, hh, hl_rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png_data)
    except Exception as e:
        print(f"[LukaTV] Failed writing card_highlight.png: {e}")

    # Generate matching pulse frames p0..p3 for backwards compatibility
    for f_idx, m_w in enumerate([3, 5, 8, 5]):
        f_path = os.path.join(theme_dir, f"card_highlight_p{f_idx}.png")
        if not os.path.exists(f_path) or force:
            f_rows = []
            for y in range(hh):
                row = bytearray()
                for x in range(hw):
                    dx = max(0, x0 - x, x - x1)
                    dy = max(0, y0 - y, y - y1)
                    if dx == 0 and dy == 0:
                        dist_in = min(x - x0, x1 - x, y - y0, y1 - y)
                        if dist_in <= 2:
                            row.extend([r, g, b, 255])
                        else:
                            row.extend([0, 0, 0, 0])
                    else:
                        d_out = (dx * dx + dy * dy) ** 0.5
                        if d_out <= m_w:
                            row.extend([r, g, b, 255])
                        elif d_out <= m_w + 1.0:
                            alpha = int(255 * (m_w + 1.0 - d_out))
                            row.extend([r, g, b, max(0, min(255, alpha))])
                        else:
                            row.extend([0, 0, 0, 0])
                f_rows.append(row)
            try:
                with open(f_path, "wb") as f:
                    f.write(encode_png(hw, hh, f_rows))
            except Exception:
                pass

    return target_path


FONT_5X7 = {
    'L': ['1000', '1000', '1000', '1000', '1000', '1000', '1111'],
    'u': ['0000', '0000', '1001', '1001', '1001', '1001', '0111'],
    'k': ['1000', '1001', '1010', '1100', '1010', '1001', '1001'],
    'a': ['0000', '0000', '0111', '0001', '0111', '1001', '0111'],
    'T': ['11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    'V': ['10001', '10001', '10001', '10001', '01010', '01010', '00100'],
    'N': ['10001', '11001', '10101', '10011', '10001', '10001', '10001'],
    'O': ['01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    'P': ['11110', '10001', '10001', '11110', '10000', '10000', '10000'],
    'S': ['01111', '10000', '10000', '01110', '00001', '00001', '11110'],
    'E': ['11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    'R': ['11110', '10001', '10001', '11110', '10100', '10010', '10001'],
    ' ': ['00000', '00000', '00000', '00000', '00000', '00000', '00000'],
}


def ensure_fallback_poster(theme=None, force=False):
    theme = theme or get_theme()
    target_path = os.path.join(get_skins_dir(), "fallback_poster.png")
    if os.path.exists(target_path) and not force:
        return target_path

    png = _render_stylish_default_card_png(300, 450, theme)
    try:
        with open(target_path, "wb") as f:
            f.write(png)
    except Exception as e:
        print(f"[LukaTV] Failed writing fallback_poster.png: {e}")
    return target_path


def ensure_colored_keys(force=False):
    """
    Generates modern 250x50 3D pill button key graphics matching LukaTV style:
    red_key.png, green_key.png, yellow_key.png, blue_key.png.
    """
    skins_dir = get_skins_dir()
    keys_config = [
        ("red_key.png", (195, 28, 42), (120, 14, 24), (240, 85, 95), (65, 8, 14)),
        ("green_key.png", (26, 168, 65), (14, 105, 38), (70, 225, 115), (8, 55, 18)),
        ("yellow_key.png", (225, 165, 20),
         (155, 105, 10), (255, 215, 75), (75, 48, 5)),
        ("blue_key.png", (28, 120, 225), (15, 70, 155), (80, 175, 255), (10, 35, 85)),
    ]

    import math
    w, h = 250, 50
    r_corner = 8

    for filename, top_rgb, bot_rgb, hi_rgb, sh_rgb in keys_config:
        target_path = os.path.join(skins_dir, filename)
        if os.path.exists(target_path) and not force:
            continue

        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dx = min(x, w - 1 - x)
                dy = min(y, h - 1 - y)
                if dx < r_corner and dy < r_corner:
                    dist = math.hypot(r_corner - dx, r_corner - dy)
                    if dist > r_corner:
                        row.extend((0, 0, 0, 0))
                        continue

                # Top bevel highlight
                if y == 1 and dx >= 2:
                    row.extend((*hi_rgb, 240))
                # Bottom 3D bevel shadow
                elif y >= h - 2:
                    row.extend((*sh_rgb, 255))
                # Outer border
                elif x == 0 or x == w - 1 or y == 0:
                    edge_r = int(top_rgb[0] * 0.6)
                    edge_g = int(top_rgb[1] * 0.6)
                    edge_b = int(top_rgb[2] * 0.6)
                    row.extend((edge_r, edge_g, edge_b, 220))
                else:
                    t = y / float(h)
                    r = int(top_rgb[0] * (1 - t) + bot_rgb[0] * t)
                    g = int(top_rgb[1] * (1 - t) + bot_rgb[1] * t)
                    b = int(top_rgb[2] * (1 - t) + bot_rgb[2] * t)
                    row.extend((r, g, b, 240))
            rows.append(row)

        png = encode_png(w, h, rows)
        try:
            with open(target_path, "wb") as f:
                f.write(png)
        except Exception as e:
            print(f"[LukaTV] Failed writing {filename}: {e}")


def ensure_groove_trough(force=False):
    """
    Generates a 1470x8 sleek progress track with corner radius 4px.
    """
    target_path = os.path.join(get_skins_dir(), "groove_bg.png")
    if os.path.exists(target_path) and not force:
        return target_path

    import math
    w, h = 1470, 8
    r_cap = 4
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            dx = min(x, w - 1 - x)
            dy = min(y, h - 1 - y)
            if dx < r_cap and dy < r_cap:
                if math.hypot(r_cap - dx, r_cap - dy) > r_cap:
                    row.extend((0, 0, 0, 0))
                    continue
            if y == 0:
                row.extend((35, 35, 40, 255))
            elif y == h - 1:
                row.extend((75, 75, 82, 220))
            else:
                row.extend((58, 58, 64, 255))
        rows.append(row)

    png = encode_png(w, h, rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png)
    except Exception as e:
        print(f"[LukaTV] Failed writing groove_bg.png: {e}")
    return target_path


def ensure_player_infobar_assets(force=False):
    """
    Generates all modern player infobar graphical assets:
    - player_bar_bg.png: 1760x135 floating rounded control pill (radius 20px)
    - knob.png: 22x22 circular white scrub knob
    - vol_pill.png: 140x38 rounded pill with speaker icon
    - icon_pause.png, icon_play.png, icon_prev.png, icon_next.png: transport controls
    - icon_cc.png, icon_ratio.png, icon_audio.png, icon_settings.png, icon_list.png: feature buttons
    - player_backdrop.png: 1920x440 gradient background for contrast
    """
    import math
    skins_dir = get_skins_dir()

    # 1. player_bar_bg.png
    bar_path = os.path.join(skins_dir, "player_bar_bg.png")
    if not os.path.exists(bar_path) or force:
        w, h = 1760, 105
        r_cap = 20
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dx = min(x, w - 1 - x)
                dy = min(y, h - 1 - y)
                if dx < r_cap and dy < r_cap:
                    dist = math.hypot(r_cap - dx, r_cap - dy)
                    if dist > r_cap + 0.5:
                        row.extend((0, 0, 0, 0))
                        continue
                    elif dist > r_cap - 0.5:
                        alpha = int(245 * (r_cap + 0.5 - dist))
                        row.extend((30, 30, 34, max(0, min(245, alpha))))
                        continue
                if y == 0:
                    row.extend((56, 56, 64, 250))
                elif y == h - 1:
                    row.extend((16, 16, 18, 250))
                else:
                    row.extend((29, 29, 33, 245))
            rows.append(row)
        try:
            with open(bar_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 2. knob.png
    knob_path = os.path.join(skins_dir, "knob.png")
    if not os.path.exists(knob_path) or force:
        w, h = 22, 22
        r_cap = 9.0
        cx, cy = 10.5, 10.5
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dist = math.hypot(x - cx, y - cy)
                if dist > r_cap + 0.7:
                    row.extend((0, 0, 0, 0))
                elif dist > r_cap - 0.7:
                    alpha = int(255 * (r_cap + 0.7 - dist) / 1.4)
                    row.extend((255, 255, 255, max(0, min(255, alpha))))
                else:
                    row.extend((255, 255, 255, 255))
            rows.append(row)
        try:
            with open(knob_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 3. vol_pill.png
    vol_path = os.path.join(skins_dir, "vol_pill.png")
    if not os.path.exists(vol_path) or force:
        w, h = 140, 38
        r_cap = 19
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dx = min(x, w - 1 - x)
                dy = min(y, h - 1 - y)
                if dx < r_cap and dy < r_cap:
                    if math.hypot(r_cap - dx, r_cap - dy) > r_cap:
                        row.extend((0, 0, 0, 0))
                        continue
                is_spk = False
                if 14 <= x <= 18 and 14 <= y <= 24:
                    is_spk = True
                elif 18 < x <= 25:
                    prog = (x - 18) / 7.0
                    half_h = 5 + (4 * prog)
                    if abs(y - 19) <= half_h:
                        is_spk = True
                elif 28 <= x <= 34:
                    dist_w = math.hypot(x - 22, y - 19)
                    if (6.5 <= dist_w <= 8.5 or 10.5 <= dist_w <= 12.5) and abs(y - 19) <= (x - 22) * 1.1:
                        is_spk = True
                if is_spk:
                    row.extend((255, 255, 255, 255))
                elif 44 <= x <= 122 and 16 <= y <= 22:
                    row.extend((120, 120, 128, 220))
                else:
                    row.extend((48, 48, 54, 230))
            rows.append(row)
        try:
            with open(vol_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 4. icon_pause.png & icon_play.png
    pause_path = os.path.join(skins_dir, "icon_pause.png")
    if not os.path.exists(pause_path) or force:
        w, h = 44, 44
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                if (13 <= x <= 19 and 10 <= y <= 34) or (25 <= x <= 31 and 10 <= y <= 34):
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(pause_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    play_path = os.path.join(skins_dir, "icon_play.png")
    if not os.path.exists(play_path) or force:
        w, h = 44, 44
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                if 14 <= x <= 34:
                    prog = (x - 14) / 20.0
                    half_h = 12 * (1.0 - prog)
                    if abs(y - 22) <= half_h:
                        row.extend((255, 255, 255, 255))
                    else:
                        row.extend((0, 0, 0, 0))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(play_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 5. icon_prev.png & icon_next.png
    prev_path = os.path.join(skins_dir, "icon_prev.png")
    if not os.path.exists(prev_path) or force:
        w, h = 36, 36
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                is_bar = (7 <= x <= 10 and 9 <= y <= 27)
                is_tri = (12 <= x <= 28) and abs(
                    y - 18) <= (9 * (1.0 - (28 - x) / 16.0))
                if is_bar or is_tri:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(prev_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    next_path = os.path.join(skins_dir, "icon_next.png")
    if not os.path.exists(next_path) or force:
        w, h = 36, 36
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                is_bar = (25 <= x <= 28 and 9 <= y <= 27)
                is_tri = (8 <= x <= 24) and abs(
                    y - 18) <= (9 * (1.0 - (x - 8) / 16.0))
                if is_bar or is_tri:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(next_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 6. icon_cc.png, icon_ratio.png, icon_audio.png, icon_settings.png, icon_list.png
    cc_path = os.path.join(skins_dir, "icon_cc.png")
    if not os.path.exists(cc_path) or force:
        w, h = 42, 32
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dx = min(x - 3, 38 - x)
                dy = min(y - 3, 28 - y)
                is_outer = False
                if 3 <= x <= 38 and 3 <= y <= 28:
                    if dx >= 0 and dy >= 0:
                        if dx < 4 and dy < 4:
                            if 2 <= math.hypot(4 - dx, 4 - dy) <= 4:
                                is_outer = True
                        elif dx <= 2 or dy <= 2:
                            is_outer = True
                is_c1 = (11 <= x <= 19 and 9 <= y <= 22) and (
                    x <= 13 or y in (9, 10, 21, 22))
                is_c2 = (23 <= x <= 31 and 9 <= y <= 22) and (
                    x <= 25 or y in (9, 10, 21, 22))
                if is_outer or is_c1 or is_c2:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(cc_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    ratio_path = os.path.join(skins_dir, "icon_ratio.png")
    if not os.path.exists(ratio_path) or force:
        w, h = 42, 32
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                s1 = (5 <= x <= 27 and 6 <= y <= 21) and (
                    x in (5, 6, 26, 27) or y in (6, 7, 20, 21))
                s2 = (15 <= x <= 37 and 11 <= y <= 26) and (
                    x in (15, 16, 36, 37) or y in (11, 12, 25, 26))
                if s1 or s2:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(ratio_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    audio_path = os.path.join(skins_dir, "icon_audio.png")
    if not os.path.exists(audio_path) or force:
        w, h = 42, 32
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                is_screen = (4 <= x <= 37 and 4 <= y <= 26) and (
                    x in (4, 5, 36, 37) or y in (4, 5, 25, 26))
                is_wave = False
                dist = math.hypot(x - 7, y - 23)
                if (dist <= 2.5) or (5.5 <= dist <= 7.5 and x >= 7 and y <= 23) or (10.5 <= dist <= 12.5 and x >= 7 and y <= 23):
                    is_wave = True
                if (is_screen and not (x <= 20 and y >= 17)) or is_wave:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(audio_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    set_path = os.path.join(skins_dir, "icon_settings.png")
    if not os.path.exists(set_path) or force:
        w, h = 34, 34
        cx, cy = 16.5, 16.5
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                dist = math.hypot(x - cx, y - cy)
                angle = math.atan2(y - cy, x - cx)
                tooth = math.cos(8 * angle)
                r_outer = 11.5 + (2.5 * tooth)
                if 5.5 <= dist <= r_outer:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(set_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    list_path = os.path.join(skins_dir, "icon_list.png")
    if not os.path.exists(list_path) or force:
        w, h = 36, 36
        rows = []
        for y in range(h):
            row = bytearray()
            for x in range(w):
                b1 = (6 <= x <= 30 and 9 <= y <= 12)
                b2 = (6 <= x <= 30 and 16 <= y <= 19)
                b3 = (6 <= x <= 30 and 23 <= y <= 26)
                if b1 or b2 or b3:
                    row.extend((255, 255, 255, 255))
                else:
                    row.extend((0, 0, 0, 0))
            rows.append(row)
        try:
            with open(list_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass

    # 7. player_backdrop.png
    drop_path = os.path.join(skins_dir, "player_backdrop.png")
    if not os.path.exists(drop_path) or force:
        w, h = 1920, 260
        rows = []
        for y in range(h):
            alpha = int(245 * (y / float(h))**1.5)
            row = bytearray((12, 12, 16, alpha) * w)
            rows.append(row)
        try:
            with open(drop_path, "wb") as f:
                f.write(encode_png(w, h, rows))
        except Exception:
            pass


def ensure_progress_bar(theme=None, force=False):
    """
    Generates a 1096x10 progress bar image with corner radius 5px
    filled with the current theme color.
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir, exist_ok=True)

    target_path = os.path.join(theme_dir, "progress_bar.png")
    if os.path.exists(target_path) and not force:
        return target_path

    import math
    w, h = 1096, 10
    r_cap = 5
    r, g, b = get_theme_rgb(theme)
    hi_r, hi_g, hi_b = min(255, r + 45), min(255, g + 45), min(255, b + 45)
    lo_r, lo_g, lo_b = int(r * 0.75), int(g * 0.75), int(b * 0.75)

    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            dx = min(x, w - 1 - x)
            dy = min(y, h - 1 - y)
            if dx < r_cap and dy < r_cap:
                dist = math.hypot(r_cap - dx, r_cap - dy)
                if dist > r_cap:
                    row.extend((0, 0, 0, 0))
                    continue
                elif dist > r_cap - 0.7:
                    alpha = int(255 * (r_cap - dist) / 0.7)
                    row.extend((r, g, b, max(0, min(255, alpha))))
                    continue

            if y == 0:
                row.extend((hi_r, hi_g, hi_b, 255))
            elif y == h - 1:
                row.extend((lo_r, lo_g, lo_b, 255))
            else:
                row.extend((r, g, b, 255))
        rows.append(row)

    png = encode_png(w, h, rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png)
    except Exception as e:
        print(f"[LukaTV] Failed writing progress_bar.png: {e}")
    return target_path


def ensure_background_overlay(force=False):
    target_path = os.path.join(get_skins_dir(), "background_overlay.png")
    if os.path.exists(target_path) and not force:
        return target_path

    import math
    w, h = 1920, 1080
    r, g, b = 13, 17, 23
    rows = []
    for y in range(h):
        if y <= 580:
            ay = 0.0
        elif y >= 900:
            ay = 1.0
        else:
            t = (y - 580) / 320.0
            ay = 0.5 * (1.0 - math.cos(t * math.pi))

        row = bytearray()
        for x in range(w):
            if x <= 620:
                ax = 1.0
            elif x >= 1150:
                ax = 0.0
            else:
                t = (x - 620) / 530.0
                ax = 0.5 * (1.0 + math.cos(t * math.pi))

            a = max(ax, ay)
            row.extend((r, g, b, int(a * 255)))
        rows.append(row)

    png = encode_png(w, h, rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png)
    except Exception as e:
        print(f"[LukaTV] Failed writing background_overlay.png: {e}")
    return target_path


def ensure_3d_button(force=False):
    target_path = os.path.join(get_skins_dir(), "btn_3d_bg.png")
    if os.path.exists(target_path) and not force:
        return target_path

    import math
    w, h = 140, 32
    r_corner = 6
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            dx = min(x, w - 1 - x)
            dy = min(y, h - 1 - y)
            if dx < r_corner and dy < r_corner:
                dist = math.hypot(r_corner - dx, r_corner - dy)
                if dist > r_corner:
                    row.extend((0, 0, 0, 0))
                    continue

            # Top highlight bevel
            if y == 1 and dx >= 1:
                row.extend((68, 80, 102, 230))
            # Bottom shadow
            elif y == h - 2:
                row.extend((12, 15, 20, 240))
            # Outer boundary
            elif x == 0 or x == w - 1 or y == 0 or y == h - 1:
                row.extend((40, 48, 62, 220))
            else:
                # Sleek 3D Android dark body gradient
                t = y / float(h)
                bg_r = int(28 * (1 - t) + 16 * t)
                bg_g = int(34 * (1 - t) + 20 * t)
                bg_b = int(46 * (1 - t) + 28 * t)
                row.extend((bg_r, bg_g, bg_b, 230))
        rows.append(row)

    png = encode_png(w, h, rows)
    try:
        with open(target_path, "wb") as f:
            f.write(png)
    except Exception as e:
        print(f"[LukaTV] Failed writing btn_3d_bg.png: {e}")
    return target_path


def ensure_account_assets(theme=None, force=False):
    """
    Generates item background assets for adding account (Xtream or Stalker):
    - cell_bg.png (1100x100): Sleek rounded input container with theme accent notch.
    - login_bg.png (1100x100): Modern 3D rounded button in theme color.
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    cell_path = os.path.join(theme_dir, "cell_bg.png")
    login_path = os.path.join(theme_dir, "login_bg.png")

    r, g, b = get_theme_rgb(theme)
    cw, ch = 1100, 100
    rad = 10

    if not os.path.exists(cell_path) or force:
        rows = []
        for y in range(ch):
            row = bytearray()
            for x in range(cw):
                if (x < rad and y < rad and ((rad - x)**2 + (rad - y)**2 > rad**2)) or \
                   (x >= cw - rad and y < rad and ((x - (cw - 1 - rad))**2 + (rad - y)**2 > rad**2)) or \
                   (x < rad and y >= ch - rad and ((rad - x)**2 + (y - (ch - 1 - rad))**2 > rad**2)) or \
                   (x >= cw - rad and y >= ch - rad and ((x - (cw - 1 - rad))**2 + (y - (ch - 1 - rad))**2 > rad**2)):
                    row.extend([0, 0, 0, 0])
                elif x < 6:
                    row.extend([r, g, b, 255])
                elif x == 0 or x == cw - 1 or y == 0 or y == ch - 1:
                    row.extend([55, 68, 92, 230])
                else:
                    row.extend([22, 28, 40, 245])
            rows.append(row)
        png = encode_png(cw, ch, rows)
        try:
            with open(cell_path, "wb") as f:
                f.write(png)
        except Exception:
            pass

    if not os.path.exists(login_path) or force:
        rows_btn = []
        for y in range(ch):
            row = bytearray()
            for x in range(cw):
                if (x < rad and y < rad and ((rad - x)**2 + (rad - y)**2 > rad**2)) or \
                   (x >= cw - rad and y < rad and ((x - (cw - 1 - rad))**2 + (rad - y)**2 > rad**2)) or \
                   (x < rad and y >= ch - rad and ((rad - x)**2 + (y - (ch - 1 - rad))**2 > rad**2)) or \
                   (x >= cw - rad and y >= ch - rad and ((x - (cw - 1 - rad))**2 + (y - (ch - 1 - rad))**2 > rad**2)):
                    row.extend([0, 0, 0, 0])
                elif y == 0 or (y == 1 and x > 1 and x < cw - 2):
                    row.extend(
                        [min(255, r + 50), min(255, g + 50), min(255, b + 50), 255])
                elif y >= ch - 2:
                    row.extend([int(r * 0.6), int(g * 0.6), int(b * 0.6), 255])
                else:
                    row.extend([r, g, b, 255])
            rows_btn.append(row)
        png_btn = encode_png(cw, ch, rows_btn)
        try:
            with open(login_path, "wb") as f:
                f.write(png_btn)
        except Exception:
            pass


def _get_lanczos_resample(image_mod):
    resampling = getattr(image_mod, "Resampling", None)
    if resampling and hasattr(resampling, "LANCZOS"):
        return resampling.LANCZOS
    return getattr(image_mod, "LANCZOS", getattr(image_mod, "ANTIALIAS", 1))


def ensure_status_dots(force=False):
    skins_dir = get_skins_dir()
    dots = [
        ("dot_green.png", 32, (57, 255, 20)),
        ("dot_green_wqhd.png", 43, (57, 255, 20)),
        ("dot_green_hd.png", 21, (57, 255, 20)),
        ("dot_red.png", 32, (255, 34, 34)),
        ("dot_red_wqhd.png", 43, (255, 34, 34)),
        ("dot_red_hd.png", 21, (255, 34, 34)),
    ]
    for fname, size, color in dots:
        target = os.path.join(skins_dir, fname)
        if not os.path.exists(target) or force:
            try:
                from PIL import Image, ImageDraw
                scale = 4
                large_size = size * scale
                im = Image.new("RGBA", (large_size, large_size), (0, 0, 0, 0))
                draw = ImageDraw.Draw(im)
                margin = int(4 * scale)
                draw.ellipse([margin, margin, large_size - margin, large_size - margin], fill=(color[0], color[1], color[2], 255))
                im_final = im.resize((size, size), _get_lanczos_resample(Image))
                im_final.save(target)
            except Exception:
                pass


CARD_ASSET_VER = "v5"


def ensure_card_flip_frames(theme=None, force=False):
    """
    Generates 3D 360-degree rotation animation frames:
    - card_flip_y_0..7.png: Rotation around vertical Y-axis (width narrows with 3D perspective)
    - card_flip_x_0..7.png: Rotation around horizontal X-axis (height narrows with 3D perspective)
    - Luminous core and radiant neon halo on every angle
    """
    theme = theme or get_theme()
    theme_dir = os.path.join(get_skins_dir(), theme)
    if not os.path.exists(theme_dir):
        os.makedirs(theme_dir)

    test_y7 = os.path.join(theme_dir, "card_flip_y_7.png")
    test_x7 = os.path.join(theme_dir, "card_flip_x_7.png")
    if os.path.exists(test_y7) and os.path.exists(test_x7) and not force:
        return

    hw, hh = 320, 400
    cx, cy = 160.0, 200.0
    r, g, b = get_theme_rgb(theme)
    core_r = min(255, r + 90)
    core_g = min(255, g + 90)
    core_b = min(255, b + 90)

    angles = [0, 45, 90, 135, 180, 225, 270, 315]

    try:
        from PIL import Image, ImageDraw, ImageFilter
        for idx, deg in enumerate(angles):
            theta = math.radians(deg)
            cos_t = math.cos(theta)
            sin_t = math.sin(theta)

            # --- Vertical 360 Flip (Y-axis) ---
            im_y = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
            draw_y = ImageDraw.Draw(im_y)
            if abs(cos_t) < 0.15:
                bx = int(cx)
                draw_y.line([(bx, 15), (bx, 385)], fill=(
                    core_r, core_g, core_b, 255), width=4)
                draw_y.line([(bx, 15), (bx, 385)], fill=(
                    255, 255, 255, 255), width=2)
            else:
                corners_y = [(-148, -188), (148, -188),
                             (148, 188), (-148, 188)]
                proj_y = []
                for x3, y3 in corners_y:
                    px = cx + x3 * cos_t
                    persp = 1.0 + 0.05 * (x3 / 148.0) * sin_t
                    py = cy + y3 * persp
                    proj_y.append((round(px, 1), round(py, 1)))
                draw_y.polygon(proj_y, outline=(r, g, b, 255), width=4)
                draw_y.polygon(proj_y, outline=(
                    core_r, core_g, core_b, 220), width=2)

            glow_y = im_y.filter(ImageFilter.GaussianBlur(radius=4))
            res_y = Image.alpha_composite(glow_y, im_y)
            res_y.save(os.path.join(theme_dir, f"card_flip_y_{idx}.png"))

            # --- Horizontal 360 Flip (X-axis) ---
            im_x = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
            draw_x = ImageDraw.Draw(im_x)
            if abs(cos_t) < 0.15:
                by = int(cy)
                draw_x.line([(15, by), (305, by)], fill=(
                    core_r, core_g, core_b, 255), width=4)
                draw_x.line([(15, by), (305, by)], fill=(
                    255, 255, 255, 255), width=2)
            else:
                corners_x = [(-148, -188), (148, -188),
                             (148, 188), (-148, 188)]
                proj_x = []
                for x3, y3 in corners_x:
                    py = cy + y3 * cos_t
                    persp = 1.0 + 0.05 * (y3 / 188.0) * sin_t
                    px = cx + x3 * persp
                    proj_x.append((round(px, 1), round(py, 1)))
                draw_x.polygon(proj_x, outline=(r, g, b, 255), width=4)
                draw_x.polygon(proj_x, outline=(
                    core_r, core_g, core_b, 220), width=2)

            glow_x = im_x.filter(ImageFilter.GaussianBlur(radius=4))
            res_x = Image.alpha_composite(glow_x, im_x)
            res_x.save(os.path.join(theme_dir, f"card_flip_x_{idx}.png"))

    except Exception as e:
        print(f"[LukaTV] ensure_card_flip_frames: {e}")


def ensure_hd_assets(theme=None, force=False):
    """
    Ensures 1280x720 (_hd.png) scaled variants exist for all shared and theme PNGs
    by downscaling their 1920x1080 base PNG counterparts.
    """
    try:
        from PIL import Image
    except Exception:
        return
    resample = _get_lanczos_resample(Image)
    skins_dir = get_skins_dir()

    def _scale_dir_pngs(directory, skip_prefixes=()):
        if not os.path.isdir(directory):
            return
        for fname in os.listdir(directory):
            if not fname.endswith(".png"):
                continue
            if fname.endswith("_wqhd.png") or fname.endswith("_hd.png"):
                continue
            if any(fname.startswith(p) for p in skip_prefixes):
                continue
            src = os.path.join(directory, fname)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(directory, f"{fname[:-4]}_hd.png")
            if os.path.exists(dst) and not force:
                continue
            try:
                with Image.open(src) as im:
                    w, h = im.size
                    nw = max(1, int(round(w * 2.0 / 3.0)))
                    nh = max(1, int(round(h * 2.0 / 3.0)))
                    im_hd = im.resize((nw, nh), resample)
                    im_hd.save(dst)
            except Exception:
                pass

    _scale_dir_pngs(skins_dir, skip_prefixes=("dot_green", "dot_red"))
    if theme:
        _scale_dir_pngs(os.path.join(skins_dir, theme), skip_prefixes=("sel", "card_flip_"))


def ensure_all_theme_assets(theme=None, force=False):
    """
    Ensures all graphic assets (background, cards, highlight, list selections)
    exist for the theme. Fast no-op if files are already generated.
    """
    theme = theme or get_theme()
    skins_dir = get_skins_dir()
    force_cards = force
    card_hl = os.path.join(skins_dir, theme, "card_highlight.png")
    if os.path.exists(card_hl):
        force_cards = force
    else:
        force_cards = True

    ensure_background(theme, force=force)
    ensure_card_background(theme, force=force or force_cards)
    ensure_card_highlight(theme, force=force or force_cards)
    ensure_card_flip_frames(theme, force=force or force_cards)
    ensure_fallback_poster(theme, force=force)
    ensure_netflix_default_card(theme, force=force)
    ensure_background_overlay(force=force)
    ensure_3d_button(force=force)
    ensure_colored_keys(force=force)
    ensure_groove_trough(force=force)
    ensure_progress_bar(theme, force=force)
    ensure_player_infobar_assets(force=force)
    ensure_account_assets(theme, force=force)
    ensure_status_dots(force=force)
    ensure_hd_assets(theme, force=force)

    for w, h in STANDARD_SELECTION_SIZES:
        ensure_selection_pixmap(w, h, theme, force=force)


def apply_skin_background(skin_xml, theme=None):
    """
    Ensures bg_strip.png is used as modern background in skin XML.
    Also ensures {theme} and {theme_hex} placeholders are substituted with active theme.
    Adapts skin XML to HD/WQHD if active resolution requires scaling.
    """
    theme = theme or get_theme()
    ensure_background(theme)
    skin_xml = skin_xml.replace("background.png", "bg_strip.png")
    hex_color = get_theme_hex(theme)
    skin_xml = skin_xml.replace(
        "{theme_hex}", hex_color).replace("{theme}", theme)
    from .res_utils import get_adapted_skin
    skin_xml = get_adapted_skin(skin_xml, hex_color)
    return skin_xml


def get_selection_animation_mode():
    try:
        return config.plugins.LukaTV.selection_animation.value
    except Exception:
        try:
            return config.plugins.lukatv.selection_animation.value
        except Exception:
            return "none"


class CardHighlightAnimator:
    """
    Selection animator for cards grid & kinetic spring/cascade style.
    100% lag-free: operates on widget geometry using eTimer without disk
    access or pixmap decoding overhead.
    Supported highlight effects:
    - kinetic: Damped spring focus card glide, per-card kinetic pop,
               staggered waterfall cascade on page/category change, and smooth scrollbar lerp
    - glow_expand: 30ms snappy expand animation (3px -> 5px -> 8px)
    - glow_pulse: 350ms periodic breathing pulse (4px <-> 8px)
    - glow: static 7px outer glow frame
    - border: static 3px subtle thin border
    - zoom: scaled card highlight
    - none: off
    """

    def __init__(self, highlight_widget, theme=None):
        self.widget = highlight_widget
        self.theme = theme or get_theme()
        self.anim_timer = eTimer()
        self.anim_timer.callback.append(self._on_anim_tick)
        self.current_x = 0
        self.current_y = 0
        self.card_w = 300
        self.card_h = 380
        self.current_glow_margin = 7
        self.anim_step = 0
        self.active_effect = "kinetic"

        # Kinetic spring & cascade physics state
        self._fx = 0.0
        self._fy = 0.0
        self._tx = 0.0
        self._ty = 0.0
        self._vx = 0.0
        self._vy = 0.0
        self._initialized_pos = False
        self._selected_slot = -1
        self._visible_cards = 0
        self._cascade_t = 0
        self._card_groups = []
        self._card_ky = []
        self._sb_widget = None
        self._sb_x = 0
        self._sb_y = 0.0
        self._sb_ty = 0.0
        self._sb_w = 5
        self._sb_h = 100
        self._sb_th = 100
        self._beacon_widget = None
        self._bx = 0.0
        self._by = 0.0
        self._btx = 0.0
        self._bty = 0.0

    def bind_cards(self, card_groups):
        """
        Bind card widget groups for kinetic pop and page waterfall cascade.
        Each item in card_groups is a list of (widget, base_x, base_y) in FHD coordinates.
        """
        from .res_utils import scale_coord
        scaled_groups = []
        for grp in card_groups:
            s_grp = []
            for w, bx, by in grp:
                s_grp.append((w, scale_coord(bx), scale_coord(by)))
            scaled_groups.append(s_grp)
        self._card_groups = scaled_groups
        self._card_ky = [0.0] * len(scaled_groups)

    def bind_scrollbar(self, sb_widget, bar_x=1880, bar_y=150, bar_w=5, bar_h=800):
        from .res_utils import scale_coord
        self._sb_widget = sb_widget
        self._sb_x = scale_coord(bar_x)
        self._sb_base_y = scale_coord(bar_y)
        self._sb_w = max(1, scale_coord(bar_w))
        self._sb_base_h = scale_coord(bar_h)
        self._sb_y = float(self._sb_base_y)
        self._sb_ty = float(self._sb_base_y)
        self._sb_h = int(self._sb_base_h)
        self._sb_th = int(self._sb_base_h)

    def set_scrollbar_target(self, thumb_y, thumb_h):
        if not self._sb_widget or not getattr(self._sb_widget, "instance", None):
            return
        self._sb_ty = float(thumb_y)
        self._sb_th = int(thumb_h)
        if get_selection_animation_mode() != "kinetic":
            self._sb_y = self._sb_ty
            self._sb_h = self._sb_th
            self._sb_widget.instance.move(ePoint(self._sb_x, int(round(self._sb_y))))
            self._sb_widget.instance.resize(eSize(self._sb_w, self._sb_h))
            self._sb_widget.show()
            return
        if not self.anim_timer.isActive():
            self.anim_timer.start(35, False)

    def trigger_cascade(self, visible_count=None):
        """
        Triggers a 6-step staggered waterfall cascade across visible cards.
        """
        if not self._card_groups:
            return
        if visible_count is not None:
            self._visible_cards = min(len(self._card_groups), max(0, int(visible_count)))
        else:
            self._visible_cards = len(self._card_groups)
        effect = get_selection_animation_mode()
        if effect != "kinetic" or self._visible_cards <= 0:
            self._reset_cards_to_base()
            return
        self._cascade_t = 6
        self._card_ky = [0.0] * len(self._card_groups)
        self._apply_cascade_step()
        if not self.anim_timer.isActive():
            self.anim_timer.start(35, False)

    def _reset_cards_to_base(self):
        for grp in self._card_groups:
            for w, bx, by in grp:
                if w and getattr(w, "instance", None):
                    w.instance.move(ePoint(bx, by))
        self._card_ky = [0.0] * len(self._card_groups)

    def _apply_cascade_step(self):
        from .res_utils import scale_coord
        slide_px = scale_coord(26)
        lift_px = scale_coord(12)
        for i in range(min(self._visible_cards, len(self._card_groups))):
            prog = min(1.0, max(0.0, (6.0 - self._cascade_t - (i % 4) * 0.42 - (i // 4) * 0.55) / 3.5))
            ease = 1.0 - ((1.0 - prog) ** 3)
            cx = int(round((1.0 - ease) * slide_px))
            cy = int(round((1.0 - ease) * lift_px))
            for w, bx, by in self._card_groups[i]:
                if w and getattr(w, "instance", None):
                    w.instance.move(ePoint(bx + cx, by + cy))

    def update_selection(self, card_x, card_y, card_w=300, card_h=380, slot_idx=None):
        from .res_utils import scale_coord
        self.current_x = scale_coord(card_x)
        self.current_y = scale_coord(card_y)
        self.card_w = scale_coord(card_w)
        self.card_h = scale_coord(card_h)

        if slot_idx is not None:
            self._selected_slot = int(slot_idx)

        effect = get_selection_animation_mode()
        if effect in ("pulse", "breathe", "shimmer"):
            effect = "glow_pulse"
        elif effect in ("flash", "flip_y", "flip_x"):
            effect = "glow_expand"
        self.active_effect = effect

        if effect == "none":
            self.anim_timer.stop()
            self._reset_cards_to_base()
            if self.widget:
                self.widget.hide()
            return

        if effect == "kinetic":
            m = scale_coord(7)
            self.current_glow_margin = 7
            tx = float(self.current_x - m)
            ty = float(self.current_y - m)
            w = self.card_w + 2 * m
            h = self.card_h + 2 * m
            self._tx = tx
            self._ty = ty
            if not self._initialized_pos or not self.widget or not self.widget.visible:
                self._fx = tx
                self._fy = ty
                self._vx = 0.0
                self._vy = 0.0
                self._initialized_pos = True
            if self.widget and getattr(self.widget, "instance", None):
                self.widget.instance.resize(eSize(w, h))
                self.widget.instance.move(ePoint(int(round(self._fx)), int(round(self._fy))))
                self.widget.show()
            if not self.anim_timer.isActive():
                self.anim_timer.start(35, False)
            return

        self._reset_cards_to_base()
        if effect == "glow_expand":
            self.current_glow_margin = 3
            self.anim_step = 0
            self.anim_timer.start(30, True)
        elif effect == "glow_pulse":
            self.current_glow_margin = 5
            self.anim_step = 0
            self.anim_timer.start(350, False)
        else:
            self.current_glow_margin = 7 if effect != "border" else 3
            self.anim_timer.stop()

        self._apply_selection_ui()

    def _apply_selection_ui(self):
        if not self.widget or not getattr(self.widget, "instance", None):
            return
        effect = self.active_effect
        if effect == "none":
            self.widget.hide()
            return

        if effect == "zoom":
            m = 10
        elif effect == "border":
            m = 3
        else:
            m = self.current_glow_margin

        from .res_utils import scale_coord
        m = scale_coord(m)

        x = self.current_x - m
        y = self.current_y - m
        w = self.card_w + 2 * m
        h = self.card_h + 2 * m

        self.widget.instance.move(ePoint(x, y))
        self.widget.instance.resize(eSize(w, h))
        self.widget.show()

    def _on_anim_tick(self):
        effect = self.active_effect
        if effect == "kinetic":
            still_moving = False

            # 1. Damped Spring Focus Card Glide
            if self.widget and getattr(self.widget, "instance", None) and self.widget.visible:
                dx = self._tx - self._fx
                dy = self._ty - self._fy
                if abs(dx) > 0.45 or abs(dy) > 0.45 or abs(self._vx) > 0.45 or abs(self._vy) > 0.45:
                    self._vx = (self._vx * 0.34) + (dx * 0.52)
                    self._vy = (self._vy * 0.34) + (dy * 0.52)
                    self._fx += self._vx
                    self._fy += self._vy
                    self.widget.instance.move(ePoint(int(round(self._fx)), int(round(self._fy))))
                    still_moving = True
                elif self._fx != self._tx or self._fy != self._ty:
                    self._fx = self._tx
                    self._fy = self._ty
                    self._vx = 0.0
                    self._vy = 0.0
                    self.widget.instance.move(ePoint(int(round(self._fx)), int(round(self._fy))))

            # 2. 6-Step Page/Category Waterfall Cascade OR Per-Card Kinetic Focus Pop
            if self._card_groups:
                if self._cascade_t > 0:
                    self._cascade_t -= 1
                    self._apply_cascade_step()
                    still_moving = True
                else:
                    from .res_utils import scale_coord
                    pop_y = -scale_coord(8)
                    vis = self._visible_cards or len(self._card_groups)
                    sel = self._selected_slot if (self.widget and self.widget.visible) else -1
                    for i in range(min(vis, len(self._card_groups))):
                        target_ky = float(pop_y) if i == sel else 0.0
                        if abs(self._card_ky[i] - target_ky) > 0.35:
                            self._card_ky[i] += (target_ky - self._card_ky[i]) * 0.48
                            if abs(self._card_ky[i] - target_ky) <= 0.35:
                                self._card_ky[i] = target_ky
                            else:
                                still_moving = True
                            dy_k = int(round(self._card_ky[i]))
                            for w, bx, by in self._card_groups[i]:
                                if w and getattr(w, "instance", None):
                                    w.instance.move(ePoint(bx, by + dy_k))

            # 3. Smooth Scrollbar Thumb Lerp
            if self._sb_widget and getattr(self._sb_widget, "instance", None):
                dsy = self._sb_ty - self._sb_y
                if abs(dsy) > 0.5 or self._sb_h != self._sb_th:
                    self._sb_y += dsy * 0.48
                    if abs(self._sb_ty - self._sb_y) <= 0.5:
                        self._sb_y = self._sb_ty
                    else:
                        still_moving = True
                    self._sb_h = self._sb_th
                    self._sb_widget.instance.move(ePoint(self._sb_x, int(round(self._sb_y))))
                    self._sb_widget.instance.resize(eSize(self._sb_w, self._sb_h))
                    self._sb_widget.show()

            if not still_moving:
                self.anim_timer.stop()
            return

        if effect == "glow_expand":
            self.anim_step += 1
            if self.anim_step == 1:
                self.current_glow_margin = 5
                self._apply_selection_ui()
                self.anim_timer.start(30, True)
            elif self.anim_step == 2:
                self.current_glow_margin = 8
                self._apply_selection_ui()
        elif effect == "glow_pulse":
            self.anim_step = 1 if self.anim_step == 0 else 0
            self.current_glow_margin = 8 if self.anim_step == 1 else 4
            self._apply_selection_ui()

    def start(self, card_x=None, card_y=None, card_w=300, card_h=380):
        if card_x is not None and card_y is not None:
            self.update_selection(card_x, card_y, card_w, card_h)
        elif self.current_x != 0 or self.current_y != 0:
            self.update_selection(
                self.current_x, self.current_y, self.card_w, self.card_h)

    def stop(self):
        try:
            self.anim_timer.stop()
        except Exception:
            pass
        self._selected_slot = -1
        self._reset_cards_to_base()
        if self.widget:
            self.widget.hide()


class ListSelectionAnimator:
    """
    Selection animator for list selection rows (eListbox / MenuList) & kinetic style:
    - Damped spring row_beacon indicator bar that glides vertically (and jumps 2D across panels)
    - Smooth scrollbar thumb lerp
    - Right-panel Inspector / Metadata bounce & slide transition on selection change
    - Selection pixmap pulse / sweep frames
    """

    def __init__(self, list_widget, width=510, height=50, theme=None,
                 beacon_widget=None, list_x=50, list_y=150, visible_rows=16,
                 scrollbar_widget=None, sb_x=570, sb_y=150, sb_w=5, sb_h=800,
                 inspector_widgets=None):
        from .res_utils import scale_coord
        self.raw_item_h = height
        width = scale_coord(width)
        height = scale_coord(height)
        self.list_x = scale_coord(list_x)
        self.list_y = scale_coord(list_y)
        self.sb_x = scale_coord(sb_x)
        self.sb_base_y = scale_coord(sb_y)
        self.sb_w = max(1, scale_coord(sb_w))
        self.sb_base_h = scale_coord(sb_h)
        self.beacon_offset_x = scale_coord(13)
        self.beacon_pad_y = scale_coord(6)

        self.list_widget = list_widget
        self.width = width
        self.height = height
        self.visible_rows = max(1, int(visible_rows))
        self.theme = theme or get_theme()

        self.beacon_widget = beacon_widget
        self._bx = float(max(2, self.list_x - self.beacon_offset_x))
        self._by = float(self.list_y + self.beacon_pad_y)
        self._btx = self._bx
        self._bty = self._by
        self._bvy = 0.0
        self._beacon_init = False

        self.scrollbar_widget = scrollbar_widget
        self._sb_y = float(self.sb_base_y)
        self._sb_ty = float(self.sb_base_y)
        self._sb_h = int(self.sb_base_h)
        self._sb_th = int(self.sb_base_h)
        self._sb_init = False

        self.inspector_widgets = []
        self._insp_t = 0.0
        self._insp_settled = True
        if inspector_widgets:
            self.bind_inspector(inspector_widgets)

        self.timer = eTimer()
        self.timer.callback.append(self._on_tick)
        self.delay_timer = eTimer()
        self.delay_timer.callback.append(self._start_animation)
        self.kin_timer = eTimer()
        self.kin_timer.callback.append(self._on_kinetic_tick)

        self.frames = []
        self.base_pixmap = None
        self.frame_idx = 0
        self.direction = 1
        self.is_animating = False
        self._load_frames()

    def bind_inspector(self, inspector_widgets):
        """
        Bind right-panel metadata widgets for Hero Inspector Bounce & Slide.
        inspector_widgets: list of (widget, base_x, base_y, shift_x, bounce_y) in FHD coordinates.
        """
        from .res_utils import scale_coord
        bound = []
        for entry in inspector_widgets:
            w, bx, by = entry[0], entry[1], entry[2]
            sx = entry[3] if len(entry) > 3 else 18
            by_amp = entry[4] if len(entry) > 4 else 0
            bound.append((w, scale_coord(bx), scale_coord(by), scale_coord(sx), scale_coord(by_amp)))
        self.inspector_widgets = bound

    def set_beacon_zone(self, target_x, target_y=None):
        """
        Allows the row_beacon to jump horizontally across panels (e.g. Category Rail <-> Cards Grid).
        """
        from .res_utils import scale_coord
        self._btx = float(scale_coord(target_x))
        if target_y is not None:
            self._bty = float(scale_coord(target_y))
        if get_selection_animation_mode() == "kinetic":
            if self.beacon_widget and getattr(self.beacon_widget, "instance", None):
                self.beacon_widget.show()
            if not self.kin_timer.isActive():
                self.kin_timer.start(35, False)

    def handle_selection(self, idx=None, total=None, trigger_inspector=True):
        """
        Updates row_beacon target, scrollbar thumb target, and inspector bounce/slide.
        Returns True if kinetic mode handled the scrollbar update.
        """
        anim_mode = get_selection_animation_mode()
        if idx is None and self.list_widget:
            try:
                if hasattr(self.list_widget, "getSelectedIndex"):
                    idx = self.list_widget.getSelectedIndex()
                elif hasattr(self.list_widget, "getCurrentIndex"):
                    idx = self.list_widget.getCurrentIndex()
                else:
                    idx = 0
            except Exception:
                idx = 0
        idx = max(0, int(idx or 0))
        total = max(0, int(total or 0))

        if anim_mode != "kinetic":
            if self.beacon_widget and getattr(self.beacon_widget, "instance", None):
                self.beacon_widget.hide()
            if not self._insp_settled:
                self._reset_inspector()
            self.start()
            return False

        # 1. Row Beacon Target
        if self.beacon_widget and getattr(self.beacon_widget, "instance", None):
            if total <= 0:
                self.beacon_widget.hide()
            else:
                slot = idx % self.visible_rows
                self._btx = float(max(2, self.list_x - self.beacon_offset_x))
                self._bty = float(self.list_y + slot * self.height + self.beacon_pad_y)
                if not self._beacon_init:
                    self._bx = self._btx
                    self._by = self._bty
                    self._bvy = 0.0
                    self._beacon_init = True
                self.beacon_widget.instance.move(ePoint(int(round(self._bx)), int(round(self._by))))
                self.beacon_widget.show()

        # 2. Scrollbar Thumb Target
        if self.scrollbar_widget and getattr(self.scrollbar_widget, "instance", None):
            from .res_utils import scale_coord
            min_th = scale_coord(40)
            if total <= self.visible_rows:
                self._sb_ty = float(self.sb_base_y)
                self._sb_th = int(self.sb_base_h)
            else:
                th = max(min_th, int(self.sb_base_h * (self.visible_rows / float(total))))
                scroll_range = self.sb_base_h - th
                pct = min(1.0, max(0.0, float(idx) / float(max(1, total - 1))))
                self._sb_ty = float(self.sb_base_y + int(pct * scroll_range))
                self._sb_th = th
            if not self._sb_init:
                self._sb_y = self._sb_ty
                self._sb_h = self._sb_th
                self._sb_init = True
                self.scrollbar_widget.instance.move(ePoint(self.sb_x, int(round(self._sb_y))))
                self.scrollbar_widget.instance.resize(eSize(self.sb_w, self._sb_h))
                self.scrollbar_widget.show()

        # 3. Hero Inspector Bounce & Slide
        if trigger_inspector and self.inspector_widgets and total > 0:
            self._insp_t = 1.0
            self._insp_settled = False

        # 4. Selection Pixmap kinetic flash
        if self.frames and self.list_widget and getattr(self.list_widget, "instance", None):
            try:
                self.list_widget.instance.setSelectionPixmap(self.frames[min(2, len(self.frames) - 1)])
            except Exception:
                pass

        if not self.kin_timer.isActive():
            self.kin_timer.start(35, False)
        return True

    def _reset_inspector(self):
        self._insp_t = 0.0
        self._insp_settled = True
        for w, bx, by, _sx, _by_amp in self.inspector_widgets:
            if w and getattr(w, "instance", None):
                w.instance.move(ePoint(bx, by))

    def _on_kinetic_tick(self):
        if get_selection_animation_mode() != "kinetic":
            self.kin_timer.stop()
            return

        still_moving = False

        # 1. Damped Spring Row Beacon Glide
        if self.beacon_widget and getattr(self.beacon_widget, "instance", None) and self.beacon_widget.visible:
            dbx = self._btx - self._bx
            dby = self._bty - self._by
            if abs(dbx) > 0.45 or abs(dby) > 0.45 or abs(self._bvy) > 0.45:
                self._bx += dbx * 0.50
                self._bvy = (self._bvy * 0.36) + (dby * 0.50)
                self._by += self._bvy
                self.beacon_widget.instance.move(ePoint(int(round(self._bx)), int(round(self._by))))
                still_moving = True
            elif self._bx != self._btx or self._by != self._bty:
                self._bx = self._btx
                self._by = self._bty
                self._bvy = 0.0
                self.beacon_widget.instance.move(ePoint(int(round(self._bx)), int(round(self._by))))

        # 2. Smooth Scrollbar Thumb Lerp
        if self.scrollbar_widget and getattr(self.scrollbar_widget, "instance", None):
            dsy = self._sb_ty - self._sb_y
            if abs(dsy) > 0.5 or self._sb_h != self._sb_th:
                self._sb_y += dsy * 0.48
                if abs(self._sb_ty - self._sb_y) <= 0.5:
                    self._sb_y = self._sb_ty
                else:
                    still_moving = True
                self._sb_h = self._sb_th
                self.scrollbar_widget.instance.move(ePoint(self.sb_x, int(round(self._sb_y))))
                self.scrollbar_widget.instance.resize(eSize(self.sb_w, self._sb_h))
                self.scrollbar_widget.show()

        # 3. Hero Inspector Bounce & Slide
        if self.inspector_widgets:
            if self._insp_t > 0.025:
                self._insp_t *= 0.62
                self._insp_settled = False
                t = self._insp_t
                still_moving = True
                for w, bx, by, sx, by_amp in self.inspector_widgets:
                    if w and getattr(w, "instance", None):
                        nx = int(round(bx + sx * t))
                        ny = int(round(by - by_amp * math.sin(t * math.pi))) if by_amp else by
                        w.instance.move(ePoint(nx, ny))
            elif not self._insp_settled:
                self._reset_inspector()
                if self.base_pixmap and self.list_widget and getattr(self.list_widget, "instance", None):
                    try:
                        self.list_widget.instance.setSelectionPixmap(self.base_pixmap)
                    except Exception:
                        pass
        else:
            if self.base_pixmap and self.list_widget and getattr(self.list_widget, "instance", None) and not still_moving:
                try:
                    self.list_widget.instance.setSelectionPixmap(self.base_pixmap)
                except Exception:
                    pass

        if not still_moving:
            self.kin_timer.stop()

    def _load_frames(self):
        theme_dir = os.path.join(get_skins_dir(), self.theme)
        ensure_selection_pixmap(self.width, self.height, self.theme)
        base_path = os.path.join(
            theme_dir, f"sel{self.width}{self.height}.png")
        if os.path.exists(base_path):
            self.base_pixmap = loadPNG(base_path)

        self.frames = []
        for i in range(4):
            p = os.path.join(
                theme_dir, f"sel{self.width}{self.height}_p{i}.png")
            if os.path.exists(p):
                pm = loadPNG(p)
                if pm:
                    self.frames.append(pm)
        if not self.frames and self.base_pixmap:
            self.frames = [self.base_pixmap]

    def _on_tick(self):
        if not self.frames or not self.list_widget or not getattr(self.list_widget, "instance", None):
            return
        anim_mode = get_selection_animation_mode()
        if anim_mode not in ("pulse", "breathe", "glow_pulse"):
            self.stop()
            return

        try:
            self.list_widget.instance.setSelectionPixmap(
                self.frames[self.frame_idx])
        except Exception:
            pass

        if self.frame_idx >= len(self.frames) - 1:
            self.direction = -1
        elif self.frame_idx <= 0:
            self.direction = 1
        self.frame_idx += self.direction

    def _start_animation(self):
        anim_mode = get_selection_animation_mode()
        if anim_mode not in ("pulse", "breathe", "glow_pulse") or not self.frames:
            return
        self.is_animating = True
        interval = 240 if anim_mode == "glow_pulse" else 200
        self.frame_idx = 0
        self.direction = 1
        self.timer.start(interval, False)

    def start(self):
        anim_mode = get_selection_animation_mode()
        if anim_mode not in ("pulse", "breathe", "glow_pulse") or not self.frames:
            return
        self.delay_timer.stop()
        if self.is_animating:
            self.timer.stop()
            self.is_animating = False
            if self.base_pixmap and self.list_widget and getattr(self.list_widget, "instance", None):
                try:
                    self.list_widget.instance.setSelectionPixmap(
                        self.base_pixmap)
                except Exception:
                    pass
        else:
            self.timer.stop()
        self.delay_timer.start(350, True)

    def stop(self):
        try:
            self.delay_timer.stop()
            self.timer.stop()
            self.kin_timer.stop()
        except Exception:
            pass
        if not self._insp_settled:
            self._reset_inspector()
        if self.is_animating or get_selection_animation_mode() == "kinetic":
            self.is_animating = False
            if self.base_pixmap and self.list_widget and getattr(self.list_widget, "instance", None):
                try:
                    self.list_widget.instance.setSelectionPixmap(
                        self.base_pixmap)
                except Exception:
                    pass


SIMPLE_GRID_COORDS = (
    (600, 150), (920, 150), (1240, 150), (1560, 150),
    (600, 560), (920, 560), (1240, 560), (1560, 560),
)


def get_grid_style():
    """Returns active grid style: 'original' or 'simple'."""
    try:
        return config.plugins.LukaTV.grid_style.value
    except Exception:
        return "original"


def is_simple_grid():
    """Returns True when the fast sliding simple grid is active."""
    return get_grid_style() == "simple"


def simple_grid_start_idx(screen):
    """Returns the first cards_data index currently shown in the 8-slot grid."""
    if is_simple_grid():
        return getattr(screen, "simple_top_row", 0) * 4
    return screen.current_page * screen.items_per_page


def simple_grid_selected_idx(screen):
    """Returns the cards_data index of the currently focused card."""
    return simple_grid_start_idx(screen) + screen.selected_card


def simple_grid_update_highlight(screen):
    """Instantly moves card_highlight to the selected slot without timers or resizes."""
    if hasattr(screen, "highlight_animator"):
        screen.highlight_animator.stop()
    if not (0 <= screen.selected_card < len(SIMPLE_GRID_COORDS)):
        return
    hl = screen.get("card_highlight") if hasattr(screen, "get") else screen["card_highlight"]
    if not hl or not getattr(hl, "instance", None):
        return
    from .res_utils import scale_coord
    x, y = SIMPLE_GRID_COORDS[screen.selected_card]
    margin = 4
    px = scale_coord(x - margin)
    py = scale_coord(y - margin)
    pw = scale_coord(300 + 2 * margin)
    ph = scale_coord(380 + 2 * margin)
    if getattr(screen, "_simple_hl_size", None) != (pw, ph):
        hl.instance.resize(eSize(pw, ph))
        screen._simple_hl_size = (pw, ph)
    hl.instance.move(ePoint(px, py))
    hl.show()


def simple_grid_update_scrollbar(screen):
    """Directly positions grid_scrollbar_thumb without timer-based lerping."""
    sb = screen.get("grid_scrollbar_thumb") if hasattr(screen, "get") else None
    if not sb or not getattr(sb, "instance", None):
        return
    from .res_utils import scale_coord
    total = len(screen.cards_data)
    bar_h = scale_coord(800)
    bar_y = scale_coord(150)
    bar_x = scale_coord(1880)
    bar_w = max(1, scale_coord(5))
    if total <= 8:
        if not getattr(screen, "_grid_sb_full", False):
            sb.instance.move(ePoint(bar_x, bar_y))
            sb.instance.resize(eSize(bar_w, bar_h))
            sb.show()
            screen._grid_sb_full = True
        return
    screen._grid_sb_full = False
    total_rows = math.ceil(total / 4.0)
    visible_rows = 2.0
    thumb_height = max(scale_coord(40), int(bar_h * (visible_rows / total_rows)))
    scroll_range = bar_h - thumb_height
    current_row = getattr(screen, "simple_top_row", 0) + (1 if screen.selected_card >= 4 else 0)
    max_scroll_row = total_rows - visible_rows
    percent = float(current_row) / max_scroll_row if max_scroll_row > 0 else 0.0
    percent = min(1.0, max(0.0, percent))
    thumb_y = bar_y + int(percent * scroll_range)
    if getattr(screen, "_last_grid_thumb_y", -1) != thumb_y or getattr(screen, "_last_grid_thumb_h", -1) != thumb_height:
        screen._last_grid_thumb_y = thumb_y
        screen._last_grid_thumb_h = thumb_height
        sb.instance.move(ePoint(bar_x, thumb_y))
        sb.instance.resize(eSize(bar_w, thumb_height))
        sb.show()


def simple_grid_hide_slot(screen, idx):
    """Hides an unused card slot in place without clearing active slots."""
    screen.card_bgs[idx].hide()
    screen.card_imgs[idx].hide()
    screen.card_ratings[idx].hide()
    screen.card_rate_bgs[idx].hide()
    screen.card_rate_stars[idx].hide()
    screen.card_favs[idx].hide()
    screen.card_txts[idx].setText("")
    if hasattr(screen, "_simple_slot_posters") and idx < len(screen._simple_slot_posters):
        screen._simple_slot_posters[idx] = None


def simple_grid_move_up(screen):
    """Moves focus up, sliding the grid window by one row when at the top edge."""
    if screen.selected_card >= 4:
        screen.selected_card -= 4
        screen.update_highlight()
    elif getattr(screen, "simple_top_row", 0) > 0:
        screen.simple_top_row -= 1
        screen.render_page()


def simple_grid_move_down(screen):
    """Moves focus down, sliding the grid window by one row when at the bottom edge."""
    total = len(screen.cards_data)
    if total == 0:
        return
    start_idx = getattr(screen, "simple_top_row", 0) * 4
    if screen.selected_card < 4:
        if start_idx + screen.selected_card + 4 < total:
            screen.selected_card += 4
        else:
            screen.selected_card = max(0, min(7, total - start_idx - 1))
        screen.update_highlight()
    else:
        if (getattr(screen, "simple_top_row", 0) + 2) * 4 < total:
            screen.simple_top_row += 1
            new_start = screen.simple_top_row * 4
            max_slot = max(0, min(7, total - new_start - 1))
            if screen.selected_card > max_slot:
                screen.selected_card = max_slot
            screen.render_page()


def simple_grid_page_up(screen):
    """Advances the sliding window by two rows (same key direction as original page_up)."""
    total = len(screen.cards_data)
    if total <= 8:
        return
    total_rows = (total + 3) // 4
    max_top_row = max(0, total_rows - 2)
    top_row = getattr(screen, "simple_top_row", 0)
    if top_row < max_top_row:
        screen.simple_top_row = min(max_top_row, top_row + 2)
        new_start = screen.simple_top_row * 4
        max_slot = max(0, min(7, total - new_start - 1))
        if screen.selected_card > max_slot:
            screen.selected_card = max_slot
        screen.render_page()


def simple_grid_page_down(screen):
    """Scrolls the sliding window back by two rows (same key direction as original page_down)."""
    top_row = getattr(screen, "simple_top_row", 0)
    if top_row > 0:
        screen.simple_top_row = max(0, top_row - 2)
        screen.render_page()
