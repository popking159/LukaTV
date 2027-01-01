from Components.config import config


def get_global_user_agent():
    """Reads the static User-Agent from the user's settings."""
    try:
        ua = config.plugins.LukaTV.user_agent.value
        if ua and str(ua).strip():
            return str(ua).strip()
    except Exception:
        pass
    return "Mozilla/5.0 (QtEmbedded; U; Linux; C) AppleWebKit/533.3 (KHTML, like Gecko) MAG200 stbapp ver: 2 rev: 250 Safari/533.3"


def get_xtream_headers():
    return {
        "User-Agent": get_global_user_agent(),
        "Accept": "*/*"
    }


def get_stalker_headers(mac, token=None):
    headers = {
        "User-Agent": get_global_user_agent(),
        "Cookie": f"mac={mac}; stb_lang=en; timezone=GMT",
        "X-User-Agent": "Model: MAG250; Link:",
        "Accept": "*/*"
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers
