from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from enigma import eListboxPythonMultiContent, gFont  # type: ignore
from Screens.Screen import Screen

from Plugins.Plugin import PluginDescriptor

from .accounts import (
    LukaTVAccountSelectScreen,
    evaluate_expiry_alert,
    format_remaining_badge,
)
from .image_cache import init_cache_directory
from .list_format import build_main_menu_entry
from .live import LukaLiveCategoriesScreen
from .movies import LukaMoviesCategoriesScreen
from .plugin_settings import LukaTVSettingsScreen
from .res_utils import scale_coord
from .series import LukaSeriesCategoriesScreen
from .updater import OnlineUpdateMixin
from .utils import PLUGIN_AUTHOR, PLUGIN_NAME, PLUGIN_VERSION, PLUGIN_YEAR
from .webui import start_webui


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_theme_hex_str():
    theme = get_theme()
    if theme == "orange":
        return "#FF5F1F"
    elif theme == "green":
        return "#39FF14"
    elif theme == "purple":
        return "#BC13FE"
    else:
        return "#138FA5"


class LukaTVPluginInfoScreen(Screen):
    skin_template = """
    <screen name="LukaTVPluginInfoScreen" position="center,center" size="1920,1080" title="About Luka TV" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,25" size="1770,85" font="Regular;56" halign="center" valign="center" transparent="1" />

        <!-- Info Card Container -->
        <eLabel position="160,130" size="1600,820" backgroundColor="#141822" cornerRadius="16" zPosition="1" />
        <eLabel position="160,130" size="1600,6" backgroundColor="{theme_hex}" zPosition="2" />

        <!-- Header inside Card -->
        <widget name="app_name" position="200,155" size="1520,50" font="Regular;42" foregroundColor="{theme_hex}" halign="center" valign="center" transparent="1" zPosition="3" />
        <widget name="meta_info" position="200,210" size="1520,38" font="Regular;28" foregroundColor="#FFD700" halign="center" valign="center" transparent="1" zPosition="3" />
        <widget name="author_info" position="200,250" size="1520,35" font="Regular;26" foregroundColor="#00E5FF" halign="center" valign="center" transparent="1" zPosition="3" />

        <eLabel position="200,295" size="1520,2" backgroundColor="#2C3545" zPosition="2" />

        <!-- Scrollable Features Content -->
        <widget name="features_label" position="200,315" size="1520,610" font="Regular;26" foregroundColor="#E0E6ED" transparent="1" zPosition="3" />

        <!-- Footer Buttons -->
        <eLabel position="160,980" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="160,1024" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="160,980" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session

        self["title_label"] = Label(f"{PLUGIN_NAME} - Plugin Information")
        self["app_name"] = Label(
            f"{PLUGIN_NAME}  |  Next-Generation IPTV & Multimedia Player")
        self["meta_info"] = Label(
            f"Version: {PLUGIN_VERSION}    •    Year: {PLUGIN_YEAR}")
        self["author_info"] = Label(f"Author / Developer: {PLUGIN_AUTHOR}")

        features_text = (
            "★ MAIN FEATURES & HIGHLIGHTS ★\n\n"
            "• Multi-Protocol IPTV Support:\n"
            "   - Xtream Codes API integration with live channel categorization, full VOD Movies, and multi-season Series.\n"
            "   - Stalker / Ministra portal support with handshake token auth (v2/v3/v4/v5) and MAC address emulation.\n"
            "   - Local and remote M3U / M3U8 playlist parsing with auto-detection of Live and VOD streams.\n\n"
            "• Resolution & UI Architecture:\n"
            "   - Native support for HD (1280x720), Full HD (1920x1080), and WQHD 2K (2560x1440) resolutions.\n"
            "   - Auto desktop detection or manual screen resolution selection with crisp scaled assets.\n"
            "   - Modern TV UI with rich themes (Cyan, Orange, Green, Purple) and high-contrast solid selection highlights.\n"
            "   - Lag-free hardware-friendly card animations, 3D buttons, and smooth responsive navigation.\n\n"
            "• High-Performance Player Engine:\n"
            "   - Hardware-accelerated GStreamer and ServiceApp / Exteplayer3 dual-engine architecture.\n"
            "   - Instant audio track switching, subtitle track selection, aspect ratio toggle, and fast timeline seek.\n"
            "   - Integrated Quick Seek dialog with numeric keypad jumps.\n\n"
            "• Background Download Manager:\n"
            "   - Concurrent background downloading for VOD Movies and Series episodes directly to local storage.\n"
            "   - Real-time download progress, instantaneous transfer speed, ETA, and auto-resume.\n\n"
            "• Free Accounts Integration:\n"
            "   - One-click Yellow button download of verified community accounts for Stalker and Xtream.\n"
            "   - Automatic deduplication preserving existing user credentials and avoiding duplicate entries.\n\n"
            "• Smart Caching, Search & Organization:\n"
            "   - Instant search across streams and categories with responsive multi-language virtual keyboard.\n"
            "   - Channel and movie favorites management, item hiding, and parental pin lock.\n"
            "   - TMDB rich metadata, posters, ratings, and genre tags integration."
        )

        self["features_label"] = ScrollLabel(features_text)
        self["key_red"] = Label("Back (EXIT)")

        self["actions"] = ActionMap(
            ["SetupActions", "ColorActions", "DirectionActions"],
            {
                "cancel": self.close,
                "red": self.close,
                "ok": self.close,
                "up": self.page_up,
                "down": self.page_down,
                "left": self.page_up,
                "right": self.page_down,
            },
            -1
        )

    def page_up(self):
        self["features_label"].pageUp()

    def page_down(self):
        self["features_label"].pageDown()


class LukaTVAccountTypeSelectionScreen(Screen, OnlineUpdateMixin):
    skin_template = """
    <screen name="LukaTVAccountTypeSelectionScreen" position="center,center" size="1920,1080" title="Luka TV" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="update_status" position="1400,75" size="450,30" font="Regular;20" foregroundColor="#00E5FF" halign="right" transparent="1" zPosition="5" />
        <widget name="title_label" position="75,30" size="1770,90" font="Regular;60" halign="center" valign="center" transparent="1" />

        <widget name="menu_list" position="400,160" size="1120,720" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel1120120.png" transparent="1" />
        <widget name="row_beacon" position="384,174" size="8,92" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <widget name="info" position="75,900" size="1770,45" font="Regular;34" halign="center" transparent="1" />

        <!-- Green key: QR Add Accounts -->
        <eLabel position="555,970" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="555,1014" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="555,970" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <!-- Blue key: About Plugin -->
        <eLabel position="835,970" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="835,1014" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="835,970" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        init_cache_directory()

        self["title_label"] = Label("Luka TV - Select Provider")
        self["info"] = Label(
            "OK: Select Provider  |  GREEN: QR Add  |  INFO / BLUE: About Plugin  |  EXIT: Quit")
        self["key_green"] = Label("QR Add")
        self["key_blue"] = Label("About (INFO)")
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self.list = []
        self["menu_list"] = MenuList(
            [], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["menu_list"].l.setFont(0, gFont("Regular", scale_coord(42)))
        self["menu_list"].l.setItemHeight(scale_coord(120))
        from .asset_generator import ListSelectionAnimator
        self.list_animator = ListSelectionAnimator(
            self["menu_list"], 1120, 120,
            beacon_widget=self["row_beacon"],
            list_x=400, list_y=160, visible_rows=6
        )
        self.list_animator.beacon_pad_y = scale_coord(14)
        self["menu_list"].onSelectionChanged.append(self._on_menu_changed)
        self.onClose.append(self.list_animator.stop)
        self.render_menu()

        self["actions"] = ActionMap(
            ["SetupActions", "ColorActions", "EPGSelectActions"],
            {
                "ok": self.open_section,
                "cancel": self.close,
                "green": self.open_qr_add,
                "blue": self.show_plugin_info,
                "info": self.show_plugin_info,
            },
            -1
        )
        self.init_update_widget()
        self.onLayoutFinish.append(self.start_online_update_check)
        self.onLayoutFinish.append(self.render_menu)

    def render_menu(self):
        from .accounts import get_accounts_counts
        counts = get_accounts_counts()
        self.list = []
        self.list.append(build_main_menu_entry(
            "Xtream Codes", "xtream", "xtream.png", count=counts.get("xtream", 0)))
        self.list.append(build_main_menu_entry(
            "Stalker / Ministra", "stalker", "stalker.png", count=counts.get("stalker", 0)))
        self.list.append(build_main_menu_entry(
            "Local M3U Playlists", "m3u", "m3u.png", count=counts.get("m3u", 0)))
        self.list.append(build_main_menu_entry(
            "QR Code Add (WebUI)", "qr_add", "qr.png"))
        self.list.append(build_main_menu_entry(
            "Settings", "settings", "settings.png"))
        self.list.append(build_main_menu_entry(
            "Download Manager", "downloads", "downloads.png"))
        self["menu_list"].setList(self.list)
        self._on_menu_changed()

    def _on_menu_changed(self):
        if hasattr(self, "list_animator") and self.get("menu_list"):
            self.list_animator.handle_selection(
                self["menu_list"].getSelectedIndex(), len(self.list))

    def show_plugin_info(self):
        self.session.open(LukaTVPluginInfoScreen)

    def open_qr_add(self):
        from .qr_portal import LukaQRAddAccountScreen
        self.session.open(LukaQRAddAccountScreen)

    def open_section(self):
        current = self["menu_list"].getCurrent()
        if not current:
            return
        action = current[0]

        if action == "qr_add":
            self.open_qr_add()
        elif action == "settings":
            self.session.open(LukaTVSettingsScreen)
        elif action == "downloads":
            try:
                from .download_manager import LukaDownloadManagerScreen
                self.session.open(LukaDownloadManagerScreen)
            except Exception as e:
                print("[LukaTV] Failed to open download manager:", e)
        else:
            self.session.openWithCallback(self.render_menu, LukaTVAccountSelectScreen, acc_type=action,
                                          on_login_success=self.open_main_screen)

    def open_main_screen(self, client, account_name, user_info):
        self.session.open(LukaTVMainScreen, client, account_name, user_info)


class LukaTVMainScreen:
    def __new__(cls, session, *args, **kwargs):
        try:
            view_style = config.plugins.LukaTV.main_menu_view.value
        except Exception:
            view_style = "cards"

        if view_style == "cards":
            return LukaTVMainCardsScreen(session, *args, **kwargs)
        else:
            return LukaTVMainSimpleScreen(session, *args, **kwargs)


def _format_div_desc(items_count, cats_count, noun):
    if cats_count and cats_count > 0:
        return f"{cats_count} Cats • {items_count:,} {noun}"
    return f"{items_count:,} {noun}"


def _show_expiry_alert(screen, api_client, account_name, user_info):
    try:
        acc_key = getattr(api_client, "account_key", None) or account_name
        msg, is_critical = evaluate_expiry_alert(acc_key, account_name, user_info)
        if not msg:
            return
        if "vpn_badge" in screen and screen["vpn_badge"]:
            screen["vpn_badge"].setText(msg)
            if screen["vpn_badge"].instance:
                from enigma import gRGB  # type: ignore
                screen["vpn_badge"].instance.setForegroundColor(
                    gRGB(0xFF4444 if is_critical else 0xFFB300))
        if is_critical:
            from Screens.MessageBox import MessageBox
            screen.session.open(MessageBox, msg, MessageBox.TYPE_WARNING, timeout=6)
    except Exception:
        pass


class LukaTVMainCardsScreen(Screen, OnlineUpdateMixin):
    skin_template = """
    <screen name="LukaTVMainCardsScreen" position="center,center" size="1920,1080" title="Luka TV Dashboard" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="update_status" position="1400,75" size="450,30" font="Regular;20" foregroundColor="#00E5FF" halign="right" transparent="1" zPosition="5" />
        <widget name="title_label" position="75,20" size="1770,80" font="Regular;56" halign="center" valign="center" transparent="1" />
        <widget name="active_account" position="75,105" size="1770,45" font="Regular;34" foregroundColor="#FFD700" halign="center" valign="center" transparent="1" />
        <widget name="active_connections" position="75,155" size="1770,40" font="Regular;28" foregroundColor="#39FF14" halign="center" valign="center" transparent="1" />
        <widget name="vpn_badge" position="75,200" size="1770,36" font="Regular;26" foregroundColor="#00E5FF" halign="center" valign="center" transparent="1" />

        <!-- Cards Highlight -->
        <widget name="card_highlight" position="0,0" size="286,396" backgroundColor="{theme_hex}" zPosition="1" cornerRadius="10" />

        <!-- 6 Dashboard Cards (X: 75, 375, 675, 975, 1275, 1575 | W: 270 | Y: 300) -->
        <!-- Card 0: Live TV -->
        <widget name="card_bg_0" position="75,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_0" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/live.png" position="110,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_0" position="75,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_0" position="75,525" size="270,75" font="Regular;24" foregroundColor="#00E5FF" halign="center" valign="center" zPosition="3" transparent="1" />

        <!-- Card 1: Movies -->
        <widget name="card_bg_1" position="375,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_1" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/movies.png" position="410,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_1" position="375,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_1" position="375,525" size="270,75" font="Regular;24" foregroundColor="#00E5FF" halign="center" valign="center" zPosition="3" transparent="1" />

        <!-- Card 2: Series -->
        <widget name="card_bg_2" position="675,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_2" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/series.png" position="710,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_2" position="675,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_2" position="675,525" size="270,75" font="Regular;24" foregroundColor="#00E5FF" halign="center" valign="center" zPosition="3" transparent="1" />

        <!-- Card 3: Trending -->
        <widget name="card_bg_3" position="975,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_3" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/movies.png" position="1010,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_3" position="975,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_3" position="975,525" size="270,75" font="Regular;24" foregroundColor="#FFD700" halign="center" valign="center" zPosition="3" transparent="1" />

        <!-- Card 4: Downloads -->
        <widget name="card_bg_4" position="1275,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_4" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/downloads.png" position="1310,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_4" position="1275,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_4" position="1275,525" size="270,75" font="Regular;24" foregroundColor="#AAAAAA" halign="center" valign="center" zPosition="3" transparent="1" />

        <!-- Card 5: Settings -->
        <widget name="card_bg_5" position="1575,300" size="270,380" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/card_bg.png" zPosition="2" alphatest="blend" />
        <widget name="card_icon_5" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/settings.png" position="1610,345" size="200,100" alphatest="blend" zPosition="3" transparent="1" />
        <widget name="card_title_5" position="1575,470" size="270,50" font="Regular;34" foregroundColor="#FFFFFF" halign="center" valign="center" zPosition="3" transparent="1" />
        <widget name="card_desc_5" position="1575,525" size="270,75" font="Regular;24" foregroundColor="#AAAAAA" halign="center" valign="center" zPosition="3" transparent="1" />

        <widget name="info" position="75,850" size="1770,45" font="Regular;32" foregroundColor="#AAAAAA" halign="center" transparent="1" />

        <!-- Footer Buttons -->
        <eLabel position="75,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1034" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="345,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="345,1034" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="345,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="615,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="615,1034" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="615,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="885,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="885,1034" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="885,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, api_client, account_name, user_info):
        from .asset_generator import apply_skin_background, CardHighlightAnimator
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", get_theme_hex_str())
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.account_name = account_name
        self.user_info = user_info

        from .userdata import set_current_account_key
        if hasattr(self.api_client, "account_key") and self.api_client.account_key:
            set_current_account_key(self.api_client.account_key)

        self["title_label"] = Label("Luka TV Dashboard")

        acc_text = f"Active: {account_name}"
        if user_info and "formatted_expiry" in user_info:
            acc_text += f" | {user_info['formatted_expiry']}"
        rem_badge = format_remaining_badge(user_info)
        if rem_badge and "day" not in acc_text.lower() and "unlimited" not in acc_text.lower() and "expired" not in acc_text.lower():
            acc_text += f"  •  {rem_badge}"
        self["active_account"] = Label(acc_text)

        conn_text = ""
        max_cons = None
        act_cons = None
        if user_info and isinstance(user_info, dict):
            max_cons = user_info.get("max_connections")
            act_cons = user_info.get("active_cons")
            if not max_cons and "full_profile" in user_info and isinstance(user_info["full_profile"], dict):
                fp = user_info["full_profile"]
                max_cons = fp.get("max_connections") or fp.get(
                    "allowed_stb_num")
                act_cons = fp.get("active_cons") or fp.get("online")

        if max_cons is not None and str(max_cons).strip() != "":
            if act_cons is not None and str(act_cons).strip() != "":
                conn_text = f"Max Connections: {max_cons} | Active: {act_cons}"
            else:
                conn_text = f"Max Connections: {max_cons}"
        self["active_connections"] = Label(conn_text)

        self["vpn_badge"] = Label("")
        self["info"] = Label(
            "Navigate with LEFT/RIGHT arrows. Press OK to enter section.")

        self["key_red"] = Label("Accounts")
        self["key_green"] = Label("Settings")
        self["key_yellow"] = Label("Account Info")
        self["key_blue"] = Label("Downloads")

        self.cards = [
            {"id": "live", "title": "Live TV", "desc": "Live Channels & Sports"},
            {"id": "movies", "title": "Movies",
                "desc": "Video On Demand (VOD)"},
            {"id": "series", "title": "Series", "desc": "TV Shows & Episodes"},
            {"id": "trending", "title": "Trending",
                "desc": "TMDB Popular & Match"},
            {"id": "downloads", "title": "Downloads",
                "desc": "Media Download Manager"},
            {"id": "settings", "title": "Settings",
                "desc": "Plugin Configuration"},
        ]

        # Instantly populate card counts if already cached (0ms delay)
        cached_counts = None
        if hasattr(self.api_client, "get_cached_counts"):
            try:
                cached_counts = self.api_client.get_cached_counts()
            except Exception:
                pass
        if cached_counts:
            self.cards[0]["desc"] = _format_div_desc(
                cached_counts.get("live", 0), cached_counts.get("live_cats", 0), "Channels")
            self.cards[1]["desc"] = _format_div_desc(
                cached_counts.get("movies", 0), cached_counts.get("movies_cats", 0), "Movies")
            self.cards[2]["desc"] = _format_div_desc(
                cached_counts.get("series", 0), cached_counts.get("series_cats", 0), "Series")

        self["card_highlight"] = Label()
        self["card_highlight"].hide()
        card_coords = [(75, 300), (375, 300), (675, 300), (975, 300), (1275, 300), (1575, 300)]
        card_groups = []
        for i, card in enumerate(self.cards):
            self[f"card_bg_{i}"] = Pixmap()
            self[f"card_icon_{i}"] = Pixmap()
            self[f"card_title_{i}"] = Label(card["title"])
            self[f"card_desc_{i}"] = Label(card["desc"])
            cx, cy = card_coords[i]
            card_groups.append([
                (self[f"card_bg_{i}"], cx, cy),
                (self[f"card_icon_{i}"], cx + 35, cy + 45),
                (self[f"card_title_{i}"], cx, cy + 170),
                (self[f"card_desc_{i}"], cx, cy + 225),
            ])

        self.selected_card = 0
        self.highlight_animator = CardHighlightAnimator(self["card_highlight"])
        self.highlight_animator.bind_cards(card_groups)

        self["actions"] = ActionMap(["SetupActions", "DirectionActions", "ColorActions", "NumberActions"], {
            "ok": self.ok_pressed,
            "cancel": self.exit_screen,
            "left": self.go_left,
            "right": self.go_right,
            "red": self.exit_screen,
            "green": self.open_settings,
            "yellow": self.open_account_info,
            "blue": self.open_downloads,
            "1": lambda: self.select_and_open(0),
            "2": lambda: self.select_and_open(1),
            "3": lambda: self.select_and_open(2),
            "4": lambda: self.select_and_open(3),
            "5": lambda: self.select_and_open(4),
            "6": lambda: self.select_and_open(5),
        }, -1)

        self.onLayoutFinish.append(self._on_dashboard_ready)
        self.init_update_widget()
        self.onLayoutFinish.append(self.start_online_update_check)
        self.onLayoutFinish.append(self.start_content_counts_check)

    def _on_dashboard_ready(self):
        if hasattr(self, "highlight_animator"):
            self.highlight_animator.trigger_cascade(len(self.cards))
        self.update_highlight()
        _show_expiry_alert(self, self.api_client, self.account_name, self.user_info)

    def exit_screen(self):
        if hasattr(self, "highlight_animator"):
            self.highlight_animator.stop()
        self.close()

    def update_highlight(self):
        coords = [(75, 300), (375, 300), (675, 300), (975, 300), (1275, 300), (1575, 300)]
        if 0 <= self.selected_card < len(coords) and self["card_highlight"].instance:
            x, y = coords[self.selected_card]
            if hasattr(self, "highlight_animator"):
                self.highlight_animator.update_selection(
                    x, y, 270, 380, slot_idx=self.selected_card)

        card = self.cards[self.selected_card]
        self["info"].setText(f"{card['title']}: {card['desc']}")

    def go_left(self):
        self.selected_card = (self.selected_card - 1) % len(self.cards)
        self.update_highlight()

    def go_right(self):
        self.selected_card = (self.selected_card + 1) % len(self.cards)
        self.update_highlight()

    def select_and_open(self, idx):
        if 0 <= idx < len(self.cards):
            self.selected_card = idx
            self.update_highlight()
            self.ok_pressed()

    def ok_pressed(self):
        action = self.cards[self.selected_card]["id"]
        if action == "live":
            self.session.open(LukaLiveCategoriesScreen, self.api_client)
        elif action == "movies":
            self.session.open(LukaMoviesCategoriesScreen, self.api_client)
        elif action == "series":
            self.session.open(LukaSeriesCategoriesScreen, self.api_client)
        elif action == "trending":
            from .trending import LukaTrendingScreen
            self.session.open(LukaTrendingScreen, self.api_client)
        elif action == "downloads":
            self.open_downloads()
        elif action == "settings":
            self.open_settings()

    def open_settings(self):
        self.session.open(LukaTVSettingsScreen)

    def open_downloads(self):
        try:
            from .download_manager import LukaDownloadManagerScreen
            self.session.open(LukaDownloadManagerScreen)
        except Exception as e:
            print("[LukaTV] Failed to open download manager:", e)

    def start_content_counts_check(self):
        import threading
        threading.Thread(target=self._fetch_counts_background,
                         daemon=True).start()

    def _fetch_counts_background(self):
        try:
            if hasattr(self.api_client, "get_content_counts"):
                counts = self.api_client.get_content_counts()
                if counts:
                    from .updater import safe_call_from_thread
                    safe_call_from_thread(self._apply_content_counts, counts)
        except Exception:
            pass

    def _apply_content_counts(self, counts):
        if not counts or not getattr(self, "cards", None) or len(self.cards) < 3:
            return
        live_c = counts.get("live", 0)
        mov_c = counts.get("movies", 0)
        ser_c = counts.get("series", 0)

        desc_0 = _format_div_desc(live_c, counts.get("live_cats", 0), "Channels")
        desc_1 = _format_div_desc(mov_c, counts.get("movies_cats", 0), "Movies")
        desc_2 = _format_div_desc(ser_c, counts.get("series_cats", 0), "Series")

        self.cards[0]["desc"] = desc_0
        self.cards[1]["desc"] = desc_1
        self.cards[2]["desc"] = desc_2

        if "card_desc_0" in self and self["card_desc_0"]:
            self["card_desc_0"].setText(desc_0)
        if "card_desc_1" in self and self["card_desc_1"]:
            self["card_desc_1"].setText(desc_1)
        if "card_desc_2" in self and self["card_desc_2"]:
            self["card_desc_2"].setText(desc_2)

        if 0 <= self.selected_card < len(self.cards):
            card = self.cards[self.selected_card]
            if "info" in self and self["info"]:
                self["info"].setText(f"{card['title']}: {card['desc']}")

    def open_account_info(self):
        if not self.user_info:
            return
        from datetime import datetime
        title = f"{self.account_name} Account Details"
        formatted_info = []
        data_to_parse = self.user_info.get("full_profile", self.user_info)
        if isinstance(data_to_parse, dict):
            for k, v in data_to_parse.items():
                if k in ["formatted_expiry", "full_profile"]:
                    continue
                display_val = v
                if k == "exp_date" and (v is None or str(v).strip().lower() in ("null", "none", "", "0", "unlimited")):
                    display_val = "Unlimited"
                elif k in ["exp_date", "created_at"] and str(v).isdigit() and int(v) > 0:
                    try:
                        display_val = datetime.fromtimestamp(
                            int(v)).strftime('%Y-%m-%d %H:%M:%S')
                    except Exception:
                        pass
                formatted_info.append(
                    f"{str(k).replace('_', ' ').title()}:\t{display_val}")
        from .accounts import LukaTVAccountInfoScreen
        self.session.open(LukaTVAccountInfoScreen, title,
                          "\n".join(formatted_info))


class LukaTVMainSimpleScreen(Screen, OnlineUpdateMixin):
    skin_template = """
    <screen name="LukaTVMainSimpleScreen" position="center,center" size="1920,1080" title="Luka TV Dashboard" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="update_status" position="1400,75" size="450,30" font="Regular;20" foregroundColor="#00E5FF" halign="right" transparent="1" zPosition="5" />
        <widget name="title_label" position="75,20" size="1770,80" font="Regular;56" halign="center" valign="center" transparent="1" />
        <widget name="active_account" position="75,105" size="1770,45" font="Regular;34" foregroundColor="#FFD700" halign="center" valign="center" transparent="1" />
        <widget name="active_connections" position="75,155" size="1770,40" font="Regular;28" foregroundColor="#39FF14" halign="center" valign="center" transparent="1" />
        <widget name="vpn_badge" position="75,200" size="1770,36" font="Regular;26" foregroundColor="#00E5FF" halign="center" valign="center" transparent="1" />

        <widget name="menu_list" position="400,230" size="1120,620" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel1120120.png" transparent="1" />
        <widget name="row_beacon" position="384,244" size="8,92" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" />
    </screen>
    """

    def __init__(self, session, api_client, account_name, user_info):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session
        self.api_client = api_client
        self.account_name = account_name
        self.user_info = user_info

        self["title_label"] = Label("Luka TV Dashboard")

        acc_text = f"Active: {account_name}"
        if user_info and "formatted_expiry" in user_info:
            acc_text += f" | {user_info['formatted_expiry']}"
        rem_badge = format_remaining_badge(user_info)
        if rem_badge and "day" not in acc_text.lower() and "unlimited" not in acc_text.lower() and "expired" not in acc_text.lower():
            acc_text += f"  •  {rem_badge}"
        self["active_account"] = Label(acc_text)

        conn_text = ""
        max_cons = None
        act_cons = None
        if user_info and isinstance(user_info, dict):
            max_cons = user_info.get("max_connections")
            act_cons = user_info.get("active_cons")
            if not max_cons and "full_profile" in user_info and isinstance(user_info["full_profile"], dict):
                fp = user_info["full_profile"]
                max_cons = fp.get("max_connections") or fp.get(
                    "allowed_stb_num")
                act_cons = fp.get("active_cons") or fp.get("online")

        if max_cons is not None and str(max_cons).strip() != "":
            if act_cons is not None and str(act_cons).strip() != "":
                conn_text = f"Max Connections: {max_cons} | Active: {act_cons}"
            else:
                conn_text = f"Max Connections: {max_cons}"
        self["active_connections"] = Label(conn_text)

        self["vpn_badge"] = Label("")
        self["info"] = Label(
            "Use UP/DOWN to navigate, OK to select, EXIT to return to Accounts.")

        cached_counts = None
        if hasattr(self.api_client, "get_cached_counts"):
            try:
                cached_counts = self.api_client.get_cached_counts()
            except Exception:
                pass

        live_label = f"Live TV ({_format_div_desc(cached_counts.get('live', 0), cached_counts.get('live_cats', 0), 'Ch')})" if cached_counts else "Live TV"
        mov_label = f"Movies ({_format_div_desc(cached_counts.get('movies', 0), cached_counts.get('movies_cats', 0), 'VOD')})" if cached_counts else "Movies"
        ser_label = f"Series ({_format_div_desc(cached_counts.get('series', 0), cached_counts.get('series_cats', 0), 'Show')})" if cached_counts else "Series"

        self.list = []
        self.list.append(build_main_menu_entry(live_label, "live", "live.png"))
        self.list.append(build_main_menu_entry(
            mov_label, "movies", "movies.png"))
        self.list.append(build_main_menu_entry(
            ser_label, "series", "series.png"))
        self.list.append(build_main_menu_entry(
            "Trending (TMDB)", "trending", "movies.png"))
        self.list.append(build_main_menu_entry(
            "Download Manager", "downloads", "downloads.png"))
        self.list.append(build_main_menu_entry(
            "QR Code Add", "qr_add", "qr.png"))
        self.list.append(build_main_menu_entry(
            "Settings", "settings", "settings.png"))

        self["menu_list"] = MenuList(
            self.list, enableWrapAround=True, content=eListboxPythonMultiContent)
        self["menu_list"].l.setFont(0, gFont("Regular", scale_coord(42)))
        self["menu_list"].l.setItemHeight(scale_coord(120))
        self["row_beacon"] = Label()
        self["row_beacon"].hide()
        from .asset_generator import ListSelectionAnimator
        self.list_animator = ListSelectionAnimator(
            self["menu_list"], 1120, 120,
            beacon_widget=self["row_beacon"],
            list_x=400, list_y=230, visible_rows=5
        )
        self.list_animator.beacon_pad_y = scale_coord(14)
        self["menu_list"].onSelectionChanged.append(self._on_menu_changed)
        self.onLayoutFinish.append(self._on_menu_changed)
        self.onLayoutFinish.append(lambda: _show_expiry_alert(self, self.api_client, self.account_name, self.user_info))
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(
            ["SetupActions"], {"ok": self.open_section, "cancel": self.close}, -1)
        self.init_update_widget()
        self.onLayoutFinish.append(self.start_online_update_check)
        self.onLayoutFinish.append(self.start_content_counts_check)

    def start_content_counts_check(self):
        import threading
        threading.Thread(target=self._fetch_counts_background,
                         daemon=True).start()

    def _fetch_counts_background(self):
        try:
            if hasattr(self.api_client, "get_content_counts"):
                counts = self.api_client.get_content_counts()
                if counts:
                    from .updater import safe_call_from_thread
                    safe_call_from_thread(self._apply_content_counts, counts)
        except Exception:
            pass

    def _apply_content_counts(self, counts):
        if not counts or not hasattr(self, "list") or not self.get("menu_list"):
            return
        live_c = counts.get("live", 0)
        mov_c = counts.get("movies", 0)
        ser_c = counts.get("series", 0)

        self.list = []
        self.list.append(build_main_menu_entry(
            f"Live TV ({_format_div_desc(live_c, counts.get('live_cats', 0), 'Ch')})", "live", "live.png"))
        self.list.append(build_main_menu_entry(
            f"Movies ({_format_div_desc(mov_c, counts.get('movies_cats', 0), 'VOD')})", "movies", "movies.png"))
        self.list.append(build_main_menu_entry(
            f"Series ({_format_div_desc(ser_c, counts.get('series_cats', 0), 'Show')})", "series", "series.png"))
        self.list.append(build_main_menu_entry(
            "Trending (TMDB)", "trending", "movies.png"))
        self.list.append(build_main_menu_entry(
            "Download Manager", "downloads", "downloads.png"))
        self.list.append(build_main_menu_entry(
            "QR Code Add", "qr_add", "qr.png"))
        self.list.append(build_main_menu_entry(
            "Settings", "settings", "settings.png"))
        self["menu_list"].setList(self.list)
        self._on_menu_changed()

    def _on_menu_changed(self):
        if hasattr(self, "list_animator") and self.get("menu_list"):
            self.list_animator.handle_selection(
                self["menu_list"].getSelectedIndex(), len(self.list))

    def open_section(self):
        current = self["menu_list"].getCurrent()
        if not current:
            return
        action = current[0]

        if action == "live":
            self.session.open(LukaLiveCategoriesScreen, self.api_client)
        elif action == "movies":
            self.session.open(LukaMoviesCategoriesScreen, self.api_client)
        elif action == "series":
            self.session.open(LukaSeriesCategoriesScreen, self.api_client)
        elif action == "trending":
            from .trending import LukaTrendingScreen
            self.session.open(LukaTrendingScreen, self.api_client)
        elif action == "qr_add":
            from .qr_portal import LukaQRAddAccountScreen
            self.session.open(LukaQRAddAccountScreen)
        elif action == "downloads":
            try:
                from .download_manager import LukaDownloadManagerScreen
                self.session.open(LukaDownloadManagerScreen)
            except Exception as e:
                print("[LukaTV] Failed to open download manager:", e)
        elif action == "settings":
            self.session.open(LukaTVSettingsScreen)


def autostart(reason, **kwargs):
    if reason == 0:
        start_webui()


def main(session, **kwargs):
    try:
        from .asset_generator import ensure_all_theme_assets
        import threading
        threading.Thread(target=ensure_all_theme_assets, daemon=True).start()
    except Exception as e:
        print("[LukaTV] ensure_all_theme_assets warning:", e)
    session.open(LukaTVAccountTypeSelectionScreen)


def menu(menuid, **kwargs):
    if menuid == "mainmenu":
        try:
            if hasattr(config.plugins, "LukaTV") and hasattr(config.plugins.LukaTV, "show_in_mainmenu"):
                if config.plugins.LukaTV.show_in_mainmenu.value:
                    return [("Luka TV", main, "lukatv_mainmenu", 45)]
        except Exception:
            pass
    return []


def Plugins(**kwargs):
    descriptors = [
        PluginDescriptor(name="Luka TV WebUI", where=[
                         PluginDescriptor.WHERE_SESSIONSTART, PluginDescriptor.WHERE_AUTOSTART], fnc=autostart),
        PluginDescriptor(name="Luka TV", description="Advanced IPTV Player",
                         where=PluginDescriptor.WHERE_PLUGINMENU, icon="icon.png", fnc=main),
        PluginDescriptor(name="Luka TV", description="Advanced IPTV Player",
                         where=PluginDescriptor.WHERE_MENU, needsRestart=False, fnc=menu)
    ]
    return descriptors
