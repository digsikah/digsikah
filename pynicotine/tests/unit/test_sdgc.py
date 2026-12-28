# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import gc
import sys
import threading
import time
import weakref

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdgc
from pynicotine.sdgc import collect_what_is_left
from pynicotine.sdgc import go_first
from pynicotine.sdgc import let_others_go
from pynicotine.sdgc import pause_garbage_collection
from pynicotine.sdgc import set_window_busy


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

    def test_short_turns_only_meanwhile(self):
        """The window waited 5 ms for each of the thousands of calls to GTK that opening a folder takes."""

        usual_turn = sys.getswitchinterval()

        with pause_garbage_collection():
            with pause_garbage_collection():
                pass

            self.assertLess(sys.getswitchinterval(), 0.001)

        self.assertEqual(sys.getswitchinterval(), usual_turn)

    def test_long_lists_are_left_out_until_they_are_gone(self):

        num_frozen = gc.get_freeze_count()

        with patch.object(sdgc, "MANY_BLOCKS", 0):
            with pause_garbage_collection():
                pass

            self.assertGreater(gc.get_freeze_count(), num_frozen)
            gc.collect()
            self.assertGreater(gc.get_freeze_count(), num_frozen)

        with patch.object(sdgc, "MANY_BLOCKS", sys.maxsize):
            gc.collect()

        self.assertEqual(gc.get_freeze_count(), 0)
        self.assertNotIn(sdgc._on_collected, gc.callbacks)

    def test_short_lists_are_not(self):

        with patch.object(sdgc, "MANY_BLOCKS", sys.maxsize):
            with pause_garbage_collection():
                pass

        self.assertEqual(gc.get_freeze_count(), 0)


class Page:
    """Like the ones of the window, it's in a circle: only the collector can let it go."""

    def __init__(self):
        self.page = self


class CollectWhatIsLeftTest(TestCase):

    def setUp(self):

        gc.enable()
        gc.collect()

        patcher = patch.object(sdgc._State, "num_blocks", sys.getallocatedblocks())
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def close_a_page():
        """After a pause of the collector, which puts it among the oldest objects."""

        page = weakref.ref(Page())

        with pause_garbage_collection():
            pass

        return page

    def test_pages_you_closed(self):

        page = self.close_a_page()
        self.assertIsNotNone(page())

        with patch.object(sdgc, "MANY_NEW_BLOCKS", -1000):
            collect_what_is_left()

        self.assertIsNone(page())

    def test_nothing_new(self):

        page = self.close_a_page()

        with patch.object(sdgc, "MANY_NEW_BLOCKS", sys.maxsize):
            collect_what_is_left()

        self.assertIsNotNone(page())

    def test_not_while_it_is_paused(self):

        page = weakref.ref(Page())

        with patch.object(sdgc, "MANY_NEW_BLOCKS", -1000), pause_garbage_collection():
            collect_what_is_left()
            self.assertIsNotNone(page())


class TurnsTest(TestCase):

    def tearDown(self):
        set_window_busy(False)

    @staticmethod
    def start_worker():
        """A thread that calls let_others_go() once."""

        has_gone_on = threading.Event()

        def run():
            let_others_go()
            has_gone_on.set()

        threading.Thread(target=run, daemon=True).start()
        return has_gone_on

    def test_the_window_goes_first(self):

        with patch.object(sdgc, "MAX_WINDOW_TIME", 20), patch.object(sdgc._State, "next_wait", 0):
            set_window_busy(True)
            has_gone_on = self.start_worker()
            self.assertFalse(has_gone_on.wait(0.1))
            set_window_busy(False)
            self.assertTrue(has_gone_on.wait(10))

    def test_a_window_that_never_rests_does_not_stop_it(self):

        with patch.object(sdgc, "MAX_WINDOW_TIME", 0.01), patch.object(sdgc._State, "next_wait", 0):
            set_window_busy(True)
            self.assertTrue(self.start_worker().wait(10))

    def test_what_somebody_waits_for_goes_first(self):

        with go_first():
            has_gone_on = self.start_worker()
            self.assertFalse(has_gone_on.wait(0.1))
            let_others_go()  # it doesn't wait for itself

        self.assertTrue(has_gone_on.wait(10))

    def test_the_window_never_waits(self):

        with patch.object(sdgc._State, "urgent_threads", {-1}):
            sdgc._State.nobody_waits.clear()

            try:
                start_time = time.monotonic()
                let_others_go()
                self.assertLess(time.monotonic() - start_time, 1)

            finally:
                sdgc._State.nobody_waits.set()
