import os
import threading
from urllib.parse import unquote, urlparse

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from enigma import eDVBDB, eListboxPythonMultiContent, gFont, ePoint, eSize  # type: ignore
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from twisted.internet import reactor  # type: ignore

from .list_format import build_hide_entry
from .userdata import load_user_data, save_user_data
from .utils import PLUGIN_VERSION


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


class LukaTVHideItemsScreen(Screen):
    skin_template = """
    <screen name="LukaTVHideItemsScreen" position="center,center" size="1920,1080" title="Manage Items" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,30" size="1400,90" font="Regular;60" halign="left" valign="center" transparent="1" />

        <widget name="list" position="75,150" size="1125,800" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel112550.png" transparent="1" />
        <eLabel position="1210,150" size="5,800" backgroundColor="#222222" zPosition="2" />
        <widget name="scrollbar_thumb" position="1210,150" size="5,100" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
        <widget name="row_beacon" position="61,156" size="8,38" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <widget name="info" position="75,960" size="1770,45" font="Regular;36" halign="center" transparent="1" />

        <eLabel position="75,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1054" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="75,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="335,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="335,1054" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="335,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="595,1010" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="595,1054" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="595,1010" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, category_type, items_to_manage, api_client=None):
        from .asset_generator import apply_skin_background
        theme_hex = f"#{get_theme_color_hex():06x}"
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", theme_hex)
        Screen.__init__(self, session)
        self.session = session
        self.category_type = category_type
        self.items_to_manage = items_to_manage
        self.api_client = api_client

        self.user_data = load_user_data()
        if self.category_type not in self.user_data:
            self.user_data[self.category_type] = {}
        if "hidden" not in self.user_data[self.category_type]:
            self.user_data[self.category_type]["hidden"] = []

        self.hidden_urls = set(self.user_data[self.category_type]["hidden"])
        self.selected_urls = set()

        self["title_label"] = Label("Select / Manage Items")
        self["info"] = Label(
            "OK: Select | GREEN: Hide/Unhide | YELLOW: Export M3U | BLUE: Send to Bouquet")
        self["key_green"] = Label("Hide")
        self["key_yellow"] = Label("Export M3U")
        self["key_blue"] = Label("Send Bouquet")
        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        from .res_utils import scale_coord
        from .asset_generator import ListSelectionAnimator
        self.list = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(50))
        self.list_animator = ListSelectionAnimator(
            self["list"], 1125, 50,
            beacon_widget=self["row_beacon"],
            list_x=75, list_y=150, visible_rows=16,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=1210, sb_y=150, sb_w=5, sb_h=800
        )
        self["list"].onSelectionChanged.append(self.selection_changed)
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onLayoutFinish.append(self.update_scrollbar)
        self.onClose.append(self.list_animator.stop)

        # Add "DirectionActions" to the ActionMap list!
        self["actions"] = ActionMap(["SetupActions", "ColorActions", "DirectionActions"], {
            "ok": self.toggle_selection,
            "cancel": self.close_without_save,
            "green": self.apply_hide_and_save,
            "yellow": lambda: self.start_export("m3u"),
            "blue": lambda: self.start_export("bouquet"),
            "up": self.go_up,
            "down": self.go_down
        }, -1)

        self.onLayoutFinish.append(self.render_list)

    # Add these two navigation handlers anywhere in the LukaTVHideItemsScreen class
    def go_up(self):
        self["list"].instance.moveSelection(self["list"].instance.moveUp)

    def go_down(self):
        self["list"].instance.moveSelection(self["list"].instance.moveDown)

    def render_list(self):
        self.list = []
        for item in self.items_to_manage:
            url = item.get("url")
            is_selected = url in self.selected_urls
            is_hidden = url in self.hidden_urls

            display_name = f"{item.get('name')} (HIDDEN)" if is_hidden else item.get(
                "name")
            self.list.append(build_hide_entry(display_name, is_selected, item))

        self["list"].setList(self.list)
        self.update_scrollbar()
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
        bar_x = scale_coord(1210)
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

    def toggle_selection(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        url = item_data.get("url")

        if url in self.selected_urls:
            self.selected_urls.remove(url)
        else:
            self.selected_urls.add(url)

        idx = self["list"].getSelectedIndex()
        self.render_list()
        self["list"].moveToIndex(idx)

    def selection_changed(self):
        current = self["list"].getCurrent()
        if not current:
            return
        item_data = current[0]
        url = item_data.get("url")

        if url in self.hidden_urls:
            self["key_green"].setText("Unhide")
        else:
            self["key_green"].setText("Hide")

    def apply_hide_and_save(self):
        current = self["list"].getCurrent()
        if not current:
            return

        current_url = current[0].get("url")
        action_is_unhide = current_url in self.hidden_urls
        target_urls = self.selected_urls if self.selected_urls else {
            current_url}

        if action_is_unhide:
            self.hidden_urls.difference_update(target_urls)
        else:
            self.hidden_urls.update(target_urls)

        self.user_data[self.category_type]["hidden"] = list(self.hidden_urls)
        save_user_data(self.user_data)
        self.close(True)

    def close_without_save(self):
        self.close(False)

    def get_selected_items(self):
        if self.selected_urls:
            return [item for item in self.items_to_manage if item.get("url") in self.selected_urls]
        current = self["list"].getCurrent()
        if current:
            return [current[0]]
        return []

    # --- DYNAMIC EXPORT LOGIC ---
    def get_dynamic_account_names(self):
        """Extracts and sanitizes host/username/mac from the active API client."""
        host_clean, user_clean, mac_clean = "Local", "", ""

        if self.api_client:
            host_url = getattr(self.api_client, 'base_url',
                               getattr(self.api_client, 'host', ''))
            username = getattr(self.api_client, 'username', '')
            mac = getattr(self.api_client, 'mac', '')

            if host_url:
                parsed = urlparse(host_url)
                # Remove port for cleaner name
                host_clean = parsed.netloc.split(':')[0]

            if username:
                user_clean = unquote(username)
            if mac:
                mac_clean = mac.replace(':', '')

        return host_clean, user_clean, mac_clean

    def start_export(self, export_type):
        selected = self.get_selected_items()
        if not selected:
            return
        if not self.api_client:
            self.session.open(
                MessageBox, "API Client missing. Cannot fetch streams.", MessageBox.TYPE_ERROR)
            return

        self["info"].setText("Fetching and exporting streams... Please wait.")
        threading.Thread(target=self._export_worker,
                         args=(selected, export_type)).start()

    def _export_worker(self, selected, export_type):
        all_streams = []

        for item in selected:
            cat_id = item.get("stream_id")
            cat_name = item.get("name", "Category")

            if "categories" in self.category_type:
                if "live" in self.category_type:
                    streams = self.api_client.get_live_streams(cat_id)
                elif "movies" in self.category_type:
                    streams = self.api_client.get_vod_streams(cat_id)
                elif "series" in self.category_type:
                    streams = self.api_client.get_series(cat_id)
                else:
                    streams = []

                for s in streams:
                    s["group"] = cat_name
                all_streams.extend(streams)
            else:
                item["group"] = "LukaTV Selected"
                all_streams.append(item)

        if not all_streams:
            reactor.callFromThread(
                self._export_done, "No valid streams found to export.")
            return

        if export_type == "m3u":
            success, saved_name = self._write_m3u(all_streams)
            msg = f"M3U Export Successful!\nSaved to: /etc/enigma2/lukatv/m3u/{saved_name}" if success else "M3U Export Failed."
        else:
            success, saved_name = self._write_bouquet(all_streams)
            msg = f"Bouquet Export Successful!\nAdded: {saved_name}" if success else "Bouquet Export Failed."

        reactor.callFromThread(self._export_done, msg)

    def _export_done(self, msg):
        self["info"].setText(
            "OK: Select | GREEN: Hide/Unhide | YELLOW: Export M3U | BLUE: Send Bouquet")
        self.session.open(MessageBox, msg, MessageBox.TYPE_INFO)

    def _write_m3u(self, streams):
        try:
            m3u_dir = "/etc/enigma2/lukatv/m3u"
            if not os.path.exists(m3u_dir):
                os.makedirs(m3u_dir, exist_ok=True)

            host_clean, user_clean, mac_clean = self.get_dynamic_account_names()

            # Construct dynamic M3U filename
            filename = "LukaTV_Export.m3u"
            if user_clean:
                filename = f"LukaTV_{host_clean}_{user_clean}.m3u"
            elif mac_clean:
                filename = f"LukaTV_{host_clean}_{mac_clean}.m3u"

            # Ensure it is safe for Linux filesystem
            safe_filename = "".join(
                c for c in filename if c.isalnum() or c in ('.', '-', '_'))

            filepath = os.path.join(m3u_dir, safe_filename)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write("#EXTM3U\n")
                for s in streams:
                    group = s.get("group", "LukaTV").replace('"', "'")
                    name = s.get("name", "Unknown").replace('"', "'")
                    logo = s.get("poster", "")
                    url = s.get("url") or s.get("cmd") or ""
                    if not url:
                        continue
                    f.write(
                        f'#EXTINF:-1 group-title="{group}" tvg-logo="{logo}",{name}\n')
                    f.write(f"{url}\n")
            return True, safe_filename
        except Exception:
            return False, ""

    def _write_bouquet(self, streams):
        try:
            host_clean, user_clean, mac_clean = self.get_dynamic_account_names()

            # Construct dynamic Bouquet name
            bq_identifier = "export"
            display_name = "LukaTV Export"

            if user_clean:
                bq_identifier = f"{host_clean}_{user_clean}"
                display_name = f"LukaTV {host_clean} {user_clean}"
            elif mac_clean:
                bq_identifier = f"{host_clean}_{mac_clean}"
                display_name = f"LukaTV {host_clean} {mac_clean}"

            safe_id = "".join(
                c for c in bq_identifier if c.isalnum() or c in ('_', '-'))
            filename = f"userbouquet.lukatv_{safe_id.lower()}.tv"
            filepath = f"/etc/enigma2/{filename}"

            with open(filepath, "w", encoding="utf-8") as f:
                f.write(f"#NAME {display_name}\n")
                for s in streams:
                    name = s.get("name", "Unknown").replace(":", "")
                    url = s.get("url") or s.get("cmd") or ""
                    if not url.startswith("http"):
                        continue

                    safe_url = url.replace(":", "%3a")
                    f.write(
                        f"#SERVICE 4097:0:1:0:0:0:0:0:0:0:{safe_url}:{name}\n")
                    f.write(f"#DESCRIPTION {name}\n")

            bq_file = "/etc/enigma2/bouquets.tv"
            bq_line = f'#SERVICE 1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "{filename}" ORDER BY bouquet\n'

            needs_add = True
            if os.path.exists(bq_file):
                with open(bq_file, "r") as f:
                    if bq_line in f.read():
                        needs_add = False

            if needs_add:
                with open(bq_file, "a") as f:
                    f.write(bq_line)

            if hasattr(eDVBDB.getInstance(), 'reloadBouquets'):
                eDVBDB.getInstance().reloadBouquets()
            elif hasattr(eDVBDB.getInstance(), 'reloadServicelist'):
                eDVBDB.getInstance().reloadServicelist()
            return True, display_name
        except Exception:
            return False, ""
