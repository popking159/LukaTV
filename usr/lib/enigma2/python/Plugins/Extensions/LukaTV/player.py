import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ProgressBar import ProgressBar
from enigma import (  # type: ignore
    eListboxPythonMultiContent,
    ePicLoad,
    ePoint,
    eServiceReference,
    eSize,
    eTimer,
    getDesktop,
    gFont,
    iServiceInformation,
    loadPNG,
    RT_HALIGN_CENTER,
    RT_HALIGN_LEFT,
    RT_HALIGN_RIGHT,
    RT_VALIGN_CENTER,
)
from Screens.InfoBarGenerics import InfoBarAudioSelection, InfoBarSubtitleSupport
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.SubtitleDisplay import SubtitleDisplay
from skin import parseColor
from twisted.internet import reactor  # type: ignore

from .image_cache import download_image, get_image_path
from .res_utils import get_adapted_skin, is_hd, is_wqhd, scale_coord
from .resumepoints import getResumePoint, setResumePoint
from .storage import (
    clean_series_title_and_info,
    get_clean_name,
    get_clean_title_and_year,
    set_plot_text,
    storage,
)
from .LukaTVServiceInfo import codec_data

try:
    from enigma import eDVBVolumecontrol  # type: ignore
except ImportError:
    eDVBVolumecontrol = None

# --- SubsSupportPro Integration ---
try:
    from Plugins.Extensions.SubsSupportPro.e2_utils import getFps
    from Plugins.Extensions.SubsSupportPro.subtitles import (
        ALL_LANGUAGES_ENCODINGS,
        ENCODINGS,
        PARSERS,
        E2SubsSeeker,
        SubsLoader,
        SubsProSearch,
        SubsScreen,
        initSubsProSettings,
    )
    from Plugins.Extensions.SubsSupportPro.subtitlesdvb import (
        SubsEngineDVB,
        SubsProControllerDVB,
    )
    SubsSupportPro_Installed = True
except ImportError:
    SubsSupportPro_Installed = False
# ----------------------------------
from Components.FileList import FileList


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_theme_hex():
    t = get_theme()
    if t == "orange":
        return "#FF5F1F"
    elif t == "green":
        return "#39FF14"
    elif t == "purple":
        return "#BC13FE"
    return "#138FA5"


def build_channel_list_entry(idx, item, is_playing=False):
    name = item.get("name", f"Channel {idx + 1}") if isinstance(item, dict) else str(item)
    res = [idx]
    # Channel number: "1.", "12.", etc.
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(10), 0, scale_coord(60), scale_coord(50),
                0, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, f"{idx + 1}.", 0x888888, 0x888888))
    # Channel name:
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(80), 0, scale_coord(370), scale_coord(50),
                0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, name, 0xFFFFFF, 0xFFFFFF))
    # Playing indicator:
    if is_playing:
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(455), scale_coord(8), scale_coord(85), scale_coord(34),
                    0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, "▶ PLAY", 0x43a047, 0x43a047))
    return res


class LukaLiveChannelListScreen(Screen):
    """
    Channel selection list overlay for Live TV streams in LukaTVPlayer.
    Triggered by pressing UP or DOWN during Live TV playback.
    Allows direct browsing and selection of channels from the current bouquet/playlist.
    Video continues playing smoothly in the background.
    """
    skin_template = """
    <screen name="LukaLiveChannelListScreen" position="40,40" size="620,1000" flags="wfNoBorder" backgroundColor="transparent">
        <!-- Solid dark card panel with rounded corners and subtle border -->
        <eLabel position="0,0" size="620,1000" backgroundColor="#1e2638" cornerRadius="20" zPosition="-1" />
        <eLabel position="2,2" size="616,996" backgroundColor="#000e1219" cornerRadius="18" zPosition="0" />

        <!-- Header -->
        <widget name="title_label" position="35,25" size="550,45" font="Regular;36" foregroundColor="#FFFFFF" halign="left" valign="center" transparent="1" zPosition="1" />
        <widget name="item_count" position="35,75" size="550,30" font="Regular;22" foregroundColor="{theme_hex}" halign="left" valign="center" transparent="1" zPosition="1" />
        <eLabel position="35,115" size="550,2" backgroundColor="#252d3d" zPosition="1" />

        <!-- Channel List -->
        <widget name="channel_list" position="35,125" size="550,780" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel55050.png" transparent="1" zPosition="2" />
        <eLabel position="595,125" size="4,780" backgroundColor="#1a202c" zPosition="2" />
        <widget name="scrollbar_thumb" position="595,125" size="4,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />

        <!-- Footer Buttons (LukaPli style) -->
        <eLabel position="45,925" size="245,48" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="45,967" size="245,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="45,925" size="245,42" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="330,925" size="245,48" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="330,967" size="245,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="330,925" size="245,42" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, playlist, current_index=0, initial_index=0):
        theme = get_theme()
        theme_hex = get_theme_hex()
        raw_skin = self.skin_template.replace("{theme}", theme).replace("{theme_hex}", theme_hex)
        self.skin = get_adapted_skin(raw_skin)
        Screen.__init__(self, session)
        self.session = session
        self.playlist = playlist or []
        self.playing_index = current_index
        self.initial_index = max(0, min(initial_index, len(self.playlist) - 1)) if self.playlist else 0

        self["title_label"] = Label("Channel Selection")
        self["item_count"] = Label(f"{len(self.playlist)} Channels Available")
        self["key_red"] = Label("Close")
        self["key_green"] = Label("Play Channel")
        self["scrollbar_thumb"] = Label()

        self.list = []
        self["channel_list"] = MenuList([], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["channel_list"].l.setFont(0, gFont("Regular", scale_coord(26)))
        self["channel_list"].l.setItemHeight(scale_coord(50))
        self["channel_list"].onSelectionChanged.append(self.selection_changed)

        self["actions"] = ActionMap(
            ["SetupActions", "ColorActions", "DirectionActions", "ChannelSelectBaseActions", "MenuActions"],
            {
                "ok": self.select_channel,
                "green": self.select_channel,
                "cancel": self.close_cancel,
                "red": self.close_cancel,
                "up": self.move_up,
                "down": self.move_down,
                "pageUp": self.page_up,
                "pageDown": self.page_down,
                "prevBouquet": self.page_up,
                "nextBouquet": self.page_down,
                "left": self.page_up,
                "right": self.page_down,
            },
            -1
        )

        self.onLayoutFinish.append(self.build_list)

    def build_list(self):
        self.list = [
            build_channel_list_entry(i, item, is_playing=(i == self.playing_index))
            for i, item in enumerate(self.playlist)
        ]
        self["channel_list"].setList(self.list)
        if self.playlist and 0 <= self.initial_index < len(self.playlist):
            self["channel_list"].moveToIndex(self.initial_index)
        self.selection_changed()

    def selection_changed(self):
        self.update_scrollbar()
        total = len(self.list)
        idx = self["channel_list"].getSelectedIndex()
        if total > 0:
            self["item_count"].setText(f"Channel {idx + 1} of {total}")
        else:
            self["item_count"].setText("0 Channels")

    def update_scrollbar(self):
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        total = len(self.list)
        visible = 15
        bar_h = scale_coord(780)
        bar_y = scale_coord(125)
        bar_x = scale_coord(595)
        bar_w = scale_coord(4)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(40), int(bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            idx = self["channel_list"].getSelectedIndex()
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def move_up(self):
        self["channel_list"].instance.moveSelection(self["channel_list"].instance.moveUp)

    def move_down(self):
        self["channel_list"].instance.moveSelection(self["channel_list"].instance.moveDown)

    def page_up(self):
        self["channel_list"].instance.moveSelection(self["channel_list"].instance.pageUp)

    def page_down(self):
        self["channel_list"].instance.moveSelection(self["channel_list"].instance.pageDown)

    def select_channel(self):
        cur = self["channel_list"].getCurrent()
        if cur is not None and len(cur) > 0:
            self.close(cur[0])
        else:
            self.close(None)

    def close_cancel(self):
        self.close(None)


class LukaLocalSubBrowser(Screen):
    skin = """
    <screen name="LukaLocalSubBrowser" position="center,center" size="800,600" title="Select Local SRT File" backgroundColor="#10000000" flags="wfNoBorder">
        <widget name="filelist" position="20,20" size="760,560" scrollbarMode="showOnDemand" font="Regular;24" itemHeight="35" transparent="1"/>
    </screen>"""

    def __init__(self, session):
        Screen.__init__(self, session)
        # Starts browsing at the standard Enigma2 HDD mount
        self["filelist"] = FileList(
            "/media/hdd/", matchingPattern=r"^.*\.(srt|SRT)$")
        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "ok": self.ok,
            "cancel": self.cancel
        }, -2)

    def ok(self):
        if self["filelist"].canDescent():
            self["filelist"].descent()
        else:
            filename = self["filelist"].getFilename()
            self.close(filename)

    def cancel(self):
        self.close(None)


class LukaLogoDialog(Screen):
    def __init__(self, session, pos="top_right"):
        if pos == "top_left":
            x, y = 60, 40
        else:
            x, y = 1500, 40
        self.skin = get_adapted_skin(f"""
        <screen name="LukaLogoDialog" position="{x},{y}" size="360,160" zPosition="150" backgroundColor="transparent" flags="wfNoBorder">
            <widget name="logo" position="0,0" size="360,160" alphatest="blend" scale="1" transparent="1" zPosition="151" />
        </screen>""")
        Screen.__init__(self, session)
        if hasattr(self, "instance") and self.instance:
            self.instance.setZPosition(150)
        self["logo"] = Pixmap()
        self["logo"].hide()


class LukaSubtitleOverlay(Screen):
    skin = """
    <screen name="LukaSubtitleOverlay" position="0,0" size="1920,1080" zPosition="120" backgroundColor="transparent" flags="wfNoBorder">
        <widget name="subtitles" position="160,820" size="1600,200" font="Regular;42" halign="center" valign="bottom" transparent="1" foregroundColor="#FFFF00" backgroundColor="#000000" zPosition="121" />
    </screen>"""

    def __init__(self, session):
        self.skin = get_adapted_skin(self.skin)
        Screen.__init__(self, session)
        self["subtitles"] = Label("")


class LukaSeekDialog(Screen):
    def __init__(self, session, initial_direction=1):
        def get_theme_color_hex():
            try:
                theme = config.plugins.LukaTV.theme_color.value
            except Exception:
                theme = "cyan"
            if theme == "orange":
                return "#FF5F1F"
            elif theme == "green":
                return "#39FF14"
            elif theme == "purple":
                return "#BC13FE"
            else:
                return "#138FA5"

        theme_hex = get_theme_color_hex()
        self.skin = get_adapted_skin(f"""
        <screen name="LukaSeekDialog" position="center,center" size="620,260" title="Quick Seek" backgroundColor="#181B22" flags="wfNoBorder">
            <eLabel position="0,0" size="620,5" backgroundColor="{theme_hex}" zPosition="1" />
            <eLabel position="0,5" size="620,45" backgroundColor="#10131A" zPosition="1" />
            <widget name="dialog_title" position="20,10" size="580,35" font="Regular;28" foregroundColor="#FFFFFF" backgroundColor="#10131A" transparent="1" halign="left" zPosition="2" />

            <widget name="direction_label" position="30,65" size="560,40" font="Regular;32" foregroundColor="{theme_hex}" backgroundColor="#181B22" transparent="1" halign="center" zPosition="2" />

            <eLabel position="160,115" size="300,55" backgroundColor="#10131A" zPosition="1" />
            <widget name="input_display" position="160,120" size="300,45" font="Regular;38" foregroundColor="#FFFFFF" backgroundColor="#10131A" transparent="1" halign="center" zPosition="2" />

            <eLabel position="0,185" size="620,75" backgroundColor="#10131A" zPosition="1" />
            <widget name="hint_keys" position="15,192" size="590,30" font="Regular;20" foregroundColor="#DDDDDD" backgroundColor="#10131A" transparent="1" halign="center" zPosition="2" />
            <widget name="hint_actions" position="15,224" size="590,30" font="Regular;20" foregroundColor="#888888" backgroundColor="#10131A" transparent="1" halign="center" zPosition="2" />
        </screen>
        """)
        Screen.__init__(self, session)
        self.session = session
        self.direction = 1 if initial_direction >= 0 else -1
        self.entered_digits = ""

        self["dialog_title"] = Label("Quick Seek")
        self["direction_label"] = Label("")
        self["input_display"] = Label("-- min")
        self["hint_keys"] = Label(
            "0-9: Enter Minutes   |   LEFT / RIGHT: Toggle (+ / -)")
        self["hint_actions"] = Label(
            "OK: Jump to Time   |   BLUE: Backspace   |   EXIT: Cancel")

        self["actions"] = ActionMap(["NumberActions", "SetupActions", "DirectionActions", "ColorActions"], {
            "0": lambda: self.key_digit("0"),
            "1": lambda: self.key_digit("1"),
            "2": lambda: self.key_digit("2"),
            "3": lambda: self.key_digit("3"),
            "4": lambda: self.key_digit("4"),
            "5": lambda: self.key_digit("5"),
            "6": lambda: self.key_digit("6"),
            "7": lambda: self.key_digit("7"),
            "8": lambda: self.key_digit("8"),
            "9": lambda: self.key_digit("9"),
            "left": self.set_direction_backward,
            "right": self.set_direction_forward,
            "up": self.toggle_direction,
            "down": self.toggle_direction,
            "ok": self.key_ok,
            "green": self.key_ok,
            "cancel": self.key_cancel,
            "red": self.key_cancel,
            "blue": self.key_backspace,
            "yellow": self.key_clear,
        }, -1)

        self.onLayoutFinish.append(self.update_display)

    def update_display(self):
        dir_text = ">> Seek Forward (+)" if self.direction > 0 else "<< Seek Backward (-)"
        self["direction_label"].setText(dir_text)
        if self.entered_digits:
            sign = "+" if self.direction > 0 else "-"
            self["input_display"].setText(f"{sign} {self.entered_digits} min")
        else:
            self["input_display"].setText("-- min")

    def key_digit(self, digit):
        if digit == "0" and not self.entered_digits:
            return
        if len(self.entered_digits) < 4:
            self.entered_digits += digit
            self.update_display()

    def set_direction_forward(self):
        self.direction = 1
        self.update_display()

    def set_direction_backward(self):
        self.direction = -1
        self.update_display()

    def toggle_direction(self):
        self.direction = -self.direction
        self.update_display()

    def key_backspace(self):
        if self.entered_digits:
            self.entered_digits = self.entered_digits[:-1]
            self.update_display()

    def key_clear(self):
        self.entered_digits = ""
        self.update_display()

    def key_ok(self):
        if self.entered_digits and int(self.entered_digits) > 0:
            self.close((self.direction, int(self.entered_digits)))
        else:
            self.close(None)

    def key_cancel(self):
        self.close(None)


def detect_stream_format(url):
    """Detects stream container/protocol label (HLS, TS, MP4, MKV) from URL."""
    u = str(url or "").lower()
    if not u:
        return ""
    if ".m3u8" in u or "output=m3u8" in u or "type=m3u8" in u or "extension=m3u8" in u:
        return "HLS"
    if re.search(r"\.ts(\?|$|#)", u) or "output=ts" in u or "type=ts" in u or "extension=ts" in u:
        return "TS"
    if ".mp4" in u:
        return "MP4"
    if ".mkv" in u:
        return "MKV"
    if re.search(r"/\d+(\?.*)?$", u):
        return "TS"
    return "STREAM"


def rewrite_stream_format(url, target_fmt):
    """Rewrites an IPTV stream URL between HLS (m3u8) and MPEG-TS (ts)."""
    if not url or not target_fmt:
        return url
    if re.search(r"\.(ts|m3u8)(\?.*)?$", url, flags=re.IGNORECASE):
        return re.sub(r"\.(ts|m3u8)(\?.*)?$", lambda m: f".{target_fmt}{m.group(2) or ''}", url, flags=re.IGNORECASE)
    if re.search(r"([?&](?:extension|output|type)=)(ts|m3u8)\b", url, flags=re.IGNORECASE):
        return re.sub(r"([?&](?:extension|output|type)=)(ts|m3u8)\b", lambda m: f"{m.group(1)}{target_fmt}", url, flags=re.IGNORECASE)
    if re.search(r"/\d+(\?.*)?$", url):
        return re.sub(r"(/\d+)(\?.*)?$", lambda m: f"{m.group(1)}.{target_fmt}{m.group(2) or ''}", url)
    return url


class LukaTVPlayer(Screen, InfoBarAudioSelection, InfoBarSubtitleSupport):

    # --- MYSTREAMER STYLE LIVE TV SKIN ---
    skin_mystreamer_live = """
    <screen name="LukaTVPlayerLiveMS" position="0,0" size="1920,1080" backgroundColor="transparent" flags="wfNoBorder">
        <!-- Double rounded dark card (1900x315) at bottom (y=745) -->
        <eLabel position="10,755" size="1900,305" cornerRadius="30" zPosition="-2" backgroundColor="#10101010" />
        <eLabel position="10,745" size="1900,315" cornerRadius="30" zPosition="-3" backgroundColor="#10808080" />

        <!-- Vertical Poster / Picon -->
        <eLabel position="48,763" size="194,289" backgroundColor="#151722" cornerRadius="20" zPosition="0" />
        <widget name="picon" position="50,765" size="190,285" alphatest="blend" scale="1" cornerRadius="20" zPosition="1" />
        <widget name="mini_poster" position="50,765" size="190,285" alphatest="blend" scale="1" cornerRadius="20" zPosition="1" />
        <widget name="media_logo" position="1500,40" size="360,160" alphatest="blend" scale="1" transparent="1" zPosition="50" />

        <!-- Title, Provider Name & Live Clock -->
        <widget name="title" position="260,765" size="1250,45" font="Regular;32" foregroundColor="#FFFFFF" transparent="1" noWrap="1" zPosition="5" />
        <widget name="provider_name" position="1220,818" size="340,36" font="Regular;22" foregroundColor="{theme_hex}" halign="right" transparent="1" zPosition="5" />
        <widget name="time" position="1580,765" size="290,40" font="Regular;28" foregroundColor="#FFD700" halign="right" transparent="1" zPosition="5" />

        <!-- Netflix Style Stream Info Line -->
        <widget name="media_info_line" position="260,818" size="950,28" font="Regular;22" foregroundColor="#00E5FF" transparent="1" halign="left" valign="center" zPosition="5" />

        <!-- Stream Info 3D Badges -->
        <widget name="badge_quality" position="260,818" size="75,28" font="Regular;18" foregroundColor="{theme_hex}" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_res" position="345,818" size="135,28" font="Regular;18" foregroundColor="#FFFFFF" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_fps" position="490,818" size="90,28" font="Regular;18" foregroundColor="#76FF03" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_vcodec" position="590,818" size="105,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_acodec" position="705,818" size="95,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_dolby" position="810,818" size="85,28" font="Regular;18" foregroundColor="#FFD700" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_proto" position="905,818" size="80,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_sub" position="995,818" size="65,28" font="Regular;18" foregroundColor="#81C784" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_fav" position="1070,818" size="95,28" font="Regular;18" foregroundColor="#FF5252" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />

        <!-- Android Style Progress Bar Row -->
        <widget name="position" position="260,866" size="120,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="left" valign="center" zPosition="5" />
        <widget name="current_time" position="260,866" size="120,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="left" valign="center" zPosition="5" />
        <eLabel position="388,876" size="1284,12" zPosition="2" backgroundColor="#808080" cornerRadius="6" />
        <eLabel position="390,878" size="1280,8" backgroundColor="#2A2A30" zPosition="4" cornerRadius="4" />
        <widget name="progress" position="390,878" size="1280,8" zPosition="5" transparent="0" backgroundColor="#2A2A30" foregroundColor="{theme_hex}" cornerRadius="4" />
        <widget name="knob" position="379,871" size="22,22" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/knob.png" alphatest="blend" zPosition="10" transparent="1" />
        <widget name="duration" position="1685,866" size="185,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="right" valign="center" zPosition="5" />
        <widget name="total_time" position="1685,866" size="185,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="right" valign="center" zPosition="5" />

        <!-- EPG / Status (epg_next below epg_now) -->
        <widget name="epg_now" position="260,910" size="1610,26" font="Regular;22" foregroundColor="#FFD700" transparent="1" halign="left" valign="center" zPosition="5" noWrap="1" />
        <widget name="epg_next" position="260,938" size="1610,24" font="Regular;20" foregroundColor="#AAAAAA" transparent="1" halign="left" valign="center" zPosition="5" noWrap="1" />
        <widget name="event_info" position="0,0" size="0,0" transparent="1" />
        <widget name="status" position="260,966" size="1610,24" font="Regular;18" foregroundColor="#888888" transparent="1" halign="left" valign="center" zPosition="5" />
        <widget name="player_controls" position="260,994" size="1610,28" font="Regular;20" foregroundColor="#DDDDDD" transparent="1" halign="left" valign="center" zPosition="5" />
    </screen>
    """

    # --- MYSTREAMER STYLE VOD / SERIES SKIN ---
    skin_mystreamer_vod = """
    <screen name="LukaTVPlayerVODMS" position="0,0" size="1920,1080" backgroundColor="transparent" flags="wfNoBorder">
        <!-- Double rounded dark card (1900x315) at bottom (y=745) -->
        <eLabel position="10,755" size="1900,305" cornerRadius="30" zPosition="-2" backgroundColor="#10101010" />
        <eLabel position="10,745" size="1900,315" cornerRadius="30" zPosition="-3" backgroundColor="#10808080" />

        <!-- Vertical Poster -->
        <eLabel position="48,763" size="194,289" backgroundColor="#151722" cornerRadius="20" zPosition="0" />
        <widget name="picon" position="50,765" size="190,285" alphatest="blend" scale="1" cornerRadius="20" zPosition="1" />
        <widget name="mini_poster" position="50,765" size="190,285" alphatest="blend" scale="1" cornerRadius="20" zPosition="1" />
        <widget name="media_logo" position="1500,40" size="360,160" alphatest="blend" scale="1" transparent="1" zPosition="50" />

        <!-- Title, Provider Name & Live Clock -->
        <widget name="title" position="260,765" size="1250,45" font="Regular;32" foregroundColor="#FFFFFF" transparent="1" noWrap="1" zPosition="5" />
        <widget name="provider_name" position="1220,818" size="340,36" font="Regular;22" foregroundColor="{theme_hex}" halign="right" transparent="1" zPosition="5" />
        <widget name="time" position="1580,765" size="290,40" font="Regular;28" foregroundColor="#FFD700" halign="right" transparent="1" zPosition="5" />

        <!-- Netflix Style Stream Info Line -->
        <widget name="media_info_line" position="260,818" size="950,28" font="Regular;22" foregroundColor="#00E5FF" transparent="1" halign="left" valign="center" zPosition="5" />

        <!-- Stream Info 3D Badges -->
        <widget name="badge_quality" position="260,818" size="75,28" font="Regular;18" foregroundColor="{theme_hex}" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_res" position="345,818" size="135,28" font="Regular;18" foregroundColor="#FFFFFF" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_fps" position="490,818" size="90,28" font="Regular;18" foregroundColor="#76FF03" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_vcodec" position="590,818" size="105,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_acodec" position="705,818" size="95,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_dolby" position="810,818" size="85,28" font="Regular;18" foregroundColor="#FFD700" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_proto" position="905,818" size="80,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_sub" position="995,818" size="65,28" font="Regular;18" foregroundColor="#81C784" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />
        <widget name="badge_fav" position="1070,818" size="95,28" font="Regular;18" foregroundColor="#FF5252" backgroundColor="#181D26" transparent="0" halign="center" valign="center" zPosition="5" cornerRadius="8" />

        <!-- Android Style Progress Bar Row -->
        <widget name="position" position="260,866" size="120,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="left" valign="center" zPosition="5" />
        <widget name="current_time" position="260,866" size="120,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="left" valign="center" zPosition="5" />
        <eLabel position="388,876" size="1284,12" zPosition="2" backgroundColor="#808080" cornerRadius="6" />
        <eLabel position="390,878" size="1280,8" backgroundColor="#2A2A30" zPosition="4" cornerRadius="4" />
        <widget name="progress" position="390,878" size="1280,8" zPosition="5" transparent="0" backgroundColor="#2A2A30" foregroundColor="{theme_hex}" cornerRadius="4" />
        <widget name="knob" position="379,871" size="22,22" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/knob.png" alphatest="blend" zPosition="10" transparent="1" />
        <widget name="duration" position="1685,866" size="185,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="right" valign="center" zPosition="5" />
        <widget name="total_time" position="1685,866" size="185,32" font="Regular;24" foregroundColor="#EAEAEA" transparent="1" halign="right" valign="center" zPosition="5" />

        <!-- Synopsis / Status / Controls -->
        <widget name="event_info" position="260,916" size="1610,44" font="Regular;20" foregroundColor="#CCCCCC" transparent="1" zPosition="5" halign="left" valign="top" />
        <widget name="status" position="260,962" size="1610,28" font="Regular;20" foregroundColor="#888888" transparent="1" zPosition="5" />
        <widget name="player_controls" position="260,996" size="1610,34" font="Regular;22" foregroundColor="#DDDDDD" transparent="1" zPosition="5" />

        <widget name="epg_now" position="0,0" size="0,0" transparent="1" />
        <widget name="epg_next" position="0,0" size="0,0" transparent="1" />
        <widget name="series_lang" position="0,0" size="0,0" transparent="1" />
        <widget name="series_season" position="0,0" size="0,0" transparent="1" />
        <widget name="series_episode" position="0,0" size="0,0" transparent="1" />
    </screen>
    """

    # --- LIVE TV SKIN ---
    skin_live = """
    <screen name="LukaTVPlayerLive" position="0,0" size="1920,1080" backgroundColor="transparent" flags="wfNoBorder">
        <!-- Compact dark gradient backdrop overlay (260px) -->
        <eLabel position="0,820" size="1920,260" zPosition="-100" backgroundColor="#80000000" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/player_backdrop.png" position="0,820" size="1920,260" scale="1" alphatest="blend" zPosition="-99" />

        <!-- Floating Player Bar Background (1760x105 with 20px radius) -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/player_bar_bg.png" position="80,950" size="1760,105" scale="1" alphatest="blend" zPosition="10" />

        <!-- Channel Picon -->
        <widget name="picon" position="80,830" size="140,95" alphatest="blend" scale="1" transparent="1" zPosition="5" />
        <widget name="media_logo" position="1500,40" size="360,160" alphatest="blend" scale="1" transparent="1" zPosition="50" />

        <!-- Channel Title -->
        <widget name="title" position="235,825" size="1310,38" font="Regular;32" foregroundColor="#FFFFFF" transparent="1" zPosition="5" halign="left" valign="top" />

        <!-- Time / Clock -->
        <widget name="time" position="1560,825" size="280,36" font="Regular;28" foregroundColor="#FFD700" transparent="1" halign="right" valign="top" zPosition="5" />

        <!-- Netflix Style Stream Info Line -->
        <widget name="media_info_line" position="235,865" size="1310,28" font="Regular;22" foregroundColor="#00E5FF" transparent="1" halign="left" valign="center" zPosition="5" />

        <!-- 3D Android-Style Stream Badges Row -->
        <widget name="badge_quality" position="235,865" size="70,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_res" position="315,865" size="120,28" font="Regular;18" foregroundColor="#FFFFFF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_vcodec" position="445,865" size="110,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_acodec" position="565,865" size="100,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_dolby" position="675,865" size="90,28" font="Regular;18" foregroundColor="#FFD700" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_fps" position="775,865" size="80,28" font="Regular;18" foregroundColor="#76FF03" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_proto" position="865,865" size="75,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_sub" position="950,865" size="65,28" font="Regular;18" foregroundColor="#81C784" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_fav" position="1025,865" size="95,28" font="Regular;18" foregroundColor="#FF5252" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />

        <!-- EPG & Event Info (epg_next below epg_now) -->
        <widget name="epg_now" position="235,894" size="1600,26" font="Regular;22" foregroundColor="#FFD700" transparent="1" zPosition="5" halign="left" valign="center" noWrap="1" />
        <widget name="epg_next" position="235,920" size="1600,24" font="Regular;20" foregroundColor="#AAAAAA" transparent="1" zPosition="5" halign="left" valign="center" noWrap="1" />
        <widget name="event_info" position="1560,865" size="280,30" font="Regular;22" foregroundColor="#FFFFFF" transparent="1" zPosition="5" halign="right" valign="center" />

        <!-- Inside Floating Pill: Top Progress Row -->
        <widget name="position" position="110,954" size="100,32" font="Regular;22" foregroundColor="#EAEAEA" backgroundColor="#1E1E22" transparent="1" halign="right" valign="center" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/groove_bg.png" position="225,966" size="1470,8" scale="1" alphatest="blend" zPosition="11" />
        <widget name="progress" position="225,966" size="1470,8" zPosition="12" transparent="0" backgroundColor="#2A2A30" foregroundColor="{theme_hex}" />
        <widget name="knob" position="214,959" size="22,22" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/knob.png" alphatest="blend" zPosition="14" transparent="1" />
        <widget name="duration" position="1705,954" size="105,32" font="Regular;22" foregroundColor="#EAEAEA" backgroundColor="#1E1E22" transparent="1" halign="left" valign="center" zPosition="11" />

        <!-- Inside Floating Pill: Bottom Controls Row -->
        <!-- Volume Pill & Text -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/vol_pill.png" position="115,998" size="125,32" scale="1" alphatest="blend" zPosition="11" />
        <widget name="volume_text" position="150,998" size="85,32" font="Regular;20" foregroundColor="#FFFFFF" backgroundColor="#2A2A30" transparent="1" halign="center" valign="center" zPosition="12" />

        <!-- Center Transport Buttons -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_prev.png" position="895,996" size="32,32" scale="1" alphatest="blend" zPosition="11" />
        <widget name="play_pause_icon" position="958,992" size="40,40" alphatest="blend" zPosition="11" transparent="1" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_next.png" position="1029,996" size="32,32" scale="1" alphatest="blend" zPosition="11" />

        <!-- Right 4 Openable/Functional Feature Icons (Subtitles, Audio, Aspect, Settings) -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_cc.png" position="1520,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_audio.png" position="1585,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_ratio.png" position="1650,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_settings.png" position="1715,997" size="34,34" scale="1" alphatest="blend" zPosition="11" />
    </screen>
    """

    # --- VOD / SERIES SKIN ---
    skin_vod = """
    <screen name="LukaTVPlayerVOD" position="0,0" size="1920,1080" backgroundColor="transparent" flags="wfNoBorder">
        <!-- Compact dark gradient backdrop overlay (260px) -->
        <eLabel position="0,820" size="1920,260" zPosition="-100" backgroundColor="#80000000" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/player_backdrop.png" position="0,820" size="1920,260" scale="1" alphatest="blend" zPosition="-99" />

        <!-- Floating Player Bar Background (1760x105 with 20px radius) -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/player_bar_bg.png" position="80,950" size="1760,105" scale="1" alphatest="blend" zPosition="10" />

        <!-- Vertical Poster (180x270) straddling infobar: half above (685..820), half inside (820..955) -->
        <widget name="picon" position="75,685" size="180,270" alphatest="blend" scale="1" transparent="1" zPosition="20" />
        <widget name="media_logo" position="1500,40" size="360,160" alphatest="blend" scale="1" transparent="1" zPosition="50" />

        <!-- Title -->
        <widget name="title" position="275,825" size="1270,38" font="Regular;32" foregroundColor="#FFFFFF" transparent="1" zPosition="5" halign="left" valign="top" />

        <!-- Time / Clock -->
        <widget name="time" position="1560,825" size="280,36" font="Regular;28" foregroundColor="#FFD700" transparent="1" halign="right" valign="top" zPosition="5" />

        <!-- Netflix Style Stream Info Line -->
        <widget name="media_info_line" position="275,865" size="1270,28" font="Regular;22" foregroundColor="#00E5FF" transparent="1" halign="left" valign="center" zPosition="5" />

        <!-- 3D Android-Style Stream Badges Row -->
        <widget name="badge_quality" position="275,865" size="70,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_res" position="355,865" size="120,28" font="Regular;18" foregroundColor="#FFFFFF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_vcodec" position="485,865" size="110,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_acodec" position="605,865" size="100,28" font="Regular;18" foregroundColor="#D0D8E5" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_dolby" position="715,865" size="90,28" font="Regular;18" foregroundColor="#FFD700" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_fps" position="815,865" size="80,28" font="Regular;18" foregroundColor="#76FF03" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_proto" position="905,865" size="75,28" font="Regular;18" foregroundColor="#00E5FF" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_sub" position="990,865" size="65,28" font="Regular;18" foregroundColor="#81C784" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />
        <widget name="badge_fav" position="1065,865" size="95,28" font="Regular;18" foregroundColor="#FF5252" backgroundColor="#181D26" transparent="1" halign="center" valign="center" zPosition="5" />

        <!-- Synopsis / Plot / Status -->
        <widget name="event_info" position="275,898" size="1560,45" font="Regular;20" foregroundColor="#CCCCCC" transparent="1" zPosition="5" halign="left" valign="top" />

        <!-- Hidden EPG widgets to prevent Python crashes -->
        <widget name="epg_now" position="0,0" size="0,0" transparent="1" />
        <widget name="epg_next" position="0,0" size="0,0" transparent="1" />
        <widget name="series_lang" position="0,0" size="0,0" transparent="1" />
        <widget name="series_season" position="0,0" size="0,0" transparent="1" />
        <widget name="series_episode" position="0,0" size="0,0" transparent="1" />

        <!-- Inside Floating Pill: Top Progress Row -->
        <widget name="position" position="110,954" size="100,32" font="Regular;22" foregroundColor="#EAEAEA" backgroundColor="#1E1E22" transparent="1" halign="right" valign="center" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/groove_bg.png" position="225,966" size="1470,8" scale="1" alphatest="blend" zPosition="11" />
        <widget name="progress" position="225,966" size="1470,8" zPosition="12" transparent="0" backgroundColor="#2A2A30" foregroundColor="{theme_hex}" />
        <widget name="knob" position="214,959" size="22,22" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/knob.png" alphatest="blend" zPosition="14" transparent="1" />
        <widget name="duration" position="1705,954" size="105,32" font="Regular;22" foregroundColor="#EAEAEA" backgroundColor="#1E1E22" transparent="1" halign="left" valign="center" zPosition="11" />

        <!-- Inside Floating Pill: Bottom Controls Row -->
        <!-- Volume Pill & Text -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/vol_pill.png" position="115,998" size="125,32" scale="1" alphatest="blend" zPosition="11" />
        <widget name="volume_text" position="150,998" size="85,32" font="Regular;20" foregroundColor="#FFFFFF" backgroundColor="#2A2A30" transparent="1" halign="center" valign="center" zPosition="12" />

        <!-- Center Transport Buttons -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_prev.png" position="895,996" size="32,32" scale="1" alphatest="blend" zPosition="11" />
        <widget name="play_pause_icon" position="958,992" size="40,40" alphatest="blend" zPosition="11" transparent="1" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_next.png" position="1029,996" size="32,32" scale="1" alphatest="blend" zPosition="11" />

        <!-- Right 4 Openable/Functional Feature Icons (Subtitles, Audio, Aspect, Settings) -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_cc.png" position="1520,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_audio.png" position="1585,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_ratio.png" position="1650,998" size="42,32" scale="1" alphatest="blend" zPosition="11" />
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/icon_settings.png" position="1715,997" size="34,34" scale="1" alphatest="blend" zPosition="11" />
    </screen>
    """

    def __init__(self, session, title, stream_url, user_agent=None, picon_url=None, stream_type="live", stream_id="unknown", playlist=None, current_index=0, api_client=None, player_type=None, main_title=None, plot=None, **kwargs):
        self.stream_type = stream_type
        self.user_agent = user_agent
        self.plot_text = plot or ""

        def get_theme():
            try:
                return config.plugins.LukaTV.theme_color.value
            except Exception:
                return "cyan"

        def get_theme_hex():
            t = get_theme()
            if t == "orange":
                return "#FF5F1F"
            elif t == "green":
                return "#39FF14"
            elif t == "purple":
                return "#BC13FE"
            return "#138FA5"

        try:
            self.player_style = config.plugins.LukaTV.player_style.value
        except Exception:
            self.player_style = "mystreamer"

        th_hex = get_theme_hex()
        if self.player_style == "mystreamer":
            if self.stream_type == "live":
                self.skin = self.skin_mystreamer_live.replace(
                    "{theme}", get_theme()).replace("{theme_hex}", th_hex)
            else:
                self.skin = self.skin_mystreamer_vod.replace(
                    "{theme}", get_theme()).replace("{theme_hex}", th_hex)
        else:
            if self.stream_type == "live":
                self.skin = self.skin_live.replace(
                    "{theme}", get_theme()).replace("{theme_hex}", th_hex)
            else:
                self.skin = self.skin_vod.replace(
                    "{theme}", get_theme()).replace("{theme_hex}", th_hex)

        self.skin = get_adapted_skin(self.skin)

        Screen.__init__(self, session)
        InfoBarAudioSelection.__init__(self)
        try:
            InfoBarSubtitleSupport.__init__(self)
        except Exception as e:
            print(f"[LukaTVPlayer] InfoBarSubtitleSupport init bypassed: {e}")
            self.subtitle_window = None
            self.selected_subtitle = None

        if getattr(self, "subtitle_window", None) and not hasattr(self.subtitle_window, "shown"):
            self.subtitle_window.shown = False

        self.session = session
        self.stream_title = title
        self.main_title = main_title or title
        self.stream_url = stream_url
        self.picon_url = picon_url
        self.stream_id = stream_id
        self.playlist = playlist
        self.current_index = current_index
        self.api_client = api_client
        self.is_paused = False

        self.old_service = self.session.nav.getCurrentlyPlayingServiceReference()

        acc_name = "Luka TV"
        if self.api_client:
            acc_name = getattr(self.api_client, "name", None) or getattr(
                self.api_client, "account_name", "Luka TV")
        self["provider_name"] = Label(str(acc_name))
        initial_status = "Live Stream" if self.stream_type == "live" else "Playing"
        self["status"] = Label(initial_status)
        self["player_controls"] = Label(
            "OK: Hide InfoBar  |  < >: Seek  |  RED: Fav  |  EPG: HLS/TS  |  Play/Pause: Toggle"
        )
        self["current_time"] = Label("00:00:00")
        self["total_time"] = Label("00:00:00")
        self["mini_poster"] = Pixmap()
        self["mini_poster"].hide()

        if self.stream_type == "series":
            s_info = clean_series_title_and_info(self.stream_title)
            self.stream_title = s_info.get("clean_title", self.stream_title)
            self["series_lang"] = Label(s_info.get("lang", ""))
            self["series_season"] = Label(s_info.get("season_str", ""))
            self["series_episode"] = Label(s_info.get("episode_str", ""))
        else:
            self["series_lang"] = Label("")
            self["series_season"] = Label("")
            self["series_episode"] = Label("")

        self["title"] = Label(self.stream_title)
        self["time"] = Label("")
        self["event_info"] = Label("")
        self["epg_now"] = Label("")
        self["epg_next"] = Label("")
        self["picon"] = Pixmap()
        self["picon"].hide()
        self["media_logo"] = Pixmap()
        self["media_logo"].hide()

        # Media info (Netflix line and 3D badges)
        self["media_info_line"] = Label("")
        self["badge_quality"] = Label("")
        self["badge_res"] = Label("")
        self["badge_vcodec"] = Label("")
        self["badge_acodec"] = Label("")
        self["badge_dolby"] = Label("")
        self["badge_fps"] = Label("")
        self["badge_proto"] = Label("")
        self["badge_sub"] = Label("")
        self["badge_fav"] = Label("")

        self["position"] = Label("00:00:00")
        self["duration"] = Label("00:00:00")
        self["progress"] = ProgressBar()
        self["knob"] = Pixmap()
        self["volume_text"] = Label("")
        self["play_pause_icon"] = Pixmap()

        self.current_aspect_idx = 0
        self.logo_pixmap_ptr = None

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self.paint_picon_cb)
        self.logo_dialog = None
        self.logo_picload = ePicLoad()
        self.logo_picload.PictureData.get().append(self.paint_logo_cb)
        # --- Python Subtitle Overlay Initialization ---
        self.srt_cues = []
        self.srt_index = 0
        self.sub_overlay = None

        try:
            self.sub_overlay = self.session.instantiateDialog(
                LukaSubtitleOverlay)
            self.sub_overlay.hide()
            self.apply_subtitle_style()
        except Exception as e:
            print("[LukaTV SRT] Failed to initialize LukaSubtitleOverlay:", e)
            self.sub_overlay = None

        self.srt_timer = eTimer()
        self.srt_timer.callback.append(self.subtitle_tick)

        # Standard player actions (non-overlapping contexts, Priority -1)
        self["actions"] = ActionMap(["OkCancelActions", "SetupActions", "InfobarActions", "ChannelSelectBaseActions", "EPGSelectActions", "DirectionActions", "InfobarSubtitleActions", "ColorActions", "MenuActions"], {
            "cancel": self.exit_player,
            "ok": self.toggle_infobar,
            "up": self.handle_up_key,
            "down": self.handle_down_key,
            "nextBouquet": self.next_stream,
            "prevBouquet": self.prev_stream,
            "info": self.handle_info_key,
            "right": self.open_quick_seek_right,
            "left": self.open_quick_seek_left,
            "subtitles": self.open_subtitle_menu,
            "yellow": self.open_subtitle_menu,
            "green": self.open_audio_selection,
            "red": self.toggle_current_favorite,
            "epg": self.toggle_stream_format,
            "audio": self.open_audio_selection,
            "menu": self.open_settings,
            "blue": self.open_settings,
        }, -1)

        # Dedicated InfobarTeletextActions (TEXT key toggles HLS/TS)
        self["proto_actions"] = ActionMap(["InfobarTeletextActions"], {
            "startTeletext": self.toggle_stream_format,
        }, -1)

        # Dedicated InfobarSeekActions (Play/Pause/Seek, Priority -1, matches MyStreamer)
        self["seek_actions"] = ActionMap(["InfobarSeekActions"], {
            "playpauseService": self.toggle_pause,
            "pauseService": self.pause_stream,
            "unPauseService": self.unpause_stream,
            "seekFwd": self.seek_fwd,
            "seekBack": self.seek_back,
        }, -1)

        # Dedicated MediaPlayerActions (Stop/Pause/Play/FF/RW, Priority -1)
        self["media_actions"] = ActionMap(["MediaPlayerActions"], {
            "stop": self.exit_player,
            "pause": self.toggle_pause,
            "play": self.unpause_stream,
            "playpause": self.toggle_pause,
            "fastforward": self.seek_fwd,
            "rewind": self.seek_back,
        }, -1)

        # Dedicated LukaTVActions (Aspect Ratio / VMode, Priority -1)
        self["luka_actions"] = ActionMap(["LukaTVActions"], {
            "switchAspect": self.toggle_aspect_ratio,
            "vmode": self.toggle_aspect_ratio,
        }, -1)

        # Dedicated Number Seek Actions (1-9 seek minutes forward, 0 seeks to start)
        self["number_actions"] = ActionMap(["NumberActions"], {
            "0": lambda: self.seek_by_number(0),
            "1": lambda: self.seek_by_number(1),
            "2": lambda: self.seek_by_number(2),
            "3": lambda: self.seek_by_number(3),
            "4": lambda: self.seek_by_number(4),
            "5": lambda: self.seek_by_number(5),
            "6": lambda: self.seek_by_number(6),
            "7": lambda: self.seek_by_number(7),
            "8": lambda: self.seek_by_number(8),
            "9": lambda: self.seek_by_number(9),
        }, -5)

        self.clock_timer = eTimer()
        self.clock_timer.callback.append(self.update_ui)
        self.clock_timer.start(1000, False)

        self.hide_timer = eTimer()
        self.hide_timer.callback.append(self.hide_infobar)

        self.resume_timer = eTimer()
        self.resume_timer.callback.append(self.check_resume_point)

        self.zap_timer = eTimer()
        self.zap_timer.callback.append(self.do_play_current_index)

        self.restart_timer = eTimer()
        self.restart_timer.callback.append(self.start_playback)

        self.is_zapping = False

        self.infobar_visible = True
        self.onLayoutFinish.append(self.layout_finished)

    def layout_finished(self):
        self.setup_player_assets()
        self.update_play_pause_icon()
        self.update_player_fav_badge()
        self.update_volume_display()
        self.start_playback()

    def _fav_category_name(self):
        if self.stream_type == "live":
            return "live"
        if self.stream_type == "series":
            return "series"
        return "movies"

    def _current_fav_item(self):
        return {
            "name": self.stream_title or "",
            "stream_id": str(self.stream_id or ""),
            "url": self.stream_url or "",
            "_persistent_url": self.stream_url or f"lukatv://{self.stream_type}/{self.stream_id}",
            "poster": self.picon_url or "",
        }

    def update_player_fav_badge(self):
        if "badge_fav" not in self or not self["badge_fav"]:
            return
        try:
            from .userdata import is_favorite
            item = self._current_fav_item()
            fav = is_favorite(self._fav_category_name(), item["_persistent_url"], api_client=self.api_client)
            self["badge_fav"].setText("♥ FAV" if fav else "♡ FAV")
            self["badge_fav"].show()
        except Exception:
            pass

    def toggle_current_favorite(self):
        try:
            from .userdata import is_favorite, toggle_favorite
            item = self._current_fav_item()
            cat = self._fav_category_name()
            toggle_favorite(cat, item, api_client=self.api_client)
            fav = is_favorite(cat, item["_persistent_url"], api_client=self.api_client)
            if "badge_fav" in self and self["badge_fav"]:
                self["badge_fav"].setText("♥ FAV" if fav else "♡ FAV")
                self["badge_fav"].show()
            if hasattr(self, "status"):
                self["status"].setText("Added to Favorites" if fav else "Removed from Favorites")
            self.show_infobar()
        except Exception as e:
            print(f"[LukaTV] toggle_current_favorite error: {e}")

    def toggle_stream_format(self):
        if not self.stream_url:
            return
        cur_fmt = detect_stream_format(self.stream_url)
        if cur_fmt not in ("HLS", "TS"):
            if hasattr(self, "status"):
                self["status"].setText(f"Format switch unavailable for {cur_fmt or 'stream'}")
            self.show_infobar()
            return
        target = "ts" if cur_fmt == "HLS" else "m3u8"
        new_url = rewrite_stream_format(self.stream_url, target)
        if not new_url or new_url == self.stream_url:
            if hasattr(self, "status"):
                self["status"].setText("Unable to rewrite stream format")
            self.show_infobar()
            return
        self.stream_url = new_url
        label = "TS" if target == "ts" else "HLS"
        if "badge_proto" in self and self["badge_proto"]:
            self["badge_proto"].setText(label)
            self["badge_proto"].show()
        if hasattr(self, "status"):
            self["status"].setText(f"Switching stream to {label}...")
        self.show_infobar()
        self.start_playback()

    def setup_player_assets(self):
        knob_fname = "knob_wqhd.png" if is_wqhd() else ("knob_hd.png" if is_hd() else "knob.png")
        knob_path = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{knob_fname}"
        if not os.path.exists(knob_path):
            knob_path = os.path.join(
                os.path.dirname(__file__), "skins", knob_fname)
        if not os.path.exists(knob_path):
            knob_path = os.path.join(
                os.path.dirname(__file__), "skins", "knob.png")
        if os.path.exists(knob_path) and hasattr(self, "knob") and self["knob"].instance:
            try:
                pix = loadPNG(knob_path)
                if pix:
                    self["knob"].instance.setPixmap(pix)
            except Exception:
                pass

    def update_play_pause_icon(self):
        if "play_pause_icon" not in self or not self["play_pause_icon"].instance:
            return
        base_icon = "icon_play" if self.is_paused else "icon_pause"
        suffix = "_wqhd" if is_wqhd() else ("_hd" if is_hd() else "")
        icon_name = f"{base_icon}{suffix}.png"
        icon_path = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{icon_name}"
        if not os.path.exists(icon_path):
            icon_path = os.path.join(
                os.path.dirname(__file__), "skins", icon_name)
        if suffix and not os.path.exists(icon_path):
            fallback_name = f"{base_icon}.png"
            icon_path = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{fallback_name}"
            if not os.path.exists(icon_path):
                icon_path = os.path.join(
                    os.path.dirname(__file__), "skins", fallback_name)
        if os.path.exists(icon_path):
            try:
                pix = loadPNG(icon_path)
                if pix:
                    self["play_pause_icon"].instance.setPixmap(pix)
            except Exception:
                pass

    def update_volume_display(self):
        if "volume_text" in self and self["volume_text"]:
            if eDVBVolumecontrol:
                try:
                    vol = eDVBVolumecontrol.getInstance().getVolume()
                    self["volume_text"].setText(f"{vol}%")
                except Exception:
                    pass

    def update_plot_info(self):
        if not hasattr(self, "event_info"):
            return
        if self.stream_type == "live":
            self["event_info"].setText("")
            return
        if getattr(self, "plot_text", None):
            set_plot_text(self["event_info"], self.plot_text)
            return

        search_title = getattr(self, "main_title", None) or getattr(
            self, "stream_title", "")
        if search_title:
            clean_name = get_clean_name(search_title)
            cache_file = os.path.join(
                storage.imovie_folder, f"{clean_name}.json")
            if os.path.exists(cache_file):
                try:
                    with open(cache_file, "r", encoding="utf-8") as f:
                        details = json.load(f)
                        plot = details.get("overview", "")
                        if plot:
                            self.plot_text = plot
                            set_plot_text(self["event_info"], self.plot_text)
                            return
                except Exception:
                    pass
        self["event_info"].setText("")

    def seek_fwd(self):
        self.do_seek(1)

    def seek_back(self):
        self.do_seek(-1)

    def do_seek(self, direction):
        if self.stream_type == "live":
            return
        service = self.session.nav.getCurrentService()
        if not service:
            return
        seekable = service.seek()
        if not seekable:
            return

        try:
            step_seconds = int(config.plugins.LukaTV.seek_step.value)
        except Exception:
            step_seconds = 60

        # Enigma2 operates on a 90kHz clock (1 second = 90000 ticks)
        pts_step = step_seconds * 90000
        seekable.seekRelative(direction, pts_step)
        if hasattr(self, "status"):
            sign = "+" if direction > 0 else "-"
            self["status"].setText(f"Seeking {sign}{step_seconds}s...")

    def seek_by_number(self, number):
        if self.stream_type == "live":
            return
        if number == 0:
            service = self.session.nav.getCurrentService()
            if service:
                seekable = service.seek()
                if seekable:
                    seekable.seekTo(0)
                    if hasattr(self, "status"):
                        self["status"].setText("Seek to 00:00:00")
                    self.show_infobar()
            return
        self.do_seek_relative(1, number * 60)

    def open_quick_seek_right(self):
        if self.stream_type == "live":
            return
        self.session.openWithCallback(
            self.on_seek_dialog_closed, LukaSeekDialog, initial_direction=1)

    def open_quick_seek_left(self):
        if self.stream_type == "live":
            return
        self.session.openWithCallback(
            self.on_seek_dialog_closed, LukaSeekDialog, initial_direction=-1)

    def on_seek_dialog_closed(self, result):
        if not result:
            return
        direction, minutes = result
        if minutes > 0:
            self.do_seek_relative(direction, minutes * 60)

    def do_seek_relative(self, direction, seconds):
        if self.stream_type == "live":
            return
        service = self.session.nav.getCurrentService()
        if not service:
            return
        seekable = service.seek()
        if not seekable:
            return

        pts_step = seconds * 90000
        seekable.seekRelative(direction, pts_step)
        dir_sign = "+" if direction > 0 else "-"
        mins = seconds // 60
        if hasattr(self, "event_info"):
            self["event_info"].setText(f"Seek {dir_sign}{mins} min")
        self.show_infobar()

    def open_seek_box(self):
        self.open_quick_seek_right()

    def seek_to_minutes(self, minutes):
        if minutes and str(minutes).isdigit():
            target_seconds = int(minutes) * 60
            target_pts = target_seconds * 90000
            service = self.session.nav.getCurrentService()
            if service:
                seekable = service.seek()
                if seekable:
                    seekable.seekTo(target_pts)
                    self.show_infobar()

    def format_pts_time(self, pts):
        secs = int(pts / 90000)
        h = secs // 3600
        m = (secs % 3600) // 60
        s = secs % 60
        if h > 0:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    def update_ui(self):
        self["time"].setText(time.strftime("%H:%M"))
        self.update_volume_display()
        service = self.session.nav.getCurrentService()
        if service:
            seek = service.seek()
            if seek:
                length = seek.getLength()
                position = seek.getPlayPosition()
                if not length[0] and not position[0]:
                    length_val = length[1]
                    pos_val = position[1]
                    if length_val > 0:
                        pct = int((pos_val * 100) // length_val)
                        self["progress"].setValue(pct)
                        pos_str = self.format_pts_time(pos_val)
                        dur_str = self.format_pts_time(length_val)
                        self["position"].setText(pos_str)
                        self["duration"].setText(dur_str)
                        if "current_time" in self:
                            self["current_time"].setText(pos_str)
                        if "total_time" in self:
                            self["total_time"].setText(dur_str)

                        if "knob" in self and self["knob"].instance:
                            try:
                                prog_pos = self["progress"].instance.position()
                                prog_sz = self["progress"].instance.size()
                                knob_sz = self["knob"].instance.size()
                                track_start = prog_pos.x()
                                track_y = prog_pos.y()
                                track_width = prog_sz.width()
                                track_height = prog_sz.height()
                                knob_w = knob_sz.width() or scale_coord(22)
                                knob_h = knob_sz.height() or scale_coord(22)
                                knob_half = knob_w // 2
                                knob_y = track_y + (track_height - knob_h) // 2
                            except Exception:
                                if getattr(self, "player_style", "mystreamer") == "mystreamer":
                                    track_start = scale_coord(390)
                                    track_width = scale_coord(1280)
                                    knob_half = scale_coord(11)
                                    knob_y = scale_coord(871)
                                else:
                                    track_start = scale_coord(225)
                                    track_width = scale_coord(1470)
                                    knob_half = scale_coord(11)
                                    knob_y = scale_coord(959)

                            ratio = float(
                                pos_val) / float(length_val) if length_val > 0 else 0.0
                            ratio = max(0.0, min(1.0, ratio))
                            knob_x = track_start + \
                                int(ratio * track_width) - knob_half
                            min_x = track_start - knob_half
                            max_x = track_start + track_width - knob_half
                            knob_x = max(min_x, min(max_x, knob_x))
                            self["knob"].instance.move(ePoint(knob_x, knob_y))
                            self["knob"].show()
                    else:
                        self["progress"].setValue(0)
                        self["position"].setText("Live")
                        self["duration"].setText("")
                        if "current_time" in self:
                            self["current_time"].setText("Live")
                        if "total_time" in self:
                            self["total_time"].setText("")
                        if "knob" in self and self["knob"].instance:
                            self["knob"].hide()
            self.update_stream_badges(service)

    ASPECT_MODES = [
        ("full", "Full"),
        ("stretched", "Stretched"),
        ("16:9", "16:9"),
        ("4:3", "4:3")
    ]

    def toggle_aspect_ratio(self):
        if not hasattr(self, "current_aspect_idx"):
            self.current_aspect_idx = 0
        self.current_aspect_idx = (
            self.current_aspect_idx + 1) % len(self.ASPECT_MODES)
        mode_id, mode_label = self.ASPECT_MODES[self.current_aspect_idx]
        self.apply_aspect_ratio(mode_id)
        if hasattr(self, "event_info"):
            self["event_info"].setText(f"Aspect Ratio: {mode_label}")
        self.show_infobar()

    def apply_aspect_ratio(self, mode_id):
        try:
            from enigma import eAVControl  # type: ignore
            av_ctrl = eAVControl.getInstance()
        except Exception:
            av_ctrl = None

        def write_proc(path, val):
            try:
                if os.path.exists(path):
                    with open(path, "w") as f:
                        f.write(val)
            except Exception:
                pass

        if mode_id == "full":
            write_proc("/proc/stb/video/policy", "letterbox")
            write_proc("/proc/stb/video/policy2", "letterbox")
            write_proc("/proc/stb/video/aspect", "16:9")
            if av_ctrl:
                try:
                    av_ctrl.setPolicy169("letterbox", 1)
                    av_ctrl.setPolicy43("letterbox", 1)
                except Exception:
                    pass
        elif mode_id == "stretched":
            write_proc("/proc/stb/video/policy", "scale")
            write_proc("/proc/stb/video/policy2", "scale")
            write_proc("/proc/stb/video/aspect", "16:9")
            if av_ctrl:
                try:
                    av_ctrl.setPolicy169("full", 1)
                    av_ctrl.setPolicy43("full", 1)
                except Exception:
                    pass
        elif mode_id == "16:9":
            write_proc("/proc/stb/video/aspect", "16:9")
            if av_ctrl:
                try:
                    av_ctrl.setAspectRatio(2)  # 2 = 16:9
                except Exception:
                    pass
        elif mode_id == "4:3":
            write_proc("/proc/stb/video/aspect", "4:3")
            if av_ctrl:
                try:
                    av_ctrl.setAspectRatio(1)  # 1 = 4:3
                except Exception:
                    pass

    def handle_info_key(self):
        if not self.infobar_visible:
            self.show_infobar()
        else:
            self.show_stream_info()

    def update_stream_badges(self, service):
        if not service:
            return
        info = service.info() if hasattr(service, "info") else None

        width = -1
        height = -1
        framerate = -1
        progressive = ""
        v_type = -1

        if info:
            # 1. Try sVideoInfo string format (standard in OpenATV: "width|height|fps|prog|...")
            try:
                v_info_str = info.getInfoString(iServiceInformation.sVideoInfo)
                if v_info_str:
                    parts = [int(x) for x in v_info_str.split("|")]
                    if len(parts) >= 2 and parts[0] > 0 and parts[1] > 0:
                        width = parts[0]
                        height = parts[1]
                    if len(parts) >= 3 and parts[2] > 0:
                        framerate = parts[2]
                    if len(parts) >= 4 and parts[3] in (0, 1):
                        progressive = "p" if parts[3] == 1 else "i"
            except Exception:
                pass

            # 2. Try direct sVideoWidth / sVideoHeight
            if width <= 0 or height <= 0:
                try:
                    w = info.getInfo(iServiceInformation.sVideoWidth)
                    h = info.getInfo(iServiceInformation.sVideoHeight)
                    if w > 0:
                        width = w
                    if h > 0:
                        height = h
                except Exception:
                    pass

            if framerate <= 0:
                try:
                    framerate = info.getInfo(iServiceInformation.sFrameRate)
                except Exception:
                    pass

            if not progressive:
                try:
                    prog_val = info.getInfo(iServiceInformation.sProgressive)
                    if prog_val in (0, 1):
                        progressive = "p" if prog_val == 1 else "i"
                except Exception:
                    pass

            try:
                v_type = info.getInfo(iServiceInformation.sVideoType)
            except Exception:
                v_type = -1

        # 3. Hardware decoder query via eAVControl
        if width <= 0 or height <= 0 or framerate <= 0:
            try:
                from enigma import eAVControl  # type: ignore
                av = eAVControl.getInstance()
                if av:
                    if width <= 0:
                        w = av.getResolutionX(0)
                        if w > 0:
                            width = w
                    if height <= 0:
                        h = av.getResolutionY(0)
                        if h > 0:
                            height = h
                    if framerate <= 0:
                        fr = av.getFrameRate(0)
                        if fr > 0:
                            framerate = fr
                    if not progressive:
                        pr = av.getProgressive()
                        if pr in (0, 1, True, False):
                            progressive = "p" if pr in (1, True) else "i"
            except Exception:
                pass

        # 4. Linux proc fallback (/proc/stb/vmpeg/0/xres, yres)
        if width <= 0:
            try:
                if os.path.exists("/proc/stb/vmpeg/0/xres"):
                    with open("/proc/stb/vmpeg/0/xres", "r") as f:
                        val = f.read().strip()
                        if val.isdigit():
                            width = int(val, 16) if val.startswith(
                                "0x") else int(val)
                if os.path.exists("/proc/stb/vmpeg/0/yres"):
                    with open("/proc/stb/vmpeg/0/yres", "r") as f:
                        val = f.read().strip()
                        if val.isdigit():
                            height = int(val, 16) if val.startswith(
                                "0x") else int(val)
            except Exception:
                pass

        if not progressive:
            progressive = "p"

        # Stream title analysis fallback for stream type/quality if resolution is delayed
        title_lower = (getattr(self, "stream_title", "") +
                       " " + getattr(self, "stream_url", "")).lower()

        # Quality & Resolution
        if width >= 3800 or height >= 2100 or "4k" in title_lower or "uhd" in title_lower:
            quality = "4K"
            res_str = f"{width}x{height}{progressive}" if width > 0 else "3840x2160p"
        elif width >= 1900 or height >= 1000 or "fhd" in title_lower or "1080" in title_lower:
            quality = "FHD"
            res_str = f"{width}x{height}{progressive}" if width > 0 else "1920x1080p"
        elif width >= 1200 or height >= 700 or "hd" in title_lower or "720" in title_lower:
            quality = "HD"
            res_str = f"{width}x{height}{progressive}" if width > 0 else "1280x720p"
        elif width > 0:
            quality = "SD"
            res_str = f"{width}x{height}{progressive}"
        else:
            quality = "FHD"
            res_str = "1080p"

        # Video Codec
        vcodec = codec_data.get(v_type, "") if v_type != -1 else ""
        if "H.265" in vcodec or "HEVC" in vcodec or "hevc" in title_lower or "h265" in title_lower or "h.265" in title_lower:
            v_short = "HEVC"
        elif "H.264" in vcodec or "AVC" in vcodec or "h264" in title_lower or "h.264" in title_lower or "avc" in title_lower:
            v_short = "H.264"
        elif "MPEG2" in vcodec:
            v_short = "MPEG-2"
        elif "VP9" in vcodec:
            v_short = "VP9"
        elif vcodec and vcodec != "N/A":
            v_short = vcodec.replace("/", " ")
        else:
            v_short = "H.264"

        # Audio Codec & Dolby
        acodec = ""
        is_dolby = False
        if hasattr(service, "audioTracks"):
            try:
                audio = service.audioTracks()
                if audio and audio.getCurrentTrack() > -1:
                    track = audio.getTrackInfo(audio.getCurrentTrack())
                    if track:
                        acodec_raw = track.getDescription() or ""
                        lower_a = acodec_raw.lower()
                        if any(k in lower_a for k in ("dolby", "ac3", "ac-3", "eac3", "e-ac-3", "dd+", "atmos", "dts")):
                            is_dolby = True
                        if "eac3" in lower_a or "dd+" in lower_a or "e-ac-3" in lower_a:
                            acodec = "E-AC3"
                        elif "ac3" in lower_a or "ac-3" in lower_a or "dolby" in lower_a:
                            acodec = "AC3"
                        elif "aac" in lower_a:
                            acodec = "AAC"
                        elif "mp3" in lower_a:
                            acodec = "MP3"
                        elif "dts" in lower_a:
                            acodec = "DTS"
                        elif "flac" in lower_a:
                            acodec = "FLAC"
                        elif acodec_raw:
                            acodec = acodec_raw[:7].strip()
            except Exception:
                pass

        if not acodec:
            if "ac3" in title_lower or "dolby" in title_lower or "5.1" in title_lower:
                acodec = "AC3"
                is_dolby = True
            else:
                acodec = "AAC"

        # Frame rate
        if framerate > 0:
            fps_val = framerate / \
                1000.0 if framerate > 1000 else float(framerate)
            if fps_val.is_integer():
                fps_str = f"{int(fps_val)} fps"
            else:
                fps_str = f"{fps_val:.1f} fps"
        elif "60fps" in title_lower or "60 fps" in title_lower:
            fps_str = "60 fps"
        elif "50fps" in title_lower or "50 fps" in title_lower:
            fps_str = "50 fps"
        else:
            fps_str = "50 fps"

        # Protocol, Subtitle & Favorite indicators
        proto_str = detect_stream_format(self.stream_url)
        has_sub = bool(getattr(self, "srt_cues", None))
        if not has_sub and service:
            try:
                sub_if = service.subtitle()
                if sub_if and sub_if.getSubtitleList():
                    has_sub = True
            except Exception:
                pass
        fav_str = ""
        try:
            if "badge_fav" in self and self["badge_fav"]:
                fav_str = self["badge_fav"].getText()
        except Exception:
            pass

        # Determine Netflix style text line (e.g. FHD  •  1920x1080p  •  24 fps  •  H.264  •  AC3  •  HLS  •  Dolby)
        netflix_parts = [quality, res_str, fps_str, v_short, acodec]
        if is_dolby:
            netflix_parts.append("Dolby")
        if proto_str:
            netflix_parts.append(proto_str)
        if has_sub:
            netflix_parts.append("SUB")
        if fav_str:
            netflix_parts.append(fav_str)
        netflix_line = "  •  ".join([p for p in netflix_parts if p])

        try:
            from Components.config import config
            info_style = config.plugins.LukaTV.media_info_style.value
        except Exception:
            info_style = "netflix"

        if info_style == "netflix":
            if "media_info_line" in self and self["media_info_line"]:
                self["media_info_line"].setText(netflix_line)
                self["media_info_line"].show()
            for b in ("badge_quality", "badge_res", "badge_vcodec", "badge_acodec", "badge_dolby", "badge_fps", "badge_proto", "badge_sub"):
                if b in self and self[b]:
                    self[b].setText("")
                    self[b].hide()
            if "badge_fav" in self and self["badge_fav"]:
                self["badge_fav"].hide()
        elif info_style == "badges":
            if "media_info_line" in self and self["media_info_line"]:
                self["media_info_line"].hide()
            if "badge_quality" in self and self["badge_quality"]:
                self["badge_quality"].setText(quality)
                self["badge_quality"].show()
            if "badge_res" in self and self["badge_res"]:
                self["badge_res"].setText(res_str)
                self["badge_res"].show()
            if "badge_vcodec" in self and self["badge_vcodec"]:
                self["badge_vcodec"].setText(v_short)
                self["badge_vcodec"].show()
            if "badge_acodec" in self and self["badge_acodec"]:
                self["badge_acodec"].setText(acodec)
                self["badge_acodec"].show()
            if "badge_dolby" in self and self["badge_dolby"]:
                self["badge_dolby"].setText("DOLBY" if is_dolby else "STEREO")
                self["badge_dolby"].show()
            if "badge_fps" in self and self["badge_fps"]:
                self["badge_fps"].setText(fps_str)
                self["badge_fps"].show()
            if "badge_proto" in self and self["badge_proto"]:
                self["badge_proto"].setText(proto_str)
                self["badge_proto"].show()
            if "badge_sub" in self and self["badge_sub"]:
                self["badge_sub"].setText("SUB" if has_sub else "")
                self["badge_sub"].show() if has_sub else self["badge_sub"].hide()
            self.update_player_fav_badge()
        else:  # "hide"
            if "media_info_line" in self and self["media_info_line"]:
                self["media_info_line"].hide()
            for b in ("badge_quality", "badge_res", "badge_vcodec", "badge_acodec", "badge_dolby", "badge_fps", "badge_proto", "badge_sub", "badge_fav"):
                if b in self and self[b]:
                    self[b].setText("")
                    self[b].hide()

    def show_stream_info(self):
        info_text = f"Title: {self.stream_title}\nType: {self.stream_type.upper()}\nStream ID: {self.stream_id}\nURL: {self.stream_url}"
        self.session.open(MessageBox, info_text, MessageBox.TYPE_INFO)

    def toggle_pause(self):
        if self.is_paused:
            self.unpause_stream()
        else:
            self.pause_stream()

    def pause_stream(self):
        service = self.session.nav.getCurrentService()
        if service:
            pauseable = service.pause()
            if pauseable and not self.is_paused:
                pauseable.pause()
                self.is_paused = True
                if hasattr(self, "status"):
                    self["status"].setText("Paused")
                self.update_play_pause_icon()
                self.show_infobar()

    def unpause_stream(self):
        service = self.session.nav.getCurrentService()
        if service:
            pauseable = service.pause()
            if pauseable and self.is_paused:
                pauseable.unpause()
                self.is_paused = False
                if hasattr(self, "status"):
                    self["status"].setText(
                        "Live Stream" if self.stream_type == "live" else "Playing")
                self.update_plot_info()
                self.update_play_pause_icon()
                self.show_infobar()

    def handle_up_key(self):
        if self.stream_type == "live" and self.playlist and len(self.playlist) > 1:
            self.open_channel_list(direction=-1)
        else:
            self.toggle_infobar()

    def handle_down_key(self):
        if self.stream_type == "live" and self.playlist and len(self.playlist) > 1:
            self.open_channel_list(direction=1)
        else:
            self.toggle_infobar()

    def open_channel_list(self, direction=0):
        target_idx = self.current_index + direction
        if target_idx < 0:
            target_idx = len(self.playlist) - 1
        elif target_idx >= len(self.playlist):
            target_idx = 0

        self.session.openWithCallback(
            self.on_channel_list_closed,
            LukaLiveChannelListScreen,
            self.playlist,
            current_index=self.current_index,
            initial_index=target_idx
        )

    def on_channel_list_closed(self, new_index=None):
        if new_index is not None and 0 <= new_index < len(self.playlist):
            if new_index != self.current_index:
                self.current_index = new_index
                self.play_current_index()

    def next_stream(self):
        if not self.playlist:
            return
        self.current_index += 1
        if self.current_index >= len(self.playlist):
            self.current_index = 0
        self.queue_zap()

    def prev_stream(self):
        if not self.playlist:
            return
        self.current_index -= 1
        if self.current_index < 0:
            self.current_index = len(self.playlist) - 1
        self.queue_zap()

    def queue_zap(self):
        self.is_zapping = True
        # 1. Stop current stream instantly to free the connection
        self.session.nav.stopService()
        self._clear_media_logo()
        self.current_epg_now = ""
        self.current_epg_next = ""
        if hasattr(self, "epg_now"):
            self["epg_now"].setText("")
        if hasattr(self, "epg_next"):
            self["epg_next"].setText("")

        item_data = self.playlist[self.current_index]
        raw_name = item_data.get("name", "Unknown") if isinstance(item_data, dict) else str(item_data)
        if self.stream_type == "series":
            self.stream_title = clean_series_title_and_info(raw_name).get("clean_title", raw_name)
        else:
            self.stream_title = raw_name

        if hasattr(self, "title"):
            self["title"].setText(f"Loading: {self.stream_title}...")

        # 2. Wait 1200ms before hitting the server! Resets if user zaps again.
        self.zap_timer.start(1200, True)

    def do_play_current_index(self):
        self.is_zapping = False
        self.play_current_index()

    def play_current_index(self):
        if self.stream_type != "live" and getattr(self, "stream_id", None) != "trailer":
            setResumePoint(self.session)

        self.session.nav.stopService()
        self._clear_media_logo()

        if not self.playlist:
            return
        item_data = self.playlist[self.current_index]
        if isinstance(item_data, dict):
            raw_title = item_data.get("name", "Unknown")
            if self.stream_type == "series":
                s_info = clean_series_title_and_info(raw_title)
                self.stream_title = s_info.get("clean_title", raw_title)
                if hasattr(self, "series_lang"):
                    self["series_lang"].setText(s_info.get("lang", ""))
                if hasattr(self, "series_season"):
                    self["series_season"].setText(s_info.get("season_str", ""))
                if hasattr(self, "series_episode"):
                    self["series_episode"].setText(s_info.get("episode_str", ""))
            else:
                self.stream_title = raw_title
            self.stream_id = item_data.get("stream_id", "unknown")
            self.picon_url = item_data.get(
                "poster", "") or item_data.get("stream_icon", "")
            self.plot_text = item_data.get("plot") or item_data.get(
                "overview") or item_data.get("description") or ""
            if self.stream_type == "series":
                self.main_title = item_data.get("series_name") or getattr(
                    self, "main_title", None) or self.stream_title
            else:
                self.main_title = item_data.get("name") or self.stream_title
        elif isinstance(item_data, (list, tuple)) and len(item_data) > 0:
            self.stream_title = str(item_data[0])
            self.main_title = self.stream_title
            self.stream_id = "unknown"
            self.picon_url = ""
            self.plot_text = ""
        else:
            self.stream_title = str(item_data)
            self.main_title = self.stream_title
            self.stream_id = "unknown"
            self.picon_url = ""
            self.plot_text = ""

        play_url = item_data.get("real_url") or item_data.get(
            "url") if isinstance(item_data, dict) else None

        if play_url and play_url.startswith(("stalker://", "series://", "cat://")):
            play_url = None

        cmd_or_id = (item_data.get("cmd") or item_data.get(
            "stream_id")) if isinstance(item_data, dict) else None

        if not play_url and cmd_or_id and getattr(self, "api_client", None):
            if hasattr(self, "event_info"):
                self["event_info"].setText("Generating stream link...")
            play_url = self.api_client.create_link(
                cmd_or_id, is_live=(self.stream_type == "live"))

        if play_url and "stream=&" in play_url and isinstance(item_data, dict):
            play_url = play_url.replace(
                "stream=&", f"stream={item_data.get('stream_id')}&")

        if not play_url:
            if hasattr(self, "event_info"):
                self["event_info"].setText("Error: URL failed to generate.")
            return

        self.stream_url = play_url
        if hasattr(self, "title"):
            self["title"].setText(self.stream_title)

        self.restart_timer.start(300, True)

    def start_playback(self):
        from .asset_generator import get_default_card_path
        fallback_path = get_default_card_path()

        if self.picon_url:
            cached_path = ""
            for cand in (getattr(self, "main_title", ""), getattr(self, "stream_title", ""), str(self.stream_id)):
                if not cand:
                    continue
                try:
                    cp = get_image_path(self.picon_url, cand, "poster")
                    if cp and os.path.exists(cp) and os.path.getsize(cp) > 100:
                        cached_path = cp
                        break
                except Exception:
                    pass
            if cached_path:
                self.show_picon(cached_path)
            else:
                if self.stream_type != "live" and fallback_path and os.path.exists(fallback_path):
                    self.show_picon(fallback_path)
                elif hasattr(self, "picon"):
                    self["picon"].hide()
                cache_name = getattr(self, "main_title", "") or getattr(self, "stream_title", "") or str(self.stream_id)
                local_path = get_image_path(self.picon_url, cache_name, "poster")
                download_image(self.picon_url, cache_name,
                               self.show_picon, "poster", local_path)
        else:
            if self.stream_type != "live" and fallback_path and os.path.exists(fallback_path):
                self.show_picon(fallback_path)
            elif hasattr(self, "picon"):
                self["picon"].hide()

        self.update_plot_info()

        self.current_epg_now = ""
        self.current_epg_next = ""
        if hasattr(self, "epg_now"):
            self["epg_now"].setText("")
        if hasattr(self, "epg_next"):
            self["epg_next"].setText("")

        if self.stream_type == "live" and config.plugins.LukaTV.epg_enabled.value and getattr(self, "api_client", None):
            threading.Thread(target=self._fetch_epg_thread).start()
        elif self.stream_type != "live":
            self.setup_media_logo()

        self.update_ui()
        self.hide_timer.start(8000, True)

        if self.stream_type == "live":
            service_type = config.plugins.LukaTV.player_live.value
        elif self.stream_type == "series":
            service_type = config.plugins.LukaTV.player_series.value
        else:
            service_type = config.plugins.LukaTV.player_vod.value

        from .user_agents import get_global_user_agent
        final_ua = getattr(self, "user_agent", None) or get_global_user_agent()

        safe_url = self.stream_url.replace(':', '%3a').replace(' ', '%20')

        if final_ua:
            encoded_ua = final_ua.replace(':', '%3a').replace(
                ' ', '%20').strip()  # .strip() removes that dangerous \n!
            safe_url = f"{safe_url}#User-Agent={encoded_ua}"

        if getattr(self, "stream_id", None) != "trailer" and hasattr(self, "api_client") and self.api_client and hasattr(self.api_client, "host") and hasattr(self.api_client, "mac"):
            referer = f"{self.api_client.host.rstrip('/')}/c/"
            encoded_ref = referer.replace(':', '%3a').replace(' ', '%20').strip()
            sep = "&" if "#" in safe_url else "#"
            safe_url = f"{safe_url}{sep}Referer={encoded_ref}"

        sref = eServiceReference(
            f"{service_type}:0:1:0:0:0:0:0:0:0:{safe_url}")
        sref.setName(self.stream_title)

        self.session.nav.stopService()
        self.session.nav.playService(sref)

        if self.stream_type != "live" and getattr(self, "stream_id", None) != "trailer":
            # Check the flag to play from 00:00:00 instead of resuming
            if getattr(self, "play_from_zero", False):
                self.play_from_zero = False
            else:
                self.resume_timer.start(100, True)

    def _fetch_epg_thread(self):
        if hasattr(self.api_client, "get_short_epg"):
            epg_data = self.api_client.get_short_epg(self.stream_id)
            reactor.callFromThread(self._update_epg_ui, epg_data)

    def check_resume_point(self):
        if self.stream_type == "live":
            return
        try:
            resume_pts = getResumePoint(self.session)
            if resume_pts and resume_pts > 0:
                self.saved_resume_pts = resume_pts
                from Screens.MessageBox import MessageBox
                self.session.openWithCallback(
                    self.resume_callback, MessageBox, "Do you want to resume playback?", MessageBox.TYPE_YESNO, timeout=10)
        except Exception as e:
            print("[LukaTV] Resume check error:", e)

    def resume_callback(self, answer):
        service = self.session.nav.getCurrentService()
        seekable = service.seek() if service else None
        if not seekable:
            return

        if answer:
            # Re-affirm the resume point natively
            if hasattr(self, "saved_resume_pts"):
                seekable.seekTo(self.saved_resume_pts)
        else:
            # FIX: Force the video back to 00:00:00 to override Enigma2's silent auto-resume!
            seekable.seekTo(0)

            # Reset internal SRT tracking if SubDL is active
            if getattr(self, "external_sub_path", None):
                self.srt_index = 0
                if getattr(self, "sub_overlay", None):
                    self.sub_overlay["subtitles"].setText("")
                    self.sub_overlay.hide()

    def _update_epg_ui(self, epg_data):
        if epg_data and len(epg_data) > 0:
            self.current_epg_now = epg_data[0]
            self["epg_now"].setText(epg_data[0])
            if len(epg_data) > 1:
                self.current_epg_next = epg_data[1]
                self["epg_next"].setText(epg_data[1])
            if self.stream_type == "live":
                self.setup_media_logo()
        elif self.stream_type == "live":
            self._clear_media_logo()

    def show_picon(self, local_path):
        if os.path.exists(local_path):
            if "mini_poster" in self and self["mini_poster"].instance:
                sz = self["mini_poster"].instance.size()
                pw = sz.width() or scale_coord(190)
                ph = sz.height() or scale_coord(285)
            elif "picon" in self and self["picon"].instance:
                sz = self["picon"].instance.size()
                pw = sz.width() or scale_coord(180)
                ph = sz.height() or scale_coord(270)
            elif getattr(self, "player_style", "mystreamer") == "mystreamer":
                pw, ph = scale_coord(190), scale_coord(285)
            elif self.stream_type == "live":
                pw, ph = scale_coord(140), scale_coord(95)
            else:
                pw, ph = scale_coord(180), scale_coord(270)
            self.picload.setPara((pw, ph, 1, 1, False, 1, "#00000000"))
            self.picload.startDecode(local_path)

    def paint_picon_cb(self, picInfo=None):
        ptr = self.picload.getData()
        if ptr:
            if "picon" in self and self["picon"].instance:
                self["picon"].instance.setPixmap(ptr)
                if hasattr(self["picon"].instance, "setScale"):
                    self["picon"].instance.setScale(1)
                self["picon"].show()
            if "mini_poster" in self and self["mini_poster"].instance:
                self["mini_poster"].instance.setPixmap(ptr)
                if hasattr(self["mini_poster"].instance, "setScale"):
                    self["mini_poster"].instance.setScale(1)
                self["mini_poster"].show()

    def _clear_media_logo(self):
        self.logo_pixmap_ptr = None
        if getattr(self, "logo_dialog", None) and "logo" in self.logo_dialog:
            self.logo_dialog["logo"].hide()
            self.logo_dialog.hide()
        if hasattr(self, "media_logo"):
            self["media_logo"].hide()

    def _extract_event_title(self, epg_text):
        if not epg_text:
            return ""
        text = str(epg_text).strip()
        # Remove NOW: or Now: prefix if present
        text = re.sub(r'^NOW\s*:\s*', '', text, flags=re.IGNORECASE)
        # Strip time range prefix: "14:00 - 15:30 Title" or "(14:00 - 15:30) Title"
        text = re.sub(
            r'^\s*\(?\d{1,2}:\d{2}(?::\d{2})?\s*[-–—/]\s*\d{1,2}:\d{2}(?::\d{2})?\)?\s*[-–—:]?\s*',
            '',
            text
        )
        # Strip single time prefix: "14:00 Title" or "[14:00] Title"
        text = re.sub(
            r'^\s*[\[\(]?\d{1,2}:\d{2}(?::\d{2})?[\]\)]?\s*[-–—:]?\s*',
            '',
            text
        )
        return text.strip()

    def setup_media_logo(self):
        try:
            pos_cfg = config.plugins.LukaTV.player_logo.value
        except Exception:
            pos_cfg = "disable"

        if pos_cfg == "disable":
            self._clear_media_logo()
            return

        if not getattr(self, "logo_dialog", None):
            try:
                self.logo_dialog = self.session.instantiateDialog(
                    LukaLogoDialog, pos=pos_cfg)
            except Exception as e:
                print("[LukaTV Logo] Failed to instantiate LukaLogoDialog:", e)
                self.logo_dialog = None

        if hasattr(self, "media_logo") and self["media_logo"].instance:
            if pos_cfg == "top_left":
                self["media_logo"].instance.move(ePoint(80, 40))
            else:
                self["media_logo"].instance.move(ePoint(1500, 40))

        self.sync_logo_visibility()
        threading.Thread(target=self._logo_fetch_thread).start()

    def _logo_fetch_thread(self):
        if self.stream_type == "live":
            epg_text = getattr(self, "current_epg_now", "") or (
                self["epg_now"].getText() if hasattr(self, "epg_now") else ""
            )
            if not epg_text:
                # EPG not present: do NOT search for channel name.
                reactor.callFromThread(self._clear_media_logo)
                return

            event_title = self._extract_event_title(epg_text)
            if not event_title:
                reactor.callFromThread(self._clear_media_logo)
                return

            search_title = event_title
        elif self.stream_type == "series":
            search_title = getattr(self, "main_title", None) or getattr(
                self, "stream_title", "")
        else:
            search_title = getattr(self, "stream_title", "")

        if not search_title:
            if self.stream_type == "live":
                reactor.callFromThread(self._clear_media_logo)
            return

        s_info = clean_series_title_and_info(search_title)
        cand_clean = s_info.get("series_name") or s_info.get("clean_title") or search_title
        clean_name, year = get_clean_title_and_year(cand_clean)
        clean_name = clean_name.replace(".", " ").strip()
        if not clean_name:
            if self.stream_type == "live":
                reactor.callFromThread(self._clear_media_logo)
            return

        file_slug = get_clean_name(clean_name).replace(" ", "_")
        logo_file = os.path.join(storage.logo_folder, f"{file_slug}.png")
        if os.path.exists(logo_file):
            reactor.callFromThread(self.display_logo, logo_file)
            return

        try:
            from .utils import read_tmdb_api_key
            tmdb_key = read_tmdb_api_key()

            try:
                tmdb_lang = config.plugins.LukaTV.tmdb_language.value
            except Exception:
                tmdb_lang = "en-US"

            if self.stream_type == "series":
                search_types = ["tv"]
            elif self.stream_type == "live":
                if s_info.get("season_num") is not None:
                    search_types = ["tv", "movie"]
                else:
                    search_types = ["movie", "tv"]
            else:
                search_types = ["movie"]

            from .user_agents import get_global_user_agent
            ua_str = get_global_user_agent()

            data = None
            matched_type = "movie"
            for stype in search_types:
                year_param = f"&year={year}" if (year and stype == "movie") else ""
                url = f"https://api.themoviedb.org/3/search/{stype}?api_key={tmdb_key}&query={urllib.parse.quote(clean_name)}&language={tmdb_lang}{year_param}"
                req = urllib.request.Request(url, headers={"User-Agent": ua_str})
                try:
                    res = urllib.request.urlopen(req, timeout=4).read()
                    res_json = json.loads(res.decode("utf-8"))
                    if res_json.get("results"):
                        data = res_json
                        matched_type = stype
                        break
                except Exception:
                    pass

                # If no results and year was queried, try without year constraint
                if not data and year and stype == "movie":
                    url_no_yr = f"https://api.themoviedb.org/3/search/{stype}?api_key={tmdb_key}&query={urllib.parse.quote(clean_name)}&language={tmdb_lang}"
                    req = urllib.request.Request(url_no_yr, headers={"User-Agent": ua_str})
                    try:
                        res = urllib.request.urlopen(req, timeout=4).read()
                        res_json = json.loads(res.decode("utf-8"))
                        if res_json.get("results"):
                            data = res_json
                            matched_type = stype
                            break
                    except Exception:
                        pass

            # Fallback: simplified title before colons or dashes
            if not data:
                simplified = re.split(r'[:\-&–—]', clean_name)[0].strip()
                if simplified and len(simplified) >= 3 and simplified.lower() != clean_name.lower():
                    for stype in search_types:
                        url_simp = f"https://api.themoviedb.org/3/search/{stype}?api_key={tmdb_key}&query={urllib.parse.quote(simplified)}&language={tmdb_lang}"
                        req = urllib.request.Request(url_simp, headers={"User-Agent": ua_str})
                        try:
                            res = urllib.request.urlopen(req, timeout=4).read()
                            res_json = json.loads(res.decode("utf-8"))
                            if res_json.get("results"):
                                data = res_json
                                matched_type = stype
                                break
                        except Exception:
                            pass

            if not data or not data.get("results"):
                if self.stream_type == "live":
                    reactor.callFromThread(self._clear_media_logo)
                return

            item_id = data["results"][0].get("id")
            if not item_id:
                return

            img_url = f"https://api.themoviedb.org/3/{matched_type}/{item_id}/images?api_key={tmdb_key}"
            req_img = urllib.request.Request(
                img_url, headers={"User-Agent": ua_str})
            res_img = urllib.request.urlopen(req_img, timeout=4).read()
            img_data = json.loads(res_img.decode("utf-8"))

            logos = img_data.get("logos", [])
            if not logos:
                if self.stream_type == "live":
                    reactor.callFromThread(self._clear_media_logo)
                return

            lang_code = tmdb_lang.split("-")[0]
            matched = [lg for lg in logos if lg.get("iso_639_1") == lang_code]
            if not matched:
                matched = [lg for lg in logos if lg.get("iso_639_1") == "en"]
            selected_logo = matched[0] if matched else logos[0]
            file_path = selected_logo.get("file_path")
            if not file_path:
                return

            download_url = f"https://image.tmdb.org/t/p/w500{file_path}"
            dl_req = urllib.request.Request(
                download_url, headers={"User-Agent": ua_str})
            with urllib.request.urlopen(dl_req, timeout=5) as response, open(logo_file, "wb") as out_f:
                out_f.write(response.read())

            if os.path.exists(logo_file):
                reactor.callFromThread(self.display_logo, logo_file)
        except Exception as e:
            print("[LukaTV Logo] Error fetching TMDB logo:", e)
            if self.stream_type == "live":
                reactor.callFromThread(self._clear_media_logo)

    def display_logo(self, local_path):
        if not os.path.exists(local_path):
            return
        if not getattr(self, "logo_dialog", None) and not hasattr(self, "media_logo"):
            return

        ptr = None
        try:
            ptr = loadPNG(local_path)
        except Exception as e:
            print("[LukaTV Logo] loadPNG error:", e)
            ptr = None

        if ptr:
            self._apply_logo_pixmap(ptr)
        else:
            self.logo_picload.setPara(
                (scale_coord(360), scale_coord(160), 1, 1, False, 1, "#00000000"))
            self.logo_picload.startDecode(local_path)

    def _apply_logo_pixmap(self, ptr):
        self.logo_pixmap_ptr = ptr
        if getattr(self, "logo_dialog", None) and "logo" in self.logo_dialog:
            self.logo_dialog["logo"].instance.setPixmap(ptr)
            self.logo_dialog["logo"].show()
        if hasattr(self, "media_logo") and self["media_logo"].instance:
            self["media_logo"].instance.setPixmap(ptr)
            self["media_logo"].show()
        self.sync_logo_visibility()

    def paint_logo_cb(self, picInfo=None):
        ptr = self.logo_picload.getData()
        if ptr:
            self._apply_logo_pixmap(ptr)

    def sync_logo_visibility(self):
        try:
            pos_cfg = config.plugins.LukaTV.player_logo.value
        except Exception:
            pos_cfg = "disable"

        if pos_cfg == "disable":
            if getattr(self, "logo_dialog", None):
                self.logo_dialog.hide()
            if hasattr(self, "media_logo"):
                self["media_logo"].hide()
            return

        try:
            mode_cfg = config.plugins.LukaTV.player_logo_mode.value
        except Exception:
            mode_cfg = "permanent"

        should_show = False
        if mode_cfg == "permanent":
            should_show = True
        elif mode_cfg == "with_infobar":
            should_show = bool(self.infobar_visible)
        elif mode_cfg == "without_infobar":
            should_show = not bool(self.infobar_visible)

        has_logo = getattr(self, "logo_pixmap_ptr", None) is not None

        if getattr(self, "logo_dialog", None):
            if should_show and has_logo:
                self.logo_dialog.show()
            else:
                self.logo_dialog.hide()

        if hasattr(self, "media_logo"):
            if should_show and has_logo and mode_cfg in ("permanent", "with_infobar"):
                self["media_logo"].show()
            else:
                self["media_logo"].hide()

    def toggle_infobar(self):
        if self.infobar_visible:
            self.hide_infobar()
        else:
            self.show_infobar()

    def show_infobar(self):
        self.hide_timer.stop()
        self.infobar_visible = True
        self.update_volume_display()
        self.show()
        self.sync_logo_visibility()
        self.hide_timer.start(8000, True)

    def hide_infobar(self):
        self.hide_timer.stop()
        self.infobar_visible = False
        self.hide()
        self.sync_logo_visibility()

    def subtitleSelection(self):
        self.open_subtitle_menu()

    def getCurrentServiceSubtitle(self):
        service = self.session.nav.getCurrentService()
        return service and service.subtitle()

    def open_subtitle_menu(self):
        from Screens.ChoiceBox import ChoiceBox

        list_options = []
        list_options.append(("None", "disable"))

        service = self.session.nav.getCurrentService()
        subtitle = service and service.subtitle()
        subs = subtitle and subtitle.getSubtitleList()

        # Embedded Tracks Mapping
        if subs and len(subs) > 0:
            for idx, track in enumerate(subs):
                lang = f"Track {idx + 1}"
                try:
                    if len(track) > 4 and track[4]:
                        lang = track[4]
                    elif len(track) > 2 and track[2]:
                        lang = track[2]
                except Exception:
                    pass
                list_options.append((f"Embedded: {lang}", ("embedded", idx)))
        else:
            list_options.append(("No embedded subtitle tracks (0)", "none"))

        # Internal SubDL Implementation
        try:
            subdl_on = config.plugins.LukaTV.subdl_enabled.value
        except Exception:
            subdl_on = True

        if subdl_on:
            list_options.append(("Download subtitles (SubDL)", "subdl"))

        # Native Engine Fallback
        list_options.append(("Select local SRT file", "local_srt"))
        list_options.append(("Subtitle Settings", "settings"))
        list_options.append(("enigma2 subtitle menu", "e2_menu"))

        self.session.openWithCallback(
            self.subtitle_choice_made, ChoiceBox, title="Select subtitle track", list=list_options)

    def subtitle_choice_made(self, choice):
        if not choice:
            return
        action = choice[1]

        service = self.session.nav.getCurrentService()
        subtitle = service and service.subtitle()

        if action == "disable":
            if subtitle:
                if getattr(self, "subtitle_window", None):
                    try:
                        subtitle.disableSubtitles(
                            self.subtitle_window.instance)
                        self.subtitle_window.hide()
                    except Exception:
                        pass
                try:
                    subtitle.disableSubtitles(self.instance)
                except Exception:
                    pass
            self.external_sub_path = None
            self.srt_cues = []
            if getattr(self, "sub_overlay", None):
                self.sub_overlay["subtitles"].setText("")
                self.sub_overlay.hide()

        elif isinstance(action, tuple) and action[0] == "embedded":
            if subtitle:
                subs = subtitle.getSubtitleList()
                if subs and len(subs) > action[1]:
                    if not getattr(self, "subtitle_window", None):
                        self.subtitle_window = self.session.instantiateDialog(
                            SubtitleDisplay)
                        if not hasattr(self.subtitle_window, "shown"):
                            self.subtitle_window.shown = False
                    try:
                        subtitle.enableSubtitles(
                            self.subtitle_window.instance, subs[action[1]])
                        self.subtitle_window.show()
                    except Exception as e:
                        print(
                            "[LukaTV Subtitles] Enable embedded subtitle error:", e)

        elif action == "subdl":
            from .subtitles import LukaSubdlSearchScreen
            search_title = getattr(self, "stream_title", "Unknown")
            media_type = "movie"
            season_num = None
            episode_num = None
            series_name = None

            if self.stream_type == "live" and hasattr(self, "epg_now"):
                epg_text = self["epg_now"].getText()
                if epg_text:
                    parts = epg_text.split(" ", 2)
                    if len(parts) == 3 and "-" in parts[1]:
                        search_title = parts[2]
                    else:
                        search_title = epg_text
            elif self.stream_type == "series":
                media_type = "tv"
                item_data = {}
                if self.playlist and 0 <= self.current_index < len(self.playlist):
                    raw_item = self.playlist[self.current_index]
                    if isinstance(raw_item, dict):
                        item_data = raw_item

                raw_ep_name = item_data.get("name") or self.stream_title
                s_info = clean_series_title_and_info(raw_ep_name)

                cand_name = getattr(self, "main_title", None) or item_data.get("series_name") or s_info.get("series_name")
                if cand_name:
                    s_main = clean_series_title_and_info(cand_name)
                    series_name = s_main.get("clean_title") or cand_name
                else:
                    series_name = s_info.get("clean_title", self.stream_title)

                season_num = item_data.get("season_num") or item_data.get("season") or s_info.get("season_num")
                episode_num = item_data.get("episode_num") or item_data.get("episode") or s_info.get("episode_num")

                try:
                    if season_num is not None:
                        season_num = int(season_num)
                except Exception:
                    season_num = None
                try:
                    if episode_num is not None:
                        episode_num = int(episode_num)
                except Exception:
                    episode_num = None

                search_title = series_name or self.stream_title

            api_key = ""
            try:
                from .utils import read_subdl_api_key
                api_key = read_subdl_api_key()
            except Exception:
                pass
            if not api_key:
                try:
                    from Components.config import config
                    api_key = config.plugins.LukaTV.subdl_api_key.value.strip()
                except Exception:
                    api_key = ""

            if not api_key:
                from Screens.MessageBox import MessageBox
                self.session.open(
                    MessageBox,
                    "No SubDL API Key found!\n\n"
                    "Please insert your SubDL API key alone in:\n"
                    "1. File: lukatv_subdl_api.txt (in plugin folder)\n"
                    "OR\n"
                    "2. File: /etc/enigma2/lukatv/lukatv_subdl_api.txt\n"
                    "OR in Plugin Settings -> SubDL API Key",
                    MessageBox.TYPE_WARNING,
                    timeout=8
                )
                return

            self.session.openWithCallback(
                self.on_external_sub_downloaded,
                LukaSubdlSearchScreen,
                search_title,
                api_key,
                media_type=media_type,
                season_num=season_num,
                episode_num=episode_num,
                series_name=series_name
            )

        elif action == "e2_menu":
            # FIX: Safely import the native Subtitle Selection from AudioSelection
            try:
                from Screens.AudioSelection import SubtitleSelection
                self.session.open(SubtitleSelection, self)
            except ImportError:
                # Fallback for older Enigma2 images
                from Screens.AudioSelection import AudioSelection
                self.session.open(AudioSelection, self)

        elif action == "local_srt":
            self.session.openWithCallback(
                self.on_external_sub_downloaded, LukaLocalSubBrowser)

        elif action == "settings":
            try:
                from .plugin_settings import LukaTVSettingsScreen
                self.session.openWithCallback(
                    self.on_settings_closed, LukaTVSettingsScreen)
            except Exception as e:
                print("[LukaTV] Failed to open settings:", e)

    def open_settings(self):
        try:
            from .plugin_settings import LukaTVSettingsScreen
            self.session.openWithCallback(
                self.on_settings_closed, LukaTVSettingsScreen)
        except Exception as e:
            print("[LukaTV Player] Failed to open settings:", e)

    def open_audio_selection(self):
        try:
            self.audioSelection()
        except Exception as e:
            print("[LukaTV Player] Failed to open audio selection:", e)

    def on_settings_closed(self, *args):
        try:
            self.setup_media_logo()
        except Exception:
            pass
        self.apply_subtitle_style()
        self.show_infobar()

    def launch_subs_support_search(self):
        search_title = getattr(self, "stream_title", "Unknown")
        if self.stream_type == "live" and hasattr(self, "epg_now"):
            epg_text = self["epg_now"].getText()
            if epg_text:
                parts = epg_text.split(" ", 2)
                if len(parts) == 3 and "-" in parts[1]:
                    search_title = parts[2]
                else:
                    search_title = epg_text

        titles_to_search = [search_title]

        def on_subs_downloaded(srt_path=None):
            if srt_path:
                try:
                    from Components.config import config
                    settings = initSubsProSettings()

                    # FIX: Force a robust FPS fallback for exteplayer3 syncing!
                    fps = 25.000
                    try:
                        f = getFps(self.session)
                        if f and f > 0:
                            fps = f
                    except Exception:
                        pass

                    subsLoader = SubsLoader(
                        PARSERS, ALL_LANGUAGES_ENCODINGS + ENCODINGS[settings.encodingsGroup.getValue()])
                    subsList, subsEnc = subsLoader.load(srt_path, fps=fps)

                    if subsList:
                        subsScreen = self.session.instantiateDialog(
                            SubsScreen, settings.external)
                        subsEngine = SubsEngineDVB(
                            self.session, settings.engine, subsScreen)
                        subsEngine.setSubsList(subsList)

                        try:
                            auto_sync = config.plugins.subsSupportPro.dvb.autoSync.value
                        except Exception:
                            auto_sync = True

                        # Store the controller so we can safely close it later
                        self.subs_support_controller = self.session.openWithCallback(
                            lambda *args: self.session.deleteDialog(
                                subsScreen),
                            SubsProControllerDVB,
                            subsEngine,
                            auto_sync,
                            False,
                            None,
                            settings.external
                        )
                except Exception as e:
                    print("[LukaTV] SubsSupportPro load error:", e)

        try:
            settings = initSubsProSettings().search
            self.session.openWithCallback(
                on_subs_downloaded,
                SubsProSearch,
                E2SubsSeeker(self.session, settings),
                settings,
                None,
                titles_to_search,
                True,
                False
            )
        except Exception as e:
            print("[LukaTV] Error launching SubsSupportPro:", e)

    def time_to_ms(self, time_str):
        try:
            # Handle both commas and dots in SRT milliseconds
            time_str = time_str.replace('.', ',')
            h, m, s, ms = map(int, re.split('[:,]', time_str))
            return (h * 3600 + m * 60 + s) * 1000 + ms
        except Exception as e:
            print(f"[LukaTV SRT] Time parse error on '{time_str}': {e}")
            return 0

    def load_srt_cues(self, srt_path):
        self.srt_cues = []
        self.srt_index = 0
        print(f"[LukaTV SRT] Loading file: {srt_path}")
        try:
            # FIX: 'utf-8-sig' automatically destroys the strange \ufeff Byte Order Mark!
            with open(srt_path, 'r', encoding='utf-8-sig', errors='ignore') as f:
                content = f.read().replace('\r\n', '\n')

            # FIX: Strip invisible Right-To-Left (RTL) unicode formatting marks
            content = content.replace('\u200e', '').replace('\u200f', '').replace(
                '\u202a', '').replace('\u202b', '').replace('\u202c', '')

            blocks = re.split(r'\n\s*\n', content)
            for block in blocks:
                lines = [line.strip()
                         for line in block.strip().split('\n') if line.strip()]
                if len(lines) >= 2:
                    time_line_idx = -1
                    for i, line in enumerate(lines):
                        if '-->' in line:
                            time_line_idx = i
                            break

                    if time_line_idx != -1 and time_line_idx + 1 < len(lines):
                        time_match = re.search(
                            r'(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})', lines[time_line_idx])
                        if time_match:
                            start_ms = self.time_to_ms(time_match.group(1))
                            end_ms = self.time_to_ms(time_match.group(2))
                            text = "\n".join(lines[time_line_idx+1:])
                            text = re.sub(r'<[^>]+>', '', text)
                            self.srt_cues.append((start_ms, end_ms, text))

            print(
                f"[LukaTV SRT] Success: Parsed {len(self.srt_cues)} cues into memory.")
            return len(self.srt_cues) > 0
        except Exception as e:
            print(f"[LukaTV SRT] Fatal parse error: {e}")
            return False

    def subtitle_tick(self):
        if not self.srt_cues or getattr(self, "sub_overlay", None) is None:
            return

        try:
            service = self.session.nav.getCurrentService()
            seek = service.seek() if service else None
            pos = seek.getPlayPosition() if seek else None

            # If the decoder is busy, simply return. The continuous timer will try again in 150ms.
            if not pos or pos[0]:
                return

            current_ms = max(0, int(pos[1] or 0) // 90)
        except Exception as e:
            print(f"[LukaTV SRT] Position check error: {e}")
            return

        cues = self.srt_cues
        idx = max(0, min(self.srt_index, len(cues) - 1))

        while idx < len(cues) and cues[idx][1] < current_ms:
            idx += 1
        while idx > 0 and cues[idx-1][0] > current_ms:
            idx -= 1

        self.srt_index = idx
        text = ""

        if idx < len(cues):
            start, end, body = cues[idx]
            if start <= current_ms <= end:
                text = body

        try:
            # Only update UI when text changes to prevent OSD flickering
            if getattr(self, "last_srt_text", None) != text:
                self.last_srt_text = text
                if text:
                    if getattr(self, "sub_overlay", None):
                        self.sub_overlay["subtitles"].setText(text)
                        self.sub_overlay.show()
                else:
                    if getattr(self, "sub_overlay", None):
                        self.sub_overlay["subtitles"].setText("")
                        self.sub_overlay.hide()
        except Exception as e:
            print(f"[LukaTV SRT] Display rendering error: {e}")

    def on_external_sub_downloaded(self, srt_path=None):
        print(f"[LukaTV SRT] External subtitle downloaded: {srt_path}")
        if srt_path and os.path.exists(srt_path):
            service = self.session.nav.getCurrentService()
            subtitle = service and service.subtitle()
            if subtitle:
                if getattr(self, "subtitle_window", None):
                    try:
                        subtitle.disableSubtitles(
                            self.subtitle_window.instance)
                        self.subtitle_window.hide()
                    except Exception:
                        pass
                try:
                    subtitle.disableSubtitles(self.instance)
                except Exception:
                    pass

            if self.load_srt_cues(srt_path):
                self.external_sub_path = srt_path
                self.last_srt_text = None
                self.apply_subtitle_style()
                self.srt_timer.start(150, False)

                # FIX: Hide the infobar immediately!
                if hasattr(self, "hide_infobar"):
                    self.hide_infobar()

                if hasattr(self, "event_info"):
                    self["event_info"].setText("Subtitles Loaded!")

    def apply_subtitle_style(self):
        if not getattr(self, "sub_overlay", None):
            return
        label = self.sub_overlay["subtitles"]

        if hasattr(label, "instance") and label.instance:

            try:
                size = int(config.plugins.LukaTV.sub_size.value)
            except Exception:
                size = 42

            try:
                color = config.plugins.LukaTV.sub_color.value
            except Exception:
                color = "#FFFF00"

            try:
                bg = int(config.plugins.LukaTV.sub_bg.value)
            except Exception:
                bg = 1

            try:
                offset = int(config.plugins.LukaTV.sub_pos.value)
            except Exception:
                offset = 50

            label.instance.setFont(gFont("Regular", size))
            label.instance.setForegroundColor(parseColor(color))
            label.instance.setBackgroundColor(parseColor("#000000"))
            label.instance.setTransparent(bg)

            try:
                label.instance.setShadowColor(parseColor("#000000"))
                label.instance.setShadowOffset(ePoint(2, 2))
            except Exception:
                pass

            desktop = getDesktop(0).size()
            width = int(desktop.width() * 0.8)
            height = 180
            x = (desktop.width() - width) // 2
            y = max(50, desktop.height() - height - offset)

            label.instance.resize(eSize(width, height))
            label.instance.move(ePoint(x, y))

    def exit_player(self):
        try:
            self.srt_timer.stop()
            if getattr(self, "sub_overlay", None):
                self.sub_overlay.hide()
                if hasattr(self.session, "deleteDialog"):
                    self.session.deleteDialog(self.sub_overlay)
                self.sub_overlay = None
        except Exception:
            pass

        try:
            if getattr(self, "subtitle_window", None):
                self.subtitle_window.hide()
                if hasattr(self.session, "deleteDialog"):
                    self.session.deleteDialog(self.subtitle_window)
                self.subtitle_window = None
        except Exception:
            pass

        try:
            if getattr(self, "logo_dialog", None):
                self.logo_dialog.hide()
                if hasattr(self.session, "deleteDialog"):
                    self.session.deleteDialog(self.logo_dialog)
                self.logo_dialog = None
        except Exception:
            pass

        # Restore original aspect ratio
        try:
            from enigma import eAVControl  # type: ignore
            if hasattr(config, "av"):
                if hasattr(config.av, "policy_169"):
                    eAVControl.getInstance().setPolicy169(config.av.policy_169.value, 1)
                if hasattr(config.av, "policy_43"):
                    eAVControl.getInstance().setPolicy43(config.av.policy_43.value, 1)
                if hasattr(config.av, "aspect"):
                    eAVControl.getInstance().setAspect(config.av.aspect.value, 1)
        except Exception:
            pass

        if self.stream_type != "live" and getattr(self, "stream_id", None) != "trailer":
            from .resumepoints import setResumePoint
            setResumePoint(self.session)

        self.session.nav.stopService()

        # --- FIX: Restore the background Satellite Channel ---
        try:
            # config.tv.lastservice holds the exact reference of the last watched Live TV channel
            if config.tv.lastservice.value:
                self.session.nav.playService(
                    eServiceReference(config.tv.lastservice.value))
        except Exception as e:
            print("[LukaTV] Failed to restore satellite channel:", e)

        self.close()
