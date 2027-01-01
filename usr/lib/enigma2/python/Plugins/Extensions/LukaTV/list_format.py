import os

from Components.config import config
from enigma import (  # type: ignore
    RT_HALIGN_CENTER,
    RT_HALIGN_LEFT,
    RT_HALIGN_RIGHT,
    RT_VALIGN_CENTER,
    eListboxPythonMultiContent,
    loadPNG,
)

from .res_utils import is_hd, is_wqhd, scale_coord

# --- MEMORY CACHE OPTIMIZATION ---
_PNG_CACHE = {}


def get_cached_png(path):
    if path not in _PNG_CACHE:
        if os.path.exists(path):
            _PNG_CACHE[path] = loadPNG(path)
        else:
            _PNG_CACHE[path] = None
    return _PNG_CACHE[path]


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_icon_path(base_dir, filename):
    if is_wqhd():
        name, ext = os.path.splitext(filename)
        wqhd_path = os.path.join(base_dir, f"{name}_wqhd{ext}")
        if os.path.exists(wqhd_path):
            return wqhd_path
    elif is_hd():
        name, ext = os.path.splitext(filename)
        hd_path = os.path.join(base_dir, f"{name}_hd{ext}")
        if os.path.exists(hd_path):
            return hd_path
    return os.path.join(base_dir, filename)


def build_list_entry(title, arg2, arg3=None, is_fav=False, is_special=False, **kwargs):
    if isinstance(arg3, dict):
        actual_item_data = arg3
    elif isinstance(arg2, dict):
        actual_item_data = arg2
        if isinstance(arg3, bool):
            is_fav = arg3
    else:
        actual_item_data = kwargs.get("item_data", {})

    res = [actual_item_data]
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), 0, scale_coord(950),
               scale_coord(50), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))

    if is_fav:
        skins_dir = "/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins"
        star_path = get_icon_path(skins_dir, "star.png")
        png = get_cached_png(star_path)
        if png:
            res.append(
                (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST, scale_coord(1030), scale_coord(3),
                 scale_coord(44), scale_coord(44), png))
        else:
            res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(1000),
                       0, scale_coord(100), scale_coord(50), 0, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, "★"))
    return res


def build_account_entry(title, description, item_data, acc_type="xtream", status=None, is_vpn=False):
    res = [item_data]
    theme = get_theme()

    if acc_type == "m3u":
        icon_file = "m3u.png"
    elif acc_type == "xtream":
        icon_file = "xtream.png"
    else:
        icon_file = "stalker.png"

    theme_dir = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}"
    icon_path = get_icon_path(theme_dir, icon_file)
    png = get_cached_png(icon_path)
    if png:
        res.append(
            (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST, scale_coord(20), scale_coord(10),
             scale_coord(200), scale_coord(100), png))

    display_title = title
    title_w = 1420
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(240), scale_coord(15), scale_coord(title_w),
               scale_coord(45), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, display_title))
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(240), scale_coord(65), scale_coord(1420),
               scale_coord(40), 1, RT_HALIGN_LEFT | RT_VALIGN_CENTER, description))

    if status in ("ok", "error"):
        skins_dir = "/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins"
        dot_file = "dot_green.png" if status == "ok" else "dot_red.png"
        dot_path = get_icon_path(skins_dir, dot_file)
        dot_png = get_cached_png(dot_path)
        if dot_png:
            res.append((eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST,
                        scale_coord(1690), scale_coord(44), scale_coord(32), scale_coord(32), dot_png))
        else:
            dot_color = 0x39FF14 if status == "ok" else 0xFF3333
            res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(1680), scale_coord(35), scale_coord(50),
                       scale_coord(50), 0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, "●", dot_color, dot_color))
    return res


def build_main_menu_entry(title, action_id, icon_filename="default.png", count=None):
    res = [action_id]
    theme = get_theme()
    theme_dir = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}"
    icon_path = get_icon_path(theme_dir, icon_filename)
    png = get_cached_png(icon_path)
    if png:
        res.append(
            (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST, scale_coord(20), scale_coord(10),
             scale_coord(200), scale_coord(100), png))

    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(240), 0, scale_coord(660),
               scale_coord(120), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))

    if count is not None:
        count_str = f"({count})"
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(920), 0, scale_coord(160),
                   scale_coord(120), 0, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, count_str, 0x00E5FF, 0x00E5FF))
    return res


def build_hide_entry(title, is_hidden, item_data):
    res = [item_data]
    icon_file = "check.png" if is_hidden else "uncheck.png"
    skins_dir = "/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins"
    icon_path = get_icon_path(skins_dir, icon_file)
    png = get_cached_png(icon_path)
    if png:
        res.append(
            (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST, scale_coord(20), scale_coord(3),
             scale_coord(44), scale_coord(44), png))
    else:
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), 0, scale_coord(60), scale_coord(50), 0,
                   RT_HALIGN_LEFT | RT_VALIGN_CENTER, "[X]" if is_hidden else "[ ]"))
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(85), 0, scale_coord(1000),
               scale_coord(50), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))
    return res


def build_narrow_list_entry(title, item_data, is_fav=False):
    res = [item_data]
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), 0, scale_coord(420),
               scale_coord(50), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))
    if is_fav:
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(450), 0, scale_coord(40), scale_coord(50),
                   0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, "★", 0xFFD700, 0xFFD700))
    return res
