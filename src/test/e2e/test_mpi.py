# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

"""
Tests for MPI, the MUCK's message-parsing language
"""

import unittest
import harness


class TestMPI(unittest.TestCase):

    def setUp(self):
        self.server = harness.Server()
        self.addCleanup(self.server.cleanup)
        self.server.start()
        self.wiz = self.server.login()

    def mpi(self, expr, client=None):
        """Evaluate MPI as the client's player and return the result.

        Sets the player's description to expr, then looks at it, which
        evaluates the MPI. Returns the result, or the MPI error message
        (e.g. "(@Desc) {COMMAS}: Max string length exceeded.").
        """
        client = client or self.wiz
        self.assertEqual(client.eval(f"@desc me = {expr}"), "Description set.")
        return client.eval("look me")

    def test_commas(self):
        """Test MPI {commas} / mfn_commas()"""

        #
        # {commas:list}
        #

        with self.subTest("One item"):
            have = self.mpi("{commas:a}")
            want = "a"
            self.assertEqual(have, want)

        with self.subTest('Two items are joined with " and "'):
            have = self.mpi("{commas:a{nl}b}")
            want = "a and b"
            self.assertEqual(have, want)

        with self.subTest('Three items: ", " between items, " and " before the last'):
            have = self.mpi("{commas:a{nl}b{nl}c}")
            want = "a, b and c"
            self.assertEqual(have, want)

        with self.subTest("Four items"):
            have = self.mpi("{commas:a{nl}b{nl}c{nl}d}")
            want = "a, b, c and d"
            self.assertEqual(have, want)

        with self.subTest("An empty list gives empty output"):
            have = self.mpi("{commas:}")
            want = ""
            self.assertEqual(have, want)

        with self.subTest("The list is split only on newlines"):
            have = self.mpi("{commas:a;b;c}")
            want = "a;b;c"
            self.assertEqual(have, want)

        with self.subTest("Items are not trimmed"):
            have = self.mpi("{commas:a{nl} b{nl}c}")
            want = "a,  b and c"
            self.assertEqual(have, want)

        #
        # {commas:list,final_separator}
        #

        with self.subTest("A custom final separator"):
            have = self.mpi("{commas:a{nl}b{nl}c, or }")
            want = "a, b or c"
            self.assertEqual(have, want)

        with self.subTest("With two items, only the final separator is used"):
            have = self.mpi("{commas:a{nl}b, & }")
            want = "a & b"
            self.assertEqual(have, want)

        with self.subTest("With one item, no separator is used"):
            have = self.mpi("{commas:a, or }")
            want = "a"
            self.assertEqual(have, want)

        with self.subTest("The final separator is used exactly as given: no spaces are added"):
            have = self.mpi("{commas:a{nl}b{nl}c,and}")
            want = "a, bandc"
            self.assertEqual(have, want)

        with self.subTest("An empty final separator"):
            have = self.mpi("{commas:a{nl}b{nl}c,}")
            want = "a, bc"
            self.assertEqual(have, want)

        #
        # {commas:list,final_separator,variable,expression}
        #

        with self.subTest("Each item is replaced by the expression, evaluated with the item in the variable"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,v,<{v:v}>}")
            want = "<a>, <b> and <c>"
            self.assertEqual(have, want)

        with self.subTest("The expression can call other functions"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,v,{toupper:{v:v}}}")
            want = "A, B and C"
            self.assertEqual(have, want)

        with self.subTest("The expression does not have to use the variable"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,v,x}")
            want = "x, x and x"
            self.assertEqual(have, want)

        with self.subTest("An empty expression gives empty items"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,v,}")
            want = ",  and "
            self.assertEqual(have, want)

        with self.subTest("The variable only exists during the call"):
            have = self.mpi("{commas:a{nl}b, and ,v,{v:v}}{v:v}")
            want = "(@Desc) {V}: No such variable defined."
            self.assertEqual(have, want)

        with self.subTest("An empty variable name is accepted"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,,x}")
            want = "x, x and x"
            self.assertEqual(have, want)

        #
        # Empty items are kept wherever they are.
        #

        with self.subTest("A leading empty item"):
            have = self.mpi("{commas:{nl}b}")
            want = " and b"
            self.assertEqual(have, want)

        with self.subTest("A middle empty item"):
            have = self.mpi("{commas:a{nl}{nl}c}")
            want = "a,  and c"
            self.assertEqual(have, want)

        with self.subTest("A trailing empty item"):
            have = self.mpi("{commas:a{nl}}")
            want = "a and "
            self.assertEqual(have, want)

        with self.subTest("Two empty items"):
            have = self.mpi("{commas:{nl}}")
            want = " and "
            self.assertEqual(have, want)

        #
        # Errors
        #

        with self.subTest("Too few arguments"):
            have = self.mpi("{commas}")
            want = "(@Desc) {COMMAS}: Too few arguments"
            self.assertEqual(have, want)

        with self.subTest("Three arguments"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,v}")
            want = "(@Desc) {COMMAS}: Takes 1, 2, or 4 arguments."
            self.assertEqual(have, want)

        with self.subTest("Too many arguments"):
            have = self.mpi("{commas:a{nl}b,a,b,c,d}")
            want = "(@Desc) {COMMAS}: Too many arguments"
            self.assertEqual(have, want)

        with self.subTest("A variable name that is too long"):
            have = self.mpi("{commas:a{nl}b{nl}c, and ,{left:v,40,v},x}")
            want = "(@Desc) {COMMAS}: Variable name too long."
            self.assertEqual(have, want)
