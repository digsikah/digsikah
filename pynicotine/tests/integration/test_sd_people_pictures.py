# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture someone sent shows in every circle of theirs, also after a restart, until they take it away."""

import os
import shutil
import tempfile

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The pictures need a display")
class PeoplePicturesTest(TestCase):

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gtk
        Gtk.init()

        from pynicotine.gtkgui import sdusers
        from pynicotine.gtkgui.widgets import sdavatar
        from pynicotine.gtkgui.widgets import sdpersonpicture

        self.pictures = sdpersonpicture
        self.create_avatar = sdavatar.PersonAvatar
        self.temp_path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.temp_path)
        self.addCleanup(self.restart)
        self.restart()

        for patcher in (
            patch.object(sdusers, "get_ban_tooltip", return_value=None),
            patch.object(sdpersonpicture, "core", SimpleNamespace(buddies=None)),
            patch.object(sdpersonpicture.config, "data_folder_path", self.temp_path),
            patch.dict(sdpersonpicture.config.sections, {"server": {"userlist": [["laia"]]}})
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def restart(self):
        self.pictures._PICTURES.clear()  # pylint: disable=protected-access
        self.pictures._TEXTURES.clear()  # pylint: disable=protected-access

    @staticmethod
    def create_picture(width, height, colour=0x336699ff):

        from gi.repository import GdkPixbuf

        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
        pixbuf.fill(colour)
        return pixbuf.save_to_bufferv("png", [], [])[1]

    @staticmethod
    def shows_picture(avatar):
        return avatar.picture is not None and avatar.picture.get_visible() and avatar.label.get_opacity() == 0

    def test_from_coming_to_going(self):

        avatar, other = self.create_avatar("laia", size="small"), self.create_avatar("pol", size="small")
        self.assertFalse(self.shows_picture(avatar))

        self.pictures.keep_picture("laia", self.create_picture(300, 200))
        self.assertTrue(self.shows_picture(avatar))
        self.assertFalse(self.shows_picture(other))

        # A row used again for someone else
        avatar.set_username("pol")
        self.assertFalse(avatar.picture.get_visible())
        self.assertEqual(avatar.label.get_opacity(), 1)

        # After a restart nothing has come from them yet
        self.restart()
        avatar = self.create_avatar("laia", size="small")
        self.assertTrue(self.shows_picture(avatar))

        self.pictures.keep_picture("laia", None)
        self.assertFalse(avatar.picture.get_visible())
        self.restart()
        self.assertIsNone(self.pictures.get_picture("laia"))

    def test_the_status_stays_over_the_picture(self):

        self.pictures.keep_picture("laia", self.create_picture(64, 64))
        avatar = self.create_avatar("laia", size="small")
        child, children = avatar.widget.get_first_child(), []

        while child is not None:
            children.append(child)
            child = child.get_next_sibling()

        self.assertEqual(children, [avatar.label, avatar.picture, avatar.dot, avatar.ban_icon])

    def test_a_photo_from_a_camera_is_made_small(self):

        from gi.repository import Gdk
        from gi.repository import GLib

        self.pictures.keep_picture("laia", self.create_picture(3000, 2000))
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(self.pictures.get_picture("laia")))
        self.assertEqual((texture.get_width(), texture.get_height()), (768, 512))

    def test_something_that_is_not_a_picture(self):

        self.pictures.keep_picture("laia", b"not a picture")
        self.assertFalse(self.shows_picture(self.create_avatar("laia", size="small")))
