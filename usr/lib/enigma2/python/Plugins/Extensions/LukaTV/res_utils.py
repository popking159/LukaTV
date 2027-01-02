# -*- coding: utf-8 -*-
import os
import re

try:
    from enigma import getDesktop, ePoint, eSize  # type: ignore
except ImportError:
    def getDesktop(n):
        return None
    ePoint = None
    eSize = None

_DETECTED_DISTRO = None
SCALE_FACTOR = 4.0 / 3.0
WQHD_SCALE_FACTOR = 4.0 / 3.0
HD_SCALE_FACTOR = 2.0 / 3.0


def get_desktop_resolution():
    try:
        desk = getDesktop(0)
        if desk:
            sz = desk.size()
            return (sz.width(), sz.height())
    except Exception:
        pass
    return (1920, 1080)


def get_resolution_mode():
    try:
        from Components.config import config
        mode = getattr(config.plugins.LukaTV, "resolution_mode", None)
        if mode and mode.value in ("hd", "fhd", "wqhd"):
            return mode.value
    except Exception:
        pass
    w, _ = get_desktop_resolution()
    if w >= 2560:
        return "wqhd"
    if w <= 1366:
        return "hd"
    return "fhd"


def is_wqhd():
    return get_resolution_mode() == "wqhd"


def is_hd():
    return get_resolution_mode() == "hd"


def get_scale_factor():
    mode = get_resolution_mode()
    if mode == "wqhd":
        return WQHD_SCALE_FACTOR
    if mode == "hd":
        return HD_SCALE_FACTOR
    return 1.0


def scale_coord(val):
    factor = get_scale_factor()
    if factor == 1.0:
        return int(val)
    return int(round(val * factor))


def scale_point(x, y):
    if ePoint:
        return ePoint(scale_coord(x), scale_coord(y))
    return (scale_coord(x), scale_coord(y))


def scale_size(w, h):
    if eSize:
        return eSize(scale_coord(w), scale_coord(h))
    return (scale_coord(w), scale_coord(h))


def get_image_distro():
    global _DETECTED_DISTRO
    if _DETECTED_DISTRO is not None:
        return _DETECTED_DISTRO

    distro = ""
    # 1. BoxInfo
    try:
        from Components.SystemInfo import BoxInfo
        for key in ("displaydistro", "distro", "image", "imagedistro"):
            val = BoxInfo.getItem(key)
            if val:
                distro = str(val).strip().lower()
                break
    except Exception:
        pass

    # 2. Components.About
    if not distro:
        try:
            from Components.About import about
            for fn in ("getImageDistro", "getImageTypeString"):
                if hasattr(about, fn):
                    val = getattr(about, fn)()
                    if val:
                        distro = str(val).strip().lower()
                        break
        except Exception:
            pass

    # 3. /etc/issue
    if not distro and os.path.exists("/etc/issue"):
        try:
            with open("/etc/issue", "r") as f:
                content = f.read().lower()
                for d in ("openbh", "openvix", "blackhole", "openatv", "egami", "openpli", "pure2", "openhdf", "teamblue", "openspa"):
                    if d in content:
                        distro = d
                        break
        except Exception:
            pass

    # 4. /etc/image-version
    if not distro and os.path.exists("/etc/image-version"):
        try:
            with open("/etc/image-version", "r") as f:
                for line in f:
                    line_lower = line.lower()
                    if line_lower.startswith("distro=") or line_lower.startswith("image="):
                        distro = line.split("=", 1)[1].strip().lower()
                        break
        except Exception:
            pass

    # 5. /etc/os-release
    if not distro and os.path.exists("/etc/os-release"):
        try:
            with open("/etc/os-release", "r") as f:
                for line in f:
                    line_lower = line.lower()
                    if line_lower.startswith("id=") or line_lower.startswith("name="):
                        distro = line.split(
                            "=", 1)[1].strip().strip('"').lower()
                        break
        except Exception:
            pass

    if not distro:
        distro = "openatv"

    _DETECTED_DISTRO = distro
    return _DETECTED_DISTRO


def get_scrollbar_attributes(is_wqhd_mode=None, color=None, res_mode=None):
    if res_mode is None:
        if is_wqhd_mode is True:
            res_mode = "wqhd"
        elif is_wqhd_mode is False:
            res_mode = "fhd"
        else:
            res_mode = get_resolution_mode()
    if color is None:
        try:
            from .asset_generator import get_theme_hex
            color = get_theme_hex()
        except Exception:
            color = "#138FA5"
    if res_mode == "wqhd":
        width = 14
        radius = 7
    elif res_mode == "hd":
        width = 7
        radius = 3
    else:
        width = 10
        radius = 5
    border_color = color
    bg_color = "#1A222C"
    border_width = 1

    distro = get_image_distro()
    is_vix_or_bh = any(x in distro for x in (
        "openvix", "vix", "openbh", "blackhole"))

    has_radius = False
    has_fg_color = False
    has_slider_fg = False
    has_bg_color = False
    has_border_color = False
    has_slider_border = False
    has_border_w = False
    has_slider_border_w = False
    ap = None

    try:
        import skin
        ap = getattr(skin, "AttributeParser", None)
        if ap:
            has_radius = hasattr(ap, "scrollbarRadius")
            has_fg_color = hasattr(ap, "scrollbarForegroundColor")
            has_slider_fg = hasattr(ap, "scrollbarSliderForegroundColor")
            has_bg_color = hasattr(ap, "scrollbarBackgroundColor")
            has_border_color = hasattr(ap, "scrollbarBorderColor")
            has_slider_border = hasattr(ap, "scrollbarSliderBorderColor")
            has_border_w = hasattr(ap, "scrollbarBorderWidth")
            has_slider_border_w = hasattr(ap, "scrollbarSliderBorderWidth")
    except Exception:
        pass

    if is_vix_or_bh or (ap and not has_radius and has_slider_fg):
        return (
            'scrollbarMode="showOnDemand" '
            f'scrollbarWidth="{width}" '
            f'scrollbarSliderForegroundColor="{color}" '
            f'scrollbarSliderBorderColor="{border_color}" '
            f'scrollbarSliderBorderWidth="{border_width}"'
        )

    attrs = [
        'scrollbarMode="showOnDemand"',
        f'scrollbarWidth="{width}"',
    ]
    if has_radius or ap is None:
        attrs.append(f'scrollbarRadius="{radius}"')
    if has_fg_color or ap is None:
        attrs.append(f'scrollbarForegroundColor="{color}"')
    elif has_slider_fg:
        attrs.append(f'scrollbarSliderForegroundColor="{color}"')
    if has_bg_color or ap is None:
        attrs.append(f'scrollbarBackgroundColor="{bg_color}"')
    if has_border_color or ap is None:
        attrs.append(f'scrollbarBorderColor="{border_color}"')
    elif has_slider_border:
        attrs.append(f'scrollbarSliderBorderColor="{border_color}"')
    if has_border_w or ap is None:
        attrs.append(f'scrollbarBorderWidth="{border_width}"')
    elif has_slider_border_w:
        attrs.append(f'scrollbarSliderBorderWidth="{border_width}"')

    return " ".join(attrs)


def scale_val(val_str, factor=SCALE_FACTOR):
    try:
        val = float(val_str)
        return str(int(round(val * factor)))
    except ValueError:
        return val_str


def scale_comma_values(val_str, factor=SCALE_FACTOR):
    parts = val_str.split(",")
    res = []
    for p in parts:
        p_strip = p.strip()
        if p_strip.lstrip("-").isdigit():
            res.append(str(int(round(int(p_strip) * factor))))
        else:
            res.append(p_strip)
    return ",".join(res)


def scale_font_spec(font_str, factor=SCALE_FACTOR):
    parts = font_str.split(";")
    if len(parts) >= 2:
        new_parts = [parts[0]]
        for part in parts[1:]:
            p_strip = part.strip()
            if p_strip.isdigit():
                val = int(p_strip)
                scaled_val = int(round(val * factor))
                new_parts.append((" " if part.startswith(" ")
                                 else "") + str(scaled_val))
            else:
                new_parts.append(part)
        return ";".join(new_parts)
    return font_str


_SCALED_PNG_NAMES = (
    "bg_strip.png",
    "card_bg.png",
    "card_highlight.png",
    "background_overlay.png",
    "dot_green.png",
    "dot_red.png",
    "red_key.png",
    "green_key.png",
    "yellow_key.png",
    "blue_key.png",
    "knob.png",
    "groove_bg.png",
    "player_bar_bg.png",
    "vol_pill.png",
    "player_backdrop.png",
    "fallback_poster.png",
    "nf_card_default.png",
    "fav_heart.png",
    "rate_bg.png",
    "rate_star.png",
    "star.png",
    "check.png",
    "uncheck.png",
    "cell_bg.png",
    "login_bg.png",
    "btn_3d_bg.png",
    "live.png",
    "movies.png",
    "series.png",
    "stalker.png",
    "xtream.png",
    "settings.png",
    "downloads.png",
    "m3u.png",
    "qr.png",
    "vs_search.png",
    "vs_home.png",
    "vs_live.png",
    "vs_movies.png",
    "vs_series.png",
    "vs_top.png",
    "vs_genres.png",
    "vs_list.png",
    "vs_history.png",
    "vs_quit.png",
    "icon_play.png",
    "icon_pause.png",
    "icon_prev.png",
    "icon_next.png",
    "icon_cc.png",
    "icon_ratio.png",
    "icon_audio.png",
    "icon_settings.png",
    "icon_list.png",
    "progress_bar.png",
)
_SCALED_PNG_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(n) for n in _SCALED_PNG_NAMES) + r")"
)


def _convert_xml_scaled(xml_content, factor, mode="wqhd"):
    if not xml_content:
        return ""

    # 1. Comma-separated coordinates and dimensions (position, size, offset, etc.)
    comma_attrs = [
        "position",
        "size",
        "offset",
        "padding",
        "textPadding",
        "textOffset",
        "itemSpacing",
    ]
    for attr in comma_attrs:
        pattern = re.compile(r"\b(" + attr + r')=(["\'])([^"\']+)\2')

        def repl_comma(m):
            attr_name = m.group(1)
            quote = m.group(2)
            val = m.group(3)
            return f"{attr_name}={quote}{scale_comma_values(val, factor)}{quote}"

        xml_content = pattern.sub(repl_comma, xml_content)

    # 2. Resolution declarations in headers
    if mode == "hd":
        target_w, target_h = "1280", "720"
    else:
        target_w, target_h = "2560", "1440"
    xml_content = re.sub(r'\bxres=["\']1920["\']', f'xres="{target_w}"', xml_content)
    xml_content = re.sub(r'\byres=["\']1080["\']', f'yres="{target_h}"', xml_content)
    xml_content = re.sub(
        r'\bresolution=["\']1920,\s*1080["\']', f'resolution="{target_w},{target_h}"', xml_content
    )

    # 3. Font attributes
    font_pattern = re.compile(
        r'\b([a-zA-Z0-9_]*[Ff]ont\d*|fonts)=(["\'])([^"\']+)\2')

    def repl_font(m):
        attr_name = m.group(1)
        quote = m.group(2)
        val = m.group(3)
        if "," in val and ";" in val:
            scaled = ",".join(scale_font_spec(f, factor)
                              for f in val.split(","))
        else:
            scaled = scale_font_spec(val, factor)
        return f"{attr_name}={quote}{scaled}{quote}"

    xml_content = font_pattern.sub(repl_font, xml_content)

    # 4. Single numeric dimensions
    single_num_attrs = [
        "cornerRadius",
        "itemCornerRadius",
        "itemCornerRadiusSelected",
        "scrollbarRadius",
        "height",
        "itemHeight",
        "scrollbarWidth",
        "scrollbarBorderWidth",
    ]
    for attr in single_num_attrs:
        pattern = re.compile(r"\b(" + attr + r')=(["\'])(\d+)\2')

        def repl_single(m):
            attr_name = m.group(1)
            quote = m.group(2)
            val = m.group(3)
            return f"{attr_name}={quote}{scale_val(val, factor)}{quote}"

        xml_content = pattern.sub(repl_single, xml_content)

    # 5. Exact selection pixmap mappings (avoids regex digit confusion)
    if mode == "hd":
        known_sel_pairs = [
            ("sel51050", "sel34033"),
            ("sel55050", "sel36733"),
            ("sel85050", "sel56733"),
            ("sel1120120", "sel74780"),
            ("sel112550", "sel75033"),
            ("sel177060", "sel118040"),
            ("sel1770120", "sel118080"),
        ]
    else:
        known_sel_pairs = [
            ("sel51050", "sel68067"),
            ("sel55050", "sel73367"),
            ("sel85050", "sel113367"),
            ("sel1120120", "sel1493160"),
            ("sel112550", "sel150067"),
            ("sel177060", "sel236080"),
            ("sel1770120", "sel2360160"),
        ]
    for orig, target_name in known_sel_pairs:
        xml_content = xml_content.replace(f"/{orig}.png", f"/{target_name}.png")
        xml_content = xml_content.replace(f"{orig}.png", f"{target_name}.png")
        for p in range(4):
            xml_content = xml_content.replace(
                f"/{orig}_p{p}.png", f"/{target_name}_p{p}.png")
            xml_content = xml_content.replace(
                f"{orig}_p{p}.png", f"{target_name}_p{p}.png")

    # 6. Named PNG asset mappings for HD/WQHD
    suffix = "hd" if mode == "hd" else "wqhd"
    xml_content = _SCALED_PNG_PATTERN.sub(
        lambda m: f"{m.group(1)[:-4]}_{suffix}.png",
        xml_content
    )

    return xml_content


def convert_xml_to_wqhd(xml_content, factor=WQHD_SCALE_FACTOR):
    return _convert_xml_scaled(xml_content, factor=factor, mode="wqhd")


def convert_xml_to_hd(xml_content, factor=HD_SCALE_FACTOR):
    return _convert_xml_scaled(xml_content, factor=factor, mode="hd")


def get_adapted_skin(xml_content, color=None):
    if not xml_content:
        return xml_content
    has_value_font = False
    has_second_font = False
    has_entry_font = False
    try:
        import skin
        ap = getattr(skin, "AttributeParser", None)
        if ap:
            has_value_font = hasattr(ap, "valueFont")
            has_second_font = hasattr(ap, "secondfont")
            has_entry_font = hasattr(ap, "entryFont")
    except Exception:
        pass

    def inject_config_fonts(m):
        tag_str = m.group(0)
        font_m = re.search(r'\bfont=(["\'])([^"\']+)\1', tag_str)
        if not font_m:
            return tag_str
        f_val = font_m.group(2)
        extra = []
        if (has_value_font or ap is None) and "valueFont=" not in tag_str:
            extra.append(f'valueFont="{f_val}"')
        elif has_second_font and "secondfont=" not in tag_str and "valueFont=" not in tag_str:
            extra.append(f'secondfont="{f_val}"')
        if (has_entry_font or ap is None) and "entryFont=" not in tag_str:
            extra.append(f'entryFont="{f_val}"')
        if extra:
            tag_str = tag_str.replace(font_m.group(0), font_m.group(0) + " " + " ".join(extra), 1)
        return tag_str

    xml_content = re.sub(r'<widget\b[^>]*\bname=["\']config["\'][^>]*>', inject_config_fonts, xml_content)

    res_mode = get_resolution_mode()
    if res_mode == "wqhd":
        xml_content = convert_xml_to_wqhd(xml_content)
    elif res_mode == "hd":
        xml_content = convert_xml_to_hd(xml_content)
    sb_attr = get_scrollbar_attributes(res_mode=res_mode, color=color)
    xml_content = re.sub(
        r'scrollbarMode="showOnDemand"(?:\s+scrollbar[A-Za-z]+="[^"]*")*',
        sb_attr,
        xml_content
    )
    return xml_content
