# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

"""
Regression tests for fixed bugs
"""

import unittest
import harness


class TestRegressions(unittest.TestCase):

    def setUp(self):
        self.server = harness.Server()
        self.addCleanup(self.server.cleanup)
        self.server.start()

    def test_bug_SB033_shutdown_with_active_connections(self):
        """
        On shutdown, close_sockets() freed every connection without
        removing it from descr_lookup_table or the player's descriptor list.
        do_dequeue() then sent "Time queue cleared." to player #1 through the
        freed connection (heap-use-after-free in queue_write). Needs #1 to be
        connected when the server shuts down.
        """
        wiz = self.server.login()
        wiz.send("@shutdown")
        wiz.expect("Going down - Bye")
        self.assertEqual(self.server.proc.wait(5), 0)

    def test_leaked_ip_addresses(self):
        """
        Previously, shutdownsock() failed to free d->ip_address
        """
        wiz = self.server.login()
        wiz.send("QUIT")  # The failure to free() occurs here
        wiz.expect("Come back later!")
        self.server.stop()  # Ensure failure is reported in this test instead of cleanup
