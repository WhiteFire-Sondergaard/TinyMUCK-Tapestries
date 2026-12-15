# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

import unittest
import harness


class TestPersistence(unittest.TestCase):

    def setUp(self):
        self.server = harness.Server()
        self.addCleanup(self.server.cleanup)
        self.server.start()

    def test_restart_preserves_data(self):
        wiz = self.server.login()
        wiz.eval("@pcreate newbie=hunter2")
        wiz.send("@shutdown")
        wiz.expect("Going down - Bye")
        self.server.proc.wait(5)

        self.server.restart()

        wiz = self.server.login()
        self.assertEqual(wiz.eval("look newbie"), "You see nothing special.")

        self.server.login("newbie", "hunter2")
