import os
import socket

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from enigma import ePicLoad, loadPNG  # type: ignore
from Screens.Screen import Screen

from .res_utils import scale_coord


def get_theme():
    from Components.config import config
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def get_local_ip():
    """Returns the receiver's active LAN IPv4 address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1.5)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        finally:
            s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def generate_qr_png(url, out_path="/tmp/lukatv_webui_qr.png", scale=8):
    """Generates a QR code PNG using the vendored pure-Python segno library."""
    try:
        from .vendor import segno
        parent = os.path.dirname(out_path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        qr = segno.make(url, error="m")
        qr.save(out_path, scale=scale, border=3, dark="#000000", light="#FFFFFF")
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            return out_path
    except Exception as e:
        print(f"[LukaTV] generate_qr_png error: {e}")
    return None


class LukaQRAddAccountScreen(Screen):
    skin_template = """
    <screen name="LukaQRAddAccountScreen" position="center,center" size="1920,1080" title="QR Code — Add Accounts" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />

        <widget name="title_label" position="75,40" size="1770,80" font="Regular;54" foregroundColor="#FFFFFF" halign="center" valign="center" transparent="1" zPosition="2" />

        <!-- Centered dark card -->
        <eLabel position="360,150" size="1200,760" backgroundColor="#11161F" cornerRadius="24" zPosition="0" />
        <eLabel position="360,150" size="1200,4" backgroundColor="{theme_hex}" zPosition="1" />

        <!-- White QR frame -->
        <eLabel position="730,200" size="460,460" backgroundColor="#FFFFFF" cornerRadius="16" zPosition="1" />
        <widget name="qr_img" position="750,220" size="420,420" alphatest="blend" scale="1" zPosition="2" transparent="1" />

        <widget name="url_label" position="410,690" size="1100,55" font="Regular;38" foregroundColor="{theme_hex}" halign="center" valign="center" transparent="1" zPosition="2" />
        <widget name="instructions" position="420,760" size="1080,120" font="Regular;28" foregroundColor="#CFD8DC" halign="center" valign="top" transparent="1" zPosition="2" />

        <eLabel position="640,965" size="280,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="640,1011" size="280,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="640,965" size="280,46" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="1000,965" size="280,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="1000,1011" size="280,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="1000,965" size="280,46" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        from .asset_generator import apply_skin_background
        theme = get_theme()
        self.skin = apply_skin_background(self.skin_template, theme).replace("{theme}", theme)
        Screen.__init__(self, session)
        self.session = session

        self.qr_path = "/tmp/lukatv_webui_qr.png"
        self.portal_url = ""

        self["title_label"] = Label("QR Code — Add Accounts from Phone")
        self["qr_img"] = Pixmap()
        self["url_label"] = Label("Starting WebUI...")
        self["instructions"] = Label(
            "1. Make sure your phone is connected to the same Wi-Fi network as your receiver.\n"
            "2. Scan the QR code above or open the URL in your phone browser.\n"
            "3. Add or manage Xtream, Stalker, M3U accounts and API keys (TMDB, SubDL) from your phone."
        )
        self["key_red"] = Label("Close")
        self["key_green"] = Label("Refresh QR")

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self._paint_qr_cb)

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.close,
            "red": self.close,
            "ok": self.refresh_qr,
            "green": self.refresh_qr,
        }, -1)

        self.onLayoutFinish.append(self._init_portal_and_qr)

    def _init_portal_and_qr(self):
        try:
            from .webui import start_webui
            start_webui()
        except Exception as e:
            print(f"[LukaTV] start_webui warning: {e}")
        self.refresh_qr()

    def refresh_qr(self):
        ip = get_local_ip()
        self.portal_url = f"http://{ip}:7777/lukatv"
        self["url_label"].setText(self.portal_url)
        generated = generate_qr_png(self.portal_url, self.qr_path, scale=8)
        if generated and os.path.exists(generated):
            self._display_qr(generated)
        else:
            self["url_label"].setText(f"{self.portal_url} (QR unavailable)")

    def _display_qr(self, path):
        try:
            size = scale_coord(420)
            if self["qr_img"].instance:
                sz = self["qr_img"].instance.size()
                if sz.width() > 0:
                    size = sz.width()
            self.picload.setPara((size, size, 1, 1, False, 1, "#FFFFFFFF"))
            self.picload.startDecode(path)
        except Exception:
            try:
                pix = loadPNG(path)
                if pix and self["qr_img"].instance:
                    self["qr_img"].instance.setPixmap(pix)
                    self["qr_img"].show()
            except Exception:
                pass

    def _paint_qr_cb(self, picInfo=None):
        try:
            ptr = self.picload.getData()
            if ptr and self["qr_img"].instance:
                self["qr_img"].instance.setPixmap(ptr)
                if hasattr(self["qr_img"].instance, "setScale"):
                    self["qr_img"].instance.setScale(1)
                self["qr_img"].show()
                return
        except Exception:
            pass
        try:
            if os.path.exists(self.qr_path) and self["qr_img"].instance:
                pix = loadPNG(self.qr_path)
                if pix:
                    self["qr_img"].instance.setPixmap(pix)
                    self["qr_img"].show()
        except Exception:
            pass
