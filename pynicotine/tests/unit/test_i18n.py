# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2021-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re
import subprocess

from unittest import TestCase

from pynicotine.i18n import BASE_PATH


class I18nTest(TestCase):

    def test_po_files(self):
        """Verify that translation files don't contain errors."""

        po_file_found = False

        with os.scandir(os.path.join(BASE_PATH, "po")) as entries:
            for entry in entries:
                if not entry.is_file() or not entry.name.endswith(".po"):
                    continue

                po_file_found = True
                error_output = subprocess.check_output(
                    ["msgfmt", "--check", entry.path, "-o", "/dev/null"], stderr=subprocess.STDOUT)

                self.assertFalse(error_output)

        self.assertTrue(po_file_found)

    def test_complete_languages(self):
        """A language we offer must never mix in English. Every text in the .po of each offered language has to be
        translated and checked (no empty or fuzzy entries)."""

        from pynicotine.i18n import OFFERED_LANGUAGES

        for language, _name in OFFERED_LANGUAGES:
            if language == "en":
                # English is the source text itself
                continue

            po_path = os.path.join(BASE_PATH, "po", f"{language}.po")
            output = subprocess.check_output(
                ["msgfmt", "--statistics", po_path, "-o", "/dev/null"], stderr=subprocess.STDOUT, text=True)

            self.assertNotIn("untranslated", output, f"{language}.po: {output}")
            self.assertNotIn("fuzzy", output, f"{language}.po: {output}")

    @staticmethod
    def _read_code_texts():
        """{text: file} of what the code passes to _() and ngettext()."""

        import ast

        texts = {}

        for folder_path, _folders, file_names in os.walk(os.path.join(BASE_PATH, "pynicotine")):
            relative_path = os.path.relpath(folder_path, BASE_PATH).replace(os.sep, "/")

            if relative_path.startswith(("pynicotine/tests", "pynicotine/plugins", "pynicotine/headless")):
                continue

            for file_name in file_names:
                if not file_name.endswith(".py"):
                    continue

                with open(os.path.join(folder_path, file_name), encoding="utf-8") as file_handle:
                    tree = ast.parse(file_handle.read())

                for node in ast.walk(tree):
                    if (isinstance(node, ast.Call) and getattr(node.func, "id", None) in {"_", "ngettext"}
                            and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value):
                        texts.setdefault(node.args[0].value, f"{relative_path}/{file_name}")

        return texts

    def test_every_text_is_in_the_offered_languages(self):
        """A text of the code that isn't in a .po at all shows in English, and msgfmt --statistics doesn't count it."""

        import gettext
        import io

        from pynicotine.i18n import OFFERED_LANGUAGES

        texts = self._read_code_texts()
        names = {"FLAC Detective"}  # the same in every language

        for language, _name in OFFERED_LANGUAGES:
            if language == "en":
                continue

            compiled = subprocess.check_output(
                ["msgfmt", os.path.join(BASE_PATH, "po", f"{language}.po"), "-o", "-"], stderr=subprocess.DEVNULL)
            catalog = gettext.GNUTranslations(io.BytesIO(compiled))._catalog  # pylint: disable=protected-access
            known = {key[0] if isinstance(key, tuple) else key for key in catalog}
            missing = {text: source for text, source in texts.items() if text not in known.union(names)}
            self.assertFalse(missing, f"{language}.po: {missing}")

    def test_only_complete_languages_are_used(self):
        """The program never runs in a half-translated language. Same as the system (""), English or a language that
        isn't complete becomes the default one."""

        from pynicotine.i18n import DEFAULT_LANGUAGE
        from pynicotine.i18n import OFFERED_LANGUAGES
        from pynicotine.i18n import get_offered_language

        for language, _name in OFFERED_LANGUAGES:
            self.assertEqual(get_offered_language(language), language)

        for language in ("", "es_CL", "pt_BR", "nl", "zh_CN"):
            self.assertEqual(get_offered_language(language), DEFAULT_LANGUAGE)

        self.assertEqual(DEFAULT_LANGUAGE, "en")

    def test_first_language_follows_the_system(self):
        """The first time, the Windows language if we offer it, otherwise English."""

        from pynicotine.i18n import match_offered_language

        for system_language, expected in (
            ("ca_ES", "ca"), ("ca", "ca"), ("es_MX", "es_ES"), ("es-ES", "es_ES"), ("de_AT", "de"),
            ("fr_CA.UTF-8", "fr"), ("it_IT", "it"), ("eu_ES", "eu"), ("en_US", "en"), ("en_GB", "en"), ("pt_BR", "en"),
            ("nl_NL", "en"), ("", "en"), (None, "en")
        ):
            self.assertEqual(match_offered_language(system_language), expected, system_language)

    def test_language_lists_only_offer_complete_languages(self):
        """No language list shows the ~20 languages inherited from Nicotine+. Only i18n.py may use LANGUAGES (all the
        .po files); the rest uses OFFERED_LANGUAGES."""

        import ast

        offending = []

        for folder_path, _folders, file_names in os.walk(os.path.join(BASE_PATH, "pynicotine")):
            for file_name in file_names:
                file_path = os.path.join(folder_path, file_name)
                relative_path = os.path.relpath(file_path, BASE_PATH).replace(os.sep, "/")

                if (not file_name.endswith(".py") or relative_path.startswith("pynicotine/tests/")
                        or relative_path == "pynicotine/i18n.py"):
                    continue

                with open(file_path, encoding="utf-8") as file_handle:
                    tree = ast.parse(file_handle.read())

                for node in ast.walk(tree):
                    if ((isinstance(node, ast.Name) and node.id == "LANGUAGES")
                            or (isinstance(node, ast.Attribute) and node.attr == "LANGUAGES")
                            or (isinstance(node, ast.alias) and node.name == "LANGUAGES")):
                        offending.append((relative_path, getattr(node, "lineno", 0)))

        self.assertFalse(offending, offending)

    def test_no_nicotine_name_in_translations(self):
        """The program never calls itself Nicotine+, in any language we offer. The name may only appear in a text
        that talks about Nicotine+ itself (its English text names it too) and comes from one of these places:
        bringing your data over from it, the credits, the first-run assistant. Entries left in the .po files by
        files that no longer exist (the classic windows of Nicotine+ and its Linux files) aren't shown anywhere."""

        from pynicotine.i18n import OFFERED_LANGUAGES

        allowed_sources = (
            "pynicotine/gtkgui/sdimportdialog.py", "pynicotine/gtkgui/sdsettings.py", "pynicotine/gtkgui/sdwizard.py",
            "pynicotine/gtkgui/sdchrome.py"  # Names the other program that uses the port
        )
        offending = []

        english = {msgid: msgstr for _sources, msgid, msgstr in self._read_po_entries(
            os.path.join(BASE_PATH, "po", "en.po")) if msgstr}

        for language, _name in OFFERED_LANGUAGES:
            # English is the source text itself: the texts of any .po, with their msgid as the translation
            po_language = "ca" if language == "en" else language

            for entry in self._read_po_entries(os.path.join(BASE_PATH, "po", f"{po_language}.po")):
                sources, msgid, msgstr = entry

                if language == "en":
                    # Shown as written in the code, or as po/en.po adapts it
                    msgstr = english.get(msgid, msgid)

                if "Nicotine" not in msgstr:
                    continue

                if sources and not any(os.path.exists(os.path.join(BASE_PATH, source)) for source in sources):
                    continue

                if "Nicotine" in msgid and all(source.startswith(allowed_sources) for source in sources):
                    continue

                offending.append((language, sources, msgstr))

        self.assertFalse(offending, offending)

    def test_no_nicotine_name_in_code(self):
        """Texts that aren't translated, written straight in the code (.py) or in the windows (.ui), never say
        Nicotine either. Comments and docstrings don't count. Allowed: the credits and the licence, bringing your
        data over from Nicotine+, and internal names nobody sees."""

        import ast
        from xml.etree import ElementTree

        allowed_files = {
            "pynicotine/__init__.py",                  # copyright lines (credits)
            "pynicotine/gtkgui/sdimportdialog.py",     # "Bring Your Data" from Nicotine+
            "pynicotine/gtkgui/sdwizard.py",           # "Coming from Nicotine+?"
            "pynicotine/sdimport.py",                  # finds Nicotine+ on the computer
            "pynicotine/gtkgui/widgets/theme.py",      # internal icon theme name
            "pynicotine/gtkgui/widgets/trayicon.py"    # internal Windows class name
        }
        # In these files only the translated texts may name Nicotine+ (About: credits and Original project;
        # test_no_nicotine_name_in_translations checks those). A text written straight in the code, such as the version
        # line "0.1.0b1 · Nicotine+ 3.4.0" of Settings › Updates, is shown as is and is caught.
        gettext_only_files = {
            "pynicotine/gtkgui/sdsettings.py",
            "pynicotine/gtkgui/sdchrome.py"  # "Another program (such as SoulseekQt or Nicotine+)..."
        }
        offending = []

        for folder_path, _folders, file_names in os.walk(os.path.join(BASE_PATH, "pynicotine")):
            for file_name in file_names:
                file_path = os.path.join(folder_path, file_name)
                relative_path = os.path.relpath(file_path, BASE_PATH).replace(os.sep, "/")

                if relative_path.startswith("pynicotine/tests/") or relative_path in allowed_files:
                    continue

                if file_name.endswith(".py"):
                    with open(file_path, encoding="utf-8") as file_handle:
                        tree = ast.parse(file_handle.read())

                    docstrings = set()
                    translated = set()

                    if relative_path in gettext_only_files:
                        for node in ast.walk(tree):
                            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_":
                                translated.update(id(child) for child in ast.walk(node))

                            elif isinstance(node, ast.Dict):
                                # Keys of a table by English text (icons of the rows), not shown
                                translated.update(id(key) for key in node.keys if key is not None)

                    for node in ast.walk(tree):
                        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                                and node.body and isinstance(node.body[0], ast.Expr)
                                and isinstance(node.body[0].value, ast.Constant)):
                            docstrings.add(id(node.body[0].value))

                    for node in ast.walk(tree):
                        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                                and "Nicotine" in node.value and id(node) not in docstrings
                                and id(node) not in translated):
                            offending.append((relative_path, node.lineno, node.value))

                elif file_name.endswith(".ui"):
                    # The XML parser leaves out comments (the licence header)
                    for element in ElementTree.parse(file_path).iter():
                        texts = [element.text or "", *element.attrib.values()]

                        if any("Nicotine" in text for text in texts):
                            offending.append((relative_path, element.tag, " ".join(texts).strip()))

        self.assertFalse(offending, offending)

    def test_no_old_name(self):
        """The program is called Digsikah. The old name, Souldigger, is never shown: not in any language we offer,
        not in a text written straight in the code or in the windows, not in the installer. Only the code that
        brings the old data folder over knows it (config.py)."""

        import ast
        from xml.etree import ElementTree
        from pynicotine.i18n import OFFERED_LANGUAGES

        old_name = re.compile(r"souldigger", re.IGNORECASE)
        offending = []

        english = {msgid: msgstr for _sources, msgid, msgstr in self._read_po_entries(
            os.path.join(BASE_PATH, "po", "en.po")) if msgstr}

        for language, _name in OFFERED_LANGUAGES:
            po_language = "ca" if language == "en" else language

            for sources, msgid, msgstr in self._read_po_entries(os.path.join(BASE_PATH, "po", f"{po_language}.po")):
                if language == "en":
                    msgstr = english.get(msgid, msgid)

                if old_name.search(msgstr):
                    offending.append((language, sources, msgstr))

        for folder_path, _folders, file_names in os.walk(os.path.join(BASE_PATH, "pynicotine")):
            for file_name in file_names:
                file_path = os.path.join(folder_path, file_name)
                relative_path = os.path.relpath(file_path, BASE_PATH).replace(os.sep, "/")

                if relative_path.startswith("pynicotine/tests/") or relative_path == "pynicotine/config.py":
                    continue

                if file_name.endswith(".py"):
                    with open(file_path, encoding="utf-8") as file_handle:
                        tree = ast.parse(file_handle.read())

                    for node in ast.walk(tree):
                        # Lower case "souldigger" is an internal name (settings section, events): not shown
                        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                                and "Souldigger" in node.value):
                            offending.append((relative_path, node.lineno, node.value))

                elif file_name.endswith(".ui"):
                    for element in ElementTree.parse(file_path).iter():
                        if any(old_name.search(text) for text in [element.text or "", *element.attrib.values()]):
                            offending.append((relative_path, element.tag))

        for relative_path in ("build-aux/windows/digsikah.iss", "build-aux/windows/setup.py",
                              ".github/workflows/digsikah-windows.yml"):
            with open(os.path.join(BASE_PATH, relative_path), encoding="utf-8") as file_handle:
                for line_number, line in enumerate(file_handle, start=1):
                    if old_name.search(line):
                        offending.append((relative_path, line_number, line.strip()))

        self.assertFalse(offending, offending)

    def test_installer_languages(self):
        """The installer says its own texts in each language it offers, and deletes the backups folder whatever
        language it was named in."""

        with open(os.path.join(BASE_PATH, "build-aux", "windows", "digsikah.iss"), encoding="utf-8-sig") as file_handle:
            script = file_handle.read()

        languages = re.findall(r'^Name: "(\w+)"; MessagesFile:', script, re.MULTILINE)
        texts = dict.fromkeys(languages)

        for language in languages:
            texts[language] = set(re.findall(rf"^{language}\.(\w+)=\S", script, re.MULTILINE))

        self.assertTrue(texts["english"])

        for language in languages:
            self.assertEqual(texts[language], texts["english"], language)

        folder_names = {"Backups"}

        for po_language in ("ca", "es_ES", "fr", "de", "it", "eu"):
            folder_names |= {entry["msgstr"] for entry in self._read_po_texts(
                os.path.join(BASE_PATH, "po", f"{po_language}.po")) if entry["msgid"] == "Backups"}

        for name in folder_names:
            self.assertIn(f"DelTree(Folder + '\\{name}', True, True, True);", script)

    def test_same_thing_same_name(self):
        """Each action and each thing has one name in the whole program. These words are the other names they once
        had: the message says which one to use instead."""

        words = {
            "ca": (
                (r"\b[Bb]uscant\b|\bBusca\b (?!coses)|\b[Bb]uscar\b", "Cerca"), (r"[Rr]establ", "Restaura"),
                (r"[Ss]uprimei", "Esborra"), (r"^Oblida", "Esborra, Neteja"),
                (r"[Ee]n línia|[Ff]ora de línia", "Connectat"),
                (r"[Tt]orn\w+ a escanejar", "Reescaneja"), (r"[Uu]neix-te", "Entra"),
                (r"\b[Cc]onnectors?\b", "complement"),
                (r"Cancel·la(t|da)", "Aturada"), (r"^(Mostra|Mira) (el|les) .*(perfil|carpetes) de %s", "Obre"),
                (r"^Porta(-ho|-les| les| dades)\b|'ha portat res", "Importa"),
                (r"^Barreja\b", "Aleatori"), (r"[Ee]limina", "Esborra"), (r"\b[Aa]pag", "Desactiva")
            ),
            "es": (
                (r"[Rr]e+stable[cz]", "Restaurar"), (r"^Olvidar", "Limpiar"),
                (r"[Ee]n línea|[Ff]uera de línea", "Conectado"),
                (r"[Vv]olver a escanear", "Reescanear"), (r"[Uu]nirse|[Úú]nete|[Aa]bandonar", "Entrar, Salir"),
                (r"\b[Pp]lugins?\b", "complemento"), (r"[Ii]nterrumpi", "Detener"), (r"[Rr]enombrar", "Cambiar nombre"),
                (r"\b[Tt]raer(l[oa]s)?\b|[Tt]raído", "Importar"),
                (r"^Mezclar\b", "Aleatorio"), (r"[Ee]limina", "Borrar"), (r"^Parar\b", "Detener"),
                (r"(?<![Aa] )\b[Pp]etici", "solicitud")
            ),
            "fr": (
                (r"\b([Tt]u|[Tt]on|[Tt]es|[Tt]oi)\b", "vous"), (r"^Oublier", "Effacer"), (r"^Enlever", "Retirer"),
                (r"[Cc]réneau", "place d'envoi"), (r"[Tt]aux d'encodage", "débit"), (r"^Abandonner", "Arrêter"),
                (r"\w\(e\)", "words for everyone"), (r"’", "a straight apostrophe"),
                (r"[ \u00a0]([:;?!](\s|$)|»)|«(?!\u202f)", "a narrow space, U+202F, inside « » and before : ; ? !")
            ),
            "de": (
                (r"\b[Pp]lugins?\b", "Erweiterung"), (r"\b[Ss]cannen\b", "einlesen"), (r"[Cc]hat-Räume", "Chaträume"),
                (r"(aus|ein)klappen", "auf-, zuklappen"), (r"\bPlatten?\b,? ", "Album"), (r"vergessen$", "leeren"),
                (r"^Übernehmen|Daten.* übernehmen", "importieren"),
                (r"\bNutzer", "Benutzer")
            ),
            "it": (
                (r"\b[Pp]lugin\b", "componente aggiuntivo"), (r"^_?Rimuovi", "Togli"), (r"^Cancell", "Elimina"),
                (r"^Dimentica", "Pulisci"), (r"[Oo]ffline|[Ii]n linea", "disconnesso"), (r"[Aa]bbandona", "Esci"),
                (r"^Porta (\(|i |dati )|^Portali|stato portato", "Importa"),
                (r"[Cc]ancellat|cancellare", "Elimina"), (r"copia di sicurezza", "backup"), (r"[“”]", "« »")
            ),
            "eu": (
                (r"\b[Pp]lugin", "gehigarri"), (r"^Ahaztu", "Garbitu"), (r"bertan behera", "eten"),
                (r"rreproduzigailu", "erreproduzitzaile"), (r"[“”]", "« »")
            )
        }
        keywords = re.compile(r"^[^.…:]+(, [^.…:]+){2,}$")   # What you can type to find a row of Settings
        offending = []

        for language, rules in words.items():
            po_language = "es_ES" if language == "es" else language

            for entry in self._read_po_texts(os.path.join(BASE_PATH, "po", f"{po_language}.po")):
                if entry.get("fuzzy") or not entry["msgid"]:
                    continue

                if entry["sources"] and not any(
                        os.path.exists(os.path.join(BASE_PATH, source)) for source in entry["sources"]):
                    continue

                # Real drives, and shops and markets of records
                if re.search(r"second-hand|record shops|\bdisk\b", entry["msgid"]) or keywords.match(entry["msgid"]):
                    continue

                for key, text in entry.items():
                    if not key.startswith("msgstr"):
                        continue

                    offending += [(language, text, f"use: {name}") for old, name in rules if re.search(old, text)]

        self.assertFalse(offending, offending)

    def test_settings_explain_little(self):
        """An option only has a text under it if its title doesn't say it all, and it's short, as in Windows 11 and
        PowerToys: in Settings almost everything had one, with a second sentence to convince or reassure."""

        import ast

        def get_texts(node):
            return [call.args[0].value for call in ast.walk(node)
                    if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_"
                    and isinstance(call.args[0], ast.Constant)]

        with open(os.path.join(BASE_PATH, "pynicotine", "gtkgui", "sdsettings.py"), encoding="utf-8") as file_handle:
            rows = [node for node in ast.walk(ast.parse(file_handle.read()))
                    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Row"]

        catalan = {entry["msgid"]: entry.get("msgstr", "")
                   for entry in self._read_po_texts(os.path.join(BASE_PATH, "po", "ca.po"))}
        described = [texts[0] for texts in (get_texts(row.args[2]) for row in rows if len(row.args) > 2) if texts]
        self.assertGreater(len(rows), 100)
        self.assertLess(len(described) / len(rows), 0.7, "too many options with a text under their title")

        # The license has to say what it says
        too_long = [text for text in (catalan.get(msgid, msgid) for msgid in described)
                    if len(text) > 105 and "Nicotine+" not in text]
        self.assertFalse(too_long, too_long)

        # What it doesn't do, to reassure
        reassuring = [text for text in (catalan.get(msgid, msgid) for msgid in described)
                      if re.search(r"pel seu compte|ningú més no? ho|perquè l'entengui tothom|El so no canvia", text)]
        self.assertFalse(reassuring, reassuring)

    def test_english_sentence_case(self):
        """English is written as Windows 11 writes it, with sentence-style capitalization: Add folder, not Add
        Folder. A text in title case has to be either rewritten in the code (our own texts) or adapted in po/en.po
        (texts inherited from Nicotine+)."""

        english = {}

        for entry in self._read_po_texts(os.path.join(BASE_PATH, "po", "en.po")):
            if entry.get("fuzzy"):
                continue

            for key, value in entry.items():
                if key.startswith("msgstr") and value:
                    english[entry["msgid_plural"] if key == "msgstr[1]" else entry["msgid"]] = value

        offending = []

        for entry in self._read_po_texts(os.path.join(BASE_PATH, "po", "nicotine.pot")):
            if entry["sources"] <= {"pynicotine/networkfilter.py"}:
                # Country names
                continue

            for key in ("msgid", "msgid_plural"):
                text = entry.get(key)

                if not text:
                    continue

                shown = english.get(text, text)

                if self._is_title_case(shown):
                    offending.append(shown)

        # The template lags behind the code: what isn't in it yet
        for text, source in self._read_code_texts().items():
            # Neither the countries nor the words that find an option in Settings
            if (not source.endswith(("/networkfilter.py", "/sdsettingskeywords.py"))
                    and self._is_title_case(english.get(text, text))):
                offending.append(text)

        self.assertFalse(offending, offending)

    # Words that keep their capital letter inside a text: names, and the main sections of Digsikah
    KEEP_CAPITALIZED = {
        "Digsikah", "Soulseek", "Soulseek's", "SoulseekQt", "Nicotine", "Nicotine+", "GitHub", "Windows",
        "Mac", "Linux", "Apple", "Microsoft", "Google", "Drive", "OneDrive", "Dropbox", "Discogs", "Bandcamp",
        "Sponsors", "English", "I", "I'll", "Wi", "Fi", "Ctrl", "Alt", "Shift", "Enter", "Esc", "Up", "Left",
        "Right", "Down", "Search", "Transfers", "Downloads", "Uploads", "Chat", "Browse", "Users", "Wishes",
        "Settings", "Help", "Discover", "Statistics", "Activity", "Debug", "Audioscrobbler", "Jan", "Feb", "Mar",
        "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat",
        "Sun", "January", "February", "March", "April", "June", "July", "August", "September", "October",
        "November", "December", "Vorbis", "Picard", "Opus", "Ogg"
    }

    # Texts that name a section, or a program, on purpose: "In Shared folders", "open Access requests"
    ALLOWED_TITLE_TEXTS = {"In Shared folders", "%s · open Access requests", "Click to see why, in Shared folders",
                           "Show in File Explorer", "Show in Shared folders", "%s · open Shared folders",
                           "Manage the files in Shared folders", "Move to About me", "Google Images",
                           "FLAC Detective", "Fakin' The Funk?", "Next tab: searches, people in Social, conversations",
                           "Already installed in Python on this computer"}

    @classmethod
    def _is_title_case(cls, text):
        """A short label (no full sentence) with an inner word in capitals that isn't a name. Each part
        after ":", "·", "›" or "→" starts again, and quoted names (“Likes”) don't count."""

        if (text in cls.ALLOWED_TITLE_TEXTS or text.startswith("[Debug]") or "I/O" in text
                or re.search(r"[.!?]\s|[.!]$", text.replace("…", ""))):
            return False

        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’+.]*", text)

        if len(words) < 2 or len(words) > 10:
            return False

        for part in re.split(r"[:·›→]|“[^”]*”", text):
            for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9'’+.]*", part)[1:]:
                core = word.strip("'’.+")

                if not core[:1].isupper() or core in cls.KEEP_CAPITALIZED or ".fm" in core:
                    continue

                if len(core) > 1 and (core.isupper() or any(letter.isupper() or letter.isdigit()
                                                            for letter in core[1:])):
                    # FLAC, MP3, F1, UPnP, McDonald…
                    continue

                return True

        return False

    @staticmethod
    def _read_po_texts(po_path):
        """Each entry of a .po file as {"sources", "msgid", "msgid_plural", "msgstr", "msgstr[0]"…},
        without obsolete ones."""

        import ast

        entries = []
        entry = {"sources": set()}
        current = None

        with open(po_path, encoding="utf-8") as file_handle:
            for line in (*file_handle, ""):
                line = line.strip()

                if not line:
                    if "msgid" in entry:
                        entries.append(entry)

                    entry = {"sources": set()}
                    current = None

                elif line.startswith("#:"):
                    entry["sources"].update(reference.rpartition(":")[0] for reference in line[2:].split())

                elif line.startswith("#,"):
                    # A fuzzy entry isn't used by msgfmt: the program shows the msgid
                    entry["fuzzy"] = "fuzzy" in line

                elif line.startswith("#"):
                    continue

                elif line.startswith(("msgid", "msgstr")):
                    current, _separator, text = line.partition(" ")
                    entry[current] = ast.literal_eval(text)

                elif line.startswith('"') and current:
                    entry[current] += ast.literal_eval(line)

        return entries

    @staticmethod
    def _read_po_entries(po_path):
        """(sources, msgid, msgstr) of each entry of a .po file, without obsolete ones. Plural forms
        are joined."""

        entries = []
        sources = []
        texts = {"msgid": [], "msgstr": []}
        current = None

        def add_entry():
            if texts["msgid"] or texts["msgstr"]:
                entries.append((sources[:], "".join(texts["msgid"]), "".join(texts["msgstr"])))

            sources.clear()
            texts["msgid"].clear()
            texts["msgstr"].clear()

        with open(po_path, encoding="utf-8") as file_handle:
            for line in file_handle:
                line = line.strip()

                if not line:
                    add_entry()
                    current = None

                elif line.startswith("#:"):
                    sources.extend(reference.rpartition(":")[0] for reference in line[2:].split())

                elif line.startswith("#"):
                    continue

                elif line.startswith(("msgid", "msgstr")):
                    keyword, _separator, text = line.partition(" ")
                    current = "msgstr" if keyword.startswith("msgstr") else "msgid"
                    texts[current].append(text.strip('"'))

                elif line.startswith('"') and current:
                    texts[current].append(line.strip('"'))

        add_entry()
        return entries
