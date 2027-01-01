#!/usr/bin/python
# -*- coding: utf-8 -*-
from __future__ import absolute_import, print_function
import os

from enigma import (  # type: ignore
    RT_HALIGN_CENTER,
    RT_VALIGN_CENTER,
    eListboxPythonMultiContent,
    eTimer,
    gFont,
)
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList

try:
    from Tools.LoadPixmap import LoadPixmap
except ImportError:
    LoadPixmap = None

from . import _


def get_theme_color_hex():
    try:
        from Components.config import config
        c = (getattr(config.plugins.Luka, "ChannForegroundColorSelected", None) or getattr(config.plugins.Aglare, "ChannForegroundColorSelected", None)).value
        if c and c.startswith("#"):
            return int(c[1:], 16)
    except Exception:
        pass
    return 0xFF9800  # Default warm accent


def get_keyboard_style():
    try:
        from Components.config import config
        return config.plugins.Luka.keyboardStyle.value
    except Exception:
        return "android_3d"


def get_resolution():
    try:
        from .res_utils import get_resolution_mode
        mode = get_resolution_mode()
        if mode == "wqhd":
            return "WQHD"
        if mode == "hd":
            return "HD"
        return "FHD"
    except Exception:
        pass
    try:
        from Components.config import config
        return config.plugins.Luka.Resolution.value
    except Exception:
        return "FHD"


KEYS_NORMAL = [
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=",
    "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]",
    "a", "s", "d", "f", "g", "h", "j", "k", "l", ";", "'", "\\",
    "`", "z", "x", "c", "v", "b", "n", "m", ",", ".", "/", "@",
    "SHIFT", "SPACE", "CLEAR", "BACK", "EXIT", "OK"
]

KEYS_SHIFT = [
    "!", "@", "#", "$", "%", "^", "&", "*", "(", ")", "_", "+",
    "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "{", "}",
    "A", "S", "D", "F", "G", "H", "J", "K", "L", ":", '"', "|",
    "~", "Z", "X", "C", "V", "B", "N", "M", "<", ">", "?", "@",
    "SHIFT", "SPACE", "CLEAR", "BACK", "EXIT", "OK"
]

KEYS_ARABIC = [
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=",
    "ض", "ص", "ث", "ق", "ف", "غ", "ع", "ه", "خ", "ح", "ج", "د",
    "ش", "س", "ي", "ب", "ل", "ا", "ت", "ن", "م", "ك", "ط", "ذ",
    "ئ", "ء", "ؤ", "ر", "لا", "ى", "ة", "و", "ز", "ظ", ",", ".",
    "SHIFT", "SPACE", "CLEAR", "BACK", "EXIT", "OK"
]

KEYCAP_PIXMAPS = {}


def get_keycap_pixmap(name, resolution="FHD"):
    if not LoadPixmap:
        return None
    key = (name, resolution)
    if key in KEYCAP_PIXMAPS:
        return KEYCAP_PIXMAPS[key]

    base_dir = os.path.dirname(os.path.abspath(__file__))
    if resolution == "WQHD":
        folder = "keyboard_3d_wqhd"
    elif resolution == "HD":
        folder = "keyboard_3d_hd"
    else:
        folder = "keyboard_3d"
    path = os.path.join(base_dir, folder, name)
    if not os.path.exists(path):
        path = os.path.join(base_dir, "keyboard_3d", name)

    if os.path.exists(path):
        try:
            px = LoadPixmap(path)
            KEYCAP_PIXMAPS[key] = px
            return px
        except Exception:
            pass

    KEYCAP_PIXMAPS[key] = None
    return None


def build_kbd_row(keys_slice, row_start_idx, selected_key, theme_hex, shift_mode, style="android_3d", resolution="FHD"):
    res = [keys_slice]
    x = 0
    if resolution == "WQHD":
        h = 100
    elif resolution == "HD":
        h = 51
    else:
        h = 76

    for i, key in enumerate(keys_slice):
        idx = row_start_idx + i
        is_selected = (idx == selected_key)
        is_wide = key in ("SHIFT", "SPACE", "CLEAR", "BACK", "EXIT", "OK")

        w = 196 if is_wide else 98
        if resolution == "WQHD":
            w = int(w * 4 / 3)
        elif resolution == "HD":
            w = int(round(w * 2 / 3))

        disp = "" if key == "SPACE" else key
        if key == "BACK":
            disp = "Del"
        elif key == "CLEAR":
            disp = "Clr"
        elif key == "SHIFT":
            if shift_mode == 0:
                disp = "ABC"
            elif shift_mode == 1:
                disp = "عربي"
            else:
                disp = "abc"

        if style == "android_3d":
            # --- Android 3D Keycap Styling ---
            fg = 0xFFFFFF if is_selected else 0xE0E0E0
            if is_selected:
                png_name = "key_wide_selected.png" if is_wide else "key_selected.png"
            else:
                if key == "SHIFT":
                    png_name = "key_wide_blue.png"
                    fg = 0xFFFFFF
                elif key == "BACK":
                    png_name = "key_wide_yellow.png"
                    fg = 0xFFFFFF
                elif key == "OK":
                    png_name = "key_wide_green.png"
                    fg = 0xFFFFFF
                elif key == "EXIT":
                    png_name = "key_wide_red.png"
                    fg = 0xFFFFFF
                elif is_wide:
                    png_name = "key_wide_normal.png"
                else:
                    png_name = "key_normal.png"

            pixmap = get_keycap_pixmap(png_name, resolution)
            if pixmap:
                res.append((eListboxPythonMultiContent.TYPE_PIXMAP_ALPHABLEND, x + 2, 2, w - 4, h - 4, pixmap))
                res.append((eListboxPythonMultiContent.TYPE_TEXT, x + 2, 2, w - 4, h - 8, 0,
                           RT_HALIGN_CENTER | RT_VALIGN_CENTER, disp, fg, fg, 0, 0))
            else:
                # Multi-layer 3D elevation fallback
                res.append((eListboxPythonMultiContent.TYPE_RECT, x + 3, 5, w - 6, h - 6,
                           0x000000, 0x000000, 0, None, None, 10, 15))
                bevel_col = 0x141A22 if not is_selected else 0xB55400
                res.append((eListboxPythonMultiContent.TYPE_RECT, x + 2, 3, w - 4, h - 5,
                           bevel_col, bevel_col, 0, None, None, 10, 15))
                bg = theme_hex if is_selected else (0x222C38 if not is_wide else 0x344254)
                res.append((eListboxPythonMultiContent.TYPE_RECT, x + 2, 2, w - 4, h - 7,
                           bg, bg, 0, None, None, 10, 15))
                res.append((eListboxPythonMultiContent.TYPE_TEXT, x + 2, 2, w - 4, h - 8, 0,
                           RT_HALIGN_CENTER | RT_VALIGN_CENTER, disp, fg, fg, 0, 0))

        elif style == "modern_dark":
            # --- Modern Dark Glass Styling (Sleek Cyan/Neon Accent) ---
            if is_selected:
                bg = 0x0A2B42  # Deep luminous cyan background
                fg = 0xFFFFFF
                border_color = 0x00E5FF  # Glowing neon cyan outline
            else:
                if key == "SHIFT":
                    bg = 0x1A365D
                    fg = 0x90CAF9
                    border_color = 0x2A4365
                elif key == "BACK":
                    bg = 0x5C3800
                    fg = 0xFFE082
                    border_color = 0x744210
                elif key == "OK":
                    bg = 0x1C4524
                    fg = 0xA5D6A7
                    border_color = 0x22543D
                elif key == "EXIT":
                    bg = 0x5C1D1D
                    fg = 0xEF9A9A
                    border_color = 0x742A2A
                elif is_wide:
                    bg = 0x1C2533
                    fg = 0xCFD8DC
                    border_color = 0x303E4D
                else:
                    bg = 0x161E29
                    fg = 0xE0E0E0
                    border_color = 0x263342

            # Glass background card
            res.append((eListboxPythonMultiContent.TYPE_RECT, x + 2, 2, w - 4, h - 4,
                       bg, bg, 1, border_color, border_color, 12, 15))
            # Top highlight sheen line
            res.append((eListboxPythonMultiContent.TYPE_RECT, x + 6, 4, w - 12, 2,
                       0x44FFFFFF, 0x44FFFFFF, 0, None, None, 6, 15))
            # Text label
            res.append((eListboxPythonMultiContent.TYPE_TEXT, x + 2, 2, w - 4, h - 6, 0,
                       RT_HALIGN_CENTER | RT_VALIGN_CENTER, disp, fg, fg, 0, 0))

        else:
            # --- Classic Flat TV Keyboard Styling ---
            if is_selected:
                bg = theme_hex
                fg = 0xFFFFFF
            else:
                if key == "SHIFT":
                    bg = 0x1B5EBE
                    fg = 0xFFFFFF
                elif key == "BACK":
                    bg = 0xB58900
                    fg = 0xFFFFFF
                elif key == "OK":
                    bg = 0x1F771F
                    fg = 0xFFFFFF
                elif key == "EXIT":
                    bg = 0x9F1313
                    fg = 0xFFFFFF
                elif is_wide:
                    bg = 0x344254
                    fg = 0xEEEEEE
                else:
                    bg = 0x222C38
                    fg = 0xE0E0E0

            res.append((eListboxPythonMultiContent.TYPE_RECT, x + 2, 2, w - 4, h - 4,
                       bg, bg, 0, None, None, 10, 15))
            res.append((eListboxPythonMultiContent.TYPE_TEXT, x + 2, 2, w - 4, h - 4, 0,
                       RT_HALIGN_CENTER | RT_VALIGN_CENTER, disp, fg, fg, 0, 0))

        x += w

    return res


SKIN_ANDROID_3D = """
<screen name="VirtualKeyBoard" position="center,center" size="1320,840" flags="wfNoBorder" backgroundColor="transparent">
    <!-- Elevated Dark 3D Background Card (Solid Dark Finish) -->
    <eLabel position="0,0" size="1320,840" backgroundColor="#180D1117" cornerRadius="28" zPosition="-99" />
    <eLabel position="0,0" size="1320,840" borderWidth="2" borderColor="#2E3B4E" cornerRadius="28" zPosition="-98" />

    <!-- Title & Prompt Header -->
    <widget name="header" position="40,24" size="900,48" font="Regular;36" halign="left" valign="center" foregroundColor="#ECEFF1" transparent="1" />
    <widget name="prompt" position="40,24" size="900,48" font="Regular;36" halign="left" valign="center" foregroundColor="#ECEFF1" transparent="1" />
    <widget source="global.CurrentTime" render="Label" position="960,28" size="320,40" font="Bold;28" halign="right" valign="center" transparent="1" foregroundColor="#90A4AE">
        <convert type="ClockToText">Format:%a %d.%m | %H:%M</convert>
    </widget>

    <!-- Elevated 3D Input Display Bar -->
    <eLabel position="40,82" size="1240,68" backgroundColor="#1A222C" cornerRadius="16" zPosition="1" />
    <eLabel position="40,82" size="1240,68" borderWidth="2" borderColor="#37474F" cornerRadius="16" zPosition="2" />
    <widget name="text" position="55,84" size="1210,64" font="Regular;42" halign="left" valign="center" foregroundColor="#FFD54F" backgroundColor="#1A222C" transparent="1" zPosition="3" />

    <!-- 3D Keycap Grid -->
    <widget name="list" position="40,165" size="1240,490" selectionDisabled="1" transparent="1" scrollbarMode="showNever" zPosition="4" />

    <!-- Android 3D Action Pill Buttons -->
    <eLabel position="40,670" size="290,52" backgroundColor="#9F1313" cornerRadius="14" zPosition="2" />
    <widget name="key_red" position="40,670" zPosition="3" size="290,52" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="355,670" size="290,52" backgroundColor="#1F771F" cornerRadius="14" zPosition="2" />
    <widget name="key_green" position="355,670" zPosition="3" size="290,52" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="670,670" size="290,52" backgroundColor="#B58900" cornerRadius="14" zPosition="2" />
    <widget name="key_yellow" position="670,670" zPosition="3" size="290,52" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="985,670" size="290,52" backgroundColor="#1B5EBE" cornerRadius="14" zPosition="2" />
    <widget name="key_blue" position="985,670" zPosition="3" size="290,52" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />
</screen>
"""

SKIN_MODERN_DARK = """
<screen name="VirtualKeyBoard" position="center,center" size="1280,800" flags="wfNoBorder" backgroundColor="transparent">
    <!-- Modern Dark Glass Card (Solid Dark Finish with Cyan Glow Border) -->
    <eLabel position="0,0" size="1280,800" backgroundColor="#150B0F15" cornerRadius="24" zPosition="-99" />
    <eLabel position="0,0" size="1280,800" borderWidth="2" borderColor="#00B0FF" cornerRadius="24" zPosition="-98" />

    <!-- Modern Header -->
    <widget name="header" position="40,22" size="860,45" font="Regular;34" halign="left" valign="center" foregroundColor="#00E5FF" transparent="1" />
    <widget name="prompt" position="40,22" size="860,45" font="Regular;34" halign="left" valign="center" foregroundColor="#00E5FF" transparent="1" />
    <widget source="global.CurrentTime" render="Label" position="920,24" size="320,40" font="Bold;28" halign="right" valign="center" transparent="1" foregroundColor="#90A4AE">
        <convert type="ClockToText">Format:%a %d.%m | %H:%M</convert>
    </widget>

    <!-- Floating Dark Glass Input Bar -->
    <eLabel position="40,78" size="1200,66" backgroundColor="#1A141D26" cornerRadius="14" zPosition="1" />
    <eLabel position="40,78" size="1200,66" borderWidth="2" borderColor="#00838F" cornerRadius="14" zPosition="2" />
    <widget name="text" position="55,80" size="1170,62" font="Regular;42" halign="left" valign="center" foregroundColor="#FFFFFF" backgroundColor="#1A141D26" transparent="1" zPosition="3" />

    <!-- Key Grid Area -->
    <widget name="list" position="40,158" size="1200,470" selectionDisabled="1" transparent="1" scrollbarMode="showNever" zPosition="4" />

    <!-- Modern Pill Action Buttons -->
    <eLabel position="40,650" size="280,50" backgroundColor="#8B0000" cornerRadius="12" zPosition="2" />
    <widget name="key_red" position="40,650" zPosition="3" size="280,50" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="345,650" size="280,50" backgroundColor="#006400" cornerRadius="12" zPosition="2" />
    <widget name="key_green" position="345,650" zPosition="3" size="280,50" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="650,650" size="280,50" backgroundColor="#8B6508" cornerRadius="12" zPosition="2" />
    <widget name="key_yellow" position="650,650" zPosition="3" size="280,50" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="955,650" size="280,50" backgroundColor="#00468B" cornerRadius="12" zPosition="2" />
    <widget name="key_blue" position="955,650" zPosition="3" size="280,50" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />
</screen>
"""

SKIN_CLASSIC = """
<screen name="VirtualKeyBoard" position="center,center" size="1200,760" flags="wfNoBorder" backgroundColor="transparent">
    <eLabel position="0,0" size="1200,760" backgroundColor="#18141D26" cornerRadius="20" zPosition="-99" />
    <widget name="header" position="40,30" size="1120,45" font="Regular;34" halign="left" valign="center" foregroundColor="#FFFFFF" transparent="1" />
    <widget name="prompt" position="40,30" size="1120,45" font="Regular;34" halign="left" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="40,85" size="1120,60" backgroundColor="#232C39" cornerRadius="10" zPosition="1" />
    <widget name="text" position="55,85" size="1090,60" font="Regular;36" halign="left" valign="center" foregroundColor="#FFD700" backgroundColor="#232C39" transparent="1" zPosition="2" />

    <widget name="list" position="40,160" size="1120,440" selectionDisabled="1" transparent="1" scrollbarMode="showNever" zPosition="3" />

    <eLabel position="40,620" size="265,48" backgroundColor="#9F1313" cornerRadius="10" zPosition="2" />
    <widget name="key_red" position="40,620" zPosition="3" size="265,48" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="325,620" size="265,48" backgroundColor="#1F771F" cornerRadius="10" zPosition="2" />
    <widget name="key_green" position="325,620" zPosition="3" size="265,48" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="610,620" size="265,48" backgroundColor="#B58900" cornerRadius="10" zPosition="2" />
    <widget name="key_yellow" position="610,620" zPosition="3" size="265,48" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />

    <eLabel position="895,620" size="265,48" backgroundColor="#1B5EBE" cornerRadius="10" zPosition="2" />
    <widget name="key_blue" position="895,620" zPosition="3" size="265,48" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" />
</screen>
"""


class LukaTVKeyboard(Screen):
    skinName = ["VirtualKeyBoard", "VirtualKeyboard", "LukaTVKeyboard", "AglareTVKeyboard"]

    def __init__(self, session, title=_("Virtual Keyboard"), text="", is_mac=False, *args, **kwargs):
        self.keyboard_style = get_keyboard_style()
        self.resolution = get_resolution()
        self.is_mac = is_mac

        if self.keyboard_style == "android_3d":
            self.skin = SKIN_ANDROID_3D
        elif self.keyboard_style == "modern_dark":
            self.skin = SKIN_MODERN_DARK
        else:
            self.skin = SKIN_CLASSIC

        from .res_utils import get_adapted_skin
        self.skin = get_adapted_skin(self.skin)

        Screen.__init__(self, session)
        self.session = session
        self.text = text or ""
        self.title_text = _(title) if title else _("Virtual Keyboard")
        self.shift_mode = 0  # 0=Lowercase, 1=Uppercase, 2=Arabic
        self.selected_key = 0

        self["header"] = Label(self.title_text)
        self["prompt"] = Label(self.title_text)
        self["text"] = Label(self.text + " |")

        # Action Legends
        self["key_red"] = Label(_("Cancel"))
        self["key_green"] = Label(_("OK"))
        self["key_yellow"] = Label(_("Delete"))
        self["key_blue"] = Label(_("Language"))

        self["list"] = MenuList(
            [], enableWrapAround=False, content=eListboxPythonMultiContent)
        font_sz = 45 if self.resolution == "WQHD" else (23 if self.resolution == "HD" else 34)
        item_h = 104 if self.resolution == "WQHD" else (52 if self.resolution == "HD" else 78)
        self["list"].l.setFont(0, gFont("Regular", font_sz))
        self["list"].l.setItemHeight(item_h)

        # Remote Control Key Mappings
        self["actions"] = ActionMap(["SetupActions", "ColorActions", "DirectionActions", "NumberActions"], {
            "ok": self.ok_clicked,
            "cancel": self.close_cancel,
            "left": self.move_left,
            "right": self.move_right,
            "up": self.move_up,
            "down": self.move_down,
            "red": self.close_cancel,
            "green": self.save,
            "yellow": self.backspace,
            "blue": self.toggle_shift,
            "0": lambda: self.key_num("0"),
            "1": lambda: self.key_num("1"),
            "2": lambda: self.key_num("2"),
            "3": lambda: self.key_num("3"),
            "4": lambda: self.key_num("4"),
            "5": lambda: self.key_num("5"),
            "6": lambda: self.key_num("6"),
            "7": lambda: self.key_num("7"),
            "8": lambda: self.key_num("8"),
            "9": lambda: self.key_num("9"),
        }, -1)

        # Blinking Cursor Timer
        self.cursor_timer = eTimer()
        try:
            self.cursor_timer_conn = self.cursor_timer.timeout.connect(self.blink_cursor)
        except AttributeError:
            self.cursor_timer.callback.append(self.blink_cursor)
        self.cursor_timer.start(500, False)
        self.show_cursor = True

        self.onLayoutFinish.append(self.update_list)

    def key_num(self, n):
        self.text += str(n)
        self.update_text()

    def blink_cursor(self):
        self.show_cursor = not self.show_cursor
        self.update_text()

    def update_text(self):
        cursor = " |" if self.show_cursor else "  "
        self["text"].setText(self.text + cursor)

    def update_list(self):
        theme_hex = get_theme_color_hex()

        if self.shift_mode == 0:
            keys = KEYS_NORMAL
        elif self.shift_mode == 1:
            keys = KEYS_SHIFT
        else:
            keys = KEYS_ARABIC

        list_data = []
        for start_idx in (0, 12, 24, 36):
            list_data.append(build_kbd_row(
                keys[start_idx:start_idx + 12],
                start_idx,
                self.selected_key,
                theme_hex,
                self.shift_mode,
                style=self.keyboard_style,
                resolution=self.resolution,
            ))

        # Bottom row (action keys)
        list_data.append(build_kbd_row(
            keys[48:54],
            48,
            self.selected_key,
            theme_hex,
            self.shift_mode,
            style=self.keyboard_style,
            resolution=self.resolution,
        ))

        self["list"].setList(list_data)

    # --- Grid Navigation Math ---
    def move_left(self):
        self.selected_key = 53 if self.selected_key == 0 else self.selected_key - 1
        self.update_list()

    def move_right(self):
        self.selected_key = 0 if self.selected_key == 53 else self.selected_key + 1
        self.update_list()

    def move_up(self):
        if self.selected_key >= 48:
            col = self.selected_key - 48
            self.selected_key = 36 + (col * 2)
        elif self.selected_key >= 12:
            self.selected_key -= 12
        else:
            col = self.selected_key // 2
            self.selected_key = 48 + col
        self.update_list()

    def move_down(self):
        if self.selected_key < 36:
            self.selected_key += 12
        elif self.selected_key < 48:
            col = self.selected_key - 36
            self.selected_key = 48 + (col // 2)
        else:
            col = self.selected_key - 48
            self.selected_key = col * 2
        self.update_list()

    # --- Actions ---
    def toggle_shift(self):
        self.shift_mode = (self.shift_mode + 1) % 3
        self.update_list()

    def backspace(self):
        if len(self.text) > 0:
            self.text = self.text[:-1]
            self.update_text()

    def save(self):
        self.cursor_timer.stop()
        self.close(self.text)

    def close_cancel(self):
        self.cursor_timer.stop()
        self.close(None)

    def ok_clicked(self):
        if self.shift_mode == 0:
            keys = KEYS_NORMAL
        elif self.shift_mode == 1:
            keys = KEYS_SHIFT
        else:
            keys = KEYS_ARABIC

        key = keys[self.selected_key]

        if key == "EXIT":
            self.close_cancel()
        elif key == "OK":
            self.save()
        elif key == "BACK":
            self.backspace()
        elif key == "CLEAR":
            self.text = ""
            self.update_text()
        elif key == "SHIFT":
            self.toggle_shift()
        elif key == "SPACE":
            self.text += " "
            self.update_text()
        else:
            self.text += key
            self.update_text()


# Compatibility aliases
VirtualKeyBoard = LukaTVKeyboard
VirtualKeyboard = LukaTVKeyboard
LukaTVKeyboard = LukaTVKeyboard
AglareTVKeyboard = LukaTVKeyboard
CssTVKeyboard = LukaTVKeyboard
