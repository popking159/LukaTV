import os
import threading
import urllib.request
import urllib.parse
import json
import re
import shutil
import subprocess
import time

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from enigma import ePicLoad  # type: ignore
from Screens.Screen import Screen
from twisted.internet import reactor  # type: ignore

from .download_manager import DownloadEngine
from .movies import get_theme
from .storage import storage, get_clean_title_and_year, clean_series_title_and_info, set_plot_text
from .image_cache import get_image_path, download_image
from .utils import log_lukatv
from .res_utils import scale_coord


def log_tmdb(msg):
    log_lukatv("TMDB", msg)


def log_trailer(msg):
    log_lukatv("TRAILER", msg)
    try:
        with open("/tmp/luka_trailer.log", "a", encoding="utf-8") as f:
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


class LukaMediaActionScreen(Screen):
    skin_template = """
    <screen name="LukaMediaActionScreen" position="center,center" size="1920,1080" title="Media Info" backgroundColor="#000000" flags="wfNoBorder">

        <!-- Base Theme Background -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="1" alphatest="on" />

        <!-- Dynamic TMDB Cinematic Backdrop (Top Right: 1280x720) -->
        <widget name="backdrop" position="640,60" size="1280,720" alphatest="blend" scale="1" zPosition="2" />

        <!-- Custom PNG Shadow Overlay to blend the backdrop and protect text -->
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/background_overlay.png" position="0,0" size="1920,1080" zPosition="3" alphatest="blend" />

        <!-- Poster & Favorite Heart -->
        <widget name="poster" position="100,200" size="300,450" alphatest="blend" scale="1" zPosition="4" />
        <widget name="fav_icon" position="80,180" size="40,40" pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/fav_heart.png" alphatest="blend" zPosition="5" />

        <!-- 1. Clean Title Label -->
        <widget name="title_label" position="450,155" size="1400,60" font="Regular;48" foregroundColor="#FFFFFF" halign="left" valign="center" transparent="1" zPosition="6" />

        <!-- 2. Series Specific Metadata Badges (Language, Season, Episode) -->
        <widget name="series_lang" position="450,218" size="110,32" font="Regular;24" foregroundColor="#FFB300" transparent="1" zPosition="6" />
        <widget name="series_season" position="565,218" size="180,32" font="Regular;24" foregroundColor="#4FC3F7" transparent="1" zPosition="6" />
        <widget name="series_episode" position="750,218" size="180,32" font="Regular;24" foregroundColor="#81C784" transparent="1" zPosition="6" />

        <!-- 3. Year & Metadata (Directly Below Title / Badges) -->
        <widget name="tmdb_year" position="450,255" size="140,35" font="Regular;30" foregroundColor="#00E5FF" transparent="1" zPosition="6" />
        <widget name="tmdb_stars" position="600,255" size="140,35" font="Regular;28" foregroundColor="#FFD700" transparent="1" zPosition="6" />
        <widget name="tmdb_parental" position="750,255" size="120,35" font="Regular;28" foregroundColor="#FF4444" transparent="1" zPosition="6" />
        <widget name="tmdb_genre" position="880,255" size="970,35" font="Regular;28" foregroundColor="#AAAAAA" transparent="1" zPosition="6" />

        <!-- 4. Cast (Below Year) -->
        <widget name="tmdb_cast" position="450,298" size="1400,45" font="Regular;28" foregroundColor="#CCCCCC" transparent="1" valign="top" zPosition="6" />

        <!-- 5. Plot (Below Cast) -->
        <widget name="tmdb_plot" position="450,350" size="1400,305" font="Regular;30" foregroundColor="#FFFFFF" transparent="1" valign="top" zPosition="6" />

        <!-- Footer Buttons (5 Buttons: Red, Green, Yellow, Blue, Trailer) -->
        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" zPosition="6" />

        <eLabel position="110,990" size="240,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="6" />
        <eLabel position="110,1034" size="240,6" backgroundColor="#e53935" cornerRadius="3" zPosition="7" />
        <widget name="key_red" position="110,990" size="240,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="8" />

        <eLabel position="445,990" size="240,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="6" />
        <eLabel position="445,1034" size="240,6" backgroundColor="#43a047" cornerRadius="3" zPosition="7" />
        <widget name="key_green" position="445,990" size="240,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="8" />

        <eLabel position="780,990" size="240,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="6" />
        <eLabel position="780,1034" size="240,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="7" />
        <widget name="key_yellow" position="780,990" size="240,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="8" />

        <eLabel position="1115,990" size="240,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="6" />
        <eLabel position="1115,1034" size="240,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="7" />
        <widget name="key_blue" position="1115,990" size="240,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="8" />

        <eLabel position="1450,990" size="240,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="6" />
        <eLabel position="1450,1034" size="240,6" backgroundColor="#00acc1" cornerRadius="3" zPosition="7" />
        <widget name="key_trailer" position="1450,990" size="240,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="8" />
    </screen>
    """

    def __init__(self, session, item_data, stream_url, tmdb_data, media_type, api_client=None):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(
            self.skin_template, get_theme()).replace("{theme}", get_theme())
        Screen.__init__(self, session)
        self.session = session
        self.item_data = item_data
        self.stream_url = stream_url
        self.tmdb_data = tmdb_data
        self.media_type = media_type
        self.api_client = api_client

        raw_name = item_data.get("name", "Unknown")
        if self.media_type == "series":
            s_info = clean_series_title_and_info(raw_name)
            clean_name = s_info["clean_title"]
            extracted_year = s_info.get("year")
            self["series_lang"] = Label(s_info.get("lang", ""))
            self["series_season"] = Label(s_info.get("season_str", ""))
            self["series_episode"] = Label(s_info.get("episode_str", ""))
        else:
            clean_name, extracted_year = get_clean_title_and_year(raw_name)
            self["series_lang"] = Label("")
            self["series_season"] = Label("")
            self["series_episode"] = Label("")

        self.clean_name = clean_name
        self.extracted_year = extracted_year
        self.trailer_key = None
        self._is_resolving_trailer = False

        self["backdrop"] = Pixmap()
        self["poster"] = Pixmap()
        self["fav_icon"] = Pixmap()

        self["title_label"] = Label(clean_name)
        self["tmdb_year"] = Label(extracted_year or "")
        self["info"] = Label("Select an action.")

        self["key_red"] = Label("Close")
        self["key_green"] = Label("Watch Now")
        self["key_yellow"] = Label("Add to Fav")
        self["key_blue"] = Label("Download")
        self["key_trailer"] = Label("Trailer (INFO)")

        self["tmdb_stars"] = Label(tmdb_data.get("stars", ""))
        self["tmdb_parental"] = Label(tmdb_data.get("parental", ""))
        self["tmdb_genre"] = Label("Loading genres...")
        self["tmdb_cast"] = Label("Loading cast...")
        self.cast_crew_list = []
        self["tmdb_plot"] = Label(tmdb_data.get(
            "plot", item_data.get("description", "")))

        self.picload_poster = ePicLoad()
        self.picload_poster.PictureData.get().append(self.paint_poster_cb)

        self.picload_backdrop = ePicLoad()
        self.picload_backdrop.PictureData.get().append(self.paint_backdrop_cb)

        self["actions"] = ActionMap(["SetupActions", "ColorActions", "InfobarActions", "MenuActions", "EPGSelectActions", "MovieSelectionActions", "NumberActions"], {
            "cancel": self.close_action,
            "red": self.close_action,
            "green": self.watch,
            "ok": self.watch,
            "yellow": self.toggle_fav,
            "blue": self.download,
            "info": self.play_trailer,
            "menu": self.open_cast_crew,
            "0": self.open_cast_crew,
            "play": self.play_trailer,
            "showEventInfo": self.play_trailer,
            "epg": self.play_trailer,
        }, -1)

        self.onLayoutFinish.append(self.start_loading)

    def start_loading(self):
        set_plot_text(self["tmdb_plot"], self["tmdb_plot"].getText())
        self.load_poster()
        self.check_resume_point()
        self.update_fav_status()
        self.fetch_full_tmdb()

    def check_resume_point(self):
        try:
            from .resumepoints import resumePointCache
            safe_url = self.stream_url.replace(":", "%3a")
            has_resume = False
            for key in resumePointCache.keys():
                if safe_url in key:
                    has_resume = True
                    break

            if has_resume:
                self["key_green"].setText("Resume Watching")
            else:
                self["key_green"].setText("Watch Now")
        except Exception:
            self["key_green"].setText("Watch Now")

    def update_fav_status(self):
        from .userdata import is_favorite
        cat_type = "movies" if self.media_type == "movie" else "series"
        persistent_url = self.item_data.get("_persistent_url") or self.item_data.get(
            "url") or f"stalker://{self.media_type}/{self.item_data.get('stream_id')}"

        if is_favorite(cat_type, persistent_url, api_client=self.api_client):
            self["key_yellow"].setText("Remove Fav")
            self["fav_icon"].show()
        else:
            self["key_yellow"].setText("Add to Fav")
            self["fav_icon"].hide()

    def toggle_fav(self):
        from .userdata import toggle_favorite
        cat_type = "movies" if self.media_type == "movie" else "series"
        toggle_favorite(cat_type, self.item_data, api_client=self.api_client)
        self.update_fav_status()

    def fetch_full_tmdb(self):
        raw_name = self.item_data.get("name", "Unknown")
        threading.Thread(target=self._tmdb_worker, args=(raw_name,)).start()

    def _tmdb_worker(self, raw_name):
        from Components.config import config

        if self.media_type == "series":
            s_info = clean_series_title_and_info(raw_name)
            clean_name = s_info["clean_title"]
            year = s_info.get("year")
        else:
            clean_name, year = get_clean_title_and_year(raw_name)

        log_tmdb(
            f"BEFORE: '{raw_name}' ---> AFTER: '{clean_name}' | Year: '{year or 'None'}' | Type: '{self.media_type}'")

        cache_file = os.path.join(storage.imovie_folder, f"{clean_name}.json")
        details = None

        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    details = json.load(f)
                    log_tmdb(f"Cache hit: Loaded details from {cache_file}")
            except Exception as e:
                log_tmdb(f"Cache read error for {cache_file}: {e}")

        if not details:
            from .utils import read_tmdb_api_key
            tmdb_key = read_tmdb_api_key()

            try:
                tmdb_lang = config.plugins.LukaTV.tmdb_language.value
            except Exception:
                tmdb_lang = "en-US"

            search_type = "tv" if self.media_type == "series" else "movie"
            query_encoded = urllib.parse.quote(clean_name)
            year_param = f"&year={year}" if (year and search_type == "movie") else (
                f"&first_air_date_year={year}" if (year and search_type == "tv") else "")
            url = f"https://api.themoviedb.org/3/search/{search_type}?api_key={tmdb_key}&query={query_encoded}&language={tmdb_lang}{year_param}"

            log_tmdb(f"TMDB query: {url.replace(tmdb_key, '***')}")

            try:
                from .user_agents import get_global_user_agent
                req = urllib.request.Request(
                    url, headers={"User-Agent": get_global_user_agent()})
                res = urllib.request.urlopen(req, timeout=4).read()
                data = json.loads(res.decode('utf-8'))

                # Fallback: if year search returned 0 results, retry without year
                if not data.get("results") and year_param:
                    fallback_url = f"https://api.themoviedb.org/3/search/{search_type}?api_key={tmdb_key}&query={query_encoded}&language={tmdb_lang}"
                    log_tmdb(
                        f"0 results with year {year}. Retrying without year constraint: {fallback_url.replace(tmdb_key, '***')}")
                    req_fb = urllib.request.Request(
                        fallback_url, headers={"User-Agent": get_global_user_agent()})
                    res_fb = urllib.request.urlopen(req_fb, timeout=4).read()
                    data = json.loads(res_fb.decode('utf-8'))

                if data.get("results"):
                    best = data["results"][0]
                    item_id = best.get("id")
                    best_title = best.get("title") or best.get("name")
                    best_date = best.get(
                        "release_date") or best.get("first_air_date")
                    log_tmdb(
                        f"Match found: id={item_id}, title='{best_title}', date='{best_date}', total={len(data.get('results', []))}")

                    details_url = f"https://api.themoviedb.org/3/{search_type}/{item_id}?api_key={tmdb_key}&append_to_response=credits,videos&language={tmdb_lang}"
                    req_d = urllib.request.Request(
                        details_url, headers={"User-Agent": get_global_user_agent()})
                    res_d = urllib.request.urlopen(req_d, timeout=4).read()
                    details = json.loads(res_d.decode('utf-8'))

                    try:
                        with open(cache_file, "w", encoding="utf-8") as f:
                            json.dump(details, f, indent=4, ensure_ascii=False)
                        log_tmdb(f"Saved details to cache: {cache_file}")
                    except Exception as e:
                        log_tmdb(f"Failed to save cache file: {e}")
                else:
                    log_tmdb(f"No TMDB results found for query='{clean_name}'")
            except Exception as e:
                log_tmdb(f"TMDB request exception: {e}")

        if details:
            genres = ", ".join([g.get("name")
                               for g in details.get("genres", [])])
            credits_obj = details.get("credits", {}) or {}
            cast_list = credits_obj.get("cast", []) or []
            crew_list = credits_obj.get("crew", []) or []
            cast = "Cast: " + ", ".join([c.get("name")
                                        for c in cast_list[:6] if c.get("name")]) if cast_list else ""
            people_entries = []
            for cr in crew_list:
                if cr.get("job") in ("Director", "Writer", "Creator") and cr.get("name"):
                    people_entries.append({
                        "id": cr.get("id"),
                        "name": cr.get("name"),
                        "role": cr.get("job"),
                    })
                    if len(people_entries) >= 4:
                        break
            for c in cast_list[:12]:
                if c.get("name"):
                    people_entries.append({
                        "id": c.get("id"),
                        "name": c.get("name"),
                        "role": c.get("character") or "Actor",
                    })
            plot = details.get("overview", "")

            rel_date = details.get("release_date") or details.get(
                "first_air_date") or ""
            tmdb_year = rel_date[:4] if len(
                rel_date) >= 4 else (self.extracted_year or "")

            # Extract trailer from TMDB videos
            videos = details.get("videos", {}).get("results", [])
            trailer_key = None
            for v in videos:
                if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("official") is True and v.get("key"):
                    trailer_key = v.get("key")
                    break
            if not trailer_key:
                for v in videos:
                    if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("key"):
                        trailer_key = v.get("key")
                        break
            if not trailer_key and videos:
                for v in videos:
                    if v.get("site") == "YouTube" and v.get("key"):
                        trailer_key = v.get("key")
                        break
            if trailer_key:
                self.trailer_key = trailer_key

            backdrop_path = details.get("backdrop_path")
            backdrop_url = f"https://image.tmdb.org/t/p/w1280{backdrop_path}" if backdrop_path else ""

            reactor.callFromThread(
                self._update_extended_ui, genres, cast, plot, tmdb_year, people_entries)

            if backdrop_url:
                self._download_backdrop(backdrop_url)

    def _update_extended_ui(self, genres, cast, plot, year="", people_entries=None):
        if genres:
            self["tmdb_genre"].setText(genres)
        if cast:
            self["tmdb_cast"].setText(cast)
        if people_entries is not None:
            self.cast_crew_list = people_entries
        if plot and not self["tmdb_plot"].getText():
            set_plot_text(self["tmdb_plot"], plot)
        if year and not self["tmdb_year"].getText():
            self["tmdb_year"].setText(year)
        if self.cast_crew_list and "info" in self and self["info"]:
            self["info"].setText("OK: Watch  |  INFO: Trailer  |  MENU / 0: Cast & Crew")

    def open_cast_crew(self):
        if not getattr(self, "cast_crew_list", None):
            if "info" in self and self["info"]:
                self["info"].setText("Cast details still loading...")
            return
        from .trending import open_cast_picker
        open_cast_picker(self.session, self.cast_crew_list, api_client=self.api_client)

    def play_trailer(self):
        if getattr(self, "_is_resolving_trailer", False):
            self["info"].setText("Trailer is already loading...")
            return

        trailer_ref = getattr(self, "trailer_key", None)
        if not trailer_ref:
            prov_trailer = self.item_data.get(
                "trailer") or self.item_data.get("youtube_trailer") or ""
            if prov_trailer and str(prov_trailer).strip().lower() not in ("", "0", "none", "false", "null", "undefined"):
                trailer_ref = prov_trailer

        search_query = None
        if not trailer_ref:
            raw_title = getattr(self, "clean_name",
                                "") or self.item_data.get("name", "")
            if raw_title:
                year_part = getattr(self, "extracted_year",
                                    "") or self["tmdb_year"].getText() or ""
                search_query = f"{raw_title} {year_part} trailer".strip()

        if not trailer_ref and not search_query:
            from Screens.MessageBox import MessageBox
            self.session.open(
                MessageBox,
                "No trailer available for this title.",
                MessageBox.TYPE_INFO,
                timeout=4
            )
            return

        self._is_resolving_trailer = True
        self["info"].setText("Resolving trailer stream...")
        threading.Thread(target=self._resolve_and_play_trailer,
                         args=(trailer_ref, search_query)).start()

    def _resolve_and_play_trailer(self, trailer_ref, search_query=None):
        stream_url = None
        err_msg = ""
        video_id = None
        target_url = None

        log_trailer(
            f"Start resolving trailer for '{getattr(self, 'clean_name', 'Unknown')}': ref={trailer_ref}, query={search_query}")

        # Check if direct media URL (.mp4, .m3u8, .mkv, .ts)
        if trailer_ref and str(trailer_ref).startswith(("http://", "https://")) and any(ext in str(trailer_ref).lower() for ext in (".mp4", ".m3u8", ".mkv", ".ts")):
            stream_url = str(trailer_ref)
            log_trailer(f"Direct stream link detected: {stream_url}")

        if not stream_url:
            if trailer_ref:
                t_str = str(trailer_ref).strip()
                # Extract 11-char YouTube ID (handles watch?v=, youtu.be/, embed/, v/, or raw ID)
                m = re.search(
                    r"(?:v=|\/embed\/|\/v\/|youtu\.be\/|^)([A-Za-z0-9_-]{11})(?:[?&/]|$)", t_str)
                if m:
                    video_id = m.group(1)
                    target_url = f"https://www.youtube.com/watch?v={video_id}"
                elif t_str.startswith(("http://", "https://")):
                    target_url = t_str
                else:
                    video_id = t_str
                    target_url = f"https://www.youtube.com/watch?v={video_id}"
            elif search_query:
                target_url = f"ytsearch1:{search_query}"

            log_trailer(f"Target YouTube URL: {target_url} (ID: {video_id})")

        # Format string for yt-dlp & youtube-dl:
        # Request progressive stream with both audio and video up to 1080p, avoiding dual-stream DASH manifests
        fmt_progressive = "b[height<=1080]/best[vcodec!=none][acodec!=none][height<=1080]/b/best[vcodec!=none][acodec!=none]/best"

        # Tier 1: yt-dlp CLI binary (/usr/bin/yt-dlp or in PATH)
        if not stream_url and target_url:
            ytdlp_bin = shutil.which(
                "yt-dlp") or ("/usr/bin/yt-dlp" if os.path.exists("/usr/bin/yt-dlp") else None)
            if ytdlp_bin:
                try:
                    cmd = [
                        ytdlp_bin,
                        "-g",
                        "--no-playlist",
                        "--no-warnings",
                        "-f", fmt_progressive,
                        target_url
                    ]
                    log_trailer(f"Tier 1: Running {' '.join(cmd)}")
                    res = subprocess.run(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=18)
                    if res.returncode == 0 and res.stdout.strip():
                        for line in res.stdout.splitlines():
                            line = line.strip()
                            if line.startswith(("http://", "https://")):
                                stream_url = line
                                log_trailer(
                                    f"Tier 1 (yt-dlp CLI) SUCCESS: {stream_url[:80]}...")
                                break
                    else:
                        err_out = res.stderr.strip(
                        ) or f"exit code {res.returncode}"
                        log_trailer(
                            f"Tier 1 (yt-dlp CLI) failed: {err_out[:120]}")
                        err_msg = err_out
                except Exception as e:
                    log_trailer(f"Tier 1 (yt-dlp CLI) exception: {e}")
                    err_msg = str(e)

        # Tier 2: yt_dlp Python Module (import yt_dlp)
        if not stream_url and target_url:
            try:
                import yt_dlp  # type: ignore
                ydl_opts = {
                    'format': fmt_progressive,
                    'quiet': True,
                    'no_warnings': True,
                    'noplaylist': True,
                    'skip_download': True,
                }
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(target_url, download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    if info:
                        if info.get('url'):
                            stream_url = info['url']
                        elif info.get('requested_formats'):
                            stream_url = info['requested_formats'][0].get(
                                'url')
                        elif info.get('formats'):
                            prog = [
                                f for f in info['formats']
                                if f.get('url') and f.get('vcodec') != 'none' and f.get('acodec') != 'none'
                            ]
                            if prog:
                                stream_url = max(prog, key=lambda f: int(
                                    f.get('height') or 0)).get('url')
                            else:
                                for f in reversed(info['formats']):
                                    if f.get('url'):
                                        stream_url = f.get('url')
                                        break
                if stream_url:
                    log_trailer(
                        f"Tier 2 (yt_dlp module) SUCCESS: {stream_url[:80]}...")
            except Exception as e:
                log_trailer(f"Tier 2 (yt_dlp module) exception: {e}")
                if not err_msg:
                    err_msg = str(e)

        # Tier 3: youtube-dl CLI binary (/usr/bin/youtube-dl or in PATH)
        if not stream_url and target_url:
            ytdl_bin = shutil.which(
                "youtube-dl") or ("/usr/bin/youtube-dl" if os.path.exists("/usr/bin/youtube-dl") else None)
            if ytdl_bin:
                try:
                    cmd = [
                        ytdl_bin,
                        "-g",
                        "--no-playlist",
                        "--no-warnings",
                        "-f", "best[height<=1080][ext=mp4]/best[vcodec!=none][acodec!=none]/best",
                        target_url
                    ]
                    log_trailer(f"Tier 3: Running {' '.join(cmd)}")
                    res = subprocess.run(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=18)
                    if res.returncode == 0 and res.stdout.strip():
                        for line in res.stdout.splitlines():
                            line = line.strip()
                            if line.startswith(("http://", "https://")):
                                stream_url = line
                                log_trailer(
                                    f"Tier 3 (youtube-dl CLI) SUCCESS: {stream_url[:80]}...")
                                break
                    else:
                        err_out = res.stderr.strip(
                        ) or f"exit code {res.returncode}"
                        log_trailer(
                            f"Tier 3 (youtube-dl CLI) failed: {err_out[:120]}")
                except Exception as e:
                    log_trailer(f"Tier 3 (youtube-dl CLI) exception: {e}")

        # Tier 4: youtube_dl Python Module (import youtube_dl)
        if not stream_url and target_url:
            try:
                import youtube_dl  # type: ignore
                ydl_opts = {
                    'format': 'best[height<=1080][ext=mp4]/best[vcodec!=none][acodec!=none]/best',
                    'quiet': True,
                    'no_warnings': True,
                    'noplaylist': True,
                    'skip_download': True,
                }
                with youtube_dl.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(target_url, download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    if info:
                        if info.get('url'):
                            stream_url = info['url']
                        elif info.get('formats'):
                            prog = [
                                f for f in info['formats']
                                if f.get('url') and f.get('vcodec') != 'none' and f.get('acodec') != 'none'
                            ]
                            if prog:
                                stream_url = max(prog, key=lambda f: int(
                                    f.get('height') or 0)).get('url')
                if stream_url:
                    log_trailer(
                        f"Tier 4 (youtube_dl module) SUCCESS: {stream_url[:80]}...")
            except Exception as e:
                log_trailer(f"Tier 4 (youtube_dl module) exception: {e}")

        # Tier 5: Enigma2 YouTube Plugin (YouTubeVideoUrl)
        if not stream_url and video_id:
            try:
                from Components.config import config
                section = getattr(config.plugins, "YouTube", None)
                if section is None or any(not hasattr(section, field) for field in ("maxResolution", "searchLanguage", "useDashMP4")):
                    try:
                        from Plugins.Extensions.YouTube import YouTubeUi  # type: ignore # noqa: F401
                    except Exception:
                        pass
                from Plugins.Extensions.YouTube.YouTubeVideoUrl import YouTubeVideoUrl  # type: ignore
                resolver = YouTubeVideoUrl()
                res_url = resolver.extract(video_id)
                if res_url:
                    stream_url = str(res_url)
                    log_trailer(
                        f"Tier 5 (Enigma2 YouTube plugin) SUCCESS: {stream_url[:80]}...")
            except Exception as e:
                log_trailer(f"Tier 5 (Enigma2 YouTube plugin) exception: {e}")

        # Tier 6: pytubefix fallback
        if not stream_url and target_url:
            try:
                from pytubefix import YouTube  # type: ignore
                yt = YouTube(target_url if target_url.startswith(
                    "http") else f"https://www.youtube.com/watch?v={video_id}")
                streaming_data = yt.vid_info.get("streamingData", {})
                formats = streaming_data.get("formats", [])
                if formats:
                    best = max(formats, key=lambda f: int(
                        f.get("height", 0) or 0), default=None)
                    if best and best.get("url"):
                        stream_url = best.get("url")
                        log_trailer(
                            f"Tier 6 (pytubefix) SUCCESS: {stream_url[:80]}...")
            except Exception as e:
                log_trailer(f"Tier 6 (pytubefix) exception: {e}")

        if stream_url:
            reactor.callFromThread(self._launch_trailer_player, stream_url)
        else:
            reactor.callFromThread(self._notify_trailer_error, err_msg)

    def _launch_trailer_player(self, stream_url):
        self._is_resolving_trailer = False
        self["info"].setText("Select an action.")
        from .player import LukaTVPlayer
        from Components.config import config
        player_type = config.plugins.LukaTV.player_vod.value
        title_text = f"{self['title_label'].getText()} - Trailer"
        self.session.open(
            LukaTVPlayer,
            title=title_text,
            stream_url=stream_url,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            picon_url=self.item_data.get("poster") or "",
            stream_type="movie",
            stream_id="trailer",
            playlist=[{"name": title_text, "url": stream_url}],
            current_index=0,
            api_client=None,
            player_type=player_type
        )

    def _notify_trailer_error(self, err=""):
        self._is_resolving_trailer = False
        self["info"].setText("Select an action.")
        from Screens.MessageBox import MessageBox
        msg = "Could not resolve trailer stream."
        if err:
            msg += f"\n({err[:100]})"
        msg += "\nEnsure python3-yt-dlp or YouTube plugin is working."
        self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=5)

    def load_poster(self):
        from .asset_generator import get_default_card_path
        poster_url = self.item_data.get(
            "poster") or self.item_data.get("stream_icon") or self.item_data.get("series_poster")
        raw_name = self.item_data.get("name", "Unknown")
        fallback_path = get_default_card_path()

        if poster_url:
            cached_path = ""
            for cand in (raw_name, self.item_data.get("series_name", ""), self.item_data.get("clean_name", "")):
                if not cand:
                    continue
                try:
                    cp = get_image_path(poster_url, cand, "poster")
                    if cp and os.path.exists(cp) and os.path.getsize(cp) > 100:
                        cached_path = cp
                        break
                except Exception:
                    pass
            if cached_path:
                self._decode_poster(cached_path)
            else:
                local_path = get_image_path(poster_url, self.item_data.get("series_name") or raw_name, "poster")
                self._decode_poster(fallback_path)
                download_image(poster_url, self.item_data.get("series_name") or raw_name,
                               self.on_poster_downloaded, "poster", local_path)
        else:
            self._decode_poster(fallback_path)

    def on_poster_downloaded(self, local_path):
        self._decode_poster(local_path)

    def _decode_poster(self, path):
        if not (path and os.path.exists(path) and os.path.getsize(path) > 100):
            from .asset_generator import get_default_card_path
            path = get_default_card_path()
        if path and os.path.exists(path):
            if "poster" in self and self["poster"].instance:
                sz = self["poster"].instance.size()
                pw = sz.width() or scale_coord(300)
                ph = sz.height() or scale_coord(450)
            else:
                pw, ph = scale_coord(300), scale_coord(450)
            self.picload_poster.setPara((pw, ph, 1, 1, False, 1, "#00000000"))
            self.picload_poster.startDecode(path)

    def paint_poster_cb(self, picInfo=None):
        ptr = self.picload_poster.getData()
        if ptr:
            self["poster"].instance.setPixmap(ptr)
            if hasattr(self["poster"].instance, "setScale"):
                self["poster"].instance.setScale(1)
            self["poster"].show()

    def _download_backdrop(self, url):
        raw_name = self.item_data.get("name", "Unknown")
        from .image_cache import download_image
        download_image(url, raw_name, self._show_backdrop, "backdrop")

    def _show_backdrop(self, path):
        if path and os.path.exists(path) and os.path.getsize(path) > 100:
            if "backdrop" in self and self["backdrop"].instance:
                sz = self["backdrop"].instance.size()
                bw = sz.width() or scale_coord(1280)
                bh = sz.height() or scale_coord(720)
            else:
                bw, bh = scale_coord(1280), scale_coord(720)
            self.picload_backdrop.setPara(
                (bw, bh, 1, 1, False, 1, "#00000000"))
            self.picload_backdrop.startDecode(path)

    def paint_backdrop_cb(self, picInfo=None):
        ptr = self.picload_backdrop.getData()
        if ptr:
            self["backdrop"].instance.setPixmap(ptr)
            if hasattr(self["backdrop"].instance, "setScale"):
                self["backdrop"].instance.setScale(1)
            self["backdrop"].show()

    def watch(self):
        self.close(True)

    def close_action(self):
        self.close(False)

    def download(self):
        ext = "mp4" if self.media_type == "series" else "mkv"
        filename = f"{self.item_data.get('name', 'video').replace(' ', '_')}.{ext}"
        DownloadEngine.add_job(self.stream_url, filename,
                               self.item_data.get("name", "Unknown"))

        from Screens.MessageBox import MessageBox
        self.session.openWithCallback(
            lambda x: self.close(False),
            MessageBox,
            f"Added to Download Manager:\n{filename}",
            MessageBox.TYPE_INFO,
            timeout=3
        )
