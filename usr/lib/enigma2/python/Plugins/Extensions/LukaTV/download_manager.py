import os
import threading
import urllib.error
import urllib.request

from Components.ActionMap import ActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from enigma import (  # type: ignore
    RT_HALIGN_LEFT,
    RT_HALIGN_RIGHT,
    RT_VALIGN_CENTER,
    eListboxPythonMultiContent,
    eTimer,
    gFont,
)
from Screens.Screen import Screen

from .movies import get_theme
from .res_utils import scale_coord
from .utils import PLUGIN_VERSION

CACHE_FILE = "/etc/enigma2/lukatv/download_query.txt"


def get_theme_color_hex():
    # Map your skin themes to exact hex integer colors for the progress bar
    theme = get_theme()
    if theme == "orange":
        return 0xFF5F1F
    elif theme == "green":
        return 0x39FF14
    elif theme == "purple":
        return 0xBC13FE
    else:
        return 0x138FA5  # default cyan


def build_download_entry(job):
    pct = int(job.downloaded / job.total * 100) if job.total > 0 else 0
    dl_mb = job.downloaded / 1048576
    tot_mb = job.total / 1048576

    if job.status == "Downloading":
        status_text = f"{dl_mb:.1f} MB / {tot_mb:.1f} MB ({pct}%)"
    else:
        status_text = f"[{job.status}] {dl_mb:.1f} MB / {tot_mb:.1f} MB"

    res = [{"job": job}]
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(20), scale_coord(15), scale_coord(1200),
               scale_coord(45), 0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, job.title))
    res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(1240), scale_coord(15), scale_coord(510),
               scale_coord(45), 0, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, status_text))

    theme_color = get_theme_color_hex()

    # FIX: The parameter order is:
    # (TYPE_PROGRESS, x, y, w, h, percent, border_width, foreColor, foreColorSelected, backColor, backColorSelected)
    res.append((eListboxPythonMultiContent.TYPE_PROGRESS, scale_coord(20), scale_coord(75),
               scale_coord(1730), scale_coord(25), pct, 1, theme_color, theme_color, 0x222222, 0x222222))

    return res


class LukaDownloadJob:
    def __init__(self, url, dest_path, title):
        self.url = url
        self.dest_path = dest_path
        self.title = title
        self.status = "Queued"
        self.downloaded = 0
        self.total = 0
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.status in ["Downloading", "Completed"]:
            return
        self.stop_event.clear()
        self.status = "Downloading"
        self.thread = threading.Thread(target=self._download_worker)
        self.thread.start()

    def pause(self):
        if self.status == "Downloading":
            self.status = "Paused"
            self.stop_event.set()

    def stop(self):
        self.status = "Stopped"
        self.stop_event.set()

    def _download_worker(self):
        try:
            from .user_agents import get_global_user_agent
            headers = {'User-Agent': get_global_user_agent()}
            if os.path.exists(self.dest_path):
                self.downloaded = os.path.getsize(self.dest_path)
                if self.downloaded > 0:
                    headers['Range'] = f'bytes={self.downloaded}-'
            else:
                self.downloaded = 0

            req = urllib.request.Request(self.url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as response:
                status_code = response.getcode()
                if status_code in (200, 206):
                    if status_code == 200:
                        mode = 'wb'
                        self.downloaded = 0
                        self.total = int(
                            response.headers.get('Content-Length', 0))
                    else:
                        mode = 'ab'
                        self.total = self.downloaded + \
                            int(response.headers.get('Content-Length', 0))

                    with open(self.dest_path, mode) as f:
                        while not self.stop_event.is_set():
                            chunk = response.read(65536)
                            if not chunk:
                                if not self.stop_event.is_set():
                                    self.status = "Completed"
                                break
                            f.write(chunk)
                            self.downloaded += len(chunk)

        # FIX: Catch HTTP errors directly
        except urllib.error.HTTPError as e:
            if e.code == 416:
                # 416 means the local file size matches the server file size exactly
                self.status = "Completed"
                if os.path.exists(self.dest_path):
                    self.total = os.path.getsize(self.dest_path)
                    self.downloaded = self.total
            else:
                self.status = f"Error: HTTP {e.code}"
        except Exception as e:
            self.status = f"Error: {str(e)[:20]}"


class DownloadEngine:
    jobs = []
    _loaded = False

    @classmethod
    def load_jobs(cls):
        if cls._loaded:
            return
        cls._loaded = True
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)

        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, "r") as f:
                for line in f:
                    parts = line.strip().split(" | ")
                    if len(parts) >= 2:
                        filename, url = parts[0], parts[1]
                        title = filename.rsplit('.', 1)[0].replace('_', ' ')
                        cls._add_internal(
                            url, filename, title, auto_start=False)

    @classmethod
    def save_jobs(cls):
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            for job in cls.jobs:
                filename = os.path.basename(job.dest_path)
                f.write(f"{filename} | {job.url}\n")

    @classmethod
    def _add_internal(cls, url, filename, title, auto_start):
        try:
            dest_dir = config.plugins.LukaTV.download_location.value
        except Exception:
            dest_dir = "/media/hdd/movie/"
        if not os.path.exists(dest_dir):
            os.makedirs(dest_dir)

        job = LukaDownloadJob(url, os.path.join(dest_dir, filename), title)

        # If the user tries to add an already finished file, check its size
        if os.path.exists(job.dest_path):
            job.downloaded = os.path.getsize(job.dest_path)

        cls.jobs.append(job)
        if auto_start:
            job.start()

    @classmethod
    def add_job(cls, url, filename, title):
        cls.load_jobs()
        cls._add_internal(url, filename, title, auto_start=False)
        cls.save_jobs()

    @classmethod
    def remove_job(cls, job):
        if job in cls.jobs:
            cls.jobs.remove(job)
            cls.save_jobs()


class LukaDownloadManagerScreen(Screen):
    skin_template = """
    <screen name="LukaDownloadManagerScreen" position="center,center" size="1920,1080" title="Download Manager" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,30" size="1770,90" font="Regular;60" halign="left" valign="center" transparent="1" />

        <widget name="list" position="75,180" size="1770,720" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel1770120.png" transparent="1" />
        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" />

        <eLabel position="200,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="200,1034" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="200,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="600,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="600,1034" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="600,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="1000,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="1000,1034" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="1000,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="1400,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="1400,1034" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="1400,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self.session = session

        # Read from /etc/enigma2/lukatv/download_query.txt so previous jobs load instantly
        DownloadEngine.load_jobs()

        self["title_label"] = Label("Download Manager")
        self["info"] = Label(
            "GREEN: Start/Resume | YELLOW: Pause | BLUE: Stop | RED: Delete")

        self["key_red"] = Label("Delete")
        self["key_green"] = Label("Start/Resume")
        self["key_yellow"] = Label("Pause")
        self["key_blue"] = Label("Stop")

        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(36)))
        self["list"].l.setItemHeight(scale_coord(120))

        self["actions"] = ActionMap(["ColorActions", "OkCancelActions"], {
            "cancel": self.close,
            "red": self.delete_job,
            "green": self.resume_job,
            "yellow": self.pause_job,
            "blue": self.stop_job
        }, -1)

        self.refresh_timer = eTimer()
        self.refresh_timer.callback.append(self.update_list)
        self.refresh_timer.start(1000, False)
        self.update_list()

    def update_list(self):
        list_data = []
        for job in DownloadEngine.jobs:
            list_data.append(build_download_entry(job))
        self["list"].setList(list_data)

    def pause_job(self):
        sel = self["list"].getCurrent()
        if sel:
            sel[0]["job"].pause()
            self.update_list()

    def resume_job(self):
        sel = self["list"].getCurrent()
        if sel:
            sel[0]["job"].start()
            self.update_list()

    def stop_job(self):
        sel = self["list"].getCurrent()
        if sel:
            sel[0]["job"].stop()
            self.update_list()

    def delete_job(self):
        sel = self["list"].getCurrent()
        if sel:
            job = sel[0]["job"]
            job.stop()
            try:
                if hasattr(job, "dest_path") and job.dest_path and os.path.exists(job.dest_path) and job.status != "completed":
                    os.remove(job.dest_path)
            except Exception:
                pass
            DownloadEngine.remove_job(job)
            self.update_list()
