# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger: the legal notices stay where the GPL asks for them (D-573) and our files say who made them
(D-574). From the legal audit, documentacio/legal/1-llicencies.md."""

import ast
import os
import subprocess

from unittest import TestCase

import pynicotine

from pynicotine import sdlegal

BASE_PATH = os.path.normpath(os.path.join(os.path.dirname(pynicotine.__file__), ".."))
SETTINGS_PATH = os.path.join(BASE_PATH, "pynicotine", "gtkgui", "sdsettings.py")
UPSTREAM_REF = "origin/master"  # Nicotine+ as the fork took it


class LegalNoticesTest(TestCase):

    def test_copyright_of_every_project_it_comes_from(self):
        """The GPL keeps the copyright of each author. Removing one of these lines isn't allowed."""

        text = "\n".join(sdlegal.get_copyright_lines())

        for holder in ("Souldigger Contributors", "Nicotine+ Contributors", "Nicotine Contributors",
                       "PySoulSeek Contributors"):
            self.assertIn(holder, text)

    def test_about_shows_the_appropriate_legal_notices(self):
        """GPL sections 0 and 5d: copyright, no warranty, that it can be shared, how to read the license, and
        that it is a modified version. D-353 lets «Nicotine» appear here: this test makes sure it stays."""

        with open(SETTINGS_PATH, encoding="utf-8") as file_handle:
            source = file_handle.read()

        tree = ast.parse(source)
        strings = " ".join(node.value for node in ast.walk(tree)
                           if isinstance(node, ast.Constant) and isinstance(node.value, str))

        self.assertIn("get_copyright_lines()", source)
        self.assertIn("modified version of Nicotine+", strings)
        self.assertIn("without any warranty", strings)
        self.assertIn("share it under this license", strings)
        self.assertIn("Read the license", strings)
        self.assertIn("Third-party licenses", strings)

    def test_licenses_can_be_read_without_internet(self):

        for license_id in sdlegal.LICENSE_FILES:
            text = sdlegal.read_license(license_id)
            self.assertTrue(text, license_id)

        self.assertIn("GNU GENERAL PUBLIC LICENSE", sdlegal.read_license("GPL-3.0-or-later"))

    def test_every_third_party_license_has_its_text(self):

        for name, _purpose, license_id, copyright_text, url in sdlegal.get_third_party():
            self.assertIn(license_id, sdlegal.LICENSE_FILES, name)
            self.assertTrue(copyright_text.startswith("©"), name)
            self.assertTrue(url.startswith("https://"), name)

    def test_the_windows_build_carries_the_licenses(self):
        """D-575: setup.py copies the license texts next to Souldigger.exe, with the names sdlegal looks for."""

        with open(os.path.join(BASE_PATH, "build-aux", "windows", "setup.py"), encoding="utf-8") as file_handle:
            source = file_handle.read()

        self.assertIn("add_licenses()", source)

        for frozen_name, _source_name in sdlegal.LICENSE_FILES.values():
            self.assertTrue(frozen_name.endswith(".txt"))


class AttributionTest(TestCase):

    @staticmethod
    def _header(file_path):
        with open(file_path, encoding="utf-8", errors="replace") as file_handle:
            return "".join(file_handle.readline() for _line in range(8))

    def test_our_files_say_who_made_them(self):
        """D-574: a file Souldigger created (sd*.py, sd-*.svg) is by «Souldigger Contributors»."""

        offending = []

        for folder_path, _folders, file_names in os.walk(os.path.join(BASE_PATH, "pynicotine")):
            for file_name in file_names:
                if not (file_name.startswith("sd") and file_name.endswith(".py")) \
                        and not (file_name.startswith("sd-") and file_name.endswith(".svg")):
                    continue

                file_path = os.path.join(folder_path, file_name)
                header = self._header(file_path)

                if "Microsoft Corporation" in header:
                    # Fluent icons keep their own copyright
                    continue

                if "Souldigger Contributors" not in header:
                    offending.append(os.path.relpath(file_path, BASE_PATH))

        self.assertFalse(offending, offending)

    def test_files_we_changed_say_so(self):
        """D-574, GPL 5a: a file of Nicotine+ that Souldigger changed carries a «Souldigger Contributors» line.
        It needs the history of the repository; with a shallow copy (CI) it is skipped."""

        try:
            output = subprocess.check_output(
                ["git", "diff", "--name-only", "--diff-filter=M", UPSTREAM_REF, "HEAD"],
                cwd=BASE_PATH, stderr=subprocess.DEVNULL, text=True)

        except (OSError, subprocess.CalledProcessError):
            self.skipTest(f"{UPSTREAM_REF} isn't available")

        offending = []

        for relative_path in output.split():
            file_path = os.path.join(BASE_PATH, relative_path)

            if not os.path.isfile(file_path):
                continue

            header = self._header(file_path)

            if "SPDX-FileCopyrightText" not in header and os.path.isfile(file_path + ".license"):
                header = self._header(file_path + ".license")

            if "Souldigger Contributors" not in header:
                offending.append(relative_path)

        self.assertFalse(offending, offending)


class ThirdPartyNoticesTest(TestCase):
    """D-575: the script of the Windows build that lists the libraries, with fake pacman output."""

    @staticmethod
    def _load_script():
        import importlib.util  # pylint: disable=import-outside-toplevel

        path = os.path.join(BASE_PATH, "build-aux", "windows", "third_party_notices.py")
        spec = importlib.util.spec_from_file_location("third_party_notices", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_libraries_are_matched_to_their_packages(self):

        script = self._load_script()
        owners = script.parse_file_list(
            "mingw-w64-ucrt-x86_64-gtk4 /ucrt64/bin/libgtk-4-1.dll\n"
            "mingw-w64-ucrt-x86_64-gtk4 /ucrt64/share/gtk-4.0/emoji/de.data\n"
            "mingw-w64-ucrt-x86_64-python-gobject /ucrt64/lib/python3.12/site-packages/gi/_gi.cp312-mingw.pyd\n")

        self.assertEqual(owners, {"libgtk-4-1.dll": "mingw-w64-ucrt-x86_64-gtk4",
                                  "_gi.cp312-mingw.pyd": "mingw-w64-ucrt-x86_64-python-gobject"})

    def test_each_entry_says_license_and_source(self):

        script = self._load_script()
        info = script.parse_info(
            "Name            : mingw-w64-ucrt-x86_64-gtk4\n"
            "Version         : 4.18.6-1\n"
            "Description     : GObject-based multi-platform GUI toolkit (v4)\n"
            "URL             : https://www.gtk.org/\n"
            "Licenses        : spdx:LGPL-2.1-or-later\n"
            "Depends On      : mingw-w64-ucrt-x86_64-glib2  mingw-w64-ucrt-x86_64-pango\n"
            "                  mingw-w64-ucrt-x86_64-cairo\n")
        entry = script.format_entry("mingw-w64-ucrt-x86_64-gtk4", info, "mingw-w64-ucrt-x86_64-")

        self.assertIn("gtk4 4.18.6-1", entry)
        self.assertIn("License: spdx:LGPL-2.1-or-later", entry)
        self.assertIn("https://repo.msys2.org/mingw/sources/mingw-w64-gtk4-4.18.6-1.src.tar.zst", entry)
        self.assertIn("mingw-w64-ucrt-x86_64-cairo", info["Depends On"])

    def test_the_gtk_we_build_says_it_was_changed(self):
        """LGPL 2.1 section 2a: GTK is built again with AccessKit (D-542), and the list says so and how."""

        script = self._load_script()
        info = {"Version": "4.24.2-1", "Licenses": "spdx:LGPL-2.1-or-later", "URL": "https://www.gtk.org"}
        entry = script.format_entry("mingw-w64-ucrt-x86_64-gtk4", info, "mingw-w64-ucrt-x86_64-")

        self.assertIn("Changed:", entry)
        self.assertIn("-Daccesskit=enabled", entry)
        self.assertIn("build-gtk-accesskit.sh", entry)
        self.assertTrue(os.path.isfile(os.path.join(BASE_PATH, "build-aux", "windows", "build-gtk-accesskit.sh")))

        entry = script.format_entry("mingw-w64-ucrt-x86_64-pango", dict(info, Version="1.59.0-1"),
                                    "mingw-w64-ucrt-x86_64-")
        self.assertNotIn("Changed:", entry)

    def test_the_build_knows_its_source_code(self):
        """GPL section 6: the build points to the commit it was made from, not only to the repository."""

        script = self._load_script()
        commit = "64f6ba4" + "0" * 33
        url = script.get_source_url({"GITHUB_SERVER_URL": "https://github.com",
                                     "GITHUB_REPOSITORY": "kenjii91/nicotine-plus", "GITHUB_SHA": commit})

        self.assertEqual(url, f"https://github.com/kenjii91/nicotine-plus/tree/{commit}")
        self.assertTrue(url.startswith(pynicotine.__website_url__ + "/"))
        self.assertEqual(script.SOURCE_CODE_FILE, sdlegal.SOURCE_CODE_FILE)
        self.assertIsNone(script.get_source_url({}, run_git=lambda _arguments: ""))
        self.assertEqual(script.get_source_url({}, run_git=lambda _arguments: commit),
                         f"https://github.com/kenjii91/nicotine-plus/tree/{commit}")


class SourceCodeLinkTest(TestCase):
    """GPL section 6: Settings › About › Source code opens the commit of the build, from SOURCE-CODE.txt."""

    def test_link_goes_to_the_commit_of_the_build(self):
        import sys  # pylint: disable=import-outside-toplevel
        import tempfile  # pylint: disable=import-outside-toplevel
        from unittest import mock  # pylint: disable=import-outside-toplevel

        default_url = pynicotine.__website_url__

        with tempfile.TemporaryDirectory() as folder_path:
            licenses_path = os.path.join(folder_path, "licenses")
            os.makedirs(licenses_path)
            executable = os.path.join(folder_path, "Souldigger.exe")

            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable", executable):
                # Older build, without the file: the repository
                self.assertEqual(sdlegal.get_source_url(default_url), default_url)

                with open(os.path.join(licenses_path, sdlegal.SOURCE_CODE_FILE), "w", encoding="utf-8") as file:
                    file.write(default_url + "/tree/" + "a" * 40 + "\r\n")

                self.assertEqual(sdlegal.get_source_url(default_url), default_url + "/tree/" + "a" * 40)

                # Anything else in the file isn't followed
                with open(os.path.join(licenses_path, sdlegal.SOURCE_CODE_FILE), "w", encoding="utf-8") as file:
                    file.write("https://example.com/\n")

                self.assertEqual(sdlegal.get_source_url(default_url), default_url)

    def test_about_uses_it(self):
        with open(SETTINGS_PATH, encoding="utf-8") as file_handle:
            self.assertIn("open_uri(get_source_url(SOURCE_URL))", file_handle.read())
