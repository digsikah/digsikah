# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import gc

from unittest import TestCase

from pynicotine.sdgc import pause_garbage_collection


class PauseGarbageCollectionTest(TestCase):

    def setUp(self):
        gc.enable()

    def test_it_goes_on_when_the_last_one_finishes(self):

        with pause_garbage_collection():
            with pause_garbage_collection():
                self.assertFalse(gc.isenabled())

            self.assertFalse(gc.isenabled())

        self.assertTrue(gc.isenabled())

    def test_it_goes_on_after_an_error(self):

        with self.assertRaises(ValueError):
            with pause_garbage_collection():
                raise ValueError

        self.assertTrue(gc.isenabled())
