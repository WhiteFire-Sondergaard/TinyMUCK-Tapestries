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

    def test_filter(self):
        """Test MPI {filter} / mfn_filter()"""

        #
        # {filter:variable,list,expression}
        #

        with self.subTest("Take everything"):
            have = self.mpi("{filter:v,a{nl}b{nl}c,1}")
            want = "a\r\nb\r\nc"
            self.assertEqual(have, want)

        with self.subTest("Take nothing"):
            have = self.mpi("{filter:v,a{nl}b{nl}c,0}")
            want = ""
            self.assertEqual(have, want)

        with self.subTest('Take only items containing the letter "b"'):
            have = self.mpi("{filter:v,a{nl}b{nl}c{nl}apple{nl}banana{nl}cobbler,{instr:{v:v},b}}")
            want = "b\r\nbanana\r\ncobbler"
            self.assertEqual(have, want)

        with self.subTest('The expression is tested for truth: "0" is false'):
            have = self.mpi("{filter:v,0{nl}1{nl}2,{v:v}}")
            want = "1\r\n2"
            self.assertEqual(have, want)

        with self.subTest("An empty list gives empty output"):
            have = self.mpi("{filter:v,,1}")
            want = ""
            self.assertEqual(have, want)

        #
        # {filter:variable,list,expression,input_separator}
        #

        with self.subTest("Take everything with a custom input separator"):
            have = self.mpi("{filter:v,a;b;c,1,;}")
            want = "a;b;c"
            self.assertEqual(have, want)

        with self.subTest('Take only items containing the letter "b" with a custom input separator'):
            have = self.mpi("{filter:v,a;b;c;apple;banana;cobbler,{instr:{v:v},b},;}")
            want = "b;banana;cobbler"
            self.assertEqual(have, want)

        #
        # {filter:variable,list,expression,input_separator,output_separator}
        #

        with self.subTest("Take everything with a custom input and output separator"):
            have = self.mpi("{filter:v,a;b;c,1,;,|}")
            want = "a|b|c"
            self.assertEqual(have, want)

        with self.subTest('Take only items containing the letter "b" with a custom input and output separator'):
            have = self.mpi("{filter:v,a;b;c;apple;banana;cobbler,{instr:{v:v},b},;,|}")
            want = "b|banana|cobbler"
            self.assertEqual(have, want)

        with self.subTest("An explicitly empty output separator is used, not replaced by the input separator"):
            have = self.mpi("{filter:v,a;b;c,1,;,}")
            want = "abc"
            self.assertEqual(have, want)

        #
        # Multi-character separators
        #

        with self.subTest("The input separator can be more than one character"):
            have = self.mpi("{filter:v,a::b::c,1,::,|}")
            want = "a|b|c"
            self.assertEqual(have, want)

        with self.subTest("A partial separator match stays part of the item"):
            have = self.mpi("{filter:v,a:b::c,1,::,|}")
            want = "a:b|c"
            self.assertEqual(have, want)

        #
        # Empty items. {filter} handles these in a goofy, inconsistent way. Pin
        # down the current behaviour.
        #

        with self.subTest("A leading empty item is dropped: no separator is written while the output is empty"):
            have = self.mpi("{filter:v,;a;b,1,;,|}")
            want = "a|b"
            self.assertEqual(have, want)

        with self.subTest("A middle empty item is kept"):
            have = self.mpi("{filter:v,a;;b,1,;,|}")
            want = "a||b"
            self.assertEqual(have, want)

        with self.subTest("A trailing separator does not add an empty item"):
            have = self.mpi("{filter:v,a;b;,1,;,|}")
            want = "a|b"
            self.assertEqual(have, want)

        #
        # Errors
        #

        with self.subTest("Too few arguments"):
            have = self.mpi("{filter:v,a}")
            want = "(@Desc) {FILTER}: Too few arguments"
            self.assertEqual(have, want)

        with self.subTest('An empty input separator (the server misspells "separator")'):
            have = self.mpi("{filter:v,a;b;c,1,,|}")
            want = "(@Desc) {FILTER}: Can't use Null seperator string"
            self.assertEqual(have, want)

    def test_bug_SB007_mpi_filter_separator_overflow(self):
        """
        {filter} did not check the output buffer length when appending items
        with separators. If the output separator was longer than the input
        separator, it could overflow the output buffer.

        {filter:variable,list,expression,input_separator,output_separator}
        """
        # First we'll test the case where it just barely fits: 3(items) +
        # 2*2046(sep) + 1(null) = 4096
        have = self.mpi("{filter:v,a;b;c,1,;,{left:.,2046,.}}")
        want = "a" + "." * 2046 + "b" + "." * 2046 + "c"
        self.assertEqual(have, want)

        # Now we'll make the last item longer so it overflows the buffer.
        have = self.mpi("{filter:v,a;b;cc,1,;,{left:.,2046,.}}")
        want = "(@Desc) {FILTER}: Max string length exceeded."
        self.assertEqual(have, want)

        # Next we'll try having the separator be the part that overflows.
        have = self.mpi("{filter:v,a;b;c,1,;,{left:.,2047,.}}")
        want = "(@Desc) {FILTER}: Max string length exceeded."
        self.assertEqual(have, want)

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

    def test_bug_SB009_mpi_commas_overflow(self):
        """
        {commas} did not check the output buffer length when appending multiple items.
        """
        # First, let's test the single-argument form where it just takes a list
        # and joins it with " and ", and ", ". We'll generate a 3-item list so
        # it can use both separators, which will be 2048L + 1024C + 1016R + 5and
        # + 2comma + 1null = 4096 bytes.
        have = self.mpi("{commas:{left:L,2048,L}{nl}{left:C,1024,C}{nl}{left:R,1016,R}}")
        want = "L" * 2048 + ", " + "C" * 1024 + " and " + "R" * 1016
        self.assertEqual(have, want)

        # Now let's check that it fails when the total length exceeds the buffer.
        have = self.mpi("{commas:{left:L,2048,L}{nl}{left:C,1024,C}{nl}{left:R,1017,R}}")
        want = "(@Desc) {COMMAS}: Max string length exceeded."
        self.assertEqual(have, want)

        # Next, let's test the two-argument form where it uses a specified
        # separator. This should generate 2000 Ls, 2000 Rs, and then join them
        # with 95 Cs, total length = 2000 + 2000 + 95 = 4095, which should just
        # fit in the buffer (with null terminator)
        have = self.mpi("{commas:{left:L,2000,L}{nl}{left:R,2000,R},{left:C,95,C}}")
        want = "L" * 2000 + "C" * 95 + "R" * 2000
        self.assertEqual(have, want)

        # Now let's check that it prints an error by adding one more C.
        have = self.mpi("{commas:{left:L,2000,L}{nl}{left:R,2000,R},{left:C,96,C}}")
        want = "(@Desc) {COMMAS}: Max string length exceeded."
        self.assertEqual(have, want)

        # Finally: let's overflow at the point where the separator is added
        # between items. First we'll do it on the ", ". That needs 4 items, so a
        # ", " follows the second one (with 3 items, it would be " and "). We
        # use the 4-argument form so the list input stays tiny while each
        # item expands to 2046 Xs: 2046X + 2comma + 2046X = 4094, so the next
        # ", " would need bytes 4094-4096 (one past the end).
        have = self.mpi("{commas:a{nl}b{nl}c{nl}d, and ,v,{left:X,2046,X}}")
        want = "(@Desc) {COMMAS}: Max string length exceeded."
        self.assertEqual(have, want)

        # Then on the " and ": 2048L + 2comma + 2041C = 4091, so " and " would
        # need bytes 4091-4096 (one past the end).
        have = self.mpi("{commas:{left:L,2048,L}{nl}{left:C,2041,C}{nl}R}")
        want = "(@Desc) {COMMAS}: Max string length exceeded."
        self.assertEqual(have, want)
