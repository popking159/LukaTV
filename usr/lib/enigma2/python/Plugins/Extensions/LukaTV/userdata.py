import hashlib
import json
import os

USER_DATA_FILE = "/etc/enigma2/lukatv_userdata.json"
CURRENT_ACCOUNT_KEY = None


def set_current_account_key(key):
    global CURRENT_ACCOUNT_KEY
    if key:
        CURRENT_ACCOUNT_KEY = str(key).strip()


def get_current_account_key():
    return CURRENT_ACCOUNT_KEY or "default"


def get_account_key(api_client=None):
    if api_client is not None:
        if hasattr(api_client, "account_key") and api_client.account_key:
            return api_client.account_key
        if hasattr(api_client, "base_url") and hasattr(api_client, "username"):
            raw = f"xtream_{api_client.base_url}_{api_client.username}"
            return f"xtream_{hashlib.md5(raw.lower().encode()).hexdigest()[:16]}"
        if hasattr(api_client, "mac"):
            raw = f"{getattr(api_client, 'host', '')}_{api_client.mac}_{getattr(api_client, 'username', '')}"
            return f"stalker_{hashlib.md5(raw.lower().encode()).hexdigest()[:16]}"
        if hasattr(api_client, "filepath"):
            return f"m3u_{hashlib.md5(api_client.filepath.lower().encode()).hexdigest()[:16]}"
    return get_current_account_key()


def load_raw_user_data():
    if not os.path.exists(USER_DATA_FILE):
        return {}
    try:
        with open(USER_DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_raw_user_data(data):
    try:
        os.makedirs(os.path.dirname(USER_DATA_FILE), exist_ok=True)
        with open(USER_DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception:
        pass


def load_user_data(api_client=None, account_key=None):
    raw = load_raw_user_data()
    key = account_key or get_account_key(api_client)

    accounts = raw.get("accounts")
    if isinstance(accounts, dict) and key in accounts:
        return accounts[key]

    return {}


def save_user_data(data, api_client=None, account_key=None):
    raw = load_raw_user_data()
    key = account_key or get_account_key(api_client)

    if "accounts" not in raw or not isinstance(raw["accounts"], dict):
        raw["accounts"] = {}

    raw["accounts"][key] = data
    save_raw_user_data(raw)


def _get_item_key(item_data):
    if not isinstance(item_data, dict):
        return str(item_data or "")
    return str(
        item_data.get("_persistent_url")
        or item_data.get("url")
        or item_data.get("stream_id")
        or item_data.get("series_id")
        or item_data.get("name")
        or ""
    )


def toggle_favorite(category, item_data, api_client=None):
    raw = load_raw_user_data()
    key = get_account_key(api_client)

    if "accounts" not in raw or not isinstance(raw["accounts"], dict):
        raw["accounts"] = {}
    if key not in raw["accounts"] or not isinstance(raw["accounts"][key], dict):
        raw["accounts"][key] = {}

    acc_data = raw["accounts"][key]
    if category not in acc_data or not isinstance(acc_data[category], dict):
        acc_data[category] = {"favorites": [], "history": [], "hidden": []}
    if "favorites" not in acc_data[category]:
        acc_data[category]["favorites"] = []

    favs = acc_data[category]["favorites"]
    item_url = _get_item_key(item_data)
    if not item_url:
        return

    exists = False
    for f in list(favs):
        if _get_item_key(f) == item_url:
            exists = True
            favs.remove(f)
            break

    if not exists:
        favs.append(item_data)

    save_raw_user_data(raw)


def is_favorite(category, item_url, preloaded_data=None, api_client=None):
    if preloaded_data is not None:
        data = preloaded_data
    else:
        data = load_user_data(api_client=api_client)

    favs = data.get(category, {}).get("favorites", [])
    target = str(item_url or "")
    return any(_get_item_key(x) == target for x in favs)


def add_to_history(category, item_data, api_client=None):
    raw = load_raw_user_data()
    key = get_account_key(api_client)

    if "accounts" not in raw or not isinstance(raw["accounts"], dict):
        raw["accounts"] = {}
    if key not in raw["accounts"] or not isinstance(raw["accounts"][key], dict):
        raw["accounts"][key] = {}

    acc_data = raw["accounts"][key]
    if category not in acc_data or not isinstance(acc_data[category], dict):
        acc_data[category] = {"favorites": [], "history": [], "hidden": []}
    if "history" not in acc_data[category]:
        acc_data[category]["history"] = []

    history = acc_data[category]["history"]
    item_url = _get_item_key(item_data)
    if not item_url:
        return

    history = [x for x in history if _get_item_key(x) != item_url]
    history.insert(0, item_data)
    acc_data[category]["history"] = history[:20]
    save_raw_user_data(raw)


def get_hidden_items(category, preloaded_data=None, api_client=None):
    if preloaded_data is not None:
        data = preloaded_data
    else:
        data = load_user_data(api_client=api_client)
    return data.get(category, {}).get("hidden", [])


def save_hidden_items(category, hidden_urls, api_client=None):
    raw = load_raw_user_data()
    key = get_account_key(api_client)

    if "accounts" not in raw or not isinstance(raw["accounts"], dict):
        raw["accounts"] = {}
    if key not in raw["accounts"] or not isinstance(raw["accounts"][key], dict):
        raw["accounts"][key] = {}

    acc_data = raw["accounts"][key]
    if category not in acc_data or not isinstance(acc_data[category], dict):
        acc_data[category] = {"favorites": [], "history": [], "hidden": []}
    acc_data[category]["hidden"] = hidden_urls
    save_raw_user_data(raw)
