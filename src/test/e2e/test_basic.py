# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

import re
import unittest

import harness


class BasicTests(unittest.TestCase):

    def setUp(self):
        self.server = harness.Server()
        self.addCleanup(self.server.cleanup)
        self.server.start()

    def test_welcome_banner(self):
        client = self.server.client()
        client.expect(r"Welcome to NetMuck!")

    def test_login(self):
        wiz = self.server.login()
        wiz.expect("Limbo")

    def test_wrong_password(self):
        wiz = self.server.client()
        wiz.send("connect wizard wrongpassword")
        wiz.expect("Either that player does not exist, or has a different password.")

    def test_invalid_username(self):
        wiz = self.server.client()
        wiz.send("connect nobody whatever")
        wiz.expect("Either that player does not exist, or has a different password.")

    def test_create_at_login_screen_is_refused_when_registration_is_on(self):
        wiz = self.server.client()
        wiz.send("create newbie hunter2")
        wiz.expect("Sorry, you can get a character by e-mailing")

    def test_create_a_user(self):
        wiz = self.server.login()
        self.assertRegex(wiz.eval("@pcreate newbie=hunter2"), r"\APlayer newbie created as object #\d+\.\Z")
        newbie = self.server.login("newbie", "hunter2")
        newbie.expect("Limbo")

    def test_say_is_echoed_and_broadcast_to_other_users_in_room(self):
        wiz = self.server.login()
        wiz.eval("@pcreate newbie=hunter2")
        newbie = self.server.login("newbie", "hunter2")
        newbie.expect("Limbo")

        self.assertEqual(wiz.eval("say Hello everyone!"), 'You say, "Hello everyone!"')
        # Speech to other players isn't a reply to their own command, so eval() can't capture it.
        newbie.expect('Wizard says, "Hello everyone!"')

    def test_created_player_can_quit(self):
        wiz = self.server.login()
        wiz.eval("@pcreate newbie=hunter2")
        newbie = self.server.login("newbie", "hunter2")
        newbie.expect("Limbo")

        newbie.send("QUIT")
        newbie.expect("Come back later!")
        newbie.wait_for_close()

    def test_create_and_enter_room(self):
        wiz = self.server.login()
        out = wiz.eval("@dig Garden")
        self.assertRegex(out, r"\AGarden created with room number \d+\.\Z")
        room = re.search(r"\d+", out).group()
        self.assertRegex(
            wiz.eval(f"@open out = #{room}"),
            rf"\AExit opened with number \d+\.\r\nTrying to link\.\.\.\r\nLinked to Garden\(#{room}R\)\.\Z",
        )
        self.assertEqual(wiz.eval("out"), f"Garden(#{room}R)")

    def test_create_and_look_object(self):
        wiz = self.server.login()
        self.assertRegex(wiz.eval("@create Brass Lamp"), r"\ABrass Lamp created with number \d+\.\Z")
        self.assertEqual(wiz.eval("@desc Brass Lamp = A shiny brass lamp."), "Description set.")
        self.assertEqual(wiz.eval("look Brass Lamp"), "A shiny brass lamp.")
