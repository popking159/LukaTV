import json
import os
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from enigma import eListboxPythonMultiContent, ePicLoad, gFont, RT_HALIGN_LEFT, RT_VALIGN_CENTER  # type: ignore
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from .image_cache import download_image, get_image_path
from .res_utils import scale_coord
from .storage import set_plot_text
from .updater import safe_call_from_thread
from .utils import get_ssl_context, read_tmdb_api_key

_TRENDING_CACHE = {}  # (lang, win) -> (timestamp, result_dict)
_TRENDING_CACHE_TTL = 900  # 15 minutes
_ACCOUNT_INDEX_CACHE = {}  # account_key -> (timestamp, idx_dict)
_ACCOUNT_INDEX_TTL = 600  # 10 minutes

_RE_EXT = re.compile(r"(?i)\.(mkv|mp4|avi|ts|m3u8|mov|wmv|iso|flv)$")
_RE_BRACKETS = re.compile(r"\[[^\]]*\]|\([^)]*\)")
_RE_PREFIX = re.compile(
    r"^(?:(?:AR|EN|FR|DE|ES|IT|TR|RU|NL|PT|PL|RO|GR|AL|HE|FA|KU|UK|US|IN|HI|CH|CN|JA|KO|VIP|VOD|TOP|NEW|MULTI|VOSTFR|VF|VO|SUB|DUB|4K|UHD|FHD|HD|SD|HEVC)\s*[-:|★•_~/]+\s*)+",
    re.IGNORECASE,
)
_RE_YEAR = re.compile(r"(?:\s+|^)(?:19\d{2}|20\d{2})(?:\s+|$)")
_RE_QUALITY = re.compile(
    r"(?i)\b(?:4k|uhd|fhd|hd|sd|hevc|h265|h264|x265|x264|web-dl|webrip|bluray|bdrip|dvdrip|hdrip|multi|vostfr|vf|vo|sub|dub|remux|1080p|720p|2160p|مترجم|مدبلج|مسلسل|فيلم|حصريا|كامل|جودة|نسخة|اصلية)\b"
)
_RE_SE_TAIL = re.compile(
    r"(?i)\s*[-:|/]?\s*\b(?:s\d{1,2}\s*e\d{1,2}|s\d{1,2}|e\d{1,2}|season\s*\d{1,2}|episode\s*\d{1,2}|\d{1,2}x\d{1,2})\b.*$"
)
_RE_SPACES = re.compile(r"\s+")


def _get_theme():
    from Components.config import config
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


def _get_tmdb_lang():
    from Components.config import config
    try:
        return config.plugins.LukaTV.tmdb_language.value
    except Exception:
        return "en-US"


def _fetch_json(url, timeout=6):
    req = urllib.request.Request(
        url, headers={"User-Agent": "LukaTV-Enigma2/1.0"})
    ctx = get_ssl_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def norm_match_title(raw):
    """Fast pure in-memory title normalizer (zero disk I/O / zero logging)."""
    if not raw:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    s = _RE_EXT.sub("", s)
    s = _RE_PREFIX.sub("", s)
    s = _RE_BRACKETS.sub(" ", s)
    s = _RE_SE_TAIL.sub(" ", s)
    s = _RE_QUALITY.sub(" ", s)
    s = _RE_YEAR.sub(" ", s)
    s = _RE_PREFIX.sub("", s)
    s = s.lower().replace("&", " and ")
    try:
        if not s.isascii():
            s = unicodedata.normalize("NFD", s)
            s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    except Exception:
        pass
    s = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in s)
    s = _RE_SPACES.sub(" ", s).strip()
    return s


def fetch_tmdb_trending(time_window="week", force=False):
    """Fetches TMDB trending movies & series (pages 1-2 each) in parallel with 15-min cache."""
    key = (read_tmdb_api_key() or "").strip()
    if not key:
        return {"ok": False, "no_key": True, "items": [], "error": "No TMDB API key configured."}

    lang = _get_tmdb_lang()
    win = "day" if time_window == "day" else "week"
    cache_key = (lang, win)
    now = time.time()
    if not force:
        cached = _TRENDING_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _TRENDING_CACHE_TTL:
            return cached[1]

    def _make_url(m_type, page):
        return (
            f"https://api.themoviedb.org/3/trending/{m_type}/{win}"
            f"?api_key={urllib.parse.quote(key)}&language={urllib.parse.quote(lang)}&page={page}"
        )

    targets = [("movie", 1), ("movie", 2), ("tv", 1), ("tv", 2)]
    raw_results = {}

    def _worker(m_type, page):
        try:
            res = _fetch_json(_make_url(m_type, page), timeout=6)
            raw_results[(m_type, page)] = res.get("results", []) if isinstance(res, dict) else []
        except Exception:
            raw_results[(m_type, page)] = []

    threads = [threading.Thread(target=_worker, args=(mt, pg), daemon=True) for mt, pg in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=7.5)

    seen = set()
    items = []
    for mt, pg in targets:
        for r in raw_results.get((mt, pg), []):
            if not isinstance(r, dict) or not r.get("id"):
                continue
            k = (mt, str(r["id"]))
            if k in seen:
                continue
            seen.add(k)
            title = r.get("title") or r.get("name") or ""
            orig_title = r.get("original_title") or r.get("original_name") or title
            rel = str(r.get("release_date") or r.get("first_air_date") or "")
            year = rel[:4] if len(rel) >= 4 else ""
            va = r.get("vote_average")
            rating = f"{float(va):.1f}" if va else ""
            poster_path = r.get("poster_path") or ""
            backdrop_path = r.get("backdrop_path") or ""
            items.append({
                "id": str(r["id"]),
                "media_type": mt,
                "kind": "SERIES" if mt == "tv" else "MOVIE",
                "title": title,
                "original_title": orig_title,
                "year": year,
                "release_date": rel,
                "rating": rating,
                "vote_average": float(va) if va else 0.0,
                "popularity": float(r.get("popularity") or 0.0),
                "overview": r.get("overview") or "",
                "poster_path": poster_path,
                "backdrop_path": backdrop_path,
                "poster": f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else "",
                "backdrop": f"https://image.tmdb.org/t/p/w1280{backdrop_path}" if backdrop_path else "",
            })

    if not items:
        return {"ok": False, "no_key": False, "items": [], "error": "No trending items returned by TMDB."}

    items.sort(key=lambda x: x["popularity"], reverse=True)
    result = {"ok": True, "no_key": False, "time_window": win, "items": items}
    _TRENDING_CACHE[cache_key] = (now, result)
    return result


def _safe_fetch_catalog(api_client, method_name):
    fn = getattr(api_client, method_name, None)
    if not fn:
        return []
    for arg in ("all", None):
        try:
            res = fn(arg)
            if isinstance(res, list) and res:
                return res
        except Exception:
            continue
    try:
        res = fn()
        if isinstance(res, list):
            return res
    except Exception:
        pass
    return []


def build_account_match_index(api_client, force=False):
    """Builds cached TMDB-ID & normalized-title lookup tables in parallel (zero disk logging)."""
    idx = {
        "by_tmdb_movie": {},
        "by_tmdb_tv": {},
        "by_title_movie": {},
        "by_title_tv": {},
    }
    if not api_client:
        return idx

    acc_key = getattr(api_client, "account_key", None) or id(api_client)
    now = time.time()
    if not force:
        cached = _ACCOUNT_INDEX_CACHE.get(acc_key)
        if cached and (now - cached[0]) < _ACCOUNT_INDEX_TTL:
            return cached[1]

    fetched = {"movies": [], "series": []}

    def _fetch_movies():
        fetched["movies"] = _safe_fetch_catalog(api_client, "get_vod_streams")

    def _fetch_series():
        fetched["series"] = _safe_fetch_catalog(api_client, "get_series")

    tm = threading.Thread(target=_fetch_movies, daemon=True)
    ts = threading.Thread(target=_fetch_series, daemon=True)
    tm.start()
    ts.start()
    tm.join(timeout=20)
    ts.join(timeout=20)

    def _populate(items_list, is_tv):
        tmdb_map = idx["by_tmdb_tv"] if is_tv else idx["by_tmdb_movie"]
        title_map = idx["by_title_tv"] if is_tv else idx["by_title_movie"]
        for item in (items_list or ()):
            if not isinstance(item, dict):
                continue
            name = item.get("name") or ""
            if not name:
                continue
            tmdb_id = str(item.get("tmdb") or item.get("tmdb_id") or "").strip()
            if tmdb_id and tmdb_id != "0" and tmdb_id not in tmdb_map:
                tmdb_map[tmdb_id] = item
            norm = norm_match_title(name)
            if norm and norm not in title_map:
                title_map[norm] = item

    _populate(fetched["movies"], False)
    _populate(fetched["series"], True)
    _ACCOUNT_INDEX_CACHE[acc_key] = (now, idx)
    return idx


def match_tmdb_to_account(t_item, idx):
    """Matches a TMDB trending/credit item to an item in the active account."""
    if not t_item or not idx:
        return None
    is_tv = t_item.get("media_type") == "tv"
    tmdb_map = idx.get("by_tmdb_tv" if is_tv else "by_tmdb_movie", {})
    title_map = idx.get("by_title_tv" if is_tv else "by_title_movie", {})

    tid = str(t_item.get("id") or "").strip()
    if tid and tid in tmdb_map:
        return tmdb_map[tid]

    for cand in (t_item.get("title"), t_item.get("original_title")):
        if not cand:
            continue
        k = norm_match_title(cand)
        if k and k in title_map:
            return title_map[k]
    return None


def fetch_tmdb_person(person_id=None, person_name=""):
    """Fetches TMDB person biography and top 12 combined movie/TV credits."""
    key = (read_tmdb_api_key() or "").strip()
    if not key:
        return {"error": "Set your TMDB API key in Settings to view person biography & top works."}

    lang = _get_tmdb_lang()
    pid = person_id

    if not pid and person_name:
        try:
            s_url = (
                f"https://api.themoviedb.org/3/search/person"
                f"?api_key={urllib.parse.quote(key)}&language={urllib.parse.quote(lang)}"
                f"&query={urllib.parse.quote(person_name)}"
            )
            s_res = _fetch_json(s_url, timeout=15)
            results = s_res.get("results", []) if isinstance(s_res, dict) else []
            if results and results[0].get("id"):
                pid = results[0]["id"]
        except Exception:
            pass

    if not pid:
        return {"error": "Person not found on TMDB."}

    try:
        det_url = (
            f"https://api.themoviedb.org/3/person/{pid}"
            f"?api_key={urllib.parse.quote(key)}&language={urllib.parse.quote(lang)}"
            f"&append_to_response=combined_credits"
        )
        det = _fetch_json(det_url, timeout=15)
    except Exception as e:
        return {"error": f"Could not load person details: {e}"}

    if not isinstance(det, dict) or det.get("success") is False:
        return {"error": "Could not load person details from TMDB."}

    bio = det.get("biography") or ""
    if lang != "en-US" and not bio:
        try:
            en_url = (
                f"https://api.themoviedb.org/3/person/{pid}"
                f"?api_key={urllib.parse.quote(key)}&language=en-US"
            )
            en_det = _fetch_json(en_url, timeout=15)
            if isinstance(en_det, dict) and en_det.get("biography"):
                bio = en_det["biography"]
        except Exception:
            pass

    cc = det.get("combined_credits") or {}
    raw_cast = cc.get("cast") if isinstance(cc.get("cast"), list) else []
    raw_crew = cc.get("crew") if isinstance(cc.get("crew"), list) else []
    prefer_directing = str(det.get("known_for_department") or "").lower() == "directing"

    dedup = {}

    def _add_work(w, role_label, is_priority):
        if not isinstance(w, dict) or not w.get("id"):
            return
        m_type = "tv" if w.get("media_type") == "tv" else "movie"
        k = (m_type, str(w["id"]))
        title = w.get("title") or w.get("name") or ""
        if not title:
            return
        rel = str(w.get("release_date") or w.get("first_air_date") or "")
        year = rel[:4] if len(rel) >= 4 else ""
        vc = float(w.get("vote_count") or 0)
        pop = float(w.get("popularity") or 0)
        va = float(w.get("vote_average") or 0)
        score = ((2 if vc >= 50 else 1) * pop) + (va * 6) + (25 if is_priority else 0)
        prev = dedup.get(k)
        if not prev or score > prev["_score"]:
            poster_path = w.get("poster_path") or ""
            dedup[k] = {
                "id": str(w["id"]),
                "media_type": m_type,
                "title": title,
                "original_title": w.get("original_title") or w.get("original_name") or title,
                "year": year,
                "rating": f"{va:.1f}" if va > 0 else "",
                "poster": f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else "",
                "overview": w.get("overview") or "",
                "role": role_label or "",
                "_score": score,
            }

    for w in raw_cast:
        _add_work(w, (w.get("character") if isinstance(w, dict) else "") or "Actor", not prefer_directing)
    for w in raw_crew:
        if isinstance(w, dict) and (
            w.get("job") in ("Director", "Writer", "Creator")
            or w.get("department") == "Directing"
        ):
            _add_work(w, w.get("job") or "Director", prefer_directing)

    top_works = sorted(dedup.values(), key=lambda x: x["_score"], reverse=True)[:12]
    profile = det.get("profile_path") or ""
    return {
        "id": det.get("id") or pid,
        "name": det.get("name") or person_name or "",
        "known_for": det.get("known_for_department") or "",
        "birthday": det.get("birthday") or "",
        "deathday": det.get("deathday") or "",
        "place_of_birth": det.get("place_of_birth") or "",
        "biography": bio,
        "photo": f"https://image.tmdb.org/t/p/w500{profile}" if profile else "",
        "top_works": top_works,
    }


def _open_account_item(session, api_client, item_data, is_tv, t_item=None, direct=False):
    if not api_client or not item_data:
        return False
    is_stalker_series = False
    try:
        is_stalker_series = (
            str(item_data.get("is_series", "0")).strip().lower() in ("1", "true", "yes")
            or int(item_data.get("has_files") or 0) > 1
        )
    except Exception:
        pass

    t_dict = t_item if isinstance(t_item, dict) else {}
    if is_tv or is_stalker_series:
        from .series import LukaSeasonsScreen
        from .userdata import add_to_history
        series_id = item_data.get("series_id") or item_data.get("stream_id")
        series_name = item_data.get("name") or t_dict.get("title") or ""
        poster = (
            item_data.get("poster")
            or item_data.get("stream_icon")
            or item_data.get("cover")
            or t_dict.get("poster")
            or ""
        )
        tmdb_payload = {}
        if t_dict:
            tmdb_payload = {
                "id": t_dict.get("id"),
                "overview": t_dict.get("overview", ""),
                "vote_average": t_dict.get("vote_average", 0.0),
                "first_air_date": t_dict.get("release_date", ""),
                "poster_path": t_dict.get("poster_path", ""),
                "backdrop_path": t_dict.get("backdrop_path", ""),
            }
        try:
            add_to_history("series", item_data, api_client=api_client)
        except Exception:
            pass
        session.open(LukaSeasonsScreen, api_client, series_id, series_name, poster, tmdb_payload)
        return True

    play_url = item_data.get("real_url") or item_data.get("url")
    if play_url and str(play_url).startswith(("stalker://", "series://")):
        play_url = None
    cmd_or_id = item_data.get("cmd") or item_data.get("stream_id")
    if not play_url and cmd_or_id and hasattr(api_client, "create_link"):
        try:
            play_url = api_client.create_link(cmd_or_id, is_live=False)
        except Exception:
            play_url = None
    if not play_url and hasattr(api_client, "stream_base") and hasattr(api_client, "username") and hasattr(api_client, "password"):
        sid = item_data.get("stream_id")
        if sid:
            ext = item_data.get("container_extension") or "mp4"
            play_url = f"{api_client.stream_base}movie/{api_client.username}/{api_client.password}/{sid}.{ext}"
    if not play_url:
        try:
            session.open(MessageBox, "Error: Unable to resolve stream URL for this item.", MessageBox.TYPE_ERROR, timeout=4)
        except Exception:
            pass
        return False

    play_item = dict(item_data)
    if not play_item.get("poster"):
        play_item["poster"] = play_item.get("stream_icon") or t_dict.get("poster") or ""
    if not play_item.get("plot") and t_dict.get("overview"):
        play_item["plot"] = t_dict.get("overview")

    try:
        from .userdata import add_to_history
        add_to_history("movies", play_item, api_client=api_client)
    except Exception:
        pass

    def _launch_player():
        from Components.config import config
        from .player import LukaTVPlayer
        try:
            player_type = config.plugins.LukaTV.player_vod.value
        except Exception:
            player_type = "4097"
        user_agent = getattr(api_client, "headers", {}).get("User-Agent", None)
        title = play_item.get("name") or t_dict.get("title") or "Movie"
        session.open(
            LukaTVPlayer,
            title=title,
            stream_url=play_url,
            user_agent=user_agent,
            picon_url=play_item.get("poster", ""),
            stream_type="movie",
            stream_id=play_item.get("stream_id", "unknown"),
            playlist=[title],
            current_index=0,
            api_client=api_client,
            player_type=player_type,
            main_title=title,
            plot=play_item.get("plot", "") or play_item.get("overview", "") or "",
        )

    if direct:
        _launch_player()
        return True

    from Components.config import config
    try:
        dl_enabled = bool(config.plugins.LukaTV.download_enabled.value)
    except Exception:
        dl_enabled = False
    try:
        tmdb_enabled = bool(config.plugins.LukaTV.tmdb_enabled.value)
    except Exception:
        tmdb_enabled = True

    if dl_enabled or tmdb_enabled:
        from .media_action import LukaMediaActionScreen
        rating_str = f"★ {t_dict['rating']}" if t_dict.get("rating") else ""
        tmdb_data = {"stars": rating_str, "parental": "", "plot": play_item.get("plot", "")}

        def _on_action_closed(watch=False, *args):
            if watch:
                _launch_player()

        session.openWithCallback(
            _on_action_closed,
            LukaMediaActionScreen,
            play_item,
            play_url,
            tmdb_data,
            "movie",
            api_client,
        )
    else:
        _launch_player()
    return True


def _build_work_row(label, work):
    res = [work]
    res.append((
        eListboxPythonMultiContent.TYPE_TEXT,
        scale_coord(18), 0, scale_coord(960), scale_coord(54),
        0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, label
    ))
    return res


def _build_trending_row(t_item, matched):
    res = [(t_item, matched)]
    prefix = "[IN ACCOUNT] " if matched else f"[{t_item['kind']}] "
    year_s = f" ({t_item['year']})" if t_item.get("year") else ""
    rate_s = f"  ★ {t_item['rating']}" if t_item.get("rating") else ""
    text = f"{prefix}{t_item['title']}{year_s}{rate_s}"
    color = 0x39FF14 if matched else (0x00E5FF if t_item["media_type"] == "tv" else 0xFFFFFF)
    res.append((
        eListboxPythonMultiContent.TYPE_TEXT,
        scale_coord(18), 0, scale_coord(980), scale_coord(52),
        0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, text, color, color
    ))
    return res


class LukaPersonFilmographyScreen(Screen):
    skin_template = """
    <screen name="LukaPersonFilmographyScreen" position="center,center" size="1920,1080" title="Person Details" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />

        <widget name="person_name" position="75,30" size="1770,70" font="Regular;50" foregroundColor="#FFFFFF" halign="left" valign="center" transparent="1" zPosition="2" />

        <!-- Left Bio Panel -->
        <eLabel position="75,120" size="760,820" backgroundColor="#11161F" cornerRadius="18" zPosition="0" />
        <widget name="person_photo" position="105,150" size="220,330" alphatest="blend" scale="1" zPosition="2" transparent="1" />
        <widget name="person_meta" position="355,150" size="450,240" font="Regular;26" foregroundColor="{theme_hex}" halign="left" valign="top" transparent="1" zPosition="2" />
        <widget name="person_bio" position="105,505" size="700,410" font="Regular;24" foregroundColor="#DCE4F2" halign="left" valign="top" transparent="1" zPosition="2" />

        <!-- Right Filmography List -->
        <eLabel position="865,120" size="980,820" backgroundColor="#11161F" cornerRadius="18" zPosition="0" />
        <widget name="works_title" position="890,138" size="930,45" font="Regular;32" foregroundColor="#FFD700" halign="left" valign="center" transparent="1" zPosition="2" />
        <widget name="works_list" position="880,195" size="950,720" scrollbarMode="showOnDemand" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel85050.png" transparent="1" zPosition="2" />

        <widget name="info" position="75,955" size="1770,40" font="Regular;26" foregroundColor="#AAAAAA" halign="center" transparent="1" zPosition="2" />

        <eLabel position="75,1000" size="260,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1044" size="260,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,1000" size="260,44" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, person_id=None, person_name="", api_client=None):
        from .asset_generator import apply_skin_background
        theme = _get_theme()
        self.skin = apply_skin_background(self.skin_template, theme).replace("{theme}", theme)
        Screen.__init__(self, session)
        self.session = session
        self._closed = False
        self.person_id = person_id
        self.person_name = person_name or "Loading..."
        self.api_client = api_client
        self.top_works = []
        self.match_index = None

        self["person_name"] = Label(self.person_name)
        self["person_photo"] = Pixmap()
        self["person_meta"] = Label("Loading TMDB profile...")
        self["person_bio"] = Label("")
        self["works_title"] = Label("Top Known Works")
        self["works_list"] = MenuList([], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["works_list"].l.setFont(0, gFont("Regular", scale_coord(26)))
        self["works_list"].l.setItemHeight(scale_coord(54))
        self["info"] = Label("OK: View details / Open if in account  |  RED / EXIT: Close")
        self["key_red"] = Label("Close")

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self._paint_photo_cb)

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.close,
            "red": self.close,
            "ok": self.open_selected_work,
        }, -1)

        self.onLayoutFinish.append(self._start_load)
        self.onClose.append(self._on_close)

    def _on_close(self):
        self._closed = True

    def _is_closed(self):
        return getattr(self, "_closed", True) or not hasattr(self, "person_name")

    def _start_load(self):
        threading.Thread(target=self._load_worker, daemon=True).start()

    def _load_worker(self):
        if self._is_closed():
            return
        data = fetch_tmdb_person(self.person_id, self.person_name)
        idx = build_account_match_index(self.api_client) if (not self._is_closed() and self.api_client) else None
        if not self._is_closed():
            safe_call_from_thread(self._apply_person_data, data, idx)

    def _apply_person_data(self, data, idx):
        if self._is_closed():
            return
        self.match_index = idx
        if not data or data.get("error"):
            self["person_meta"].setText(data.get("error", "Failed to load person.") if data else "Error.")
            return
        self["person_name"].setText(data.get("name") or self.person_name)
        meta_lines = []
        if data.get("known_for"):
            meta_lines.append(f"Department: {data['known_for']}")
        if data.get("birthday"):
            life = data["birthday"] + (f" – {data['deathday']}" if data.get("deathday") else "")
            meta_lines.append(f"Born: {life}")
        if data.get("place_of_birth"):
            meta_lines.append(f"Place: {data['place_of_birth']}")
        self["person_meta"].setText("\n".join(meta_lines))
        set_plot_text(self["person_bio"], data.get("biography") or "No biography available.")

        self.top_works = data.get("top_works") or []
        entries = []
        for w in self.top_works:
            matched = match_tmdb_to_account(w, self.match_index) if self.match_index else None
            tag = "[IN ACCOUNT] " if matched else ""
            yr = f" ({w['year']})" if w.get("year") else ""
            rt = f" ★{w['rating']}" if w.get("rating") else ""
            role = f" — {w['role']}" if w.get("role") else ""
            entries.append(_build_work_row(f"{tag}{w['title']}{yr}{rt}{role}", w))
        self["works_list"].setList(entries)

        photo_url = data.get("photo")
        if photo_url:
            local = get_image_path(photo_url, data.get("name", "person"), "poster")
            if os.path.exists(local) and os.path.getsize(local) > 100:
                self._show_photo(local)
            else:
                download_image(photo_url, data.get("name", "person"), self._show_photo, "poster", local)

    def _show_photo(self, path):
        if self._is_closed() or not hasattr(self, "picload"):
            return
        if path and os.path.exists(path):
            try:
                self.picload.setPara((scale_coord(220), scale_coord(330), 1, 1, False, 1, "#00000000"))
                self.picload.startDecode(path)
            except Exception:
                pass

    def _paint_photo_cb(self, picInfo=None):
        if self._is_closed() or "person_photo" not in self:
            return
        try:
            ptr = self.picload.getData()
            if ptr and self["person_photo"].instance:
                self["person_photo"].instance.setPixmap(ptr)
                if hasattr(self["person_photo"].instance, "setScale"):
                    self["person_photo"].instance.setScale(1)
                self["person_photo"].show()
        except Exception:
            pass

    def open_selected_work(self):
        cur = self["works_list"].getCurrent()
        if not cur:
            return
        w = cur[0]
        matched = match_tmdb_to_account(w, self.match_index) if self.match_index else None
        if matched and _open_account_item(self.session, self.api_client, matched, w.get("media_type") == "tv"):
            return
        yr = f" ({w['year']})" if w.get("year") else ""
        rt = f" | Rating: {w['rating']}" if w.get("rating") else ""
        role = f"\nRole: {w['role']}" if w.get("role") else ""
        overview = w.get("overview") or "No overview available."
        status = "\n[Not in current account]" if self.api_client else ""
        self.session.open(
            MessageBox,
            f"{w['title']}{yr}{rt}{role}{status}\n\n{overview}",
            MessageBox.TYPE_INFO
        )


def open_cast_picker(session, people_list, api_client=None):
    """Opens a ChoiceBox of cast & crew members and launches LukaPersonFilmographyScreen on selection."""
    if not people_list:
        session.open(MessageBox, "No cast or crew data available.", MessageBox.TYPE_INFO, timeout=4)
        return
    choices = []
    for p in people_list:
        name = p.get("name") or "Unknown"
        role = p.get("role") or ""
        label = f"{name} ({role})" if role else name
        choices.append((label, p))

    def _on_pick(selected):
        if selected and selected[1]:
            person = selected[1]
            session.open(
                LukaPersonFilmographyScreen,
                person_id=person.get("id"),
                person_name=person.get("name", ""),
                api_client=api_client,
            )

    session.openWithCallback(_on_pick, ChoiceBox, title="Select Cast / Crew Member", list=choices)


class LukaTrendingScreen:
    def __new__(cls, session, *args, **kwargs):
        from Components.config import config
        try:
            view_style = config.plugins.LukaTV.category_view.value
        except Exception:
            view_style = "netflix"

        if view_style in ("netflix", "vstream"):
            from .netflix_browser import LukaNetflixTrendingScreen
            return LukaNetflixTrendingScreen(session, *args, **kwargs)
        return LukaTrendingSimpleScreen(session, *args, **kwargs)


class LukaTrendingSimpleScreen(Screen):
    skin_template = """
    <screen name="LukaTrendingScreen" position="center,center" size="1920,1080" title="Trending (TMDB)" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />

        <widget name="title_label" position="75,28" size="1400,68" font="Regular;50" foregroundColor="#FFFFFF" halign="left" valign="center" transparent="1" zPosition="2" />
        <widget name="status_label" position="1350,36" size="495,50" font="Regular;28" foregroundColor="{theme_hex}" halign="right" valign="center" transparent="1" zPosition="2" />

        <!-- Left Trending List -->
        <eLabel position="75,115" size="1020,840" backgroundColor="#11161F" cornerRadius="18" zPosition="0" />
        <widget name="trending_list" position="90,130" size="990,810" scrollbarMode="showOnDemand" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel85050.png" transparent="1" zPosition="2" />

        <!-- Right Inspector Panel -->
        <eLabel position="1125,115" size="720,840" backgroundColor="#11161F" cornerRadius="18" zPosition="0" />
        <widget name="poster_img" position="1155,145" size="260,390" alphatest="blend" scale="1" zPosition="2" transparent="1" />
        <widget name="detail_title" position="1440,145" size="380,120" font="Regular;34" foregroundColor="#FFFFFF" halign="left" valign="top" transparent="1" zPosition="2" />
        <widget name="detail_meta" position="1440,280" size="380,110" font="Regular;26" foregroundColor="#FFD700" halign="left" valign="top" transparent="1" zPosition="2" />
        <widget name="match_badge" position="1440,405" size="380,50" font="Regular;26" foregroundColor="#39FF14" halign="left" valign="center" transparent="1" zPosition="2" />
        <widget name="detail_plot" position="1155,565" size="660,360" font="Regular;26" foregroundColor="#DCE4F2" halign="left" valign="top" transparent="1" zPosition="2" />

        <!-- Footer Keys -->
        <eLabel position="75,985" size="280,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1031" size="280,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,985" size="280,46" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="385,985" size="320,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="385,1031" size="320,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="385,985" size="320,46" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="735,985" size="380,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="735,1031" size="380,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="735,985" size="380,46" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="1145,985" size="320,52" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="1145,1031" size="320,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="1145,985" size="320,46" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    FILTERS = [
        ("all", "Filter: All"),
        ("account", "Filter: In Account"),
        ("movie", "Filter: Movies"),
        ("tv", "Filter: Series"),
    ]

    def __init__(self, session, api_client=None):
        from .asset_generator import apply_skin_background
        theme = _get_theme()
        self.skin = apply_skin_background(self.skin_template, theme).replace("{theme}", theme)
        Screen.__init__(self, session)
        self._closed = False
        self.session = session
        self.api_client = api_client
        self.time_window = "week"
        self.filter_idx = 0
        self.all_trending = []
        self.match_index = None
        self._last_poster = None

        self["title_label"] = Label("Trending This Week (TMDB)")
        self["status_label"] = Label("Loading...")
        self["trending_list"] = MenuList([], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["trending_list"].l.setFont(0, gFont("Regular", scale_coord(28)))
        self["trending_list"].l.setItemHeight(scale_coord(52))
        self["trending_list"].onSelectionChanged.append(self._on_selection_changed)

        self["poster_img"] = Pixmap()
        self["detail_title"] = Label("")
        self["detail_meta"] = Label("")
        self["match_badge"] = Label("")
        self["detail_plot"] = Label("")

        self["key_red"] = Label("Close")
        self["key_green"] = Label("Play / Details")
        self["key_yellow"] = Label(self.FILTERS[0][1])
        self["key_blue"] = Label("Window: Week")

        self.picload = ePicLoad()
        self.picload.PictureData.get().append(self._paint_poster_cb)

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.close,
            "red": self.close,
            "ok": self.open_current,
            "green": self.open_current,
            "yellow": self.cycle_filter,
            "blue": self.toggle_window,
        }, -1)

        self.onLayoutFinish.append(self._start_fetch)
        self.onClose.append(self._on_close)

    def _on_close(self):
        self._closed = True

    def _is_closed(self):
        return getattr(self, "_closed", True) or not hasattr(self, "time_window")

    def _start_fetch(self):
        if self._is_closed():
            return
        self["status_label"].setText("Loading TMDB trending...")
        win = self.time_window
        threading.Thread(target=self._fetch_trending_worker, args=(win,), daemon=True).start()
        if self.match_index is None and self.api_client:
            threading.Thread(target=self._fetch_account_index_worker, daemon=True).start()

    def _fetch_trending_worker(self, win):
        if self._is_closed():
            return
        trend_res = fetch_tmdb_trending(win)
        if not self._is_closed():
            safe_call_from_thread(self._apply_trending_data, trend_res, self.match_index, win)

    def _fetch_account_index_worker(self):
        if self._is_closed() or not self.api_client:
            return
        idx = build_account_match_index(self.api_client)
        if not self._is_closed():
            safe_call_from_thread(self._apply_match_index, idx)

    def _apply_match_index(self, idx):
        if self._is_closed():
            return
        self.match_index = idx
        if self.all_trending:
            self._apply_filter()

    def _apply_trending_data(self, trend_res, idx, win):
        if self._is_closed() or win != self.time_window:
            return
        self.match_index = idx
        if not trend_res or not trend_res.get("ok"):
            err = trend_res.get("error", "Failed to load trending.") if trend_res else "Error."
            self["status_label"].setText("Error")
            self["detail_plot"].setText(err)
            self.all_trending = []
            self["trending_list"].setList([])
            return
        self.all_trending = trend_res.get("items") or []
        self._apply_filter()

    def _apply_filter(self):
        flt = self.FILTERS[self.filter_idx][0]
        self["key_yellow"].setText(self.FILTERS[self.filter_idx][1])
        entries = []
        matched_count = 0
        for t_item in self.all_trending:
            matched = match_tmdb_to_account(t_item, self.match_index) if self.match_index else None
            if matched:
                matched_count += 1
            if flt == "account" and not matched:
                continue
            if flt == "movie" and t_item.get("media_type") != "movie":
                continue
            if flt == "tv" and t_item.get("media_type") != "tv":
                continue
            entries.append(_build_trending_row(t_item, matched))
        self["trending_list"].setList(entries)
        self["status_label"].setText(f"{len(entries)} shown • {matched_count} in account")
        self._on_selection_changed()

    def _on_selection_changed(self):
        cur = self["trending_list"].getCurrent()
        if not cur:
            self["detail_title"].setText("")
            self["detail_meta"].setText("")
            self["match_badge"].setText("")
            self["detail_plot"].setText("")
            self["poster_img"].hide()
            return
        t_item, matched = cur[0]
        self["detail_title"].setText(t_item.get("title", ""))
        meta_parts = [t_item.get("kind", "")]
        if t_item.get("year"):
            meta_parts.append(t_item["year"])
        if t_item.get("rating"):
            meta_parts.append(f"★ {t_item['rating']}")
        self["detail_meta"].setText("  •  ".join([p for p in meta_parts if p]))
        self["match_badge"].setText("✓ Available in Account" if matched else "Not in current account")
        set_plot_text(self["detail_plot"], t_item.get("overview") or "No overview available.")

        poster_url = t_item.get("poster")
        if poster_url and poster_url != self._last_poster:
            self._last_poster = poster_url
            local = get_image_path(poster_url, t_item.get("title", "trending"), "poster")
            if os.path.exists(local) and os.path.getsize(local) > 100:
                self._show_poster(local)
            else:
                download_image(poster_url, t_item.get("title", "trending"), self._show_poster, "poster", local)
        elif not poster_url:
            from .asset_generator import get_default_card_path
            fb = get_default_card_path()
            if fb and os.path.exists(fb):
                self._show_poster(fb)
            else:
                self["poster_img"].hide()

    def _show_poster(self, path):
        if self._is_closed() or not hasattr(self, "picload"):
            return
        if path and os.path.exists(path):
            try:
                self.picload.setPara((scale_coord(260), scale_coord(390), 1, 1, False, 1, "#00000000"))
                self.picload.startDecode(path)
            except Exception:
                pass

    def _paint_poster_cb(self, picInfo=None):
        if self._is_closed() or "poster_img" not in self:
            return
        try:
            ptr = self.picload.getData()
            if ptr and self["poster_img"].instance:
                self["poster_img"].instance.setPixmap(ptr)
                if hasattr(self["poster_img"].instance, "setScale"):
                    self["poster_img"].instance.setScale(1)
                self["poster_img"].show()
        except Exception:
            pass

    def cycle_filter(self):
        self.filter_idx = (self.filter_idx + 1) % len(self.FILTERS)
        self._apply_filter()

    def toggle_window(self):
        self.time_window = "day" if self.time_window == "week" else "week"
        if self.time_window == "day":
            self["title_label"].setText("Trending Today (TMDB)")
            self["key_blue"].setText("Window: Today")
        else:
            self["title_label"].setText("Trending This Week (TMDB)")
            self["key_blue"].setText("Window: Week")
        self._start_fetch()

    def open_current(self):
        cur = self["trending_list"].getCurrent()
        if not cur:
            return
        t_item, matched = cur[0]
        if matched and _open_account_item(self.session, self.api_client, matched, t_item.get("media_type") == "tv", t_item=t_item):
            return
        yr = f" ({t_item['year']})" if t_item.get("year") else ""
        rt = f" | ★ {t_item['rating']}" if t_item.get("rating") else ""
        overview = t_item.get("overview") or "No overview available."
        self.session.open(
            MessageBox,
            f"{t_item.get('title', '')}{yr}{rt}\n[Not found in current account]\n\n{overview}",
            MessageBox.TYPE_INFO
        )
