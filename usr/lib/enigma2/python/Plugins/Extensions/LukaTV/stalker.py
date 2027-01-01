import hashlib
import json
import random
import re
import string
import time
import os
import urllib.parse
import urllib.request

from .user_agents import get_global_user_agent

from .utils import (
    fetch_json,
    format_expiry_date,
    get_api_cache,
    get_epg_cache,
    get_stalker_account_info,
    set_api_cache,
    set_epg_cache,
)


class StalkerAPI:
    @staticmethod
    def normalize_mac(mac):
        if not mac:
            return ""
        cleaned = re.sub(r'[^0-9A-Fa-f]', '', str(mac).strip()).upper()
        if len(cleaned) == 12:
            return ":".join(cleaned[i:i + 2] for i in range(0, 12, 2))
        return str(mac).strip().upper()

    @staticmethod
    def extract_portal_path_from_stream(resp_text, url):
        try:
            portal_prefix = ""
            for line in resp_text.splitlines():
                line = line.strip()
                if not line or "this.ajax_loader = this" not in line:
                    continue

                if "this.portal_path" in line:
                    portal_prefix = '/stalker_portal' if '/stalker_portal/' in url else '/c'

                match = re.search(
                    r'this\.portal_protocol\s*\+\s*[\'"]://[\'"]\s*\+\s*this\.portal_ip\s*\+\s*[\'"]/[\'"]\s*\+\s*this\.portal_path\s*\+\s*[\'"](/[^\'"]+)',
                    line
                )
                if not match:
                    match = re.search(
                        r'this\.portal_protocol\s*\+\s*[\'"]://[\'"]\s*\+\s*this\.portal_ip\s*\+\s*[\'"](/[^\'"]+)',
                        line
                    )
                if not match:
                    match = re.search(
                        r'this\.portal_ip\s*\+\s*[\'"](/[^\'"]+)', line)

                if match:
                    path = portal_prefix + match.group(1)
                    path = re.sub(r'/+', '/', path.strip())
                    return path
        except Exception:
            pass
        return None

    @staticmethod
    def get_candidate_endpoints(host):
        host = host.strip()
        if not host.startswith("http://") and not host.startswith("https://"):
            host = "http://" + host

        parsed = urllib.parse.urlsplit(host)
        scheme = parsed.scheme or "http"
        netloc = parsed.netloc
        path = (parsed.path or "").rstrip("/")

        # If user explicitly supplied a PHP script path
        if path.lower().endswith(".php"):
            return [urllib.parse.urlunsplit((scheme, netloc, path, "", ""))]

        # Strip ending /c if present to find true base path
        if path.lower().endswith("/c"):
            base_p = path[:-2].rstrip("/")
        else:
            base_p = path

        paths = []

        def add_path(p):
            p = "/" + p.lstrip("/")
            if p not in paths:
                paths.append(p)

        if base_p:
            add_path(f"{base_p}/c/server/load.php")
            add_path(f"{base_p}/server/load.php")
            add_path(f"{base_p}/stalker_portal/c/server/load.php")
            add_path(f"{base_p}/stalker_portal/server/load.php")
            add_path(f"{base_p}/portal.php")
            add_path(f"{base_p}/c/portal.php")
            add_path(f"{base_p}/stalker_portal/c/portal.php")
            add_path(f"{base_p}/stalker_portal/portal.php")
            add_path(f"{base_p}/load.php")
            add_path(f"{base_p}/c/load.php")
        else:
            add_path("/c/server/load.php")
            add_path("/stalker_portal/c/server/load.php")
            add_path("/server/load.php")
            add_path("/stalker_portal/server/load.php")
            add_path("/portal.php")
            add_path("/c/portal.php")
            add_path("/stalker_portal/c/portal.php")
            add_path("/stalker_portal/portal.php")
            add_path("/load.php")
            add_path("/c/load.php")

        return [urllib.parse.urlunsplit((scheme, netloc, p, "", "")) for p in paths]

    def __init__(self, host, mac, username="", password=""):
        self.raw_host = host.strip()
        self.mac = self.normalize_mac(mac)
        self.username = str(username).strip() if username else ""
        self.password = str(password).strip() if password else ""

        parsed = urllib.parse.urlsplit(self.raw_host if self.raw_host.startswith(
            "http") else "http://" + self.raw_host)
        self.host = f"{parsed.scheme}://{parsed.netloc}"

        self.candidate_endpoints = self.get_candidate_endpoints(self.raw_host)
        self.api_url = self.candidate_endpoints[
            0] if self.candidate_endpoints else f"{self.host}/c/server/load.php"
        raw_key = f"{self.host}_{self.mac}_{self.username}"
        self.account_key = f"stalker_{hashlib.md5(raw_key.lower().encode()).hexdigest()[:16]}"

        self.user_agent = get_global_user_agent()

        self.token = ""
        self.random_token = ""
        self.not_valid = False

        self.headers = {
            "User-Agent": self.user_agent,
            "Cookie": f"mac={self.mac}; stb_lang=en; timezone=GMT",
            "X-User-Agent": "Model: MAG250; Link:",
            "Referer": f"{self.host}/c/",
            "Accept": "*/*"
        }

    def _request(self, type_param, action, extra_params=None, api_url=None, timeout=12):
        target = api_url or self.api_url
        if not target:
            return None
        url = f"{target}?type={type_param}&action={action}&JsHttpRequest=1-xml"
        if self.token:
            url += f"&token={self.token}"
        if extra_params:
            for k, v in extra_params.items():
                if v is not None:
                    url += f"&{k}={urllib.parse.quote(str(v))}"

        self.headers["User-Agent"] = get_global_user_agent()
        res = fetch_json(url, self.headers, timeout=timeout)
        if isinstance(res, dict) and "js" in res:
            return res["js"]
        return res

    def probe_html_loader(self):
        try:
            req = urllib.request.Request(self.raw_host, headers={
                                         "User-Agent": self.user_agent})
            with urllib.request.urlopen(req, timeout=4) as resp:
                html = resp.read().decode("utf-8", "ignore")
                discovered = self.extract_portal_path_from_stream(
                    html, self.raw_host)
                if discovered:
                    parsed = urllib.parse.urlsplit(self.raw_host)
                    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, discovered, "", ""))
        except Exception:
            pass
        return None

    def authenticate(self):
        self.token = ""
        self.random_token = ""
        self.not_valid = False
        self.user_agent = get_global_user_agent()

        self.headers = {
            "User-Agent": self.user_agent,
            "Cookie": f"mac={self.mac}; stb_lang=en; timezone=GMT",
            "X-User-Agent": "Model: MAG250; Link:",
            "Referer": f"{self.host}/c/",
            "Accept": "*/*"
        }

        # Step 0: Probe HTML loader for dynamic portal endpoint
        probed_ep = self.probe_html_loader()
        endpoints_to_try = [probed_ep] + [ep for ep in self.candidate_endpoints if ep !=
                                          probed_ep] if probed_ep else list(self.candidate_endpoints)

        # Step 1: Probe candidate endpoints with multi-strategy handshake
        working_endpoint = None
        for endpoint in endpoints_to_try:
            if not endpoint:
                continue

            # Clear any previous authorization / token cookies before new handshake
            self.headers.pop("Authorization", None)
            cookie_parts = [c.strip() for c in self.headers.get("Cookie", "").split(
                ";") if c.strip() and not c.strip().lower().startswith(("token=", "authorization="))]
            self.headers["Cookie"] = "; ".join(cookie_parts)

            # Attempt 1a: Standard handshake with prehash=0
            handshake = self._request("stb", "handshake", extra_params={
                                      "token": "", "prehash": "0"}, api_url=endpoint, timeout=7)

            # Attempt 1b: Handshake with explicit mac parameter
            if not isinstance(handshake, dict) or not handshake.get("token"):
                handshake = self._request("stb", "handshake", extra_params={
                                          "token": "", "prehash": "0", "mac": self.mac}, api_url=endpoint, timeout=7)

            # Attempt 1c: If portal returned 'missing' or requires fake token prehash negotiation (EStalker algorithm)
            js_msg = ""
            if isinstance(handshake, dict):
                js_msg = str(handshake.get("msg") or "").lower()
            if not isinstance(handshake, dict) or not handshake.get("token") or "missing" in js_msg:
                fake_token = ''.join(random.choice(
                    string.ascii_uppercase + string.digits) for _ in range(32))
                fake_prehash = hashlib.sha1(
                    fake_token.encode("ascii")).hexdigest()
                test_headers = self.headers.copy()
                test_headers["Authorization"] = f"Bearer {fake_token}"
                url_prehash = f"{endpoint}?type=stb&action=handshake&mac={self.mac}&prehash={fake_prehash}&JsHttpRequest=1-xml"
                res_ph = fetch_json(url_prehash, test_headers, timeout=7)
                js_ph = res_ph.get("js") if isinstance(
                    res_ph, dict) else res_ph
                if isinstance(js_ph, dict) and js_ph.get("token"):
                    handshake = js_ph

            # Attempt 1d: Unformatted MAC (without colons)
            if not isinstance(handshake, dict) or not handshake.get("token"):
                clean_mac = self.mac.replace(":", "")
                handshake = self._request("stb", "handshake", extra_params={
                                          "token": "", "prehash": "0", "mac": clean_mac}, api_url=endpoint, timeout=7)

            if isinstance(handshake, dict) and handshake.get("token"):
                self.token = str(handshake["token"]).strip()
                self.random_token = str(handshake.get("random", "")).strip()
                self.not_valid = str(handshake.get(
                    "not_valid", "0")).strip().lower() in ("1", "true", "yes")
                working_endpoint = endpoint
                break

        if not working_endpoint or not self.token:
            return False, None

        self.api_url = working_endpoint
        self.headers["Authorization"] = f"Bearer {self.token}"
        self.headers["Cookie"] = f"{self.headers['Cookie']}; token={self.token}; authorization=Bearer {self.token}"

        # Step 2: Full MAG 250 / Ministra device identity parameters for get_profile
        encoded_mac = self.mac.encode("ascii", "ignore")
        serial = hashlib.md5(encoded_mac).hexdigest().upper()[:13]
        device_id = hashlib.sha256(encoded_mac).hexdigest().upper()
        signature2 = hashlib.sha256(
            (device_id + device_id).encode("ascii")).hexdigest().upper()
        hw_version_2 = hashlib.sha1(encoded_mac).hexdigest()
        prehash = hashlib.sha1((serial + self.mac).encode("ascii")).hexdigest()
        metrics = {
            "mac": self.mac,
            "sn": serial,
            "model": "MAG250",
            "type": "STB",
            "uid": "",
            "random": self.random_token or ""
        }
        metrics_json = json.dumps(metrics, separators=(',', ':'))
        encoded_once = urllib.parse.quote(metrics_json)

        profile_params = {
            "hd": "1",
            "ver": "ImageDescription: 0.2.18-r23-250; ImageDate: Thu Sep 13 11:31:16 EEST 2018; PORTAL version: 5.3.0; API Version: JS API version: 343; STB API version: 146; Player Engine version: 0x58c",
            "num_banks": "2",
            "sn": serial,
            "stb_type": "MAG250",
            "client_type": "STB",
            "image_version": "218",
            "video_out": "hdmi",
            "device_id": device_id,
            "device_id2": device_id,
            "signature": signature2,
            "auth_second_step": "1",
            "hw_version": "1.7-BD-00",
            "not_valid_token": "1" if self.not_valid else "0",
            "metrics": encoded_once,
            "hw_version_2": hw_version_2,
            "timestamp": str(int(time.time())),
            "api_signature": "262",
            "prehash": prehash,
        }
        if self.username:
            profile_params["login"] = self.username
        if self.password:
            profile_params["password"] = self.password

        profile = self._request("stb", "get_profile",
                                extra_params=profile_params)

        # Fallback 2a: Minimal MAG profile if full signature rejected (EStalker pattern)
        if not isinstance(profile, dict) or not profile or not profile.get("id"):
            fallback_params = {
                "sn": serial,
                "device_id": "",
                "timestamp": str(int(time.time()))
            }
            profile = self._request(
                "stb", "get_profile", extra_params=fallback_params)

        # Fallback 2b: Bare get_profile
        if not isinstance(profile, dict) or not profile:
            profile = self._request("stb", "get_profile", extra_params={
                                    "hd": "1", "stb_type": "MAG250", "client_type": "STB"})

        # Fallback 2c: Verification probe with itv/get_genres if profile endpoint disabled
        if not isinstance(profile, dict) or not profile:
            genres_test = self._request("itv", "get_genres", timeout=6)
            if isinstance(genres_test, list) and len(genres_test) > 0:
                profile = {"login": self.username or self.mac,
                           "status": "Active"}

        if isinstance(profile, dict):
            id_val = str(profile.get("id") or "").strip()
            has_active_id = id_val not in ("", "0", "false", "none", "null")
            is_blocked = str(profile.get("blocked", "0")
                             ).strip().lower() in ("1", "true")

            # Check if portal actually yields channels
            genres_test = self._request("itv", "get_genres", timeout=5)
            has_channels = isinstance(
                genres_test, list) and len(genres_test) > 0

            if not has_active_id and not has_channels:
                # Account is inactive, expired, or unregistered on this portal
                return False, {"error": "Account inactive, expired, or unregistered MAC address on this portal."}

            if is_blocked:
                return False, {"error": "Account is blocked by the portal administrator."}

            raw_exp = get_stalker_account_info(self.api_url, self.headers)
            if not raw_exp or raw_exp in ("Unknown", "null", "none"):
                # Probe multiple candidate expiration fields
                for field in ("phone", "end_date", "tariff_expired_date", "expire_billing_date"):
                    val = profile.get(field)
                    if val and str(val).strip() and not str(val).startswith("0000") and str(val).lower() not in ("null", "none", "unknown"):
                        raw_exp = val
                        break

            user_info = {
                "username": profile.get("login") or self.username or self.mac,
                "formatted_expiry": format_expiry_date(raw_exp),
                "full_profile": profile
            }
            return True, user_info

        return False, {"error": "Failed to authenticate with portal."}

    def get_live_categories(self):
        cache_key = f"st_live_cat_{self.host}_{self.mac}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        res = self._request("itv", "get_genres")
        data = res.get("data", []) if isinstance(res, dict) else res
        categories = []
        if isinstance(data, list):
            for c in data:
                if isinstance(c, dict):
                    categories.append({
                        "id": str(c.get("id", "")),
                        "name": c.get("title") or c.get("name", "Unknown")
                    })
        set_api_cache(cache_key, categories)
        return categories

    def get_vod_categories(self):
        cache_key = f"st_vod_cat_{self.host}_{self.mac}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        res = self._request("vod", "get_categories")
        data = res.get("data", []) if isinstance(res, dict) else res
        categories = []
        if isinstance(data, list):
            for c in data:
                if isinstance(c, dict):
                    categories.append({
                        "id": str(c.get("id", "")),
                        "name": c.get("title") or c.get("name", "Unknown")
                    })
        set_api_cache(cache_key, categories)
        return categories

    def get_series_categories(self):
        cache_key = f"st_series_cat_{self.host}_{self.mac}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        res = self._request("series", "get_categories")
        data = res.get("data", []) if isinstance(res, dict) else res
        categories = []
        if isinstance(data, list) and len(data) > 0:
            for c in data:
                if isinstance(c, dict):
                    categories.append({
                        "id": str(c.get("id", "")),
                        "name": c.get("title") or c.get("name", "Unknown"),
                        "_source": "series"
                    })

        # If portal returned 0 categories from type=series, discover from VOD
        if not categories:
            vod_cats = self.get_vod_categories()
            series_kw = re.compile(r'(?i)\b(series|tv[- ]?shows?|shows?|seasons?)\b')
            for c in vod_cats:
                c_id = str(c.get("id", ""))
                c_name = c.get("name", "")
                if c_id not in ("*", "all") and series_kw.search(c_name):
                    categories.append({
                        "id": c_id,
                        "name": c_name,
                        "_source": "vod"
                    })

        set_api_cache(cache_key, categories)
        return categories

    def get_live_streams(self, category_id=None):
        cache_key = f"st_live_streams_{self.host}_{self.mac}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        genre = "*" if (not category_id or str(category_id).lower() in ("all", "*", "none")) else str(category_id)
        streams = []
        page = 1
        limit = 500
        seen_ids = set()

        while True:
            params = {
                "genre": genre,
                "force_ch_link_check": "",
                "fav": 0,
                "sortby": "number",
                "hd": 0,
                "p": page,
                "limit": limit
            }
            res = self._request("itv", "get_ordered_list", params)
            data = res.get("data", []) if isinstance(res, dict) else res

            if not data or not isinstance(data, list) or len(data) == 0:
                break

            new_items_found = False
            for ch in data:
                if not isinstance(ch, dict):
                    continue
                ch_id = str(ch.get("id", ""))
                if ch_id in seen_ids:
                    continue
                seen_ids.add(ch_id)
                new_items_found = True

                logo = ch.get("logo") or ch.get(
                    "tvg_logo") or ch.get("icon") or ""
                if logo and not logo.startswith("http"):
                    logo = f"{self.host}/misc/logos/320x240/{logo}"
                streams.append({
                    "stream_id": ch_id,
                    "name": ch.get("name", "Unknown"),
                    "poster": logo,
                    "cmd": ch.get("cmd", ""),
                    "url": ""
                })

            if not new_items_found:
                break
            page += 1
            if page > 100:
                break

        set_api_cache(cache_key, streams)
        return streams

    def get_vod_streams(self, category_id=None):
        cache_key = f"st_vod_streams_{self.host}_{self.mac}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        streams = []
        page = 1
        limit = 500
        seen_ids = set()

        while True:
            params = {"p": page, "limit": limit}
            if category_id and str(category_id).lower() not in ("all", "*", "none"):
                params["category"] = str(category_id)

            res = self._request("vod", "get_ordered_list", params)
            data = res.get("data", []) if isinstance(res, dict) else res

            if not data or not isinstance(data, list) or len(data) == 0:
                break

            new_items_found = False
            for m in data:
                if not isinstance(m, dict):
                    continue
                m_id = str(m.get("id", ""))
                if m_id in seen_ids:
                    continue
                seen_ids.add(m_id)
                new_items_found = True

                poster = m.get("screenshot_uri", "") or m.get(
                    "poster", "") or m.get("cover", "")
                if poster and not poster.startswith("http"):
                    poster = f"{self.host}{poster}" if poster.startswith(
                        "/") else f"{self.host}/{poster}"
                streams.append({
                    "stream_id": m_id,
                    "name": m.get("name", "Unknown"),
                    "poster": poster,
                    "cmd": m.get("cmd", ""),
                    "url": "",
                    "is_series": m.get("is_series", "0"),
                    "has_files": m.get("has_files", 0)
                })

            if not new_items_found:
                break
            page += 1
            if page > 100:
                break

        set_api_cache(cache_key, streams)
        return streams

    def get_series(self, category_id=None):
        cache_key = f"st_series_{self.host}_{self.mac}_{category_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        # Check if category is from VOD
        is_vod_source = False
        series_cats = self.get_series_categories()
        for c in series_cats:
            if str(c.get("id")) == str(category_id) and c.get("_source") == "vod":
                is_vod_source = True
                break

        series = []
        page = 1
        limit = 500
        seen_ids = set()

        req_type = "vod" if is_vod_source else "series"

        while True:
            params = {"p": page, "limit": limit}
            if category_id and str(category_id).lower() not in ("all", "*", "none"):
                params["category"] = str(category_id)
            res = self._request(req_type, "get_ordered_list", params)
            data = res.get("data", []) if isinstance(res, dict) else res

            # Fallback to vod if series was empty
            if req_type == "series" and (not data or not isinstance(data, list) or len(data) == 0) and page == 1:
                req_type = "vod"
                res = self._request(req_type, "get_ordered_list", params)
                data = res.get("data", []) if isinstance(res, dict) else res

            if not data or not isinstance(data, list) or len(data) == 0:
                break

            new_items_found = False
            for s in data:
                if not isinstance(s, dict):
                    continue
                s_id = str(s.get("id", ""))
                if s_id in seen_ids:
                    continue
                seen_ids.add(s_id)
                new_items_found = True

                poster = s.get("screenshot_uri", "") or s.get(
                    "cover", "") or s.get("poster", "")
                if poster and not poster.startswith("http"):
                    poster = f"{self.host}{poster}" if poster.startswith(
                        "/") else f"{self.host}/{poster}"
                series.append({
                    "series_id": s_id,
                    "name": s.get("name", "Unknown"),
                    "poster": poster,
                    "is_series": s.get("is_series", "1"),
                    "has_files": s.get("has_files", 0)
                })

            if not new_items_found:
                break
            page += 1
            if page > 100:
                break

        set_api_cache(cache_key, series)
        return series

    def get_series_info(self, series_id):
        cache_key = f"st_series_info_{self.host}_{self.mac}_{series_id}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached[0], cached[1]

        seasons_list, episodes_list = [], []
        raw_id = str(series_id).strip()
        clean_id = raw_id.split(":")[0] if ":" in raw_id else raw_id

        # Strategy 1: Stalker / Ministra series endpoint (type=series, action=get_ordered_list, movie_id=clean_id)
        res_series = self._request("series", "get_ordered_list", {"movie_id": clean_id})
        data_series = res_series.get("data", []) if isinstance(res_series, dict) else res_series

        # Check if data_series contains genuine seasons
        if isinstance(data_series, list) and len(data_series) > 0 and any(
            isinstance(x, dict) and ("series" in x or "season_num" in str(x)) for x in data_series
        ):
            for idx, season in enumerate(data_series):
                if not isinstance(season, dict):
                    continue
                s_id = str(season.get("id", f"{clean_id}:{idx+1}"))
                s_name = season.get("name") or season.get("o_name") or f"Season {idx+1}"
                s_num = idx + 1
                m = re.search(r"season\s*(\d+)", s_name, re.IGNORECASE)
                if m:
                    try:
                        s_num = int(m.group(1))
                    except Exception:
                        pass
                elif ":" in s_id:
                    try:
                        s_num = int(s_id.split(":")[-1])
                    except Exception:
                        pass

                seasons_list.append({
                    "season_num": s_num,
                    "name": s_name,
                    "season_id": s_id
                })
                ep_numbers = season.get("series") or []
                season_cmd = season.get("cmd") or ""

                if isinstance(ep_numbers, list) and len(ep_numbers) > 0:
                    for ep_n in ep_numbers:
                        episodes_list.append({
                            "season_num": s_num,
                            "stream_id": f"{s_id}:{ep_n}",
                            "name": f"Episode {ep_n}",
                            "cmd": f"stalker://series_ep/{season_cmd}/{ep_n}",
                            "url": ""
                        })
                else:
                    ep_res = self._request("series", "get_ordered_list", {"movie_id": clean_id, "season_id": s_id})
                    ep_data = ep_res.get("data", []) if isinstance(ep_res, dict) else ep_res
                    if isinstance(ep_data, list):
                        for ep in ep_data:
                            if not isinstance(ep, dict):
                                continue
                            ep_id = str(ep.get("id", ""))
                            ep_name = ep.get("name") or f"Episode {ep_id}"
                            ep_cmd = ep.get("cmd") or f"/media/{ep_id}.mpg"
                            episodes_list.append({
                                "season_num": s_num,
                                "stream_id": ep_id,
                                "name": ep_name,
                                "cmd": ep_cmd,
                                "url": ""
                            })

        # Strategy 2: VOD-based series structure (for portals that organize series inside VOD)
        if not seasons_list:
            res_vod = self._request("vod", "get_ordered_list", {"movie_id": clean_id})
            data_vod = res_vod.get("data", []) if isinstance(res_vod, dict) else res_vod

            is_vod_seasons = False
            if isinstance(data_vod, list) and len(data_vod) > 0:
                if any(isinstance(x, dict) and (x.get("is_season") is True or "season_number" in x or "series" in x) for x in data_vod):
                    is_vod_seasons = True

            if is_vod_seasons:
                for season in data_vod:
                    if not isinstance(season, dict):
                        continue
                    season_id = str(season.get("id", ""))
                    try:
                        s_num = int(season.get("season_number", 1))
                    except Exception:
                        s_num = 1
                    s_name = season.get("name") or season.get("season_name") or f"Season {s_num}"
                    seasons_list.append({
                        "season_num": s_num,
                        "name": s_name,
                        "season_id": season_id
                    })

                    ep_res = self._request("vod", "get_ordered_list", {"movie_id": clean_id, "season_id": season_id})
                    ep_data = ep_res.get("data", []) if isinstance(ep_res, dict) else ep_res
                    if isinstance(ep_data, list):
                        for ep in ep_data:
                            if not isinstance(ep, dict):
                                continue
                            ep_id = str(ep.get("id", ""))
                            ep_num = ep.get("series_number", ep.get("episode", ""))
                            ep_name = ep.get("name") or (f"Episode {ep_num}" if ep_num else f"Episode {ep_id}")
                            cmd = ep.get("cmd", "")
                            if not cmd:
                                cmd = f"stalker://vod_series/{clean_id}/{season_id}/{ep_id}"
                            episodes_list.append({
                                "season_num": s_num,
                                "stream_id": ep_id,
                                "name": ep_name,
                                "cmd": cmd,
                                "url": ""
                            })

        # Strategy 3: Direct episode list (when series_id yields a bounded list of episodes)
        if not seasons_list:
            res_episodes = self._request("series", "get_ordered_list", {"series_id": clean_id})
            data_ep = res_episodes.get("data", []) if isinstance(res_episodes, dict) else res_episodes
            if isinstance(data_ep, list) and 0 < len(data_ep) < 1000:
                season_tracker = set()
                for ep in data_ep:
                    if not isinstance(ep, dict):
                        continue
                    try:
                        s_num = int(ep.get("season", ep.get("series_number", "1")))
                    except Exception:
                        s_num = 1
                    cmd = ep.get("cmd", "")
                    if not cmd:
                        cmd = f"/media/{ep.get('id', '')}.mpg"
                    if s_num not in season_tracker:
                        season_tracker.add(s_num)
                        seasons_list.append(
                            {"season_num": s_num, "name": f"Season {s_num}"})
                    episodes_list.append({
                        "season_num": s_num,
                        "stream_id": str(ep.get("id", "")),
                        "name": ep.get("name", f"Episode {ep.get('episode', '')}"),
                        "cmd": cmd,
                        "url": ""
                    })

        set_api_cache(cache_key, [seasons_list, episodes_list])
        return seasons_list, episodes_list

    def _extract_url_from_create_link(self, res):
        if not res:
            return None
        candidates = []
        if isinstance(res, str):
            candidates.append(res)
        elif isinstance(res, list):
            for item in res:
                if isinstance(item, dict):
                    if item.get("type") != "ad":
                        candidates.extend(
                            [item.get("cmd"), item.get("url"), item.get("link")])
                elif isinstance(item, str):
                    candidates.append(item)
        elif isinstance(res, dict):
            if "js" in res:
                js_val = res["js"]
                if isinstance(js_val, list):
                    for item in js_val:
                        if isinstance(item, dict) and item.get("type") != "ad":
                            candidates.extend(
                                [item.get("cmd"), item.get("url"), item.get("link")])
                        elif isinstance(item, str):
                            candidates.append(item)
                elif isinstance(js_val, dict):
                    if js_val.get("type") != "ad":
                        candidates.extend(
                            [js_val.get("cmd"), js_val.get("url"), js_val.get("link")])
            candidates.extend(
                [res.get("cmd"), res.get("url"), res.get("link")])
            if "data" in res and isinstance(res["data"], list):
                for item in res["data"]:
                    if isinstance(item, dict) and item.get("type") != "ad":
                        candidates.extend(
                            [item.get("cmd"), item.get("url"), item.get("link")])
                    elif isinstance(item, str):
                        candidates.append(item)

        for c in candidates:
            if c and isinstance(c, str):
                next_url = c.strip()
                # Variable substitution (EStalker standard)
                next_url = re.sub(r'%mac%', self.mac,
                                  next_url, flags=re.IGNORECASE)
                next_url = re.sub(r'%token%', self.token,
                                  next_url, flags=re.IGNORECASE)

                # Split off prefix commands like "ffmpeg ", "auto ", "ffrt ", etc.
                parts = next_url.split(None, 1)
                if len(parts) == 2 and ("://" in parts[1] or parts[1].startswith("/")):
                    next_url = parts[1].strip()

                if next_url.startswith(("http://", "https://", "rtmp://", "rtsp://", "mms://")):
                    return next_url
        return None

    def create_link(self, cmd, is_live=True):
        if not cmd:
            return None
        clean_cmd = str(cmd).strip()

        # Split off player command prefixes (e.g., "ffmpeg ", "auto ", "ffrt ")
        parts = clean_cmd.split(None, 1)
        if len(parts) == 2 and (parts[0] in ("ffmpeg", "auto", "ffrt") or "://" in parts[1]):
            clean_cmd = parts[1].strip()

        if clean_cmd.startswith(("http://", "https://", "rtmp://", "rtsp://")):
            return clean_cmd

        if clean_cmd.startswith("stalker://series_ep/"):
            try:
                # Format: stalker://series_ep/<season_cmd_base64>/<ep_num>
                ep_parts = clean_cmd.replace("stalker://series_ep/", "").split("/")
                if len(ep_parts) >= 2:
                    season_cmd_b64, ep_num = ep_parts[0], ep_parts[1]
                    p = {
                        "cmd": season_cmd_b64,
                        "series": str(ep_num),
                        "disable_ad": "0",
                        "download": "0",
                        "force_ch_link_check": "0"
                    }
                    res = self._request("vod", "create_link", p)
                    link = self._extract_url_from_create_link(res)
                    if link:
                        return link
            except Exception as e:
                print(f"[LukaTV] Error resolving series episode link: {e}")

        if clean_cmd.startswith("stalker://vod_series/"):
            try:
                parts = clean_cmd.replace("stalker://vod_series/", "").split("/")
                if len(parts) >= 3:
                    s_id, seas_id, ep_id = parts[0], parts[1], parts[2]
                    file_res = self._request("vod", "get_ordered_list", {"movie_id": s_id, "season_id": seas_id, "episode_id": ep_id})
                    file_data = file_res.get("data", []) if isinstance(file_res, dict) else file_res
                    if isinstance(file_data, list) and file_data and isinstance(file_data[0], dict):
                        clean_cmd = file_data[0].get("cmd", "") or f"/media/file_{ep_id}.mpg"
                    elif isinstance(file_data, dict):
                        clean_cmd = file_data.get("cmd", "") or f"/media/file_{ep_id}.mpg"
            except Exception as e:
                print(f"[LukaTV] Error resolving vod series cmd: {e}")

        # If VOD command starts with /media/<id>, resolve movie with get_ordered_list
        if not is_live and clean_cmd.startswith("/media/"):
            try:
                m_match = re.search(r'/media/(\d+)', clean_cmd)
                if m_match:
                    media_id = m_match.group(1)
                    ext = os.path.splitext(clean_cmd)[1] or ".mp4"
                    clean_cmd = f"/media/file_{media_id}{ext}"
            except Exception:
                pass

        req_types = ["itv", "vod"] if is_live else ["vod", "itv"]
        for r_type in req_types:
            for forced_storage in (None, "", "undefined", "false"):
                params = {
                    "cmd": clean_cmd,
                    "series": "",
                    "disable_ad": "0",
                    "download": "0",
                    "force_ch_link_check": "1" if is_live else "0"
                }
                if forced_storage:
                    params["forced_storage"] = forced_storage

                res = self._request(r_type, "create_link", params)
                link = self._extract_url_from_create_link(res)
                if link:
                    return link

        return None

    def get_short_epg(self, stream_id):
        cached = get_epg_cache(stream_id)
        if cached:
            return cached

        res = self._request("itv", "get_short_epg", {
                            "ch_id": stream_id, "size": 10})
        epg = []
        data = res.get("data", []) if isinstance(res, dict) else res

        if isinstance(data, list):
            from datetime import datetime
            for item in data[:2]:
                title = item.get("name", "")
                t_time = item.get("time", "")
                t_to = item.get("time_to", "")

                def fmt_time(t):
                    if not t:
                        return ""
                    try:
                        if str(t).isdigit():
                            return datetime.fromtimestamp(int(t)).strftime("%H:%M")
                        elif ":" in str(t):
                            return str(t).split()[-1][:5]
                    except Exception:
                        pass
                    return ""

                start = fmt_time(t_time)
                end = fmt_time(t_to)

                time_str = f"{start} - {end}" if start and end else start
                if title:
                    epg.append(f"{time_str} {title}" if time_str else title)

        if epg:
            set_epg_cache(stream_id, epg)

        return epg

    def get_cached_counts(self):
        cache_key = f"st_counts_{self.host}_{self.mac}"
        return get_api_cache(cache_key)

    def get_content_counts(self):
        cache_key = f"st_counts_{self.host}_{self.mac}"
        cached = get_api_cache(cache_key)
        if cached:
            return cached

        live_count = 0
        vod_count = 0
        series_count = 0

        try:
            res_itv = self._request("itv", "get_ordered_list", {
                                    "genre": "*", "p": 1})
            data = res_itv.get("data", []) if isinstance(
                res_itv, dict) else res_itv
            if isinstance(res_itv, dict) and "total_items" in res_itv and res_itv["total_items"]:
                live_count = int(res_itv["total_items"])
            elif isinstance(data, list):
                live_count = len(data)
        except Exception:
            pass

        try:
            res_vod = self._request("vod", "get_ordered_list", {
                                    "category": "*", "p": 1})
            data = res_vod.get("data", []) if isinstance(
                res_vod, dict) else res_vod
            if isinstance(res_vod, dict) and "total_items" in res_vod and res_vod["total_items"]:
                vod_count = int(res_vod["total_items"])
            elif isinstance(data, list):
                vod_count = len(data)
        except Exception:
            pass

        try:
            res_ser = self._request("series", "get_ordered_list", {
                                    "category": "*", "p": 1})
            data = res_ser.get("data", []) if isinstance(
                res_ser, dict) else res_ser
            if isinstance(res_ser, dict) and "total_items" in res_ser and res_ser["total_items"]:
                series_count = int(res_ser["total_items"])
            elif isinstance(data, list):
                series_count = len(data)
        except Exception:
            pass

        live_cats_count = 0
        vod_cats_count = 0
        series_cats_count = 0
        try:
            lc = self.get_live_categories()
            live_cats_count = len(lc) if isinstance(lc, list) else 0
        except Exception:
            pass
        try:
            vc = self.get_vod_categories()
            vod_cats_count = len(vc) if isinstance(vc, list) else 0
        except Exception:
            pass
        try:
            sc = self.get_series_categories()
            series_cats_count = len(sc) if isinstance(sc, list) else 0
        except Exception:
            pass

        counts = {
            "live": live_count,
            "movies": vod_count,
            "series": series_count,
            "live_cats": live_cats_count,
            "movies_cats": vod_cats_count,
            "series_cats": series_cats_count,
        }
        set_api_cache(cache_key, counts)
        return counts
