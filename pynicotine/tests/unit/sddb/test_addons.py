# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Add-ons: only ours, installed from GitHub or from a file."""

import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

from unittest import TestCase
from unittest.mock import patch

import pynicotine
from pynicotine import sdaddons
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events

MODULE_NAME = "sd_test_addon_module"


def make_addon_zip(file_path, version=None, python=None, addon_id="flac_detective", extra_files=None):

    info = {"id": addon_id, "version": version or pynicotine.__version__,
            "python": python or sdaddons.python_version(), "platform": sys.platform}

    with zipfile.ZipFile(file_path, "w") as zip_file:
        zip_file.writestr("addon.json", json.dumps(info))
        zip_file.writestr(f"site-packages/{MODULE_NAME}/__init__.py", "ANSWER = 42\n")
        zip_file.writestr("bin/libtest.dll", b"MZ")

        for name, data in (extra_files or {}).items():
            zip_file.writestr(name, data)


class AddonsTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={"addons"})
        config.load_config(isolated_mode=True)
        events.emit("start")
        self.zip_path = os.path.join(self.temp_path, "addon.zip")
        self.saved_path = list(sys.path)
        self.saved_env_path = os.environ.get("PATH", "")

    def tearDown(self):

        core.quit()
        sys.path[:] = self.saved_path
        os.environ["PATH"] = self.saved_env_path
        sys.modules.pop(MODULE_NAME, None)
        shutil.rmtree(self.temp_path)

    def test_only_our_addons(self):
        self.assertEqual(list(sdaddons.ADDONS), ["flac_detective"])

    def test_download_url_is_the_release_of_the_same_version(self):

        url = sdaddons.ADDONS["flac_detective"].get_download_url("0.2.0")
        self.assertEqual(url, "https://github.com/digsikah/digsikah/releases/download/v0.2.0/"
                              "Digsikah-FLAC-Detective-0.2.0-x86_64.zip")

    def test_build_script_makes_the_file_the_program_downloads(self):

        script_path = os.path.join(os.path.dirname(pynicotine.__file__), "..", "build-aux", "windows", "addon.py")

        with open(script_path, encoding="utf-8") as script_file:
            self.assertIn(f'ASSET_NAME = "{sdaddons.ADDONS["flac_detective"].asset_name}"', script_file.read())

    def test_install_from_file_and_use_it(self):

        make_addon_zip(self.zip_path)
        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_NOT_INSTALLED)

        self.assertEqual(core.addons.install_from_file(self.zip_path), "flac_detective")
        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_INSTALLED)

        module = __import__(MODULE_NAME)
        self.assertEqual(module.ANSWER, 42)

        bin_path = os.path.join(core.addons.get_addon_path("flac_detective"), "bin")
        self.assertIn(bin_path, os.environ["PATH"].split(os.pathsep))

    def test_the_zip_from_github_actions_works_too(self):
        """Actions wraps the add-on's zip in another zip."""

        inner = io.BytesIO()
        make_addon_zip(inner)

        with zipfile.ZipFile(self.zip_path, "w") as zip_file:
            zip_file.writestr("Digsikah-FLAC-Detective-0.1.0b1-x86_64.zip", inner.getvalue())

        core.addons.install_from_file(self.zip_path)
        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_INSTALLED)

    def test_rejects_what_is_not_ours(self):

        cases = (
            {"addon_id": "anti_shout"},
            {"python": "2.7"},
            {"extra_files": {"../outside.py": "x"}},
            {"extra_files": {"/absolute.py": "x"}},
        )

        for case in cases:
            make_addon_zip(self.zip_path, **case)

            with self.assertRaises(sdaddons.AddonError, msg=case):
                core.addons.install_from_file(self.zip_path)

        with open(self.zip_path, "wb") as file_handle:
            file_handle.write(b"not a zip")

        with self.assertRaises(sdaddons.AddonError):
            core.addons.install_from_file(self.zip_path)

        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_NOT_INSTALLED)
        self.assertFalse(os.path.exists(os.path.join(self.temp_path, "data", "outside.py")))

    def test_made_for_another_version_is_downloaded_again_on_start(self):

        make_addon_zip(self.zip_path, version="0.0.1")
        core.addons.install_from_file(self.zip_path)
        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_OUTDATED)

        downloads = []

        with patch.object(sdaddons.Addons, "download", lambda _self, addon_id, url=None: downloads.append(addon_id)):
            core.addons._start()  # pylint: disable=protected-access

        self.assertEqual(downloads, ["flac_detective"])

    def test_download_installs_it(self):

        make_addon_zip(self.zip_path)
        url = "file://" + self.zip_path.replace(os.sep, "/")
        core.addons._working.add("flac_detective")  # pylint: disable=protected-access

        invoked = []

        with patch.object(type(events), "invoke_main_thread",
                          lambda _self, callback, *args: invoked.append((callback, args))):
            core.addons._download("flac_detective", url)  # pylint: disable=protected-access

        callback, args = invoked[0]
        callback(*args)

        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_INSTALLED)
        self.assertIsNone(core.addons.get_last_error("flac_detective"))

    def test_failed_download_says_why(self):

        core.addons._working.add("flac_detective")  # pylint: disable=protected-access
        core.addons._downloaded("flac_detective", None, "No connection")  # pylint: disable=protected-access

        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_NOT_INSTALLED)
        self.assertEqual(core.addons.get_last_error("flac_detective"), "No connection")

    def test_remove(self):

        make_addon_zip(self.zip_path)
        core.addons.install_from_file(self.zip_path)
        core.addons.remove("flac_detective")

        self.assertEqual(core.addons.get_state("flac_detective"), sdaddons.STATE_NOT_INSTALLED)
        self.assertFalse(os.path.exists(core.addons.get_addon_path("flac_detective")))

    def test_leftovers_are_cleaned_on_start(self):

        leftover_path = os.path.join(core.addons.folder_path, "flac_detective.old")
        os.makedirs(leftover_path)
        core.addons._start()  # pylint: disable=protected-access

        self.assertFalse(os.path.exists(leftover_path))


class NoNicotinePluginsTest(TestCase):

    def test_only_the_chat_commands_are_loaded(self):
        """None of the plugins of Nicotine+, even if the old configuration had them on."""

        temp_path = tempfile.mkdtemp()

        try:
            config.set_data_folder(os.path.join(temp_path, "data"))
            config.set_config_file(os.path.join(temp_path, "data", "config"))
            core.init_components(enabled_components={"pluginhandler", "chatrooms", "privatechat", "users", "buddies"})
            config.load_config(isolated_mode=True)
            config.sections["plugins"]["enable"] = True
            config.sections["plugins"]["enabled"] = ["anti_shout", "spamfilter", "multipaste"]
            events.emit("start")

            self.assertEqual(list(core.pluginhandler.loaded_plugins), ["core_commands"])
            self.assertNotIn("plugin", core.pluginhandler.loaded_plugins["core_commands"].commands)
            self.assertNotIn("plugins", core.pluginhandler.loaded_plugins["core_commands"].commands)

        finally:
            core.quit()
            shutil.rmtree(temp_path)


class AddonHashTest(TestCase):
    """Only the add-on made with the same build is installed."""

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        self.zip_path = os.path.join(self.temp_path, "addon.zip")
        self.saved_path = list(sys.path)
        make_addon_zip(self.zip_path)

        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))
        core.init_components(enabled_components={"addons"})
        config.load_config(isolated_mode=True)

    def tearDown(self):

        core.quit()
        sys.path[:] = self.saved_path
        sys.modules.pop(MODULE_NAME, None)
        shutil.rmtree(self.temp_path)

    def _write_hashes(self, hashes):

        with open(os.path.join(self.temp_path, sdaddons.HASHES_FILE_NAME), "w", encoding="utf-8") as hashes_file:
            json.dump(hashes, hashes_file)

    def _get_zip_hash(self):

        import hashlib  # pylint: disable=import-outside-toplevel

        with open(self.zip_path, "rb") as zip_file:
            return hashlib.sha256(zip_file.read()).hexdigest()

    def test_the_same_zip_is_installed(self):

        self._write_hashes({"flac_detective": self._get_zip_hash().upper()})
        addons = sdaddons.Addons(os.path.join(self.temp_path, "addons"), hashes_folder_path=self.temp_path)
        self.assertEqual(addons.install_from_file(self.zip_path), "flac_detective")

    def test_a_changed_zip_is_refused(self):

        self._write_hashes({"flac_detective": "0" * 64})
        addons = sdaddons.Addons(os.path.join(self.temp_path, "addons"), hashes_folder_path=self.temp_path)

        with self.assertRaises(sdaddons.AddonError):
            addons.install_from_file(self.zip_path)

        self.assertFalse(os.path.exists(addons.get_addon_path("flac_detective")))

    def test_inside_the_zip_of_github_actions_the_inner_zip_counts(self):

        self._write_hashes({"flac_detective": self._get_zip_hash()})
        outer_path = os.path.join(self.temp_path, "artifact.zip")

        with zipfile.ZipFile(outer_path, "w") as outer_zip:
            outer_zip.write(self.zip_path, "Digsikah-FLAC-Detective.zip")

        addons = sdaddons.Addons(os.path.join(self.temp_path, "addons"), hashes_folder_path=self.temp_path)
        self.assertEqual(addons.install_from_file(outer_path), "flac_detective")

    def test_without_the_file_of_hashes_nothing_is_checked(self):
        """Running from the source code: there's no build, so there's nothing to compare with."""

        self.assertEqual(sdaddons.get_expected_hashes(), {})
        self.assertEqual(sdaddons.get_expected_hashes(self.temp_path), {})

    def test_installed_program_without_hashes_refuses(self):
        """The installed program never installs a zip it can't compare."""

        addons = sdaddons.Addons(os.path.join(self.temp_path, "addons"), hashes_folder_path=self.temp_path)
        sys.frozen = True

        try:
            with self.assertRaises(sdaddons.AddonError):
                addons.install_from_file(self.zip_path)

            self._write_hashes({"another_addon": "0" * 64})

            with self.assertRaises(sdaddons.AddonError):
                addons.install_from_file(self.zip_path)

        finally:
            del sys.frozen

        self.assertFalse(os.path.exists(addons.get_addon_path("flac_detective")))

    def test_the_build_writes_the_hash_beside_the_program(self):

        build_script = os.path.join(os.path.dirname(pynicotine.__file__), "..", "build-aux", "windows", "addon.py")

        with open(build_script, encoding="utf-8") as script_file:
            self.assertIn(f'"{sdaddons.HASHES_FILE_NAME}"', script_file.read())

    def test_the_program_has_what_the_addon_needs(self):
        """scipy imports pydoc: without it in the frozen program, no FLAC was checked and nothing said so."""

        setup_path = os.path.join(os.path.dirname(pynicotine.__file__), "..", "build-aux", "windows", "setup.py")

        with open(setup_path, encoding="utf-8") as setup_file:
            excluded = setup_file.read().partition("EXCLUDED_MODULES = ")[2].partition("]\n")[0]

        self.assertIn('"tkinter"', excluded)
        self.assertNotIn('"pydoc"', excluded)
