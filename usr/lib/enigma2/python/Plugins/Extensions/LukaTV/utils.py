import datetime
import gzip
import io
import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
import zlib

try:
    from Components.config import config
except ImportError:
    config = None

PLUGIN_NAME = "Luka TV"
PLUGIN_VERSION = "LukaTV v1.0.8"
PLUGIN_AUTHOR = "MNASR"
PLUGIN_YEAR = "2026"
CACHE_EXPIRY = 6 * 3600  # 6 hours
EPG_CACHE_EXPIRY = 15 * 60  # 15 minutes for Now/Next EPG


def get_cache_dir():
    try:
        if config and hasattr(config.plugins, "LukaTV") and hasattr(config.plugins.LukaTV, "cache_location"):
            cdir = config.plugins.LukaTV.cache_location.value
            if cdir:
                if not os.path.exists(cdir):
                    os.makedirs(cdir, exist_ok=True)
                return cdir
    except Exception:
        pass
    base_dir = "/etc/enigma2/lukatv"
    try:
        if not os.path.exists(base_dir):
            os.makedirs(base_dir, exist_ok=True)
    except Exception:
        pass
    return base_dir


def get_cache_filepath(key):
    base_dir = get_cache_dir()
    safe_key = "".join(c for c in key if c.isalnum() or c in ('_', '-'))
    return os.path.join(base_dir, f"luka_cache_{safe_key}.json")


# --- DEDICATED EPG CACHE ---
def get_epg_cache(stream_id):
    filepath = "/tmp/lukatv_epg_cache.json"
    if not os.path.exists(filepath):
        return None
    try:
        with open(filepath, "r") as f:
            cache = json.load(f)
        if isinstance(cache, dict) and str(stream_id) in cache:
            entry = cache[str(stream_id)]
            if (time.time() - entry.get("timestamp", 0)) < EPG_CACHE_EXPIRY:
                return entry["data"]
    except Exception:
        pass
    return None


def set_epg_cache(stream_id, data):
    filepath = "/tmp/lukatv_epg_cache.json"
    cache = {}
    if os.path.exists(filepath):
        try:
            with open(filepath, "r") as f:
                cache = json.load(f)
        except Exception:
            pass
    if not isinstance(cache, dict):
        cache = {}
    cache[str(stream_id)] = {"timestamp": time.time(), "data": data}
    try:
        with open(filepath, "w") as f:
            json.dump(cache, f, indent=4)
    except Exception:
        pass


def is_cache_enabled():
    try:
        return config.plugins.LukaTV.enable_cache.value
    except Exception:
        return True


def get_api_cache(key):
    if not is_cache_enabled():
        return None
    filepath = get_cache_filepath(key)
    if not os.path.exists(filepath):
        return None
    try:
        with open(filepath, "r") as f:
            cache = json.load(f)
        if isinstance(cache, dict) and key in cache:
            entry = cache[key]
            if (time.time() - entry.get("timestamp", 0)) < CACHE_EXPIRY:
                return entry["data"]
    except Exception:
        pass
    return None


def set_api_cache(key, data):
    if not is_cache_enabled():
        return
    cleanup_expired_cache(24)
    filepath = get_cache_filepath(key)
    cache = {}
    if os.path.exists(filepath):
        try:
            with open(filepath, "r") as f:
                cache = json.load(f)
        except Exception:
            pass

    if not isinstance(cache, dict):
        cache = {}
    cache[key] = {"timestamp": time.time(), "data": data}
    try:
        with open(filepath, "w") as f:
            json.dump(cache, f, indent=4)
    except Exception:
        pass


def cleanup_expired_cache(max_age_hours=24):
    try:
        import glob
        now = time.time()
        max_age_sec = max_age_hours * 3600
        dirs = {get_cache_dir(), "/etc/enigma2/lukatv"}
        for d in dirs:
            for pattern in (
                os.path.join(d, "cache_*.json"),
                os.path.join(d, "luka_cache_*.json")
            ):
                for filepath in glob.glob(pattern):
                    try:
                        if (now - os.path.getmtime(filepath)) > max_age_sec:
                            os.remove(filepath)
                    except Exception:
                        pass
    except Exception:
        pass


def get_ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def get_urllib_opener():
    ctx = get_ssl_context()
    handlers = [urllib.request.HTTPSHandler(context=ctx)]
    return urllib.request.build_opener(*handlers)


def fetch_data(url, headers=None, timeout=10):
    if headers is None:
        headers = {}
    headers["Accept-Encoding"] = "gzip, deflate"
    req = urllib.request.Request(url, headers=headers)
    try:
        opener = get_urllib_opener()
        with opener.open(req, timeout=timeout) as response:
            data = response.read()
            encoding = response.info().get('Content-Encoding')
            if encoding == 'gzip':
                data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            elif encoding == 'deflate':
                data = zlib.decompress(data)
            return data
    except Exception as e:
        print(f"[LukaTV] fetch_data failed for {url[:70]}: {e}")
        return None


def fetch_json(url, headers=None, timeout=10):
    data = fetch_data(url, headers, timeout)
    if data:
        try:
            return json.loads(data.decode('utf-8'))
        except Exception:
            return None
    return None


def build_query_url(base_url, params):
    if not params:
        return base_url
    query = urllib.parse.urlencode(params)
    return f"{base_url}?{query}" if "?" not in base_url else f"{base_url}&{query}"


def get_stalker_account_info(portal, headers):
    url = f"{portal}?type=account_info&action=get_main_info&JsHttpRequest=1-xml"
    res = fetch_json(url, headers, timeout=8)
    if isinstance(res, dict) and "js" in res and isinstance(res["js"], dict):
        js = res["js"]
        exp = js.get("phone") or js.get(
            "end_date") or js.get("expire_billing_date")
        if exp and str(exp).lower() not in ["unknown", "null", "none", ""]:
            return exp

    url_sub = f"{portal}?type=itv&action=get_subscription&JsHttpRequest=1-xml"
    res_sub = fetch_json(url_sub, headers, timeout=8)
    if isinstance(res_sub, dict) and "js" in res_sub and isinstance(res_sub["js"], dict):
        js_s = res_sub["js"]
        exp_s = js_s.get("end_date") or js_s.get("expire_billing_date")
        if exp_s and str(exp_s).lower() not in ["unknown", "null", "none", ""]:
            return exp_s

    return "Unknown"


def format_expiry_date(timestamp):
    if not timestamp or str(timestamp).strip().lower() in ["null", "", "none", "false", "0"]:
        return "Expired Date: Unlimited"

    val_str = str(timestamp).strip()
    if val_str.lower() in ["unlimited", "never"]:
        return "Expired Date: Unlimited"

    if val_str.startswith("0000") or val_str.lower() == "unknown":
        return "Expired Date: Unknown"

    # If it's a numeric timestamp (seconds or milliseconds)
    if val_str.isdigit():
        try:
            ts = int(val_str)
            if ts <= 0:
                return "Expired Date: Unlimited"
            if ts > 100000000000:  # millisecond timestamp
                ts //= 1000
            exp_date = datetime.datetime.fromtimestamp(ts)
            now = datetime.datetime.now()
            delta = exp_date - now
            days = delta.days
            date_str = exp_date.strftime("%Y/%m/%d %H:%M")
            if days < 0:
                return f"Expired Date: {date_str} (Expired)"
            elif days == 0:
                return f"Expired Date: {date_str} (Expires Today)"
            else:
                return f"Expired Date: {date_str} ({days} days)"
        except Exception:
            return f"Expired Date: {val_str}"

    # Try multiple common date string formats
    clean_date = re.sub(r'\s*(am|pm)\b', '', val_str,
                        flags=re.IGNORECASE).strip()
    date_formats = [
        "%B %d, %Y, %I:%M",
        "%B %d, %Y",
        "%b %d, %Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y",
    ]
    for fmt in date_formats:
        try:
            exp_date = datetime.datetime.strptime(clean_date, fmt)
            now = datetime.datetime.now()
            delta = exp_date - now
            days = delta.days
            date_str = exp_date.strftime("%Y/%m/%d %H:%M")
            if days < 0:
                return f"Expired Date: {date_str} (Expired)"
            elif days == 0:
                return f"Expired Date: {date_str} (Expires Today)"
            else:
                return f"Expired Date: {date_str} ({days} days)"
        except (ValueError, TypeError):
            continue

    return f"Expired Date: {val_str}"


DEFAULT_TMDB_KEY = "3c3efcf47c3577558812bb9d64019d65"


def read_subdl_api_key():
    # Check candidate files: plugin folder or /etc/enigma2/lukatv/
    plugin_dir = os.path.dirname(__file__)
    candidate_files = [
        os.path.join(plugin_dir, "lukatv_subdl_api.txt"),
        "/etc/enigma2/lukatv/lukatv_subdl_api.txt"
    ]
    for file_path in candidate_files:
        if os.path.exists(file_path):
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        s = line.strip()
                        if not s or s.startswith("#"):
                            continue
                        if ":" in s:
                            s = s.split(":", 1)[1].strip()
                        val = s.strip('"').strip("'").strip()
                        if len(val) >= 6:
                            return val
            except Exception:
                pass

    # Fallback to config if available
    try:
        from Components.config import config
        if hasattr(config.plugins, "LukaTV") and hasattr(config.plugins.LukaTV, "subdl_api_key"):
            cfg_val = config.plugins.LukaTV.subdl_api_key.value
            if cfg_val and str(cfg_val).strip():
                return str(cfg_val).strip()
    except Exception:
        pass

    return ""


def read_tmdb_api_key():
    # Check candidate files: plugin folder or /etc/enigma2/lukatv/
    plugin_dir = os.path.dirname(__file__)
    candidate_files = [
        os.path.join(plugin_dir, "lukatv_tmdb_key.txt"),
        "/etc/enigma2/lukatv/lukatv_tmdb_key.txt"
    ]
    for file_path in candidate_files:
        if os.path.exists(file_path):
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        s = line.strip()
                        if not s or s.startswith("#"):
                            continue
                        if ":" in s:
                            s = s.split(":", 1)[1].strip()
                        val = s.strip('"').strip("'").strip()
                        if len(val) >= 6:
                            return val
            except Exception:
                pass

    # Fallback to config if available
    try:
        from Components.config import config
        if hasattr(config.plugins, "LukaTV") and hasattr(config.plugins.LukaTV, "tmdb_api_key"):
            cfg_val = config.plugins.LukaTV.tmdb_api_key.value
            if cfg_val and str(cfg_val).strip():
                return str(cfg_val).strip()
    except Exception:
        pass

    return DEFAULT_TMDB_KEY


def get_api_keys_status():
    tmdb_eff = read_tmdb_api_key()
    tmdb_is_custom = bool(tmdb_eff and tmdb_eff != DEFAULT_TMDB_KEY)
    subdl_val = read_subdl_api_key()
    return {
        "tmdb_api_key": tmdb_eff if tmdb_is_custom else "",
        "tmdb_is_custom": tmdb_is_custom,
        "tmdb_default_available": True,
        "subdl_api_key": subdl_val,
        "subdl_configured": bool(subdl_val),
    }


def _sync_config_api_key(attr_name, value):
    try:
        from Components.config import config, configfile
        if hasattr(config.plugins, "LukaTV") and hasattr(config.plugins.LukaTV, attr_name):
            cfg_item = getattr(config.plugins.LukaTV, attr_name)
            cfg_item.value = value
            cfg_item.save()
            configfile.save()
    except Exception:
        pass


def save_subdl_api_key(key, allow_empty=False):
    key = str(key or "").strip()
    plugin_file = os.path.join(os.path.dirname(__file__), "lukatv_subdl_api.txt")
    etc_dir = "/etc/enigma2/lukatv"
    etc_file = os.path.join(etc_dir, "lukatv_subdl_api.txt")

    if not key:
        if not allow_empty:
            return False
        for path in (plugin_file, etc_file):
            if os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
        _sync_config_api_key("subdl_api_key", "")
        return True

    saved = False
    if os.path.exists(plugin_file):
        try:
            with open(plugin_file, "w", encoding="utf-8") as f:
                f.write(f"{key}\n")
            saved = True
        except Exception:
            pass

    try:
        os.makedirs(etc_dir, exist_ok=True)
        with open(etc_file, "w", encoding="utf-8") as f:
            f.write(f"{key}\n")
        saved = True
    except Exception:
        pass

    _sync_config_api_key("subdl_api_key", key)
    return saved


def save_tmdb_api_key(key, allow_empty=False):
    key = str(key or "").strip()
    plugin_file = os.path.join(os.path.dirname(__file__), "lukatv_tmdb_key.txt")
    etc_dir = "/etc/enigma2/lukatv"
    etc_file = os.path.join(etc_dir, "lukatv_tmdb_key.txt")

    if not key:
        if not allow_empty:
            return False
        for path in (plugin_file, etc_file):
            if os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
        _sync_config_api_key("tmdb_api_key", DEFAULT_TMDB_KEY)
        return True

    saved = False
    if os.path.exists(plugin_file):
        try:
            with open(plugin_file, "w", encoding="utf-8") as f:
                f.write(f"{key}\n")
            saved = True
        except Exception:
            pass

    try:
        os.makedirs(etc_dir, exist_ok=True)
        with open(etc_file, "w", encoding="utf-8") as f:
            f.write(f"{key}\n")
        saved = True
    except Exception:
        pass

    _sync_config_api_key("tmdb_api_key", key)
    return saved


def log_lukatv(tag, msg):
    try:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        formatted = f"[LukaTV {tag} {timestamp}] {msg}"
        print(formatted)
        log_path = "/tmp/lukatv.log"
        if not os.path.exists("/tmp") and os.name == "nt":
            import tempfile
            log_path = os.path.join(tempfile.gettempdir(), "lukatv.log")
        else:
            os.makedirs("/tmp", exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(formatted + "\n")
    except Exception:
        pass
