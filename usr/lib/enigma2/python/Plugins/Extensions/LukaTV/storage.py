import os
import re
import unicodedata


class LukaStorage:
    def __init__(self):
        self.base_path = self._find_best_mount()
        self.poster_folder = self._init_dir('poster')
        self.backdrop_folder = self._init_dir('backdrop')
        self.imovie_folder = self._init_dir('imovie')
        self.logo_folder = self._init_dir('logo')

    def _find_best_mount(self):
        # Prioritize HDD, then USB, MMC, Network, and finally fallback to /tmp
        mounts = [
            "/media/hdd", "/media/usb", "/media/mmc",
            "/media/nas", "/mnt/media", "/tmp"
        ]
        for m in mounts:
            if os.path.exists(m) and os.access(m, os.W_OK):
                return m
        return "/tmp"

    def _init_dir(self, folder_name):
        path = os.path.join(self.base_path, folder_name)
        if not os.path.exists(path):
            try:
                os.makedirs(path, exist_ok=True)
            except Exception:
                pass
        return path


# Initialize a global instance
storage = LukaStorage()


# Xtreamity stripjunk + LukaTV enhanced patterns
_re_has_ascii = re.compile(r'[\x00-\x7F]')
_re_has_non_ascii = re.compile(r'[^\x00-\x7F]')
_re_end_the = re.compile(r'\s*the$', re.IGNORECASE)
_re_prefix_xx_colon = re.compile(r'^\w{2,3}\s*:\s*', re.IGNORECASE)
_re_prefix_xx_pipe = re.compile(r'^\w{2,4}\s*\|\s*', re.IGNORECASE)
_re_prefix_xx_pipe_xx = re.compile(r'^\w{2,3}\|\w{2,3}\s*', re.IGNORECASE)

_re_leading_doublepipes = re.compile(r'^\|\|.*?\|\|\s*')
_re_leading_singlepipe_block = re.compile(r'^\|.*?\|\s*')
_re_any_pipe_block = re.compile(r'\|.*?\|')

_re_leading_doublebars = re.compile(r'^┃┃.*?┃┃\s*')
_re_leading_singlebar_block = re.compile(r'^┃.*?┃\s*')
_re_any_bar_block = re.compile(r'┃.*?┃')

_re_parens = re.compile(r'\(\(.*?\)\)|\([^()]*\)')
_re_brackets = re.compile(r'\[\[.*?\]\]|\[.*?\]|\{\{.*?\}\}|\{.*?\}')
_re_lang_dash_prefix = re.compile(r'^[A-Za-z]{2,4}\s*-\s*', re.IGNORECASE)

# Strips leading track/index numbers like "01. Inception", "-02- Title"
_re_leading_num = re.compile(r'^[-★*•—_|\s:~/!#@]*(?:\d{1,3})\s*[-.:_)★*•—~/!#@]+\s*(?=[a-zA-Z\u0600-\u06FF\u0400-\u04FF\u0900-\u097F])')

_bad_strings = [
    "ae|", "al|", "ar|", "at|", "ba|", "be|", "bg|", "br|", "cg|", "ch|", "cz|", "da|", "de|", "dk|",
    "ee|", "en|", "es|", "eu|", "ex-yu|", "fi|", "fr|", "gr|", "hr|", "hu|", "in|", "ir|", "it|", "lt|",
    "mk|", "mx|", "nl|", "no|", "pl|", "pt|", "ro|", "rs|", "ru|", "se|", "si|", "sk|", "sp|", "tr|",
    "uk|", "us|", "yu|",
    "1080p", "1080p-dual-lat-cine-calidad.com", "1080p-dual-lat-cine-calidad.com-1",
    "1080p-dual-lat-cinecalidad.mx", "1080p-lat-cine-calidad.com", "1080p-lat-cine-calidad.com-1",
    "1080p-lat-cinecalidad.mx", "1080p.dual.lat.cine-calidad.com", "3d", "[]",
    "4k", "720p", "480p", "2160p", "aac", "blueray", "bluray", "ex-yu:", "fhd", "hd", "hdrip", "dvdrip", "brrip",
    "imdb", "multi:", "multi-audio", "multi-sub", "multi-subs", "multisub", "ozlem", "sd", "top250", "u-", "uhd",
    "vod", "x264", "x265", "h264", "h265", "amz", "dolby", "audio", "8k", "3840p", "50fps", "60fps", "hevc",
    "raw ", "vip ", "NF", "d+", "a+", "vp", "prmt", "mrvl", "vostfr", "truefrench"
]
_re_bad_strings = re.compile(r'\b(' + '|'.join(map(re.escape, _bad_strings)) + r')\b', re.IGNORECASE)

_bad_suffix = [
    " al", " ar", " ba", " da", " de", " en", " es", " eu", " ex-yu", " fi", " fr", " gr", " hr", " mk",
    " nl", " no", " pl", " pt", " ro", " rs", " ru", " si", " swe", " sw", " tr", " uk", " yu"
]
_re_bad_suffix = re.compile(r'(' + '|'.join(map(re.escape, _bad_suffix)) + r')$', re.IGNORECASE)
_re_dots_underscores = re.compile(r"[_'\*]")


def clean_iptv_title(title):
    if not title:
        return "Unknown", None
    raw = str(title).strip()
    s = raw

    # 1. Strip common video container extensions (.mkv, .mp4, .avi, etc.)
    s = re.sub(r'(?i)\.(mkv|mp4|avi|ts|m3u8|mov|wmv|iso|flv)$', '', s)

    # 2. Extract 4-digit release year (1900-2099)
    year = None
    m_bracket = re.search(r'[(\[](19\d{2}|20\d{2})[)\]]', s)
    if m_bracket:
        year = m_bracket.group(1)
        s = s[:m_bracket.start()] + ' ' + s[m_bracket.end():]
    else:
        m_sep = re.search(r'(?:[-:|/]\s*|\s+)(19\d{2}|20\d{2})(?:\s*[-:|/]?\s*|$)', s)
        if m_sep:
            year = m_sep.group(1)
            s = s[:m_sep.start(1)] + ' ' + s[m_sep.end(1):]

    # 3. Xtreamity stripjunk: Move "the" from end to beginning
    if _re_end_the.search(s.strip().lower()):
        s = "The " + s.strip()[:-3].strip()

    # Clean hyphenated numbers like -14- Rio Bravo -> 14 Rio Bravo
    s = re.sub(r'(?:^|[\s_])[-_~|]+(\d{1,3})[-_~|\s]+(?=[a-zA-Z\u0600-\u06FF])', r' \1 ', s)

    # 4. Iteratively strip leading bracketed prefixes, language/country tags, and numbering
    while True:
        prev = s
        s = _re_prefix_xx_pipe.sub('', s)
        s = _re_prefix_xx_colon.sub('', s)
        s = _re_prefix_xx_pipe_xx.sub('', s)
        s = _re_leading_doublepipes.sub('', s)
        s = _re_leading_singlepipe_block.sub('', s)
        s = _re_leading_doublebars.sub('', s)
        s = _re_leading_singlebar_block.sub('', s)
        s = re.sub(r'^\s*\(.*?\)\s*', '', s)
        s = re.sub(r'^\s*\[.*?\]\s*', '', s)
        s = _re_lang_dash_prefix.sub('', s)
        s = re.sub(
            r'^(?:AR|EN|FR|DE|ES|IT|TR|RU|NL|PT|PL|RO|GR|AL|HE|FA|KU|UK|US|IN|HI|CH|CN|JA|KO|VIP|VOD|TOP|NEW|MULTI|VOSTFR|VF|VO|SUB|4K|UHD|FHD|HD|SD|HEVC)\s*[-:|★•_~/]+\s*',
            '',
            s,
            flags=re.IGNORECASE
        )
        s = re.sub(
            r'^(?:AR|EN|FR|DE|ES|IT|TR|RU|NL|PT|PL|RO|GR|HE|FA|KU|UK|US|IN|HI|CH|CN|JA|KO)\s+',
            '',
            s,
            flags=re.IGNORECASE
        )
        s = _re_leading_num.sub('', s)
        s = re.sub(r'^[-★*•—_|\s:~/!#@]+', '', s)
        if s == prev:
            break

    # 5. Remove remaining bracketed tags & parentheses
    s = _re_brackets.sub(' ', s)
    s = _re_parens.sub(' ', s)

    # 6. If series Season/Episode is present, strip season/episode and episode title
    s = re.sub(
        r'(?i)\s*[-:|/]?\s*\b(?:S\d{1,2}\s*E\d{1,2}|S\d{1,2}|E\d{1,2}|Season\s*\d{1,2}|Episode\s*\d{1,2}|\d{1,2}x\d{1,2})\b.*$',
        ' ',
        s
    )

    # 7. Remove standalone bad words / quality tokens
    s = _re_bad_strings.sub(' ', s)
    s = _re_bad_suffix.sub(' ', s)

    # 8. Remove Arabic descriptors like مترجم, مدبلج, etc.
    s = re.sub(
        r'(?i)\b(مترجم|مدبلج|مسلسل|فيلم|حصريا|كامل|جودة|نسخة|اصلية)\b',
        ' ',
        s
    )

    # 9. Normalize if latin-only
    if not is_arabic_text(s):
        s = unicodedata.normalize("NFKD", s)

    # 10. Dots and underscores
    s = re.sub(r'(?<=[a-zA-Z0-9])\.(?=[a-zA-Z0-9])', ' ', s)
    s = _re_dots_underscores.sub(' ', s)

    # 11. Collapse multiple spaces and trim hyphens/whitespace
    clean = ' '.join(s.split()).strip(' -').strip()
    result = clean if clean else raw

    try:
        from .utils import log_lukatv
        log_lukatv(
            "Clean", f"BEFORE: '{raw}' ---> AFTER: '{result}' | Year: '{year or 'None'}'")
    except Exception:
        pass

    return result, year


def get_clean_title_and_year(title):
    return clean_iptv_title(title)


def get_clean_name(title):
    clean, _ = clean_iptv_title(title)
    return clean


def clean_series_title_and_info(raw_title):
    """
    Cleans a series item or episode title by extracting:
    - Language (e.g. 'FR' from '(FR-)', '[FR]', 'AR:', '|ES|')
    - Season (e.g. 'Season 1' from 'S01', 'Season 2', 'S01-S06')
    - Episode (e.g. 'Episode 5' from 'E05', 'Episode 1')
    - Year (e.g. '2020')
    Returns dict: {
        'clean_title': str,
        'lang': str,
        'season_str': str,
        'season_num': int or None,
        'episode_str': str,
        'episode_num': int or None,
        'year': str or None
    }
    """
    if not raw_title:
        return {
            'clean_title': 'Unknown',
            'lang': '',
            'season_str': '',
            'season_num': None,
            'episode_str': '',
            'episode_num': None,
            'year': None
        }

    s = str(raw_title).strip()
    lang = ''
    series_name = ''
    season_str = ''
    season_num = None
    episode_str = ''
    episode_num = None
    year = None

    # 1. Strip container extensions (.mkv, .mp4, etc.)
    s = re.sub(r'(?i)\.(mkv|mp4|avi|ts|m3u8|mov|wmv|iso|flv)$', '', s)

    # 2. Extract Language prefix: (FR-), (FR), [FR], |FR|, FR -, FR:, etc.
    m_lang = re.match(r'^[(\[|┃]\s*([A-Za-z]{2,4})\s*(?:[-:|/\]\)┃]+)\s*', s)
    if m_lang:
        cand = m_lang.group(1).upper()
        if cand not in ('THE', 'NEW', 'TOP', 'BAD', 'WAR', 'RED', 'ONE', 'BIG', 'ALL'):
            lang = cand
            s = s[m_lang.end():]
    else:
        m_lang2 = re.match(
            r'^(AR|EN|FR|DE|ES|IT|TR|RU|NL|PT|PL|RO|GR|AL|HE|FA|KU|UK|US|IN|HI|CH|CN|JA|KO)\s*[-:|/]\s*',
            s,
            re.IGNORECASE
        )
        if m_lang2:
            lang = m_lang2.group(1).upper()
            s = s[m_lang2.end():]

    # Standalone bracketed language anywhere: e.g. (FR), [FR]
    if not lang:
        m_lang_brack = re.search(r'(?:^|[\s_])[(\[|]([A-Za-z]{2,3})[)\]|](?:[\s_]|$)', s)
        if m_lang_brack:
            cand = m_lang_brack.group(1).upper()
            if cand in ('FR', 'EN', 'DE', 'AR', 'ES', 'IT', 'TR', 'RU', 'HI', 'NL', 'PT', 'PL', 'RO', 'GR', 'AL', 'HE', 'FA', 'KU', 'UK', 'US', 'CA', 'IN'):
                lang = cand
                s = s[:m_lang_brack.start()] + ' ' + s[m_lang_brack.end():]

    # 3. Extract Year (1900-2099)
    m_yr = re.search(r'[(\[](19\d{2}|20\d{2})[)\]]', s)
    if m_yr:
        year = m_yr.group(1)
        s = s[:m_yr.start()] + ' ' + s[m_yr.end():]
    else:
        m_yr_sep = re.search(r'(?:[-:|/]\s*|\s+)(19\d{2}|20\d{2})(?:\s*[-:|/]?\s*|$)', s)
        if m_yr_sep:
            year = m_yr_sep.group(1)
            s = s[:m_yr_sep.start(1)] + ' ' + s[m_yr_sep.end(1):]

    # Clean hyphenated numbers like -14- -> 14
    s = re.sub(r'(?:^|[\s_])[-_~|]+(\d{1,3})[-_~|\s]+(?=[a-zA-Z\u0600-\u06FF])', r' \1 ', s)

    # 4. Extract Season and Episode ranges/numbers
    # 4a. Range: S01-S06 or Season 1-6
    m_srange = re.search(r'(?i)\b(?:S(?:eason|aison|taffel)?\s*0*(\d{1,2})\s*[-~to/]+\s*S?(?:eason|aison|taffel)?\s*0*(\d{1,2}))\b', s)
    if m_srange:
        s_start, s_end = m_srange.group(1), m_srange.group(2)
        season_str = f'Seasons {s_start}-{s_end}'
        try:
            season_num = int(s_start)
        except Exception:
            pass
        s = s[:m_srange.start()] + ' ' + s[m_srange.end():]

    # 4b. Season + Episode: S01E05 or S1 E5 or Season 1 Episode 5 or 1x05
    if not season_str:
        m_se = re.search(r'(?i)\b(?:S(?:eason|aison|taffel)?\s*0*(\d{1,2}))\s*[-._/ ]?\s*(?:E(?:pisode|p)?\s*0*(\d{1,3}))\b', s)
        if not m_se:
            m_se = re.search(r'(?i)\b0*(\d{1,2})x0*(\d{1,3})\b', s)
        if m_se:
            s_val, e_val = m_se.group(1), m_se.group(2)
            season_str = f'Season {int(s_val)}'
            episode_str = f'Episode {int(e_val)}'
            try:
                season_num = int(s_val)
                episode_num = int(e_val)
            except Exception:
                pass
            prefix_show = s[:m_se.start()].strip(' -:|._')
            if prefix_show and len(prefix_show) >= 2:
                series_name = prefix_show
            s = s[:m_se.start()] + ' ' + s[m_se.end():]

    # 4c. Single Season: S01 or Season 1
    if not season_str:
        m_s = re.search(r'(?i)\b(?:S(?:eason|aison|taffel)\s*0*(\d{1,2})|S\s*0*(\d{1,2}))\b', s)
        if m_s:
            s_val = m_s.group(1) or m_s.group(2)
            season_str = f'Season {int(s_val)}'
            try:
                season_num = int(s_val)
            except Exception:
                pass
            prefix_show = s[:m_s.start()].strip(' -:|._')
            if prefix_show and len(prefix_show) >= 2 and not series_name:
                series_name = prefix_show
            s = s[:m_s.start()] + ' ' + s[m_s.end():]

    # 4d. Single Episode: E05 or Episode 5
    if not episode_str:
        m_e = re.search(r'(?i)\b(?:E(?:pisode|p)\s*0*(\d{1,3})|E\s*0*(\d{1,3}))\b', s)
        if m_e:
            e_val = m_e.group(1) or m_e.group(2)
            episode_str = f'Episode {int(e_val)}'
            try:
                episode_num = int(e_val)
            except Exception:
                pass
            s = s[:m_e.start()] + ' ' + s[m_e.end():]

    # 5. Clean remaining title
    s = re.sub(r'(?i)\b(4k|uhd|fhd|hd|sd|1080p|720p|480p|2160p|bluray|blueray|web-dl|webrip|hdr|hevc|x264|x265|h264|h265|aac|dvdrip)\b', ' ', s)

    # Arabic season/episode indicators
    m_ar_s = re.search(r'(الموسم\s*(?:الاول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+))', s)
    if m_ar_s:
        if not season_str:
            season_str = m_ar_s.group(1)
        s = s[:m_ar_s.start()] + ' ' + s[m_ar_s.end():]

    m_ar_e = re.search(r'(الحلقة\s*(?:الاولى|الثانية|الثالثة|الرابعة|الخامسة|السادسة|السابعة|الثامنة|التاسعة|العاشرة|\d+))', s)
    if m_ar_e:
        if not episode_str:
            episode_str = m_ar_e.group(1)
        s = s[:m_ar_e.start()] + ' ' + s[m_ar_e.end():]

    s = re.sub(r'(?i)\b(مترجم|مدبلج|مسلسل|فيلم|حصريا|كامل|جودة|نسخة|اصلية)\b', ' ', s)

    # Clean residual brackets, parens, hyphens, spaces
    s = re.sub(r'[\[\]\(\)\|\{\}]', ' ', s)
    s = re.sub(r'\s{2,}', ' ', s)
    clean_title = s.strip(' -:|._')

    return {
        'clean_title': clean_title or raw_title,
        'series_name': series_name or clean_title or raw_title,
        'lang': lang,
        'season_str': season_str,
        'season_num': season_num,
        'episode_str': episode_str,
        'episode_num': episode_num,
        'year': year
    }


def get_clean_series_title(raw_title):
    res = clean_series_title_and_info(raw_title)
    return res.get('clean_title', raw_title)


def is_arabic_text(text):
    if not text:
        return False
    for ch in text:
        code = ord(ch)
        if (
            (0x0600 <= code <= 0x06FF) or (0x0750 <= code <= 0x077F) or
            (0x08A0 <= code <= 0x08FF) or (0xFB50 <= code <= 0xFDFF) or
            (0xFE70 <= code <= 0xFEFF)
        ):
            return True
    return False


def set_plot_text(label_widget, text):
    if not label_widget:
        return
    text = text or ""
    label_widget.setText(text)
    if hasattr(label_widget, "instance") and label_widget.instance:
        if is_arabic_text(text):
            label_widget.instance.setHAlign(2)  # RT_HALIGN_RIGHT
        else:
            label_widget.instance.setHAlign(0)  # RT_HALIGN_LEFT
