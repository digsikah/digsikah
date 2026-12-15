# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Experimental features (D-460): off until turned on, and off leaves nothing behind in the config."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest import mock

from pynicotine import sdexperimental
from pynicotine.config import config
from pynicotine.core import core


class ExperimentalTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "temp_config"))
        core.init_components(enabled_components=set())

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def test_off_by_default(self):
        self.assertFalse(sdexperimental.is_enabled("anything"))
        self.assertEqual(config.sections["souldigger"]["experimental"], {})

    def test_turn_on_and_off(self):

        sdexperimental.set_enabled("palette_plus", True)
        self.assertTrue(sdexperimental.is_enabled("palette_plus"))

        sdexperimental.set_enabled("palette_plus", False)
        self.assertFalse(sdexperimental.is_enabled("palette_plus"))
        self.assertEqual(config.sections["souldigger"]["experimental"], {})

    def test_features_have_unique_ids(self):

        feature_ids = [feature_id for feature_id, _title, _description in sdexperimental.get_features()]
        self.assertEqual(len(feature_ids), len(set(feature_ids)))

    def test_mica_only_on_windows_11(self):
        """D-669: Mica (Settings › Appearance) is offered only where Windows can paint it (Windows 11 22H2,
        build 22621, or later)."""

        with mock.patch("sys.platform", "linux"):
            self.assertFalse(sdexperimental.is_mica_supported())

        with mock.patch("sys.platform", "win32"):
            with mock.patch("sys.getwindowsversion", create=True, return_value=mock.Mock(build=19045)):
                self.assertFalse(sdexperimental.is_mica_supported())

            with mock.patch("sys.getwindowsversion", create=True, return_value=mock.Mock(build=26100)):
                self.assertTrue(sdexperimental.is_mica_supported())

        self.assertFalse(config.sections["ui"]["sd_mica"])
