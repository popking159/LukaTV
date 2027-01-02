import base64
import hashlib
import urllib.parse

from .user_agents import get_global_user_agent
from .utils import fetch_json, format_expiry_date, get_api_cache, set_api_cache


class XtreamAPI:
    # FIX: Added stream_format defaulting to "ts"
    def __init__(self, host, username, password, stream_format="ts"):
        self.base_url = host if host.endswith('/') else host + '/'
        self.username = urllib.parse.quote(username)
        self.password = urllib.parse.quote(password)
        self.stream_format = stream_format
        self.account_key = f"xtream_{hashlib.md5((self.base_url + self.username).lower().encode()).hexdigest()[:16]}"
        self.headers = {"User-Agent": get_global_user_agent(), "Accept": "*/*"}
        self.api_url = f"{self.base_url}player_api.php?username={self.username}&password={self.password}"
        self.stream_base = self.base_url

    def authenticate(self):
        res = fetch_json(self.api_url, self.headers, timeout=15)
        if res and "user_info" in res:
            user_info = res["user_info"]
            user_info["formatted_expiry"] = format_expiry_date(
                user_info.get("exp_date"))
            if "server_info" in res and isinstance(res["server_info"], dict):
                user_info["server_info"] = res["server_info"]
            return True, user_info
        return False, None

    def _get_categories(self, action):
        cache_key = f"xt_{action}_{self.base_url}_{self.username}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        url = f"{self.api_url}&action={action}"
        res = fetch_json(url, self.headers, timeout=20)

        if res is None:
            return []

        categories = []
        if isinstance(res, list):
            for cat in res:
                categories.append({"id": str(cat.get("category_id", "")), "name": cat.get(
                    "category_name", "Unknown")})
        elif isinstance(res, dict):
            for k, cat in res.items():
                if isinstance(cat, dict) and "category_name" in cat:
                    categories.append({"id": str(cat.get("category_id", k)), "name": cat.get(
                        "category_name", "Unknown")})

        if categories:
            set_api_cache(cache_key, categories)

        return categories

    def get_live_categories(self): return self._get_categories(
        "get_live_categories")

    def get_vod_categories(self): return self._get_categories(
        "get_vod_categories")

    def get_series_categories(self): return self._get_categories(
        "get_series_categories")

    def get_live_streams(self, category_id=None):
        cache_key = f"xt_live_streams_{self.base_url}_{self.username}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        url = f"{self.api_url}&action=get_live_streams"
        if category_id and str(category_id).lower() not in ("all", "*", "none"):
            url += f"&category_id={category_id}"
        res = fetch_json(url, self.headers, timeout=20)
        if res is None:
            return []

        streams = []
        if isinstance(res, list):
            for stream in res:
                stream_id = str(stream.get("stream_id", ""))
                # FIX: Build URL using the dynamic stream_format property
                play_url = f"{self.stream_base}live/{self.username}/{self.password}/{stream_id}.{self.stream_format}"
                streams.append({"stream_id": stream_id, "name": stream.get(
                    "name", "Unknown"), "poster": stream.get("stream_icon", ""), "url": play_url})

        if streams:
            set_api_cache(cache_key, streams)
        return streams

    def get_vod_streams(self, category_id=None):
        cache_key = f"xt_vod_streams_{self.base_url}_{self.username}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        url = f"{self.api_url}&action=get_vod_streams"
        if category_id and str(category_id).lower() not in ("all", "*", "none"):
            url += f"&category_id={category_id}"
        res = fetch_json(url, self.headers, timeout=20)
        if res is None:
            return []

        streams = []
        if isinstance(res, list):
            for m in res:
                m["url"] = f"{self.stream_base}movie/{self.username}/{self.password}/{m.get('stream_id')}.{m.get('container_extension', 'mp4')}"
                m["poster"] = m.get("stream_icon", "")
                streams.append(m)

        if streams:
            set_api_cache(cache_key, streams)
        return streams

    def get_series(self, category_id=None):
        cache_key = f"xt_series_{self.base_url}_{self.username}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        url = f"{self.api_url}&action=get_series"
        if category_id and str(category_id).lower() not in ("all", "*", "none"):
            url += f"&category_id={category_id}"
        res = fetch_json(url, self.headers, timeout=20)
        if res is None:
            return []

        series = []
        if isinstance(res, list):
            for s in res:
                series.append({"series_id": str(s.get("series_id", "")), "name": s.get(
                    "name", "Unknown"), "poster": s.get("cover", "")})

        if series:
            set_api_cache(cache_key, series)
        return series

    def get_series_info(self, series_id):
        cache_key = f"xt_series_info_{self.base_url}_{self.username}_{series_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached[0], cached[1]

        url = f"{self.api_url}&action=get_series_info&series_id={series_id}"
        res = fetch_json(url, self.headers, timeout=20)
        if res is None:
            return [], []

        seasons, episodes = [], []
        if isinstance(res, dict):
            series_info_dict = res.get("info") if isinstance(res.get("info"), dict) else {}
            series_cover = series_info_dict.get("cover") or ""
            if "seasons" in res:
                for season in res["seasons"]:
                    s_num = season.get("season_number", 1)
                    seasons.append({
                        "season_num": s_num,
                        "name": season.get("name", f"Season {s_num}"),
                        "poster": season.get("cover_big") or season.get("cover") or series_cover,
                        "overview": season.get("overview", "") or "",
                        "air_date": season.get("air_date", "") or "",
                        "episode_count": season.get("episode_count", 0) or 0,
                    })
            if "episodes" in res and isinstance(res["episodes"], dict):
                for season_num, eps in res["episodes"].items():
                    try:
                        s_num = int(season_num)
                    except Exception:
                        s_num = 0
                    for ep in eps:
                        stream_id = str(ep.get("id", ""))
                        ext = ep.get("container_extension", "mp4")
                        play_url = f"{self.stream_base}series/{self.username}/{self.password}/{stream_id}.{ext}"
                        ep_info = ep.get("info") if isinstance(ep.get("info"), dict) else {}
                        episodes.append({
                            "season_num": s_num,
                            "stream_id": stream_id,
                            "name": ep.get("title", f"Episode {ep.get('episode_num', '')}"),
                            "url": play_url,
                            "poster": ep_info.get("movie_image") or series_cover,
                            "plot": ep_info.get("plot", "") or "",
                            "duration": ep_info.get("duration", "") or "",
                            "rating": ep_info.get("rating", "") or "",
                            "episode_num": ep.get("episode_num", ""),
                        })

        if seasons or episodes:
            set_api_cache(cache_key, [seasons, episodes])
        return seasons, episodes

    def get_short_epg(self, stream_id):
        from .utils import get_epg_cache, set_epg_cache
        cached = get_epg_cache(stream_id)
        if cached:
            return cached

        url = f"{self.api_url}&action=get_short_epg&stream_id={stream_id}&limit=2"
        res = fetch_json(url, self.headers, timeout=5)
        epg = []

        if isinstance(res, dict) and "epg_listings" in res:
            for item in res["epg_listings"]:
                title = item.get("title", "")
                try:
                    title = base64.b64decode(title).decode('utf-8')
                except Exception:
                    pass

                start = item.get("start", "").split()[
                    1][:5] if " " in item.get("start", "") else ""
                end = item.get("end", "").split()[
                    1][:5] if " " in item.get("end", "") else ""

                time_str = f"{start} - {end}" if start and end else start
                if title:
                    epg.append(f"{time_str} {title}" if time_str else title)

        if epg:
            set_epg_cache(stream_id, epg)

        return epg

    def get_cached_counts(self):
        cache_key = f"xt_counts_{self.base_url}_{self.username}"
        return get_api_cache(cache_key)

    def get_content_counts(self):
        cache_key = f"xt_counts_{self.base_url}_{self.username}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        live_cats = self.get_live_categories()
        vod_cats = self.get_vod_categories()
        series_cats = self.get_series_categories()

        live_count = 0
        vod_count = 0
        series_count = 0

        if live_cats:
            st_cache_key = f"xt_live_streams_{self.base_url}_{self.username}_all"
            cached_streams = get_api_cache(st_cache_key) or get_api_cache(
                f"xt_live_streams_{self.base_url}_{self.username}_None")
            if cached_streams:
                live_count = len(cached_streams)
            else:
                url = f"{self.api_url}&action=get_live_streams"
                res = fetch_json(url, self.headers, timeout=12)
                if isinstance(res, list):
                    live_count = len(res)

        if vod_cats:
            st_cache_key = f"xt_vod_streams_{self.base_url}_{self.username}_None"
            cached_streams = get_api_cache(st_cache_key)
            if cached_streams:
                vod_count = len(cached_streams)
            else:
                url = f"{self.api_url}&action=get_vod_streams"
                res = fetch_json(url, self.headers, timeout=12)
                if isinstance(res, list):
                    vod_count = len(res)

        if series_cats:
            st_cache_key = f"xt_series_{self.base_url}_{self.username}_None"
            cached_streams = get_api_cache(st_cache_key)
            if cached_streams:
                series_count = len(cached_streams)
            else:
                url = f"{self.api_url}&action=get_series"
                res = fetch_json(url, self.headers, timeout=12)
                if isinstance(res, list):
                    series_count = len(res)

        counts = {
            "live": live_count,
            "movies": vod_count,
            "series": series_count,
            "live_cats": len(live_cats or []),
            "movies_cats": len(vod_cats or []),
            "series_cats": len(series_cats or []),
        }
        set_api_cache(cache_key, counts)
        return counts
