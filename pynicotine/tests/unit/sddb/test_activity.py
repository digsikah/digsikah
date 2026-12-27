# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The activity center, the bell."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdactivity import is_kind_enabled
from pynicotine.slskmessages import MessageUser


class ActivityTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={"souldigger", "activity", "users", "notifications"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def test_messages_while_away_are_one_item_per_person(self):

        for _number in range(3):
            core.activity._message_user(  # pylint: disable=protected-access
                MessageUser(username="vinil_bcn", message="hola", is_new_message=False, timestamp=100))

        # A message that arrives while connected doesn't go to the bell
        core.activity._message_user(  # pylint: disable=protected-access
            MessageUser(username="pere.k", message="ei", is_new_message=True))

        items = core.activity.get_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["data"]["count"], 3)
        self.assertEqual(core.activity.count_new(), 1)

        core.activity.mark_all_seen()
        self.assertEqual(core.activity.count_new(), 0)

    def test_old_lines_get_the_artist_from_the_history(self):

        folder_path = os.path.join(self.temp_path, "2013 - Primeres")
        core.souldigger.db.add_transfer(
            "down", "vinil_bcn", "music\\Maldonados\\2013 - Primeres\\01.mp3", "done",
            local_path=os.path.join(folder_path, "01.mp3"))

        core.activity.add("done", folder="2013 - Primeres", path=folder_path)
        core.activity.add("done", folder="Unknown", path=os.path.join(self.temp_path, "Unknown"))
        core.activity.add("done", folder="Without a path", path="")

        self.assertEqual({item["data"].get("title") for item in core.activity.get_items()},
                         {"Maldonados — Primeres", "Unknown", None})

    def test_leecher_once_a_day(self):

        core.activity.leecher_blocked("xavi_lp", 3, 10)
        core.activity.leecher_blocked("xavi_lp", 3, 10)
        self.assertEqual([item["kind"] for item in core.activity.get_items()], ["leech"])

    def _get_seen(self):
        return {item["data"]["title"]: item["seen"] for item in core.activity.get_items()}

    def test_opening_one_puts_out_only_its_dot(self):

        first_id = core.activity.add("done", title="Blue Lines")
        core.activity.add("done", title="Mezzanine")
        self.assertEqual(core.activity.count_new(), 2)

        core.activity.mark_seen([first_id])
        self.assertEqual(core.activity.count_new(), 1)
        self.assertEqual(self._get_seen(), {"Blue Lines": True, "Mezzanine": False})

    def test_opening_the_bell_puts_out_its_dot_but_reads_nothing(self):

        core.activity.add("done", title="Blue Lines")
        core.activity.mark_noticed()
        self.assertEqual(core.activity.count_new(), 0)
        self.assertEqual(self._get_seen(), {"Blue Lines": False})

        # Only what comes later lights it again, and it's still so after a restart
        core.activity.add("done", title="Mezzanine")
        self.assertEqual(core.activity.count_new(), 1)
        core.activity.mark_noticed()

        core.souldigger.db.close()
        core.souldigger.db.open()
        self.assertEqual(core.activity.count_new(), 0)
        self.assertEqual(self._get_seen(), {"Blue Lines": False, "Mezzanine": False})

        core.activity.mark_all_seen()
        self.assertEqual(self._get_seen(), {"Blue Lines": True, "Mezzanine": True})

    def test_a_line_that_grows_lights_the_bell_again(self):

        item_id = core.activity.add("pm", user="vinil_bcn", count=1)
        core.activity.mark_noticed()
        core.activity.update(item_id, "pm", user="vinil_bcn", count=2)
        self.assertEqual(core.activity.count_new(), 1)

    def test_denied_uploads_do_not_light_the_bell(self):

        core.activity.leecher_blocked("xavi_lp", 3, 10)
        self.assertEqual(core.activity.count_new(), 0)
        self.assertEqual([item["seen"] for item in core.activity.get_items()], [False])

    def test_leecher_notices_come_together(self):
        """Notification grouping: the first one at once, the next ones in one notice."""

        shown = []

        def on_notification(message, title=None, target=None, **_kwargs):
            shown.append((message, title, target))

        events.connect("show-notification", on_notification)
        config.sections["notifications"]["sd_kinds"] = {"leech": True}

        try:
            for username in ("nuttydreadben", "rdrivel", "jenilamonda", "razvanpopa"):
                core.activity.leecher_blocked(username, 0, 10)

            self.assertEqual(len(shown), 1)
            self.assertEqual(shown[0][2], "person:nuttydreadben")

            core.activity._show_held_leechers()  # pylint: disable=protected-access
            self.assertEqual(len(shown), 2)
            self.assertIn("3", shown[1][0])
            self.assertEqual(shown[1][2], "activity:")

            # The bell still keeps each one
            self.assertEqual(len(core.activity.get_items()), 4)

        finally:
            events.disconnect("show-notification", on_notification)

    def test_default_kinds(self):

        self.assertTrue(is_kind_enabled("request"))
        self.assertFalse(is_kind_enabled("leech"))

        config.sections["notifications"]["sd_kinds"] = {"request": False}
        self.assertFalse(is_kind_enabled("request"))

    def test_full_disk(self):

        notices = []
        events.connect("show-notification", lambda text, title=None, target=None, **_: notices.append((title, target)))
        events.emit("souldigger-folder-error", "D:\\Music", True)

        item = core.activity.get_items()[0]
        self.assertEqual((item["kind"], item["data"]), ("disk", {"path": "D:\\Music", "is_full": True}))
        self.assertEqual(notices, [("There's no space left on the disk", "downloads:")])

        config.sections["notifications"]["sd_dnd"] = True
        self.addCleanup(config.sections["notifications"].__setitem__, "sd_dnd", False)
        events.emit("souldigger-folder-error", "D:\\Music", False)

        # It waits in the bell
        self.assertEqual((len(core.activity.get_items()), len(notices)), (2, 1))

    def test_wish_is_told_once(self):
        """"Wish downloaded" already says that its folder is here."""

        events.emit("folder-download-finished", "folder", 9, True, "Artist — Album", True)
        self.assertEqual(core.activity.get_items(), [])

        events.emit("folder-download-finished", "folder", 9, True, "Artist — Album", False)
        self.assertEqual([item["kind"] for item in core.activity.get_items()], ["done"])
