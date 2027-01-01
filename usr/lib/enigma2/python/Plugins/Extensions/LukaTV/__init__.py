#!/usr/bin/python
# -*- coding: utf-8 -*-

import gettext
import os

PluginLanguageDomain = "LukaTV"
PluginLanguagePath = "Extensions/LukaTV/locale"

isDreamOS = (
    os.path.exists("/var/lib/dpkg/status") or
    os.path.exists("/usr/bin/apt-get")
)

try:
    from Components.Language import language
    from Tools.Directories import resolveFilename, SCOPE_PLUGINS

    def localeInit():
        if isDreamOS:
            lang = language.getLanguage()[:2]
            os.environ["LANGUAGE"] = lang
        gettext.bindtextdomain(
            PluginLanguageDomain,
            resolveFilename(SCOPE_PLUGINS, PluginLanguagePath)
        )

    if isDreamOS:
        def _(txt):
            return gettext.dgettext(PluginLanguageDomain, txt) if txt else ""
    else:
        def _(txt):
            t = gettext.dgettext(PluginLanguageDomain, txt)
            if t:
                return t
            return gettext.gettext(txt)

    localeInit()
    language.addCallback(localeInit)
except Exception:
    def _(txt):
        if txt:
            return gettext.dgettext(PluginLanguageDomain, txt)
        return ""
