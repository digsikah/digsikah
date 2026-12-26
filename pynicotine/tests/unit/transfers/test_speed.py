# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase
from unittest.mock import patch

from pynicotine.transfers import Transfer
from pynicotine.transfers import Transfers
from pynicotine.transfers import TransferStatus

KB = 1024


class SpeedTest(TestCase):
    """The speed is the average of the last seconds, the same in the rows and in the status bar."""

    # pylint: disable=protected-access

    def setUp(self):

        self.now = 1000.0
        patcher = patch("pynicotine.transfers.time.monotonic", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def create_transfer(self, token=1, status=TransferStatus.TRANSFERRING):
        return Transfer("user", f"song{token}.flac", "", 10 ** 9, status=status, token=token, start_time=self.now)

    def run_seconds(self, transfer, chunks):

        speeds = []

        for num_bytes in chunks:
            self.now += 1
            transfer.speed = Transfers._get_recent_speed(transfer, num_bytes)
            speeds.append(transfer.speed)

        return speeds

    def test_bursts_are_evened_out(self):

        # 100 kB every five seconds: 20 kB/s, never 0 nor 100 once it's under way
        speeds = self.run_seconds(self.create_transfer(), [100 * KB, 0, 0, 0, 0] * 12)

        for speed in speeds[10:]:
            self.assertEqual(speed, 20 * KB)

        self.assertGreater(min(speeds), 0)

    def test_constant_speed(self):
        self.assertEqual(set(self.run_seconds(self.create_transfer(), [500 * KB] * 30)), {500 * KB})

    def test_changes_are_noticed(self):

        transfer = self.create_transfer()
        self.run_seconds(transfer, [1000 * KB] * 30)
        self.assertEqual(self.run_seconds(transfer, [10 * KB] * 10)[-1], 10 * KB)

    def test_stalled_transfer_goes_down_slowly(self):

        transfer = self.create_transfer()
        self.run_seconds(transfer, [100 * KB] * 20)
        speeds = self.run_seconds(transfer, [0] * 40)

        self.assertEqual(speeds, sorted(speeds, reverse=True))
        self.assertGreater(speeds[-1], 0)
        self.assertLess(speeds[-1], 5 * KB)

        # And it recovers when it moves again
        self.assertEqual(self.run_seconds(transfer, [100 * KB] * 10)[-1], 100 * KB)

    def test_nothing_sent_yet(self):
        self.assertEqual(self.run_seconds(self.create_transfer(), [0, 0, 0]), [0, 0, 0])

    def test_total_is_the_sum_of_the_rows(self):

        # Seen on 26 December: rows at 103 and 21.5 kB/s, and 103 kB/s in the status bar
        transfers = Transfers.__new__(Transfers)
        first, second = self.create_transfer(1), self.create_transfer(2)
        waiting = self.create_transfer(3, status=TransferStatus.GETTING_STATUS)
        first.speed, second.speed = 103 * KB, 21 * KB
        transfers.active_users = {"user": {1: first, 2: second, 3: waiting}}

        transfers._update_total_bandwidth(103 * KB)
        self.assertEqual(transfers.total_bandwidth, 124 * KB)

        # No bytes in this second, but it's still moving
        transfers._update_total_bandwidth(0)
        self.assertEqual(transfers.total_bandwidth, 124 * KB)

        transfers.active_users = {}
        transfers._update_total_bandwidth(0)
        self.assertEqual(transfers.total_bandwidth, 0)
