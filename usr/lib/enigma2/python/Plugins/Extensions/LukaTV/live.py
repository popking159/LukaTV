import os
import re
import math
import json
import threading
import time

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from enigma import eListboxPythonMultiContent, ePicLoad, eTimer, gFont, ePoint, eSize, RT_HALIGN_LEFT, RT_VALIGN_CENTER  # type: ignore
from Screens.Screen import Screen
from .LukaTVKeyboard import LukaTVKeyboard as VirtualKeyBoard
from twisted.internet import reactor  # type: ignore

from .hide_items import LukaTVHideItemsScreen
from .storage import set_plot_text
from .image_cache import download_image, get_image_path
from .list_format import build_list_entry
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


def get_category_cache(cat_type, cat_id, account_key=""):
    from .utils import get_cache_dir
    acc_prefix = f"{account_key}_" if account_key else ""
    cache_file = os.path.join(get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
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
    cache_file = os.path.join(get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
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


COMMON_LIST_SKIN = """
<screen name="{screen_name}" position="center,center" size="1920,1080" title="Luka TV" backgroundColor="transparent" flags="wfNoBorder">
    <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
    <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />

    <widget name="title_label" position="50,30" size="1400,90" font="Regular;60" halign="left" valign="center" transparent="1" />
    <widget name="page_info" position="1500,25" size="345,40" font="Regular;36" foregroundColor="#FFD700" halign="right" transparent="1" />
    <widget name="item_info" position="1500,70" size="345,40" font="Regular;36" foregroundColor="#00E5FF" halign="right" transparent="1" />

    <!-- Half-Width List -->
    <widget name="list" position="50,150" size="850,800" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel112550.png" transparent="1" />
    <eLabel position="910,150" size="5,800" backgroundColor="#222222" zPosition="2" />
    <widget name="scrollbar_thumb" position="910,150" size="5,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
    <widget name="row_beacon" position="36,156" size="8,38" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

    <!-- Right Panel: Picon, EPG, and TMDB -->
    <widget name="poster" position="950,150" size="250,150" alphatest="on" transparent="1" scale="1" />
    <widget name="tmdb_logo" position="1250,150" size="250,150" alphatest="on" transparent="1" scale="1" />

    <widget name="epg_now" position="950,320" size="850,90" font="Regular;34" foregroundColor="#FFD700" transparent="1" valign="top" halign="left" />
    <widget name="epg_next" position="950,410" size="850,80" font="Regular;30" foregroundColor="#AAAAAA" transparent="1" valign="top" halign="left" />

    <widget name="tmdb_stars" position="950,510" size="300,40" font="Regular;30" foregroundColor="#FFD700" transparent="1" />
    <widget name="tmdb_parental" position="1300,510" size="100,40" font="Regular;30" foregroundColor="#FF4444" transparent="1" halign="right" />
    <widget name="tmdb_plot" position="950,560" size="850,380" font="Regular;32" foregroundColor="#CCCCCC" transparent="1" valign="top" />

    <!-- Footer -->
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


LUKA_LIVE_CARDS_SKIN = """
<screen name="LukaLiveCardsScreen" position="center,center" size="1920,1080" flags="wfNoBorder" backgroundColor="transparent">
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
    <widget name="card_img_0" position="640,165" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_0" position="815,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_0" position="610,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_1" position="920,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_1" position="960,165" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_1" position="1135,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_1" position="930,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_2" position="1240,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_2" position="1280,165" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_2" position="1455,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_2" position="1250,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_3" position="1560,150" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_3" position="1600,165" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_3" position="1775,170" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_3" position="1570,495" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <!-- Row 2 -->
    <widget name="card_bg_4" position="600,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_4" position="640,575" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_4" position="815,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_4" position="610,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_5" position="920,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_5" position="960,575" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_5" position="1135,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_5" position="930,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_6" position="1240,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_6" position="1280,575" size="220,310" zPosition="3" alphatest="blend" />
    <widget name="card_fav_6" position="1455,580" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" zPosition="5" alphatest="blend" />
    <widget name="card_txt_6" position="1250,905" size="280,35" font="Regular;24" halign="center" valign="center" zPosition="4" transparent="1" noWrap="1" />

    <widget name="card_bg_7" position="1560,560" size="300,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
    <widget name="card_img_7" position="1600,575" size="220,310" zPosition="3" alphatest="blend" />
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


class LukaLiveCategoriesScreen:
    def __new__(cls, session, *args, **kwargs):
        from Components.config import config
        try:
            view_style = config.plugins.LukaTV.category_view.value
        except Exception:
            view_style = "netflix"

        if view_style in ("netflix", "vstream"):
            from .netflix_browser import LukaNetflixCategoryScreen
            return LukaNetflixCategoryScreen(session, *args, category_type="live", **kwargs)
        elif view_style == "cards":
            return LukaLiveCardsScreen(session, *args, **kwargs)
        else:
            return LukaLiveCategoriesSimpleScreen(session, *args, **kwargs)


class LukaLiveCardsScreen(Screen):
    skin_template = LUKA_LIVE_CARDS_SKIN

    def __init__(self, session, api_client):
        from .asset_generator import apply_skin_background, CardHighlightAnimator, ListSelectionAnimator
        self.skin = apply_skin_background(
            self.skin_template, get_theme()).replace("{theme}", get_theme())
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.category_type = "live"
        self.cat_hide_type = f"{self.category_type}_categories"
        self.search_query = ""
        self.sort_az = False

        self["title_label"] = Label("Live TV")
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
        self.loaded_category_id = None
        self.pending_focus_cards = False
        self.full_cards_data = []
        self.cards_data = []
        self.current_page = 0
        self.selected_card = 0
        self.items_per_page = 8
        self.updating_list = False

        self.card_bgs = []
        self.card_imgs = []
        self.card_txts = []
        self.card_favs = []
        self.picloads = []

        for i in range(8):
            self[f"card_bg_{i}"] = Pixmap()
            self[f"card_img_{i}"] = Pixmap()
            self[f"card_txt_{i}"] = Label()
            self[f"card_fav_{i}"] = Pixmap()

            self.card_bgs.append(self[f"card_bg_{i}"])
            self.card_imgs.append(self[f"card_img_{i}"])
            self.card_txts.append(self[f"card_txt_{i}"])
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
        raw = self.api_client.get_live_categories() or [] if self.api_client else []
        hidden_urls = set(get_hidden_items(self.cat_hide_type))

        self.categories = [
            {"id": "fav", "name": "Favorites", "type": "folder_favorites"},
            {"id": "hist", "name": "History", "type": "folder_history"},
            {"id": "all", "name": "All Channels", "type": "category"}
        ]

        for c in raw:
            cat_id = str(c.get("id", ""))
            unique_url = f"cat://live/{cat_id}"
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
            thumb_height = max(scale_coord(40), int(bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def update_grid_scrollbar(self):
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
                    self["grid_scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
                    self["grid_scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
                    self["grid_scrollbar_thumb"].show()
                self._grid_sb_full = True
            return
        self._grid_sb_full = False

        total_rows = math.ceil(total / 4.0)
        visible_rows = 2.0
        thumb_height = max(scale_coord(40), int(bar_h * (visible_rows / total_rows)))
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
        self["title_label"].setText("Live TV")

        acc_key = getattr(self.api_client, "account_key", "")
        cached = None
        if cat_id not in ["fav", "hist"]:
            cached = get_category_cache("live", cat_id, acc_key)

        self["info"].setText("Loading channels...")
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
                    "live", {}).get("favorites", [])
            elif cat_id == "hist":
                data = load_user_data(self.api_client).get(
                    "live", {}).get("history", [])
            elif cat_id == "all":
                target_id = None
                all_ch = self.api_client.get_live_streams(target_id) or []
                data = all_ch
                if data:
                    save_category_cache("live", cat_id, data, acc_key)
            else:
                data = self.api_client.get_live_streams(cat_id) or []
                if data:
                    save_category_cache("live", cat_id, data, acc_key)
        except Exception as e:
            print(f"[LukaTV] Error fetching live streams for cat {cat_id}: {e}")
            data = []

        if seq != self.fetch_seq:
            return

        # Pre-filter in background thread to prevent GUI thread freezing on huge channel lists
        valid_items = []
        try:
            current_user_data = load_user_data(self.api_client)
            hidden_urls = set(get_hidden_items(
                self.category_type, current_user_data, api_client=self.api_client))

            for ch in data:
                persistent_url = ch.get(
                    "url") or f"stalker://live/{ch.get('stream_id')}"
                if persistent_url in hidden_urls:
                    continue
                item = dict(ch)
                item["_persistent_url"] = persistent_url
                item["real_url"] = ch.get("url")
                item["poster"] = ch.get("poster") or ch.get(
                    "stream_icon") or ch.get("logo") or ch.get("icon") or ""
                valid_items.append(item)
        except Exception as e:
            print(f"[LukaTV] Error pre-filtering live streams: {e}")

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

        self.loaded_category_id = str(cat_id)

        if not is_prefiltered:
            current_user_data = load_user_data(self.api_client)
            hidden_urls = set(get_hidden_items(
                self.category_type, current_user_data, api_client=self.api_client))

            valid_items = []
            for ch in data:
                persistent_url = ch.get(
                    "url") or f"stalker://live/{ch.get('stream_id')}"
                if persistent_url in hidden_urls:
                    continue
                item = dict(ch)
                item["_persistent_url"] = persistent_url
                item["real_url"] = ch.get("url")
                item["poster"] = ch.get("poster") or ch.get(
                    "stream_icon") or ch.get("logo") or ch.get("icon") or ""
                valid_items.append(item)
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
        for ch in self.full_cards_data:
            if self.search_query and self.search_query not in ch.get("name", "").lower():
                continue
            filtered.append(ch)

        if self.sort_az:
            filtered.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        self.cards_data = filtered
        self.current_page = 0
        self.selected_card = 0

        total = len(self.cards_data)
        self["item_info"].setText(f"{total} channels")
        if total == 0:
            current = self["category_list"].getCurrent()
            cat_name = current[0].get("name", "category") if current else "category"
            self["info"].setText(f"No channels found in {cat_name}")
        else:
            self["info"].setText(
                "Press RIGHT to browse channel cards. OK to play.")
        self.render_page()

    def clear_cards(self):
        for i in range(8):
            self.card_bgs[i].hide()
            self.card_imgs[i].hide()
            self.card_favs[i].hide()
            self.card_txts[i].setText("")
        self["card_highlight"].hide()
        if self.get("grid_scrollbar_thumb"):
            self["grid_scrollbar_thumb"].hide()

    def render_page(self):
        self.clear_cards()
        total = len(self.cards_data)
        if total == 0:
            self["page_info"].setText("")
            return

        total_pages = max(1, ((total - 1) // self.items_per_page) + 1)
        self["page_info"].setText(
            f"Page {self.current_page + 1}/{total_pages}")

        start_idx = self.current_page * self.items_per_page

        for i in range(8):
            data_idx = start_idx + i
            if data_idx < total:
                item = self.cards_data[data_idx]
                self.card_bgs[i].show()
                self.card_txts[i].setText(item.get("name", ""))

                if is_favorite(self.category_type, item.get("_persistent_url", "")):
                    self.card_favs[i].show()

                poster_url = item.get("poster") or item.get(
                    "stream_icon") or item.get("logo") or item.get("icon")
                raw_name = item.get("name", "Unknown")
                from .asset_generator import get_default_card_path
                fallback_path = get_default_card_path()

                if poster_url:
                    local_path = get_image_path(poster_url, raw_name, "poster")
                    if os.path.exists(local_path):
                        self.load_poster_native(i, local_path)
                    else:
                        self.load_poster_native(i, fallback_path)
                        download_image(poster_url, raw_name, lambda path, idx=i: self.load_poster_native(
                            idx, path), "poster", local_path)
                else:
                    self.load_poster_native(i, fallback_path)

        vis_count = max(0, min(8, total - start_idx))
        if hasattr(self, "highlight_animator"):
            self.highlight_animator.trigger_cascade(vis_count)

        if self.focus == "cards":
            self.update_highlight()
            self.update_grid_scrollbar()

    def load_poster_native(self, idx, path):
        if not os.path.exists(path):
            from .asset_generator import get_default_card_path
            path = get_default_card_path()
        if os.path.exists(path):
            self.picloads[idx].setPara((scale_coord(220), scale_coord(310), 1, 1, False, 1, "#00000000"))
            self.picloads[idx].startDecode(path)

    def paint_poster_cb(self, idx):
        ptr = self.picloads[idx].getData()
        if ptr:
            self.card_imgs[idx].instance.setPixmap(ptr)
            self.card_imgs[idx].show()

    def update_highlight(self):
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
                self["info"].setText("Loading channels... (will open when ready)")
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
            if (self.selected_card + 1) % 4 != 0 and (self.current_page * 8 + self.selected_card + 1) < len(self.cards_data):
                self.selected_card += 1
                self.update_highlight()

    def go_up(self):
        if self.focus == "categories":
            self["category_list"].instance.moveSelection(
                self["category_list"].instance.moveUp)
        elif self.focus == "cards":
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
            if self.current_page > 0:
                self.current_page -= 1
                self.render_page()

    def reset_info_text(self):
        self["info"].setText(
            "Press RIGHT to browse channel cards. OK to play.")

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self.apply_search_and_sort()

    def toggle_fav(self):
        if self.focus == "cards" and self.cards_data:
            item = self.cards_data[self.current_page * 8 + self.selected_card]
            toggle_favorite(self.category_type, item,
                            api_client=self.api_client)
            self["info"].setText(f"Favorites updated: {item.get('name')}")
            self.info_timer.start(2500, True)
            self.render_page()

    def open_search(self):
        self.session.openWithCallback(
            self.search_callback, VirtualKeyBoard, title="Search Channels:", text=self.search_query)

    def search_callback(self, search_text):
        if search_text is not None:
            self.search_query = search_text.strip().lower()
            self["title_label"].setText(
                f"Live TV (Search: {self.search_query})" if self.search_query else "Live TV")
            self.apply_search_and_sort()

    def open_hide_menu(self):
        if not self.categories:
            return
        hideable_items = [{"name": c.get("name", "Unknown"), "url": f"cat://live/{c.get('id')}",
                           "stream_id": str(c.get("id"))} for c in self.categories if c.get("id") not in ["fav", "hist", "all"]]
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
                self["info"].setText("Loading channels... (will open when ready)")
                return

            if not self.cards_data or getattr(self, "loaded_category_id", None) != curr_id:
                self.pending_focus_cards = True
                self.load_category_items()
            else:
                self.go_right()
        elif self.focus == "cards":
            data_idx = self.current_page * 8 + self.selected_card
            if data_idx < len(self.cards_data):
                self.play_channel(self.cards_data[data_idx])

    def play_channel(self, item_data=None):
        if item_data is None:
            return

        play_url = item_data.get("real_url") or item_data.get("url")
        if play_url and play_url.startswith("stalker://"):
            play_url = None

        cmd_or_id = item_data.get("cmd") or item_data.get("stream_id")

        if not play_url and cmd_or_id and hasattr(self.api_client, 'create_link'):
            self["info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(cmd_or_id, is_live=True)

        if play_url and "stream=&" in play_url:
            play_url = play_url.replace(
                "stream=&", f"stream={item_data.get('stream_id')}&")

        if not play_url:
            self["info"].setText("Error: Unable to resolve stream URL.")
            return

        add_to_history(self.category_type, item_data,
                       api_client=self.api_client)

        from Components.config import config
        player_type = config.plugins.LukaTV.player_live.value
        user_agent = getattr(self.api_client, "headers",
                             {}).get("User-Agent", None)
        playlist = [x for x in self.cards_data]
        current_index = self.current_page * 8 + self.selected_card

        self.session.open(
            LukaTVPlayer,
            title=item_data.get("name", "Channel"),
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=item_data.get("poster") or item_data.get(
                "stream_icon") or "",
            stream_type="live",
            stream_id=item_data.get("stream_id", "unknown"),
            playlist=playlist,
            current_index=current_index,
            api_client=self.api_client,
            player_type=player_type
        )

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


class LukaLiveCategoriesSimpleScreen(Screen):
    def __init__(self, session, api_client):
        from .asset_generator import apply_skin_background
        theme_hex = f"#{get_theme_color_hex():06x}"
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", theme_hex)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.category_type = "live"
        self.cat_hide_type = f"{self.category_type}_categories"
        self.sort_az = False
        self.raw_categories = []

        self["title_label"] = Label("Live TV - Categories")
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
        self["tmdb_logo"] = Pixmap()
        self["tmdb_logo"].hide()
        self["epg_now"] = Label("")
        self["epg_next"] = Label("")
        self["tmdb_stars"] = Label("")
        self["tmdb_parental"] = Label("")
        self["tmdb_plot"] = Label("")

        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self.list = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 850, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=910, sb_y=150, sb_w=5, sb_h=800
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
        self.onLayoutFinish.append(self.update_scrollbar)

    def populate_list(self):
        if self.api_client:
            self.raw_categories = self.api_client.get_live_categories() or []
        self.render_list()

    def render_list(self):
        self.list = []
        hidden_urls = set(get_hidden_items(self.cat_hide_type))

        self.list.append(build_list_entry(
            "Favorites", {"type": "folder_favorites"}, is_special=True))
        self.list.append(build_list_entry(
            "History", {"type": "folder_history"}, is_special=True))
        self.list.append(build_list_entry("All Channels", {
                         "type": "category", "id": "all", "name": "All Channels"}, is_special=True))

        valid_cats = []
        for cat in self.raw_categories:
            cat_id = str(cat.get("id", ""))
            unique_url = f"cat://live/{cat_id}"
            if unique_url in hidden_urls:
                continue
            valid_cats.append(cat)

        if self.sort_az:
            valid_cats.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        for cat in valid_cats:
            item_data = {"type": "category", "id": cat.get(
                "id"), "name": cat.get("name")}
            self.list.append(build_list_entry(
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
        bar_x = scale_coord(910)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(bar_h * (visible / float(total))))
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
        hideable_items = [{"name": c.get("name", "Unknown"), "url": f"cat://live/{c.get('id')}",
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
            self.session.open(LukaLiveChannelsScreen, self.api_client,
                              mode="favorites", title="Favorite Channels")
        elif item_type == "folder_history":
            self.session.open(LukaLiveChannelsScreen, self.api_client,
                              mode="history", title="Channel History")
        elif item_type == "category":
            self.session.open(LukaLiveChannelsScreen, self.api_client, mode="category",
                              category_id=item_data.get("id"), title=item_data.get("name", "Channels"))


class LukaLiveChannelsScreen(Screen):
    def __init__(self, session, api_client, mode="category", category_id=None, title="Channels"):
        from .asset_generator import apply_skin_background
        theme_hex = f"#{get_theme_color_hex():06x}"
        self.skin = apply_skin_background(COMMON_LIST_SKIN, get_theme()).replace("{screen_name}", self.__class__.__name__).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", theme_hex)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.mode = mode
        self.category_id = category_id
        self.screen_title = title
        self.category_type = "live"
        self.search_query = ""
        self.sort_az = False

        self.poster_timer = eTimer()
        self.poster_timer.callback.append(self.delayed_poster_load)
        self.tmdb_timer = eTimer()
        self.tmdb_timer.callback.append(self.fetch_tmdb_data)
        self.current_poster_data = None
        self.current_tmdb_query = ""

        self["title_label"] = Label(self.screen_title)
        self["page_info"] = Label("")
        self["item_info"] = Label("")
        self["info"] = Label(
            "Press OK to play. GREEN: Sort | YELLOW: Fav | BLUE: Search | MENU: Hide")

        self["key_green"] = Label("Sort A-Z")
        self["key_yellow"] = Label("FAV")
        self["key_blue"] = Label("Search")
        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["poster"] = Pixmap()
        self["poster"].hide()
        self["tmdb_logo"] = Pixmap()
        self["tmdb_logo"].hide()
        self["epg_now"] = Label("")
        self["epg_next"] = Label("")
        self["tmdb_stars"] = Label("")
        self["tmdb_parental"] = Label("")
        self["tmdb_plot"] = Label("")

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self.paint_poster_cb)

        self.list = []
        self.raw_channels = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 850, 50,
            beacon_widget=self["row_beacon"],
            list_x=50, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=910, sb_y=150, sb_w=5, sb_h=800,
            inspector_widgets=[
                (self["poster"], 950, 150, 16, 9),
                (self["epg_now"], 950, 320, 18, 0),
                (self["epg_next"], 950, 410, 14, 0),
                (self["tmdb_stars"], 950, 510, 12, 0),
                (self["tmdb_plot"], 950, 560, 10, 0),
            ]
        )
        self["list"].onSelectionChanged.append(self.selection_changed)
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(["SetupActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"], {
            "ok": self.play_channel,
            "cancel": self.close,
            "green": self.toggle_sort,
            "yellow": self.toggle_fav,
            "blue": self.open_search,
            "menu": self.open_hide_menu,
            "nextBouquet": self.page_up,
            "prevBouquet": self.page_down
        }, -1)
        self.onLayoutFinish.append(self.load_channels)
        self.onLayoutFinish.append(self.update_scrollbar)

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
        bar_x = scale_coord(910)
        bar_w = scale_coord(5)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def load_channels(self):
        self["info"].setText("Downloading channels... Please wait.")
        if self.mode == "favorites":
            data = load_user_data(self.api_client)
            self.raw_channels = data.get(
                self.category_type, {}).get("favorites", [])
            self.render_list()
        elif self.mode == "history":
            data = load_user_data(self.api_client)
            self.raw_channels = data.get(
                self.category_type, {}).get("history", [])
            self.render_list()
        elif self.mode == "category" and self.api_client:
            threading.Thread(target=self._fetch_channels_thread).start()
        else:
            self.render_list()

    def _fetch_channels_thread(self):
        cat = None if self.category_id == "all" else self.category_id
        self.raw_channels = self.api_client.get_live_streams(cat) or []
        reactor.callFromThread(self.render_list)

    def render_list(self):
        self["info"].setText(
            "Press OK to play. GREEN: Sort | YELLOW: Fav | BLUE: Search | MENU: Hide")
        current_user_data = load_user_data(self.api_client)
        hidden_urls = set(get_hidden_items(
            self.category_type, current_user_data, api_client=self.api_client))
        favs = {f.get("url") for f in current_user_data.get(
            self.category_type, {}).get("favorites", [])}

        valid_items = []
        for ch in self.raw_channels:
            name = ch.get("name", "Unknown")
            if self.search_query and self.search_query not in name.lower():
                continue
            persistent_url = ch.get(
                "url") or f"stalker://live/{ch.get('stream_id')}"
            if persistent_url in hidden_urls:
                continue
            ch["_persistent_url"] = persistent_url
            valid_items.append(ch)

        if self.sort_az:
            valid_items.sort(key=lambda x: x.get("name", "").lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")

        # Fast List Comprehension with dynamic Star injection
        self.list = [build_list_entry(
            f"★ {ch.get('name', 'Unknown')}" if ch["_persistent_url"] in favs else ch.get(
                "name", "Unknown"),
            {
                "type": "live",
                "stream_id": ch.get("stream_id"),
                "name": ch.get("name", "Unknown"),
                "url": ch["_persistent_url"],
                "real_url": ch.get("url"),
                "cmd": ch.get("cmd"),
                "poster": ch.get("poster") or ch.get("stream_icon") or ch.get("icon") or ""
            }
        ) for ch in valid_items]

        if not self.list:
            self["info"].setText("No channels found.")
        self["list"].setList(self.list)
        self.update_scrollbar()
        self.selection_changed()

    def selection_changed(self):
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

        self["info"].setText(
            "Press OK to play. GREEN: Sort | YELLOW: Fav | BLUE: Search | MENU: Hide")

        poster_url = item_data.get("poster", "")
        stream_id = item_data.get("stream_id", "unknown")

        self["poster"].hide()
        self.current_poster_data = (poster_url, stream_id)
        self.poster_timer.start(250, True)

        self["epg_now"].setText("")
        self["epg_next"].setText("")
        self["tmdb_stars"].setText("")
        self["tmdb_parental"].setText("")
        self["tmdb_plot"].setText("")
        self["tmdb_logo"].hide()

        self.current_tmdb_query = item_data.get("name", "")
        self.tmdb_timer.start(500, True)

    def fetch_tmdb_data(self):
        if not self.current_tmdb_query:
            return
        query = self.current_tmdb_query

        # Clean Live TV name tags
        clean_query = re.sub(
            r'(?i)(\b(19|20)\d{2}\b|FHD|HD|UHD|4K|1080p|720p|مترجم|مدبلج|مسلسل|فيلم|حصريا|كامل)', '', query)
        clean_query = re.sub(r'(?i)(S\d{1,2}|E\d{1,2})', '', clean_query)
        clean_query = re.sub(r'[\[\]\(\)\-\|_]', ' ', clean_query)
        clean_query = " ".join(clean_query.split())

        threading.Thread(target=self._tmdb_worker, args=(clean_query,)).start()

    def _tmdb_worker(self, query):
        import json
        import urllib.parse
        import urllib.request
        from .utils import read_tmdb_api_key
        tmdb_key = read_tmdb_api_key()
        url = f"https://api.themoviedb.org/3/search/multi?api_key={tmdb_key}&query={urllib.parse.quote(query)}&language=en-US"
        try:
            from .user_agents import get_global_user_agent
            req = urllib.request.Request(
                url, headers={"User-Agent": get_global_user_agent()})
            res = urllib.request.urlopen(req, timeout=3).read()
            data = json.loads(res.decode('utf-8'))
            if data.get("results"):
                best = data["results"][0]
                stars = f"★ {round(best.get('vote_average', 0), 1)}"
                plot = best.get("overview", "")
                reactor.callFromThread(
                    self._update_tmdb_ui, stars, "LIVE", plot)
        except Exception:
            pass

    def _update_tmdb_ui(self, stars, parental, plot):
        self["tmdb_stars"].setText(stars)
        self["tmdb_parental"].setText(parental)
        set_plot_text(self["tmdb_plot"], plot)

    def delayed_poster_load(self):
        if not self.current_poster_data:
            return
        poster_url, stream_id = self.current_poster_data

        from Components.config import config
        if config.plugins.LukaTV.epg_enabled.value and self.api_client:
            threading.Thread(target=self._fetch_epg_thread,
                             args=(stream_id,)).start()

        if poster_url and poster_url.startswith("http"):
            local_path = get_image_path(poster_url, stream_id)
            if os.path.exists(local_path):
                self.show_poster(local_path)
            else:
                download_image(poster_url, stream_id,
                               self.on_image_downloaded, local_path)

    # FIX: Robust Self-Healing EPG Fetcher incorporating getshortepg.py logic
    def _fetch_epg_thread(self, stream_id):
        # FIX: Check if the screen was closed and api_client deleted
        if not hasattr(self, "api_client") or not self.api_client:
            return

        if hasattr(self.api_client, "get_short_epg"):
            epg_data = []
            for attempt in range(2):
                try:
                    epg_data = self.api_client.get_short_epg(stream_id)
                    if epg_data:
                        break
                except Exception:
                    pass

                time.sleep(1.0)

                # FIX: Double-check existence after the sleep, as the user might have exited
                if hasattr(self, "api_client") and self.api_client and hasattr(self.api_client, "authenticate"):
                    try:
                        self.api_client.authenticate()
                    except Exception:
                        pass

            reactor.callFromThread(self._update_epg_ui, epg_data)

    def _update_epg_ui(self, epg_data):
        if epg_data and len(epg_data) > 0:
            self["epg_now"].setText(epg_data[0])
            if len(epg_data) > 1:
                self["epg_next"].setText(epg_data[1])

    def on_image_downloaded(self, local_path):
        self.show_poster(local_path)

    def show_poster(self, local_path):
        if os.path.exists(local_path):
            self.picload.setPara((scale_coord(250), scale_coord(150), 1, 1, False, 1, "#00000000"))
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
            self.search_callback, VirtualKeyBoard, title="Search Channels:", text=self.search_query)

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
        if item_data.get("type") == "live":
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
                self.load_channels()
            else:
                idx = self["list"].getSelectedIndex()
                self.render_list()
                self["list"].moveToIndex(idx)

    def open_hide_menu(self):
        if not self.raw_channels:
            return
        hideable_items = [{"name": ch.get("name", "Unknown"), "url": ch.get(
            "url") or f"stalker://live/{ch.get('stream_id')}", "stream_id": ch.get("stream_id")} for ch in self.raw_channels]
        self.session.openWithCallback(
            self.on_hide_menu_closed, LukaTVHideItemsScreen, self.category_type, hideable_items, self.api_client)

    def on_hide_menu_closed(self, changed=False):
        if changed:
            self.render_list()

    def play_channel(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        if item_data.get("type") != "live":
            return

        play_url = item_data.get("real_url")

        # FIX: Ignore internal favorite/history tracker URLs
        if play_url and play_url.startswith("stalker://"):
            play_url = None

        # FIX: Use either 'cmd' (Stalker) or 'stream_id' (Xtream) to fetch the real link
        cmd_or_id = item_data.get("cmd") or item_data.get("stream_id")

        if not play_url and cmd_or_id and self.api_client:
            self["info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(cmd_or_id, is_live=True)

        if play_url and "stream=&" in play_url:
            play_url = play_url.replace(
                "stream=&", f"stream={item_data.get('stream_id')}&")

        if not play_url:
            self["info"].setText("Error: Unable to resolve stream URL.")
            return

        add_to_history(self.category_type, item_data,
                       api_client=self.api_client)
        from Components.config import config
        player_type = config.plugins.LukaTV.player_live.value
        user_agent = getattr(self.api_client, "headers",
                             {}).get("User-Agent", None)

        playlist = [x[0] for x in self.list]
        current_index = self["list"].getSelectedIndex()

        self.session.open(
            LukaTVPlayer,
            title=item_data.get("name", "Channel"),
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=item_data.get("poster", ""),
            stream_type="live",
            stream_id=item_data.get("stream_id", "unknown"),
            playlist=playlist,
            current_index=current_index,
            api_client=self.api_client,
            player_type=player_type
        )
