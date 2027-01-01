import hashlib
import os
import re


from .user_agents import get_global_user_agent
from .utils import get_api_cache, set_api_cache


class M3uAPI:
    def __init__(self, filepath):
        self.filepath = filepath
        self.headers = {"User-Agent": get_global_user_agent(), "Accept": "*/*"}
        self._parsed = False
        self.categories = []
        self.streams = {}
        self.account_key = f"m3u_{hashlib.md5(self.filepath.lower().encode()).hexdigest()[:16]}"

    def authenticate(self):
        if os.path.exists(self.filepath):
            size = os.path.getsize(self.filepath)
            user_info = {
                "formatted_expiry": f"File Size: {size // 1024} KB",
                "username": os.path.basename(self.filepath)
            }
            return True, user_info
        return False, None

    def _parse_file(self):
        """Memory-efficient parser that streams the file line-by-line."""
        if self._parsed:
            return

        self.categories = []
        self.streams = {}
        added_categories = set()

        if not os.path.exists(self.filepath):
            self._parsed = True
            return

        current_item = {}

        try:
            with open(self.filepath, 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue

                    if line.startswith("#EXTINF:"):
                        # Extract group-title for category generation
                        group_match = re.search(r'group-title="([^"]+)"', line)
                        group_title = group_match.group(
                            1) if group_match else "Uncategorized"

                        # Extract tvg-logo for posters
                        logo_match = re.search(r'tvg-logo="([^"]+)"', line)
                        logo = logo_match.group(1) if logo_match else ""

                        # Extract channel name (everything after the last comma)
                        name_parts = line.split(',')
                        name = name_parts[-1].strip() if len(
                            name_parts) > 1 else "Unknown Stream"

                        current_item = {
                            "name": name,
                            "poster": logo,
                            "group": group_title
                        }

                    elif not line.startswith("#"):
                        # If it doesn't start with #, it is the playback URL
                        if current_item:
                            url = line

                            # Generate a unique stream ID based on the URL to allow Favoriting
                            stream_id = hashlib.md5(
                                url.encode('utf-8')).hexdigest()[:10]

                            stream_data = {
                                "stream_id": stream_id,
                                "name": current_item["name"],
                                "poster": current_item["poster"],
                                "cmd": url,
                                "url": url
                            }

                            group = current_item["group"]
                            if group not in self.streams:
                                self.streams[group] = []

                            if group not in added_categories:
                                self.categories.append(
                                    {"id": group, "name": group})
                                added_categories.add(group)

                            self.streams[group].append(stream_data)
                            current_item = {}  # Reset for the next stream

        except Exception as e:
            print(f"[LukaTV] Error parsing M3U: {e}")

        self._parsed = True

    def get_live_categories(self):
        self._parse_file()
        return self.categories

    def get_vod_categories(self):
        # M3U lists mix VOD and Live. Returning the same categories allows
        # the user to browse everything from the Movies tab if they prefer.
        self._parse_file()
        return self.categories

    def get_series_categories(self):
        self._parse_file()
        return self.categories

    def get_live_streams(self, category_id):
        self._parse_file()
        return self.streams.get(category_id, [])

    def get_vod_streams(self, category_id=None):
        self._parse_file()
        return self.streams.get(category_id, [])

    def get_series(self, category_id):
        self._parse_file()
        streams = self.streams.get(category_id, [])
        series_list = []
        for s in streams:
            # We embed the direct URL as the series_id to bypass season lookups later
            series_list.append({
                "series_id": s["url"],
                "name": s["name"],
                "poster": s["poster"]
            })
        return series_list

    def get_series_info(self, series_id):
        # Standard M3Us do not support Seasons/Episodes architecture.
        # This mocks a single "Direct Play" season so the UI doesn't crash
        # and plays the stream instantly.
        seasons = [{"season_num": 1, "name": "Direct Play"}]
        episodes = [{"season_num": 1, "stream_id": "1",
                     "name": "Play Stream", "url": series_id, "cmd": series_id}]
        return seasons, episodes

    def create_link(self, cmd, is_live=True):
        # M3U files already contain the direct playback link natively
        return cmd

    def get_short_epg(self, stream_id):
        return []

    def get_cached_counts(self):
        cache_key = f"m3u_counts_{self.account_key}"
        return get_api_cache(cache_key)

    def get_content_counts(self):
        cache_key = f"m3u_counts_{self.account_key}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        self._parse_file()
        live_count = 0
        vod_count = 0
        series_count = 0
        live_cats = set()
        vod_cats = set()
        series_cats = set()
        for cat_id, stream_list in self.streams.items():
            for s in stream_list:
                st = s.get("stream_type", "live")
                if st == "movie":
                    vod_count += 1
                    vod_cats.add(cat_id)
                elif st == "series":
                    series_count += 1
                    series_cats.add(cat_id)
                else:
                    live_count += 1
                    live_cats.add(cat_id)

        counts = {
            "live": live_count,
            "movies": vod_count,
            "series": series_count,
            "live_cats": len(live_cats),
            "movies_cats": len(vod_cats),
            "series_cats": len(series_cats),
        }
        set_api_cache(cache_key, counts)
        return counts
