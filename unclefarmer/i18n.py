"""Translation. Every user-visible string goes through _("English text").

The catalogs are gettext ones. Translators edit lang/<code>.po; `python -m unclefarmer --strings`
refreshes lang/unclefarmer.pot, merges the .po files with it and compiles
lang/<code>/LC_MESSAGES/unclefarmer.mo. At run time the app reads that .mo with gettext, and the
windows ask wx to load the same file (plus wx's own catalog, for standard buttons and menus), so
the two agree. English needs no file; a missing or broken catalog falls back to English.
"""

from __future__ import annotations

import gettext
import os
import re
from typing import TYPE_CHECKING, Any

from . import paths
from .catalog import DOMAIN, write_template as _write_template

if TYPE_CHECKING:
    import wx

_translation: gettext.NullTranslations = gettext.NullTranslations()
_wx_locale: Any = None          # wx.Locale, kept alive for the life of the app


def load(code: str) -> None:
    """Switch language. 'en' or a code with no catalog means English."""
    global _translation
    _translation = gettext.NullTranslations()
    if not code or code == "en":
        return
    try:
        _translation = gettext.translation(DOMAIN, paths.LANG, languages=[code], fallback=True)
    except Exception:    # noqa: BLE001  any damage to the file (a charset or plural rule Python rejects too)
        _translation = gettext.NullTranslations()   # a broken catalog: English, not a crash


def _(text: str, **values: Any) -> str:
    translated = _translation.gettext(text) or text
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError, AttributeError, TypeError):
        return text.format(**values)    # a translation with a mistyped {name}, {n.x} or {n[0]}: English, not a crash


def N_(text: str) -> str:
    """Marks a string kept in a table for translation; _() translates it where it is shown."""
    return text


_TRAILING_MARK = re.compile(r"\s*\(&[^&)]\)(?=\s*:?\s*(?:\.\.\.|\u2026)?\s*$)")    # "Ekle (&A)", "Ekle (&A)...", "Sesler (&M):"


def without_mark(label: str) -> str:
    """A label as it is read out, without its Alt letter: the & before a letter ("&Add") and the
    "(&A)" some translations put at the end ("Ekle (&A)", also before "..." or a colon). A real
    ampersand is written &&."""
    text = _TRAILING_MARK.sub("", label)
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


def label_name(label: str) -> str:
    """What a field's label names, as it is read out: without its Alt letter, its colon and the space some
    languages put before the colon ("&Muted Sounds:" -> "Muted Sounds", "Sons &muets :" -> "Sons muets")."""
    return without_mark(label).strip().rstrip(":").strip()


def languages() -> list[tuple[str, str]]:
    """(code, name) for English plus every compiled catalog carrying a name."""
    found = [("en", "English")]
    if not os.path.isdir(paths.LANG):
        return found
    for code in sorted(os.listdir(paths.LANG)):
        if code == "en":
            continue
        path = os.path.join(paths.LANG, code, "LC_MESSAGES", DOMAIN + ".mo")
        if not os.path.isfile(path):
            continue
        name = code
        try:
            with open(path, "rb") as f:
                name = gettext.GNUTranslations(f).info().get("x-language-name") or code
        except Exception:    # noqa: BLE001  same as load(): any damage to the file
            continue                    # a broken catalog is not offered in Settings
        found.append((code, name))
    return found


def match_locale(code: str) -> tuple[str, str] | None:
    """Offer only installed catalogs: exact locale first, then its base language."""
    normalized = code.split(".", 1)[0].split("@", 1)[0].replace("-", "_").casefold()
    supported = {key.replace("-", "_").casefold(): (key, name) for key, name in languages()}
    return supported.get(normalized) or supported.get(normalized.split("_", 1)[0])


def system_locale() -> str:
    """Read the OS language through wx, independently of our active UI locale."""
    import wx
    try:
        return wx.Locale.GetLanguageCanonicalName(wx.Locale.GetSystemLanguage())
    except (OSError, ValueError, RuntimeError):
        return ""


def _current_translations() -> "wx.Translations | None":
    """wx's current translations. The stubs say Get() always returns one; before the first Set()
    it returns None."""
    import wx
    return wx.Translations.Get()


def attach_wx(code: str) -> bool:
    """Let wx translate too: its standard buttons and menus from wx's catalog, ours from the same
    .mo gettext reads. Call after the wx.App exists; returns False when wx (or a catalog) is not
    available, which is never fatal."""
    global _wx_locale
    try:
        import wx
    except ImportError:
        return False
    try:
        # Urdu here is Roman Urdu, written in Latin letters: wx's Urdu locale would lay every
        # window out right-to-left and load Nastaliq wx strings. Keep wx in its English LTR
        # locale, but point wx.Translations at our Roman Urdu catalogs for button labels.
        roman_urdu = code == "ur"
        if roman_urdu:
            _wx_locale = wx.Locale(wx.LANGUAGE_ENGLISH)
            wx_code = "ur"
        else:
            wx_code = code or "en"
            info = wx.Locale.FindLanguageInfo(wx_code) if wx_code != "en" else None
            _wx_locale = wx.Locale(info.Language) if info is not None else wx.Locale(wx.LANGUAGE_ENGLISH)
        for folder in (os.path.join(os.path.dirname(os.path.abspath(wx.__file__)), "locale"), paths.LANG):
            if os.path.isdir(folder):
                wx.FileTranslationsLoader.AddCatalogLookupPathPrefix(folder)
        translations = _current_translations()
        if translations is None:
            translations = wx.Translations()
            wx.Translations.Set(translations)
        translations.SetLanguage(wx_code)
        if roman_urdu:
            translations.AddCatalog("wxstd")       # our Roman Urdu standard buttons
        else:
            translations.AddStdCatalog()
        if os.path.isdir(paths.LANG):
            translations.AddCatalog(DOMAIN)
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def write_template() -> tuple[str, int]:
    """Refresh the .pot, merge the .po files and compile the .mo files (for --strings)."""
    return _write_template(paths.LANG)
