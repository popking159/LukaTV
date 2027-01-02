import glob
import os

from Components.ActionMap import ActionMap
from Components.config import (
    ConfigDirectory,
    ConfigSelection,
    ConfigSubsection,
    ConfigYesNo,
    ConfigText,
    config,
    configfile,
    getConfigListEntry,
)

from Components.ConfigList import ConfigListScreen
from Components.Label import Label
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from enigma import ePoint, eSize  # type: ignore
from .updater import OnlineUpdateMixin
from .utils import (
    PLUGIN_VERSION,
    read_subdl_api_key,
    read_tmdb_api_key,
    save_subdl_api_key,
    save_tmdb_api_key
)

if not hasattr(config.plugins, "LukaTV"):
    config.plugins.LukaTV = ConfigSubsection()

config.plugins.LukaTV.show_in_mainmenu = ConfigYesNo(default=False)
config.plugins.LukaTV.resolution_mode = ConfigSelection(default="auto", choices=[
    ("auto", "Auto Detect (Desktop Resolution)"),
    ("hd", "HD (1280x720)"),
    ("fhd", "Full HD (1920x1080)"),
    ("wqhd", "WQHD (2560x1440)")
])

# --- NEW: EPG and Split Players ---
config.plugins.LukaTV.epg_enabled = ConfigYesNo(default=True)
config.plugins.LukaTV.tmdb_enabled = ConfigYesNo(default=True)

# --- TMDB Custom API Key Loading ---
default_tmdb_key = read_tmdb_api_key()
config.plugins.LukaTV.tmdb_api_key = ConfigText(
    default=default_tmdb_key, visible_width=50, fixed_size=False)
# FIX: Add TMDB Directory Configuration
config.plugins.LukaTV.tmdb_location = ConfigDirectory(default="/tmp/")

# FIX: Add TMDB Language Selection
config.plugins.LukaTV.tmdb_language = ConfigSelection(default="en-US", choices=[
    ("en-US", "English"),
    ("ar-SA", "Arabic"),
    ("de-DE", "German"),
    ("es-ES", "Spanish"),
    ("fr-FR", "French"),
    ("pt-PT", "Portuguese"),
    ("tr-TR", "Turkish")
])

player_choices = [("4097", "4097 (Default Enigma2)"),
                  ("5001", "5001 (GStreamer)"), ("5002", "5002 (Exteplayer3)")]
config.plugins.LukaTV.player_live = ConfigSelection(
    default="5002", choices=player_choices)
config.plugins.LukaTV.player_vod = ConfigSelection(
    default="4097", choices=player_choices)
config.plugins.LukaTV.player_series = ConfigSelection(
    default="4097", choices=player_choices)

# --- NEW: Added LG and Samsung Smart TV User Agents ---
config.plugins.LukaTV.user_agent = ConfigSelection(
    default="Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 (KHTML, like Gecko) MAG200 stbapp ver: 2 rev: 250 Safari/533.3",
    choices=[
        ("VLC/3.0.9 LibVLC/3.0.9", "VLC Player"),
        ("Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 (KHTML, like Gecko) MAG200 stbapp ver: 2 rev: 250 Safari/533.3",
         "MAG Box 250/254 (Default)"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36", "Chrome / Windows"),
        ("Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/79.0.3945.79 Safari/537.36 WebAppManager", "LG Smart TV (WebOS)"),
        ("Mozilla/5.0 (SMART-TV; Linux; Tizen 5.0) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/2.2 Chrome/63.0.3239.84 TV Safari/537.36", "Samsung Smart TV (Tizen)")
    ]
)

config.plugins.LukaTV.enable_cache = ConfigYesNo(default=True)
config.plugins.LukaTV.cache_location = ConfigDirectory(
    default="/etc/enigma2/lukatv")
config.plugins.LukaTV.theme_color = ConfigSelection(default="cyan", choices=[
    ("cyan", "Cyan Theme"), ("orange", "Orange Theme"), ("green",
                                                         "Green Theme"), ("purple", "Purple Theme")
])


# Add these two lines to your existing config setup
config.plugins.LukaTV.subdl_enabled = ConfigYesNo(default=True)
config.plugins.LukaTV.subdl_language = ConfigSelection(default="ar", choices=[
    ("ar", "Arabic"),
    ("en", "English"),
    ("fr", "French"),
    ("es", "Spanish"),
    ("tr", "Turkish"),
    ("pt", "Portuguese")
])

default_subdl_key = read_subdl_api_key()
config.plugins.LukaTV.subdl_api_key = ConfigText(
    default=default_subdl_key, visible_width=50, fixed_size=False)
config.plugins.LukaTV.seek_step = ConfigSelection(default="60", choices=[
    ("10", "10 Seconds"),
    ("30", "30 Seconds"),
    ("60", "1 Minute"),
    ("300", "5 Minutes"),
    ("600", "10 Minutes"),
    ("900", "15 Minutes"),
    ("1800", "30 Minutes")
])

config.plugins.LukaTV.player_style = ConfigSelection(default="mystreamer", choices=[
    ("mystreamer", "MyStreamer Style (Bottom Card)"),
    ("modern", "LukaTV Modern (Floating Bar)")
])

config.plugins.LukaTV.selection_animation = ConfigSelection(default="kinetic", choices=[
    ("kinetic", "Kinetic Glide & Cascade (Animation)"),
    ("glow_expand", "Outer Glow Expand (Animation)"),
    ("glow_pulse", "Outer Glow Pulse (Breathing)"),
    ("glow", "Outer Glow (Static Halo)"),
    ("border", "Subtle Thin Border"),
    ("zoom", "Zoom Card (Scale)"),
    ("none", "None (Off)")
])
config.plugins.LukaTV.card_style = ConfigSelection(default="generated", choices=[
    ("generated", "Framed Card (Auto-Generated)"),
    ("original", "Classic Theme Card")
])
config.plugins.LukaTV.grid_style = ConfigSelection(default="original", choices=[
    ("original", "Original Grid (Paged & Animated)"),
    ("simple", "Simple Grid (Fast Sliding)")
])
config.plugins.LukaTV.category_item_load = ConfigSelection(default="auto", choices=[
    ("auto", "Auto (On Category Highlight)"),
    ("manual", "On Category Select (Press OK / Right)")
])
config.plugins.LukaTV.grid_poster_load = config.plugins.LukaTV.category_item_load
config.plugins.LukaTV.player_logo = ConfigSelection(default="top_right", choices=[
    ("disable", "Disabled"),
    ("top_right", "Top Right"),
    ("top_left", "Top Left")
])
config.plugins.LukaTV.player_logo_mode = ConfigSelection(default="permanent", choices=[
    ("permanent", "Always Visible (Permanent)"),
    ("with_infobar", "With Infobar Only"),
    ("without_infobar", "When Infobar is Hidden")
])
config.plugins.LukaTV.media_info_style = ConfigSelection(default="netflix", choices=[
    ("netflix", "Netflix Style (Clean Line with Dots)"),
    ("badges", "3D Modern Badges"),
    ("hide", "Hidden")
])

config.plugins.LukaTV.category_view = ConfigSelection(default="netflix", choices=[
    ("netflix", "Netflix Single Row + Sidebar"),
    ("cards", "Cards Grid View"),
    ("simple", "Simple List View")
])
config.plugins.LukaTV.main_menu_view = ConfigSelection(default="cards", choices=[
    ("cards", "Cards Grid View"),
    ("simple", "Simple List View")
])

config.plugins.LukaTV.sub_size = ConfigSelection(default="42", choices=[("32", "Small (32)"), (
    "38", "Normal (38)"), ("42", "Large (42)"), ("48", "Very Large (48)"), ("54", "Huge (54)")])
config.plugins.LukaTV.sub_color = ConfigSelection(default="#FFFF00", choices=[(
    "#FFFF00", "Yellow"), ("#FFFFFF", "White"), ("#00FFFF", "Cyan"), ("#00FF00", "Green")])
config.plugins.LukaTV.sub_bg = ConfigSelection(
    default="1", choices=[("1", "Transparent"), ("0", "Solid Black Box")])
config.plugins.LukaTV.sub_pos = ConfigSelection(default="50", choices=[(
    "20", "Lowest"), ("50", "Low"), ("100", "Middle"), ("150", "High")])


config.plugins.LukaTV.download_enabled = ConfigYesNo(default=False)
# Default to standard Enigma2 HDD mount
config.plugins.LukaTV.download_location = ConfigDirectory(
    default="/media/hdd/movie/")


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


class LukaTVSettingsScreen(Screen, ConfigListScreen, OnlineUpdateMixin):
    skin_template = """
    <screen name="LukaTVSettingsScreen" position="center,center" size="1920,1080" title="Luka TV Settings" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="update_status" position="1400,75" size="450,30" font="Regular;20" foregroundColor="#00E5FF" halign="right" transparent="1" zPosition="5" />
        <widget name="title_label" position="75,30" size="1770,90" font="Regular;60" halign="center" valign="center" transparent="1" />

        <widget name="config" position="75,150" size="1770,780" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel177060.png" transparent="1" font="Regular;36" itemHeight="60" />
        <eLabel position="1855,150" size="6,780" backgroundColor="#222222" zPosition="2" />
        <widget name="scrollbar_thumb" position="1855,150" size="6,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
        <widget name="row_beacon" position="61,156" size="8,48" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />
        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" />

        <eLabel position="75,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1034" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="335,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="335,1034" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="335,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="595,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="595,1034" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="595,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="855,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="855,1034" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="855,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        from .asset_generator import apply_skin_background, ensure_all_theme_assets, get_theme_hex
        ensure_all_theme_assets(get_theme())
        th_hex = get_theme_hex(get_theme())
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", th_hex)
        Screen.__init__(self, session)
        self.session = session
        self["title_label"] = Label("Luka TV Settings")
        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()
        self["info"] = Label(
            "GREEN: Save | RED: Cancel | YELLOW: Clear Cache | BLUE: Regen Graphics | OK: Select Folder")
        self["key_red"] = Label("Cancel")
        self["key_green"] = Label("Save")
        self["key_yellow"] = Label("Clear Cache")
        self["key_blue"] = Label("Regen Graphics")

        self.list = []
        ConfigListScreen.__init__(self, self.list, session=self.session)

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.cancel,
            "red": self.cancel,
            "green": self.save,
            "yellow": self.clear_cache,
            "blue": self.regenerate_graphics,
            "ok": self.keyOK
        }, -2)

        from .asset_generator import ListSelectionAnimator
        self.list_animator = ListSelectionAnimator(
            self["config"], 1770, 60,
            beacon_widget=self["row_beacon"],
            list_x=75, list_y=150, visible_rows=13,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=1855, sb_y=150, sb_w=6, sb_h=780
        )

        self["config"].onSelectionChanged.append(self.update_scrollbar)
        self.onLayoutFinish.append(self.apply_config_fonts)
        self.onLayoutFinish.append(self.update_scrollbar)
        self.onClose.append(self._stop_animators)
        self.init_update_widget()
        self.onLayoutFinish.append(self.start_online_update_check)
        self.createSetup()

    def _stop_animators(self):
        if hasattr(self, "list_animator"):
            self.list_animator.stop()

    def apply_config_fonts(self):
        try:
            from enigma import gFont  # type: ignore
            from .res_utils import scale_coord
            inst = self["config"].instance
            if inst:
                font_sz = scale_coord(36)
                g_font = gFont("Regular", font_sz)
                if hasattr(inst, "setEntryFont"):
                    inst.setEntryFont(g_font)
                if hasattr(inst, "setValueFont"):
                    inst.setValueFont(g_font)
                if hasattr(inst, "setFont"):
                    try:
                        inst.setFont(g_font)
                    except TypeError:
                        try:
                            inst.setFont(0, g_font)
                            inst.setFont(1, g_font)
                        except Exception:
                            pass
            if hasattr(self["config"], "l"):
                if hasattr(self["config"].l, "setFont"):
                    font_sz = scale_coord(36)
                    self["config"].l.setFont(0, gFont("Regular", font_sz))
                    self["config"].l.setFont(1, gFont("Regular", font_sz))
                if hasattr(self["config"].l, "setSeperation"):
                    self["config"].l.setSeperation(scale_coord(750))
        except Exception as e:
            print("[LukaTV] apply_config_fonts error:", e)

    def createSetup(self):
        file_key = read_subdl_api_key()
        if file_key and config.plugins.LukaTV.subdl_api_key.value != file_key:
            config.plugins.LukaTV.subdl_api_key.value = file_key

        file_tmdb = read_tmdb_api_key()
        if file_tmdb and config.plugins.LukaTV.tmdb_api_key.value != file_tmdb:
            config.plugins.LukaTV.tmdb_api_key.value = file_tmdb

        self.list = []
        self.list.append(getConfigListEntry(
            "Show in Main Menu", config.plugins.LukaTV.show_in_mainmenu))
        self.list.append(getConfigListEntry(
            "Skin Theme Color", config.plugins.LukaTV.theme_color))
        self.list.append(getConfigListEntry(
            "Highlight Animation Effect", config.plugins.LukaTV.selection_animation))
        self.list.append(getConfigListEntry(
            "Screen Resolution", config.plugins.LukaTV.resolution_mode))
        self.list.append(getConfigListEntry(
            "Card Background Style", config.plugins.LukaTV.card_style))
        self.list.append(getConfigListEntry(
            "Grid Navigation Style", config.plugins.LukaTV.grid_style))
        self.list.append(getConfigListEntry(
            "Main Dashboard Style", config.plugins.LukaTV.main_menu_view))
        self.list.append(getConfigListEntry(
            "Category Layout Style", config.plugins.LukaTV.category_view))
        self.list.append(getConfigListEntry(
            "Show Category Items (Grid)", config.plugins.LukaTV.category_item_load))
        self.list.append(getConfigListEntry(
            "Enable Live EPG", config.plugins.LukaTV.epg_enabled))
        self.list.append(getConfigListEntry(
            "Enable TMDB Metadata", config.plugins.LukaTV.tmdb_enabled))

        if config.plugins.LukaTV.tmdb_enabled.value:
            self.list.append(getConfigListEntry(
                "TMDB Language", config.plugins.LukaTV.tmdb_language))
            self.list.append(getConfigListEntry(
                "TMDB Custom API Key", config.plugins.LukaTV.tmdb_api_key))
            self.list.append(getConfigListEntry(
                "TMDB Saved Location", config.plugins.LukaTV.tmdb_location))
        self.list.append(getConfigListEntry(
            "Player Infobar Style", config.plugins.LukaTV.player_style))
        self.list.append(getConfigListEntry(
            "Player for Live TV", config.plugins.LukaTV.player_live))
        self.list.append(getConfigListEntry(
            "Player for VOD", config.plugins.LukaTV.player_vod))
        self.list.append(getConfigListEntry(
            "Player for Series", config.plugins.LukaTV.player_series))
        self.list.append(getConfigListEntry(
            "User Agent", config.plugins.LukaTV.user_agent))
        self.list.append(getConfigListEntry(
            "Enable 6-Hour API Cache", config.plugins.LukaTV.enable_cache))
        if config.plugins.LukaTV.enable_cache.value:
            self.list.append(getConfigListEntry(
                "Cache Folder Location", config.plugins.LukaTV.cache_location))
        self.list.append(getConfigListEntry(
            "FastForward/Rewind Step", config.plugins.LukaTV.seek_step))
        self.list.append(getConfigListEntry(
            "Stream Info Style", config.plugins.LukaTV.media_info_style))
        self.list.append(getConfigListEntry(
            "Player Logo Position", config.plugins.LukaTV.player_logo))
        if config.plugins.LukaTV.player_logo.value != "disable":
            self.list.append(getConfigListEntry(
                "Player Logo Display Mode", config.plugins.LukaTV.player_logo_mode))

        self.list.append(getConfigListEntry("SubDL Provider",
                         config.plugins.LukaTV.subdl_enabled))
        if config.plugins.LukaTV.subdl_enabled.value:
            self.list.append(getConfigListEntry(
                "SubDL Language", config.plugins.LukaTV.subdl_language))
            self.list.append(getConfigListEntry(
                "SubDL API Key", config.plugins.LukaTV.subdl_api_key))

        # Subtitle styling attributes are ALWAYS present (used for local subtitles as well)
        self.list.append(getConfigListEntry(
            "Subtitle Size", config.plugins.LukaTV.sub_size))
        self.list.append(getConfigListEntry(
            "Subtitle Color", config.plugins.LukaTV.sub_color))
        self.list.append(getConfigListEntry(
            "Subtitle Background", config.plugins.LukaTV.sub_bg))
        self.list.append(getConfigListEntry(
            "Subtitle Position (Offset)", config.plugins.LukaTV.sub_pos))

        self.list.append(getConfigListEntry(
            "Enable Media Downloader", config.plugins.LukaTV.download_enabled))
        if config.plugins.LukaTV.download_enabled.value:
            self.list.append(getConfigListEntry(
                "Download Location", config.plugins.LukaTV.download_location))

        self["config"].list = self.list
        self["config"].setList(self.list)
        self.update_scrollbar()

    def update_scrollbar(self):
        total = len(self.list)
        try:
            idx = self["config"].getCurrentIndex()
        except Exception:
            idx = 0
        if idx < 0:
            idx = 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 13
        from .res_utils import scale_coord
        bar_h = scale_coord(780)
        bar_y = scale_coord(150)
        bar_x = scale_coord(1855)
        bar_w = scale_coord(6)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
            self["scrollbar_thumb"].show()
        else:
            thumb_height = max(scale_coord(40), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            percent = min(1.0, max(0.0, percent))
            thumb_y = bar_y + int(percent * scroll_range)
            if getattr(self, "_last_thumb_y", -1) != thumb_y or getattr(self, "_last_thumb_h", -1) != thumb_height:
                self._last_thumb_y = thumb_y
                self._last_thumb_h = thumb_height
                self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
                self["scrollbar_thumb"].instance.resize(
                    eSize(bar_w, thumb_height))
                self["scrollbar_thumb"].show()

    def keyLeft(self):
        ConfigListScreen.keyLeft(self)
        self.createSetup()

    def keyRight(self):
        ConfigListScreen.keyRight(self)
        self.createSetup()

    def location_chosen(self, res):
        if res is not None:
            current = self["config"].getCurrent()
            if current and len(current) > 1:
                current[1].value = res
                self["config"].invalidateCurrent()

    def keyOK(self):
        current = self["config"].getCurrent()
        if current and len(current) > 1:
            if isinstance(current[1], ConfigDirectory):
                from Screens.LocationBox import LocationBox
                box_title = "Select Folder Location"
                if current[1] == config.plugins.LukaTV.cache_location:
                    box_title = "Select Cache Location"
                elif current[1] == config.plugins.LukaTV.download_location:
                    box_title = "Select Download Location"
                elif current[1] == config.plugins.LukaTV.tmdb_location:
                    box_title = "Select TMDB Location"
                self.session.openWithCallback(
                    self.location_chosen,
                    LocationBox,
                    text=box_title,
                    currDir=current[1].value,
                    windowTitle="Directory Browser"
                )
                return
            # --- NEW: Open LukaTVKeyboard when OK is pressed on API Key ---
            elif current[1] == config.plugins.LukaTV.tmdb_api_key:
                from .LukaTVKeyboard import LukaTVKeyboard
                self.session.openWithCallback(
                    self.tmdb_key_chosen,
                    LukaTVKeyboard,
                    title="Enter Custom TMDB API Key:",
                    text=current[1].value
                )
                return
            elif current[1] == config.plugins.LukaTV.subdl_api_key:
                from .LukaTVKeyboard import LukaTVKeyboard
                self.session.openWithCallback(
                    self.subdl_key_chosen,
                    LukaTVKeyboard,
                    title="Enter SubDL API Key:",
                    text=current[1].value
                )
                return

        ConfigListScreen.keyOK(self)

    # --- Save the entered API key back to the txt files (key alone) ---
    def tmdb_key_chosen(self, res):
        if res is not None:
            new_key = res.strip()
            config.plugins.LukaTV.tmdb_api_key.value = new_key
            save_tmdb_api_key(new_key)
            self.createSetup()

    def subdl_key_chosen(self, res):
        if res is not None:
            new_key = res.strip()
            config.plugins.LukaTV.subdl_api_key.value = new_key
            save_subdl_api_key(new_key)
            self.createSetup()

    def clear_cache(self):
        from .utils import get_cache_dir
        cache_dirs = {get_cache_dir(), "/etc/enigma2/lukatv"}
        cache_files = []
        for d in cache_dirs:
            cache_files.extend(glob.glob(os.path.join(d, "luka_cache_*.json")))
            cache_files.extend(glob.glob(os.path.join(d, "cache_*.json")))
        cache_files.extend(glob.glob("/tmp/lukatv_*cache*.json"))

        deleted_count = 0
        for f in cache_files:
            try:
                os.remove(f)
                deleted_count += 1
            except Exception:
                pass

        if deleted_count > 0:
            self.session.open(
                MessageBox, f"API Cache cleared successfully! ({deleted_count} files removed)", MessageBox.TYPE_INFO)
        else:
            self.session.open(
                MessageBox, "Cache is already empty.", MessageBox.TYPE_INFO)

    def regenerate_graphics(self):
        try:
            from .asset_generator import ensure_all_theme_assets
            ensure_all_theme_assets(
                config.plugins.LukaTV.theme_color.value, force=True)
            self.session.open(
                MessageBox, "Theme graphics and cards regenerated successfully!", MessageBox.TYPE_INFO)
        except Exception as e:
            self.session.open(
                MessageBox, f"Failed generating graphics: {e}", MessageBox.TYPE_ERROR)

    def save(self):
        for x in self["config"].list:
            x[1].save()
        configfile.save()
        try:
            val_sub = config.plugins.LukaTV.subdl_api_key.value.strip()
            save_subdl_api_key(val_sub)
            val_tmdb = config.plugins.LukaTV.tmdb_api_key.value.strip()
            save_tmdb_api_key(val_tmdb)
        except Exception:
            pass
        try:
            from .asset_generator import ensure_all_theme_assets
            ensure_all_theme_assets(
                config.plugins.LukaTV.theme_color.value, force=False)
        except Exception as e:
            print("[LukaTV] Error generating theme assets:", e)
        self.close()

    def cancel(self):
        for x in self["config"].list:
            x[1].cancel()
        self.close()
