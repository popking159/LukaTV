import os
import math
import threading
import json
import time
import urllib.request
import urllib.parse

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from enigma import eListboxPythonMultiContent, ePicLoad, eTimer, gFont, ePoint, eSize, RT_HALIGN_LEFT, RT_VALIGN_CENTER, RT_HALIGN_CENTER  # type: ignore
from Screens.Screen import Screen
from twisted.internet import reactor  # type: ignore

from .hide_items import LukaTVHideItemsScreen
from .storage import storage, get_clean_title_and_year, clean_series_title_and_info, set_plot_text
from .image_cache import download_image, get_image_path
from .player import LukaTVPlayer
from .userdata import (
    add_to_history,
    get_hidden_items,
    is_favorite,
    load_user_data,
    toggle_favorite,
)
from .utils import PLUGIN_VERSION
from .res_utils import scale_coord
from .asset_generator import (
    is_simple_grid,
    simple_grid_hide_slot,
    simple_grid_move_down,
    simple_grid_move_up,
    simple_grid_page_down,
    simple_grid_page_up,
    simple_grid_selected_idx,
    simple_grid_start_idx,
    simple_grid_update_highlight,
    simple_grid_update_scrollbar,
)
from .LukaTVKeyboard import LukaTVKeyboard as VirtualKeyBoard


def get_theme():
    from Components.config import config
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_theme_color_hex():
    theme = get_theme()
    if theme == "orange":
        return 0xFF5F1F
    elif theme == "green":
        return 0x39FF14
    elif theme == "purple":
        return 0xBC13FE
    else:
        return 0x138FA5


COMMON_LIST_SKIN = """
<screen name="{screen_name}" position="center,center" size="1920,1080" title="Luka TV" backgroundColor="transparent" flags="wfNoBorder">
    <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
    <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />

    <widget name="title_label" position="50,30" size="1400,90" font="Regular;60" halign="left" valign="center" transparent="1" />
    <widget name="page_info" position="1500,25" size="345,40" font="Regular;36" foregroundColor="#FFD700" halign="right" transparent="1" />
    <widget name="item_info" position="1500,70" size="345,40" font="Regular;36" foregroundColor="#00E5FF" halign="right" transparent="1" />

    <!-- 510px List & Scrollbar -->
    <widget name="list" position="50,150" size="510,800" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel51050.png" transparent="1" />
    <eLabel position="570,150" size="5,800" backgroundColor="#222222" zPosition="2" />
    <widget name="scrollbar_thumb" position="570,150" size="5,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
    <widget name="row_beacon" position="36,156" size="8,38" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

    <!-- Right Panel Metadata -->
    <widget name="poster" position="620,150" size="300,450" alphatest="blend" transparent="1" zPosition="1" />

    <widget name="tmdb_title" position="950,150" size="900,60" font="Regular;45" foregroundColor="#FFFFFF" halign="left" valign="center" transparent="1" zPosition="1" />

    <widget name="tmdb_stars" position="950,220" size="150,40" font="Regular;30" foregroundColor="#FFD700" transparent="1" zPosition="1" />
    <widget name="tmdb_year" position="1120,220" size="150,40" font="Regular;30" foregroundColor="#00FFFF" transparent="1" zPosition="1" />
    <widget name="tmdb_runtime" position="1290,220" size="200,40" font="Regular;30" foregroundColor="#AAAAAA" transparent="1" zPosition="1" />
    <widget name="tmdb_parental" position="1510,220" size="150,40" font="Regular;30" foregroundColor="#FF4444" transparent="1" zPosition="1" />

    <widget name="tmdb_genre" position="950,280" size="900,40" font="Regular;30" foregroundColor="#CCCCCC" transparent="1" zPosition="1" />
    <widget name="tmdb_cast" position="950,340" size="900,80" font="Regular;28" foregroundColor="#AAAAAA" transparent="1" valign="top" zPosition="1" />

    <!-- Series Specific Metadata Badges (Language, Season, Episode) -->
    <widget name="series_lang" position="950,430" size="140,35" font="Regular;26" foregroundColor="#FFB300" transparent="1" zPosition="1" />
    <widget name="series_season" position="1110,430" size="180,35" font="Regular;26" foregroundColor="#4FC3F7" transparent="1" zPosition="1" />
    <widget name="series_episode" position="1310,430" size="180,35" font="Regular;26" foregroundColor="#81C784" transparent="1" zPosition="1" />

    <widget name="tmdb_plot" position="620,620" size="1230,320" font="Regular;32" foregroundColor="#FFFFFF" transparent="1" valign="top" zPosition="1" />

    <widget name="info" position="75,960" size="1770,45" font="Regular;36" halign="center" transparent="1" />

    <eLabel position="50,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
    <eLabel position="50,1054" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
    <widget name="key_green" position="50,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

    <eLabel position="320,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
    <eLabel position="320,1054" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
    <widget name="key_yellow" position="320,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

    <eLabel position="590,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
    <eLabel position="590,1054" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
    <widget name="key_blue" position="590,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
</screen>
"""


def get_category_cache(cat_type, cat_id, account_key=""):
    from .utils import get_cache_dir
    acc_prefix = f"{account_key}_" if account_key else ""
    cache_file = os.path.join(
        get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
    if os.path.exists(cache_file):
        if time.time() - os.path.getmtime(cache_file) < 43200:
            try:
                with open(cache_file, "r") as f:
                    return json.load(f)
            except Exception:
                pass
    return None


def save_category_cache(cat_type, cat_id, data, account_key=""):
    from .utils import get_cache_dir, cleanup_expired_cache
    try:
        cleanup_expired_cache(24)
    except Exception:
        pass
    acc_prefix = f"{account_key}_" if account_key else ""
    cache_file = os.path.join(
        get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
    try:
        with open(cache_file, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def build_split_cat_entry(title, item_data):
    from .res_utils import scale_coord
    res = [item_data]
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), 0, scale_coord(460),
               scale_coord(50), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))
    return res


def build_narrow_list_entry(title, item_data, is_fav=False):
    from .res_utils import scale_coord
    res = [item_data]
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), 0, scale_coord(420),
               scale_coord(50), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title))
    if is_fav:
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(450), 0, scale_coord(40), scale_coord(50),
                   0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, "★", 0xFFD700, 0xFFD700))
    return res


# Helper to fetch and cache Series TMDB info
def get_cached_series_tmdb(series_id, series_name):
    from Components.config import config
    try:
        dest_dir = config.plugins.LukaTV.tmdb_location.value
    except Exception:
        dest_dir = "/tmp/"

    info_dir = os.path.join(dest_dir, "info")
    if not os.path.exists(info_dir):
        try:
            os.makedirs(info_dir, exist_ok=True)
        except Exception:
            pass

    cache_file = os.path.join(info_dir, f"tmdb_series_{series_id}.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    import re
    clean_query = re.sub(
        r'(?i)(\b(19|20)\d{2}\b|FHD|HD|UHD|4K|1080p|720p|مترجم|مدبلج|مسلسل|فيلم|حصريا|كامل)', '', series_name)
    clean_query = re.sub(r'(?i)(S\d{1,2}|E\d{1,2})', '', clean_query)
    clean_query = re.sub(r'[\[\]\(\)\-\|_]', ' ', clean_query)
    clean_query = " ".join(clean_query.split())

    from .utils import read_tmdb_api_key
    tmdb_key = read_tmdb_api_key()

    try:
        tmdb_lang = config.plugins.LukaTV.tmdb_language.value
    except Exception:
        tmdb_lang = "en-US"

    url = f"https://api.themoviedb.org/3/search/tv?api_key={tmdb_key}&query={urllib.parse.quote(clean_query)}&language={tmdb_lang}"
    try:
        from .user_agents import get_global_user_agent
        req = urllib.request.Request(
            url, headers={"User-Agent": get_global_user_agent()})
        res = urllib.request.urlopen(req, timeout=3).read()
        data = json.loads(res.decode('utf-8'))
        if data.get("results"):
            best = data["results"][0]
            item_id = best.get("id")

            details_url = f"https://api.themoviedb.org/3/tv/{item_id}?api_key={tmdb_key}&append_to_response=credits&language={tmdb_lang}"
            req_d = urllib.request.Request(
                details_url, headers={"User-Agent": get_global_user_agent()})
            res_d = urllib.request.urlopen(req_d, timeout=3).read()
            details = json.loads(res_d.decode('utf-8'))

            try:
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(details, f, indent=4, ensure_ascii=False)
            except Exception:
                pass
            return details
    except Exception:
        pass
    return None


class LukaSeriesCategoriesScreen:
    def __new__(cls, session, *args, **kwargs):
        from Components.config import config
        try:
            view_style = config.plugins.LukaTV.category_view.value
        except Exception:
            view_style = "netflix"

        if view_style in ("netflix", "vstream"):
            from .netflix_browser import LukaNetflixCategoryScreen
            return LukaNetflixCategoryScreen(session, *args, category_type="series", **kwargs)
        elif view_style == "cards":
            return LukaSeriesCardsScreen(session, *args, **kwargs)
        else:
            return LukaSeriesCategoriesSimpleScreen(session, *args, **kwargs)


class LukaSeriesCardsScreen(Screen):
    skin_template = """
    <screen name="LukaSeriesCardsScreen" position="center,center" size="1920,1080" flags="wfNoBorder" backgroundColor="transparent">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <widget name="title_label" position="50,30" size="1400,90" font="Regular;60" halign="left" valign="center" transparent="1" />

        <widget name="page_info" position="1500,25" size="345,40" font="Regular;36" foregroundColor="#FFD700" halign="right" transparent="1" />
        <widget name="item_info" position="1500,70" size="345,40" font="Regular;36" foregroundColor="#00E5FF" halign="right" transparent="1" />

        <widget name="category_list" position="50,150" size="510,800" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel51050.png" transparent="1" />
        <eLabel position="570,150" size="5,800" backgroundColor="#222222" zPosition="2" />
        <widget name="scrollbar_thumb" position="570,150" size="5,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
        <widget name="row_beacon" position="36,156" size="8,38" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <eLabel position="1880,150" size="5,800" backgroundColor="#222222" zPosition="2" />
        <widget name="grid_scrollbar_thumb" position="1880,150" size="5,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />

        <widget name="card_highlight" position="0,0" size="316,396" backgroundColor="{theme_hex}" zPosition="1" cornerRadius="10" />

        <!-- Row 1 -->
        <widget name="card_bg_0" position="600,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_0" position="640,165" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_0" position="645,170" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_0" position="648,173" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_0" position="670,170" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_0" position="815,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_0" position="610,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_1" position="920,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_1" position="960,165" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_1" position="965,170" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_1" position="968,173" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_1" position="990,170" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_1" position="1135,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_1" position="930,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_2" position="1240,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_2" position="1280,165" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_2" position="1285,170" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_2" position="1288,173" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_2" position="1310,170" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_2" position="1455,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_2" position="1250,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_3" position="1560,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_3" position="1600,165" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_3" position="1605,170" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_3" position="1608,173" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_3" position="1630,170" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_3" position="1775,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_3" position="1570,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <!-- Row 2 -->
        <widget name="card_bg_4" position="600,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_4" position="640,575" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_4" position="645,580" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_4" position="648,583" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_4" position="670,580" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_4" position="815,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_4" position="610,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_5" position="920,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_5" position="960,575" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_5" position="965,580" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_5" position="968,583" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_5" position="990,580" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_5" position="1135,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_5" position="930,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_6" position="1240,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_6" position="1280,575" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_6" position="1285,580" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_6" position="1288,583" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_6" position="1310,580" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_6" position="1455,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_6" position="1250,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <widget name="card_bg_7" position="1560,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_img_7" position="1600,575" size="220,330" zPosition="3" alphatest="blend" scale="1" />
        <widget name="card_rate_bg_7" position="1605,580" size="66,25" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_bg.png" zPosition="4" alphatest="blend" />
        <widget name="card_rate_star_7" position="1608,583" size="20,20" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/rate_star.png" zPosition="5" alphatest="blend" />
        <widget name="card_rate_7" position="1630,580" size="41,25" font="Regular;20" foregroundColor="#FFFFFF" halign="left" valign="center" zPosition="5" transparent="1" />
        <widget name="card_fav_7" position="1775,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
        <widget name="card_txt_7" position="1570,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

        <!-- Footer Buttons -->
        <widget name="info" position="75,950" size="1770,45" font="Regular;36" halign="center" transparent="1" />
        <eLabel position="50,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="50,1054" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="50,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="320,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="320,1054" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="320,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="590,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="590,1054" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="590,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, api_client):
        from .asset_generator import apply_skin_background, CardHighlightAnimator, ListSelectionAnimator
        self.skin = apply_skin_background(
            self.skin_template, get_theme()).replace("{theme}", get_theme())
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.category_type = "series"
        self.cat_hide_type = f"{self.category_type}_categories"
        self.search_query = ""
        self.sort_az = False

        self["title_label"] = Label("TV Series")
        self["info"] = Label("Select a category.")
        self["page_info"] = Label("")
        self["item_info"] = Label("")

        self["key_green"] = Label("Sort A-Z")
        self["key_yellow"] = Label("FAV")
        self["key_blue"] = Label("Search")

        self.focus = "categories"
        self.fetch_seq = 0
        self.is_fetching = False
        self.fetching_category_id = None
        self.pending_focus_cards = False
        self.full_cards_data = []
        self.cards_data = []
        self.current_page = 0
        self.simple_top_row = 0
        self._simple_slot_posters = [None] * 8
        self.selected_card = 0
        self.items_per_page = 8
        self.updating_list = False

        self.card_bgs = []
        self.card_imgs = []
        self.card_txts = []
        self.card_ratings = []
        self.card_rate_bgs = []
        self.card_rate_stars = []
        self.card_favs = []
        self.picloads = []

        for i in range(8):
            self[f"card_bg_{i}"] = Pixmap()
            self[f"card_img_{i}"] = Pixmap()
            self[f"card_txt_{i}"] = Label()
            self[f"card_rate_{i}"] = Label()
            self[f"card_rate_bg_{i}"] = Pixmap()
            self[f"card_rate_star_{i}"] = Pixmap()
            self[f"card_fav_{i}"] = Pixmap()

            self.card_bgs.append(self[f"card_bg_{i}"])
            self.card_imgs.append(self[f"card_img_{i}"])
            self.card_txts.append(self[f"card_txt_{i}"])
            self.card_ratings.append(self[f"card_rate_{i}"])
            self.card_rate_bgs.append(self[f"card_rate_bg_{i}"])
            self.card_rate_stars.append(self[f"card_rate_star_{i}"])
            self.card_favs.append(self[f"card_fav_{i}"])

            pl = ePicLoad()
            pl.PictureData.get().append(lambda picInfo=None, idx=i: self.paint_poster_cb(idx))
            self.picloads.append(pl)

        self["card_highlight"] = Label()
        self["card_highlight"].hide()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["scrollbar_thumb"] = Label()
        self["grid_scrollbar_thumb"] = Label()

        self.highlight_animator = CardHighlightAnimator(self["card_highlight"])
        card_coords = [
            (600, 150), (920, 150), (1240, 150), (1560, 150),
            (600, 560), (920, 560), (1240, 560), (1560, 560)
        ]
        card_groups = []
        for i, (cx, cy) in enumerate(card_coords):
            card_groups.append([
                (self.card_bgs[i], cx, cy),
                (self.card_imgs[i], cx + 40, cy + 15),
                (self.card_rate_bgs[i], cx + 45, cy + 20),
                (self.card_rate_stars[i], cx + 48, cy + 23),
                (self.card_ratings[i], cx + 70, cy + 20),
                (self.card_favs[i], cx + 215, cy + 20),
                (self.card_txts[i], cx + 10, cy + 345),
            ])
        self.highlight_animator.bind_cards(card_groups)
        self.highlight_animator.bind_scrollbar(
            self["grid_scrollbar_thumb"], bar_x=1880, bar_y=150, bar_w=5, bar_h=800)

        from .res_utils import scale_coord
        self.categories = []
        self["category_list"] = MenuList(
            [], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["category_list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["category_list"].l.setItemHeight(scale_coord(50))
        self["category_list"].onSelectionChanged.append(self.category_changed)

        self.cat_animator = ListSelectionAnimator(
            self["category_list"], 510, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=570, sb_y=150, sb_w=5, sb_h=800)

        self["actions"] = ActionMap(["SetupActions", "DirectionActions", "ColorActions", "ChannelSelectBaseActions", "MenuActions"], {
            "ok": self.ok_pressed,
            "cancel": self.cancel_pressed,
            "left": self.go_left,
            "right": self.go_right,
            "up": self.go_up,
            "down": self.go_down,
            "nextBouquet": self.page_up,
            "prevBouquet": self.page_down,
            "green": self.toggle_sort,
            "yellow": self.toggle_fav,
            "blue": self.open_search,
            "menu": self.open_hide_menu
        }, -1)

        self.fetch_timer = eTimer()
        self.fetch_timer.callback.append(self.load_category_items)

        self.info_timer = eTimer()
        self.info_timer.callback.append(self.reset_info_text)

        self.onLayoutFinish.append(self.populate_categories)

    def populate_categories(self):
        raw = self.api_client.get_series_categories() or []
        hidden_urls = set(get_hidden_items(self.cat_hide_type))

        self.categories = [
            {"id": "fav", "name": "Favorites", "type": "folder_favorites"},
            {"id": "hist", "name": "History", "type": "folder_history"},
            {"id": "last", "name": "Last Added", "type": "folder_last_added"},
            {"id": "all", "name": "All Series", "type": "category"}
        ]

        for c in raw:
            cat_id = str(c.get("id", ""))
            unique_url = f"cat://series/{cat_id}"
            if unique_url not in hidden_urls:
                self.categories.append(
                    {"id": cat_id, "name": c.get("name"), "type": "category"})

        self.render_categories()
        self.category_changed()

    def render_categories(self):
        self.updating_list = True
        list_data = []
        for cat in self.categories:
            list_data.append(build_split_cat_entry(cat.get("name"), cat))

        self["category_list"].setList(list_data)
        self.updating_list = False
        self.update_scrollbar()

    def update_scrollbar(self):
        total = len(self.categories)
        idx = self["category_list"].getSelectedIndex() if self.get("category_list") else 0
        if hasattr(self, "cat_animator") and self.cat_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 16
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(570)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def update_grid_scrollbar(self):
        if is_simple_grid():
            simple_grid_update_scrollbar(self)
            return
        if not self.get("grid_scrollbar_thumb") or not self["grid_scrollbar_thumb"].instance:
            return
        total = len(self.cards_data)
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(1880)
        bar_w = scale_coord(5)
        if total <= 8:
            if not getattr(self, "_grid_sb_full", False):
                if hasattr(self, "highlight_animator"):
                    self.highlight_animator.set_scrollbar_target(bar_y, bar_h)
                else:
                    self["grid_scrollbar_thumb"].instance.move(
                        ePoint(bar_x, bar_y))
                    self["grid_scrollbar_thumb"].instance.resize(
                        eSize(bar_w, bar_h))
                    self["grid_scrollbar_thumb"].show()
                self._grid_sb_full = True
            return
        self._grid_sb_full = False

        total_rows = math.ceil(total / 4.0)
        visible_rows = 2.0
        thumb_height = max(scale_coord(40), int(
            bar_h * (visible_rows / total_rows)))
        scroll_range = bar_h - thumb_height

        current_row = (self.current_page * 2) + \
            (1 if self.selected_card >= 4 else 0)
        max_scroll_row = total_rows - visible_rows

        percent = float(current_row) / \
            max_scroll_row if max_scroll_row > 0 else 0
        percent = min(1.0, max(0.0, percent))

        thumb_y = bar_y + int(percent * scroll_range)
        if getattr(self, "_last_grid_thumb_y", -1) != thumb_y or getattr(self, "_last_grid_thumb_h", -1) != thumb_height:
            self._last_grid_thumb_y = thumb_y
            self._last_grid_thumb_h = thumb_height
            if hasattr(self, "highlight_animator"):
                self.highlight_animator.set_scrollbar_target(thumb_y, thumb_height)
            else:
                self["grid_scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
                self["grid_scrollbar_thumb"].instance.resize(
                    eSize(bar_w, thumb_height))
                self["grid_scrollbar_thumb"].show()

    def category_changed(self):
        if self.updating_list:
            return
        self.update_scrollbar()
        if self.focus == "categories":
            from Components.config import config
            try:
                load_mode = config.plugins.LukaTV.category_item_load.value
            except Exception:
                try:
                    load_mode = config.plugins.LukaTV.grid_poster_load.value
                except Exception:
                    load_mode = "auto"

            current = self["category_list"].getCurrent()
            curr_id = str(current[0].get("id")) if current else None
            cat_name = current[0].get(
                "name", "category") if current else "category"

            if load_mode == "manual":
                self.fetch_timer.stop()
                if getattr(self, "loaded_category_id", None) != curr_id:
                    self.clear_cards()
                    self["info"].setText(
                        f"Press OK or RIGHT to view {cat_name}")
            else:
                if getattr(self, "loaded_category_id", None) != curr_id:
                    self.fetch_timer.start(250, True)

    def load_category_items(self):
        current = self["category_list"].getCurrent()
        if not current:
            return
        self.fetch_timer.stop()
        cat_id = str(current[0].get("id"))
        self.is_fetching = True
        self.fetching_category_id = cat_id
        self.fetch_seq += 1
        seq = self.fetch_seq
        self.full_cards_data = []
        self.cards_data = []
        self.clear_cards()
        self.search_query = ""
        self["title_label"].setText("TV Series")
        self.loaded_category_id = cat_id

        acc_key = getattr(self.api_client, "account_key", "")
        cached = None
        if cat_id not in ["fav", "hist"]:
            cached = get_category_cache("series", cat_id, acc_key)

        self["info"].setText("Loading items...")
        threading.Thread(target=self._fetch_items_thread,
                         args=(seq, cat_id, cached)).start()

    def _fetch_items_thread(self, seq, cat_id, cached=None):
        if seq != self.fetch_seq:
            return

        data = []
        acc_key = getattr(self.api_client, "account_key", "")
        try:
            if cached is not None:
                data = cached
            elif cat_id == "fav":
                data = load_user_data(self.api_client).get(
                    "series", {}).get("favorites", [])
            elif cat_id == "hist":
                data = load_user_data(self.api_client).get(
                    "series", {}).get("history", [])
            elif cat_id == "last":
                cached_last = get_category_cache("series", "last", acc_key)
                if cached_last:
                    data = cached_last
                else:
                    all_m = self.api_client.get_series(
                        "all") or self.api_client.get_series(None) or []
                    try:
                        all_m.sort(key=lambda x: int(
                            x.get("last_modified", x.get("added", 0)) or 0), reverse=True)
                    except Exception:
                        pass
                    data = all_m[:100]
                    if data:
                        save_category_cache("series", "last", data, acc_key)
            else:
                target_id = None if cat_id == "all" else cat_id
                data = self.api_client.get_series(target_id) or []
                if data:
                    save_category_cache("series", cat_id, data, acc_key)
        except Exception as e:
            print(f"[LukaTV] Error fetching series for cat {cat_id}: {e}")
            data = []

        if seq != self.fetch_seq:
            return

        # Pre-filter in background thread to prevent GUI thread freezing on huge packages
        valid_items = []
        try:
            current_user_data = load_user_data(self.api_client)
            hidden_urls = set(get_hidden_items(
                self.category_type, current_user_data, api_client=self.api_client))

            for m in data:
                persistent_url = f"series://{m.get('series_id')}"
                if persistent_url in hidden_urls:
                    continue
                m["_persistent_url"] = persistent_url
                m["url"] = persistent_url
                valid_items.append(m)
        except Exception as e:
            print(f"[LukaTV] Error pre-filtering series: {e}")

        if seq != self.fetch_seq:
            return

        reactor.callFromThread(self.process_incoming_data,
                               seq, cat_id, valid_items, True)

    def process_incoming_data(self, seq, cat_id, data, is_prefiltered=False):
        if seq != self.fetch_seq:
            return

        self.is_fetching = False
        current = self["category_list"].getCurrent()
        if not current or str(current[0].get("id")) != str(cat_id):
            return

        if not is_prefiltered:
            current_user_data = load_user_data(self.api_client)
            hidden_urls = set(get_hidden_items(
                self.category_type, current_user_data, api_client=self.api_client))

            valid_items = []
            for m in data:
                persistent_url = f"series://{m.get('series_id')}"
                if persistent_url in hidden_urls:
                    continue
                m["_persistent_url"] = persistent_url
                m["url"] = persistent_url
                valid_items.append(m)
        else:
            valid_items = data

        self.full_cards_data = valid_items
        self.apply_search_and_sort()
        if getattr(self, "pending_focus_cards", False):
            self.pending_focus_cards = False
            if self.cards_data:
                self.focus = "cards"
                if hasattr(self, "cat_animator"):
                    self.cat_animator.stop()
                self.selected_card = 0
                self.update_highlight()

    def apply_search_and_sort(self):
        filtered = []
        for m in self.full_cards_data:
            if self.search_query and self.search_query not in m.get("name", "").lower():
                continue
            filtered.append(m)

        if self.sort_az:
            filtered.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        self.cards_data = filtered
        self.current_page = 0
        self.simple_top_row = 0
        self._simple_slot_posters = [None] * 8
        self.selected_card = 0

        total = len(self.cards_data)
        self["item_info"].setText(f"{total} items")
        if total == 0:
            current = self["category_list"].getCurrent()
            cat_name = current[0].get(
                "name", "category") if current else "category"
            self["info"].setText(f"No series found in {cat_name}")
        else:
            self["info"].setText("Press RIGHT to browse cards. OK to select.")
        self.render_page()

    def clear_cards(self):
        self._simple_slot_posters = [None] * 8
        for i in range(8):
            self.card_bgs[i].hide()
            self.card_imgs[i].hide()
            self.card_ratings[i].hide()
            self.card_rate_bgs[i].hide()
            self.card_rate_stars[i].hide()
            self.card_favs[i].hide()
            self.card_txts[i].setText("")
        self["card_highlight"].hide()
        if self.get("grid_scrollbar_thumb"):
            self["grid_scrollbar_thumb"].hide()

    def render_page(self):
        simple = is_simple_grid()
        if not simple:
            self.clear_cards()
        total = len(self.cards_data)
        if total == 0:
            if simple:
                self.clear_cards()
            self["page_info"].setText("")
            return

        if simple:
            total_rows = max(1, (total + 3) // 4)
            self["page_info"].setText(
                f"Row {self.simple_top_row + 1}/{total_rows}")
            start_idx = simple_grid_start_idx(self)
        else:
            total_pages = max(1, ((total - 1) // self.items_per_page) + 1)
            self["page_info"].setText(
                f"Page {self.current_page + 1}/{total_pages}")
            start_idx = self.current_page * self.items_per_page

        for i in range(8):
            data_idx = start_idx + i
            if data_idx < total:
                item = self.cards_data[data_idx]
                raw_name = item.get("name", "Unknown")
                s_info = clean_series_title_and_info(raw_name)
                clean_name = s_info["clean_title"]
                item["_clean_title"] = clean_name
                item["_series_info"] = s_info
                self.card_bgs[i].show()
                self.card_txts[i].setText(clean_name)

                rating = item.get("rating") or item.get("rating_5based")

                # FIX: Read rating from Global HDD imovie Cache if missing!
                if not rating or float(rating) == 0:
                    cache_file = os.path.join(
                        storage.imovie_folder, f"{clean_name}.json")
                    if os.path.exists(cache_file):
                        try:
                            import json
                            with open(cache_file, "r", encoding="utf-8") as f:
                                c_data = json.load(f)
                                rating = c_data.get("vote_average", 0)
                        except Exception:
                            pass

                has_rating = False
                if rating:
                    try:
                        r_val = float(rating)
                        if r_val > 0:
                            has_rating = True
                            self.card_rate_bgs[i].show()
                            self.card_rate_stars[i].show()
                            self.card_ratings[i].setText(f"{r_val:.1f}")
                            self.card_ratings[i].show()
                    except Exception:
                        pass
                if simple and not has_rating:
                    self.card_rate_bgs[i].hide()
                    self.card_rate_stars[i].hide()
                    self.card_ratings[i].hide()

                if is_favorite(self.category_type, item.get("_persistent_url", "")):
                    self.card_favs[i].show()
                elif simple:
                    self.card_favs[i].hide()

                poster_url = item.get("poster") or item.get("stream_icon")
                from .asset_generator import get_default_card_path
                fallback_path = get_default_card_path()

                if poster_url:
                    local_path = get_image_path(poster_url, raw_name, "poster")
                    if os.path.exists(local_path) and os.path.getsize(local_path) > 100:
                        if not simple or self._simple_slot_posters[i] != local_path:
                            self._simple_slot_posters[i] = local_path
                            self.load_poster_native(i, local_path)
                    else:
                        if not simple or self._simple_slot_posters[i] != fallback_path:
                            self._simple_slot_posters[i] = fallback_path
                            self.load_poster_native(i, fallback_path)
                        download_image(poster_url, raw_name, lambda path, idx=i: self.load_poster_native(
                            idx, path), "poster", local_path)
                else:
                    if not simple or self._simple_slot_posters[i] != fallback_path:
                        self._simple_slot_posters[i] = fallback_path
                        self.load_poster_native(i, fallback_path)
            elif simple:
                simple_grid_hide_slot(self, i)

        vis_count = max(0, min(8, total - start_idx))
        if not simple and hasattr(self, "highlight_animator"):
            self.highlight_animator.trigger_cascade(vis_count)

        if self.focus == "cards":
            self.update_highlight()
            self.update_grid_scrollbar()

    def load_poster_native(self, idx, path):
        if not (path and os.path.exists(path) and os.path.getsize(path) > 100):
            from .asset_generator import get_default_card_path
            path = get_default_card_path()
        if os.path.exists(path):
            try:
                if idx < len(self.card_imgs) and self.card_imgs[idx].instance:
                    sz = self.card_imgs[idx].instance.size()
                    w = sz.width() or scale_coord(220)
                    h = sz.height() or scale_coord(330)
                else:
                    w = scale_coord(220)
                    h = scale_coord(330)
                self.picloads[idx].setPara((w, h, 1, 1, False, 1, "#00000000"))
                self.picloads[idx].startDecode(path)
            except Exception:
                pass

    def paint_poster_cb(self, idx):
        ptr = self.picloads[idx].getData()
        if ptr:
            self.card_imgs[idx].instance.setPixmap(ptr)
            if hasattr(self.card_imgs[idx].instance, "setScale"):
                self.card_imgs[idx].instance.setScale(1)
            self.card_imgs[idx].show()
        else:
            from .asset_generator import get_default_card_path
            fallback_path = get_default_card_path()
            if fallback_path and os.path.exists(fallback_path):
                try:
                    self.picloads[idx].startDecode(fallback_path)
                except Exception:
                    pass

    def update_highlight(self):
        if is_simple_grid():
            simple_grid_update_highlight(self)
        else:
            coords = [
                (600, 150), (920, 150), (1240, 150), (1560, 150),
                (600, 560), (920, 560), (1240, 560), (1560, 560)
            ]
            if 0 <= self.selected_card < len(coords):
                x, y = coords[self.selected_card]
                if hasattr(self, "highlight_animator"):
                    self.highlight_animator.update_selection(
                        x, y, 300, 380, slot_idx=self.selected_card)
                if hasattr(self, "cat_animator"):
                    self.cat_animator.set_beacon_zone(x - 16, y + 18)

        if self.focus == "cards" and self.cards_data:
            data_idx = simple_grid_selected_idx(self)
            if data_idx < len(self.cards_data):
                item = self.cards_data[data_idx]
                s_info = item.get("_series_info") or clean_series_title_and_info(
                    item.get("name", ""))
                c_title = s_info.get("clean_title", item.get("name", ""))
                meta_parts = []
                if s_info.get("lang"):
                    meta_parts.append(f"[{s_info['lang']}]")
                if s_info.get("season_str"):
                    meta_parts.append(s_info["season_str"])
                if s_info.get("year"):
                    meta_parts.append(f"({s_info['year']})")
                meta_str = "  ".join(meta_parts)
                self["info"].setText(
                    f"{c_title}  {meta_str}" if meta_str else c_title)

        self.update_grid_scrollbar()

    def go_left(self):
        if self.focus == "cards":
            if self.selected_card % 4 == 0:
                self.focus = "categories"
                if hasattr(self, "highlight_animator"):
                    self.highlight_animator.stop()
                if hasattr(self, "cat_animator"):
                    self.cat_animator.handle_selection(
                        self["category_list"].getSelectedIndex(), len(self.categories))
                self["card_highlight"].hide()
            else:
                self.selected_card -= 1
                self.update_highlight()

    def go_right(self):
        if self.focus == "categories":
            current = self["category_list"].getCurrent()
            curr_id = str(current[0].get("id")) if current else None
            if not curr_id:
                return

            if getattr(self, "is_fetching", False) and getattr(self, "fetching_category_id", None) == curr_id:
                self.pending_focus_cards = True
                self["info"].setText("Loading items... (will open when ready)")
                return

            if not self.cards_data or getattr(self, "loaded_category_id", None) != curr_id:
                self.pending_focus_cards = True
                self.load_category_items()
            elif self.cards_data:
                self.focus = "cards"
                if hasattr(self, "cat_animator"):
                    self.cat_animator.stop()
                self.selected_card = 0
                self.update_highlight()
        elif self.focus == "cards":
            if (self.selected_card + 1) % 4 != 0 and (simple_grid_start_idx(self) + self.selected_card + 1) < len(self.cards_data):
                self.selected_card += 1
                self.update_highlight()

    def go_up(self):
        if self.focus == "categories":
            self["category_list"].instance.moveSelection(
                self["category_list"].instance.moveUp)
        elif self.focus == "cards":
            if is_simple_grid():
                simple_grid_move_up(self)
                return
            if self.selected_card >= 4:
                self.selected_card -= 4
                self.update_highlight()
            elif self.current_page > 0:
                self.current_page -= 1
                self.selected_card += 4
                self.render_page()

    def go_down(self):
        if self.focus == "categories":
            self["category_list"].instance.moveSelection(
                self["category_list"].instance.moveDown)
        elif self.focus == "cards":
            if is_simple_grid():
                simple_grid_move_down(self)
                return
            if self.selected_card < 4:
                if (self.current_page * 8 + self.selected_card + 4) < len(self.cards_data):
                    self.selected_card += 4
                else:
                    max_idx_on_page = (len(self.cards_data) - 1) % 8
                    self.selected_card = max_idx_on_page
                self.update_highlight()
            else:
                max_pages = ((len(self.cards_data) - 1) // 8)
                if self.current_page < max_pages:
                    self.current_page += 1
                    self.selected_card -= 4
                    max_idx_on_new_page = (
                        len(self.cards_data) - 1) % 8 if self.current_page == max_pages else 7
                    if self.selected_card > max_idx_on_new_page:
                        self.selected_card = max_idx_on_new_page
                    self.render_page()

    def page_up(self):
        if self.focus == "categories":
            self["category_list"].instance.moveSelection(
                self["category_list"].instance.pageUp)
            self.category_changed()
        elif self.focus == "cards":
            if is_simple_grid():
                simple_grid_page_up(self)
                return
            max_pages = ((len(self.cards_data) - 1) // 8)
            if self.current_page < max_pages:
                self.current_page += 1
                max_idx_on_new_page = (
                    len(self.cards_data) - 1) % 8 if self.current_page == max_pages else 7
                if self.selected_card > max_idx_on_new_page:
                    self.selected_card = max_idx_on_new_page
                self.render_page()

    def page_down(self):
        if self.focus == "categories":
            self["category_list"].instance.moveSelection(
                self["category_list"].instance.pageDown)
            self.category_changed()
        elif self.focus == "cards":
            if is_simple_grid():
                simple_grid_page_down(self)
                return
            if self.current_page > 0:
                self.current_page -= 1
                self.render_page()

    def reset_info_text(self):
        self["info"].setText("Press RIGHT to browse cards. OK to select.")

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self.apply_search_and_sort()

    def toggle_fav(self):
        if self.focus == "cards" and self.cards_data:
            item = self.cards_data[simple_grid_selected_idx(self)]
            toggle_favorite(self.category_type, item,
                            api_client=self.api_client)
            self["info"].setText(f"Favorites updated: {item.get('name')}")
            self.info_timer.start(2500, True)
            self.render_page()

    def open_search(self):
        self.session.openWithCallback(
            self.search_callback, VirtualKeyBoard, title="Search TV Series:", text=self.search_query)

    def search_callback(self, search_text):
        if search_text is not None:
            self.search_query = search_text.strip().lower()
            self["title_label"].setText(
                f"TV Series (Search: {self.search_query})" if self.search_query else "TV Series")
            self.apply_search_and_sort()

    def open_hide_menu(self):
        if not self.categories:
            return
        hideable_items = [{"name": c.get("name", "Unknown"), "url": f"cat://series/{c.get('id')}", "stream_id": str(
            c.get("id"))} for c in self.categories if c.get("type") == "category" and c.get("id") != "all"]
        self.session.openWithCallback(
            self.on_hide_menu_closed, LukaTVHideItemsScreen, self.cat_hide_type, hideable_items, self.api_client)

    def on_hide_menu_closed(self, changed=False):
        if changed:
            self.populate_categories()

    def ok_pressed(self):
        if self.focus == "categories":
            current = self["category_list"].getCurrent()
            curr_id = str(current[0].get("id")) if current else None
            if not curr_id:
                return

            if getattr(self, "is_fetching", False) and getattr(self, "fetching_category_id", None) == curr_id:
                self.pending_focus_cards = True
                self["info"].setText("Loading items... (will open when ready)")
                return

            if not self.cards_data or getattr(self, "loaded_category_id", None) != curr_id:
                self.pending_focus_cards = True
                self.load_category_items()
            else:
                self.go_right()
        elif self.focus == "cards":
            data_idx = simple_grid_selected_idx(self)
            if data_idx < len(self.cards_data):
                self.open_seasons(self.cards_data[data_idx])

    def open_seasons(self, item_data=None):
        if item_data is None:
            return
        add_to_history(self.category_type, item_data,
                       api_client=self.api_client)

        raw_name = item_data.get("name", "Unknown")
        s_info = item_data.get(
            "_series_info") or clean_series_title_and_info(raw_name)
        clean_name = s_info.get("clean_title", raw_name)

        # Pull or cache series-level TMDB metadata and forward it into seasons
        tmdb_data = get_cached_series_tmdb(item_data.get(
            "series_id"), clean_name) or {}
        self.session.open(LukaSeasonsScreen, self.api_client, item_data.get("series_id"), clean_name,
                          item_data.get("poster", "") or item_data.get(
                              "stream_icon", ""), tmdb_data,
                          series_info=s_info)

    def cancel_pressed(self):
        if self.focus == "cards":
            self.focus = "categories"
            if hasattr(self, "highlight_animator"):
                self.highlight_animator.stop()
            if hasattr(self, "cat_animator"):
                self.cat_animator.start()
            self["card_highlight"].hide()
            self.render_categories()
        else:
            self.fetch_timer.stop()
            if hasattr(self, "highlight_animator"):
                self.highlight_animator.stop()
            if hasattr(self, "cat_animator"):
                self.cat_animator.stop()
            self.close()


class LukaSeriesCategoriesSimpleScreen(Screen):
    def __init__(self, session, api_client):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.category_type = "series"
        self.cat_hide_type = f"{self.category_type}_categories"
        self.sort_az = False
        self.raw_categories = []

        self["title_label"] = Label("TV Series - Categories")
        self["page_info"] = Label("")
        self["item_info"] = Label("")
        self["info"] = Label(
            "Press OK: Select | GREEN: Sort A-Z | MENU: Hide Categories")
        self["key_green"] = Label("Sort A-Z")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label("")

        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["poster"] = Pixmap()
        self["poster"].hide()
        self["tmdb_title"] = Label("")
        self["tmdb_stars"] = Label("")
        self["tmdb_year"] = Label("")
        self["tmdb_runtime"] = Label("")
        self["tmdb_parental"] = Label("")
        self["tmdb_genre"] = Label("")
        self["tmdb_cast"] = Label("")
        self["tmdb_plot"] = Label("")

        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self.list = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 510, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=570, sb_y=150, sb_w=5, sb_h=800
        )
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(["SetupActions", "ColorActions", "MenuActions"], {
            "ok": self.item_selected,
            "cancel": self.close,
            "green": self.toggle_sort,
            "menu": self.open_hide_menu
        }, -1)
        self.onLayoutFinish.append(self.populate_list)

    def populate_list(self):
        if self.api_client:
            self.raw_categories = self.api_client.get_series_categories() or []
        self.render_list()

    def render_list(self):
        self.list = []
        hidden_urls = set(get_hidden_items(self.cat_hide_type))

        self.list.append(build_narrow_list_entry(
            "Favorites", {"type": "folder_favorites"}, is_fav=True))
        self.list.append(build_narrow_list_entry(
            "History", {"type": "folder_history"}))
        self.list.append(build_narrow_list_entry(
            "Last Added", {"type": "folder_last_added"}))
        self.list.append(build_narrow_list_entry("All Series", {
                         "type": "category", "id": "all", "name": "All Series"}))

        valid_cats = []
        for cat in self.raw_categories:
            cat_id = str(cat.get("id", ""))
            unique_url = f"cat://series/{cat_id}"
            if unique_url not in hidden_urls:
                valid_cats.append(cat)

        if self.sort_az:
            valid_cats.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        for cat in valid_cats:
            item_data = {"type": "category", "id": cat.get(
                "id"), "name": cat.get("name")}
            self.list.append(build_narrow_list_entry(
                cat.get("name", "Unknown"), item_data))

        self["list"].setList(self.list)
        self.update_scrollbar()

    def update_scrollbar(self):
        total = len(self.list)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 16
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(570)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self.render_list()

    def open_hide_menu(self):
        if not self.raw_categories:
            return
        hideable_items = [{"name": c.get("name", "Unknown"), "url": f"cat://series/{c.get('id')}",
                           "stream_id": str(c.get("id"))} for c in self.raw_categories]
        self.session.openWithCallback(
            self.on_hide_menu_closed, LukaTVHideItemsScreen, self.cat_hide_type, hideable_items, self.api_client)

    def on_hide_menu_closed(self, changed=False):
        if changed:
            self.render_list()

    def item_selected(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        item_type = item_data.get("type")

        if item_type == "folder_favorites":
            self.session.open(LukaSeriesListScreen, self.api_client,
                              mode="favorites", title="Favorite Series")
        elif item_type == "folder_history":
            self.session.open(LukaEpisodesScreen, self.api_client,
                              mode="history", title="Episode History")
        elif item_type == "folder_last_added":
            self.session.open(LukaSeriesListScreen, self.api_client,
                              mode="last_added", title="Last Added Series")
        elif item_type == "category":
            self.session.open(LukaSeriesListScreen, self.api_client, mode="category",
                              category_id=item_data.get("id"), title=item_data.get("name", "Series"))


class LukaSeriesListScreen(Screen):
    def __init__(self, session, api_client, mode="category", category_id=None, title="TV Shows"):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.mode = mode
        self.category_id = category_id
        self.screen_title = title
        self.category_type = "series"
        self.search_query = ""
        self.sort_az = False

        self.poster_timer = eTimer()
        self.poster_timer.callback.append(self.delayed_poster_load)
        self.tmdb_timer = eTimer()
        self.tmdb_timer.callback.append(self.fetch_tmdb_data)
        self.current_poster_data = None
        self.current_tmdb_query = ""
        self.current_tmdb_data = {}

        self["title_label"] = Label(self.screen_title)
        self["page_info"] = Label("")
        self["item_info"] = Label("")
        self["info"] = Label(
            "Press OK for seasons. GREEN: Sort | YELLOW: Fav | BLUE: Search | MENU: Hide")

        self["key_green"] = Label("Sort A-Z")
        self["key_yellow"] = Label("FAV")
        self["key_blue"] = Label("Search")

        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["poster"] = Pixmap()
        self["poster"].hide()

        self["tmdb_title"] = Label("")
        self["tmdb_stars"] = Label("")
        self["tmdb_year"] = Label("")
        self["tmdb_runtime"] = Label("")
        self["tmdb_parental"] = Label("")
        self["tmdb_genre"] = Label("")
        self["tmdb_cast"] = Label("")
        self["tmdb_plot"] = Label("")

        self["series_lang"] = Label("")
        self["series_season"] = Label("")
        self["series_episode"] = Label("")

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self.paint_poster_cb)

        self.list = []
        self.raw_series = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        from .asset_generator import ListSelectionAnimator
        self.list_animator = ListSelectionAnimator(
            self["list"], 510, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=570, sb_y=150, sb_w=5, sb_h=800,
            inspector_widgets=[
                (self["poster"], 620, 150, 16, 9),
                (self["tmdb_title"], 950, 150, 18, 0),
                (self["tmdb_stars"], 950, 220, 14, 0),
                (self["tmdb_year"], 1120, 220, 14, 0),
                (self["tmdb_genre"], 950, 280, 12, 0),
                (self["tmdb_cast"], 950, 340, 10, 0),
                (self["series_lang"], 950, 430, 12, 0),
                (self["series_season"], 1110, 430, 12, 0),
                (self["tmdb_plot"], 620, 620, 10, 0),
            ]
        )
        self["list"].onSelectionChanged.append(self.selection_changed)
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(["SetupActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"], {
            "ok": self.item_selected,
            "cancel": self.close,
            "green": self.toggle_sort,
            "yellow": self.toggle_fav,
            "blue": self.open_search,
            "menu": self.open_hide_menu,
            "nextBouquet": self.page_up,
            "prevBouquet": self.page_down
        }, -1)
        self.onLayoutFinish.append(self.load_series)

    def load_series(self):
        self["info"].setText("Downloading series... Please wait.")
        if self.mode == "favorites":
            data = load_user_data(self.api_client)
            self.raw_series = data.get(
                self.category_type, {}).get("favorites", [])
            self.render_list()
        elif self.mode == "history":
            data = load_user_data(self.api_client)
            self.raw_series = data.get(
                self.category_type, {}).get("history", [])
            self.render_list()
        elif self.mode == "last_added" and self.api_client:
            threading.Thread(target=self._fetch_last_added_thread).start()
        elif self.mode == "category" and self.api_client:
            threading.Thread(target=self._fetch_series_thread).start()
        else:
            self.render_list()

    def _fetch_last_added_thread(self):
        all_s = self.api_client.get_series(
            "all") or self.api_client.get_series(None) or []
        if all_s:
            try:
                all_s.sort(key=lambda x: int(
                    x.get("last_modified", x.get("added", 0)) or 0), reverse=True)
            except Exception:
                pass
            self.raw_series = all_s[:20]
        reactor.callFromThread(self.render_list)

    def _fetch_series_thread(self):
        cat = None if self.category_id == "all" else self.category_id
        self.raw_series = self.api_client.get_series(cat) or []
        reactor.callFromThread(self.render_list)

    def render_list(self):
        self["info"].setText(
            "Press OK for seasons. GREEN: Sort | YELLOW: Fav | BLUE: Search | MENU: Hide")
        current_user_data = load_user_data(self.api_client)
        hidden_urls = set(get_hidden_items(
            self.category_type, current_user_data, api_client=self.api_client))
        favs = {f.get("url") for f in current_user_data.get(
            self.category_type, {}).get("favorites", [])}

        valid_items = []
        for s in self.raw_series:
            name = s.get("name", "Unknown")
            if self.search_query and self.search_query not in name.lower():
                continue
            persistent_url = f"series://{s.get('series_id')}"
            if persistent_url in hidden_urls:
                continue
            s["_persistent_url"] = persistent_url
            valid_items.append(s)

        if self.sort_az:
            valid_items.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        self.list = []
        for s in valid_items:
            raw = s.get("name", "Unknown")
            s_info = clean_series_title_and_info(raw)
            clean_t = s_info["clean_title"]
            s["_clean_title"] = clean_t
            s["_series_info"] = s_info
            entry = build_narrow_list_entry(
                clean_t,
                {
                    "type": "series",
                    "series_id": s.get("series_id"),
                    "name": clean_t,
                    "raw_name": raw,
                    "series_info": s_info,
                    "poster": s.get("poster") or s.get("stream_icon") or s.get("icon") or "",
                    "url": s["_persistent_url"]
                },
                is_fav=(s["_persistent_url"] in favs)
            )
            self.list.append(entry)

        if not self.list:
            self["info"].setText("No series found.")
        self["list"].setList(self.list)
        self.selection_changed()

    def update_scrollbar(self):
        total = len(self.list)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 16
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(570)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def selection_changed(self):
        self.update_scrollbar()
        current = self["list"].getCurrent()
        idx = self["list"].getSelectedIndex()
        total = len(self.list)

        if total > 0:
            items_per_page = 16
            current_page = (idx // items_per_page) + 1
            total_pages = max(1, ((total - 1) // items_per_page) + 1)
            self["page_info"].setText(f"Page {current_page}/{total_pages}")
            self["item_info"].setText(f"{idx + 1}/{total} items")
        else:
            self["page_info"].setText("")
            self["item_info"].setText("0 items")

        if not current:
            self["key_yellow"].setText("FAV")
            return

        item_data = current[0]
        persistent_url = item_data.get("url", "")

        if is_favorite(self.category_type, persistent_url):
            self["key_yellow"].setText("UNFAV")
        else:
            self["key_yellow"].setText("FAV")

        poster_url = item_data.get("poster", "")
        raw_name = item_data.get(
            "raw_name") or item_data.get("name", "Unknown")
        s_info = item_data.get(
            "series_info") or clean_series_title_and_info(raw_name)

        self["poster"].hide()
        self.current_poster_data = (poster_url, raw_name)
        self.poster_timer.start(250, True)

        self["tmdb_title"].setText(s_info.get("clean_title", raw_name))
        self["series_lang"].setText(s_info.get("lang", ""))
        self["series_season"].setText(s_info.get("season_str", ""))
        self["series_episode"].setText(s_info.get("episode_str", ""))
        self["tmdb_stars"].setText("")
        self["tmdb_year"].setText(s_info.get("year") or "")
        self["tmdb_runtime"].setText("")
        self["tmdb_parental"].setText("")
        self["tmdb_genre"].setText("")
        self["tmdb_cast"].setText("")
        self["tmdb_plot"].setText("")

        self.current_tmdb_query = s_info.get("clean_title", raw_name)
        self.tmdb_timer.start(500, True)

    def fetch_tmdb_data(self):
        if not self.current_tmdb_query:
            return
        raw_name = self.current_tmdb_query
        threading.Thread(target=self._tmdb_worker, args=(raw_name,)).start()

    def _tmdb_worker(self, raw_name):
        import json
        import urllib.parse
        import urllib.request
        import os
        from Components.config import config

        clean_name, extracted_year = get_clean_title_and_year(raw_name)
        cache_file = os.path.join(storage.imovie_folder, f"{clean_name}.json")
        details = None

        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    details = json.load(f)
            except Exception:
                pass

        if not details:
            from .utils import read_tmdb_api_key
            tmdb_key = read_tmdb_api_key()

            try:
                tmdb_lang = config.plugins.LukaTV.tmdb_language.value
            except Exception:
                tmdb_lang = "en-US"

            query_encoded = urllib.parse.quote(clean_name)
            year_param = f"&first_air_date_year={extracted_year}" if extracted_year else ""
            url = f"https://api.themoviedb.org/3/search/tv?api_key={tmdb_key}&query={query_encoded}&language={tmdb_lang}{year_param}"
            try:
                from .user_agents import get_global_user_agent
                req = urllib.request.Request(
                    url, headers={"User-Agent": get_global_user_agent()})
                res = urllib.request.urlopen(req, timeout=3).read()
                data = json.loads(res.decode('utf-8'))

                if not data.get("results") and year_param:
                    fallback_url = f"https://api.themoviedb.org/3/search/tv?api_key={tmdb_key}&query={query_encoded}&language={tmdb_lang}"
                    req_fb = urllib.request.Request(
                        fallback_url, headers={"User-Agent": get_global_user_agent()})
                    res_fb = urllib.request.urlopen(req_fb, timeout=3).read()
                    data = json.loads(res_fb.decode('utf-8'))

                if data.get("results"):
                    best = data["results"][0]
                    item_id = best.get("id")

                    details_url = f"https://api.themoviedb.org/3/tv/{item_id}?api_key={tmdb_key}&append_to_response=credits&language={tmdb_lang}"
                    req_d = urllib.request.Request(
                        details_url, headers={"User-Agent": get_global_user_agent()})
                    res_d = urllib.request.urlopen(req_d, timeout=3).read()
                    details = json.loads(res_d.decode('utf-8'))

                    try:
                        with open(cache_file, "w", encoding="utf-8") as f:
                            json.dump(details, f, indent=4, ensure_ascii=False)
                    except Exception:
                        pass
            except Exception:
                pass

        if details:
            self.current_tmdb_data = details
            stars = f"★ {round(details.get('vote_average', 0), 1)}"
            year = details.get("first_air_date", "")
            if year:
                year = year.split("-")[0]
            seasons = details.get("number_of_seasons", 1)
            runtime_str = f"{seasons} Seasons" if seasons else ""
            genres = ", ".join([g.get("name")
                               for g in details.get("genres", [])])
            cast_list = details.get("credits", {}).get("cast", [])
            cast = "Cast: " + ", ".join([c.get("name")
                                        for c in cast_list[:6]]) if cast_list else ""
            plot = details.get("overview", "")

            reactor.callFromThread(
                self._update_tmdb_ui, stars, year, runtime_str, "TV-14", genres, cast, plot)

    def _update_tmdb_ui(self, stars, year, runtime, parental, genres, cast, plot):
        if stars:
            self["tmdb_stars"].setText(stars)
        if year:
            self["tmdb_year"].setText(year)
        if runtime:
            self["tmdb_runtime"].setText(runtime)
        self["tmdb_parental"].setText(parental)
        if genres:
            self["tmdb_genre"].setText(genres)
        if cast:
            self["tmdb_cast"].setText(cast)
        if plot:
            set_plot_text(self["tmdb_plot"], plot)

    def delayed_poster_load(self):
        if not self.current_poster_data:
            return
        poster_url, raw_name = self.current_poster_data
        from .asset_generator import get_default_card_path
        fallback_path = get_default_card_path()
        if poster_url and poster_url.startswith("http"):
            local_path = get_image_path(poster_url, raw_name, "poster")
            if os.path.exists(local_path) and os.path.getsize(local_path) > 100:
                self.show_poster(local_path)
            else:
                self.show_poster(fallback_path)
                from .image_cache import download_image
                download_image(poster_url, raw_name,
                               self.on_image_downloaded, "poster", local_path)
        else:
            self.show_poster(fallback_path)

    def on_image_downloaded(self, local_path):
        self.show_poster(local_path)

    def show_poster(self, local_path):
        if not (local_path and os.path.exists(local_path) and os.path.getsize(local_path) > 100):
            from .asset_generator import get_default_card_path
            local_path = get_default_card_path()
        if local_path and os.path.exists(local_path):
            self.picload.setPara(
                (scale_coord(300), scale_coord(450), 1, 1, False, 1, "#00000000"))
            self.picload.startDecode(local_path)

    def paint_poster_cb(self, picInfo=None):
        ptr = self.picload.getData()
        if ptr:
            self["poster"].instance.setPixmap(ptr)
            self["poster"].show()

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self.render_list()

    def page_up(self):
        self["list"].instance.moveSelection(self["list"].instance.pageUp)
        self.selection_changed()

    def page_down(self):
        self["list"].instance.moveSelection(self["list"].instance.pageDown)
        self.selection_changed()

    def open_search(self):
        self.session.openWithCallback(
            self.search_callback, VirtualKeyBoard, title="Search TV Series:", text=self.search_query)

    def search_callback(self, search_text):
        if search_text is not None:
            self.search_query = search_text.strip().lower()
            self["title_label"].setText(
                f"{self.screen_title} (Search: {self.search_query})" if self.search_query else self.screen_title)
            self.render_list()

    def toggle_fav(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        if item_data.get("type") == "series":
            toggle_favorite(self.category_type, item_data,
                            api_client=self.api_client)
            if is_favorite(self.category_type, item_data.get("url", ""), api_client=self.api_client):
                self["info"].setText(
                    f"Added to Favorites: {item_data.get('name')}")
                self["key_yellow"].setText("UNFAV")
            else:
                self["info"].setText(
                    f"Removed from Favorites: {item_data.get('name')}")
                self["key_yellow"].setText("FAV")

            if self.mode == "favorites":
                self.load_series()
            else:
                idx = self["list"].getSelectedIndex()
                self.render_list()
                self["list"].moveToIndex(idx)

    def open_hide_menu(self):
        if not self.raw_series:
            return
        hideable_items = [{"name": s.get("name", "Unknown"), "url": f"series://{s.get('series_id')}",
                           "stream_id": s.get("series_id")} for s in self.raw_series]
        self.session.openWithCallback(
            self.on_hide_menu_closed, LukaTVHideItemsScreen, self.category_type, hideable_items, self.api_client)

    def on_hide_menu_closed(self, changed=False):
        if changed:
            self.render_list()

    def item_selected(self):
        current = self["list"].getCurrent()
        if current:
            item_data = current[0]
            add_to_history(self.category_type, item_data,
                           api_client=self.api_client)

            raw_name = item_data.get("raw_name") or item_data.get("name")
            s_info = item_data.get(
                "series_info") or clean_series_title_and_info(raw_name)
            clean_name = s_info.get("clean_title", raw_name)

            # Pass cached series-level TMDB metadata forward into Seasons
            tmdb_data = self.current_tmdb_data or get_cached_series_tmdb(
                item_data.get("series_id"), clean_name) or {}
            self.session.open(LukaSeasonsScreen, self.api_client, item_data.get("series_id"), clean_name,
                              item_data.get("poster", "") or item_data.get(
                                  "stream_icon", ""), tmdb_data,
                              series_info=s_info)


class LukaSeasonsScreen:
    def __new__(cls, session, *args, **kwargs):
        from Components.config import config
        try:
            view_style = config.plugins.LukaTV.category_view.value
        except Exception:
            view_style = "netflix"

        if view_style in ("netflix", "vstream"):
            from .netflix_browser import LukaNetflixSeasonsScreen
            return LukaNetflixSeasonsScreen(session, *args, **kwargs)
        return LukaSeasonsSimpleScreen(session, *args, **kwargs)


class LukaSeasonsSimpleScreen(Screen):
    def __init__(self, session, api_client, series_id, series_name, poster_url="", tmdb_data=None, series_info=None):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.series_id = series_id
        self.raw_series_name = str(series_name or "")
        self.series_info = series_info or clean_series_title_and_info(
            self.raw_series_name)
        self.series_name = self.series_info.get("clean_title", self.raw_series_name)
        self.tmdb_data = tmdb_data or {}
        self.poster_url = poster_url or (
            f"https://image.tmdb.org/t/p/w500{self.tmdb_data['poster_path']}"
            if isinstance(self.tmdb_data, dict) and self.tmdb_data.get("poster_path") else ""
        )
        self._closed = False

        self["title_label"] = Label(f"{self.series_name} - Seasons")
        self["info"] = Label("Select a Season")
        self["page_info"] = Label("")
        self["item_info"] = Label("")
        self["key_green"] = Label("")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label("")

        self["series_lang"] = Label(self.series_info.get("lang", ""))
        self["series_season"] = Label(self.series_info.get("season_str", ""))
        self["series_episode"] = Label("")

        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["poster"] = Pixmap()
        self["poster"].hide()

        # Display Series-level metadata on Seasons Right Panel
        stars = f"★ {round(self.tmdb_data.get('vote_average', 0), 1)}" if self.tmdb_data.get(
            'vote_average') else ""
        year = self.tmdb_data.get("first_air_date", "").split(
            "-")[0] if self.tmdb_data.get("first_air_date") else ""
        seasons_num = self.tmdb_data.get("number_of_seasons", 1)
        runtime_str = f"{seasons_num} Seasons" if seasons_num else ""
        genres = ", ".join([g.get("name")
                           for g in self.tmdb_data.get("genres", [])])
        cast_list = self.tmdb_data.get("credits", {}).get("cast", [])
        cast = "Cast: " + ", ".join([c.get("name")
                                    for c in cast_list[:6]]) if cast_list else ""
        plot = self.tmdb_data.get("overview", "")

        self["tmdb_title"] = Label(self.series_name)
        self["tmdb_stars"] = Label(stars)
        self["tmdb_year"] = Label(year)
        self["tmdb_runtime"] = Label(runtime_str)
        self["tmdb_parental"] = Label("TV-14")
        self["tmdb_genre"] = Label(genres)
        self["tmdb_cast"] = Label(cast)
        self["tmdb_plot"] = Label(plot)

        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self.list = []
        self.raw_episodes = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 510, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=570, sb_y=150, sb_w=5, sb_h=800
        )
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onClose.append(self._on_close)

        self["actions"] = ActionMap(
            ["SetupActions"], {"ok": self.item_selected, "cancel": self.close}, -1)
        self.onLayoutFinish.append(self.load_seasons)

    def _on_close(self):
        self._closed = True
        if hasattr(self, "list_animator"):
            self.list_animator.stop()

    def load_seasons(self):
        self.list = []
        if self.api_client:
            seasons, self.raw_episodes = self.api_client.get_series_info(
                self.series_id)

            if not seasons and self.raw_episodes:
                self.bypass_timer = eTimer()
                self.bypass_timer.callback.append(self._open_episodes_bypass)
                self.bypass_timer.start(10, True)
                return

            for s in seasons:
                item_data = {
                    "type": "season",
                    "season_num": s.get("season_num"),
                    "name": s.get("name"),
                    "poster": s.get("poster") or self.poster_url,
                }
                self.list.append(build_narrow_list_entry(
                    s.get("name", f"Season {s.get('season_num')}"), item_data))

        self["list"].setList(self.list)
        self.update_scrollbar()

        from .asset_generator import get_default_card_path
        fallback_path = get_default_card_path()
        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self.paint_poster_cb)
        if self.poster_url:
            cached = ""
            for cand in (self.series_name, self.raw_series_name):
                if not cand:
                    continue
                cp = get_image_path(self.poster_url, cand, "poster")
                if cp and os.path.exists(cp) and os.path.getsize(cp) > 100:
                    cached = cp
                    break
            if cached:
                self._decode_poster(cached)
            else:
                self._decode_poster(fallback_path)
                from .image_cache import download_image
                local_path = get_image_path(self.poster_url, self.series_name or self.raw_series_name, "poster")
                download_image(
                    self.poster_url,
                    self.series_name or self.raw_series_name,
                    self._on_poster_downloaded,
                    "poster",
                    local_path,
                )
        else:
            self._decode_poster(fallback_path)

    def _on_poster_downloaded(self, path):
        if getattr(self, "_closed", True) or not hasattr(self, "picload"):
            return
        self._decode_poster(path)

    def _decode_poster(self, local_path):
        if getattr(self, "_closed", True) or not hasattr(self, "picload"):
            return
        if not (local_path and os.path.exists(local_path) and os.path.getsize(local_path) > 100):
            from .asset_generator import get_default_card_path
            local_path = get_default_card_path()
        if local_path and os.path.exists(local_path):
            self.picload.setPara(
                (scale_coord(300), scale_coord(450), 1, 1, False, 1, "#00000000"))
            self.picload.startDecode(local_path)

    def paint_poster_cb(self, picInfo=None):
        if getattr(self, "_closed", True) or "poster" not in self:
            return
        ptr = self.picload.getData()
        if ptr and self["poster"].instance:
            self["poster"].instance.setPixmap(ptr)
            self["poster"].show()

    def update_scrollbar(self):
        total = len(self.list)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 16
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(570)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def _open_episodes_bypass(self):
        self.session.openWithCallback(self.close, LukaEpisodesScreen, self.api_client, mode="season",
                                      episodes=self.raw_episodes, title=self.series_name, poster_url=self.poster_url,
                                      tmdb_data=self.tmdb_data, series_id=self.series_id, series_info=self.series_info,
                                      series_name=self.series_name)

    def item_selected(self):
        current = self["list"].getCurrent()
        if current:
            item_data = current[0]
            season_num = item_data.get("season_num")
            episodes_for_season = [
                ep for ep in self.raw_episodes if ep.get("season_num") == season_num]
            s_poster = item_data.get("poster") or self.poster_url
            self.session.open(LukaEpisodesScreen, self.api_client, mode="season", episodes=episodes_for_season,
                              title=f"{self.series_name} - {item_data.get('name')}", poster_url=s_poster,
                              tmdb_data=self.tmdb_data, series_id=self.series_id, series_info=self.series_info,
                              series_name=self.series_name)


class LukaEpisodesScreen:
    def __new__(cls, session, *args, **kwargs):
        from Components.config import config
        try:
            view_style = config.plugins.LukaTV.category_view.value
        except Exception:
            view_style = "netflix"

        if view_style in ("netflix", "vstream"):
            from .netflix_browser import LukaNetflixEpisodesScreen
            return LukaNetflixEpisodesScreen(session, *args, **kwargs)
        return LukaEpisodesSimpleScreen(session, *args, **kwargs)


class LukaEpisodesSimpleScreen(Screen):
    # FIX: Unified signature shared with LukaNetflixEpisodesScreen
    def __init__(self, session, api_client, mode="season", episodes=None, title="Episodes", poster_url="", tmdb_data=None, series_id="", series_info=None, series_name="", all_seasons=None, all_episodes=None, current_season_num=None):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.mode = mode
        self.episodes = episodes or []
        self.raw_series_name = str(series_name or title.split(" - ")[0] or "")
        self.series_info = series_info or clean_series_title_and_info(self.raw_series_name or title)
        self.series_name = str(series_name or self.series_info.get("clean_title") or self.raw_series_name)
        self.screen_title = title
        self.category_type = "series"
        self.tmdb_data = tmdb_data or {}
        self.poster_url = poster_url or (
            f"https://image.tmdb.org/t/p/w500{self.tmdb_data['poster_path']}"
            if isinstance(self.tmdb_data, dict) and self.tmdb_data.get("poster_path") else ""
        )
        self.series_id = series_id
        self._closed = False
        self._last_poster_key = ""

        self["title_label"] = Label(self.screen_title)
        self["info"] = Label("Press OK to Play")
        self["page_info"] = Label("")
        self["item_info"] = Label("")
        self["key_green"] = Label("")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label("")

        self["series_lang"] = Label(self.series_info.get("lang", ""))
        self["series_season"] = Label(self.series_info.get("season_str", ""))
        self["series_episode"] = Label("")

        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["poster"] = Pixmap()
        self["poster"].hide()

        # Display Series-level metadata on Episodes Right Panel
        stars = f"★ {round(self.tmdb_data.get('vote_average', 0), 1)}" if self.tmdb_data.get(
            'vote_average') else ""
        year = self.tmdb_data.get("first_air_date", "").split(
            "-")[0] if self.tmdb_data.get("first_air_date") else ""
        genres = ", ".join([g.get("name")
                           for g in self.tmdb_data.get("genres", [])])
        cast_list = self.tmdb_data.get("credits", {}).get("cast", [])
        cast = "Cast: " + ", ".join([c.get("name")
                                    for c in cast_list[:6]]) if cast_list else ""
        plot = self.tmdb_data.get("overview", "")

        self["tmdb_title"] = Label(self.screen_title)
        self["tmdb_stars"] = Label(stars)
        self["tmdb_year"] = Label(year)
        self["tmdb_runtime"] = Label("")
        self["tmdb_parental"] = Label("TV-14")
        self["tmdb_genre"] = Label(genres)
        self["tmdb_cast"] = Label(cast)
        self["tmdb_plot"] = Label(plot)

        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self.list = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 510, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=570, sb_y=150, sb_w=5, sb_h=800,
            inspector_widgets=[
                (self["series_lang"], 950, 430, 12, 0),
                (self["series_season"], 1110, 430, 12, 0),
                (self["series_episode"], 1310, 430, 14, 0),
            ]
        )
        self["list"].onSelectionChanged.append(self.selection_changed)
        self.onClose.append(self._on_close)

        self["actions"] = ActionMap(
            ["SetupActions"], {"ok": self.play_episode, "cancel": self.close}, -1)
        self.onLayoutFinish.append(self.load_episodes)

    def _on_close(self):
        self._closed = True
        if hasattr(self, "list_animator"):
            self.list_animator.stop()

    def _show_episode_or_series_poster(self, p_url, ep_raw_name=""):
        if getattr(self, "_closed", True) or not hasattr(self, "picload"):
            return
        from .asset_generator import get_default_card_path
        key = f"{p_url}|{ep_raw_name}"
        if key == getattr(self, "_last_poster_key", ""):
            return
        self._last_poster_key = key
        fallback_path = get_default_card_path()
        if p_url:
            cached = ""
            for cand in (ep_raw_name, self.series_name, self.raw_series_name):
                if not cand:
                    continue
                cp = get_image_path(p_url, cand, "poster")
                if cp and os.path.exists(cp) and os.path.getsize(cp) > 100:
                    cached = cp
                    break
            if cached:
                self._decode_poster(cached)
            else:
                self._decode_poster(fallback_path)
                from .image_cache import download_image
                cache_name = self.series_name or self.raw_series_name or ep_raw_name or "episode"
                local_path = get_image_path(p_url, cache_name, "poster")
                download_image(p_url, cache_name, self._on_poster_downloaded, "poster", local_path)
        else:
            self._decode_poster(fallback_path)

    def _on_poster_downloaded(self, path):
        if getattr(self, "_closed", True) or not hasattr(self, "picload"):
            return
        self._decode_poster(path)

    def _decode_poster(self, local_path):
        if getattr(self, "_closed", True) or not hasattr(self, "picload"):
            return
        if not (local_path and os.path.exists(local_path) and os.path.getsize(local_path) > 100):
            from .asset_generator import get_default_card_path
            local_path = get_default_card_path()
        if local_path and os.path.exists(local_path):
            self.picload.setPara(
                (scale_coord(300), scale_coord(450), 1, 1, False, 1, "#00000000"))
            self.picload.startDecode(local_path)

    def selection_changed(self):
        self.update_scrollbar()
        current = self["list"].getCurrent()
        if current:
            item_data = current[0]
            raw = item_data.get("raw_name") or item_data.get("name", "")
            ep_info = item_data.get(
                "ep_info") or clean_series_title_and_info(raw)
            lang = ep_info.get("lang") or getattr(
                self, "series_info", {}).get("lang", "")
            season = ep_info.get("season_str") or getattr(
                self, "series_info", {}).get("season_str", "")
            episode = ep_info.get("episode_str", "")
            self["series_lang"].setText(lang)
            self["series_season"].setText(season)
            self["series_episode"].setText(episode)
            if hasattr(self, "picload"):
                ep_poster = item_data.get("poster") or self.poster_url
                self._show_episode_or_series_poster(ep_poster, raw)

    def load_episodes(self):
        self.list = []
        if self.mode == "history":
            data = load_user_data()
            self.episodes = data.get(self.category_type, {}).get("history", [])

        if not self.episodes:
            self["info"].setText("No episodes found.")
            return

        if not self.poster_url and self.episodes:
            self.poster_url = self.episodes[0].get("poster") or ""

        for ep in self.episodes:
            raw_ep_name = ep.get("name", "Unknown Episode")
            ep_info = clean_series_title_and_info(raw_ep_name)
            clean_ep_title = ep_info.get("clean_title", raw_ep_name)
            display_title = clean_ep_title
            if ep_info.get("episode_str") and ep_info.get("episode_str").lower() not in clean_ep_title.lower():
                display_title = f"{ep_info['episode_str']} - {clean_ep_title}"

            item_data = {
                "type": "episode",
                "stream_id": ep.get("stream_id"),
                "name": display_title,
                "clean_name": clean_ep_title,
                "raw_name": raw_ep_name,
                "ep_info": ep_info,
                "url": ep.get("url"),
                "cmd": ep.get("cmd"),
                "poster": ep.get("poster") or self.poster_url,
                "series_poster": self.poster_url,
                "series_name": self.series_name,
                "plot": ep.get("plot", "") or "",
            }
            self.list.append(build_narrow_list_entry(display_title, item_data))

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self.paint_poster_cb)
        self["list"].setList(self.list)
        self.selection_changed()

    def paint_poster_cb(self, picInfo=None):
        if getattr(self, "_closed", True) or "poster" not in self:
            return
        ptr = self.picload.getData()
        if ptr and self["poster"].instance:
            self["poster"].instance.setPixmap(ptr)
            self["poster"].show()

    def update_scrollbar(self):
        total = len(self.list)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 16
        from .res_utils import scale_coord
        bar_h = scale_coord(800)
        bar_y = scale_coord(150)
        bar_x = scale_coord(570)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def play_episode(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        if item_data.get("type") != "episode":
            return

        play_url = item_data.get("url")
        if play_url and play_url.startswith(("stalker://", "series://")):
            play_url = None
        cmd_or_id = item_data.get("cmd") or item_data.get("stream_id")

        if not play_url and cmd_or_id and hasattr(self.api_client, 'create_link'):
            self["info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(cmd_or_id, is_live=False)

        if not play_url:
            self["info"].setText("Error: Unable to resolve stream URL.")
            return

        add_to_history(self.category_type, item_data,
                       api_client=self.api_client)

        # Prepare TMDB data dictionary derived directly from Series
        stars = f"★ {round(self.tmdb_data.get('vote_average', 0), 1)}" if self.tmdb_data.get(
            'vote_average') else ""
        tmdb_dict = {
            "stars": stars,
            "parental": "TV-14",
            "plot": self.tmdb_data.get("overview", "")
        }

        from Components.config import config
        try:
            dl_enabled = config.plugins.LukaTV.download_enabled.value
        except Exception:
            dl_enabled = False

        try:
            tmdb_enabled = config.plugins.LukaTV.tmdb_enabled.value
        except Exception:
            tmdb_enabled = True

        self.active_play_item = item_data
        self.active_play_url = play_url

        if dl_enabled or tmdb_enabled:
            from .media_action import LukaMediaActionScreen
            self.session.openWithCallback(
                self.on_media_action_closed,
                LukaMediaActionScreen, item_data, play_url, tmdb_dict, "series", self.api_client
            )
        else:
            self._launch_player(self.active_play_item, self.active_play_url)

    def on_media_action_closed(self, watch=False, item_data=None, play_url=None):
        if watch and getattr(self, 'active_play_item', None):
            self._launch_player(self.active_play_item,
                                getattr(self, 'active_play_url', ""))

    def _launch_player(self, item_data, play_url):
        from Components.config import config
        player_type = config.plugins.LukaTV.player_series.value
        user_agent = getattr(self.api_client, "headers",
                             {}).get("User-Agent", None)
        playlist = [x[0] for x in self.list]
        current_index = self["list"].getSelectedIndex()

        series_name = getattr(self, "series_name", None) or item_data.get(
            "series_name") or item_data.get("name")
        plot = item_data.get("plot", "") or item_data.get("overview", "") or item_data.get(
            "description", "") or getattr(self, "tmdb_data", {}).get("overview", "")
        self.session.open(
            LukaTVPlayer,
            title=item_data.get("name", "Episode"),
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=item_data.get("poster") or getattr(self, "poster_url", ""),
            stream_type="series",
            stream_id=item_data.get("stream_id", "unknown"),
            playlist=playlist,
            current_index=current_index,
            api_client=self.api_client,
            player_type=player_type,
            main_title=series_name,
            plot=plot
        )
