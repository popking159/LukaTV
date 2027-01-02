# LukaTV — Universal Pure-Python Enigma2 IPTV Player

**LukaTV** is a modern, fast, multi-protocol IPTV plugin for Enigma2 receivers supporting **Xtream Codes**, **Stalker / Ministra**, and **M3U** playlists across **HD (1280×720)**, **Full HD (1920×1080)**, and **WQHD (2560×1440)** skins.

---

## Features

- **Multi-Protocol Support**: Xtream Codes API, Stalker/Ministra portals, and local/remote M3U/M3U8 playlists.
- **Full Resolution Scaling**: Native support for **HD (1280×720)**, **Full HD (1920×1080)**, and **WQHD (2560×1440)** with automatic desktop detection and scaled theme assets (`cyan`, `orange`, `green`, `purple`).
- **Netflix Single-Row + Monochrome Sidebar Style (Default)**: Sleek single-row poster browsing with collapsible monochrome sidebar and hero backdrops across **Live TV**, **Movies**, **Series**, **Seasons**, **Episodes**, and **TMDB Trending**.
- **Two Grid Navigation Modes & Stylish Default Cards**:
  - **Original Grid**: Paged cards with kinetic glide & cascade animations.
  - **Simple Grid**: Fast row-by-row sliding window with instant direct highlight movement.
  - **Unified Default Card**: Theme-matched rounded dark-cinema gradient fallback card used across all styles, player infobar, and media action screens.
- **TMDB Trending & Cast/Crew Filmography**: Fast two-stage parallel TMDB Trending with in-memory active account matching, instant playback/Play Direct, and clickable actor/director biographies and top works.
- **QR Code Account Portal (WebUI) & API Key Manager**: Pure-Python QR generator (vendored `segno`) + built-in WebUI on port `7777` to add/manage accounts and configure/test **TMDB** & **SubDL** API keys from your phone (synced live with plugin Settings).
- **Flexible Account Deletion**: Delete the highlighted account, select multiple accounts via checkboxes, or delete all accounts of the active type from the Accounts screen.
- **Account Expiry Alerts & Division Stats**: Remaining-days badges, once-per-day expiry reminders (`10d`/`5d`/`1d`/`expired`), and live category/item counts on the dashboard.
- **Modern & Classic Player**: Infobar FAV toggle (`RED`), HLS/TS stream protocol toggle (`EPG` / `TEXT`), technical badges, SubDL & local SRT subtitles, audio/aspect selection, Quick Seek, and fixed DreamOS Play/Pause RC handling.
- **Automatic Online Updater**: Checks `update.json` and installs updates directly from the **latest GitHub Release**.

---

## Compatibility

| Requirement | Supported |
| :--- | :--- |
| **Package Architecture** | `all` (Universal pure Python — no `.so` compilation required) |
| **Receiver Architectures** | `aarch64`, `armv7ahf-neon`, `cortexa15hf-neon-vfpv4`, `mips32el`, etc. |
| **Python Versions** | Python **3.8 – 3.15+** (CI-validated on **3.12, 3.13, 3.14, 3.15**) |
| **Screen Resolutions** | HD (`1280×720`), Full HD (`1920×1080`), WQHD (`2560×1440`) |
| **Package Managers** | `opkg` (OpenATV, OpenPLi, OpenViX, OpenBH, Egami, etc.) & `apt`/`dpkg` |

---

## Installation

### One-Liner Installer (Recommended — Always Fetches Latest Release)

Run via Telnet or SSH on your Enigma2 receiver:

```sh
wget -qO - https://raw.githubusercontent.com/popking159/LukaTV/main/myinstaller.sh | /bin/sh
```

`myinstaller.sh` automatically resolves the latest release from GitHub Releases, verifies the IPK archive integrity before removing any previous version, installs the universal package, and cleans up legacy `.so` files.

### Direct Download (Latest Release)

- **Permanent Latest Release IPK:**
  [`enigma2-plugin-extensions-lukatv_all.ipk`](https://github.com/popking159/LukaTV/releases/latest/download/enigma2-plugin-extensions-lukatv_all.ipk)
- **All Releases & Changelogs:**
  [GitHub Releases](https://github.com/popking159/LukaTV/releases)

### Manual Installation

```sh
wget -O /tmp/enigma2-plugin-extensions-lukatv_all.ipk \
  https://github.com/popking159/LukaTV/releases/latest/download/enigma2-plugin-extensions-lukatv_all.ipk
opkg install --force-reinstall --force-overwrite /tmp/enigma2-plugin-extensions-lukatv_all.ipk
rm -f /tmp/enigma2-plugin-extensions-lukatv_all.ipk
```

Restart Enigma2 (GUI) after installing.

---

## Repository Structure

```text
.
├── .github/workflows/release.yml   # CI/CD: validate (Py 3.12-3.15), build IPK, publish Release
├── scripts/build_ipk.sh            # Universal Architecture:all IPK builder (no toolchains)
├── usr/lib/enigma2/python/Plugins/Extensions/LukaTV/
│   ├── *.py                        # Pure-Python plugin source modules
│   ├── vendor/segno/               # Vendored pure-Python QR code generator
│   ├── icon.png                    # Plugin icon
│   ├── keymap.xml                  # Remote key bindings
│   └── skins/                      # Theme assets (cyan/orange/green/purple, HD/FHD/WQHD)
├── myinstaller.sh                  # Receiver installer (pulls from latest GitHub Release)
├── update.json                     # Online update manifest checked by updater.py
├── lukatv_stalker.txt              # Community Stalker list
├── lukatv_xtream.txt               # Community Xtream list
└── README.md
```

---

## Automated Releases (CI/CD Workflow)

Every push to `main` touching the plugin source, `scripts/build_ipk.sh`, `update.json`, `myinstaller.sh`, or `.github/workflows/release.yml` (as well as any `v*` tag or manual `workflow_dispatch`) triggers the **Validate, Build IPK & Publish GitHub Release** workflow:

1. Compiles every `.py` module across Python **3.12, 3.13, 3.14, and 3.15** with `SyntaxWarning` treated as an error.
2. Runs AST checks for removed/deprecated Python 3.15 stdlib APIs and PEP 765, and verifies `utils.PLUGIN_VERSION` matches `update.json["version"]`.
3. Validates POSIX shell syntax for `myinstaller.sh` and `scripts/build_ipk.sh`.
4. Builds both the versioned IPK (`enigma2-plugin-extensions-lukatv_<VERSION>_all.ipk`) and the stable alias (`enigma2-plugin-extensions-lukatv_all.ipk`) plus `SHA256SUMS.txt`.
5. Publishes/updates the GitHub Release `v<VERSION>` with full release notes, compatibility table, checksums, and install commands.

To build locally on Linux/WSL:

```bash
bash scripts/build_ipk.sh
```

---

## License

GPL-2.0 — Maintained by **MNASR** ([popking159](https://github.com/popking159/LukaTV)).
