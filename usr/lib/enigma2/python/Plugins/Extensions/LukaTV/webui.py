import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import parse_qs, urlparse

from twisted.internet import reactor, threads  # type: ignore
from twisted.web import resource, server  # type: ignore
from twisted.web.server import NOT_DONE_YET  # type: ignore

from .stalker import StalkerAPI
from .utils import (
    PLUGIN_VERSION,
    get_api_keys_status,
    get_ssl_context,
    read_subdl_api_key,
    read_tmdb_api_key,
    save_subdl_api_key,
    save_tmdb_api_key,
)
from .xtream import XtreamAPI

LUKATV_DIR = "/etc/enigma2/lukatv"
XTREAM_FILE = f"{LUKATV_DIR}/lukatv_xtream.txt"
STALKER_FILE = f"{LUKATV_DIR}/lukatv_stalker.txt"
M3U_DIR = f"{LUKATV_DIR}/m3u"
WEBUI_LOG = "/tmp/lukatv_webui.log"
WEBUI_STARTED = False


def log_msg(msg):
    try:
        with open(WEBUI_LOG, "a") as f:
            f.write(msg + "\n")
    except Exception:
        pass


WEB_DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Luka TV - Account Manager ({version})</title>
    <style>
        :root {
            --bg: #f4f4f9; --text: #333; --card-bg: #fff; --primary: #1f771f;
            --primary-hover: #165c16; --danger: #9f1313; --border: #ddd; --modal-bg: rgba(0,0,0,0.5);
        }
        [data-theme="dark"] {
            --bg: #121212; --text: #eee; --card-bg: #1e1e1e; --primary: #28a745;
            --primary-hover: #218838; --danger: #dc3545; --border: #333; --modal-bg: rgba(0,0,0,0.8);
        }
        * { box-sizing: border-box; transition: background 0.3s, color 0.3s; }
        body {
            zoom: 90%;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: var(--bg);
            color: var(--text);
            margin: 0;
            padding: 0;
        }
        header { background: var(--card-bg); padding: 18px 30px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); }
        h1 { margin: 0; font-size: 22px; display: flex; align-items: center; gap: 12px; }
        .version-tag { font-size: 13px; font-weight: 600; opacity: 0.85; background: rgba(128,128,128,0.2); padding: 3px 10px; border-radius: 12px; border: 1px solid var(--border); }
        .container { max-width: 1250px; width: 95%; margin: 30px auto; padding: 0 15px; }
        button { cursor: pointer; border: none; border-radius: 6px; padding: 9px 15px; font-weight: 600; color: white; background: var(--primary); display: inline-flex; align-items: center; gap: 6px; font-size: 14px; transition: transform 0.1s, background 0.2s; }
        button:hover { background: var(--primary-hover); }
        button:active { transform: scale(0.98); }
        button.danger { background: var(--danger); }
        button.danger:hover { background: #b02a37; }

        .tabs { display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 2px solid var(--border); padding-bottom: 10px; }
        .tab-btn { background: transparent; color: var(--text); border: 2px solid transparent; font-size: 16px; opacity: 0.7; }
        .tab-btn.active { border-bottom: 2px solid var(--primary); border-radius: 0; opacity: 1; color: var(--primary); font-weight: bold; }
        .tab-btn:hover { background: rgba(128,128,128,0.1); }

        .controls { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; flex-wrap: wrap; gap: 10px; }

        ul { list-style: none; padding: 0; margin: 0; }
        li { background: var(--card-bg); margin-bottom: 12px; padding: 16px 20px; border-radius: 8px; border: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; cursor: grab; box-shadow: 0 2px 6px rgba(0,0,0,0.06); gap: 15px; }
        li.dragging { opacity: 0.4; cursor: grabbing; border: 2px dashed var(--primary); }
        .line-badge { font-weight: bold; min-width: 42px; text-align: center; padding: 4px 8px; border-radius: 6px; background: rgba(128,128,128,0.15); color: var(--primary); font-size: 14px; flex-shrink: 0; }
        .acc-info { flex-grow: 1; margin-left: 5px; min-width: 0; }
        .acc-info h3 { margin: 0 0 6px 0; font-size: 17px; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
        .acc-info p { margin: 0; font-size: 13.5px; opacity: 0.8; word-break: break-all; }
        .acc-actions { display: flex; gap: 8px; align-items: center; flex-shrink: 0; }

        .dot { width: 14px; height: 14px; border-radius: 50%; display: inline-block; background: gray; box-shadow: 0 0 5px rgba(0,0,0,0.5); flex-shrink: 0; }
        .dot.green { background: #28a745; box-shadow: 0 0 8px #28a745; }
        .dot.red { background: #dc3545; box-shadow: 0 0 8px #dc3545; }
        .dot.spin { animation: spin 1s linear infinite; border: 2px solid transparent; border-top: 2px solid #007bff; background: transparent; box-shadow: none; }
        @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }

        .remaining-badge { font-size: 12px; font-weight: bold; padding: 3px 10px; border-radius: 12px; display: inline-flex; align-items: center; gap: 4px; vertical-align: middle; }
        .geo-badge { font-size: 12px; font-weight: bold; padding: 3px 10px; border-radius: 12px; display: inline-flex; align-items: center; gap: 4px; vertical-align: middle; }

        .modal {
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            background: var(--modal-bg);
            align-items: center;
            justify-content: center;
            z-index: 1000;
            padding: 15px;
            box-sizing: border-box;
        }
        .modal.active { display: flex; }
        .modal-content {
            background: var(--card-bg);
            padding: 18px 24px;
            border-radius: 10px;
            width: 100%;
            max-width: 660px;
            border: 1px solid var(--border);
            box-shadow: 0 10px 40px rgba(0,0,0,0.4);
            max-height: 94vh;
            overflow-y: auto;
            box-sizing: border-box;
        }
        .modal-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--border);
        }
        .modal-header h2 {
            margin: 0;
            font-size: 18px;
        }
        .close-btn {
            cursor: pointer;
            font-size: 22px;
            font-weight: bold;
            opacity: 0.7;
            padding: 0 6px;
            border-radius: 4px;
            line-height: 1;
        }
        .close-btn:hover {
            opacity: 1;
            background: rgba(128,128,128,0.2);
        }
        .form-row {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 12px;
            margin-bottom: 8px;
        }
        .form-group {
            margin-bottom: 8px;
        }
        .form-group label {
            display: block;
            margin-bottom: 3px;
            font-weight: 600;
            font-size: 13px;
        }
        .form-group input, .form-group select {
            width: 100%;
            padding: 7px 10px;
            border-radius: 6px;
            border: 1px solid var(--border);
            background: var(--bg);
            color: var(--text);
            font-size: 13px;
            box-sizing: border-box;
        }
        .form-group input:focus, .form-group select:focus {
            outline: none;
            border-color: var(--primary);
            box-shadow: 0 0 0 2px rgba(40,167,69,0.2);
        }
        .modal-actions {
            display: flex;
            justify-content: flex-end;
            gap: 10px;
            margin-top: 12px;
            padding-top: 10px;
            border-top: 1px solid var(--border);
        }

        .drop-zone { border: 2px dashed var(--border); border-radius: 10px; padding: 40px; text-align: center; color: var(--text); cursor: pointer; transition: background 0.3s; margin-bottom: 15px; }
        .drop-zone:hover { background: rgba(128,128,128,0.1); }

        .api-grid { display: grid; grid-template-columns: 1fr; gap: 18px; }
        .api-card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 10px; padding: 20px 22px; box-shadow: 0 2px 6px rgba(0,0,0,0.06); }
        .api-card-header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; flex-wrap: wrap; }
        .api-card-header h3 { margin: 0; font-size: 18px; }
        .api-badge { font-size: 12px; font-weight: bold; padding: 3px 10px; border-radius: 12px; }
        .api-badge.ok { background: #28a745; color: #fff; }
        .api-badge.default { background: #17a2b8; color: #fff; }
        .api-badge.missing { background: #dc3545; color: #fff; }
        .api-note { font-size: 13px; opacity: 0.78; margin: 0 0 12px 0; }
        .api-note a { color: #38bdf8; text-decoration: none; }
        .api-note a:hover { text-decoration: underline; }
        .api-input-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
        .api-input-row input { flex: 1 1 260px; padding: 10px 12px; border-radius: 6px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font-size: 14px; }
        .api-input-row input:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 2px rgba(40,167,69,0.2); }
        .api-card-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
        .api-status-banner { display: none; padding: 12px 16px; border-radius: 8px; margin-bottom: 16px; font-size: 14px; font-weight: 600; }
        .api-status-banner.success { display: block; background: rgba(40,167,69,0.18); border: 1px solid #28a745; color: #7ee29a; }
        .api-status-banner.error { display: block; background: rgba(220,53,69,0.18); border: 1px solid #dc3545; color: #ff949e; }
        .api-status-banner.info { display: block; background: rgba(23,162,184,0.18); border: 1px solid #17a2b8; color: #7ce4f5; }
        button.secondary { background: #495057; }
        button.secondary:hover { background: #343a40; }
        button.info-btn { background: #17a2b8; }
        button.info-btn:hover { background: #138496; }
    </style>
</head>
<body>
    <header>
        <h1>📺 Luka TV Manager <span class="version-tag">{version}</span></h1>
        <button id="themeToggle" onclick="toggleTheme()">☀️ Light Mode</button>
    </header>

    <div class="container">
        <div class="tabs">
            <button class="tab-btn active" onclick="switchTab('xtream')">Xtream Codes</button>
            <button class="tab-btn" onclick="switchTab('stalker')">Stalker / Ministra</button>
            <button class="tab-btn" onclick="switchTab('m3u')">Local M3U</button>
            <button class="tab-btn" onclick="switchTab('apikeys')">🔑 API Keys</button>
        </div>

        <div class="controls" id="accountControls">
            <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                <button id="mainAddBtn" onclick="openModal()">+ Add New Xtream</button>
                <button id="freeServersBtn" onclick="downloadFreeServers()" style="background: #17a2b8; display: inline-flex;">📥 Download Free Servers</button>
            </div>
            <button id="saveOrderBtn" onclick="saveOrder()" style="background: #007bff;">💾 Save Order</button>
        </div>
        <ul id="accountList"></ul>

        <!-- API Keys Section -->
        <div id="apiKeysSection" style="display:none;">
            <div id="apiKeysStatus" class="api-status-banner"></div>
            <div class="api-grid">
                <div class="api-card">
                    <div class="api-card-header">
                        <h3>🎬 TMDB API Key</h3>
                        <span id="tmdbBadge" class="api-badge default">Using Built-in Default</span>
                    </div>
                    <p class="api-note">Used for movie/series posters, cast &amp; crew, ratings, plots, and Trending. Leave empty to use the built-in default key, or paste your own key from <a href="https://www.themoviedb.org/settings/api" target="_blank" rel="noopener">themoviedb.org/settings/api</a>.</p>
                    <div class="api-input-row">
                        <input type="password" id="tmdbApiKey" placeholder="Optional custom TMDB v3 API key (leave empty for default)" autocomplete="off">
                        <button type="button" class="secondary" onclick="toggleKeyVisibility('tmdbApiKey', this)">👁 Show</button>
                        <button type="button" class="info-btn" onclick="pasteApiKey('tmdbApiKey')">📋 Paste</button>
                    </div>
                    <div class="api-card-actions">
                        <button type="button" class="info-btn" onclick="testApiKey('tmdb', this)">🧪 Test Key</button>
                        <button type="button" class="danger" onclick="resetTmdbKey()">↺ Reset to Default</button>
                    </div>
                </div>

                <div class="api-card">
                    <div class="api-card-header">
                        <h3>💬 SubDL API Key</h3>
                        <span id="subdlBadge" class="api-badge missing">Not Configured</span>
                    </div>
                    <p class="api-note">Required for searching and downloading subtitles via SubDL. Get your free API key at <a href="https://subdl.com/panel/api" target="_blank" rel="noopener">subdl.com/panel/api</a>.</p>
                    <div class="api-input-row">
                        <input type="password" id="subdlApiKey" placeholder="Paste your SubDL API key" autocomplete="off">
                        <button type="button" class="secondary" onclick="toggleKeyVisibility('subdlApiKey', this)">👁 Show</button>
                        <button type="button" class="info-btn" onclick="pasteApiKey('subdlApiKey')">📋 Paste</button>
                    </div>
                    <div class="api-card-actions">
                        <button type="button" class="info-btn" onclick="testApiKey('subdl', this)">🧪 Test Key</button>
                        <button type="button" class="danger" onclick="clearSubdlKey()">🗑 Clear Key</button>
                    </div>
                </div>

                <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 4px;">
                    <button type="button" id="saveApiKeysBtn" onclick="saveApiKeys()" style="padding: 11px 22px; font-size: 15px;">💾 Save API Keys</button>
                </div>
            </div>
        </div>
    </div>

    <!-- API Account Modal -->
    <div id="modal" class="modal">
        <div class="modal-content">
            <div class="modal-header">
                <h2 id="modalTitle">Add Xtream Account</h2>
                <span class="close-btn" onclick="closeModal()" title="Close">&times;</span>
            </div>
            <input type="hidden" id="editIndex" value="-1">
            <input type="hidden" id="accType" value="xtream">

            <div id="m3uQuickBox" style="background: rgba(23, 162, 184, 0.08); border: 1px dashed #17a2b8; padding: 8px 12px; border-radius: 6px; margin-bottom: 10px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                    <label style="color: #17a2b8; font-weight: bold; font-size: 12px; margin: 0;">🔗 Quick M3U Line (Paste full URL to auto-fill):</label>
                    <button type="button" onclick="navigator.clipboard.readText().then(t => { document.getElementById('m3uQuickInput').value = t; parseM3uLine(t); }).catch(() => {})" style="padding: 2px 8px; font-size: 11px; background: #17a2b8;">📋 Paste</button>
                </div>
                <input type="text" id="m3uQuickInput" placeholder="http://domain.com:port/get.php?username=...&password=...&type=m3u_plus&output=m3u8" oninput="parseM3uLine(this.value)" style="padding: 6px 8px; font-size: 12px;">
            </div>

            <div class="form-group">
                <label>Server URL / Host</label>
                <input type="text" id="accHost" placeholder="http://domain.com:80" oninput="checkHostForM3u(this.value)">
            </div>

            <div id="xtreamFields">
                <div class="form-row">
                    <div class="form-group" style="margin-bottom: 0;">
                        <label>Username</label>
                        <input type="text" id="accUser">
                    </div>
                    <div class="form-group" style="margin-bottom: 0;">
                        <label>Password</label>
                        <input type="password" id="accPass">
                    </div>
                </div>
                <div class="form-row">
                    <div class="form-group" style="margin-bottom: 0;">
                        <label>Playlist Type</label>
                        <select id="accPType">
                            <option value="m3u_plus">M3U Plus (With EPG/Icons)</option>
                            <option value="m3u">Standard M3U</option>
                        </select>
                    </div>
                    <div class="form-group" style="margin-bottom: 0;">
                        <label>Live Stream Format</label>
                        <select id="accFormat">
                            <option value="ts">MPEG-TS (.ts)</option>
                            <option value="m3u8">HLS (.m3u8)</option>
                        </select>
                    </div>
                </div>
            </div>

            <div id="stalkerFields" style="display:none;">
                <div class="form-group">
                    <label>MAC Address</label>
                    <input type="text" id="accMac" placeholder="00:1A:79:XX:XX:XX">
                </div>
            </div>

            <div class="modal-actions">
                <button class="danger" onclick="closeModal()" type="button">Cancel</button>
                <button onclick="saveAccount()" type="button">💾 Save Account</button>
            </div>
        </div>
    </div>

    <!-- M3U Upload Modal -->
    <div id="m3uModal" class="modal">
        <div class="modal-content" style="max-width: 500px;">
            <div class="modal-header">
                <h2>Upload Local M3U</h2>
                <span class="close-btn" onclick="closeModal()" title="Close">&times;</span>
            </div>
            <div class="drop-zone" id="dropZone" onclick="document.getElementById('m3uFileInput').click()">
                <p>Drag & Drop your .m3u file here<br>or click to browse</p>
                <input type="file" id="m3uFileInput" accept=".m3u,.m3u8" style="display:none" onchange="handleM3U(event)">
            </div>
            <div class="modal-actions">
                <button class="danger" onclick="closeModal()" type="button">Cancel</button>
            </div>
        </div>
    </div>

    <script>
        let accounts = [];
        let apiKeysState = { tmdb_api_key: '', tmdb_is_custom: false, subdl_api_key: '', subdl_configured: false };
        let currentTab = 'xtream';

        function toggleTheme() {
            const html = document.documentElement;
            if (html.getAttribute('data-theme') === 'dark') {
                html.setAttribute('data-theme', 'light');
                document.getElementById('themeToggle').innerText = "🌙 Dark Mode";
            } else {
                html.setAttribute('data-theme', 'dark');
                document.getElementById('themeToggle').innerText = "☀️ Light Mode";
            }
        }

        function switchTab(tab) {
            currentTab = tab;
            document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
            document.querySelector(`.tab-btn[onclick="switchTab('${tab}')"]`).classList.add('active');

            const controls = document.getElementById('accountControls');
            const accountList = document.getElementById('accountList');
            const apiKeysSection = document.getElementById('apiKeysSection');
            const freeBtn = document.getElementById('freeServersBtn');

            if (tab === 'apikeys') {
                if (controls) controls.style.display = 'none';
                if (accountList) accountList.style.display = 'none';
                if (apiKeysSection) apiKeysSection.style.display = 'block';
                renderApiKeys();
                return;
            }

            if (controls) controls.style.display = 'flex';
            if (accountList) accountList.style.display = 'block';
            if (apiKeysSection) apiKeysSection.style.display = 'none';

            if (tab === 'm3u') {
                document.getElementById('mainAddBtn').innerText = "+ Upload M3U File";
                document.getElementById('saveOrderBtn').style.display = 'none';
                if (freeBtn) freeBtn.style.display = 'none';
            } else if (tab === 'xtream') {
                document.getElementById('mainAddBtn').innerText = "+ Add New Xtream";
                document.getElementById('saveOrderBtn').style.display = 'inline-block';
                if (freeBtn) {
                    freeBtn.style.display = 'inline-flex';
                    freeBtn.innerText = "📥 Download Free Xtream";
                }
            } else {
                document.getElementById('mainAddBtn').innerText = "+ Add New Stalker";
                document.getElementById('saveOrderBtn').style.display = 'inline-block';
                if (freeBtn) {
                    freeBtn.style.display = 'inline-flex';
                    freeBtn.innerText = "📥 Download Free Stalker";
                }
            }
            renderList();
        }

        async function loadAccounts() {
            const res = await fetch('/lukatv/api?action=get');
            const data = await res.json();

            accounts = [];
            (data.xtream || []).forEach(a => accounts.push({...a, _type: 'xtream'}));
            (data.stalker || []).forEach(a => accounts.push({...a, _type: 'stalker'}));
            (data.m3u || []).forEach(a => accounts.push({...a, _type: 'm3u'}));

            if (data.api_keys) {
                apiKeysState = data.api_keys;
                renderApiKeys();
            }

            renderList();
        }

        function setApiKeysBanner(msg, kind = 'info') {
            const el = document.getElementById('apiKeysStatus');
            if (!el) return;
            if (!msg) {
                el.className = 'api-status-banner';
                el.innerText = '';
                return;
            }
            el.className = `api-status-banner ${kind}`;
            el.innerText = msg;
        }

        function renderApiKeys() {
            const tmdbInput = document.getElementById('tmdbApiKey');
            const subdlInput = document.getElementById('subdlApiKey');
            const tmdbBadge = document.getElementById('tmdbBadge');
            const subdlBadge = document.getElementById('subdlBadge');
            if (tmdbInput) tmdbInput.value = apiKeysState.tmdb_api_key || '';
            if (subdlInput) subdlInput.value = apiKeysState.subdl_api_key || '';
            if (tmdbBadge) {
                if (apiKeysState.tmdb_is_custom) {
                    tmdbBadge.className = 'api-badge ok';
                    tmdbBadge.innerText = 'Custom Key Active';
                } else {
                    tmdbBadge.className = 'api-badge default';
                    tmdbBadge.innerText = 'Using Built-in Default';
                }
            }
            if (subdlBadge) {
                if (apiKeysState.subdl_configured) {
                    subdlBadge.className = 'api-badge ok';
                    subdlBadge.innerText = 'Configured';
                } else {
                    subdlBadge.className = 'api-badge missing';
                    subdlBadge.innerText = 'Not Configured';
                }
            }
        }

        function toggleKeyVisibility(inputId, btn) {
            const inp = document.getElementById(inputId);
            if (!inp) return;
            if (inp.type === 'password') {
                inp.type = 'text';
                if (btn) btn.innerText = '🙈 Hide';
            } else {
                inp.type = 'password';
                if (btn) btn.innerText = '👁 Show';
            }
        }

        async function pasteApiKey(inputId) {
            try {
                const text = await navigator.clipboard.readText();
                const inp = document.getElementById(inputId);
                if (inp && text) inp.value = text.trim();
            } catch (e) {
                setApiKeysBanner('Clipboard access blocked by browser. Paste manually into the box.', 'info');
            }
        }

        async function saveApiKeys(customMsg = null) {
            const tmdb_api_key = (document.getElementById('tmdbApiKey').value || '').trim();
            const subdl_api_key = (document.getElementById('subdlApiKey').value || '').trim();
            const btn = document.getElementById('saveApiKeysBtn');
            const orig = btn ? btn.innerText : '';
            if (btn) {
                btn.disabled = true;
                btn.innerText = '⏳ Saving...';
            }
            try {
                const res = await fetch('/lukatv/api?action=save_api_keys', {
                    method: 'POST',
                    body: JSON.stringify({ tmdb_api_key, subdl_api_key })
                });
                const result = await res.json();
                if (result.success) {
                    if (result.api_keys) {
                        apiKeysState = result.api_keys;
                        renderApiKeys();
                    }
                    setApiKeysBanner(customMsg || '✅ API keys saved to receiver and synced with LukaTV Settings!', 'success');
                } else {
                    setApiKeysBanner(`❌ Failed to save API keys: ${result.error || 'Unknown error'}`, 'error');
                }
            } catch (e) {
                setApiKeysBanner(`❌ Network error saving API keys: ${e.message || e}`, 'error');
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerText = orig;
                }
            }
        }

        function resetTmdbKey() {
            if (!confirm('Reset TMDB API key back to the built-in default key?')) return;
            document.getElementById('tmdbApiKey').value = '';
            saveApiKeys('✅ TMDB reset to built-in default key.');
        }

        function clearSubdlKey() {
            if (!confirm('Remove the saved SubDL API key from the receiver?')) return;
            document.getElementById('subdlApiKey').value = '';
            saveApiKeys('✅ SubDL API key cleared.');
        }

        async function testApiKey(provider, btn) {
            const inputId = provider === 'tmdb' ? 'tmdbApiKey' : 'subdlApiKey';
            const api_key = (document.getElementById(inputId).value || '').trim();
            const orig = btn ? btn.innerText : '';
            if (btn) {
                btn.disabled = true;
                btn.innerText = '⏳ Testing...';
            }
            setApiKeysBanner(`⏳ Testing ${provider.toUpperCase()} API key...`, 'info');
            try {
                const res = await fetch('/lukatv/api?action=test_api_key', {
                    method: 'POST',
                    body: JSON.stringify({ provider, api_key })
                });
                const result = await res.json();
                if (result.success) {
                    setApiKeysBanner(`✅ ${result.message || provider.toUpperCase() + ' API key is valid!'}`, 'success');
                } else {
                    setApiKeysBanner(`❌ ${result.message || provider.toUpperCase() + ' API key test failed.'}`, 'error');
                }
            } catch (e) {
                setApiKeysBanner(`❌ Network error testing ${provider.toUpperCase()} key: ${e.message || e}`, 'error');
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerText = orig;
                }
            }
        }

        function renderList() {
            const ul = document.getElementById('accountList');
            ul.innerHTML = '';

            const filteredAccounts = accounts.filter(a => a._type === currentTab);

            filteredAccounts.forEach((acc, localIndex) => {
                const globalIndex = accounts.indexOf(acc);
                const li = document.createElement('li');

                if (currentTab !== 'm3u') {
                    li.draggable = true;
                    li.dataset.index = globalIndex;
                    li.ondragstart = (e) => { e.dataTransfer.setData('text/plain', globalIndex); li.classList.add('dragging'); };
                    li.ondragend = () => li.classList.remove('dragging');
                    li.ondragover = (e) => e.preventDefault();
                    li.ondrop = (e) => {
                        e.preventDefault();
                        const fromIndex = parseInt(e.dataTransfer.getData('text/plain'));
                        const toIndex = globalIndex;
                        const moved = accounts.splice(fromIndex, 1)[0];
                        accounts.splice(toIndex, 0, moved);
                        renderList();
                    };
                }

                let desc = "";
                let actions = "";
                let dotClass = 'dot';
                if (acc.status === 'ok') dotClass = 'dot green';
                else if (acc.status === 'error') dotClass = 'dot red';

                let remainingBadge = '';
                if (acc.remaining) {
                    let badgeBg = '#28a745';
                    let badgeColor = '#ffffff';
                    let icon = '⏳';
                    const rLower = String(acc.remaining).toLowerCase();
                    if (rLower.includes('unlimited')) {
                        badgeBg = '#17a2b8';
                        icon = '♾️';
                    } else if (rLower.includes('expired')) {
                        badgeBg = '#dc3545';
                        icon = '⚠️';
                    } else if (rLower.includes('today')) {
                        badgeBg = '#ffc107';
                        badgeColor = '#000000';
                        icon = '⚡';
                    }
                    remainingBadge = `<span class="remaining-badge" style="background:${badgeBg}; color:${badgeColor};" title="${acc.expiry || acc.remaining}">${icon} ${acc.remaining}</span>`;
                }

                let geoBadge = '';
                if (acc.country) {
                    const flagText = acc.flag ? `${acc.flag} ` : '';
                    if (acc.geo_locked) {
                        geoBadge = `<span class="geo-badge" style="background:#e65100; color:white;" title="${acc.geo_info || 'Geo-locked to ' + (acc.country_name || acc.country)}">🔒 ${flagText}${acc.country} (Locked)</span>`;
                    } else {
                        geoBadge = `<span class="geo-badge" style="background:#0d6efd; color:white;" title="${acc.geo_info || (acc.country_name || acc.country)}">🌍 ${flagText}${acc.country}</span>`;
                    }
                }

                if (acc._type === 'xtream') {
                    desc = `[Xtream] Host: ${acc.host} | User: ${acc.username} | Type: ${acc.playlist_type || 'm3u_plus'}`;
                    actions = `
                        <span class="${dotClass}" id="dot-${globalIndex}"></span>
                        <button onclick="testAccount(${globalIndex})">Test</button>
                        <button onclick="moveAccountPrompt(${globalIndex})" style="background: #6f42c1;" title="Move to exact line number">↕️ Move</button>
                        <button onclick="editAccount(${globalIndex})" style="background: #e0a800;">Edit</button>
                        <button class="danger" onclick="deleteAccount(${globalIndex})">Del</button>
                    `;
                } else if (acc._type === 'stalker') {
                    desc = `[Stalker] Portal: ${acc.url || acc.host} | MAC: ${acc.mac}`;
                    actions = `
                        <span class="${dotClass}" id="dot-${globalIndex}"></span>
                        <button onclick="testAccount(${globalIndex})">Test</button>
                        <button onclick="moveAccountPrompt(${globalIndex})" style="background: #6f42c1;" title="Move to exact line number">↕️ Move</button>
                        <button onclick="editAccount(${globalIndex})" style="background: #e0a800;">Edit</button>
                        <button class="danger" onclick="deleteAccount(${globalIndex})">Del</button>
                    `;
                } else {
                    desc = `[Local File] Path: ${acc.filepath}`;
                    actions = `
                        <span class="${dotClass}" id="dot-${globalIndex}"></span>
                        <button class="danger" onclick="deleteM3U(${globalIndex})">Delete File</button>
                    `;
                }

                li.innerHTML = `
                    <div style="display: flex; align-items: center; gap: 8px;">
                        ${currentTab !== 'm3u' ? '<div style="font-size: 20px; cursor: grab; opacity: 0.5;" title="Drag to reorder">☰</div>' : ''}
                        <span class="line-badge">#${localIndex + 1}</span>
                    </div>
                    <div class="acc-info">
                        <h3>${acc.name} ${remainingBadge} ${geoBadge}</h3>
                        <p>${desc}</p>
                    </div>
                    <div class="acc-actions">
                        ${actions}
                    </div>
                `;
                ul.appendChild(li);
            });

            if (filteredAccounts.length === 0) {
                ul.innerHTML = `<li style="justify-content: center; opacity: 0.5;">No accounts found in this section.</li>`;
            }
        }

        async function downloadFreeServers() {
            if (currentTab !== 'xtream' && currentTab !== 'stalker') return;
            const typeLabel = currentTab === 'xtream' ? 'Xtream' : 'Stalker';
            if (!confirm(`Do you want to download and add the latest free ${typeLabel} servers?\nExisting accounts will not be duplicated.`)) {
                return;
            }

            const freeBtn = document.getElementById('freeServersBtn');
            const originalText = freeBtn ? freeBtn.innerText : '';
            if (freeBtn) {
                freeBtn.disabled = true;
                freeBtn.innerText = "⏳ Downloading...";
            }

            try {
                const res = await fetch('/lukatv/api?action=download_free', {
                    method: 'POST',
                    body: JSON.stringify({ type: currentTab })
                });
                const result = await res.json();
                if (result.success) {
                    if (result.added > 0) {
                        alert(`✅ Success: Added ${result.added} new free ${typeLabel} server(s)!\n(${result.skipped} duplicate(s) skipped)`);
                    } else if (result.total > 0) {
                        alert(`ℹ️ All ${result.total} free ${typeLabel} server(s) already exist on your receiver.\n(0 new added, ${result.skipped} duplicates skipped)`);
                    } else {
                        alert(`⚠️ No valid ${typeLabel} servers found in the downloaded list.`);
                    }
                    await loadAccounts();
                } else {
                    alert(`❌ Failed to download free servers:\n${result.error || 'Unknown error'}`);
                }
            } catch (e) {
                alert(`❌ Network error while downloading free servers: ${e.message || e}`);
            } finally {
                if (freeBtn) {
                    freeBtn.disabled = false;
                    freeBtn.innerText = originalText;
                }
            }
        }

        async function saveOrder(silent = false) {
            const payload = { xtream: [], stalker: [] };
            accounts.forEach(a => {
                if (a._type === 'xtream') payload.xtream.push({host: a.host, username: a.username, password: a.password, stream_format: a.stream_format || 'ts', playlist_type: a.playlist_type || 'm3u_plus'});
                else if (a._type === 'stalker') payload.stalker.push({url: a.url || a.host, mac: a.mac, username: a.username || '', password: a.password || ''});
            });

            await fetch('/lukatv/api?action=save', { method: 'POST', body: JSON.stringify(payload) });
            if (!silent) {
                alert('Account list saved successfully!');
            }
            loadAccounts();
        }

        function moveAccountPrompt(globalIndex) {
            const acc = accounts[globalIndex];
            const filtered = accounts.filter(a => a._type === currentTab);
            const currentLine = filtered.indexOf(acc) + 1;
            const totalLines = filtered.length;

            const targetStr = prompt(`Move account "${acc.name}"\nCurrently at line #${currentLine}\n\nEnter target line number (1 to ${totalLines}):`, currentLine);
            if (!targetStr) return;
            const targetLine = parseInt(targetStr.trim());
            if (isNaN(targetLine) || targetLine < 1) {
                alert("Please enter a valid line number (1 to " + totalLines + ").");
                return;
            }

            const clampedLine = Math.max(1, Math.min(targetLine, totalLines));
            if (clampedLine === currentLine) return;

            const fromIdx = accounts.indexOf(acc);
            accounts.splice(fromIdx, 1);

            const targetAcc = filtered[clampedLine - 1];
            const targetGlobalIdx = accounts.indexOf(targetAcc);

            if (clampedLine > currentLine) {
                accounts.splice(targetGlobalIdx + 1, 0, acc);
            } else {
                accounts.splice(targetGlobalIdx, 0, acc);
            }

            renderList();
            saveOrder(true);
        }

        async function testAccount(index) {
            const acc = accounts[index];
            const dot = document.getElementById(`dot-${index}`);
            if (dot) dot.className = 'dot spin';
            try {
                const res = await fetch('/lukatv/api?action=test', { method: 'POST', body: JSON.stringify(acc) });
                const result = await res.json();
                if (result.success) {
                    acc.status = 'ok';
                    if (result.remaining) {
                        acc.remaining = result.remaining;
                    }
                    if (result.expiry) {
                        acc.expiry = result.expiry;
                    }
                    if (result.country) {
                        acc.country = result.country;
                        acc.country_name = result.country_name;
                        acc.geo_locked = result.geo_locked;
                        acc.geo_info = result.geo_info;
                        acc.flag = result.flag;
                    }
                    if (dot) dot.className = 'dot green';
                    renderList();
                    const remMsg = result.remaining ? `\n⏳ Remaining: ${result.remaining}` : '';
                    const expMsg = result.info && result.info.formatted_expiry ? `\n${result.info.formatted_expiry}` : '';
                    const geoMsg = result.country ? `\n🌍 Working Country: ${result.flag ? result.flag + ' ' : ''}${result.country_name || result.country}${result.geo_locked ? ' [Geo-Locked 🔒]' : ''}` : '';
                    alert(`✅ SUCCESS: ${acc.name}${remMsg || expMsg}${geoMsg}`);
                } else {
                    acc.status = 'error';
                    acc.remaining = '';
                    if (dot) dot.className = 'dot red';
                    renderList();
                    alert(`❌ FAILED: ${acc.name}\nCheck credentials or portal URL.`);
                }
            } catch(e) {
                if (dot) dot.className = 'dot red';
                alert("Network error reaching the receiver.");
            }
        }

        function checkHostForM3u(val) {
            if (!val) return;
            if (val.includes('|')) {
                const parts = val.split('|').map(s => s.trim());
                if (parts[0].startsWith('http')) {
                    document.getElementById('accHost').value = parts[0];
                    if (parts.length > 1 && document.getElementById('accMac')) {
                        document.getElementById('accMac').value = parts[1];
                    }
                    if (currentTab !== 'stalker') {
                        switchTab('stalker');
                    }
                    return;
                }
            }
            if (val.includes('/get.php') || val.includes('username=') || val.includes('user=')) {
                parseM3uLine(val);
            }
        }

        function parseM3uLine(urlStr) {
            if (!urlStr || !urlStr.trim()) return;
            urlStr = urlStr.trim();
            try {
                if (!urlStr.startsWith('http://') && !urlStr.startsWith('https://')) {
                    urlStr = 'http://' + urlStr;
                }
                const u = new URL(urlStr);
                document.getElementById('accHost').value = `${u.protocol}//${u.host}`;
                const p = u.searchParams;
                const user = p.get('username') || p.get('user');
                const pass = p.get('password') || p.get('pass');
                const type = p.get('type');
                const out = p.get('output');

                if (user) document.getElementById('accUser').value = user;
                if (pass) document.getElementById('accPass').value = pass;
                if (type && document.getElementById('accPType')) {
                    document.getElementById('accPType').value = (type === 'm3u' ? 'm3u' : 'm3u_plus');
                }
                if (out && document.getElementById('accFormat')) {
                    document.getElementById('accFormat').value = (out === 'm3u8' ? 'm3u8' : 'ts');
                }
            } catch(e) {
                const mHost = urlStr.match(/^(https?:\/\/[^\/\?]+)/i);
                if (mHost) document.getElementById('accHost').value = mHost[1];
                const mUser = urlStr.match(/[?&](?:username|user)=([^&#]+)/i);
                if (mUser) document.getElementById('accUser').value = decodeURIComponent(mUser[1]);
                const mPass = urlStr.match(/[?&](?:password|pass)=([^&#]+)/i);
                if (mPass) document.getElementById('accPass').value = decodeURIComponent(mPass[1]);
                const mType = urlStr.match(/[?&]type=([^&#]+)/i);
                if (mType && document.getElementById('accPType')) document.getElementById('accPType').value = mType[1] === 'm3u' ? 'm3u' : 'm3u_plus';
                const mOut = urlStr.match(/[?&]output=([^&#]+)/i);
                if (mOut && document.getElementById('accFormat')) document.getElementById('accFormat').value = mOut[1] === 'm3u8' ? 'm3u8' : 'ts';
            }
        }

        function openModal() {
            if (currentTab === 'm3u') {
                document.getElementById('m3uModal').classList.add('active');
            } else {
                document.getElementById('modalTitle').innerText = currentTab === 'xtream' ? 'Add Xtream Account' : 'Add Stalker Account';
                document.getElementById('editIndex').value = '-1';
                document.getElementById('accType').value = currentTab;
                document.getElementById('accHost').value = '';
                document.getElementById('accUser').value = '';
                document.getElementById('accPass').value = '';
                document.getElementById('accFormat').value = 'ts';
                document.getElementById('accPType').value = 'm3u_plus';
                document.getElementById('accMac').value = '';

                const q = document.getElementById('m3uQuickInput');
                if (q) q.value = '';

                document.getElementById('m3uQuickBox').style.display = currentTab === 'xtream' ? 'block' : 'none';
                document.getElementById('xtreamFields').style.display = currentTab === 'xtream' ? 'block' : 'none';
                document.getElementById('stalkerFields').style.display = currentTab === 'stalker' ? 'block' : 'none';
                document.getElementById('modal').classList.add('active');
            }
        }

        function openM3uLineModal() {
            openModal();
        }

        function closeModal() {
            document.querySelectorAll('.modal').forEach(m => m.classList.remove('active'));
        }

        function editAccount(index) {
            const acc = accounts[index];
            document.getElementById('modalTitle').innerText = acc._type === 'xtream' ? 'Edit Xtream Account' : 'Edit Stalker Account';
            document.getElementById('editIndex').value = index;
            document.getElementById('accType').value = acc._type;
            document.getElementById('accHost').value = acc._type === 'xtream' ? acc.host : (acc.url || acc.host);

            const q = document.getElementById('m3uQuickInput');
            if (q) q.value = '';

            if (acc._type === 'xtream') {
                document.getElementById('accUser').value = acc.username;
                document.getElementById('accPass').value = acc.password;
                document.getElementById('accFormat').value = acc.stream_format || 'ts';
                document.getElementById('accPType').value = acc.playlist_type || 'm3u_plus';
            } else {
                document.getElementById('accMac').value = acc.mac;
            }

            document.getElementById('m3uQuickBox').style.display = acc._type === 'xtream' ? 'block' : 'none';
            document.getElementById('xtreamFields').style.display = acc._type === 'xtream' ? 'block' : 'none';
            document.getElementById('stalkerFields').style.display = acc._type === 'stalker' ? 'block' : 'none';
            document.getElementById('modal').classList.add('active');
        }

        function saveAccount() {
            const index = parseInt(document.getElementById('editIndex').value);
            const type = document.getElementById('accType').value;
            const newAcc = { _type: type };

            if (type === 'xtream') {
                newAcc.host = document.getElementById('accHost').value.trim();
                newAcc.username = document.getElementById('accUser').value.trim();
                newAcc.password = document.getElementById('accPass').value.trim();
                newAcc.stream_format = document.getElementById('accFormat').value;
                newAcc.playlist_type = document.getElementById('accPType').value;
                if (!newAcc.host || !newAcc.username || !newAcc.password) {
                    alert('Please fill in Host URL, Username, and Password.');
                    return;
                }
                const cleanHost = newAcc.host.split('//')[1] || newAcc.host;
                newAcc.name = cleanHost.split(':')[0] + ' - ' + newAcc.username;
            } else {
                newAcc.url = document.getElementById('accHost').value.trim();
                newAcc.mac = document.getElementById('accMac').value.trim();
                if (!newAcc.url || !newAcc.mac) {
                    alert('Please fill in Portal URL and MAC Address.');
                    return;
                }
                const cleanUrl = newAcc.url.split('//')[1] || newAcc.url;
                newAcc.name = cleanUrl.split(':')[0] + ' - ' + newAcc.mac;
            }

            if (index === -1) accounts.push(newAcc);
            else {
                // Preserve existing status / remaining info if editing
                newAcc.status = accounts[index].status;
                newAcc.remaining = accounts[index].remaining;
                newAcc.expiry = accounts[index].expiry;
                accounts[index] = newAcc;
            }

            closeModal();
            saveOrder();
        }

        function deleteAccount(index) {
            if (confirm("Delete this account?")) {
                accounts.splice(index, 1);
                saveOrder();
            }
        }

        async function handleM3U(event) {
            const file = event.target.files ? event.target.files[0] : event.dataTransfer.files[0];
            if (!file) return;
            if (!file.name.toLowerCase().endsWith('.m3u') && !file.name.toLowerCase().endsWith('.m3u8')) {
                alert('Please select a valid .m3u or .m3u8 file.');
                return;
            }
            const text = await file.text();

            const res = await fetch('/lukatv/api?action=upload_m3u', {
                method: 'POST',
                body: JSON.stringify({filename: file.name, content: text})
            });
            if (res.ok) {
                alert('File uploaded to receiver successfully!');
                closeModal();
                loadAccounts();
            }
        }

        async function deleteM3U(index) {
            if (confirm("Delete this local M3U file from the receiver?")) {
                const acc = accounts[index];
                await fetch('/lukatv/api?action=delete_m3u', {
                    method: 'POST',
                    body: JSON.stringify({filepath: acc.filepath})
                });
                loadAccounts();
            }
        }

        // Setup Drag & Drop listeners
        const dropZone = document.getElementById('dropZone');
        dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.style.background = 'rgba(255,255,255,0.1)'; });
        dropZone.addEventListener('dragleave', () => dropZone.style.background = 'transparent');
        dropZone.addEventListener('drop', (e) => { e.preventDefault(); dropZone.style.background = 'transparent'; handleM3U(e); });

        window.onload = loadAccounts;
    </script>
</body>
</html>
"""


class LukaTVWebAPI(resource.Resource):
    isLeaf = True

    def load_data(self):
        from .accounts import (
            get_account_meta,
            get_account_status,
            parse_stalker_accounts_from_text,
        )
        if not os.path.exists(LUKATV_DIR):
            os.makedirs(LUKATV_DIR, exist_ok=True)
        if not os.path.exists(M3U_DIR):
            os.makedirs(M3U_DIR, exist_ok=True)
        data = {"version": PLUGIN_VERSION, "xtream": [], "stalker": [], "m3u": [], "api_keys": get_api_keys_status()}

        if os.path.exists(XTREAM_FILE):
            with open(XTREAM_FILE, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line or not line.startswith("http"):
                        continue
                    parsed = urlparse(line)
                    host = f"{parsed.scheme}://{parsed.netloc}"
                    qs = parse_qs(parsed.query)
                    user = qs.get("username", [""])[0]
                    pwd = qs.get("password", [""])[0]
                    fmt = qs.get("output", ["ts"])[0]
                    ptype = qs.get("type", ["m3u_plus"])[0]
                    name = f"{parsed.netloc} - {user}"
                    acc_obj = {"name": name, "host": host, "username": user,
                               "password": pwd, "stream_format": fmt, "playlist_type": ptype, "_type": "xtream"}
                    acc_obj["status"] = get_account_status(acc_obj, "xtream")
                    meta = get_account_meta(acc_obj, "xtream")
                    acc_obj["remaining"] = meta.get("remaining", "")
                    acc_obj["expiry"] = meta.get("expiry", "")
                    acc_obj["country"] = meta.get("country", "")
                    acc_obj["country_name"] = meta.get("country_name", "")
                    acc_obj["geo_locked"] = meta.get("geo_locked", False)
                    acc_obj["geo_info"] = meta.get("geo_info", "")
                    acc_obj["flag"] = meta.get("flag", "")
                    data["xtream"].append(acc_obj)

        if os.path.exists(STALKER_FILE):
            with open(STALKER_FILE, "r") as f:
                stalker_accs = parse_stalker_accounts_from_text(f.read())
                for acc_obj in stalker_accs:
                    acc_obj["status"] = get_account_status(acc_obj, "stalker")
                    meta = get_account_meta(acc_obj, "stalker")
                    acc_obj["remaining"] = meta.get("remaining", "")
                    acc_obj["expiry"] = meta.get("expiry", "")
                    acc_obj["country"] = meta.get("country", "")
                    acc_obj["country_name"] = meta.get("country_name", "")
                    acc_obj["geo_locked"] = meta.get("geo_locked", False)
                    acc_obj["geo_info"] = meta.get("geo_info", "")
                    acc_obj["flag"] = meta.get("flag", "")
                    data["stalker"].append(acc_obj)

        for file in os.listdir(M3U_DIR):
            if file.lower().endswith((".m3u", ".m3u8")):
                acc_obj = {"name": file, "filepath": os.path.join(
                    M3U_DIR, file), "_type": "m3u"}
                acc_obj["status"] = get_account_status(acc_obj, "m3u")
                meta = get_account_meta(acc_obj, "m3u")
                acc_obj["remaining"] = meta.get("remaining", "")
                acc_obj["expiry"] = meta.get("expiry", "")
                acc_obj["country"] = meta.get("country", "")
                acc_obj["country_name"] = meta.get("country_name", "")
                acc_obj["geo_locked"] = meta.get("geo_locked", False)
                acc_obj["geo_info"] = meta.get("geo_info", "")
                acc_obj["flag"] = meta.get("flag", "")
                data["m3u"].append(acc_obj)

        return data

    def render_GET(self, request):
        action = request.args.get(b"action", [b"get"])[0].decode('utf-8')
        request.setHeader(b"Content-Type", b"application/json")
        if action == "get_api_keys":
            return json.dumps(get_api_keys_status()).encode('utf-8')
        return json.dumps(self.load_data()).encode('utf-8')

    def render_POST(self, request):
        action = request.args.get(b"action", [b""])[0].decode('utf-8')
        payload_data = request.content.read().decode('utf-8')
        try:
            payload = json.loads(payload_data)
        except Exception:
            payload = {}

        if action == "save":
            if not os.path.exists(LUKATV_DIR):
                os.makedirs(LUKATV_DIR, exist_ok=True)
            with open(XTREAM_FILE, "w") as f:
                for acc in payload.get("xtream", []):
                    host = acc.get("host", "").rstrip("/")
                    user = acc.get("username", "")
                    pwd = acc.get("password", "")
                    fmt = acc.get("stream_format", "ts")
                    ptype = acc.get("playlist_type", "m3u_plus")
                    f.write(
                        f"{host}/get.php?username={user}&password={pwd}&type={ptype}&output={fmt}\n")

            with open(STALKER_FILE, "w") as f:
                for acc in payload.get("stalker", []):
                    url = (acc.get("url") or acc.get("host") or "").strip()
                    mac = acc.get("mac", "").strip()
                    user = acc.get("username", "").strip() if acc.get("username") else ""
                    pwd = acc.get("password", "").strip() if acc.get("password") else ""
                    if not url or not mac:
                        continue
                    if user or pwd:
                        f.write(f"{url} | {mac} | {user} | {pwd}\n")
                    else:
                        f.write(f"{url} | {mac}\n")
            request.setHeader(b"Content-Type", b"application/json")
            return json.dumps({"success": True}).encode('utf-8')

        elif action == "upload_m3u":
            if not os.path.exists(M3U_DIR):
                os.makedirs(M3U_DIR, exist_ok=True)
            filename = payload.get("filename", "playlist.m3u")
            content = payload.get("content", "")

            # Sanitize filename
            safe_name = "".join(
                c for c in filename if c.isalnum() or c in ('.', '-', '_'))
            if not safe_name.lower().endswith(('.m3u', '.m3u8')):
                safe_name += ".m3u"

            with open(os.path.join(M3U_DIR, safe_name), "w", encoding="utf-8") as f:
                f.write(content)
            request.setHeader(b"Content-Type", b"application/json")
            return json.dumps({"success": True}).encode('utf-8')

        elif action == "delete_m3u":
            filepath = payload.get("filepath", "")
            if filepath and filepath.startswith(M3U_DIR) and os.path.exists(filepath):
                os.remove(filepath)
            request.setHeader(b"Content-Type", b"application/json")
            return json.dumps({"success": True}).encode('utf-8')

        elif action == "test":
            def run_api_test():
                from .accounts import (
                    extract_account_geo,
                    get_account_key_for_acc,
                    save_account_status,
                )
                acc_type = payload.get("_type", "xtream")
                if acc_type == "xtream":
                    client = XtreamAPI(payload.get("host"), payload.get(
                        "username"), payload.get("password"), payload.get("stream_format", "ts"))
                else:
                    client = StalkerAPI(payload.get(
                        "url") or payload.get("host"), payload.get("mac"),
                        username=payload.get("username", ""),
                        password=payload.get("password", ""))
                success, info = client.authenticate()
                acc_id = get_account_key_for_acc(payload, acc_type)
                stat = "ok" if success else "error"
                remaining_str = ""
                expiry_str = ""
                geo = {}
                if success and isinstance(info, dict):
                    expiry_str = info.get("formatted_expiry", "")
                    m = re.search(r'\((\d+\s*days?)\)', expiry_str, re.IGNORECASE)
                    if m:
                        remaining_str = m.group(1)
                    elif "unlimited" in expiry_str.lower():
                        remaining_str = "Unlimited"
                    elif "today" in expiry_str.lower():
                        remaining_str = "Expires Today"
                    elif "(expired)" in expiry_str.lower() or expiry_str.strip().lower() == "expired":
                        remaining_str = "Expired"
                    elif expiry_str:
                        remaining_str = expiry_str.replace("Expired Date:", "").strip()

                    try:
                        geo = extract_account_geo(info, acc_type)
                    except Exception as e:
                        log_msg(f"Error extracting geo in web test: {e}")
                        geo = {}

                save_account_status(
                    acc_id,
                    stat,
                    remaining=remaining_str,
                    expiry=expiry_str,
                    country=geo.get("country"),
                    country_name=geo.get("country_name"),
                    geo_locked=geo.get("geo_locked"),
                    geo_info=geo.get("geo_info"),
                    flag=geo.get("flag"),
                )
                return {
                    "success": success,
                    "info": info,
                    "status": stat,
                    "remaining": remaining_str,
                    "expiry": expiry_str,
                    "country": geo.get("country", ""),
                    "country_name": geo.get("country_name", ""),
                    "geo_locked": geo.get("geo_locked", False),
                    "geo_info": geo.get("geo_info", ""),
                    "flag": geo.get("flag", ""),
                }

            def on_test_complete(result):
                request.setHeader(b"Content-Type", b"application/json")
                request.write(json.dumps(result).encode('utf-8'))
                request.finish()

            d = threads.deferToThread(run_api_test)
            d.addCallback(on_test_complete)
            return NOT_DONE_YET

        elif action == "save_api_keys":
            tmdb_key = str(payload.get("tmdb_api_key", "") or "").strip()
            subdl_key = str(payload.get("subdl_api_key", "") or "").strip()
            ok_tmdb = save_tmdb_api_key(tmdb_key, allow_empty=True)
            ok_subdl = save_subdl_api_key(subdl_key, allow_empty=True)
            request.setHeader(b"Content-Type", b"application/json")
            return json.dumps({
                "success": bool(ok_tmdb and ok_subdl),
                "api_keys": get_api_keys_status(),
            }).encode('utf-8')

        elif action == "test_api_key":
            provider = str(payload.get("provider", "") or "").strip().lower()
            raw_key = str(payload.get("api_key", "") or "").strip()

            def run_key_test():
                ctx = get_ssl_context()
                headers = {"User-Agent": "LukaTV-Enigma2/1.0"}
                if provider == "tmdb":
                    key = raw_key or read_tmdb_api_key()
                    if not key:
                        return {"success": False, "message": "No TMDB API key provided."}
                    url = f"https://api.themoviedb.org/3/configuration?api_key={urllib.parse.quote(key)}"
                    try:
                        req = urllib.request.Request(url, headers=headers)
                        with urllib.request.urlopen(req, timeout=6, context=ctx) as resp:
                            if resp.status == 200:
                                label = "Custom TMDB key" if raw_key else "Built-in default TMDB key"
                                return {"success": True, "message": f"{label} is valid!"}
                        return {"success": False, "message": f"TMDB returned HTTP {resp.status}."}
                    except urllib.error.HTTPError as e:
                        if e.code == 401:
                            return {"success": False, "message": "Invalid TMDB API key (HTTP 401 Unauthorized)."}
                        return {"success": False, "message": f"TMDB returned HTTP {e.code}."}
                    except Exception as e:
                        return {"success": False, "message": f"TMDB connection error: {e}"}
                elif provider == "subdl":
                    key = raw_key or read_subdl_api_key()
                    if not key:
                        return {"success": False, "message": "No SubDL API key configured. Please enter a key first."}
                    url = f"https://api.subdl.com/api/v1/subtitles?api_key={urllib.parse.quote(key)}&film_name=Matrix&languages=EN"
                    try:
                        req = urllib.request.Request(url, headers=headers)
                        with urllib.request.urlopen(req, timeout=6, context=ctx) as resp:
                            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                            if body.get("status") is True:
                                return {"success": True, "message": "SubDL API key is valid!"}
                            err = body.get("error") or body.get("message") or "Unexpected response from SubDL."
                            return {"success": False, "message": f"SubDL error: {err}"}
                    except urllib.error.HTTPError as e:
                        if e.code in (401, 403):
                            return {"success": False, "message": f"Invalid SubDL API key (HTTP {e.code} Forbidden)."}
                        return {"success": False, "message": f"SubDL returned HTTP {e.code}."}
                    except Exception as e:
                        return {"success": False, "message": f"SubDL connection error: {e}"}
                return {"success": False, "message": f"Unknown API provider: {provider}"}

            def on_key_test_done(result):
                request.setHeader(b"Content-Type", b"application/json")
                request.write(json.dumps(result).encode('utf-8'))
                request.finish()

            def on_key_test_err(err):
                request.setHeader(b"Content-Type", b"application/json")
                request.write(json.dumps({"success": False, "message": str(err)}).encode('utf-8'))
                request.finish()

            d = threads.deferToThread(run_key_test)
            d.addCallbacks(on_key_test_done, on_key_test_err)
            return NOT_DONE_YET

        elif action == "download_free":
            acc_type = payload.get("type", "xtream")
            if acc_type not in ("xtream", "stalker"):
                acc_type = "xtream"

            def run_free_download():
                from .accounts import download_and_merge_free_accounts
                return download_and_merge_free_accounts(acc_type)

            def on_download_complete(result):
                request.setHeader(b"Content-Type", b"application/json")
                request.write(json.dumps(result).encode('utf-8'))
                request.finish()

            def on_download_error(err):
                request.setHeader(b"Content-Type", b"application/json")
                request.write(json.dumps({"success": False, "error": str(err)}).encode('utf-8'))
                request.finish()

            d = threads.deferToThread(run_free_download)
            d.addCallbacks(on_download_complete, on_download_error)
            return NOT_DONE_YET

        return b"{}"


class LukaTVWebRoot(resource.Resource):
    def getChild(self, name, request):
        if name == b"":
            return self
        if name == b"api":
            return LukaTVWebAPI()
        return resource.NoResource()

    def render_GET(self, request):
        request.setHeader(b"Content-Type", b"text/html; charset=utf-8")
        return WEB_DASHBOARD_HTML.replace("{version}", PLUGIN_VERSION).encode('utf-8')


def start_webui():
    global WEBUI_STARTED
    if WEBUI_STARTED:
        return
    try:
        root = resource.Resource()
        root.putChild(b"lukatv", LukaTVWebRoot())
        factory = server.Site(root)
        reactor.listenTCP(7777, factory)
        WEBUI_STARTED = True
        log_msg("SUCCESS: WebUI listening on port 7777")
        print("[LukaTV] WebUI started successfully on port 7777")
    except Exception as e:
        log_msg(f"FATAL ERROR: Failed to bind port 7777. Exception: {e}")
