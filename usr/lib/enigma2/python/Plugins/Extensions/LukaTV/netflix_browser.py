import hashlib
import json
import os
import queue
import re
import threading
import time
import urllib.parse
import urllib.request

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from enigma import ePicLoad, ePoint, eSize, eTimer, loadPNG  # type: ignore
from Screens.Screen import Screen
from Tools.LoadPixmap import LoadPixmap

from .hide_items import LukaTVHideItemsScreen
from .image_cache import download_image, get_image_path
from .list_format import get_icon_path
from .LukaTVKeyboard import LukaTVKeyboard as VirtualKeyBoard
from .player import LukaTVPlayer
from .res_utils import get_adapted_skin, scale_coord
from .storage import (
    clean_series_title_and_info,
    get_clean_title_and_year,
    set_plot_text,
    storage,
)
from .updater import safe_call_from_thread
from .userdata import (
    add_to_history,
    get_hidden_items,
    is_favorite,
    load_user_data,
    toggle_favorite,
)


def _get_theme():
    from Components.config import config
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def _get_theme_hex():
    theme = _get_theme()
    if theme == "orange":
        return "#FF5F1F"
    if theme == "green":
        return "#39FF14"
    if theme == "purple":
        return "#BC13FE"
    return "#138FA5"


_HERO_FADE_MASKS = {}


def _get_hero_fade_mask(size):
    """Build and cache a left + bottom smooth alpha fade mask for the hero backdrop."""
    if size not in _HERO_FADE_MASKS:
        from PIL import Image, ImageChops
        w, h = size
        side = Image.new("L", (w, 1))
        side_span = max(1, w * 50 // 100)
        side_start = w * 15 // 100
        side.putdata([
            max(0, min(220, (x - side_start) * 220 // side_span))
            for x in range(w)
        ])
        foot = Image.new("L", (1, h))
        foot_span = max(1, h * 45 // 100)
        foot.putdata([
            min(255, (h - 1 - y) * 255 // foot_span)
            for y in range(h)
        ])
        _HERO_FADE_MASKS[size] = ImageChops.multiply(
            side.resize(size), foot.resize(size)
        )
    return _HERO_FADE_MASKS[size]


class _RowPicturePool:
    """Two-worker LIFO queue so newest row posters and hero backdrops always load first."""

    def __init__(self, workers=2):
        self.jobs = queue.LifoQueue()
        self.open = True
        self._workers = workers
        for _ in range(workers):
            threading.Thread(target=self._run, daemon=True).start()

    def add(self, work, *args):
        if self.open:
            self.jobs.put((work, args))

    def close(self):
        self.open = False
        for _ in range(self._workers):
            self.jobs.put((None, ()))

    def _run(self):
        while self.open:
            work, args = self.jobs.get()
            if work and self.open:
                try:
                    work(*args)
                except Exception as e:
                    print(f"[LukaTV Netflix] worker error: {e}")


def _pick_netflix_sidebar_icon(cat_dict, category_type="movies"):
    """Map a category dict to a monochrome Netflix sidebar icon PNG name."""
    cid = str((cat_dict or {}).get("id") or "").lower()
    if cid == "search":
        return "vs_search.png"
    if cid == "fav":
        return "vs_list.png"
    if cid == "hist":
        return "vs_history.png"
    if cid == "last":
        return "vs_top.png"
    if cid == "all":
        return "vs_home.png"
    if cid == "hide":
        return "vs_genres.png"
    if cid == "quit":
        return "vs_quit.png"

    text = str((cat_dict or {}).get("name") or (cat_dict or {}).get("title") or "").lower()
    if any(k in text for k in (
        "film", "movie", "cinema", "cinéma", "vod", "action", "horror", "comedy",
        "افلام", "أفلام", "فيلم", "سينما", "رعب", "كوميدي", "أكشن", "اكشن",
    )):
        return "vs_movies.png"
    if any(k in text for k in (
        "série", "serie", "series", "show", "drama", "season", "episode",
        "مسلسل", "مسلسلات", "دراما", "موسم", "حلقات",
    )):
        return "vs_series.png"
    if any(k in text for k in (
        "live", "sport", "bein", "news", "ssc", "channel", "bouquet", "match",
        "مباريات", "رياضة", "رياضه", "اخبار", "أخبار", "قنوات", "بث", "بين", "مباشر",
    )):
        return "vs_live.png"
    if any(k in text for k in (
        "top", "best", "4k", "uhd", "fhd", "vip", "anime", "kids", "cartoon",
        "netflix", "disney", "apple", "prime", "hbo", "shahid", "osn", "recent", "new",
        "انمي", "أنمي", "كرتون", "اطفال", "أطفال", "شاهد", "نتفلكس", "جديد", "أحدث", "احدث",
    )):
        return "vs_top.png"

    if category_type == "live":
        return "vs_live.png"
    if category_type == "series":
        return "vs_series.png"
    return "vs_genres.png"


def _set_label_wrap(widget, enabled=True):
    try:
        inst = getattr(widget, "instance", None)
        if inst and hasattr(inst, "setNoWrap"):
            inst.setNoWrap(0 if enabled else 1)
    except Exception:
        pass


def _prepare_card_jpeg(src_path, dst_path, size, contain=False):
    """Resize/pad a poster or picon into a solid RGB JPEG for fast ePicLoad rendering."""
    from PIL import Image, ImageOps
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    with Image.open(src_path) as raw:
        im = raw.convert("RGBA")
        bg = Image.new("RGBA", im.size, (27, 29, 40, 255))
        im = Image.alpha_composite(bg, im).convert("RGB")
        if contain:
            fitted = ImageOps.contain(im, size, method=resample)
            canvas = Image.new("RGB", size, (27, 29, 40))
            ox = (size[0] - fitted.size[0]) // 2
            oy = (size[1] - fitted.size[1]) // 2
            canvas.paste(fitted, (ox, oy))
            out_im = canvas
        else:
            out_im = ImageOps.fit(im, size, method=resample, centering=(0.5, 0.35))
        tmp = f"{dst_path}.{threading.get_ident()}.tmp"
        out_im.save(tmp, "JPEG", quality=86)
        os.replace(tmp, dst_path)
    return dst_path


def _prepare_hero_backdrop(src_path, dst_path, size):
    """Fit a backdrop/poster to the hero area with a smooth left+bottom fade into #0E0E12."""
    from PIL import Image, ImageOps
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", 1)
    with Image.open(src_path) as raw:
        im = raw.convert("RGB")
        fitted = ImageOps.fit(im, size, method=resample, centering=(0.5, 0.2))
        faded = Image.composite(
            fitted, Image.new("RGB", size, (14, 14, 18)), _get_hero_fade_mask(size)
        )
        tmp = f"{dst_path}.{threading.get_ident()}.tmp"
        faded.save(tmp, "JPEG", quality=88)
        os.replace(tmp, dst_path)
    return dst_path


def _get_cat_cache(cat_type, cat_id, account_key=""):
    from .utils import get_cache_dir
    acc_prefix = f"{account_key}_" if account_key else ""
    cache_file = os.path.join(get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
    if os.path.exists(cache_file):
        try:
            if time.time() - os.path.getmtime(cache_file) < 43200:
                with open(cache_file, "r", encoding="utf-8", errors="ignore") as f:
                    return json.load(f)
        except Exception:
            pass
    return None


def _save_cat_cache(cat_type, cat_id, data, account_key=""):
    from .utils import cleanup_expired_cache, get_cache_dir
    try:
        cleanup_expired_cache(24)
    except Exception:
        pass
    acc_prefix = f"{account_key}_" if account_key else ""
    cache_file = os.path.join(get_cache_dir(), f"cache_{acc_prefix}{cat_type}_{cat_id}.json")
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def generate_netflix_category_skin(screen_name="LukaNetflixCategoryScreen", theme_hex=None):
    """Build the Netflix Single Row + Collapsible Monochrome Sidebar skin XML (HD/FHD/WQHD)."""
    theme = _get_theme()
    accent = theme_hex or _get_theme_hex()
    try:
        from .asset_generator import ensure_netflix_default_card
        default_card_local = os.path.join(os.path.dirname(__file__), "skins", theme, "nf_card_default.png")
        if not os.path.exists(default_card_local):
            ensure_netflix_default_card(theme)
    except Exception:
        pass
    cols = 8
    x0, step, w, h, y = 150, 216, 200, 296, 602
    side_open = 380
    menu_slots = 8
    fav_icon = "/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png"
    default_card_icon = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/nf_card_default.png"

    parts = [
        f'<screen name="{screen_name}" position="center,center" size="1920,1080" title="LukaTV" backgroundColor="#0E0E12" flags="wfNoBorder">',
        '<eLabel position="0,0" size="1920,1080" backgroundColor="#0E0E12" zPosition="-2" />',
        '<widget name="hero" position="520,0" size="1400,600" alphatest="off" zPosition="0" />',
        f'<eLabel position="0,0" size="1920,4" backgroundColor="{accent}" zPosition="14" />',
        # Collapsible left sidebar
        f'<widget name="panel" position="0,0" size="{side_open},1080" backgroundColor="#050507" zPosition="10" />',
        '<widget name="menu_up" position="29,166" size="38,30" font="Regular;22" foregroundColor="#888894" halign="center" valign="center" transparent="1" zPosition="13" />',
        '<widget name="menu_down" position="29,886" size="38,30" font="Regular;22" foregroundColor="#888894" halign="center" valign="center" transparent="1" zPosition="13" />',
    ]

    for i in range(menu_slots):
        my = 214 + i * 82
        parts.append(
            f'<widget name="focus_{i}" position="14,{my}" size="{side_open - 28},66" backgroundColor="{accent}" cornerRadius="33" zPosition="11" />'
        )
        parts.append(
            f'<widget name="mark_{i}" position="0,{my + 15}" size="6,36" backgroundColor="{accent}" zPosition="12" />'
        )
        parts.append(
            f'<widget name="icon_{i}" position="29,{my + 14}" size="38,38" alphatest="blend" scale="1" zPosition="13" />'
        )
        parts.append(
            f'<widget name="menu_{i}" position="92,{my}" size="268,66" font="Regular;26" foregroundColor="#FFFFFF" valign="center" transparent="1" zPosition="13" />'
        )

    # Top header & hero text
    parts.extend([
        f'<widget name="brand" position="150,28" size="950,48" font="Regular;34" foregroundColor="{accent}" transparent="1" zPosition="5" />',
        '<widget name="clock" position="1660,28" size="200,44" font="Regular;32" foregroundColor="#FFFFFF" halign="right" transparent="1" zPosition="5" />',
        '<widget name="page_info" position="1480,74" size="380,34" font="Regular;24" foregroundColor="#B8B8C4" halign="right" transparent="1" zPosition="5" />',
        '<widget name="hero_title" position="150,100" size="900,132" font="Regular;48" foregroundColor="#FFFFFF" valign="bottom" transparent="1" zPosition="5" />',
        '<widget name="hero_meta" position="150,244" size="900,38" font="Regular;25" foregroundColor="#46D369" transparent="1" zPosition="5" />',
        '<widget name="hero_plot" position="150,294" size="790,178" font="Regular;24" foregroundColor="#D8D8DC" transparent="1" zPosition="5" />',
        '<widget name="hero_info" position="150,486" size="1350,34" font="Regular;24" foregroundColor="#FFB800" transparent="1" zPosition="5" />',
        '<widget name="row_title" position="150,548" size="1500,42" font="Regular;30" foregroundColor="#FFFFFF" transparent="1" zPosition="5" />',
    ])

    # Single horizontal poster row (8 visible cards)
    for c in range(cols):
        x = x0 + c * step
        parts.extend([
            f'<widget name="sel_{c}" position="{x - 6},{y - 6}" size="{w + 12},{h + 12}" backgroundColor="{accent}" cornerRadius="12" zPosition="1" />',
            f'<widget name="card_bg_{c}" position="{x},{y}" size="{w},{h}" pixmap="{default_card_icon}" alphatest="blend" scale="1" zPosition="2" />',
            f'<widget name="card_{c}" position="{x + 14},{y + 68}" size="{w - 28},{h - 116}" font="Regular;22" foregroundColor="#F5F7FA" halign="center" valign="center" transparent="1" zPosition="3" />',
            f'<widget name="poster_{c}" position="{x},{y}" size="{w},{h}" alphatest="off" cornerRadius="8" zPosition="4" />',
            f'<widget name="tag_{c}" position="{x},{y + h - 40}" size="{w},40" font="Regular;20" foregroundColor="#FFFFFF" backgroundColor="#0E0E12" halign="center" valign="center" zPosition="5" />',
            f'<widget name="fav_{c}" position="{x + w - 42},{y + 8}" size="34,34" pixmap="{fav_icon}" alphatest="blend" zPosition="6" />',
            f'<widget name="title_{c}" position="{x - 4},{y + h + 8}" size="{w + 8},56" font="Regular;20" foregroundColor="#E2E4EC" halign="center" valign="top" transparent="1" zPosition="3" />',
        ])

    # Horizontal progress scrollbar
    parts.extend([
        '<eLabel position="150,978" size="1712,4" backgroundColor="#2B2626" cornerRadius="2" zPosition="2" />',
        f'<widget name="scrollbar_thumb" position="150,978" size="200,4" backgroundColor="{accent}" cornerRadius="2" zPosition="3" />',
    ])

    # Footer color buttons
    for name, col, bx in (
        ("key_red", "#e53935", 150),
        ("key_green", "#43a047", 410),
        ("key_yellow", "#fdd835", 670),
        ("key_blue", "#1e88e5", 930),
    ):
        parts.extend([
            f'<eLabel position="{bx},1004" size="240,48" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />',
            f'<eLabel position="{bx},1046" size="240,6" backgroundColor="{col}" cornerRadius="3" zPosition="2" />',
            f'<widget name="{name}" position="{bx},1004" size="240,42" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />',
        ])

    parts.append(
        '<widget name="status" position="1190,1004" size="672,44" font="Regular;22" foregroundColor="#888888" halign="right" valign="center" transparent="1" zPosition="3" />'
    )
    parts.append("</screen>")
    return get_adapted_skin("\n".join(parts), color=accent)


class LukaNetflixCategoryScreen(Screen):
    """Netflix-style single-row browser with collapsible monochrome sidebar for Live, Movies & Series."""

    COLS = 8
    CARD_W = 200
    CARD_H = 296
    HERO_SIZE = (1400, 600)
    SIDE_CLOSED = 96
    SIDE_OPEN = 380
    MENU_SLOTS = 8

    def __init__(self, session, api_client, category_type="movies"):
        self.api_client = api_client
        self.category_type = category_type if category_type in ("live", "movies", "series") else "movies"
        self.cat_hide_type = f"{self.category_type}_categories"
        self.theme_hex = _get_theme_hex()
        self.skin = generate_netflix_category_skin("LukaNetflixCategoryScreen", self.theme_hex)
        Screen.__init__(self, session)
        self.session = session

        self.closed = False
        self.in_menu = False
        self.menu_items = []
        self.provider_cats = []
        self.menu_pos = 0
        self.menu_top = 0
        self.active_cat = None

        self.full_items = []
        self.row_items = []
        self.pos = 0
        self.row_start = 0
        self.search_query = ""
        self.sort_az = False
        self.fetch_seq = 0
        self.row_token = 0
        self.hero_token = 0
        self._cells = {}
        self._asked = {}
        self._icon_pixmaps = {}
        self._tmdb_mem_cache = {}
        self._fav_keys = set()

        title_map = {"live": "LIVE TV", "movies": "MOVIES", "series": "SERIES"}
        self._section_label = title_map[self.category_type]

        self["hero"] = Pixmap()
        self["panel"] = Label("")
        self["menu_up"] = Label("")
        self["menu_down"] = Label("")
        self["brand"] = Label(f"LUKATV  •  {self._section_label}")
        self["clock"] = Label(time.strftime("%H:%M"))
        self["page_info"] = Label("")
        self["hero_title"] = Label("")
        self["hero_meta"] = Label("")
        self["hero_plot"] = Label("")
        self["hero_info"] = Label("Loading categories...")
        self["row_title"] = Label("")
        self["scrollbar_thumb"] = Label("")
        self["status"] = Label("MENU / LEFT: Categories  |  UP/DOWN: Switch Cat")

        self["key_red"] = Label("Back / Menu")
        self["key_green"] = Label("Sort A-Z")
        self["key_yellow"] = Label("Fav")
        self["key_blue"] = Label("Search")

        for i in range(self.MENU_SLOTS):
            self[f"focus_{i}"] = Label("")
            self[f"mark_{i}"] = Label("")
            self[f"icon_{i}"] = Pixmap()
            self[f"menu_{i}"] = Label("")

        self.pic_pool = _RowPicturePool(workers=2)
        self.pics = {}
        for c in range(self.COLS):
            self[f"sel_{c}"] = Label("")
            self[f"card_bg_{c}"] = Pixmap()
            self[f"card_{c}"] = Label("")
            self[f"poster_{c}"] = Pixmap()
            self[f"tag_{c}"] = Label("")
            self[f"fav_{c}"] = Pixmap()
            self[f"title_{c}"] = Label("")
            self.pics[c] = self._make_loader(c, f"poster_{c}")
        self.pics["hero"] = self._make_loader("hero", "hero")

        self["actions"] = ActionMap([
            "DirectionActions", "OkCancelActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"
        ], {
            "ok": self.on_ok,
            "cancel": self.on_back,
            "red": self.on_back,
            "green": self.toggle_sort,
            "yellow": self.toggle_fav,
            "blue": self.open_search,
            "menu": self.toggle_menu,
            "left": self.on_left,
            "right": self.on_right,
            "up": self.on_up,
            "down": self.on_down,
            "prevBouquet": self.page_prev,
            "nextBouquet": self.page_next,
        }, -1)

        self.clock_timer = eTimer()
        self.clock_timer.callback.append(self._tick_clock)
        self.hero_timer = eTimer()
        self.hero_timer.callback.append(self._start_hero)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_stop)

    # -- lifecycle ---------------------------------------------------------------
    def _is_closed(self):
        return getattr(self, "closed", True) or not hasattr(self, "row_items")

    def _make_loader(self, key, widget_name):
        pic = ePicLoad()

        def _done(picInfo=None):
            if self._is_closed():
                return
            if key != "hero" and self._asked.get(key) != self.row_token:
                return
            try:
                ptr = pic.getData()
                w = self.get(widget_name)
                if ptr and w and getattr(w, "instance", None):
                    w.instance.setPixmap(ptr)
                    w.show()
                    if key != "hero":
                        card_lbl = self.get(f"card_{key}")
                        if card_lbl:
                            card_lbl.hide()
            except Exception:
                pass

        pic.PictureData.get().append(_done)
        return pic

    def _on_ready(self):
        for name in ("hero_title", "hero_plot"):
            if name in self:
                _set_label_wrap(self[name], True)
        for c in range(self.COLS):
            _set_label_wrap(self[f"card_{c}"], True)
            _set_label_wrap(self[f"title_{c}"], True)
        self._load_sidebar_icons()
        self._refresh_fav_set()
        self._draw_sidebar()
        self.clock_timer.start(10000, False)
        self._load_categories()

    def _on_stop(self):
        self.closed = True
        for tname in ("clock_timer", "hero_timer"):
            try:
                getattr(self, tname).stop()
            except Exception:
                pass
        try:
            self.pic_pool.close()
        except Exception:
            pass

    def _tick_clock(self):
        if not self._is_closed():
            self["clock"].setText(time.strftime("%H:%M"))

    # -- sidebar icons & categories ----------------------------------------------
    def _load_sidebar_icons(self):
        skins_dir = os.path.join(os.path.dirname(__file__), "skins")
        icon_names = (
            "vs_search.png", "vs_home.png", "vs_live.png", "vs_movies.png",
            "vs_series.png", "vs_top.png", "vs_genres.png", "vs_list.png",
            "vs_history.png", "vs_quit.png",
        )
        for fname in icon_names:
            path = get_icon_path(skins_dir, fname)
            if os.path.exists(path):
                pix = None
                try:
                    pix = loadPNG(path)
                except Exception:
                    pix = None
                if not pix:
                    try:
                        pix = LoadPixmap(path)
                    except Exception:
                        pix = None
                self._icon_pixmaps[fname] = pix

    def _load_categories(self):
        self["hero_info"].setText("Loading categories...")
        threading.Thread(target=self._fetch_categories_worker, daemon=True).start()

    def _fetch_categories_worker(self):
        raw = []
        try:
            if self.api_client:
                if self.category_type == "live":
                    raw = self.api_client.get_live_categories() or []
                elif self.category_type == "movies":
                    raw = self.api_client.get_vod_categories() or []
                else:
                    raw = self.api_client.get_series_categories() or []
        except Exception as e:
            print(f"[LukaTV Netflix] categories error: {e}")
            raw = []
        if not self._is_closed():
            safe_call_from_thread(self._on_categories_loaded, raw)

    def _on_categories_loaded(self, raw):
        if self._is_closed():
            return
        hidden_urls = set(get_hidden_items(self.cat_hide_type, api_client=self.api_client))
        items = [
            {"id": "search", "name": "Search", "kind": "search", "icon": "vs_search.png"},
            {"id": "fav", "name": "Favorites", "kind": "category", "icon": "vs_list.png"},
            {"id": "hist", "name": "History", "kind": "category", "icon": "vs_history.png"},
        ]
        if self.category_type in ("movies", "series"):
            items.append({"id": "last", "name": "Last Added", "kind": "category", "icon": "vs_top.png"})
        all_label = {"live": "All Channels", "movies": "All Movies", "series": "All Series"}[self.category_type]
        items.append({"id": "all", "name": all_label, "kind": "category", "icon": "vs_home.png"})

        self.provider_cats = []
        for c in (raw or []):
            if not isinstance(c, dict):
                continue
            cid = str(c.get("id", ""))
            cname = str(c.get("name") or f"Category {cid}")
            if f"cat://{self.category_type}/{cid}" in hidden_urls:
                continue
            entry = {
                "id": cid,
                "name": cname,
                "kind": "category",
                "icon": _pick_netflix_sidebar_icon({"id": cid, "name": cname}, self.category_type),
            }
            self.provider_cats.append(entry)
            items.append(entry)

        items.append({"id": "hide", "name": "Hide Categories", "kind": "hide", "icon": "vs_genres.png"})
        items.append({"id": "quit", "name": "Exit", "kind": "quit", "icon": "vs_quit.png"})
        self.menu_items = items

        # Default category: "last" for movies/series, "all" for live
        default_id = "last" if self.category_type in ("movies", "series") else "all"
        idx = next((i for i, it in enumerate(self.menu_items) if it["id"] == default_id), 0)
        self.menu_pos = idx
        self._sync_menu_window()
        self["hero_info"].setText("")
        self._select_category(self.menu_items[idx])

    def _sync_menu_window(self):
        total = len(self.menu_items)
        if total <= self.MENU_SLOTS:
            self.menu_top = 0
            return
        if self.menu_pos < self.menu_top:
            self.menu_top = self.menu_pos
        elif self.menu_pos >= self.menu_top + self.MENU_SLOTS:
            self.menu_top = self.menu_pos - self.MENU_SLOTS + 1
        max_top = max(0, total - self.MENU_SLOTS)
        self.menu_top = max(0, min(self.menu_top, max_top))

    def _draw_sidebar(self):
        if self._is_closed():
            return
        panel = self.get("panel")
        if panel and getattr(panel, "instance", None):
            pw = scale_coord(self.SIDE_OPEN if self.in_menu else self.SIDE_CLOSED)
            panel.instance.resize(eSize(pw, scale_coord(1080)))
        self._sync_menu_window()
        total = len(self.menu_items)
        self["menu_up"].setText("▲" if self.menu_top > 0 else "")
        self["menu_down"].setText("▼" if (self.menu_top + self.MENU_SLOTS) < total else "")
        active_id = self.active_cat.get("id") if self.active_cat else None

        for i in range(self.MENU_SLOTS):
            mi = self.menu_top + i
            if mi < total:
                entry = self.menu_items[mi]
                is_focus = self.in_menu and mi == self.menu_pos
                is_mark = (not self.in_menu) and entry["kind"] == "category" and entry["id"] == active_id
                self[f"focus_{i}"].show() if is_focus else self[f"focus_{i}"].hide()
                self[f"mark_{i}"].show() if is_mark else self[f"mark_{i}"].hide()
                self[f"menu_{i}"].setText(entry["name"])
                self[f"menu_{i}"].show() if self.in_menu else self[f"menu_{i}"].hide()
                pix = self._icon_pixmaps.get(entry.get("icon"))
                iw = self[f"icon_{i}"]
                if pix and getattr(iw, "instance", None):
                    iw.instance.setPixmap(pix)
                    iw.show()
                else:
                    iw.hide()
            else:
                self[f"focus_{i}"].hide()
                self[f"mark_{i}"].hide()
                self[f"menu_{i}"].hide()
                self[f"icon_{i}"].hide()

    # -- category items ----------------------------------------------------------
    def _refresh_fav_set(self):
        try:
            favs = load_user_data(self.api_client).get(self.category_type, {}).get("favorites", [])
            keys = set()
            for f in favs:
                if isinstance(f, dict):
                    k = f.get("_persistent_url") or f.get("url") or f.get("stream_id") or f.get("series_id") or ""
                    if k:
                        keys.add(str(k))
            self._fav_keys = keys
        except Exception:
            self._fav_keys = set()

    def _persistent_key(self, item):
        if self.category_type == "series":
            return str(item.get("_persistent_url") or f"series://{item.get('series_id')}")
        if self.category_type == "live":
            return str(item.get("_persistent_url") or item.get("url") or f"stalker://live/{item.get('stream_id')}")
        return str(item.get("_persistent_url") or item.get("url") or f"stalker://movie/{item.get('stream_id')}")

    def _select_category(self, entry):
        self.active_cat = entry
        self.search_query = ""
        self.fetch_seq += 1
        seq = self.fetch_seq
        self.full_items = []
        self.row_items = []
        self.pos = 0
        self.row_start = 0
        self["row_title"].setText(f"{entry['name']}  -  loading...")
        self["page_info"].setText("")
        self._draw_row(full_reset=True)
        self._draw_sidebar()
        threading.Thread(target=self._fetch_items_worker, args=(seq, entry["id"]), daemon=True).start()

    def _fetch_items_worker(self, seq, cat_id):
        if self._is_closed() or seq != self.fetch_seq:
            return
        acc_key = getattr(self.api_client, "account_key", "")
        data = []
        try:
            if cat_id == "fav":
                data = load_user_data(self.api_client).get(self.category_type, {}).get("favorites", [])
            elif cat_id == "hist":
                data = load_user_data(self.api_client).get(self.category_type, {}).get("history", [])
            else:
                cached = _get_cat_cache(self.category_type, cat_id, acc_key)
                if cached is not None:
                    data = cached
                elif self.category_type == "live":
                    target = None if cat_id == "all" else cat_id
                    data = self.api_client.get_live_streams(target) or []
                    if data:
                        _save_cat_cache("live", cat_id, data, acc_key)
                elif self.category_type == "movies":
                    if cat_id == "last":
                        all_m = self.api_client.get_vod_streams("all") or self.api_client.get_vod_streams(None) or []
                        try:
                            all_m.sort(key=lambda x: int(x.get("last_modified", x.get("added", 0)) or 0), reverse=True)
                        except Exception:
                            pass
                        data = all_m[:100]
                    else:
                        target = None if cat_id == "all" else cat_id
                        data = self.api_client.get_vod_streams(target) or []
                    if data:
                        _save_cat_cache("movies", cat_id, data, acc_key)
                else:
                    if cat_id == "last":
                        all_s = self.api_client.get_series("all") or self.api_client.get_series(None) or []
                        try:
                            all_s.sort(key=lambda x: int(x.get("last_modified", x.get("added", 0)) or 0), reverse=True)
                        except Exception:
                            pass
                        data = all_s[:100]
                    else:
                        target = None if cat_id == "all" else cat_id
                        data = self.api_client.get_series(target) or []
                    if data:
                        _save_cat_cache("series", cat_id, data, acc_key)
        except Exception as e:
            print(f"[LukaTV Netflix] items error ({self.category_type}/{cat_id}): {e}")
            data = []

        if self._is_closed() or seq != self.fetch_seq:
            return

        valid = []
        try:
            udata = load_user_data(self.api_client)
            hidden = set(get_hidden_items(self.category_type, udata, api_client=self.api_client))
            for raw_it in (data or []):
                if not isinstance(raw_it, dict):
                    continue
                item = dict(raw_it)
                if self.category_type == "series":
                    pkey = f"series://{item.get('series_id')}"
                    item["_persistent_url"] = pkey
                    item["url"] = pkey
                    s_info = clean_series_title_and_info(item.get("name", ""))
                    item["_display_name"] = s_info.get("clean_title") or item.get("name", "")
                    item["_series_info"] = s_info
                elif self.category_type == "live":
                    pkey = item.get("url") or f"stalker://live/{item.get('stream_id')}"
                    item["_persistent_url"] = pkey
                    item["real_url"] = item.get("url")
                    item["poster"] = item.get("poster") or item.get("stream_icon") or item.get("logo") or item.get("icon") or ""
                    item["_display_name"] = item.get("name", "")
                else:
                    pkey = item.get("url") or f"stalker://movie/{item.get('stream_id')}"
                    item["_persistent_url"] = pkey
                    item["_display_name"] = item.get("name", "")
                if pkey in hidden:
                    continue
                valid.append(item)
        except Exception as e:
            print(f"[LukaTV Netflix] filter error: {e}")

        if self._is_closed() or seq != self.fetch_seq:
            return
        safe_call_from_thread(self._on_items_loaded, seq, valid)

    def _on_items_loaded(self, seq, valid):
        if self._is_closed() or seq != self.fetch_seq:
            return
        self.full_items = valid
        self._apply_search_and_sort()

    def _apply_search_and_sort(self):
        q = (self.search_query or "").strip().lower()
        filtered = [
            it for it in self.full_items
            if (not q or q in str(it.get("name", "")).lower() or q in str(it.get("_display_name", "")).lower())
        ]
        if self.sort_az:
            filtered.sort(key=lambda x: str(x.get("_display_name") or x.get("name", "")).lower())
            self["key_green"].setText("Default Sort")
        else:
            self["key_green"].setText("Sort A-Z")
        self.row_items = filtered
        self.pos = 0
        self.row_start = 0
        self._refresh_fav_set()
        self._draw_row(full_reset=True)

    # -- rendering ---------------------------------------------------------------
    def _current(self):
        if self.row_items and 0 <= self.pos < len(self.row_items):
            return self.row_items[self.pos]
        return None

    def _draw_row(self, full_reset=False):
        if self._is_closed():
            return
        if full_reset:
            self.row_token += 1
            for c in range(self.COLS):
                self[f"poster_{c}"].hide()
                self._cells[c] = None

        cat_name = self.active_cat.get("name", "") if self.active_cat else ""
        total = len(self.row_items)
        if total == 0:
            suffix = f"  •  Search: {self.search_query}" if self.search_query else ""
            self["row_title"].setText(f"{cat_name}{suffix}  -  empty")
            self["page_info"].setText("0 items")
        else:
            search_s = f"  •  Search: {self.search_query}" if self.search_query else ""
            self["row_title"].setText(f"{cat_name}{search_s}")
            self["page_info"].setText(f"{self.pos + 1} / {total}")

        for c in range(self.COLS):
            idx = self.row_start + c
            card_bg = self[f"card_bg_{c}"]
            card = self[f"card_{c}"]
            tag = self[f"tag_{c}"]
            fav = self[f"fav_{c}"]
            title_w = self[f"title_{c}"]
            if idx >= total:
                card_bg.hide()
                card.hide()
                tag.hide()
                fav.hide()
                self[f"sel_{c}"].hide()
                title_w.setText("")
                self[f"poster_{c}"].hide()
                self._cells[c] = None
                continue

            item = self.row_items[idx]
            disp = str(item.get("_display_name") or item.get("name") or "")
            card_bg.show()
            card.setText(disp)
            card.show()
            title_w.setText(disp)

            rating = item.get("rating") or item.get("rating_5based")
            tag_txt = ""
            if rating:
                try:
                    rv = float(rating)
                    if rv > 0:
                        tag_txt = f"★ {rv:.1f}"
                except Exception:
                    pass
            if not tag_txt and self.category_type == "live":
                tag_txt = "LIVE"
            if tag_txt:
                tag.setText(tag_txt)
                tag.show()
            else:
                tag.hide()

            pkey = self._persistent_key(item)
            if pkey in self._fav_keys:
                fav.show()
            else:
                fav.hide()

            poster_url = item.get("poster") or item.get("stream_icon") or ""
            cell_key = f"{pkey}|{poster_url}"
            if self._cells.get(c) != cell_key:
                self._cells[c] = cell_key
                self[f"poster_{c}"].hide()
                card_bg.show()
                card.show()
                self._request_poster(c, item, poster_url, self.row_token)

        self._select()

    def _select(self):
        if self._is_closed():
            return
        total = len(self.row_items)
        if total > 0:
            self["page_info"].setText(f"{self.pos + 1} / {total}")
        for c in range(self.COLS):
            idx = self.row_start + c
            on = (not self.in_menu) and (total > 0) and (idx == self.pos)
            self[f"sel_{c}"].show() if on else self[f"sel_{c}"].hide()

        self._update_scrollbar()
        self._draw_sidebar()

        item = self._current()
        self.hero_token += 1
        self.hero_timer.stop()
        if not item:
            self["hero_title"].setText(self.active_cat.get("name", "") if self.active_cat else "")
            self["hero_meta"].setText("")
            self["hero_plot"].setText("")
            self["hero"].hide()
            return

        disp = str(item.get("_display_name") or item.get("name") or "")
        self["hero_title"].setText(disp)
        cached_meta = self._tmdb_mem_cache.get(self._persistent_key(item)) or {}
        self["hero_meta"].setText(self._format_meta(item, cached_meta))
        plot = cached_meta.get("overview") or item.get("plot") or item.get("overview") or ""
        set_plot_text(self["hero_plot"], plot)
        self.hero_timer.start(320, True)

    def _format_meta(self, item, tmdb_meta=None):
        parts = []
        if self.category_type == "live":
            parts.append("LIVE CHANNEL")
        elif self.category_type == "series":
            parts.append("TV SERIES")
            s_info = item.get("_series_info") or {}
            if s_info.get("lang"):
                parts.append(s_info["lang"])
            if s_info.get("season_str"):
                parts.append(s_info["season_str"])
        else:
            parts.append("MOVIE")

        tm = tmdb_meta or {}
        yr = tm.get("year") or item.get("year") or ""
        if yr:
            parts.append(str(yr))
        rating = tm.get("rating") or item.get("rating") or item.get("rating_5based") or ""
        if rating:
            try:
                rv = float(rating)
                if rv > 0:
                    parts.append(f"★ {rv:.1f}")
            except Exception:
                pass
        if tm.get("genres"):
            parts.append(tm["genres"])
        if self._persistent_key(item) in self._fav_keys:
            parts.append("♥ Favorite")
        return "   •   ".join(p for p in parts if p)

    def _update_scrollbar(self):
        sb = self.get("scrollbar_thumb")
        if not sb or not getattr(sb, "instance", None):
            return
        total = len(self.row_items)
        bar_x = scale_coord(150)
        bar_y = scale_coord(978)
        bar_w = scale_coord(1712)
        bar_h = max(2, scale_coord(4))
        if total <= self.COLS:
            sb.instance.move(ePoint(bar_x, bar_y))
            sb.instance.resize(eSize(bar_w, bar_h))
            sb.show()
            return
        thumb_w = max(scale_coord(60), int(bar_w * (self.COLS / float(total))))
        max_pos = max(1, total - 1)
        pct = min(1.0, max(0.0, float(self.pos) / float(max_pos)))
        tx = bar_x + int(pct * (bar_w - thumb_w))
        sb.instance.move(ePoint(tx, bar_y))
        sb.instance.resize(eSize(thumb_w, bar_h))
        sb.show()

    # -- images & hero TMDB ------------------------------------------------------
    def _request_poster(self, slot, item, poster_url, token):
        if not poster_url:
            return
        raw_name = item.get("name", "item")
        local_path = get_image_path(poster_url, raw_name, "poster")
        if os.path.exists(local_path) and os.path.getsize(local_path) > 100:
            self.pic_pool.add(self._poster_worker, slot, local_path, token)
        else:
            def _dl_done(path):
                if not self._is_closed() and self.row_token == token and path and os.path.exists(path) and os.path.getsize(path) > 100:
                    self.pic_pool.add(self._poster_worker, slot, path, token)

            download_image(poster_url, raw_name, _dl_done, "poster", local_path)

    def _poster_worker(self, slot, src_path, token):
        if self._is_closed() or self.row_token != token:
            return
        try:
            tw, th = scale_coord(self.CARD_W), scale_coord(self.CARD_H)
            contain = (self.category_type == "live")
            digest = hashlib.md5(f"{src_path}|{tw}x{th}|{int(contain)}".encode("utf-8")).hexdigest()[:16]
            out_dir = storage.poster_folder
            os.makedirs(out_dir, exist_ok=True)
            dst_path = os.path.join(out_dir, f"vs_c_{digest}.jpg")
            if not (os.path.exists(dst_path) and os.path.getsize(dst_path) > 200):
                _prepare_card_jpeg(src_path, dst_path, (tw, th), contain=contain)
            if not self._is_closed() and self.row_token == token:
                safe_call_from_thread(self._show_pic, slot, dst_path, token)
        except Exception as e:
            print(f"[LukaTV Netflix] poster error: {e}")

    def _start_hero(self):
        if self._is_closed():
            return
        item = self._current()
        if item:
            self.pic_pool.add(self._hero_worker, dict(item), self.hero_token)

    def _hero_worker(self, item, token):
        if self._is_closed() or token != self.hero_token:
            return
        try:
            pkey = self._persistent_key(item)
            raw_name = item.get("name", "")
            bd_src = None

            # Optional TMDB lookup for movies/series
            if self.category_type in ("movies", "series"):
                from Components.config import config
                try:
                    tmdb_on = bool(config.plugins.LukaTV.tmdb_enabled.value)
                except Exception:
                    tmdb_on = True

                details = None
                if self.category_type == "series":
                    clean_name = clean_series_title_and_info(raw_name).get("clean_title") or raw_name
                    year = clean_series_title_and_info(raw_name).get("year")
                else:
                    clean_name, year = get_clean_title_and_year(raw_name)

                cache_json = os.path.join(storage.imovie_folder, f"{clean_name}.json")
                if os.path.exists(cache_json):
                    try:
                        with open(cache_json, "r", encoding="utf-8") as f:
                            details = json.load(f)
                    except Exception:
                        details = None

                if not details and tmdb_on and token == self.hero_token and not self._is_closed():
                    try:
                        from .utils import read_tmdb_api_key
                        api_key = (read_tmdb_api_key() or "").strip()
                        if api_key:
                            lang = config.plugins.LukaTV.tmdb_language.value or "en-US"
                            stype = "tv" if self.category_type == "series" else "movie"
                            q = urllib.parse.quote(clean_name)
                            yp = f"&year={year}" if (year and stype == "movie") else (
                                f"&first_air_date_year={year}" if (year and stype == "tv") else ""
                            )
                            s_url = f"https://api.themoviedb.org/3/search/{stype}?api_key={api_key}&query={q}&language={lang}{yp}"
                            req = urllib.request.Request(s_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
                            data = json.loads(urllib.request.urlopen(req, timeout=4).read().decode("utf-8", "ignore"))
                            results = data.get("results") or []
                            if results:
                                tid = results[0].get("id")
                                d_url = f"https://api.themoviedb.org/3/{stype}/{tid}?api_key={api_key}&language={lang}"
                                req_d = urllib.request.Request(d_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
                                details = json.loads(urllib.request.urlopen(req_d, timeout=4).read().decode("utf-8", "ignore"))
                                os.makedirs(storage.imovie_folder, exist_ok=True)
                                with open(cache_json, "w", encoding="utf-8") as f:
                                    json.dump(details, f, ensure_ascii=False)
                    except Exception:
                        details = None

                if details and isinstance(details, dict):
                    rel = str(details.get("release_date") or details.get("first_air_date") or "")
                    genres = ", ".join(g.get("name") for g in (details.get("genres") or [])[:3] if g.get("name"))
                    meta = {
                        "overview": details.get("overview") or "",
                        "year": rel[:4] if len(rel) >= 4 else (year or ""),
                        "rating": f"{float(details['vote_average']):.1f}" if details.get("vote_average") else "",
                        "genres": genres,
                    }
                    self._tmdb_mem_cache[pkey] = meta
                    if not self._is_closed():
                        safe_call_from_thread(self._update_hero_text, item, meta, token)

                    bp = details.get("backdrop_path")
                    if bp:
                        bd_url = f"https://image.tmdb.org/t/p/w1280{bp}"
                        bd_local = get_image_path(bd_url, raw_name, "backdrop")
                        if not (os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000):
                            try:
                                req_b = urllib.request.Request(bd_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
                                raw_b = urllib.request.urlopen(req_b, timeout=6).read()
                                if len(raw_b) > 1000:
                                    os.makedirs(os.path.dirname(bd_local), exist_ok=True)
                                    with open(bd_local, "wb") as f:
                                        f.write(raw_b)
                            except Exception:
                                pass
                        if os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000:
                            bd_src = bd_local

            if self._is_closed() or token != self.hero_token:
                return

            # Fallback to cached poster for hero backdrop
            if not bd_src:
                p_url = item.get("poster") or item.get("stream_icon") or ""
                if p_url:
                    p_local = get_image_path(p_url, raw_name, "poster")
                    if os.path.exists(p_local) and os.path.getsize(p_local) > 500:
                        bd_src = p_local

            if not bd_src:
                return

            hw, hh = scale_coord(self.HERO_SIZE[0]), scale_coord(self.HERO_SIZE[1])
            digest = hashlib.md5(f"{pkey}|{bd_src}|{hw}x{hh}".encode("utf-8")).hexdigest()[:16]
            os.makedirs(storage.backdrop_folder, exist_ok=True)
            fade_path = os.path.join(storage.backdrop_folder, f"vs_h_{digest}.jpg")
            if not (os.path.exists(fade_path) and os.path.getsize(fade_path) > 1000):
                _prepare_hero_backdrop(bd_src, fade_path, (hw, hh))

            if not self._is_closed() and token == self.hero_token:
                safe_call_from_thread(self._show_pic, "hero", fade_path, token)
        except Exception as e:
            print(f"[LukaTV Netflix] hero error: {e}")

    def _update_hero_text(self, item, meta, token):
        if self._is_closed() or token != self.hero_token:
            return
        self["hero_meta"].setText(self._format_meta(item, meta))
        plot = meta.get("overview") or item.get("plot") or ""
        if plot:
            set_plot_text(self["hero_plot"], plot)

    def _show_pic(self, key, path, token):
        if self._is_closed() or token != (self.hero_token if key == "hero" else self.row_token):
            return
        if not (path and os.path.exists(path)):
            return
        try:
            self._asked[key] = token
            size = self.HERO_SIZE if key == "hero" else (self.CARD_W, self.CARD_H)
            self.pics[key].setPara((scale_coord(size[0]), scale_coord(size[1]), 1, 1, False, 1, "#000E0E12"))
            self.pics[key].startDecode(path)
        except Exception:
            pass

    # -- navigation --------------------------------------------------------------
    def toggle_menu(self):
        self.in_menu = not self.in_menu
        if self.in_menu and self.active_cat:
            idx = next((i for i, it in enumerate(self.menu_items) if it["id"] == self.active_cat.get("id")), self.menu_pos)
            self.menu_pos = idx
        self._select()

    def _move_category_by(self, step):
        cat_indices = [i for i, it in enumerate(self.menu_items) if it.get("kind") == "category"]
        if not cat_indices:
            return
        cur_id = self.active_cat.get("id") if self.active_cat else None
        cur_idx = next((k for k, mi in enumerate(cat_indices) if self.menu_items[mi]["id"] == cur_id), 0)
        next_mi = cat_indices[(cur_idx + step) % len(cat_indices)]
        self.menu_pos = next_mi
        self._select_category(self.menu_items[next_mi])

    def _move_pos(self, step):
        total = len(self.row_items)
        if total == 0:
            return
        new_pos = max(0, min(total - 1, self.pos + step))
        if new_pos == self.pos:
            return
        self.pos = new_pos
        old_start = self.row_start
        if self.pos < self.row_start:
            self.row_start = self.pos
        elif self.pos >= self.row_start + self.COLS:
            self.row_start = self.pos - self.COLS + 1
        if self.row_start != old_start:
            self._draw_row(full_reset=False)
        else:
            self._select()

    def on_left(self):
        if self.in_menu:
            return
        if not self.row_items or self.pos == 0:
            self.toggle_menu()
        else:
            self._move_pos(-1)

    def on_right(self):
        if self.in_menu:
            self.in_menu = False
            self._select()
        else:
            self._move_pos(1)

    def on_up(self):
        if self.in_menu:
            if self.menu_items:
                self.menu_pos = (self.menu_pos - 1) % len(self.menu_items)
                self._draw_sidebar()
        else:
            self._move_category_by(-1)

    def on_down(self):
        if self.in_menu:
            if self.menu_items:
                self.menu_pos = (self.menu_pos + 1) % len(self.menu_items)
                self._draw_sidebar()
        else:
            self._move_category_by(1)

    def page_prev(self):
        if self.in_menu:
            if self.menu_items:
                self.menu_pos = max(0, self.menu_pos - self.MENU_SLOTS)
                self._draw_sidebar()
        else:
            self._move_pos(-self.COLS)

    def page_next(self):
        if self.in_menu:
            if self.menu_items:
                self.menu_pos = min(len(self.menu_items) - 1, self.menu_pos + self.MENU_SLOTS)
                self._draw_sidebar()
        else:
            self._move_pos(self.COLS)

    # -- actions -----------------------------------------------------------------
    def on_back(self):
        if self.in_menu:
            self.close()
        else:
            self.in_menu = True
            if self.active_cat:
                self.menu_pos = next(
                    (i for i, it in enumerate(self.menu_items) if it["id"] == self.active_cat.get("id")),
                    self.menu_pos,
                )
            self._select()

    def on_ok(self):
        if self.in_menu:
            if not (0 <= self.menu_pos < len(self.menu_items)):
                return
            entry = self.menu_items[self.menu_pos]
            kind = entry.get("kind")
            if kind == "quit":
                self.close()
            elif kind == "search":
                self.in_menu = False
                self._draw_sidebar()
                self.open_search()
            elif kind == "hide":
                self.open_hide_menu()
            elif kind == "category":
                self.in_menu = False
                self._select_category(entry)
            return

        item = self._current()
        if not item:
            if self.active_cat:
                self._select_category(self.active_cat)
            return
        self._activate_item(item)

    def _activate_item(self, item):
        from Components.config import config

        if self.category_type == "live":
            play_url = item.get("real_url") or item.get("url")
            if play_url and str(play_url).startswith("stalker://"):
                play_url = None
            cmd_or_id = item.get("cmd") or item.get("stream_id")
            if not play_url and cmd_or_id and hasattr(self.api_client, "create_link"):
                self["hero_info"].setText("Generating stream link...")
                play_url = self.api_client.create_link(cmd_or_id, is_live=True)
            if play_url and "stream=&" in play_url:
                play_url = play_url.replace("stream=&", f"stream={item.get('stream_id')}&")
            if not play_url:
                self["hero_info"].setText("Error: Unable to resolve stream URL.")
                return
            add_to_history("live", item, api_client=self.api_client)
            player_type = config.plugins.LukaTV.player_live.value
            user_agent = getattr(self.api_client, "headers", {}).get("User-Agent", None)
            self.session.open(
                LukaTVPlayer,
                title=item.get("name", "Channel"),
                stream_url=play_url,
                user_agent=user_agent,
                picon_url=item.get("poster") or item.get("stream_icon") or "",
                stream_type="live",
                stream_id=item.get("stream_id", "unknown"),
                playlist=list(self.row_items),
                current_index=self.pos,
                api_client=self.api_client,
                player_type=player_type,
            )
            return

        if self.category_type == "series":
            add_to_history("series", item, api_client=self.api_client)
            from .series import LukaSeasonsScreen
            series_id = item.get("series_id") or item.get("stream_id")
            series_name = item.get("name", "")
            poster = item.get("poster") or item.get("stream_icon") or item.get("cover") or item.get("icon") or ""
            s_info = item.get("_series_info") or clean_series_title_and_info(series_name)
            tmdb_data = _load_cached_tmdb_series_json(s_info.get("clean_title") or series_name)
            self.session.open(
                LukaSeasonsScreen,
                self.api_client,
                series_id,
                series_name,
                poster,
                tmdb_data,
                series_info=s_info,
            )
            return

        # Movies (also handles Stalker items marked is_series)
        is_series = str(item.get("is_series", "0")).strip().lower() in ("1", "true", "yes") or int(item.get("has_files") or 0) > 1
        if is_series:
            from .series import LukaSeasonsScreen
            series_id = item.get("series_id") or item.get("stream_id")
            series_name = item.get("name", "")
            poster = item.get("poster") or item.get("stream_icon") or item.get("cover") or item.get("icon") or ""
            s_info = item.get("_series_info") or clean_series_title_and_info(series_name)
            tmdb_data = _load_cached_tmdb_series_json(s_info.get("clean_title") or series_name)
            self.session.open(
                LukaSeasonsScreen,
                self.api_client,
                series_id,
                series_name,
                poster,
                tmdb_data,
                series_info=s_info,
            )
            return

        play_url = item.get("real_url") or item.get("url")
        if play_url and str(play_url).startswith("stalker://"):
            play_url = None
        cmd_or_id = item.get("cmd") or item.get("stream_id")
        if not play_url and cmd_or_id and hasattr(self.api_client, "create_link"):
            self["hero_info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(cmd_or_id, is_live=False)
        if not play_url:
            self["hero_info"].setText("Error: Unable to resolve stream URL.")
            return
        add_to_history("movies", item, api_client=self.api_client)
        self._active_play_item = item
        self._active_play_url = play_url
        try:
            dl_enabled = config.plugins.LukaTV.download_enabled.value
        except Exception:
            dl_enabled = False
        try:
            tmdb_enabled = config.plugins.LukaTV.tmdb_enabled.value
        except Exception:
            tmdb_enabled = True
        if dl_enabled or tmdb_enabled:
            from .media_action import LukaMediaActionScreen
            tmdb_data = {"stars": "", "parental": "", "plot": item.get("plot", "")}
            self.session.openWithCallback(
                self._on_media_action_closed,
                LukaMediaActionScreen, item, play_url, tmdb_data, "movie", self.api_client,
            )
        else:
            self._launch_movie_player(item, play_url)

    def _on_media_action_closed(self, watch=False, item_data=None, play_url=None):
        if watch and getattr(self, "_active_play_item", None):
            self._launch_movie_player(self._active_play_item, getattr(self, "_active_play_url", ""))

    def _launch_movie_player(self, item_data, play_url):
        from Components.config import config
        player_type = config.plugins.LukaTV.player_vod.value
        user_agent = getattr(self.api_client, "headers", {}).get("User-Agent", None)
        playlist = [x.get("name") for x in self.row_items]
        self.session.open(
            LukaTVPlayer,
            title=item_data.get("name", "Movie"),
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=item_data.get("poster", ""),
            stream_type="movie",
            stream_id=item_data.get("stream_id", "unknown"),
            playlist=playlist,
            current_index=self.pos,
            api_client=self.api_client,
            player_type=player_type,
            main_title=item_data.get("name"),
            plot=item_data.get("plot", "") or item_data.get("overview", "") or item_data.get("description", ""),
        )

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self._apply_search_and_sort()

    def toggle_fav(self):
        if self.in_menu:
            return
        item = self._current()
        if not item:
            return
        toggle_favorite(self.category_type, item, api_client=self.api_client)
        self._refresh_fav_set()
        if self.active_cat and self.active_cat.get("id") == "fav":
            self._select_category(self.active_cat)
            return
        self._draw_row(full_reset=False)
        self["hero_info"].setText(f"Favorites updated: {item.get('_display_name') or item.get('name', '')}")

    def open_search(self):
        title_map = {"live": "Search Channels:", "movies": "Search Movies:", "series": "Search TV Series:"}
        self.session.openWithCallback(
            self._search_callback, VirtualKeyBoard, title=title_map[self.category_type], text=self.search_query
        )

    def _search_callback(self, text):
        if text is not None:
            self.search_query = text.strip().lower()
            self._apply_search_and_sort()

    def open_hide_menu(self):
        if not self.provider_cats:
            return
        hideable = [
            {"name": c.get("name", "Unknown"), "url": f"cat://{self.category_type}/{c.get('id')}", "stream_id": str(c.get("id"))}
            for c in self.provider_cats
        ]
        self.session.openWithCallback(
            self._on_hide_closed, LukaTVHideItemsScreen, self.cat_hide_type, hideable, self.api_client
        )

    def _on_hide_closed(self, changed=False):
        if changed:
            self._load_categories()


def _resolve_cached_poster_path(poster_url, name_candidates):
    """Return the first existing cached poster file (>100 bytes) across candidate names."""
    if not poster_url:
        return ""
    seen = set()
    for cand in (name_candidates or ()):
        name = str(cand or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        try:
            cp = get_image_path(poster_url, name, "poster")
            if cp and os.path.exists(cp) and os.path.getsize(cp) > 100:
                return cp
        except Exception:
            pass
    return ""


def _load_cached_tmdb_series_json(series_name):
    """Load cached series-level TMDB JSON from storage.imovie_folder if present."""
    try:
        clean_name, _ = get_clean_title_and_year(str(series_name or ""))
        if not clean_name:
            return {}
        cache_json = os.path.join(storage.imovie_folder, f"{clean_name}.json")
        if os.path.exists(cache_json):
            with open(cache_json, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def _fetch_series_tmdb_online(series_name):
    """Fetch series-level TMDB JSON (cached first) for hero backdrop & missing poster fallback."""
    cached = _load_cached_tmdb_series_json(series_name)
    if cached:
        return cached
    try:
        from Components.config import config
        try:
            tmdb_on = bool(config.plugins.LukaTV.tmdb_enabled.value)
        except Exception:
            tmdb_on = True
        if not tmdb_on:
            return {}
        from .utils import read_tmdb_api_key
        api_key = (read_tmdb_api_key() or "").strip()
        if not api_key:
            return {}
        try:
            lang = config.plugins.LukaTV.tmdb_language.value or "en-US"
        except Exception:
            lang = "en-US"
        clean_name, year = get_clean_title_and_year(str(series_name or ""))
        if not clean_name:
            return {}
        q = urllib.parse.quote(clean_name)
        yp = f"&first_air_date_year={year}" if year else ""
        s_url = f"https://api.themoviedb.org/3/search/tv?api_key={api_key}&query={q}&language={lang}{yp}"
        req = urllib.request.Request(s_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=4).read().decode("utf-8", "ignore"))
        results = data.get("results") or []
        if not results and yp:
            fb_url = f"https://api.themoviedb.org/3/search/tv?api_key={api_key}&query={q}&language={lang}"
            req_fb = urllib.request.Request(fb_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
            data = json.loads(urllib.request.urlopen(req_fb, timeout=4).read().decode("utf-8", "ignore"))
            results = data.get("results") or []
        if not results:
            return {}
        tid = results[0].get("id")
        d_url = f"https://api.themoviedb.org/3/tv/{tid}?api_key={api_key}&language={lang}"
        req_d = urllib.request.Request(d_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
        details = json.loads(urllib.request.urlopen(req_d, timeout=4).read().decode("utf-8", "ignore"))
        if isinstance(details, dict) and details.get("id"):
            os.makedirs(storage.imovie_folder, exist_ok=True)
            cache_json = os.path.join(storage.imovie_folder, f"{clean_name}.json")
            try:
                with open(cache_json, "w", encoding="utf-8") as f:
                    json.dump(details, f, ensure_ascii=False)
            except Exception:
                pass
            return details
    except Exception:
        pass
    return {}


class _NetflixSeriesSubBrowserBase(Screen):
    """Shared Netflix single-row + collapsible monochrome sidebar mechanics for Seasons & Episodes."""

    COLS = 8
    CARD_W = 200
    CARD_H = 296
    HERO_SIZE = (1400, 600)
    SIDE_CLOSED = 96
    SIDE_OPEN = 380
    MENU_SLOTS = 8

    def _init_netflix_widgets(self, section_label, status_hint, key_labels):
        self.closed = False
        self.in_menu = False
        self.menu_items = []
        self.menu_pos = 0
        self.menu_top = 0
        self.active_menu_entry = None
        self.row_items = []
        self.pos = 0
        self.row_start = 0
        self.row_token = 0
        self.hero_token = 0
        self._cells = {}
        self._asked = {}
        self._icon_pixmaps = {}

        self["hero"] = Pixmap()
        self["panel"] = Label("")
        self["menu_up"] = Label("")
        self["menu_down"] = Label("")
        self["brand"] = Label(f"LUKATV  •  {section_label}")
        self["clock"] = Label(time.strftime("%H:%M"))
        self["page_info"] = Label("")
        self["hero_title"] = Label("")
        self["hero_meta"] = Label("")
        self["hero_plot"] = Label("")
        self["hero_info"] = Label("")
        self["row_title"] = Label("")
        self["scrollbar_thumb"] = Label("")
        self["status"] = Label(status_hint)

        self["key_red"] = Label(key_labels[0])
        self["key_green"] = Label(key_labels[1])
        self["key_yellow"] = Label(key_labels[2])
        self["key_blue"] = Label(key_labels[3])

        for i in range(self.MENU_SLOTS):
            self[f"focus_{i}"] = Label("")
            self[f"mark_{i}"] = Label("")
            self[f"icon_{i}"] = Pixmap()
            self[f"menu_{i}"] = Label("")

        self.pic_pool = _RowPicturePool(workers=2)
        self.pics = {}
        for c in range(self.COLS):
            self[f"sel_{c}"] = Label("")
            self[f"card_bg_{c}"] = Pixmap()
            self[f"card_{c}"] = Label("")
            self[f"poster_{c}"] = Pixmap()
            self[f"tag_{c}"] = Label("")
            self[f"fav_{c}"] = Pixmap()
            self[f"title_{c}"] = Label("")
            self.pics[c] = self._make_loader(c, f"poster_{c}")
        self.pics["hero"] = self._make_loader("hero", "hero")

        self.clock_timer = eTimer()
        self.clock_timer.callback.append(self._tick_clock)
        self.hero_timer = eTimer()
        self.hero_timer.callback.append(self._start_hero)

    def _is_closed(self):
        return getattr(self, "closed", True) or not hasattr(self, "row_items")

    def _make_loader(self, key, widget_name):
        pic = ePicLoad()

        def _done(picInfo=None):
            if self._is_closed():
                return
            if key != "hero" and self._asked.get(key) != self.row_token:
                return
            try:
                ptr = pic.getData()
                w = self.get(widget_name)
                if ptr and w and getattr(w, "instance", None):
                    w.instance.setPixmap(ptr)
                    w.show()
                    if key != "hero":
                        card_lbl = self.get(f"card_{key}")
                        if card_lbl:
                            card_lbl.hide()
            except Exception:
                pass

        pic.PictureData.get().append(_done)
        return pic

    def _setup_wrapping_and_icons(self):
        for name in ("hero_title", "hero_plot"):
            if name in self:
                _set_label_wrap(self[name], True)
        for c in range(self.COLS):
            _set_label_wrap(self[f"card_{c}"], True)
            _set_label_wrap(self[f"title_{c}"], True)
        skins_dir = os.path.join(os.path.dirname(__file__), "skins")
        for fname in (
            "vs_search.png", "vs_home.png", "vs_movies.png", "vs_series.png",
            "vs_list.png", "vs_top.png", "vs_genres.png", "vs_history.png", "vs_quit.png",
        ):
            path = get_icon_path(skins_dir, fname)
            if os.path.exists(path):
                pix = None
                try:
                    pix = loadPNG(path)
                except Exception:
                    pix = None
                if not pix:
                    try:
                        pix = LoadPixmap(path)
                    except Exception:
                        pix = None
                self._icon_pixmaps[fname] = pix

    def _on_stop(self):
        self.closed = True
        for tname in ("clock_timer", "hero_timer", "bypass_timer"):
            t = getattr(self, tname, None)
            if t:
                try:
                    t.stop()
                except Exception:
                    pass
        pool = getattr(self, "pic_pool", None)
        if pool:
            try:
                pool.close()
            except Exception:
                pass

    def _tick_clock(self):
        if not self._is_closed():
            self["clock"].setText(time.strftime("%H:%M"))

    def _sync_menu_window(self):
        total = len(self.menu_items)
        if total <= self.MENU_SLOTS:
            self.menu_top = 0
            return
        if self.menu_pos < self.menu_top:
            self.menu_top = self.menu_pos
        elif self.menu_pos >= self.menu_top + self.MENU_SLOTS:
            self.menu_top = self.menu_pos - self.MENU_SLOTS + 1
        max_top = max(0, total - self.MENU_SLOTS)
        self.menu_top = max(0, min(self.menu_top, max_top))

    def _draw_sidebar(self):
        if self._is_closed():
            return
        panel = self.get("panel")
        if panel and getattr(panel, "instance", None):
            pw = scale_coord(self.SIDE_OPEN if self.in_menu else self.SIDE_CLOSED)
            panel.instance.resize(eSize(pw, scale_coord(1080)))
        self._sync_menu_window()
        total = len(self.menu_items)
        self["menu_up"].setText("▲" if self.menu_top > 0 else "")
        self["menu_down"].setText("▼" if (self.menu_top + self.MENU_SLOTS) < total else "")
        active_id = self.active_menu_entry.get("id") if self.active_menu_entry else None

        for i in range(self.MENU_SLOTS):
            mi = self.menu_top + i
            if mi < total:
                entry = self.menu_items[mi]
                is_focus = self.in_menu and mi == self.menu_pos
                is_mark = (not self.in_menu) and entry.get("kind") != "quit" and entry.get("id") == active_id
                self[f"focus_{i}"].show() if is_focus else self[f"focus_{i}"].hide()
                self[f"mark_{i}"].show() if is_mark else self[f"mark_{i}"].hide()
                self[f"menu_{i}"].setText(entry.get("name", ""))
                self[f"menu_{i}"].show() if self.in_menu else self[f"menu_{i}"].hide()
                pix = self._icon_pixmaps.get(entry.get("icon"))
                iw = self[f"icon_{i}"]
                if pix and getattr(iw, "instance", None):
                    iw.instance.setPixmap(pix)
                    iw.show()
                else:
                    iw.hide()
            else:
                self[f"focus_{i}"].hide()
                self[f"mark_{i}"].hide()
                self[f"menu_{i}"].hide()
                self[f"icon_{i}"].hide()

    def _update_scrollbar(self):
        if self._is_closed():
            return
        sb = self.get("scrollbar_thumb")
        if not sb or not getattr(sb, "instance", None):
            return
        total = len(self.row_items)
        bar_x = scale_coord(150)
        bar_y = scale_coord(978)
        bar_w = scale_coord(1712)
        bar_h = max(2, scale_coord(4))
        if total <= self.COLS:
            sb.instance.move(ePoint(bar_x, bar_y))
            sb.instance.resize(eSize(bar_w, bar_h))
            sb.show()
            return
        thumb_w = max(scale_coord(60), int(bar_w * (self.COLS / float(total))))
        max_pos = max(1, total - 1)
        pct = min(1.0, max(0.0, float(self.pos) / float(max_pos)))
        tx = bar_x + int(pct * (bar_w - thumb_w))
        sb.instance.move(ePoint(tx, bar_y))
        sb.instance.resize(eSize(thumb_w, bar_h))
        sb.show()

    def _current(self):
        if not self._is_closed() and self.row_items and 0 <= self.pos < len(self.row_items):
            return self.row_items[self.pos]
        return None

    def _poster_worker(self, slot, src_path, token):
        if self._is_closed() or self.row_token != token:
            return
        try:
            tw, th = scale_coord(self.CARD_W), scale_coord(self.CARD_H)
            digest = hashlib.md5(f"{src_path}|{tw}x{th}|0".encode("utf-8")).hexdigest()[:16]
            out_dir = storage.poster_folder
            os.makedirs(out_dir, exist_ok=True)
            dst_path = os.path.join(out_dir, f"vs_c_{digest}.jpg")
            if not (os.path.exists(dst_path) and os.path.getsize(dst_path) > 200):
                _prepare_card_jpeg(src_path, dst_path, (tw, th), contain=False)
            if not self._is_closed() and self.row_token == token:
                safe_call_from_thread(self._show_pic, slot, dst_path, token)
        except Exception as e:
            print(f"[LukaTV Netflix] sub-browser poster error: {e}")

    def _show_pic(self, key, path, token):
        if self._is_closed() or token != (self.hero_token if key == "hero" else self.row_token):
            return
        if not (path and os.path.exists(path)):
            return
        try:
            self._asked[key] = token
            size = self.HERO_SIZE if key == "hero" else (self.CARD_W, self.CARD_H)
            self.pics[key].setPara((scale_coord(size[0]), scale_coord(size[1]), 1, 1, False, 1, "#000E0E12"))
            self.pics[key].startDecode(path)
        except Exception:
            pass

    def _move_pos(self, step):
        if self._is_closed():
            return
        total = len(self.row_items)
        if total == 0:
            return
        new_pos = max(0, min(total - 1, self.pos + step))
        if new_pos == self.pos:
            return
        self.pos = new_pos
        old_start = self.row_start
        if self.pos < self.row_start:
            self.row_start = self.pos
        elif self.pos >= self.row_start + self.COLS:
            self.row_start = self.pos - self.COLS + 1
        if self.row_start != old_start:
            self._draw_row(full_reset=False)
        else:
            self._select()

    def _format_series_hero_meta(self, tmdb_data=None, extra_label=""):
        parts = []
        td = tmdb_data if isinstance(tmdb_data, dict) else {}
        if extra_label:
            parts.append(extra_label)
        else:
            parts.append("TV SERIES")
        s_info = getattr(self, "series_info", {}) or {}
        if s_info.get("lang"):
            parts.append(s_info["lang"])
        rel = str(td.get("first_air_date") or td.get("release_date") or "")
        yr = rel[:4] if len(rel) >= 4 else (s_info.get("year") or "")
        if yr:
            parts.append(str(yr))
        va = td.get("vote_average")
        if va:
            try:
                rv = float(va)
                if rv > 0:
                    parts.append(f"★ {rv:.1f}")
            except Exception:
                pass
        genres = ", ".join(g.get("name") for g in (td.get("genres") or [])[:3] if isinstance(g, dict) and g.get("name"))
        if genres:
            parts.append(genres)
        return "   •   ".join(p for p in parts if p)

    def _start_hero(self):
        if self._is_closed():
            return
        self.pic_pool.add(self._hero_worker, self.hero_token)

    def _hero_worker(self, token):
        if self._is_closed() or token != self.hero_token:
            return
        try:
            td = getattr(self, "tmdb_data", None) or {}
            bd_src = ""
            bp = td.get("backdrop_path") if isinstance(td, dict) else ""
            raw_name = getattr(self, "series_name", "") or "series"
            if bp:
                bd_url = f"https://image.tmdb.org/t/p/w1280{bp}"
                bd_local = get_image_path(bd_url, raw_name, "backdrop")
                if not (os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000):
                    try:
                        req_b = urllib.request.Request(bd_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
                        raw_b = urllib.request.urlopen(req_b, timeout=6).read()
                        if len(raw_b) > 1000:
                            os.makedirs(os.path.dirname(bd_local), exist_ok=True)
                            with open(bd_local, "wb") as f:
                                f.write(raw_b)
                    except Exception:
                        pass
                if os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000:
                    bd_src = bd_local

            if not bd_src:
                p_url = getattr(self, "poster_url", "") or ""
                if p_url:
                    bd_src = _resolve_cached_poster_path(
                        p_url, [raw_name, getattr(self, "raw_series_name", "")]
                    )

            if not bd_src or self._is_closed() or token != self.hero_token:
                return

            hw, hh = scale_coord(self.HERO_SIZE[0]), scale_coord(self.HERO_SIZE[1])
            digest = hashlib.md5(f"{raw_name}|{bd_src}|{hw}x{hh}".encode("utf-8")).hexdigest()[:16]
            os.makedirs(storage.backdrop_folder, exist_ok=True)
            fade_path = os.path.join(storage.backdrop_folder, f"vs_h_{digest}.jpg")
            if not (os.path.exists(fade_path) and os.path.getsize(fade_path) > 1000):
                _prepare_hero_backdrop(bd_src, fade_path, (hw, hh))

            if not self._is_closed() and token == self.hero_token:
                safe_call_from_thread(self._show_pic, "hero", fade_path, token)
        except Exception as e:
            print(f"[LukaTV Netflix] sub-browser hero error: {e}")


class LukaNetflixSeasonsScreen(_NetflixSeriesSubBrowserBase):
    """Netflix single-row + monochrome sidebar browser for TV Series seasons."""

    def __init__(self, session, api_client, series_id, series_name, poster_url="", tmdb_data=None, series_info=None):
        self.api_client = api_client
        self.series_id = series_id
        self.raw_series_name = str(series_name or "")
        self.series_info = series_info or clean_series_title_and_info(self.raw_series_name)
        self.series_name = self.series_info.get("clean_title") or self.raw_series_name
        self.poster_url = poster_url or ""
        self.tmdb_data = tmdb_data if isinstance(tmdb_data, dict) else {}
        if not self.poster_url and self.tmdb_data.get("poster_path"):
            self.poster_url = f"https://image.tmdb.org/t/p/w500{self.tmdb_data['poster_path']}"

        self.theme_hex = _get_theme_hex()
        self.skin = generate_netflix_category_skin("LukaNetflixSeasonsScreen", self.theme_hex)
        Screen.__init__(self, session)
        self.session = session

        self.seasons_data = []
        self.raw_episodes = []

        self._init_netflix_widgets(
            "SEASONS",
            "OK: Open Season  |  LEFT / MENU: Sidebar  |  EXIT: Back",
            ("Back / Menu", "All Episodes", "Play First", "Exit"),
        )
        self["hero_title"].setText(self.series_name)
        self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data))
        set_plot_text(self["hero_plot"], self.tmdb_data.get("overview", "") if isinstance(self.tmdb_data, dict) else "")
        self["hero_info"].setText("Loading seasons...")
        self["row_title"].setText(f"{self.series_name}  -  Seasons")

        self["actions"] = ActionMap([
            "DirectionActions", "OkCancelActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"
        ], {
            "ok": self.on_ok,
            "cancel": self.on_back,
            "red": self.on_back,
            "green": self.open_all_episodes,
            "yellow": self.play_first_episode,
            "blue": self.close,
            "menu": self.toggle_menu,
            "left": self.on_left,
            "right": self.on_right,
            "up": self.on_up,
            "down": self.on_down,
            "prevBouquet": self.page_prev,
            "nextBouquet": self.page_next,
        }, -1)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_stop)

    def _on_ready(self):
        self._setup_wrapping_and_icons()
        self._draw_sidebar()
        self.clock_timer.start(10000, False)
        self.hero_timer.start(150, True)
        threading.Thread(target=self._load_seasons_worker, daemon=True).start()

    def _load_seasons_worker(self):
        seasons, raw_eps = [], []
        try:
            if self.api_client:
                seasons, raw_eps = self.api_client.get_series_info(self.series_id)
        except Exception as e:
            print(f"[LukaTV Netflix] seasons load error: {e}")
        # Fetch TMDB if missing metadata or poster
        tmdb_fetched = {}
        if not self._is_closed() and (not self.tmdb_data or not self.poster_url):
            tmdb_fetched = _fetch_series_tmdb_online(self.series_name)
        if not self._is_closed():
            safe_call_from_thread(self._on_seasons_loaded, seasons or [], raw_eps or [], tmdb_fetched)

    def _on_seasons_loaded(self, seasons, raw_eps, tmdb_fetched):
        if self._is_closed():
            return
        if tmdb_fetched and isinstance(tmdb_fetched, dict):
            self.tmdb_data = tmdb_fetched
            if not self.poster_url and tmdb_fetched.get("poster_path"):
                self.poster_url = f"https://image.tmdb.org/t/p/w500{tmdb_fetched['poster_path']}"
            self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data))
            if tmdb_fetched.get("overview"):
                set_plot_text(self["hero_plot"], tmdb_fetched["overview"])

        self.raw_episodes = list(raw_eps or [])
        if not seasons and self.raw_episodes:
            self.bypass_timer = eTimer()
            self.bypass_timer.callback.append(self._open_episodes_bypass)
            self.bypass_timer.start(10, True)
            return

        ep_counts = {}
        for ep in self.raw_episodes:
            sn = ep.get("season_num")
            ep_counts[sn] = ep_counts.get(sn, 0) + 1

        if not seasons and self.raw_episodes:
            seen_nums = sorted({ep.get("season_num", 1) for ep in self.raw_episodes})
            seasons = [{"season_num": sn, "name": f"Season {sn}"} for sn in seen_nums]

        built_seasons = []
        for s in (seasons or []):
            s_num = s.get("season_num")
            s_name = s.get("name") or f"Season {s_num}"
            s_poster = s.get("poster") or self.poster_url
            cnt = ep_counts.get(s_num, s.get("episode_count", 0) or 0)
            built_seasons.append({
                "id": f"season_{s_num}",
                "season_num": s_num,
                "name": s_name,
                "poster": s_poster,
                "overview": s.get("overview", "") or "",
                "air_date": s.get("air_date", "") or "",
                "episode_count": cnt,
                "kind": "season",
                "icon": "vs_series.png",
            })

        self.seasons_data = built_seasons
        self.row_items = list(built_seasons)
        self.menu_items = [
            {"id": "all_eps", "name": "All Episodes", "kind": "all_eps", "icon": "vs_list.png"},
        ] + list(built_seasons) + [
            {"id": "quit", "name": "Back", "kind": "quit", "icon": "vs_quit.png"},
        ]
        self.menu_pos = 1 if built_seasons else 0
        self.active_menu_entry = built_seasons[0] if built_seasons else self.menu_items[0]
        self["hero_info"].setText("" if built_seasons else "No seasons found.")
        self._draw_row(full_reset=True)

    def _draw_row(self, full_reset=False):
        if self._is_closed():
            return
        if full_reset:
            self.row_token += 1
            for c in range(self.COLS):
                self[f"poster_{c}"].hide()
                self._cells[c] = None

        total = len(self.row_items)
        self["row_title"].setText(f"{self.series_name}  -  {total} Season(s)" if total else f"{self.series_name}  -  No Seasons")
        self["page_info"].setText(f"{self.pos + 1} / {total}" if total else "0 seasons")

        for c in range(self.COLS):
            idx = self.row_start + c
            card_bg = self[f"card_bg_{c}"]
            card = self[f"card_{c}"]
            tag = self[f"tag_{c}"]
            fav = self[f"fav_{c}"]
            title_w = self[f"title_{c}"]
            if idx >= total:
                card_bg.hide()
                card.hide()
                tag.hide()
                fav.hide()
                self[f"sel_{c}"].hide()
                title_w.setText("")
                self[f"poster_{c}"].hide()
                self._cells[c] = None
                continue

            item = self.row_items[idx]
            disp = str(item.get("name") or "")
            card_bg.show()
            card.setText(disp)
            card.show()
            title_w.setText(disp)
            fav.hide()

            cnt = int(item.get("episode_count") or 0)
            s_num = item.get("season_num")
            tag_txt = f"{cnt} Eps" if cnt > 0 else (f"S{s_num}" if s_num is not None else "")
            if tag_txt:
                tag.setText(tag_txt)
                tag.show()
            else:
                tag.hide()

            p_url = item.get("poster") or self.poster_url
            cell_key = f"{item.get('id')}|{p_url}"
            if self._cells.get(c) != cell_key:
                self._cells[c] = cell_key
                self[f"poster_{c}"].hide()
                card_bg.show()
                card.show()
                self._request_poster(c, item, p_url, self.row_token)

        self._select()

    def _request_poster(self, slot, item, poster_url, token):
        if not poster_url:
            return
        candidates = [f"{self.series_name} {item.get('name', '')}".strip(), self.series_name, self.raw_series_name]
        cached = _resolve_cached_poster_path(poster_url, candidates)
        if cached:
            self.pic_pool.add(self._poster_worker, slot, cached, token)
            return
        cache_name = self.series_name or self.raw_series_name or "series"
        local_path = get_image_path(poster_url, cache_name, "poster")

        def _dl_done(path):
            if not self._is_closed() and self.row_token == token and path and os.path.exists(path) and os.path.getsize(path) > 100:
                self.pic_pool.add(self._poster_worker, slot, path, token)

        download_image(poster_url, cache_name, _dl_done, "poster", local_path)

    def _select(self):
        if self._is_closed():
            return
        total = len(self.row_items)
        if total > 0:
            self["page_info"].setText(f"{self.pos + 1} / {total}")
        for c in range(self.COLS):
            idx = self.row_start + c
            on = (not self.in_menu) and (total > 0) and (idx == self.pos)
            self[f"sel_{c}"].show() if on else self[f"sel_{c}"].hide()

        self._update_scrollbar()
        self._draw_sidebar()

        item = self._current()
        if item:
            self.active_menu_entry = item
            cnt = int(item.get("episode_count") or 0)
            extra = f"{item.get('name')} ({cnt} eps)" if cnt > 0 else item.get("name", "")
            self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data, extra))
            overview = item.get("overview") or (self.tmdb_data.get("overview", "") if isinstance(self.tmdb_data, dict) else "")
            set_plot_text(self["hero_plot"], overview)
        self.hero_token += 1
        self.hero_timer.stop()
        self.hero_timer.start(260, True)

    def _open_episodes_bypass(self):
        if self._is_closed():
            return
        from .series import LukaEpisodesScreen
        self.session.openWithCallback(
            self.close,
            LukaEpisodesScreen,
            self.api_client,
            mode="season",
            episodes=self.raw_episodes,
            title=self.series_name,
            poster_url=self.poster_url,
            tmdb_data=self.tmdb_data,
            series_id=self.series_id,
            series_info=self.series_info,
            series_name=self.series_name,
            all_seasons=self.seasons_data,
            all_episodes=self.raw_episodes,
            current_season_num=None,
        )

    def _open_season(self, season_entry):
        from .series import LukaEpisodesScreen
        s_num = season_entry.get("season_num")
        eps = [ep for ep in self.raw_episodes if ep.get("season_num") == s_num]
        s_poster = season_entry.get("poster") or self.poster_url
        self.session.open(
            LukaEpisodesScreen,
            self.api_client,
            mode="season",
            episodes=eps,
            title=f"{self.series_name} - {season_entry.get('name')}",
            poster_url=s_poster,
            tmdb_data=self.tmdb_data,
            series_id=self.series_id,
            series_info=self.series_info,
            series_name=self.series_name,
            all_seasons=self.seasons_data,
            all_episodes=self.raw_episodes,
            current_season_num=s_num,
        )

    def open_all_episodes(self):
        if not self.raw_episodes:
            return
        from .series import LukaEpisodesScreen
        self.session.open(
            LukaEpisodesScreen,
            self.api_client,
            mode="season",
            episodes=list(self.raw_episodes),
            title=f"{self.series_name} - All Episodes",
            poster_url=self.poster_url,
            tmdb_data=self.tmdb_data,
            series_id=self.series_id,
            series_info=self.series_info,
            series_name=self.series_name,
            all_seasons=self.seasons_data,
            all_episodes=self.raw_episodes,
            current_season_num=None,
        )

    def play_first_episode(self):
        item = self._current()
        if item:
            self._open_season(item)
        elif self.raw_episodes:
            self.open_all_episodes()

    def toggle_menu(self):
        self.in_menu = not self.in_menu
        self._select()

    def on_left(self):
        if self.in_menu:
            return
        if not self.row_items or self.pos == 0:
            self.toggle_menu()
        else:
            self._move_pos(-1)

    def on_right(self):
        if self.in_menu:
            self.in_menu = False
            self._select()
        else:
            self._move_pos(1)

    def on_up(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos - 1) % len(self.menu_items)
            self._draw_sidebar()
        elif self.row_items:
            self._move_pos(-self.COLS)

    def on_down(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos + 1) % len(self.menu_items)
            self._draw_sidebar()
        elif self.row_items:
            self._move_pos(self.COLS)

    def page_prev(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = max(0, self.menu_pos - self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(-self.COLS)

    def page_next(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = min(len(self.menu_items) - 1, self.menu_pos + self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(self.COLS)

    def on_back(self):
        if self.in_menu:
            self.close()
        else:
            self.in_menu = True
            self._select()

    def on_ok(self):
        if self.in_menu:
            if not (0 <= self.menu_pos < len(self.menu_items)):
                return
            entry = self.menu_items[self.menu_pos]
            kind = entry.get("kind")
            if kind == "quit":
                self.close()
            elif kind == "all_eps":
                self.in_menu = False
                self._draw_sidebar()
                self.open_all_episodes()
            elif kind == "season":
                self.in_menu = False
                self._draw_sidebar()
                self._open_season(entry)
            return
        item = self._current()
        if item:
            self._open_season(item)


class LukaNetflixEpisodesScreen(_NetflixSeriesSubBrowserBase):
    """Netflix single-row + monochrome sidebar browser for TV Series episodes."""

    def __init__(
        self,
        session,
        api_client,
        mode="season",
        episodes=None,
        title="Episodes",
        poster_url="",
        tmdb_data=None,
        series_id="",
        series_info=None,
        series_name="",
        all_seasons=None,
        all_episodes=None,
        current_season_num=None,
    ):
        self.api_client = api_client
        self.mode = mode
        self.raw_series_name = str(series_name or title.split(" - ")[0] or "")
        self.series_info = series_info or clean_series_title_and_info(self.raw_series_name)
        self.series_name = str(series_name or self.series_info.get("clean_title") or self.raw_series_name)
        self.screen_title = title
        self.category_type = "series"
        self.poster_url = poster_url or ""
        self.tmdb_data = tmdb_data if isinstance(tmdb_data, dict) else {}
        if not self.poster_url and self.tmdb_data.get("poster_path"):
            self.poster_url = f"https://image.tmdb.org/t/p/w500{self.tmdb_data['poster_path']}"
        self.series_id = series_id
        self.all_seasons = list(all_seasons or [])
        self.all_episodes = list(all_episodes or (episodes or []))
        self.current_season_num = current_season_num
        self.raw_episodes = list(episodes or [])
        self.full_episodes = []
        self.search_query = ""
        self.sort_az = False

        self.theme_hex = _get_theme_hex()
        self.skin = generate_netflix_category_skin("LukaNetflixEpisodesScreen", self.theme_hex)
        Screen.__init__(self, session)
        self.session = session

        self._init_netflix_widgets(
            "EPISODES",
            "OK: Play / Details  |  YELLOW: Play Direct  |  MENU: Seasons",
            ("Back / Menu", "Sort A-Z", "Play Direct", "Search"),
        )
        self["hero_title"].setText(self.screen_title)
        self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data))
        set_plot_text(self["hero_plot"], self.tmdb_data.get("overview", "") if isinstance(self.tmdb_data, dict) else "")
        self["hero_info"].setText("")
        self["row_title"].setText(self.screen_title)

        self["actions"] = ActionMap([
            "DirectionActions", "OkCancelActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"
        ], {
            "ok": self.on_ok,
            "cancel": self.on_back,
            "red": self.on_back,
            "green": self.toggle_sort,
            "yellow": self.play_direct,
            "blue": self.open_search,
            "menu": self.toggle_menu,
            "left": self.on_left,
            "right": self.on_right,
            "up": self.on_up,
            "down": self.on_down,
            "prevBouquet": self.page_prev,
            "nextBouquet": self.page_next,
        }, -1)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_stop)

    def _build_episode_items(self, raw_eps):
        built = []
        for idx, ep in enumerate(raw_eps or []):
            if not isinstance(ep, dict):
                continue
            raw_ep_name = ep.get("name") or f"Episode {idx + 1}"
            ep_info = clean_series_title_and_info(raw_ep_name)
            clean_ep_title = ep_info.get("clean_title") or raw_ep_name
            ep_str = ep_info.get("episode_str") or ""
            if not ep_str and ep.get("episode_num"):
                try:
                    ep_str = f"EP {int(ep['episode_num']):02d}"
                except Exception:
                    ep_str = f"EP {ep['episode_num']}"
            display_title = f"{ep_str} - {clean_ep_title}" if (ep_str and ep_str.lower() not in clean_ep_title.lower()) else clean_ep_title
            ep_poster = ep.get("poster") or self.poster_url
            built.append({
                "type": "episode",
                "id": f"ep_{ep.get('stream_id') or idx}",
                "stream_id": ep.get("stream_id"),
                "name": display_title,
                "clean_name": clean_ep_title,
                "raw_name": raw_ep_name,
                "ep_info": ep_info,
                "ep_badge": ep_str or f"#{idx + 1}",
                "url": ep.get("url"),
                "cmd": ep.get("cmd"),
                "poster": ep_poster,
                "series_poster": self.poster_url,
                "series_name": self.series_name,
                "plot": ep.get("plot", "") or "",
                "duration": ep.get("duration", "") or "",
                "rating": ep.get("rating", "") or "",
                "season_num": ep.get("season_num"),
            })
        return built

    def _build_sidebar_menu(self):
        menu = [{"id": "search", "name": "Search", "kind": "search", "icon": "vs_search.png"}]
        if self.all_seasons:
            menu.append({"id": "all_eps", "name": "All Episodes", "kind": "all_eps", "icon": "vs_list.png"})
            for s in self.all_seasons:
                menu.append({
                    "id": f"season_{s.get('season_num')}",
                    "name": s.get("name") or f"Season {s.get('season_num')}",
                    "kind": "season",
                    "season_num": s.get("season_num"),
                    "poster": s.get("poster") or self.poster_url,
                    "icon": "vs_series.png",
                })
        menu.append({"id": "quit", "name": "Back", "kind": "quit", "icon": "vs_quit.png"})
        self.menu_items = menu
        if self.current_season_num is not None:
            target_id = f"season_{self.current_season_num}"
        else:
            target_id = "all_eps" if self.all_seasons else "search"
        self.menu_pos = next((i for i, m in enumerate(menu) if m["id"] == target_id), 0)
        self.active_menu_entry = menu[self.menu_pos] if menu else None

    def _on_ready(self):
        self._setup_wrapping_and_icons()
        if self.mode == "history":
            data = load_user_data(self.api_client)
            self.raw_episodes = data.get(self.category_type, {}).get("history", [])
        if not self.poster_url and self.raw_episodes:
            self.poster_url = self.raw_episodes[0].get("poster") or ""
        self._build_sidebar_menu()
        self.full_episodes = self._build_episode_items(self.raw_episodes)
        self._apply_search_and_sort()
        self.clock_timer.start(10000, False)
        self.hero_timer.start(150, True)

    def _apply_search_and_sort(self):
        q = (self.search_query or "").strip().lower()
        filtered = [
            it for it in self.full_episodes
            if (not q or q in str(it.get("name", "")).lower() or q in str(it.get("raw_name", "")).lower())
        ]
        if self.sort_az:
            filtered.sort(key=lambda x: str(x.get("name", "")).lower())
            self["key_green"].setText("Ep Order")
        else:
            self["key_green"].setText("Sort A-Z")
        self.row_items = filtered
        self.pos = 0
        self.row_start = 0
        self._draw_row(full_reset=True)

    def _draw_row(self, full_reset=False):
        if self._is_closed():
            return
        if full_reset:
            self.row_token += 1
            for c in range(self.COLS):
                self[f"poster_{c}"].hide()
                self._cells[c] = None

        total = len(self.row_items)
        search_s = f"  •  Search: {self.search_query}" if self.search_query else ""
        if total == 0:
            self["row_title"].setText(f"{self.screen_title}{search_s}  -  No episodes found")
            self["page_info"].setText("0 episodes")
        else:
            self["row_title"].setText(f"{self.screen_title}{search_s}")
            self["page_info"].setText(f"{self.pos + 1} / {total}")

        for c in range(self.COLS):
            idx = self.row_start + c
            card_bg = self[f"card_bg_{c}"]
            card = self[f"card_{c}"]
            tag = self[f"tag_{c}"]
            fav = self[f"fav_{c}"]
            title_w = self[f"title_{c}"]
            if idx >= total:
                card_bg.hide()
                card.hide()
                tag.hide()
                fav.hide()
                self[f"sel_{c}"].hide()
                title_w.setText("")
                self[f"poster_{c}"].hide()
                self._cells[c] = None
                continue

            item = self.row_items[idx]
            disp = str(item.get("name") or "")
            card_bg.show()
            card.setText(disp)
            card.show()
            title_w.setText(disp)
            fav.hide()

            badge = str(item.get("ep_badge") or "")
            if badge:
                tag.setText(badge)
                tag.show()
            else:
                tag.hide()

            p_url = item.get("poster") or self.poster_url
            cell_key = f"{item.get('id')}|{p_url}"
            if self._cells.get(c) != cell_key:
                self._cells[c] = cell_key
                self[f"poster_{c}"].hide()
                card_bg.show()
                card.show()
                self._request_poster(c, item, p_url, self.row_token)

        self._select()

    def _request_poster(self, slot, item, poster_url, token):
        if not poster_url:
            return
        candidates = [
            item.get("raw_name", ""),
            item.get("clean_name", ""),
            self.series_name,
            self.raw_series_name,
        ]
        cached = _resolve_cached_poster_path(poster_url, candidates)
        if cached:
            self.pic_pool.add(self._poster_worker, slot, cached, token)
            return
        cache_name = self.series_name or self.raw_series_name or item.get("raw_name") or "episode"
        local_path = get_image_path(poster_url, cache_name, "poster")

        def _dl_done(path):
            if not self._is_closed() and self.row_token == token and path and os.path.exists(path) and os.path.getsize(path) > 100:
                self.pic_pool.add(self._poster_worker, slot, path, token)

        download_image(poster_url, cache_name, _dl_done, "poster", local_path)

    def _select(self):
        if self._is_closed():
            return
        total = len(self.row_items)
        if total > 0:
            self["page_info"].setText(f"{self.pos + 1} / {total}")
        for c in range(self.COLS):
            idx = self.row_start + c
            on = (not self.in_menu) and (total > 0) and (idx == self.pos)
            self[f"sel_{c}"].show() if on else self[f"sel_{c}"].hide()

        self._update_scrollbar()
        self._draw_sidebar()

        item = self._current()
        if item:
            self["hero_title"].setText(item.get("name") or self.screen_title)
            meta_extra = item.get("ep_badge") or "EPISODE"
            if item.get("duration"):
                meta_extra = f"{meta_extra}  •  {item['duration']}"
            self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data, meta_extra))
            plot = item.get("plot") or (self.tmdb_data.get("overview", "") if isinstance(self.tmdb_data, dict) else "")
            set_plot_text(self["hero_plot"], plot)
        else:
            self["hero_title"].setText(self.screen_title)
            self["hero_meta"].setText(self._format_series_hero_meta(self.tmdb_data))
        self.hero_token += 1
        self.hero_timer.stop()
        self.hero_timer.start(260, True)

    def _switch_to_season(self, season_entry):
        if season_entry.get("kind") == "all_eps":
            self.current_season_num = None
            self.screen_title = f"{self.series_name} - All Episodes"
            self.raw_episodes = list(self.all_episodes)
        else:
            s_num = season_entry.get("season_num")
            self.current_season_num = s_num
            self.screen_title = f"{self.series_name} - {season_entry.get('name')}"
            if season_entry.get("poster"):
                self.poster_url = season_entry["poster"]
            self.raw_episodes = [ep for ep in self.all_episodes if ep.get("season_num") == s_num]
        self.active_menu_entry = season_entry
        self.search_query = ""
        self.full_episodes = self._build_episode_items(self.raw_episodes)
        self._apply_search_and_sort()

    def toggle_menu(self):
        self.in_menu = not self.in_menu
        self._select()

    def on_left(self):
        if self.in_menu:
            return
        if not self.row_items or self.pos == 0:
            self.toggle_menu()
        else:
            self._move_pos(-1)

    def on_right(self):
        if self.in_menu:
            self.in_menu = False
            self._select()
        else:
            self._move_pos(1)

    def on_up(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos - 1) % len(self.menu_items)
            self._draw_sidebar()
        elif self.row_items:
            self._move_pos(-self.COLS)

    def on_down(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos + 1) % len(self.menu_items)
            self._draw_sidebar()
        elif self.row_items:
            self._move_pos(self.COLS)

    def page_prev(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = max(0, self.menu_pos - self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(-self.COLS)

    def page_next(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = min(len(self.menu_items) - 1, self.menu_pos + self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(self.COLS)

    def on_back(self):
        if self.in_menu:
            self.close()
        else:
            self.in_menu = True
            self._select()

    def toggle_sort(self):
        self.sort_az = not self.sort_az
        self._apply_search_and_sort()

    def open_search(self):
        self.session.openWithCallback(
            self._search_callback, VirtualKeyBoard, title="Search Episodes:", text=self.search_query
        )

    def _search_callback(self, text):
        if text is not None:
            self.search_query = text.strip().lower()
            self._apply_search_and_sort()

    def on_ok(self):
        if self.in_menu:
            if not (0 <= self.menu_pos < len(self.menu_items)):
                return
            entry = self.menu_items[self.menu_pos]
            kind = entry.get("kind")
            if kind == "quit":
                self.close()
            elif kind == "search":
                self.in_menu = False
                self._draw_sidebar()
                self.open_search()
            elif kind in ("season", "all_eps"):
                self.in_menu = False
                self._switch_to_season(entry)
            return
        self._play_selected(direct=False)

    def play_direct(self):
        if not self.in_menu:
            self._play_selected(direct=True)

    def _play_selected(self, direct=False):
        item_data = self._current()
        if not item_data:
            return
        play_url = item_data.get("url")
        if play_url and str(play_url).startswith(("stalker://", "series://")):
            play_url = None
        cmd_or_id = item_data.get("cmd") or item_data.get("stream_id")
        if not play_url and cmd_or_id and hasattr(self.api_client, "create_link"):
            self["hero_info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(cmd_or_id, is_live=False)
        if not play_url:
            self["hero_info"].setText("Error: Unable to resolve stream URL.")
            return

        # Ensure series poster always flows into history, media_action, and player
        item_data = dict(item_data)
        item_data["poster"] = item_data.get("poster") or self.poster_url
        item_data["series_poster"] = self.poster_url
        item_data["series_name"] = self.series_name
        add_to_history(self.category_type, item_data, api_client=self.api_client)

        self._active_play_item = item_data
        self._active_play_url = play_url

        if direct:
            self._launch_player(item_data, play_url)
            return

        from Components.config import config
        try:
            dl_enabled = config.plugins.LukaTV.download_enabled.value
        except Exception:
            dl_enabled = False
        try:
            tmdb_enabled = config.plugins.LukaTV.tmdb_enabled.value
        except Exception:
            tmdb_enabled = True

        if dl_enabled or tmdb_enabled:
            from .media_action import LukaMediaActionScreen
            stars = f"★ {round(self.tmdb_data.get('vote_average', 0), 1)}" if self.tmdb_data.get("vote_average") else ""
            tmdb_dict = {
                "stars": stars,
                "parental": "TV-14",
                "plot": item_data.get("plot") or self.tmdb_data.get("overview", ""),
            }
            self.session.openWithCallback(
                self._on_media_action_closed,
                LukaMediaActionScreen,
                item_data,
                play_url,
                tmdb_dict,
                "series",
                self.api_client,
            )
        else:
            self._launch_player(item_data, play_url)

    def _on_media_action_closed(self, watch=False, item_data=None, play_url=None):
        if watch and getattr(self, "_active_play_item", None):
            self._launch_player(self._active_play_item, getattr(self, "_active_play_url", ""))

    def _launch_player(self, item_data, play_url):
        from Components.config import config
        player_type = config.plugins.LukaTV.player_series.value
        user_agent = getattr(self.api_client, "headers", {}).get("User-Agent", None)
        playlist = list(self.row_items)
        poster_for_player = item_data.get("poster") or self.poster_url
        plot = item_data.get("plot") or self.tmdb_data.get("overview", "")
        self.session.open(
            LukaTVPlayer,
            title=item_data.get("name", "Episode"),
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=poster_for_player,
            stream_type="series",
            stream_id=item_data.get("stream_id", "unknown"),
            playlist=playlist,
            current_index=self.pos,
            api_client=self.api_client,
            player_type=player_type,
            main_title=self.series_name,
            plot=plot,
        )


class LukaNetflixTrendingScreen(_NetflixSeriesSubBrowserBase):
    """Netflix single-row + monochrome sidebar browser for TMDB Trending (two-stage fast load)."""

    FILTERS = [
        ("all", "Filter: All"),
        ("account", "Filter: In Account"),
        ("movie", "Filter: Movies"),
        ("tv", "Filter: Series"),
    ]

    def __init__(self, session, api_client=None):
        self.api_client = api_client
        self.time_window = "week"
        self.filter_idx = 0
        self.search_query = ""
        self.all_trending = []
        self.match_index = None
        self.matching_in_progress = False
        self.fetch_seq = 0
        self.theme_hex = _get_theme_hex()
        self.skin = generate_netflix_category_skin("LukaNetflixTrendingScreen", self.theme_hex)
        Screen.__init__(self, session)
        self.session = session

        self._init_netflix_widgets(
            "TRENDING",
            "OK: Play / Details  |  YELLOW: Play Direct  |  MENU: Views",
            ("Back / Menu", "Filter: All", "Play Direct", "Window: Week"),
        )
        self["hero_title"].setText("Trending This Week")
        self["hero_meta"].setText("TMDB  •  Loading...")
        self["hero_info"].setText("Fetching TMDB trending...")
        self["row_title"].setText("Trending This Week  -  loading...")

        self.menu_items = [
            {"id": "week", "name": "Trending Week", "kind": "window", "window": "week", "icon": "vs_top.png"},
            {"id": "day", "name": "Trending Today", "kind": "window", "window": "day", "icon": "vs_history.png"},
            {"id": "account", "name": "In My Account", "kind": "filter", "filter_idx": 1, "icon": "vs_home.png"},
            {"id": "movie", "name": "Movies", "kind": "filter", "filter_idx": 2, "icon": "vs_movies.png"},
            {"id": "tv", "name": "Series", "kind": "filter", "filter_idx": 3, "icon": "vs_series.png"},
            {"id": "search", "name": "Search", "kind": "search", "icon": "vs_search.png"},
            {"id": "quit", "name": "Back", "kind": "quit", "icon": "vs_quit.png"},
        ]
        self.menu_pos = 0
        self.active_menu_entry = self.menu_items[0]

        self["actions"] = ActionMap([
            "DirectionActions", "OkCancelActions", "ColorActions", "MenuActions", "ChannelSelectBaseActions"
        ], {
            "ok": self.on_ok,
            "cancel": self.on_back,
            "red": self.on_back,
            "green": self.cycle_filter,
            "yellow": self.play_direct,
            "blue": self.toggle_window,
            "menu": self.toggle_menu,
            "left": self.on_left,
            "right": self.on_right,
            "up": self.on_up,
            "down": self.on_down,
            "prevBouquet": self.page_prev,
            "nextBouquet": self.page_next,
        }, -1)

        self.onLayoutFinish.append(self._on_ready)
        self.onClose.append(self._on_stop)

    def _on_ready(self):
        self._setup_wrapping_and_icons()
        self._draw_sidebar()
        self.clock_timer.start(10000, False)
        self._start_trending_fetch()
        if self.api_client and self.match_index is None and not self.matching_in_progress:
            self.matching_in_progress = True
            threading.Thread(target=self._match_account_worker, daemon=True).start()

    def _start_trending_fetch(self):
        if self._is_closed():
            return
        self.fetch_seq += 1
        seq = self.fetch_seq
        win = self.time_window
        label = "Trending Today" if win == "day" else "Trending This Week"
        self["key_blue"].setText("Window: Today" if win == "day" else "Window: Week")
        self["row_title"].setText(f"{label}  -  loading...")
        self["hero_info"].setText("Fetching TMDB trending...")
        threading.Thread(target=self._fetch_trending_worker, args=(seq, win), daemon=True).start()

    def _fetch_trending_worker(self, seq, win):
        if self._is_closed() or seq != self.fetch_seq:
            return
        from .trending import fetch_tmdb_trending
        res = fetch_tmdb_trending(win)
        if not self._is_closed() and seq == self.fetch_seq:
            safe_call_from_thread(self._on_trending_loaded, seq, win, res)

    def _on_trending_loaded(self, seq, win, trend_res):
        if self._is_closed() or seq != self.fetch_seq or win != self.time_window:
            return
        if not trend_res or not trend_res.get("ok"):
            err = trend_res.get("error", "Failed to load trending.") if trend_res else "Error."
            self["hero_info"].setText(err)
            self["row_title"].setText("Trending  -  unavailable")
            self.all_trending = []
            self.row_items = []
            self._draw_row(full_reset=True)
            return
        self.all_trending = list(trend_res.get("items") or [])
        if self.matching_in_progress and self.match_index is None:
            self["hero_info"].setText("Checking matches in your account...")
        else:
            self["hero_info"].setText("")
        self._apply_filter(reset_pos=True)

    def _match_account_worker(self):
        if self._is_closed() or not self.api_client:
            return
        from .trending import build_account_match_index
        idx = build_account_match_index(self.api_client)
        if not self._is_closed():
            safe_call_from_thread(self._on_match_index_ready, idx)

    def _on_match_index_ready(self, idx):
        if self._is_closed():
            return
        self.match_index = idx
        self.matching_in_progress = False
        self["hero_info"].setText("")
        if self.all_trending:
            self._apply_filter(reset_pos=False)

    def _apply_filter(self, reset_pos=True):
        if self._is_closed():
            return
        from .trending import match_tmdb_to_account
        flt = self.FILTERS[self.filter_idx][0]
        self["key_green"].setText(self.FILTERS[self.filter_idx][1])
        q = (self.search_query or "").strip().lower()
        prev_cur = self._current()
        prev_key = (prev_cur.get("media_type"), prev_cur.get("id")) if prev_cur else None

        filtered = []
        matched_count = 0
        for raw_t in self.all_trending:
            matched = match_tmdb_to_account(raw_t, self.match_index) if self.match_index else None
            if matched:
                matched_count += 1
            if flt == "account" and not matched:
                continue
            if flt == "movie" and raw_t.get("media_type") != "movie":
                continue
            if flt == "tv" and raw_t.get("media_type") != "tv":
                continue
            if q and q not in str(raw_t.get("title", "")).lower() and q not in str(raw_t.get("original_title", "")).lower():
                continue
            entry = dict(raw_t)
            entry["_matched"] = matched
            filtered.append(entry)

        self.row_items = filtered
        self._matched_total = matched_count
        if reset_pos:
            self.pos = 0
            self.row_start = 0
        elif prev_key:
            found_idx = next((i for i, it in enumerate(filtered) if (it.get("media_type"), it.get("id")) == prev_key), 0)
            self.pos = min(found_idx, max(0, len(filtered) - 1))
            if self.pos < self.row_start:
                self.row_start = self.pos
            elif self.pos >= self.row_start + self.COLS:
                self.row_start = max(0, self.pos - self.COLS + 1)
        else:
            self.pos = min(self.pos, max(0, len(filtered) - 1))
            self.row_start = min(self.row_start, self.pos)

        self._draw_row(full_reset=reset_pos)

    def _draw_row(self, full_reset=False):
        if self._is_closed():
            return
        if full_reset:
            self.row_token += 1
            for c in range(self.COLS):
                self[f"poster_{c}"].hide()
                self._cells[c] = None

        win_lbl = "Trending Today" if self.time_window == "day" else "Trending This Week"
        flt_lbl = self.FILTERS[self.filter_idx][1].replace("Filter: ", "")
        search_s = f"  •  Search: {self.search_query}" if self.search_query else ""
        matched_s = f"  •  {getattr(self, '_matched_total', 0)} in account" if self.match_index else ""
        total = len(self.row_items)
        if total == 0:
            if self.matching_in_progress and self.FILTERS[self.filter_idx][0] == "account":
                self["row_title"].setText(f"{win_lbl}  •  Scanning account...")
            else:
                self["row_title"].setText(f"{win_lbl}  •  {flt_lbl}{search_s}  -  0 items")
            self["page_info"].setText("0 items")
        else:
            self["row_title"].setText(f"{win_lbl}  •  {flt_lbl}{search_s}{matched_s}")
            self["page_info"].setText(f"{self.pos + 1} / {total}")

        for c in range(self.COLS):
            idx = self.row_start + c
            card_bg = self[f"card_bg_{c}"]
            card = self[f"card_{c}"]
            tag = self[f"tag_{c}"]
            fav = self[f"fav_{c}"]
            title_w = self[f"title_{c}"]
            if idx >= total:
                card_bg.hide()
                card.hide()
                tag.hide()
                fav.hide()
                self[f"sel_{c}"].hide()
                title_w.setText("")
                self[f"poster_{c}"].hide()
                self._cells[c] = None
                continue

            item = self.row_items[idx]
            disp = str(item.get("title") or "")
            card_bg.show()
            card.setText(disp)
            card.show()
            title_w.setText(disp)
            fav.hide()

            if item.get("_matched"):
                tag.setText("✓ IN ACCOUNT")
                tag.show()
            elif item.get("rating"):
                tag.setText(f"★ {item['rating']}")
                tag.show()
            elif item.get("kind"):
                tag.setText(item["kind"])
                tag.show()
            else:
                tag.hide()

            p_url = item.get("poster") or ""
            cell_key = f"{item.get('media_type')}_{item.get('id')}|{p_url}"
            if self._cells.get(c) != cell_key:
                self._cells[c] = cell_key
                self[f"poster_{c}"].hide()
                card_bg.show()
                card.show()
                self._request_poster(c, item, p_url, self.row_token)

        self._select()

    def _request_poster(self, slot, item, poster_url, token):
        if not poster_url:
            return
        name = item.get("title") or f"tmdb_{item.get('id', 'item')}"
        cached = _resolve_cached_poster_path(poster_url, [name, item.get("original_title", "")])
        if cached:
            self.pic_pool.add(self._poster_worker, slot, cached, token)
            return
        local_path = get_image_path(poster_url, name, "poster")

        def _dl_done(path):
            if not self._is_closed() and self.row_token == token and path and os.path.exists(path) and os.path.getsize(path) > 100:
                self.pic_pool.add(self._poster_worker, slot, path, token)

        download_image(poster_url, name, _dl_done, "poster", local_path)

    def _select(self):
        if self._is_closed():
            return
        total = len(self.row_items)
        if total > 0:
            self["page_info"].setText(f"{self.pos + 1} / {total}")
        for c in range(self.COLS):
            idx = self.row_start + c
            on = (not self.in_menu) and (total > 0) and (idx == self.pos)
            self[f"sel_{c}"].show() if on else self[f"sel_{c}"].hide()

        self._update_scrollbar()
        self._draw_sidebar()

        item = self._current()
        self.hero_token += 1
        self.hero_timer.stop()
        if not item:
            self["hero_title"].setText("Trending This Week" if self.time_window == "week" else "Trending Today")
            self["hero_meta"].setText("")
            self["hero_plot"].setText("")
            self["hero"].hide()
            return

        self["hero_title"].setText(item.get("title", ""))
        parts = []
        if item.get("_matched"):
            parts.append("✓ IN ACCOUNT")
        if item.get("kind"):
            parts.append(item["kind"])
        if item.get("year"):
            parts.append(item["year"])
        if item.get("rating"):
            parts.append(f"★ {item['rating']}")
        self["hero_meta"].setText("   •   ".join(parts))
        set_plot_text(self["hero_plot"], item.get("overview") or "No overview available.")
        self.hero_timer.start(220, True)

    def _start_hero(self):
        if self._is_closed():
            return
        item = self._current()
        if item:
            self.pic_pool.add(self._hero_worker, dict(item), self.hero_token)

    def _hero_worker(self, item, token):
        if self._is_closed() or token != self.hero_token:
            return
        try:
            name = item.get("title") or f"tmdb_{item.get('id', 'item')}"
            bd_url = item.get("backdrop") or ""
            bd_src = ""
            if bd_url:
                bd_local = get_image_path(bd_url, name, "backdrop")
                if not (os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000):
                    try:
                        req_b = urllib.request.Request(bd_url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
                        raw_b = urllib.request.urlopen(req_b, timeout=6).read()
                        if len(raw_b) > 1000:
                            os.makedirs(os.path.dirname(bd_local), exist_ok=True)
                            with open(bd_local, "wb") as f:
                                f.write(raw_b)
                    except Exception:
                        pass
                if os.path.exists(bd_local) and os.path.getsize(bd_local) > 1000:
                    bd_src = bd_local

            if not bd_src and item.get("poster"):
                bd_src = _resolve_cached_poster_path(item["poster"], [name, item.get("original_title", "")])

            if not bd_src or self._is_closed() or token != self.hero_token:
                return

            hw, hh = scale_coord(self.HERO_SIZE[0]), scale_coord(self.HERO_SIZE[1])
            digest = hashlib.md5(f"trend_{item.get('media_type')}_{item.get('id')}|{bd_src}|{hw}x{hh}".encode("utf-8")).hexdigest()[:16]
            os.makedirs(storage.backdrop_folder, exist_ok=True)
            fade_path = os.path.join(storage.backdrop_folder, f"vs_h_{digest}.jpg")
            if not (os.path.exists(fade_path) and os.path.getsize(fade_path) > 1000):
                _prepare_hero_backdrop(bd_src, fade_path, (hw, hh))

            if not self._is_closed() and token == self.hero_token:
                safe_call_from_thread(self._show_pic, "hero", fade_path, token)
        except Exception as e:
            print(f"[LukaTV Netflix] trending hero error: {e}")

    def toggle_menu(self):
        self.in_menu = not self.in_menu
        self._select()

    def on_left(self):
        if self.in_menu:
            return
        if not self.row_items or self.pos == 0:
            self.toggle_menu()
        else:
            self._move_pos(-1)

    def on_right(self):
        if self.in_menu:
            self.in_menu = False
            self._select()
        else:
            self._move_pos(1)

    def on_up(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos - 1) % len(self.menu_items)
            self._draw_sidebar()
        else:
            self.cycle_filter()

    def on_down(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = (self.menu_pos + 1) % len(self.menu_items)
            self._draw_sidebar()
        else:
            self.cycle_filter()

    def page_prev(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = max(0, self.menu_pos - self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(-self.COLS)

    def page_next(self):
        if self.in_menu and self.menu_items:
            self.menu_pos = min(len(self.menu_items) - 1, self.menu_pos + self.MENU_SLOTS)
            self._draw_sidebar()
        else:
            self._move_pos(self.COLS)

    def on_back(self):
        if self.in_menu:
            self.close()
        else:
            self.in_menu = True
            self._select()

    def cycle_filter(self):
        self.filter_idx = (self.filter_idx + 1) % len(self.FILTERS)
        self._apply_filter(reset_pos=True)

    def toggle_window(self):
        self.time_window = "day" if self.time_window == "week" else "week"
        self.active_menu_entry = self.menu_items[1 if self.time_window == "day" else 0]
        self._start_trending_fetch()

    def open_search(self):
        self.session.openWithCallback(
            self._search_callback, VirtualKeyBoard, title="Search Trending:", text=self.search_query
        )

    def _search_callback(self, text):
        if text is not None:
            self.search_query = text.strip().lower()
            self._apply_filter(reset_pos=True)

    def on_ok(self):
        if self.in_menu:
            if not (0 <= self.menu_pos < len(self.menu_items)):
                return
            entry = self.menu_items[self.menu_pos]
            kind = entry.get("kind")
            if kind == "quit":
                self.close()
            elif kind == "search":
                self.in_menu = False
                self._draw_sidebar()
                self.open_search()
            elif kind == "window":
                self.in_menu = False
                self.active_menu_entry = entry
                self.time_window = entry["window"]
                self.filter_idx = 0
                self._start_trending_fetch()
            elif kind == "filter":
                self.in_menu = False
                self.active_menu_entry = entry
                self.filter_idx = entry["filter_idx"]
                self._apply_filter(reset_pos=True)
            return
        self._activate_current(direct=False)

    def play_direct(self):
        if not self.in_menu:
            self._activate_current(direct=True)

    def _activate_current(self, direct=False):
        item = self._current()
        if not item:
            return
        matched = item.get("_matched")
        if matched:
            from .trending import _open_account_item
            if _open_account_item(
                self.session,
                self.api_client,
                matched,
                item.get("media_type") == "tv",
                t_item=item,
                direct=direct,
            ):
                return
        from Screens.MessageBox import MessageBox
        yr = f" ({item['year']})" if item.get("year") else ""
        rt = f" | ★ {item['rating']}" if item.get("rating") else ""
        overview = item.get("overview") or "No overview available."
        status = "[Not found in current account]" if self.match_index else "[Account check pending...]"
        self.session.open(
            MessageBox,
            f"{item.get('title', '')}{yr}{rt}\n{status}\n\n{overview}",
            MessageBox.TYPE_INFO,
        )
