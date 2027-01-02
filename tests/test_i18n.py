# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""Translation: gettext catalogs, the .po/.pot round trip, .mo compiling, loading, and wx."""

from __future__ import annotations

import gettext
import struct
import shutil
import glob
import os
import re
import sys
import types
from typing import ClassVar

import pytest

from unclefarmer import catalog, i18n, paths
from pathlib import Path
from collections.abc import Iterator
from typing import Any


@pytest.fixture(autouse=True)
def fresh_language() -> Iterator[None]:
    i18n.load("en")
    yield
    i18n.load("en")


def test_a_missing_string_falls_back_to_english_and_formats() -> None:
    assert i18n._("Hello") == "Hello"
    assert i18n._("Hello {name}", name="Ann") == "Hello Ann"


def test_a_translation_is_used_and_formatted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "ru", {"language": "ru", "x-language-name": "Русский"},
                            [("Hello", "Привет"), ("Hello {name}", "Привет, {name}")])
    i18n.load("ru")
    assert i18n._("Hello") == "Привет"
    assert i18n._("Hello {name}", name="Ann") == "Привет, Ann"
    assert i18n._("Not translated") == "Not translated"


def test_a_mistyped_translation_falls_back_to_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "ru", {"language": "ru"},
                            [("Hello {name}", "Привет, {nom}"), ("Cost {name}", "Цена {name} {0}")])
    i18n.load("ru")
    # a translation naming a placeholder the caller didn't pass: English, not a crash
    assert i18n._("Hello {name}", name="Ann") == "Hello Ann"
    # a translation with a stray positional placeholder (IndexError): English too
    assert i18n._("Cost {name}", name="Ann") == "Cost Ann"


def test_english_needs_no_file_at_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "missing"))
    i18n.load("en")
    assert i18n._("Anything") == "Anything"


def test_a_code_with_no_catalog_means_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    i18n.load("de")
    assert i18n._("Anything") == "Anything"


def test_a_broken_catalog_is_english_not_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    folder = tmp_path / "de" / "LC_MESSAGES"
    folder.mkdir(parents=True)
    (folder / "unclefarmer.mo").write_bytes(b"not a catalog")
    i18n.load("de")
    assert i18n._("Anything") == "Anything"


def test_n_marker_is_identity() -> None:
    assert i18n.N_("Kept for later") == "Kept for later"


def test_languages_lists_english_plus_the_catalogs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", {"language": "de", "x-language-name": "Deutsch"},
                            [("Hi", "Hallo")])
    catalog.compile_catalog(str(tmp_path), "fr", {"language": "fr"}, [("Hi", "Salut")])
    broken = tmp_path / "zz" / "LC_MESSAGES"
    broken.mkdir(parents=True)
    (broken / "unclefarmer.mo").write_bytes(b"not a catalog")
    (tmp_path / "en" / "LC_MESSAGES").mkdir(parents=True)          # English is not listed twice
    assert i18n.languages() == [("en", "English"), ("de", "Deutsch"), ("fr", "fr")]


def test_languages_without_a_folder_is_just_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "nope"))
    assert i18n.languages() == [("en", "English")]


@pytest.mark.parametrize("detected,expected", [
    ("en-US", "en"), ("en_GB", "en"), ("pt-BR", "pt_BR"), ("PT_br.UTF-8", "pt_BR"),
    ("pt-PT", "pt"), ("ur_PK", "ur"), ("fr-FR", None), ("", None), ("C", None),
])
def test_locale_matching_prefers_exact_then_supported_base(
        monkeypatch: pytest.MonkeyPatch, detected: str, expected: str | None) -> None:
    monkeypatch.setattr(i18n, "languages", lambda: [
        ("en", "English"), ("pt", "Portuguese"), ("pt_BR", "Portuguese (Brazil)"), ("ur", "Urdu (Roman)")])
    match = i18n.match_locale(detected)
    assert (match[0] if match else None) == expected


def test_locale_matching_does_not_offer_an_arbitrary_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "languages", lambda: [("en", "English"), ("pt_BR", "Portuguese (Brazil)")])
    assert i18n.match_locale("pt_PT") is None


def test_system_locale_uses_the_operating_system_language(monkeypatch: pytest.MonkeyPatch) -> None:
    import wx
    def canonical_name(language: int) -> str:
        return "ur_PK" if language == 123 else ""
    monkeypatch.setattr(wx.Locale, "GetSystemLanguage", lambda: 123)
    monkeypatch.setattr(wx.Locale, "GetLanguageCanonicalName", canonical_name)
    assert i18n.system_locale() == "ur_PK"


def test_system_locale_failure_is_not_a_language_offer(monkeypatch: pytest.MonkeyPatch) -> None:
    import wx
    def fail() -> int:
        raise RuntimeError("locale unavailable")
    monkeypatch.setattr(wx.Locale, "GetSystemLanguage", fail)
    assert i18n.system_locale() == ""


@pytest.mark.parametrize("accept", [False, True])
def test_first_launch_language_choice_is_saved_and_never_asked_again(
        monkeypatch: pytest.MonkeyPatch, accept: bool) -> None:
    import wx
    from unclefarmer import __main__ as start, settings
    monkeypatch.setattr(i18n, "system_locale", lambda: "ur_PK")
    monkeypatch.setattr(i18n, "languages", lambda: [("en", "English"), ("ur", "Urdu (Roman)")])
    prompts: list[str] = []
    attached: list[str] = []
    def attach(code: str) -> bool:
        attached.append(code)
        return True
    monkeypatch.setattr(i18n, "attach_wx", attach)

    class Prompt:
        def __init__(self, parent: Any, message: str, caption: str, style: int) -> None:
            prompts.append(message)
            assert "Urdu (Roman)" in caption
            assert style & wx.NO_DEFAULT

        def SetYesNoLabels(self, yes: str, no: str) -> None:
            assert "switch language" in yes and "keep current language" in no

        def ShowModal(self) -> int:
            return wx.ID_YES if accept else wx.ID_NO

        def Destroy(self) -> None:
            pass

    monkeypatch.setattr(wx, "MessageDialog", Prompt)
    config = settings.load_app()
    assert config["language_prompted"] is False
    start._first_launch_language(config)
    saved = settings.load_app()
    expected = "ur" if accept else "en"
    assert saved["language"] == expected
    assert saved["language_prompted"] is True
    assert attached == (["ur"] if accept else [])
    assert i18n._("Ready") == ("Tayyar" if accept else "Ready")
    start._first_launch_language(saved)
    assert len(prompts) == 1


@pytest.mark.parametrize("detected,current", [("fr_FR", "en"), ("en_US", "en"), ("ur_PK", "ur"), ("ur_PK", "de")])
def test_no_prompt_for_unsupported_same_or_explicit_language(
        monkeypatch: pytest.MonkeyPatch, detected: str, current: str) -> None:
    import wx
    from unclefarmer import __main__ as start, settings
    monkeypatch.setattr(i18n, "system_locale", lambda: detected)
    monkeypatch.setattr(i18n, "languages", lambda: [("en", "English"), ("ur", "Urdu (Roman)")])
    def unexpected(*args: Any, **kwargs: Any) -> None:
        pytest.fail("must not prompt")
    monkeypatch.setattr(wx, "MessageDialog", unexpected)
    config = settings.load_app()
    config["language"] = current
    start._first_launch_language(config)
    assert settings.load_app()["language"] == current
    assert settings.load_app()["language_prompted"] is True


@pytest.mark.parametrize("existing", [{"language": "en"}, {"language": "ur"}, {"speak": False}])
def test_legacy_settings_are_never_treated_as_a_first_launch(existing: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import __main__ as start, jsonio, settings
    jsonio.save(paths.SETTINGS, existing)
    def unexpected() -> str:
        pytest.fail("existing installations must not run locale detection")
    monkeypatch.setattr(i18n, "system_locale", unexpected)
    config = settings.load_app()
    assert config["language_prompted"] is True
    start._first_launch_language(config)
    assert config["language"] == existing.get("language", "en")
    with open(paths.SETTINGS, encoding="utf-8") as f:
        assert jsonio.load(f) == existing


def test_roman_urdu_catalog_is_roman_and_keeps_placeholders() -> None:
    path = os.path.join(paths.LANG, "ur.po")
    header, entries = catalog.parse_po(open(path, encoding="utf-8").read())
    assert header["x-language-name"] == "Urdu (Roman)"
    translated = {msgid: msgstr for msgid, msgstr in entries if msgstr}
    # New strings may wait for a contributor to translate them: only the translated ones are checked.
    assert translated["Ready"] == "Tayyar"
    assert translated["Running {what}"] == "{what} chal raha hai"
    assert translated["&Start"] == "&Shuru"
    assert translated["Settings"] == "Tarteeb"
    assert translated["Save"] == "Mahfooz"
    assert translated["&Delete"] == "&Hataayein"
    assert translated["&Cancel the shutdown"] == "Shutdown &mansookh karein"
    arabic = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
    for msgid, msgstr in translated.items():
        assert not arabic.search(msgstr), msgid
        assert set(re.findall(r"\{[^{}]*\}", msgid)) == set(re.findall(r"\{[^{}]*\}", msgstr)), msgid
        if "\t" in msgid:
            assert msgstr.split("\t", 1)[1] == msgid.split("\t", 1)[1], msgid
        # (only a text with one Alt letter may be translated without it: no letter of the words is free on its pages)
        if "&" in msgid and "&" not in msgstr:
            assert msgid.count("&") == 1, msgid
        assert msgstr.count("\n") == msgid.count("\n"), msgid
        assert not re.search(r"\b(Settings|Save|Cancel)\b", msgstr), msgid


def test_roman_urdu_compiles_and_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = os.path.join(paths.LANG, "ur.po")
    header, entries = catalog.parse_po(open(path, encoding="utf-8").read())
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "ur", header, entries)
    i18n.load("ur")
    assert i18n._("Ready") == "Tayyar"
    assert i18n._("Running {what}", what="plan") == "plan chal raha hai"
    assert i18n._("Not translated") == "Not translated"      # everything else falls back to English


@pytest.mark.skipif(not os.path.isfile(os.path.join(paths.LANG, "ur", "LC_MESSAGES", catalog.DOMAIN + ".mo")),
                    reason="run --strings to compile the catalogs")
def test_roman_urdu_is_offered() -> None:
    assert ("ur", "Urdu (Roman)") in i18n.languages()


def test_roman_urdu_standard_buttons_are_translated() -> None:
    path = os.path.join(paths.LANG, "ur", "LC_MESSAGES", "wxstd.mo")
    with open(path, "rb") as f:
        translation = gettext.GNUTranslations(f)
    assert translation.gettext("Cancel") == "Mansookh"
    assert translation.gettext("&Cancel") == "&Mansookh"
    assert translation.gettext("&Save") == "&Mahfooz"


@pytest.mark.parametrize("code", sorted(x[:-3] for x in os.listdir(paths.LANG) if x.endswith(".po")))
def test_every_language_has_its_standard_buttons(code: str) -> None:
    """The built app has no folder of wx's own catalogs: without ours, Cancel, Yes and No stay English."""
    with open(os.path.join(paths.LANG, code, "LC_MESSAGES", "wxstd.mo"), "rb") as f:
        translation = gettext.GNUTranslations(f)
    for key in ("Cancel", "&Cancel", "&Yes", "&Close", "&Save"):
        assert translation.gettext(key) != key, key


def mo_strings(path: str) -> list[tuple[bytes, int]]:
    """Every string of a .mo file: its bytes and the byte right after it."""
    with open(path, "rb") as f:
        b = f.read()
    _magic, _rev, n, keys, values, _hs, _ho = struct.unpack("<7I", b[:28])
    out: list[tuple[bytes, int]] = []
    for table in (keys, values):
        for i in range(n):
            length, at = struct.unpack("<2I", b[table + 8 * i:table + 8 * i + 8])
            out.append((b[at:at + length], b[at + length] if at + length < len(b) else -1))
    return out


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(paths.LANG, "*", "LC_MESSAGES", "*.mo"))))
def test_every_string_of_every_catalog_ends_with_a_zero(path: str) -> None:
    """As msgfmt writes them: wx skips a string without one, and the built app's Cancel stayed English."""
    assert all(after == 0 for _s, after in mo_strings(path))


def test_wx_itself_reads_the_standard_buttons(tmp_path: Path) -> None:
    """The catalog read by wx, from a folder of ours alone (the built app has none of wx's), under a name
    of its own so that wx's own catalogs can't answer for it."""
    wx = pytest.importorskip("wx")
    made = wx.GetApp() is None                      # another test's app may be up, and is not ours to destroy
    app = wx.App(False) if made else wx.GetApp()
    try:
        folder = tmp_path / "fr" / "LC_MESSAGES"
        folder.mkdir(parents=True)
        shutil.copy(os.path.join(paths.LANG, "fr", "LC_MESSAGES", "wxstd.mo"), folder / "ufcheck.mo")
        wx.FileTranslationsLoader.AddCatalogLookupPathPrefix(str(tmp_path))
        t = wx.Translations()
        t.SetLanguage("fr")
        assert t.AddCatalog("ufcheck")
        assert t.GetTranslatedString("Cancel", "ufcheck") == "Annuler"
        assert t.GetTranslatedString("&Cancel", "ufcheck") == "&Annuler"
    finally:
        if made:
            app.Destroy()


def test_write_template_compiles_the_standard_buttons_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lang = tmp_path / "lang"
    (lang / "fr" / "LC_MESSAGES").mkdir(parents=True)
    shutil.copy(os.path.join(paths.LANG, "fr.po"), lang / "fr.po")
    shutil.copy(os.path.join(paths.LANG, "fr", "LC_MESSAGES", "wxstd.po"), lang / "fr" / "LC_MESSAGES" / "wxstd.po")
    monkeypatch.setattr(paths, "LANG", str(lang))
    i18n.write_template()
    mo = str(lang / "fr" / "LC_MESSAGES" / "wxstd.mo")
    with open(mo, "rb") as f:
        assert gettext.GNUTranslations(f).gettext("&Cancel") == "&Annuler"
    assert all(after == 0 for _s, after in mo_strings(mo))


def test_write_template_collects_strings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "lang"))
    path, count = i18n.write_template()
    assert path == str(tmp_path / "lang" / "unclefarmer.pot")
    assert count > 0
    header, entries = catalog.parse_po(open(path, encoding="utf-8").read())
    assert header["project-id-version"] == "Uncle Farmer"
    assert len(entries) == count
    assert all(msgstr == "" for _msgid, msgstr in entries)          # the template is untranslated
    assert "dungeon - you leave by its chest, not on foot" in {msgid for msgid, _msgstr in entries}


def test_extract_reads_literal_calls(tmp_path: Path) -> None:
    (tmp_path / "some.py").write_text(
        'from x import _, N_\n_("Plain")\nN_("Table")\n_("Place {n}", n=1)\n_(name)\n', encoding="utf-8")
    assert catalog.extract(str(tmp_path)) == ["Place {n}", "Plain", "Table"]


def test_po_round_trip_keeps_quotes_and_newlines() -> None:
    entries = [('A "quoted" line', 'Eine "zitierte" Zeile'),
               ('choosing "{entry}"', 'chun raha hoon "{entry}"'),
               ("two\nlines", "zwei\nZeilen"),
               ("{n} things", "{n} Dinge")]
    text = catalog.render_po({"language": "de", "x-language-name": "Deutsch"}, entries,
                             [("Gone", "Weg")])
    header, parsed = catalog.parse_po(text)
    assert dict(parsed) == dict(entries)
    assert header["language"] == "de"
    assert header["x-language-name"] == "Deutsch"
    assert "#~ msgid \"Gone\"" in text


def test_a_compiled_catalog_is_read_by_gettext(tmp_path: Path) -> None:
    entries = [("Ready", "Bereit"), ("Hello {name}", "Hallo {name}"), ("Unused", "")]
    path = catalog.compile_catalog(str(tmp_path), "de", {"language": "de", "x-language-name": "Deutsch"}, entries)
    with open(path, "rb") as f:
        translation = gettext.GNUTranslations(f)
    assert translation.gettext("Ready") == "Bereit"
    assert translation.gettext("Hello {name}") == "Hallo {name}"
    assert translation.gettext("Unused") == "Unused"        # left out: untranslated
    assert translation.info()["x-language-name"] == "Deutsch"


def test_write_template_merges_translations_and_compiles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    po = tmp_path / "de.po"
    po.write_text(catalog.render_po({"language": "de", "x-language-name": "Deutsch"},
                                    [("Ready", "Bereit"), ("Gone", "Weg")]), encoding="utf-8")
    _pot, _count = i18n.write_template()
    header, entries = catalog.parse_po(po.read_text(encoding="utf-8"))
    assert dict(entries)["Ready"] == "Bereit"
    assert "Gone" not in dict(entries)
    assert "#~ msgid \"Gone\"" in po.read_text(encoding="utf-8")
    assert header["language"] == "de"
    i18n.load("de")
    assert i18n._("Ready") == "Bereit"
    assert (tmp_path / "de" / "LC_MESSAGES" / "unclefarmer.mo").is_file()
    _pot, _count = i18n.write_template()               # a second run keeps the obsolete translation
    assert "#~ msgid \"Gone\"" in po.read_text(encoding="utf-8")
    assert "#~ msgstr \"Weg\"" in po.read_text(encoding="utf-8")


def test_write_template_preserves_a_menu_translation_when_its_shortcut_moves_out_of_the_key(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def extracted(_root: str) -> list[str]:
        return ["&Start"]

    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    monkeypatch.setattr(catalog, "extract", extracted)
    po = tmp_path / "de.po"
    po.write_text(catalog.render_po({"language": "de"}, [("&Start\tF5", "&Starten\tF5")]), encoding="utf-8")
    i18n.write_template()
    _header, entries = catalog.parse_po(po.read_text(encoding="utf-8"))
    assert entries == [("&Start", "&Starten")]


def test_long_obsolete_entries_survive_every_rewrite_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Long entries are written as continued "#~ ..." lines; reading those back cut the opening
    # quote, and each rewrite added another \" to the end of the text.
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    gone = ("When nothing is in sight, walk to where a monster is due back (learned while farming), "
            'then say "back" - twice\nand once more')
    weg = 'Wenn nichts zu sehen ist, dorthin gehen, wo ein Monster zurückkommt - "zurück" sagen\nund noch einmal'
    po = tmp_path / "de.po"
    po.write_text(catalog.render_po({"language": "de"}, [("Ready", "Bereit"), (gone, weg)]), encoding="utf-8")
    i18n.write_template()
    first = po.read_text(encoding="utf-8")
    for _run in range(3):
        i18n.write_template()
    assert po.read_text(encoding="utf-8") == first
    _header, _entries, obsolete = catalog._parse(first)
    assert obsolete == [(gone, weg)]


def test_wx_is_pointed_at_the_same_catalogs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Info:
        Language = 42

    class Locale:
        def __init__(self, language: int) -> None:
            self.language = language

        @staticmethod
        def FindLanguageInfo(code: str) -> Info:
            return Info()

    class Translations:
        instance: ClassVar[Translations | None] = None

        def __init__(self) -> None:
            self.language: str | None = None
            self.std = False
            self.domains: list[str] = []
            Translations.instance = self

        @classmethod
        def Get(cls) -> Translations | None:
            return cls.instance

        @classmethod
        def Set(cls, value: Translations | None) -> None:
            cls.instance = value

        def SetLanguage(self, code: str) -> None:
            self.language = code

        def AddStdCatalog(self) -> bool:
            self.std = True
            return True

        def AddCatalog(self, domain: str) -> bool:
            self.domains.append(domain)
            return True

    class Loader:
        prefixes: ClassVar[list[str]] = []

        @staticmethod
        def AddCatalogLookupPathPrefix(path: str) -> None:
            Loader.prefixes.append(path)

    wx_dir = tmp_path / "wx"
    (wx_dir / "locale").mkdir(parents=True)
    fake = types.SimpleNamespace(__file__=str(wx_dir / "__init__.py"), LANGUAGE_ENGLISH=2,
                                 Locale=Locale, Translations=Translations, FileTranslationsLoader=Loader)
    monkeypatch.setitem(sys.modules, "wx", fake)
    assert i18n.attach_wx("de") is True
    instance = Translations.instance
    assert instance is not None
    assert instance.language == "de" and instance.std
    assert instance.domains == ["unclefarmer"]
    assert str(wx_dir / "locale") in Loader.prefixes

    Translations.instance = None
    assert i18n.attach_wx("ur") is True
    assert Translations.instance is not None
    # Roman Urdu is Latin script: wx stays in English/LTR, but its buttons use our Roman Urdu
    # wxstd catalog instead of wx's Nastaliq Urdu strings.
    assert Translations.instance.language == "ur"
    assert not Translations.instance.std
    assert Translations.instance.domains == ["wxstd", "unclefarmer"]


def test_extract_reads_calls_through_the_i18n_module(tmp_path: Path) -> None:
    (tmp_path / "some.py").write_text(
        'from x import i18n, other\ni18n._("Dotted")\ni18n.N_("Dotted table")\nother._("Not ours")\ni18n.load("en")\n',
        encoding="utf-8")
    assert catalog.extract(str(tmp_path)) == ["Dotted", "Dotted table"]


def test_a_translators_header_names_keep_their_capitals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    po = tmp_path / "de.po"
    po.write_text('msgid ""\nmsgstr ""\n"Language: de\\n"\n"X-Language-Name: Deutsch\\n"\n"Last-Translator: Ann\\n"\n'
                  '"PO-Revision-Date: 2026-01-01 10:00+0000\\n"\n"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n'
                  '\nmsgid "Ready"\nmsgstr "Bereit"\n', encoding="utf-8")
    i18n.write_template()
    text = po.read_text(encoding="utf-8")
    assert '"Last-Translator: Ann\\n"' in text
    assert '"PO-Revision-Date: 2026-01-01 10:00+0000\\n"' in text
    assert '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"' in text
    assert "last-translator" not in text and "plural-forms" not in text
    again = po.read_text(encoding="utf-8")
    i18n.write_template()
    assert po.read_text(encoding="utf-8") == again                  # a second round trip changes nothing


def test_the_shipped_mo_files_are_the_compiled_po_files(tmp_path: Path) -> None:
    """A .po edited without running --strings would ship an old .mo: compile a copy and compare."""
    fresh = tmp_path / "lang"
    shutil.copytree(paths.LANG, fresh)
    catalog.write_template(str(fresh))
    shipped = sorted(glob.glob(os.path.join(paths.LANG, "*", "LC_MESSAGES", "*.mo")))
    assert shipped
    for path in shipped:
        with open(path, "rb") as f, open(os.path.join(fresh, os.path.relpath(path, paths.LANG)), "rb") as g:
            assert f.read() == g.read(), "%s is out of date: run python -m unclefarmer --strings" % path


@pytest.mark.parametrize("code", sorted(x[:-3] for x in os.listdir(paths.LANG) if x.endswith(".po")))
def test_a_menu_path_in_a_message_uses_the_menu_s_own_names(code: str) -> None:
    """"Choose File, Settings" must name the entries as the translated menu shows them, or the player looks
    for a menu that isn't there."""
    with open(os.path.join(paths.LANG, code, "LC_MESSAGES", "unclefarmer.mo"), "rb") as f:
        translation = gettext.GNUTranslations(f)

    def shown(label: str) -> str:
        return re.sub(r"\s*\(&\w\)|&", "", translation.gettext(label))
    wanted = "%s, %s" % (shown("&File"), shown("&Settings"))
    catalog_of: dict[Any, str] = translation._catalog  # type: ignore[attr-defined]
    wrong = [key for key, text in catalog_of.items()
             if isinstance(key, str) and "File, Settings" in key and wanted not in text]
    assert not wrong


def test_import_errors_are_shown_in_the_chosen_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import settings
    from unclefarmer.engine import plan
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "lang"))
    catalog.compile_catalog(str(tmp_path / "lang"), "ru", {"language": "ru"}, [
        ("this isn't a plan file", "это не план"),
        ("this isn't a character-settings file", "это не файл настроек"),
        ("the plan has an invalid field: {fields}", "плохое поле: {fields}"),
        ("the plan has invalid fields: {fields}", "плохие поля: {fields}"),
        ("the character-settings file has an invalid setting: {fields}", "плохая настройка: {fields}"),
        ("the character-settings file has invalid settings: {fields}", "плохие настройки: {fields}")])
    i18n.load("ru")
    source = tmp_path / "x.json"

    def failure(read: Any, content: str) -> str:
        source.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError) as caught:
            read(str(source))
        return str(caught.value)

    assert failure(plan.read_import, "[1]") == "это не план"
    assert failure(settings.read_profile_export, "[1]") == "это не файл настроек"
    assert failure(plan.read_import, '{"name": "A", "spots": 5}') == "плохое поле: spots"
    assert failure(plan.read_import, '{"name": "A", "spots": 5, "stop_at_clock": [1]}') == "плохие поля: spots, stop_at_clock"
    export = '{"format": "%s", "version": 1, "character": "Hero", "settings": %s}'
    assert failure(settings.read_profile_export, export % (settings.PROFILE_EXPORT_FORMAT, '{"attack_gap": "wide"}')) \
        == "плохая настройка: attack_gap"
    i18n.load("en")
    assert failure(plan.read_import, '{"name": "A", "spots": 5}') == "the plan has an invalid field: spots"
