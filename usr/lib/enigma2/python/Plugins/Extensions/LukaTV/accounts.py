import glob
import hashlib
import json
import math
import os
import re
import shutil
import ssl
import threading
import time
import urllib.request
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from Components.ActionMap import ActionMap
from Components.FileList import FileList
from Components.Label import Label
from Components.MenuList import MenuList
from Components.ScrollLabel import ScrollLabel
from Components.config import config
from enigma import eListboxPythonMultiContent, gFont, RT_HALIGN_LEFT, RT_HALIGN_CENTER, RT_VALIGN_CENTER, ePoint, eSize  # type: ignore
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from .LukaTVKeyboard import LukaTVKeyboard as VirtualKeyBoard
from twisted.internet import reactor  # type: ignore

from .list_format import build_account_entry, get_cached_png, get_icon_path
from .m3u import M3uAPI
from .res_utils import get_adapted_skin, is_hd, is_wqhd, scale_coord
from .stalker import StalkerAPI
from .updater import get_raw_update_url, safe_call_from_thread
from .utils import PLUGIN_VERSION, get_cache_dir
from .xtream import XtreamAPI

LUKATV_DIR = "/etc/enigma2/lukatv"
XTREAM_FILE = f"{LUKATV_DIR}/lukatv_xtream.txt"
STALKER_FILE = f"{LUKATV_DIR}/lukatv_stalker.txt"
M3U_DIR = f"{LUKATV_DIR}/m3u"
SHORTCUTS_FILE = f"{LUKATV_DIR}/shortcuts.json"
EXPIRY_NOTIF_FILE = f"{LUKATV_DIR}/expiry_notified.json"

XTREAM_FREE_URL = "https://github.com/popking159/LukaTV/blob/main/lukatv_xtream.txt"
STALKER_FREE_URL = "https://github.com/popking159/LukaTV/blob/main/lukatv_stalker.txt"


def get_account_key_for_acc(acc, acc_type=None):
    atype = acc_type or acc.get("_type", "xtream")
    if atype == "xtream":
        url = (acc.get("host", "") or "").rstrip("/").lower()
        user = (acc.get("username", "") or "").strip().lower()
        return f"xtream_{hashlib.md5((url + user).encode()).hexdigest()[:16]}"
    elif atype == "stalker":
        url = (acc.get("url", "") or "").rstrip("/").lower()
        raw_mac = acc.get("mac", "")
        try:
            mac = StalkerAPI.normalize_mac(raw_mac).lower()
        except Exception:
            mac = raw_mac.replace("-", ":").strip().lower()
        user = (acc.get("username", "") or "").strip().lower()
        return f"stalker_{hashlib.md5(f'{url}_{mac}_{user}'.encode()).hexdigest()[:16]}"
    elif atype == "m3u":
        fp = (acc.get("filepath", "") or "").strip().lower()
        return f"m3u_{hashlib.md5(fp.encode()).hexdigest()[:16]}"
    return ""


def load_account_statuses():
    statuses = {}
    for base in (get_cache_dir(), LUKATV_DIR):
        stat_file = os.path.join(base, "account_status.json")
        if os.path.exists(stat_file):
            try:
                with open(stat_file, "r") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        statuses.update(data)
            except Exception:
                pass
    return statuses


TIMEZONE_COUNTRY_MAP = {
    "Europe/Amsterdam": ("NL", "Netherlands"),
    "Europe/Andorra": ("AD", "Andorra"),
    "Europe/Athens": ("GR", "Greece"),
    "Europe/Belgrade": ("RS", "Serbia"),
    "Europe/Berlin": ("DE", "Germany"),
    "Europe/Bratislava": ("SK", "Slovakia"),
    "Europe/Brussels": ("BE", "Belgium"),
    "Europe/Bucharest": ("RO", "Romania"),
    "Europe/Budapest": ("HU", "Hungary"),
    "Europe/Copenhagen": ("DK", "Denmark"),
    "Europe/Dublin": ("IE", "Ireland"),
    "Europe/Helsinki": ("FI", "Finland"),
    "Europe/Istanbul": ("TR", "Turkey"),
    "Europe/Kyiv": ("UA", "Ukraine"),
    "Europe/Kiev": ("UA", "Ukraine"),
    "Europe/Lisbon": ("PT", "Portugal"),
    "Europe/Ljubljana": ("SI", "Slovenia"),
    "Europe/London": ("GB", "United Kingdom"),
    "Europe/Luxembourg": ("LU", "Luxembourg"),
    "Europe/Madrid": ("ES", "Spain"),
    "Europe/Monaco": ("MC", "Monaco"),
    "Europe/Oslo": ("NO", "Norway"),
    "Europe/Paris": ("FR", "France"),
    "Europe/Prague": ("CZ", "Czech Republic"),
    "Europe/Riga": ("LV", "Latvia"),
    "Europe/Rome": ("IT", "Italy"),
    "Europe/Sofia": ("BG", "Bulgaria"),
    "Europe/Stockholm": ("SE", "Sweden"),
    "Europe/Tallinn": ("EE", "Estonia"),
    "Europe/Vienna": ("AT", "Austria"),
    "Europe/Vilnius": ("LT", "Lithuania"),
    "Europe/Warsaw": ("PL", "Poland"),
    "Europe/Zagreb": ("HR", "Croatia"),
    "Europe/Zurich": ("CH", "Switzerland"),
    "Africa/Cairo": ("EG", "Egypt"),
    "Africa/Casablanca": ("MA", "Morocco"),
    "Africa/Tunis": ("TN", "Tunisia"),
    "Africa/Algiers": ("DZ", "Algeria"),
    "Africa/Johannesburg": ("ZA", "South Africa"),
    "Asia/Riyadh": ("SA", "Saudi Arabia"),
    "Asia/Dubai": ("AE", "United Arab Emirates"),
    "Asia/Kuwait": ("KW", "Kuwait"),
    "Asia/Beirut": ("LB", "Lebanon"),
    "Asia/Amman": ("JO", "Jordan"),
    "Asia/Baghdad": ("IQ", "Iraq"),
    "Asia/Qatar": ("QA", "Qatar"),
    "Asia/Bahrain": ("BH", "Bahrain"),
    "Asia/Muscat": ("OM", "Oman"),
    "Asia/Jerusalem": ("IL", "Israel"),
    "America/New_York": ("US", "United States"),
    "America/Chicago": ("US", "United States"),
    "America/Denver": ("US", "United States"),
    "America/Los_Angeles": ("US", "United States"),
    "America/Toronto": ("CA", "Canada"),
    "America/Montreal": ("CA", "Canada"),
    "America/Vancouver": ("CA", "Canada"),
    "America/Sao_Paulo": ("BR", "Brazil"),
    "Australia/Sydney": ("AU", "Australia"),
    "Australia/Melbourne": ("AU", "Australia")
}

KNOWN_ASN_MAP = {
    "50266": ("NL", "Netherlands", "Odido Netherlands B.V."),
    "1136": ("NL", "Netherlands", "KPN B.V."),
    "33915": ("NL", "Netherlands", "VodafoneZiggo"),
    "3215": ("FR", "France", "Orange S.A."),
    "12322": ("FR", "France", "Free SAS"),
    "29447": ("FR", "France", "SFR"),
    "5410": ("FR", "France", "Bouygues Telecom"),
    "3320": ("DE", "Germany", "Deutsche Telekom AG"),
    "6805": ("DE", "Germany", "Telefonica Germany"),
    "3209": ("DE", "Germany", "Vodafone GmbH"),
    "30722": ("IT", "Italy", "Vodafone Italia"),
    "12874": ("IT", "Italy", "Fastweb"),
    "3269": ("IT", "Italy", "Telecom Italia"),
    "3352": ("ES", "Spain", "Telefonica de Espana"),
    "12479": ("ES", "Spain", "Orange Espagne"),
    "12430": ("ES", "Spain", "Vodafone Espana"),
    "2856": ("GB", "United Kingdom", "British Telecom"),
    "5607": ("GB", "United Kingdom", "Sky UK"),
    "5089": ("GB", "United Kingdom", "Virgin Media"),
    "8452": ("EG", "Egypt", "Telecom Egypt"),
    "24863": ("EG", "Egypt", "Vodafone Egypt"),
    "36992": ("EG", "Egypt", "Etisalat Egypt"),
    "25019": ("SA", "Saudi Arabia", "STC"),
    "35753": ("SA", "Saudi Arabia", "Mobily"),
    "5384": ("AE", "United Arab Emirates", "Etisalat"),
    "15802": ("AE", "United Arab Emirates", "Du"),
    "7018": ("US", "United States", "AT&T"),
    "7922": ("US", "United States", "Comcast"),
    "20115": ("US", "United States", "Charter")
}

_ASN_CACHE = {}


def get_country_flag(code):
    if code and len(code) == 2 and code.isalpha():
        return "".join(chr(127397 + ord(c.upper())) for c in code)
    return ""


def lookup_asn_info(asn_str):
    if not asn_str:
        return None
    asn_key = str(asn_str).strip().upper().replace("AS", "")
    if asn_key in KNOWN_ASN_MAP:
        return KNOWN_ASN_MAP[asn_key]
    if asn_key in _ASN_CACHE:
        return _ASN_CACHE[asn_key]
    try:
        url = f"https://stat.ripe.net/data/as-overview/data.json?resource=AS{asn_key}"
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Enigma2; LukaTV)"})
        with urllib.request.urlopen(req, timeout=2.5, context=ctx) as r:
            data = json.loads(r.read().decode("utf-8"))
            holder = data.get("data", {}).get("holder", "")
            if holder:
                res = ("", "", holder)
                _ASN_CACHE[asn_key] = res
                return res
    except Exception:
        pass
    return None


COUNTRY_NAMES = {
    "NL": "Netherlands", "FR": "France", "DE": "Germany", "GB": "United Kingdom",
    "UK": "United Kingdom", "US": "United States", "CA": "Canada", "IT": "Italy",
    "ES": "Spain", "BE": "Belgium", "CH": "Switzerland", "AT": "Austria",
    "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland",
    "TR": "Turkey", "EG": "Egypt", "SA": "Saudi Arabia", "AE": "UAE",
    "MA": "Morocco", "DZ": "Algeria", "TN": "Tunisia", "IQ": "Iraq",
    "LB": "Lebanon", "JO": "Jordan", "SY": "Syria", "PS": "Palestine",
    "KW": "Kuwait", "QA": "Qatar", "BH": "Bahrain", "OM": "Oman",
    "YE": "Yemen", "RU": "Russia", "UA": "Ukraine", "PL": "Poland",
    "RO": "Romania", "GR": "Greece", "PT": "Portugal", "BR": "Brazil",
    "AR": "Argentina", "IN": "India", "PK": "Pakistan", "AU": "Australia"
}


def extract_account_geo(info, acc_type="xtream"):
    if not isinstance(info, dict):
        return {}

    country = None
    country_name = None
    geo_locked = False
    geo_info = []
    tz = None

    if acc_type == "stalker":
        prof = info.get("full_profile") or info
        c = prof.get("country")
        if c and str(c).strip().lower() not in ("none", "null", "unknown", ""):
            country = str(c).strip().upper()
            country_name = COUNTRY_NAMES.get(country, country)

        asn_val = prof.get("asn")
        asn_str = None
        if isinstance(asn_val, list) and asn_val:
            asn_str = str(asn_val[0]).strip()
        elif isinstance(asn_val, (str, int)) and str(asn_val).strip() not in ("", "0", "none", "null"):
            asn_str = str(asn_val).strip()

        asn_lock = str(prof.get("asn_lock", "0")).strip() in ("1", "true", "yes")
        country_lock = bool(prof.get("country_lock_date"))
        isp_lock = bool(prof.get("isp_lock_date"))

        if asn_str or asn_lock or country_lock or isp_lock:
            geo_locked = True

        if asn_str:
            asn_details = lookup_asn_info(asn_str)
            if asn_details and asn_details[0]:
                country = country or asn_details[0]
                country_name = country_name or asn_details[1]
                geo_info.append(f"ASN {asn_str} ({asn_details[2]})")
            elif asn_details and asn_details[2]:
                geo_info.append(f"ASN {asn_str} ({asn_details[2]})")
            else:
                geo_info.append(f"ASN {asn_str}")

        if country_lock:
            geo_info.append("Country Locked")
        if isp_lock:
            geo_info.append("ISP Locked")

        tz = prof.get("default_timezone") or prof.get("timezone")
        if tz and tz in TIMEZONE_COUNTRY_MAP:
            t_code, t_name = TIMEZONE_COUNTRY_MAP[tz]
            country = country or t_code
            country_name = country_name or t_name
            if not geo_info:
                geo_info.append(f"{t_name} ({tz})")
    else:
        # Xtream
        u_info = info.get("user_info") if isinstance(info.get("user_info"), dict) else info
        s_info = info.get("server_info") if isinstance(info.get("server_info"), dict) else (u_info.get("server_info") or {})

        c = u_info.get("country") or u_info.get("allowed_countries") or info.get("country") or info.get("allowed_countries")
        if str(u_info.get("country_lock", "")).strip() in ("1", "true", "yes"):
            geo_locked = True
            geo_info.append("Country Locked")

        if isinstance(c, list) and c:
            country = str(c[0]).strip().upper()
            country_name = COUNTRY_NAMES.get(country, country)
            geo_locked = True
            geo_info.append(f"Allowed: {country}")
        elif c and str(c).strip().lower() not in ("none", "null", "unknown", ""):
            country = str(c).strip().upper()
            country_name = COUNTRY_NAMES.get(country, country)

        tz = s_info.get("timezone") or u_info.get("timezone") or info.get("timezone")
        if tz and tz in TIMEZONE_COUNTRY_MAP:
            t_code, t_name = TIMEZONE_COUNTRY_MAP[tz]
            country = country or t_code
            country_name = country_name or t_name
            if not geo_info:
                geo_info.append(f"{t_name} ({tz})")

    if country and not country_name:
        country_name = COUNTRY_NAMES.get(country, country)

    flag = get_country_flag(country) if country else ""
    info_text = " | ".join(geo_info)
    if geo_locked and country_name:
        info_text = f"Locked to {country_name}" + (f" ({info_text})" if info_text else "")
    elif not geo_locked and country_name and not info_text:
        info_text = country_name

    return {
        "country": country or "",
        "country_name": country_name or "",
        "geo_locked": geo_locked,
        "geo_info": info_text,
        "timezone": tz or "",
        "flag": flag
    }


def save_account_status(acc_id, status, remaining=None, expiry=None, country=None, country_name=None, geo_locked=None, geo_info=None, flag=None):
    if not acc_id:
        return
    statuses = load_account_statuses()
    prev = statuses.get(acc_id)
    if not isinstance(prev, dict):
        prev = {"status": status}

    prev["status"] = status
    if remaining is not None:
        prev["remaining"] = remaining
    if expiry is not None:
        prev["expiry"] = expiry
    if country is not None:
        prev["country"] = country
    if country_name is not None:
        prev["country_name"] = country_name
    if geo_locked is not None:
        prev["geo_locked"] = bool(geo_locked)
    if geo_info is not None:
        prev["geo_info"] = geo_info
    if flag is not None:
        prev["flag"] = flag

    statuses[acc_id] = prev
    for base in {get_cache_dir(), LUKATV_DIR}:
        try:
            os.makedirs(base, exist_ok=True)
            stat_file = os.path.join(base, "account_status.json")
            with open(stat_file, "w") as f:
                json.dump(statuses, f, indent=4)
        except Exception:
            pass


def get_account_remaining_days(user_info):
    """Returns remaining days (int), float('inf') for unlimited, or None if unknown."""
    if not user_info or not isinstance(user_info, dict):
        return None
    fp = user_info.get("full_profile") if isinstance(user_info.get("full_profile"), dict) else {}
    for src in (user_info, fp):
        for k in ("exp_date", "exp_ts", "expTs"):
            if k not in src:
                continue
            raw = src.get(k)
            if raw is None:
                continue
            s = str(raw).strip().lower()
            if s in ("null", "none", "0", "unlimited", "never", ""):
                if s in ("0", "unlimited", "never", "null", "none"):
                    return float("inf")
                continue
            try:
                exp_ts = int(float(s))
                if exp_ts <= 0:
                    return float("inf")
                return int(math.ceil((exp_ts - time.time()) / 86400.0))
            except Exception:
                pass
    for src in (user_info, fp):
        for k in ("formatted_expiry", "expiry", "end_date", "phone"):
            val = str(src.get(k) or "")
            if not val:
                continue
            if "unlimited" in val.lower():
                return float("inf")
            m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", val)
            if m:
                try:
                    dt = datetime.strptime(m.group(1), "%Y-%m-%d")
                    exp_ts = dt.timestamp() + 86399
                    return int(math.ceil((exp_ts - time.time()) / 86400.0))
                except Exception:
                    pass
    return None


def format_remaining_badge(user_info):
    """Formats a concise remaining-days badge string for dashboard display."""
    days = get_account_remaining_days(user_info)
    if days is None:
        return ""
    if math.isinf(days):
        return "∞ Unlimited"
    if days <= 0:
        return "✗ Expired"
    if days == 1:
        return "⚠ 1 Day left"
    if days <= 10:
        return f"⚠ {days} Days left"
    return f"{days} Days left"


def _load_expiry_notif_map():
    for base in (LUKATV_DIR, get_cache_dir()):
        p = os.path.join(base, "expiry_notified.json")
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
            except Exception:
                pass
    return {}


def _save_expiry_notif_map(data):
    for base in {LUKATV_DIR, get_cache_dir()}:
        try:
            os.makedirs(base, exist_ok=True)
            with open(os.path.join(base, "expiry_notified.json"), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass


def evaluate_expiry_alert(account_key, account_name, user_info):
    """
    Checks 10d / 5d / 1d / expired milestones with once-per-day deduplication.
    Returns (message, is_critical) or (None, False).
    """
    days = get_account_remaining_days(user_info)
    if days is None or math.isinf(days):
        return (None, False)
    if days <= 0:
        milestone = "expired"
        is_critical = True
        msg = f"⚠ Account Expired: {account_name} has expired! Please renew or switch account."
    elif days == 1:
        milestone = "1d"
        is_critical = True
        msg = f"⚠ Expiry Reminder: Only 1 day left for {account_name}!"
    elif days <= 5:
        milestone = "5d"
        is_critical = True
        msg = f"⚠ Expiry Reminder: Only {days} days left for {account_name}!"
    elif days <= 10:
        milestone = "10d"
        is_critical = False
        msg = f"⚠ Expiry Reminder: Only {days} days left for {account_name}!"
    else:
        return (None, False)

    today = datetime.now().strftime("%Y-%m-%d")
    dedup_key = f"{today}|{account_key or 'default'}|{milestone}"
    notif_map = _load_expiry_notif_map()
    if notif_map.get(dedup_key):
        return (None, False)
    # Prune stale entries older than today
    notif_map = {k: v for k, v in notif_map.items() if k.startswith(today + "|")}
    notif_map[dedup_key] = True
    _save_expiry_notif_map(notif_map)
    return (msg, is_critical)


def get_account_status(acc, acc_type=None):
    acc_id = get_account_key_for_acc(acc, acc_type)
    if not acc_id:
        return None
    statuses = load_account_statuses()
    if acc_id in statuses:
        val = statuses[acc_id]
        if isinstance(val, dict):
            return val.get("status", "ok")
        return val

    # Check if this account was pre-opened and cached on disk
    dirs = {get_cache_dir(), LUKATV_DIR}
    for d in dirs:
        if not os.path.exists(d):
            continue
        if glob.glob(os.path.join(d, f"cache_{acc_id}_*.json")):
            return "ok"

    atype = acc_type or acc.get("_type", "xtream")
    if atype == "xtream":
        user = (acc.get("username", "") or "").strip().lower()
        if user:
            for d in dirs:
                if not os.path.exists(d):
                    continue
                if glob.glob(os.path.join(d, f"luka_cache_xt_*_{user}_*.json")) or \
                   glob.glob(os.path.join(d, f"luka_cache_xt_counts_*_{user}.json")):
                    return "ok"
    elif atype == "m3u":
        for d in dirs:
            if not os.path.exists(d):
                continue
            if glob.glob(os.path.join(d, f"luka_cache_m3u_counts_{acc_id}.json")):
                return "ok"

    return None


def get_account_meta(acc, acc_type=None):
    acc_id = get_account_key_for_acc(acc, acc_type)
    if not acc_id:
        return {}
    statuses = load_account_statuses()
    val = statuses.get(acc_id)
    if isinstance(val, dict):
        return val
    return {}


def is_account_vpn(acc, acc_type=None):
    return False


def parse_xtream_account_from_line(line):
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if not line.startswith("http"):
        return None
    try:
        parsed = urlparse(line)
        host = f"{parsed.scheme}://{parsed.netloc}"
        qs = parse_qs(parsed.query)
        user = qs.get("username", [""])[0] or qs.get("user", [""])[0]
        pwd = qs.get("password", [""])[0] or qs.get("pass", [""])[0]
        fmt = qs.get("output", ["ts"])[0]
        ptype = qs.get("type", ["m3u_plus"])[0]

        if not user or not pwd:
            parts = re.split(r"[\s#|]+", line)
            if len(parts) >= 3 and parts[0].startswith("http"):
                p_url = urlparse(parts[0])
                host = f"{p_url.scheme}://{p_url.netloc}"
                user = parts[1].strip()
                pwd = parts[2].strip()

        if user and pwd:
            netloc = urlparse(host).netloc or host
            name = f"{netloc} - {user}"
            return {
                "name": name,
                "host": host,
                "username": user,
                "password": pwd,
                "stream_format": fmt,
                "playlist_type": ptype,
                "_type": "xtream"
            }
    except Exception:
        pass
    return None


def format_stalker_account_line(acc):
    url = (acc.get("url") or acc.get("host") or "").strip()
    mac = StalkerAPI.normalize_mac(acc.get("mac", "")).upper()
    user = acc.get("username", "").strip() if acc.get("username") else ""
    pwd = acc.get("password", "").strip() if acc.get("password") else ""
    if not url or not mac:
        return ""
    if user or pwd:
        return f"{url} | {mac} | {user} | {pwd}\n"
    return f"{url} | {mac}\n"


def parse_stalker_accounts_from_text(text):
    accounts = []
    current_url = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        # Format 1: Single line pipe-separated: URL | MAC [| user | pass]
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            if parts and parts[0].startswith("http"):
                p_url = parts[0]
                raw_mac = parts[1] if len(parts) > 1 else ""
                mac = StalkerAPI.normalize_mac(raw_mac).upper()
                if mac and len(mac) == 17:
                    user = parts[2] if len(parts) > 2 else ""
                    pwd = parts[3] if len(parts) > 3 else ""
                    parsed = urlparse(p_url)
                    name = f"{parsed.netloc} - {mac}"
                    accounts.append({
                        "name": name,
                        "url": p_url,
                        "mac": mac,
                        "username": user,
                        "password": pwd,
                        "_type": "stalker"
                    })
                    current_url = p_url
                    continue

        # Format 2: Space separated: URL MAC [user pass]
        if line.startswith("http"):
            tokens = line.split()
            if len(tokens) >= 2:
                p_url = tokens[0].strip()
                raw_mac = tokens[1].strip()
                mac = StalkerAPI.normalize_mac(raw_mac).upper()
                if mac and len(mac) == 17:
                    user = tokens[2] if len(tokens) > 2 else ""
                    pwd = tokens[3] if len(tokens) > 3 else ""
                    parsed = urlparse(p_url)
                    name = f"{parsed.netloc} - {mac}"
                    accounts.append({
                        "name": name,
                        "url": p_url,
                        "mac": mac,
                        "username": user,
                        "password": pwd,
                        "_type": "stalker"
                    })
                    current_url = p_url
                    continue
            current_url = line
        else:
            # Format 3: Legacy multi-line (URL on previous line, MAC on this line)
            parts = line.split("#")
            raw_mac = parts[0].strip()
            mac = StalkerAPI.normalize_mac(raw_mac).upper()
            if mac and len(mac) == 17 and current_url:
                user = parts[1].strip() if len(parts) > 1 else ""
                pwd = parts[2].strip() if len(parts) > 2 else ""
                parsed = urlparse(current_url)
                name = f"{parsed.netloc} - {mac}"
                accounts.append({
                    "name": name,
                    "url": current_url,
                    "mac": mac,
                    "username": user,
                    "password": pwd,
                    "_type": "stalker"
                })
    return accounts


def get_accounts_counts():
    counts = {"xtream": 0, "stalker": 0, "m3u": 0}
    if os.path.exists(XTREAM_FILE):
        try:
            with open(XTREAM_FILE, "r") as f:
                for line in f:
                    if parse_xtream_account_from_line(line):
                        counts["xtream"] += 1
        except Exception:
            pass
    if os.path.exists(STALKER_FILE):
        try:
            with open(STALKER_FILE, "r") as f:
                counts["stalker"] = len(
                    parse_stalker_accounts_from_text(f.read()))
        except Exception:
            pass
    if os.path.exists(M3U_DIR):
        try:
            for file in os.listdir(M3U_DIR):
                if file.lower().endswith((".m3u", ".m3u8")):
                    counts["m3u"] += 1
        except Exception:
            pass
    return counts


def load_shortcuts():
    if os.path.exists(SHORTCUTS_FILE):
        try:
            with open(SHORTCUTS_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    # Create default shortcut file if missing
    default = {"070": "http://cafott.com:80"}
    os.makedirs(os.path.dirname(SHORTCUTS_FILE), exist_ok=True)
    try:
        with open(SHORTCUTS_FILE, "w") as f:
            json.dump(default, f, indent=4)
    except Exception:
        pass
    return default


def get_theme():
    try:
        return config.plugins.LukaTV.theme_color.value
    except Exception:
        return "cyan"


class LukaTVFileBrowser(Screen):
    skin = """
    <screen name="LukaTVFileBrowser" position="center,center" size="1200,800" title="Select M3U File">
        <widget name="filelist" position="20,20" size="1160,700" scrollbarMode="showOnDemand" font="Regular;32" itemHeight="45"/>
        <eLabel position="20,740" size="200,40" backgroundColor="#1a222c" cornerRadius="6" zPosition="1" />
        <eLabel position="20,775" size="200,5" backgroundColor="#43a047" cornerRadius="2" zPosition="2" />
        <widget name="key_green" position="20,740" size="200,35" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="240,740" size="200,40" backgroundColor="#1a222c" cornerRadius="6" zPosition="1" />
        <eLabel position="240,775" size="200,5" backgroundColor="#e53935" cornerRadius="2" zPosition="2" />
        <widget name="key_red" position="240,740" size="200,35" font="Regular;24" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session):
        self.skin = get_adapted_skin(LukaTVFileBrowser.skin)
        Screen.__init__(self, session)
        self["key_green"] = Label("Select")
        self["key_red"] = Label("Cancel")
        self["filelist"] = FileList(
            "/", matchingPattern=r"(?i)^.*\.(m3u|m3u8)")

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "ok": self.ok,
            "green": self.ok,
            "cancel": self.close,
            "red": self.close
        }, -1)

    def ok(self):
        if self["filelist"].canDescent():
            self["filelist"].descent()
        else:
            filename = self["filelist"].getFilename()
            if filename:
                self.close(filename)


class LukaTVAccountInfoScreen(Screen):
    skin_template = """
    <screen name="LukaTVAccountInfoScreen" position="center,center" size="1920,1080" title="Account Details" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,30" size="1770,90" font="Regular;60" halign="center" valign="center" transparent="1" />
        <widget name="scrolltext" position="75,150" size="1770,780" font="Regular;32" transparent="1" />
        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" />
    </screen>
    """

    def __init__(self, session, title, text_data):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION)
        Screen.__init__(self, session)
        self["title_label"] = Label(title)
        self["scrolltext"] = ScrollLabel(text_data)
        self["info"] = Label("Press EXIT to close | Up/Down to scroll")
        self["actions"] = ActionMap(["SetupActions", "DirectionActions"], {
                                    "cancel": self.close, "ok": self.close, "up": self["scrolltext"].pageUp, "down": self["scrolltext"].pageDown}, -1)


def build_form_entry(title, value, is_button=False):
    res = [{"title": title, "value": value, "is_button": is_button}]
    theme = get_theme()
    suffix = "_wqhd" if is_wqhd() else ("_hd" if is_hd() else "")
    base_dir = f"/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}"

    if is_button:
        bg_path = f"{base_dir}/login_bg{suffix}.png"
        if suffix and not os.path.exists(bg_path):
            bg_path = f"{base_dir}/login_bg.png"
        bg = get_cached_png(bg_path)
        # Center the 1100px image by starting at x=10
        res.append(
            (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHABLEND, scale_coord(10), scale_coord(10), scale_coord(1100), scale_coord(100), bg))
        res.append((eListboxPythonMultiContent.TYPE_TEXT, 0, scale_coord(10), scale_coord(1120),
                   scale_coord(100), 0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, " "))
        res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(10), scale_coord(10),
                   scale_coord(1100), scale_coord(100), 0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, title))
    else:
        bg_path = f"{base_dir}/cell_bg{suffix}.png"
        if suffix and not os.path.exists(bg_path):
            bg_path = f"{base_dir}/cell_bg.png"
        bg = get_cached_png(bg_path)
        # Center the 1100px image by starting at x=10
        res.append(
            (eListboxPythonMultiContent.TYPE_PIXMAP_ALPHABLEND, scale_coord(10), scale_coord(10), scale_coord(1100), scale_coord(100), bg))

        # The dummy text hack to repair the alpha channel
        res.append((eListboxPythonMultiContent.TYPE_TEXT, 0, scale_coord(10), scale_coord(1120),
                   scale_coord(100), 0, RT_HALIGN_CENTER | RT_VALIGN_CENTER, " "))

        # Placeholder Logic
        val_str = str(value).strip() if value else ""
        show_value = True

        # Check if the field is empty or contains only the default prefixes
        if val_str == "":
            show_value = False
        elif title in ("Host URL or DNS", "Portal URL") and val_str == "http://":
            show_value = False
        elif title == "MAC Address" and val_str == "00:1A:79:":
            show_value = False

        if show_value:
            # Display the entered credentials (masking the password for security)
            disp_text = "*" * len(val_str) if title == "Password" else val_str
            res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(30), scale_coord(10), scale_coord(1060), scale_coord(100),
                       0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, disp_text, 0xFFFFFF, 0xFFFFFF))
        else:
            # Display the Title as a dimmer placeholder if nothing is entered yet
            res.append((eListboxPythonMultiContent.TYPE_TEXT, scale_coord(30), scale_coord(10), scale_coord(1060), scale_coord(100),
                       0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title, 0xAAAAAA, 0xAAAAAA))

    return res


class LukaTVAddAccountScreen(Screen):
    skin_template = """
    <screen name="LukaTVAddAccountScreen" position="center,center" size="1920,1080" title="Add User" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <widget name="title_label" position="400,100" size="1120,90" font="Regular;60" halign="left" valign="center" transparent="1" foregroundColor="#FFFFFF" />

        <widget name="list" position="400,250" size="1120,720" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel1120120.png" transparent="1" />

        <widget name="info" position="400,980" size="1120,40" font="Regular;30" halign="center" foregroundColor="#aaaaaa" transparent="1" />
    </screen>
    """

    def __init__(self, session, acc_type="xtream", edit_acc=None):
        from .asset_generator import apply_skin_background
        self.skin = apply_skin_background(
            self.skin_template, get_theme()).replace("{theme}", get_theme())
        Screen.__init__(self, session)
        self.session = session
        self.acc_type = acc_type
        self.edit_acc = edit_acc

        title = "Edit User" if edit_acc else "Add User"
        self["title_label"] = Label(title)
        self["info"] = Label("OK: Edit Field / Save | EXIT: Cancel")

        if edit_acc:
            if acc_type == "xtream":
                self.form_data = {
                    "name": edit_acc.get("name", ""),
                    "user": edit_acc.get("username", ""),
                    "pass": edit_acc.get("password", ""),
                    "host": edit_acc.get("host", "http://"),
                    "mac": "00:1A:79:"
                }
            else:
                self.form_data = {
                    "name": edit_acc.get("name", ""),
                    "user": edit_acc.get("username", ""),
                    "pass": edit_acc.get("password", ""),
                    "host": edit_acc.get("url", "http://"),
                    "mac": edit_acc.get("mac", "00:1A:79:")
                }
        else:
            self.form_data = {
                "name": "",
                "user": "",
                "pass": "",
                "host": "http://",
                "mac": "00:1A:79:"
            }

        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(40)))
        self["list"].l.setItemHeight(scale_coord(120))

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.close,
            "red": self.close,
            "ok": self.keyOK
        }, -2)

        self.update_list()

    def update_list(self):
        list_data = []
        list_data.append(build_form_entry("Any Name", self.form_data["name"]))

        if self.acc_type == "xtream":
            list_data.append(build_form_entry(
                "Username", self.form_data["user"]))
            list_data.append(build_form_entry(
                "Password", self.form_data["pass"]))
            list_data.append(build_form_entry(
                "Host URL or DNS", self.form_data["host"]))
        else:
            list_data.append(build_form_entry(
                "MAC Address", self.form_data["mac"]))
            list_data.append(build_form_entry(
                "Portal URL", self.form_data["host"]))

        btn_title = "Save Changes" if self.edit_acc else "Add User"
        list_data.append(build_form_entry(btn_title, "", is_button=True))
        self["list"].setList(list_data)

    def keyOK(self):
        current = self["list"].getCurrent()
        if not current:
            return

        idx = self["list"].getSelectedIndex()
        item = current[0]

        if item["is_button"]:
            self.save()
        else:
            field_map_xtream = ["name", "user", "pass", "host"]
            field_map_stalker = ["name", "mac", "host"]
            self.active_field = field_map_xtream[idx] if self.acc_type == "xtream" else field_map_stalker[idx]
            is_mac = (self.acc_type == "stalker" and self.active_field == "mac")
            self.session.openWithCallback(self.keyboard_closed, VirtualKeyBoard,
                                          title=f"Enter {item['title']}:", text=self.form_data[self.active_field],
                                          is_mac=is_mac)

    def keyboard_closed(self, result):
        if result is not None:
            self.form_data[self.active_field] = result
            self.update_list()

    def save(self):
        host_val = self.form_data["host"].strip()
        shortcuts = load_shortcuts()

        # Instantly swap shortcut codes like "070" to full URLs
        if host_val in shortcuts:
            host_val = shortcuts[host_val]
        elif not host_val.startswith("http"):
            host_val = "http://" + host_val

        name_val = self.form_data["name"].strip()
        parsed = urlparse(host_val)

        if self.acc_type == "xtream":
            fmt = self.edit_acc.get(
                "stream_format", "ts") if self.edit_acc else "ts"
            ptype = self.edit_acc.get(
                "playlist_type", "m3u_plus") if self.edit_acc else "m3u_plus"
            final_name = name_val if name_val else f"{parsed.netloc} - {self.form_data['user']}"
            acc = {
                "_type": "xtream",
                "name": final_name,
                "host": host_val,
                "username": self.form_data["user"].strip(),
                "password": self.form_data["pass"].strip(),
                "playlist_type": ptype,
                "stream_format": fmt
            }
        else:
            norm_mac = StalkerAPI.normalize_mac(self.form_data["mac"])
            final_name = name_val if name_val else f"{parsed.netloc} - {norm_mac}"
            acc = {
                "_type": "stalker",
                "name": final_name,
                "url": host_val,
                "mac": norm_mac,
                "username": self.form_data.get("user", "").strip(),
                "password": self.form_data.get("pass", "").strip()
            }

        self.close(acc)


def _build_multi_delete_entry(title, is_selected, item_idx):
    res = [item_idx]
    icon_file = "check.png" if is_selected else "uncheck.png"
    skins_dir = os.path.join(os.path.dirname(__file__), "skins")
    icon_path = get_icon_path(skins_dir, icon_file)
    png = get_cached_png(icon_path)
    if png:
        res.append((
            eListboxPythonMultiContent.TYPE_PIXMAP_ALPHATEST,
            scale_coord(20), scale_coord(8), scale_coord(44), scale_coord(44), png
        ))
    else:
        res.append((
            eListboxPythonMultiContent.TYPE_TEXT,
            scale_coord(20), 0, scale_coord(60), scale_coord(60),
            0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, "[X]" if is_selected else "[ ]"
        ))
    res.append((
        eListboxPythonMultiContent.TYPE_TEXT,
        scale_coord(85), 0, scale_coord(1640), scale_coord(60),
        0, RT_HALIGN_LEFT | RT_VALIGN_CENTER, title
    ))
    return res


class LukaTVMultiDeleteAccountsScreen(Screen):
    skin_template = """
    <screen name="LukaTVMultiDeleteAccountsScreen" position="center,center" size="1920,1080" title="Select Accounts to Delete" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,30" size="1500,90" font="Regular;54" halign="left" valign="center" transparent="1" />

        <widget name="list" position="75,150" size="1770,720" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel177060.png" transparent="1" />
        <eLabel position="1855,150" size="6,720" backgroundColor="#222222" zPosition="2" />
        <widget name="scrollbar_thumb" position="1855,150" size="6,120" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
        <widget name="row_beacon" position="61,158" size="8,44" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <widget name="info" position="75,930" size="1770,45" font="Regular;34" halign="center" transparent="1" />

        <eLabel position="75,990" size="280,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1034" size="280,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,990" size="280,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="375,990" size="280,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="375,1034" size="280,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="375,990" size="280,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="675,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="675,1034" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="675,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
    </screen>
    """

    def __init__(self, session, acc_type, account_entries):
        from .asset_generator import ListSelectionAnimator, apply_skin_background, get_theme_hex
        theme_hex = get_theme_hex()
        self.skin = apply_skin_background(self.skin_template, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", theme_hex)
        Screen.__init__(self, session)
        self.session = session
        self.acc_type = acc_type
        self.account_entries = list(account_entries or [])
        self.selected_indices = set()
        self.menu_entries = []

        self["title_label"] = Label(f"Select {acc_type.upper()} Accounts to Delete")
        self["info"] = Label(
            "OK: Toggle Select | RED: Delete Selected | GREEN: Select/Deselect All | EXIT: Cancel")
        self["key_red"] = Label("Delete (0)")
        self["key_green"] = Label("Select All")
        self["key_yellow"] = Label("Cancel")
        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        self["list"] = MenuList([], enableWrapAround=True, content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(32)))
        self["list"].l.setItemHeight(scale_coord(60))

        self.list_animator = ListSelectionAnimator(
            self["list"], 1770, 60,
            beacon_widget=self["row_beacon"],
            list_x=75, list_y=150, visible_rows=12,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=1855, sb_y=150, sb_w=6, sb_h=720
        )
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "ok": self.toggle_current,
            "red": self.confirm_delete_selected,
            "green": self.toggle_select_all,
            "yellow": self.cancel_screen,
            "cancel": self.cancel_screen,
        }, -1)

        self.onLayoutFinish.append(self.render_list)

    def render_list(self):
        self.menu_entries = []
        for idx, acc in enumerate(self.account_entries):
            name = acc.get("name") or f"Account #{idx + 1}"
            if self.acc_type == "xtream":
                label = f"{idx + 1}. {name} ({acc.get('username', '')})"
            elif self.acc_type == "stalker":
                label = f"{idx + 1}. {name}"
            else:
                label = f"{idx + 1}. {name}"
            self.menu_entries.append(
                _build_multi_delete_entry(label, idx in self.selected_indices, idx)
            )
        self["list"].setList(self.menu_entries)
        self["key_red"].setText(f"Delete ({len(self.selected_indices)})")
        if self.account_entries and len(self.selected_indices) == len(self.account_entries):
            self["key_green"].setText("Deselect All")
        else:
            self["key_green"].setText("Select All")
        self.update_scrollbar()

    def update_scrollbar(self):
        total = len(self.menu_entries)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 12
        bar_h = scale_coord(720)
        bar_y = scale_coord(150)
        bar_x = scale_coord(1855)
        bar_w = scale_coord(6)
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

    def toggle_current(self):
        cur = self["list"].getCurrent()
        if not cur:
            return
        idx = cur[0]
        if idx in self.selected_indices:
            self.selected_indices.remove(idx)
        else:
            self.selected_indices.add(idx)
        sel_pos = self["list"].getSelectedIndex()
        self.render_list()
        self["list"].moveToIndex(sel_pos)

    def toggle_select_all(self):
        if self.account_entries and len(self.selected_indices) == len(self.account_entries):
            self.selected_indices.clear()
        else:
            self.selected_indices = set(range(len(self.account_entries)))
        sel_pos = self["list"].getSelectedIndex()
        self.render_list()
        if self.menu_entries:
            self["list"].moveToIndex(sel_pos)

    def confirm_delete_selected(self):
        if not self.selected_indices:
            self.session.open(
                MessageBox,
                "No accounts selected. Press OK to select accounts.",
                MessageBox.TYPE_INFO,
                timeout=3
            )
            return
        count = len(self.selected_indices)
        label = self.acc_type.upper()
        self.session.openWithCallback(
            self._on_delete_confirmed,
            MessageBox,
            f"Are you sure you want to delete {count} selected {label} account(s)?",
            MessageBox.TYPE_YESNO,
            default=False
        )

    def _on_delete_confirmed(self, confirmed):
        if confirmed:
            self.close(sorted(self.selected_indices))

    def cancel_screen(self):
        self.close(None)


class LukaTVAccountSelectScreen(Screen):
    skin_template = """
    <screen name="LukaTVAccountSelectScreen" position="center,center" size="1920,1080" title="Select Account" backgroundColor="transparent" flags="wfNoBorder">
        <ePixmap pixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/bg_strip.png" position="0,0" size="1920,1080" zPosition="-1" alphatest="on" />
        <eLabel text="{version}" position="1600,30" size="250,45" font="Regular;30" foregroundColor="#AAAAAA" halign="right" transparent="1" />
        <widget name="title_label" position="75,30" size="1770,90" font="Regular;60" halign="center" valign="center" transparent="1" />

        <widget name="list" position="75,150" size="1770,720" scrollbarMode="showNever" selectionPixmap="/usr/lib/enigma2/python/Plugins/Extensions/LukaTV/skins/{theme}/sel1770120.png" transparent="1" />
        <eLabel position="1855,150" size="6,720" backgroundColor="#222222" zPosition="2" />
        <widget name="scrollbar_thumb" position="1855,150" size="6,120" backgroundColor="{theme_hex}" zPosition="3" transparent="0" />
        <widget name="row_beacon" position="61,164" size="8,92" backgroundColor="{theme_hex}" cornerRadius="4" zPosition="4" transparent="0" />

        <widget name="info" position="75,930" size="1770,45" font="Regular;36" halign="center" transparent="1" />

        {buttons_xml}
    </screen>
    """

    def __init__(self, session, acc_type="xtream", on_login_success=None):
        if acc_type in ("xtream", "stalker"):
            buttons_xml = """
        <eLabel position="75,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1034" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="345,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="345,1034" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="345,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="615,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="615,1034" size="250,6" backgroundColor="#fdd835" cornerRadius="3" zPosition="2" />
        <widget name="key_yellow" position="615,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="885,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="885,1034" size="250,6" backgroundColor="#1e88e5" cornerRadius="3" zPosition="2" />
        <widget name="key_blue" position="885,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />
            """
        else:
            buttons_xml = """
        <eLabel position="75,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="75,1034" size="250,6" backgroundColor="#e53935" cornerRadius="3" zPosition="2" />
        <widget name="key_red" position="75,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <eLabel position="345,990" size="250,50" backgroundColor="#1a222c" cornerRadius="8" zPosition="1" />
        <eLabel position="345,1034" size="250,6" backgroundColor="#43a047" cornerRadius="3" zPosition="2" />
        <widget name="key_green" position="345,990" size="250,44" font="Regular;26" halign="center" valign="center" foregroundColor="#FFFFFF" transparent="1" zPosition="3" />

        <widget name="key_yellow" position="0,0" size="0,0" font="Regular;1" transparent="1" />
        <widget name="key_blue" position="0,0" size="0,0" font="Regular;1" transparent="1" />
            """

        from .asset_generator import apply_skin_background, get_theme_hex
        theme_hex = get_theme_hex()
        raw_skin = self.skin_template.replace("{buttons_xml}", buttons_xml)
        self.skin = apply_skin_background(raw_skin, get_theme()).replace(
            "{theme}", get_theme()).replace("{version}", PLUGIN_VERSION).replace("{theme_hex}", theme_hex)
        Screen.__init__(self, session)
        self.session = session
        self.acc_type = acc_type
        self.on_login_success = on_login_success

        self["title_label"] = Label(f"Your {acc_type.upper()} Accounts")
        self["scrollbar_thumb"] = Label()
        self["row_beacon"] = Label()
        self["row_beacon"].hide()

        if self.acc_type == "m3u":
            self["info"] = Label(
                "OK: Connect | RED: Delete File | GRN: Browse Local File | INFO: Details")
            self["key_red"] = Label("Delete File")
            self["key_green"] = Label("Browse File")
            self["key_yellow"] = Label("")
            self["key_blue"] = Label("")
        else:
            self["info"] = Label(
                "OK: Connect | RED: Delete | GRN: Add | YEL: Edit | BLU: Free | CH+/-: Move")
            self["key_red"] = Label("Delete")
            self["key_green"] = Label("Add Account")
            self["key_yellow"] = Label("Edit Account")
            self["key_blue"] = Label("Free Accounts")

        self.accounts_data = self.load_accounts()
        self.list = []
        self["list"] = MenuList([], enableWrapAround=True,
                                content=eListboxPythonMultiContent)
        self["list"].l.setFont(0, gFont("Regular", scale_coord(36)))
        self["list"].l.setFont(1, gFont("Regular", scale_coord(28)))
        self["list"].l.setItemHeight(scale_coord(120))
        from .asset_generator import ListSelectionAnimator
        self.list_animator = ListSelectionAnimator(
            self["list"], 1770, 120,
            beacon_widget=self["row_beacon"],
            list_x=75, list_y=150, visible_rows=6,
            scrollbar_widget=self["scrollbar_thumb"],
            sb_x=1855, sb_y=150, sb_w=6, sb_h=720
        )
        self.list_animator.beacon_pad_y = scale_coord(14)
        self["list"].onSelectionChanged.append(self.update_scrollbar)
        self.onClose.append(self.list_animator.stop)

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "EPGSelectActions", "MenuActions", "ChannelSelectBaseActions", "InfobarChannelSelection"], {
            "ok": self.connect_account,
            "cancel": self.close,
            "red": self.delete_account_prompt,
            "green": self.add_account_prompt,
            "yellow": self.edit_account_prompt,
            "blue": self.download_free_accounts_prompt,
            "info": self.fetch_account_info,
            "nextBouquet": self.move_up,
            "prevBouquet": self.move_down,
            "zapUp": self.move_up,
            "zapDown": self.move_down,
        }, -1)

        self.onLayoutFinish.append(self.render_list)
        self.onLayoutFinish.append(self.update_scrollbar)

    def reset_info_text(self):
        if self.acc_type == "m3u":
            self["info"].setText(
                "OK: Connect | RED: Delete File | GRN: Browse Local File | INFO: Details")
        else:
            self["info"].setText(
                "OK: Connect | RED: Delete | GRN: Add | YEL: Edit | BLU: Free | CH+/-: Move")

    def load_accounts(self):
        if not os.path.exists(LUKATV_DIR):
            os.makedirs(LUKATV_DIR, exist_ok=True)
        if not os.path.exists(M3U_DIR):
            os.makedirs(M3U_DIR, exist_ok=True)

        data = {"xtream": [], "stalker": [], "m3u": []}

        if os.path.exists(XTREAM_FILE):
            with open(XTREAM_FILE, "r") as f:
                for line in f:
                    acc = parse_xtream_account_from_line(line)
                    if acc:
                        data["xtream"].append(acc)

        if os.path.exists(STALKER_FILE):
            with open(STALKER_FILE, "r") as f:
                content = f.read()
                data["stalker"] = parse_stalker_accounts_from_text(content)

        for file in os.listdir(M3U_DIR):
            if file.lower().endswith((".m3u", ".m3u8")):
                data["m3u"].append(
                    {"name": file, "filepath": os.path.join(M3U_DIR, file)})

        return data

    def save_accounts(self):
        if not os.path.exists(LUKATV_DIR):
            os.makedirs(LUKATV_DIR, exist_ok=True)
        with open(XTREAM_FILE, "w") as f:
            for acc in self.accounts_data.get("xtream", []):
                host = acc.get("host", "").rstrip("/")
                user = acc.get("username", "")
                pwd = acc.get("password", "")
                fmt = acc.get("stream_format", "ts")
                ptype = acc.get("playlist_type", "m3u_plus")
                f.write(
                    f"{host}/get.php?username={user}&password={pwd}&type={ptype}&output={fmt}\n")

        with open(STALKER_FILE, "w") as f:
            for acc in self.accounts_data.get("stalker", []):
                line = format_stalker_account_line(acc)
                if line:
                    f.write(line)

    def render_list(self):
        self.list = []
        if self.acc_type == "xtream":
            for acc in self.accounts_data.get("xtream", []):
                name = acc.get("name")
                fmt = acc.get("stream_format", "ts")
                ptype = acc.get("playlist_type", "m3u_plus")
                meta = get_account_meta(acc, "xtream")
                geo_tag = ""
                if meta.get("country"):
                    lock_icon = " 🔒" if meta.get("geo_locked") else ""
                    geo_tag = f" | [{meta['country']}{lock_icon}]"
                desc = f"[XTREAM] Host: {acc.get('host')}{geo_tag} | User: {acc.get('username')} | Type: {ptype} | Fmt: .{fmt}"
                acc["_type"] = "xtream"
                status = get_account_status(acc, "xtream")
                self.list.append(build_account_entry(
                    name, desc, acc, "xtream", status=status))

        elif self.acc_type == "stalker":
            for acc in self.accounts_data.get("stalker", []):
                name = acc.get("name")
                mac = acc.get("mac", "")
                user = acc.get("username", "")
                meta = get_account_meta(acc, "stalker")
                geo_tag = ""
                if meta.get("country"):
                    lock_icon = " 🔒" if meta.get("geo_locked") else ""
                    geo_tag = f" | [{meta['country']}{lock_icon}]"
                if user:
                    desc = f"[STALKER] Portal: {acc.get('url')}{geo_tag} | MAC: {mac} | User: {user}"
                else:
                    desc = f"[STALKER] Portal: {acc.get('url')}{geo_tag} | MAC: {mac}"
                acc["_type"] = "stalker"
                status = get_account_status(acc, "stalker")
                self.list.append(build_account_entry(
                    name, desc, acc, "stalker", status=status))

        elif self.acc_type == "m3u":
            for acc in self.accounts_data.get("m3u", []):
                name = acc.get("name")
                desc = f"[M3U] Path: {acc.get('filepath')}"
                acc["_type"] = "m3u"
                status = get_account_status(acc, "m3u")
                self.list.append(build_account_entry(
                    name, desc, acc, "m3u", status=status))

        self["list"].setList(self.list)
        self.update_scrollbar()

    def update_scrollbar(self):
        total = len(self.list)
        idx = self["list"].getSelectedIndex() if self.get("list") else 0
        if hasattr(self, "list_animator") and self.list_animator.handle_selection(idx, total):
            return
        if not self.get("scrollbar_thumb") or not self["scrollbar_thumb"].instance:
            return
        visible = 6
        bar_h = scale_coord(720)
        bar_y = scale_coord(150)
        bar_x = scale_coord(1855)
        bar_w = scale_coord(6)
        if total <= visible:
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, bar_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, bar_h))
        else:
            thumb_height = max(scale_coord(50), int(
                bar_h * (visible / float(total))))
            scroll_range = bar_h - thumb_height
            percent = float(idx) / float(total - 1) if total > 1 else 0
            thumb_y = bar_y + int(percent * scroll_range)
            self["scrollbar_thumb"].instance.move(ePoint(bar_x, thumb_y))
            self["scrollbar_thumb"].instance.resize(eSize(bar_w, thumb_height))

    def move_up(self):
        if self.acc_type == "m3u":
            return
        current = self["list"].getCurrent()
        if not current:
            return
        acc = current[0]
        list_ref = self.accounts_data[self.acc_type]
        idx = next((i for i, item in enumerate(list_ref)
                   if item.get("name") == acc.get("name")), -1)
        if idx > 0:
            list_ref[idx], list_ref[idx-1] = list_ref[idx-1], list_ref[idx]
            self.save_accounts()
            self.render_list()
            self.select_account_by_name(acc.get("name"))

    def move_down(self):
        if self.acc_type == "m3u":
            return
        current = self["list"].getCurrent()
        if not current:
            return
        acc = current[0]
        list_ref = self.accounts_data[self.acc_type]
        idx = next((i for i, item in enumerate(list_ref)
                   if item.get("name") == acc.get("name")), -1)
        if idx >= 0 and idx < len(list_ref) - 1:
            list_ref[idx], list_ref[idx+1] = list_ref[idx+1], list_ref[idx]
            self.save_accounts()
            self.render_list()
            self.select_account_by_name(acc.get("name"))

    def select_account_by_name(self, name):
        for i, item in enumerate(self.list):
            if item[0].get("name") == name:
                self["list"].moveToIndex(i)
                break

    def fetch_account_info(self):
        current = self["list"].getCurrent()
        if not current:
            return
        self.acc_to_check = current[0]

        if self.acc_to_check.get("_type") == "m3u":
            details = f"Filepath: {self.acc_to_check.get('filepath')}"
            self.session.open(LukaTVAccountInfoScreen,
                              self.acc_to_check.get('name'), details)
            return

        self["info"].setText("Fetching Account Details from server...")
        threading.Thread(target=self._fetch_info_thread).start()

    def _fetch_info_thread(self):
        if self.acc_to_check.get("_type") == "xtream":
            client = XtreamAPI(self.acc_to_check.get("host"), self.acc_to_check.get(
                "username"), self.acc_to_check.get("password"), self.acc_to_check.get("stream_format", "ts"))
        else:
            client = StalkerAPI(
                self.acc_to_check.get("url"),
                self.acc_to_check.get("mac"),
                username=self.acc_to_check.get("username", ""),
                password=self.acc_to_check.get("password", "")
            )

        success, user_info = client.authenticate()
        acc_id = get_account_key_for_acc(
            self.acc_to_check, self.acc_to_check.get("_type"))
        if success:
            geo = extract_account_geo(user_info, self.acc_to_check.get("_type"))
            save_account_status(
                acc_id, "ok",
                remaining=user_info.get("formatted_expiry", "") if isinstance(user_info, dict) else "",
                expiry=user_info.get("formatted_expiry", "") if isinstance(user_info, dict) else "",
                country=geo.get("country"),
                country_name=geo.get("country_name"),
                geo_locked=geo.get("geo_locked"),
                geo_info=geo.get("geo_info"),
                flag=geo.get("flag")
            )
        else:
            save_account_status(acc_id, "error")
        reactor.callFromThread(self._show_info_screen, success, user_info)

    def _show_info_screen(self, success, user_info):
        self.render_list()
        self.reset_info_text()
        if success and user_info:
            title = f"{self.acc_to_check.get('name')} Details"
            formatted_info = []

            # Region and Geo Restrictions
            geo = extract_account_geo(user_info, self.acc_to_check.get("_type"))
            if geo.get("country") or geo.get("geo_info"):
                formatted_info.append("=== REGION & GEO RESTRICTIONS ===")
                lock_status = "YES (Locked to provider network/country)" if geo.get("geo_locked") else "NO (Global / Unlocked)"
                formatted_info.append(f"Geo Restricted:\t{lock_status}")
                if geo.get("country"):
                    flag_str = f" {geo.get('flag')}" if geo.get("flag") else ""
                    formatted_info.append(f"Working Country:\t{geo.get('country_name') or geo.get('country')}{flag_str} [{geo.get('country')}]")
                if geo.get("geo_info"):
                    formatted_info.append(f"Network Details:\t{geo.get('geo_info')}")
                if geo.get("timezone"):
                    formatted_info.append(f"Server Timezone:\t{geo.get('timezone')}")
                formatted_info.append("")

            formatted_info.append("=== ACCOUNT PARAMETERS ===")
            data_to_parse = user_info.get("full_profile", user_info)
            for k, v in data_to_parse.items():
                if k in ("formatted_expiry", "full_profile", "server_info"):
                    continue
                display_val = v
                if k == "exp_date" and (v is None or str(v).strip().lower() in ("null", "none", "", "0", "unlimited")):
                    display_val = "Unlimited"
                elif k in ["exp_date", "created_at"] and str(v).isdigit() and int(v) > 0:
                    try:
                        display_val = datetime.fromtimestamp(
                            int(v)).strftime('%Y-%m-%d %H:%M:%S')
                    except Exception:
                        pass
                formatted_info.append(
                    f"{str(k).replace('_', ' ').title()}:\t{display_val}")
            self.session.open(LukaTVAccountInfoScreen, title,
                              "\n".join(formatted_info))
        else:
            self.session.open(
                MessageBox, "Failed to retrieve account details.", MessageBox.TYPE_ERROR)

    # FIX: Add '=None' to stop the TypeError when you press exit
    def on_m3u_selected(self, filepath=None):
        if filepath:
            if not os.path.exists(M3U_DIR):
                os.makedirs(M3U_DIR, exist_ok=True)
            dest = os.path.join(M3U_DIR, os.path.basename(filepath))
            try:
                shutil.copy(filepath, dest)
                self.session.open(
                    MessageBox, "M3U File imported successfully!", MessageBox.TYPE_INFO)
                self.accounts_data = self.load_accounts()
                self.render_list()
            except Exception as e:
                self.session.open(
                    MessageBox, f"Failed to import file: {e}", MessageBox.TYPE_ERROR)

    def add_account_prompt(self):
        if self.acc_type == "m3u":
            self.session.openWithCallback(
                self.on_m3u_selected, LukaTVFileBrowser)
            return

        # Open the new beautiful form
        self.session.openWithCallback(
            self.on_account_form_closed, LukaTVAddAccountScreen, self.acc_type)

    def on_account_form_closed(self, new_acc=None):
        if new_acc:
            if new_acc["_type"] == "xtream":
                self.accounts_data["xtream"].append(new_acc)
            elif new_acc["_type"] == "stalker":
                self.accounts_data["stalker"].append(new_acc)

            self.save_accounts()
            self.render_list()
            self.session.open(
                MessageBox, "Account Added Successfully!", MessageBox.TYPE_INFO, timeout=3)

    def edit_account_prompt(self):
        if self.acc_type == "m3u":
            return
        current = self["list"].getCurrent()
        if not current:
            return
        self.acc_to_edit = current[0]
        self.session.openWithCallback(
            self.on_account_edit_closed, LukaTVAddAccountScreen, self.acc_type, edit_acc=self.acc_to_edit)

    def on_account_edit_closed(self, updated_acc=None):
        if not updated_acc or not hasattr(self, "acc_to_edit"):
            return
        acc_list = self.accounts_data.get(self.acc_type, [])
        for i, item in enumerate(acc_list):
            if item is self.acc_to_edit or item.get("name") == self.acc_to_edit.get("name"):
                acc_list[i] = updated_acc
                break
        self.save_accounts()
        self.render_list()
        self.select_account_by_name(updated_acc.get("name"))
        self.session.open(
            MessageBox, "Account Updated Successfully!", MessageBox.TYPE_INFO, timeout=3)

    def host_entered(self, text):
        if text:
            if self.new_acc["_type"] == "xtream":
                self.new_acc["host"] = text
                self.session.openWithCallback(
                    self.user_entered, VirtualKeyBoard, title="Enter Username:")
            else:
                self.new_acc["url"] = text
                self.session.openWithCallback(
                    self.mac_entered, VirtualKeyBoard, title="Enter MAC Address (00:1A:79...):", is_mac=True)

    # --- Delete Logic (Single / Multi-Select / Delete All) ---
    def delete_account_prompt(self):
        acc_list = self.accounts_data.get(self.acc_type, [])
        if not acc_list:
            return

        current = self["list"].getCurrent()
        current_idx = self["list"].getSelectedIndex() if current else -1
        self.acc_to_delete = current[0] if current else None
        self.acc_to_delete_idx = current_idx

        type_label = "M3U" if self.acc_type == "m3u" else self.acc_type.upper()
        total_count = len(acc_list)
        choices = []
        if self.acc_to_delete:
            choices.append((f"Delete Highlighted: {self.acc_to_delete.get('name', 'Account')}", "single"))
        choices.append(("Select Multiple Accounts to Delete...", "multi"))
        choices.append((f"Delete ALL {type_label} Accounts ({total_count})", "all"))

        self.session.openWithCallback(
            self._on_delete_mode_chosen,
            ChoiceBox,
            title=f"Delete {type_label} Accounts",
            list=choices
        )

    def _on_delete_mode_chosen(self, choice):
        if not choice or len(choice) < 2:
            return
        mode = choice[1]
        acc_list = self.accounts_data.get(self.acc_type, [])
        total_count = len(acc_list)
        type_label = "M3U" if self.acc_type == "m3u" else self.acc_type.upper()

        if mode == "single":
            if not getattr(self, "acc_to_delete", None):
                return
            self.session.openWithCallback(
                self.confirm_delete,
                MessageBox,
                f"Are you sure you want to delete:\n{self.acc_to_delete.get('name')}?",
                MessageBox.TYPE_YESNO
            )
        elif mode == "multi":
            self.session.openWithCallback(
                self._on_multi_delete_confirmed,
                LukaTVMultiDeleteAccountsScreen,
                self.acc_type,
                list(acc_list)
            )
        elif mode == "all":
            self.session.openWithCallback(
                self._on_delete_all_confirmed,
                MessageBox,
                f"Are you sure you want to delete ALL {total_count} {type_label} account(s)?\nThis cannot be undone!",
                MessageBox.TYPE_YESNO,
                default=False
            )

    def confirm_delete(self, result):
        if not result or not getattr(self, "acc_to_delete", None):
            return
        acc_type = self.acc_to_delete.get("_type") or self.acc_type
        if acc_type == "m3u":
            filepath = self.acc_to_delete.get("filepath")
            if filepath and os.path.exists(filepath):
                os.remove(filepath)
            self.accounts_data = self.load_accounts()
            self.render_list()
        else:
            acc_list = self.accounts_data.get(acc_type, [])
            idx = getattr(self, "acc_to_delete_idx", -1)
            if 0 <= idx < len(acc_list) and (
                acc_list[idx] is self.acc_to_delete
                or acc_list[idx].get("name") == self.acc_to_delete.get("name")
            ):
                acc_list.pop(idx)
            else:
                for i, item in enumerate(acc_list):
                    if item is self.acc_to_delete or item.get("name") == self.acc_to_delete.get("name"):
                        acc_list.pop(i)
                        break
            self.save_accounts()
            self.render_list()

    def _on_multi_delete_confirmed(self, indices):
        if not indices:
            return
        acc_list = self.accounts_data.get(self.acc_type, [])
        deleted = 0
        type_label = "M3U" if self.acc_type == "m3u" else self.acc_type.upper()
        for idx in sorted(set(indices), reverse=True):
            if 0 <= idx < len(acc_list):
                if self.acc_type == "m3u":
                    filepath = acc_list[idx].get("filepath")
                    if filepath and os.path.exists(filepath):
                        try:
                            os.remove(filepath)
                            deleted += 1
                        except Exception:
                            pass
                else:
                    acc_list.pop(idx)
                    deleted += 1
        if self.acc_type == "m3u":
            self.accounts_data = self.load_accounts()
        else:
            self.save_accounts()
        self.render_list()
        self.session.open(
            MessageBox,
            f"Deleted {deleted} {type_label} account(s).",
            MessageBox.TYPE_INFO,
            timeout=3
        )

    def _on_delete_all_confirmed(self, confirmed):
        if not confirmed:
            return
        acc_list = self.accounts_data.get(self.acc_type, [])
        type_label = "M3U" if self.acc_type == "m3u" else self.acc_type.upper()
        deleted = 0
        if self.acc_type == "m3u":
            for acc in list(acc_list):
                filepath = acc.get("filepath")
                if filepath and os.path.exists(filepath):
                    try:
                        os.remove(filepath)
                        deleted += 1
                    except Exception:
                        pass
            self.accounts_data = self.load_accounts()
        else:
            deleted = len(acc_list)
            self.accounts_data[self.acc_type] = []
            self.save_accounts()
        self.render_list()
        self.session.open(
            MessageBox,
            f"Deleted {deleted} {type_label} account(s).",
            MessageBox.TYPE_INFO,
            timeout=3
        )

    def connect_account(self):
        current = self["list"].getCurrent()
        if not current:
            return
        if getattr(self, "_connecting", False):
            return
        self._connecting = True
        acc = current[0]

        self["info"].setText("Connecting... Please wait.")

        threading.Thread(
            target=self._connect_account_thread,
            args=(acc,),
            daemon=True
        ).start()

    def _connect_account_thread(self, acc):
        try:
            if acc.get("_type") == "xtream":
                client = XtreamAPI(acc.get("host"), acc.get("username"), acc.get(
                    "password"), acc.get("stream_format", "ts"))
            elif acc.get("_type") == "stalker":
                client = StalkerAPI(
                    acc.get("url"),
                    acc.get("mac"),
                    username=acc.get("username", ""),
                    password=acc.get("password", "")
                )
            else:
                client = M3uAPI(acc.get("filepath"))

            success, user_info = client.authenticate()
        except Exception as e:
            success = False
            user_info = {"error": str(e)}

        reactor.callFromThread(
            self._on_connect_finished, acc, client, success, user_info
        )

    def _on_connect_finished(self, acc, client, success, user_info):
        self._connecting = False
        acc_id = get_account_key_for_acc(acc, acc.get("_type"))
        if success:
            save_account_status(acc_id, "ok")
            from .userdata import set_current_account_key
            if hasattr(client, "account_key"):
                set_current_account_key(client.account_key)
            if self.on_login_success:
                self.on_login_success(client, acc.get("name"), user_info)
            self.close()
        else:
            save_account_status(acc_id, "error")
            err_msg = "Login Failed! Check your credentials or URL."
            if isinstance(user_info, dict) and user_info.get("error"):
                err_msg = f"Login Failed!\n{user_info['error']}"
            self.render_list()
            self.session.open(
                MessageBox, err_msg, MessageBox.TYPE_ERROR)
            self.reset_info_text()

    def download_free_accounts_prompt(self):
        if self.acc_type not in ("xtream", "stalker"):
            return
        type_str = "Xtream" if self.acc_type == "xtream" else "Stalker"
        self.session.openWithCallback(
            self.on_free_accounts_confirmed,
            MessageBox,
            f"Do you want to download and add the latest free {type_str} accounts?\n(Existing accounts will not be duplicated)",
            MessageBox.TYPE_YESNO
        )

    def on_free_accounts_confirmed(self, confirmed):
        if not confirmed:
            return
        type_str = "Xtream" if self.acc_type == "xtream" else "Stalker"
        self["info"].setText(
            f"Downloading free {type_str} accounts... Please wait.")
        threading.Thread(
            target=self._download_free_accounts_thread, daemon=True).start()

    def _download_free_accounts_thread(self):
        res = download_and_merge_free_accounts(self.acc_type)
        if res.get("success"):
            safe_call_from_thread(self._after_free_accounts_download, res)
        else:
            safe_call_from_thread(self._handle_free_accounts_error, res.get("error", "Unknown error"))

    def _after_free_accounts_download(self, res):
        self.reset_info_text()
        self.accounts_data = self.load_accounts()
        self.render_list()
        added = res.get("added", 0)
        skipped = res.get("skipped", 0)
        total = res.get("total", 0)
        if added > 0:
            msg = f"Successfully added {added} new {self.acc_type.upper()} account(s)!\n(Skipped {skipped} duplicate(s))"
            self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=5)
        elif total == 0:
            msg = f"No valid {self.acc_type.upper()} accounts found in downloaded file."
            self.session.open(MessageBox, msg, MessageBox.TYPE_WARNING, timeout=5)
        else:
            msg = f"All {total} accounts in downloaded list already exist.\n(0 new accounts added, {skipped} duplicates skipped)"
            self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=5)

    def _handle_free_accounts_error(self, err_msg):
        self.reset_info_text()
        self.session.open(
            MessageBox, f"Failed to download free accounts:\n{err_msg}", MessageBox.TYPE_ERROR, timeout=6)


def download_and_merge_free_accounts(acc_type):
    """
    Downloads free accounts from github for xtream or stalker,
    merges them with existing accounts on disk, avoids duplicates,
    and saves to file.
    Returns: dict(success=bool, added=int, skipped=int, total=int, error=str)
    """
    if acc_type not in ("xtream", "stalker"):
        return {"success": False, "error": f"Invalid account type: {acc_type}", "added": 0, "skipped": 0, "total": 0}

    try:
        target_url = XTREAM_FREE_URL if acc_type == "xtream" else STALKER_FREE_URL
        raw_url = get_raw_update_url(target_url)

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        req = urllib.request.Request(
            raw_url,
            headers={"User-Agent": "Mozilla/5.0 (Enigma2; LukaTV Free Accounts)"}
        )
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            content = resp.read().decode("utf-8", errors="ignore")

        if not content or not content.strip():
            return {"success": False, "error": "Downloaded free accounts file is empty.", "total": 0, "added": 0, "skipped": 0}

        added_count = 0
        skipped_count = 0
        total_found = 0

        if not os.path.exists(LUKATV_DIR):
            os.makedirs(LUKATV_DIR, exist_ok=True)

        if acc_type == "xtream":
            existing_keys = set()
            if os.path.exists(XTREAM_FILE):
                with open(XTREAM_FILE, "r") as f:
                    for line in f:
                        acc = parse_xtream_account_from_line(line)
                        if acc:
                            h = acc.get("host", "").rstrip("/").lower()
                            u = acc.get("username", "").strip().lower()
                            if h and u:
                                existing_keys.add((h, u))

            new_lines = []
            for line in content.splitlines():
                parsed_acc = parse_xtream_account_from_line(line)
                if not parsed_acc:
                    continue
                total_found += 1
                h = parsed_acc["host"].rstrip("/").lower()
                u = parsed_acc["username"].strip().lower()
                key = (h, u)
                if key in existing_keys:
                    skipped_count += 1
                else:
                    existing_keys.add(key)
                    host = parsed_acc.get("host", "").rstrip("/")
                    user = parsed_acc.get("username", "")
                    pwd = parsed_acc.get("password", "")
                    fmt = parsed_acc.get("stream_format", "ts")
                    ptype = parsed_acc.get("playlist_type", "m3u_plus")
                    new_line = f"{host}/get.php?username={user}&password={pwd}&type={ptype}&output={fmt}\n"
                    new_lines.append(new_line)
                    added_count += 1

            if new_lines:
                with open(XTREAM_FILE, "a") as f:
                    for nl in new_lines:
                        f.write(nl)

        elif acc_type == "stalker":
            existing_accounts = []
            existing_keys = set()
            if os.path.exists(STALKER_FILE):
                with open(STALKER_FILE, "r") as f:
                    existing_accounts = parse_stalker_accounts_from_text(f.read())
                    for acc in existing_accounts:
                        u = acc.get("url", "").rstrip("/").lower()
                        m = StalkerAPI.normalize_mac(acc.get("mac", "")).upper()
                        if u and m:
                            existing_keys.add((u, m))

            parsed_list = parse_stalker_accounts_from_text(content)
            accounts_to_save = list(existing_accounts)
            for parsed_acc in parsed_list:
                total_found += 1
                u = parsed_acc["url"].rstrip("/").lower()
                m = StalkerAPI.normalize_mac(parsed_acc["mac"]).upper()
                key = (u, m)
                if key in existing_keys:
                    skipped_count += 1
                else:
                    existing_keys.add(key)
                    accounts_to_save.append(parsed_acc)
                    added_count += 1

            if added_count > 0:
                with open(STALKER_FILE, "w") as f:
                    for acc in accounts_to_save:
                        line = format_stalker_account_line(acc)
                        if line:
                            f.write(line)

        return {
            "success": True,
            "added": added_count,
            "skipped": skipped_count,
            "total": total_found,
            "type": acc_type
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "added": 0,
            "skipped": 0,
            "total": 0,
            "type": acc_type
        }
