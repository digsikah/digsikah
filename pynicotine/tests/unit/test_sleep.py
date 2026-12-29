# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The computer goes to sleep and wakes up. On Windows, the clock of the program counts the hours asleep."""

import time

from unittest import TestCase
from unittest.mock import patch

from pynicotine.events import Events
from pynicotine.events import SchedulerEvent
from pynicotine.slskproto import NetworkThread

HOURS_ASLEEP = 8 * 3600


class SleepTest(TestCase):

    def test_repeated_events_run_once(self):

        scheduler = Events()
        now = time.monotonic()
        calls = []

        # Every 10 seconds, last time before going to sleep
        scheduler._scheduler_events[1] = SchedulerEvent(
            event_id=1, next_time=now - HOURS_ASLEEP, delay=10, repeat=True, callback=None, callback_args=())
        scheduler._is_active = True

        def stop(_seconds):
            scheduler._is_active = False

        with (patch.object(Events, "invoke_main_thread", lambda *_args: calls.append(1)),
              patch("pynicotine.events.time.sleep", stop)):
            scheduler._run_scheduler()

        self.assertEqual(len(calls), 1)
        self.assertGreater(scheduler._scheduler_events[1].next_time, now + 9)


class NetworkReturnedTest(TestCase):

    def setUp(self):

        self.thread = NetworkThread.__new__(NetworkThread)
        self.thread._server_timeout_value = 240
        self.set_ip("0.0.0.0")
        self.thread._set_server_timer()  # 8 minutes

    def set_ip(self, ip_address):
        self.thread._find_local_ip_address = lambda: ip_address

    def get_wait(self):
        return self.thread._server_timeout_time - time.monotonic()

    def test_connects_when_the_network_is_back(self):

        self.thread._check_network_returned(time.monotonic())
        self.assertGreater(self.get_wait(), 400)

        self.set_ip("192.168.1.20")
        self.thread._check_network_returned(time.monotonic())
        self.assertLess(self.get_wait(), 5)

        # And if it fails, the waits are short again
        self.thread._set_server_timer()
        self.assertLess(self.get_wait(), 20)

    def test_same_network_keeps_waiting(self):

        self.set_ip("192.168.1.20")
        self.thread._set_server_timer()
        self.thread._check_network_returned(time.monotonic())
        self.assertGreater(self.get_wait(), 400)

    def test_network_lost_while_waiting(self):

        self.set_ip("192.168.1.20")
        self.thread._set_server_timer()
        self.set_ip("0.0.0.0")
        self.thread._check_network_returned(time.monotonic())
        self.assertGreater(self.get_wait(), 400)

    def test_nothing_without_a_pending_connection(self):

        self.thread._server_timeout_time = None
        self.set_ip("192.168.1.20")
        self.thread._check_network_returned(time.monotonic())
        self.assertIsNone(self.thread._server_timeout_time)

    def test_no_network_is_not_a_crash(self):

        thread = NetworkThread.__new__(NetworkThread)

        with patch.object(NetworkThread, "_get_local_ip_address", side_effect=OSError(10022, "Invalid argument")):
            self.assertEqual(thread._find_local_ip_address(), "0.0.0.0")
