# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

import os
import random
import sys
import time

import harness
import unittest


class RobustnessTests(unittest.TestCase):

    def setUp(self):
        self.server = harness.Server()
        self.addCleanup(self.server.cleanup)
        self.server.start()

    def test_very_long_line_before_login(self):
        client = self.server.client()
        very_long_line = "a" * 200000
        client.send(very_long_line)
        # Expect the server to still respond to a valid login afterwards
        wiz = self.server.login()
        wiz.expect("Limbo")

    def test_very_long_line_after_login(self):
        wiz = self.server.login()
        wiz.expect("Limbo")
        very_long_line = "a" * 200000
        wiz.send(very_long_line)
        # Expect the server to still respond to a valid command afterwards
        self.assertTrue(wiz.eval("look").startswith("Limbo(#0R)"))

    def test_binary_garbage_before_login(self):
        seed = int.from_bytes(os.urandom(8), "big")
        try:
            binary_garbage = random.Random(seed).randbytes(200000)
            client = self.server.client()
            client.send_raw(binary_garbage + b"\n")
            # Expect the server to still respond to a valid login afterwards
            wiz = self.server.login()
            wiz.expect("Limbo")
        except BaseException:
            print(f"test_binary_garbage_before_login failed with seed={seed}", file=sys.stderr)
            raise

    def test_connect_and_drop(self):
        for _ in range(100):
            client = self.server.client()
            client.close()
            time.sleep(0.001)

        wiz = self.server.login()
        wiz.expect("Limbo")

    def test_multiple_connections(self):
        clients = []
        for _ in range(50):
            client = self.server.client()
            clients.append(client)
            time.sleep(0.001)

        wiz = self.server.login()
        wiz.expect("Limbo")

    def test_multiple_logins(self):
        player_count = 10
        # First create 10 accounts
        wiz = self.server.login()
        wiz.expect("Limbo")
        for i in range(player_count):
            self.assertRegex(wiz.eval(f"@pcreate user{i}=pass{i}"), rf"\APlayer user{i} created as object #\d+\.\Z")

        # Then attempt to log in with all of them
        clients = []
        for i in range(player_count):
            client = self.server.login(f"user{i}", f"pass{i}")
            client.expect("Limbo")
            clients.append(client)

        # Now one says something and they should all receive it.
        self.assertEqual(clients[0].eval("say Hello everyone!"), 'You say, "Hello everyone!"')
        for client in clients[1:]:
            client.expect('user0 says, "Hello everyone!"')
