# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 Verenyx

"""
Tests for MPI, the MUCK's message-parsing language
"""

import re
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

    def test_mklist(self):
        """Test MPI {mklist} / mfn_mklist()"""

        #
        # {mklist:item1,item2,...}
        #

        with self.subTest("One item"):
            have = self.mpi("{mklist:a}")
            want = "a"
            self.assertEqual(have, want)

        with self.subTest("Items are joined with newlines"):
            have = self.mpi("{mklist:a,b,c}")
            want = "a\r\nb\r\nc"
            self.assertEqual(have, want)

        with self.subTest("Nine items, the most it takes"):
            have = self.mpi("{mklist:a,b,c,d,e,f,g,h,i}")
            want = "a\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nh\r\ni"
            self.assertEqual(have, want)

        with self.subTest("Items are not trimmed"):
            have = self.mpi("{mklist: a , b }")
            want = " a \r\n b "
            self.assertEqual(have, want)

        with self.subTest("An escaped comma stays in the item"):
            have = self.mpi("{mklist:a\\,b,c}")
            want = "a,b\r\nc"
            self.assertEqual(have, want)

        with self.subTest("An item that is already a list is joined as is"):
            have = self.mpi("{mklist:a{nl}b,c}")
            want = "a\r\nb\r\nc"
            self.assertEqual(have, want)

        with self.subTest("The result is a list other list functions can use"):
            have = self.mpi("{count:{mklist:a,b,c}}")
            want = "3"
            self.assertEqual(have, want)

        #
        # No arguments. {mklist} has no minimum argument count, so these give
        # empty output rather than "Too few arguments".
        #

        with self.subTest("No arguments"):
            have = self.mpi("{mklist}")
            want = ""
            self.assertEqual(have, want)

        with self.subTest("One empty argument"):
            have = self.mpi("{mklist:}")
            want = ""
            self.assertEqual(have, want)

        #
        # Empty items. {mklist} only writes a separator once the output is not
        # empty, so leading empty items vanish while middle and trailing ones
        # are kept. Pin down the current goofy behaviour.
        #
        # {subst:...,{nl},|} shows the separators: The server drops a single
        # trailing newline from the output, which would hide a trailing empty
        # item.
        #

        with self.subTest("A leading empty item is dropped"):
            have = self.mpi("{subst:{mklist:,a},{nl},|}")
            want = "a"
            self.assertEqual(have, want)

        with self.subTest("Several leading empty items are all dropped"):
            have = self.mpi("{subst:{mklist:,,,,,,,,a},{nl},|}")
            want = "a"
            self.assertEqual(have, want)

        with self.subTest("A middle empty item is kept"):
            have = self.mpi("{subst:{mklist:a,,b},{nl},|}")
            want = "a||b"
            self.assertEqual(have, want)

        with self.subTest("A trailing empty item is kept"):
            have = self.mpi("{subst:{mklist:a,},{nl},|}")
            want = "a|"
            self.assertEqual(have, want)

        with self.subTest("Two trailing empty items are kept"):
            have = self.mpi("{subst:{mklist:a,,},{nl},|}")
            want = "a||"
            self.assertEqual(have, want)

        with self.subTest("Leading, middle, and trailing empty items together"):
            have = self.mpi("{subst:{mklist:,a,,b,},{nl},|}")
            want = "a||b|"
            self.assertEqual(have, want)

        with self.subTest("Only empty items give empty output"):
            have = self.mpi("{subst:{mklist:,,},{nl},|}")
            want = ""
            self.assertEqual(have, want)

        with self.subTest("So {count} sees the middle empty item but not the leading one"):
            have = self.mpi("{count:{mklist:,a,,b}}")
            want = "3"
            self.assertEqual(have, want)

        #
        # More than nine arguments. Instead of "Too many arguments", the
        # parser stops splitting after the eighth comma, so the ninth item
        # holds the rest of the arguments, commas and all.
        #

        with self.subTest("A tenth argument is glued onto the ninth item"):
            have = self.mpi("{subst:{mklist:a,b,c,d,e,f,g,h,i,j},{nl},|}")
            want = "a|b|c|d|e|f|g|h|i,j"
            self.assertEqual(have, want)

        with self.subTest("Several extra arguments are all glued onto the ninth item"):
            have = self.mpi("{subst:{mklist:a,b,c,d,e,f,g,h,i,j,k},{nl},|}")
            want = "a|b|c|d|e|f|g|h|i,j,k"
            self.assertEqual(have, want)

        with self.subTest("An empty ninth and tenth argument give a ninth item of a lone comma"):
            have = self.mpi("{subst:{mklist:a,b,c,d,e,f,g,h,,},{nl},|}")
            want = "a|b|c|d|e|f|g|h|,"
            self.assertEqual(have, want)

    def test_bug_SB010_mpi_mklist_overflow(self):
        """
        {mklist} checked the length of the items it appended, but not the "\\r"
        separators it put between them, so with many items the output could
        run past the end of the buffer.

        {mklist:item1,item2,...}
        """
        # The output holds at most 4095 characters plus the null terminator.
        # Nine items have eight separators, so 8*510 + 7 = 4087 item bytes
        # plus 8 separators is 4095: an exact fit.
        have = self.mpi("{mklist:" + "{left:x,510,x}," * 8 + "{left:y,7,y}}")
        want = "\r\n".join(["x" * 510] * 8 + ["y" * 7])
        self.assertEqual(have, want)

        # One more byte in the last item overflows the buffer by one.
        have = self.mpi("{mklist:" + "{left:x,510,x}," * 8 + "{left:y,8,y}}")
        want = "(@Desc) {MKLIST}: Max string length exceeded."
        self.assertEqual(have, want)

        # The case from the bug report: 8*511 + 5 = 4093 item bytes plus 8
        # separators is 4101 characters, well past the end.
        have = self.mpi("{mklist:" + "{left:x,511,x}," * 8 + "{left:y,5,y}}")
        want = "(@Desc) {MKLIST}: Max string length exceeded."
        self.assertEqual(have, want)

        # With two items: 4093 + 1 separator + 1 = 4095 is an exact fit. The
        # old check reserved two bytes per item and refused this.
        have = self.mpi("{mklist:{left:x,4093,x},y}")
        want = "x" * 4093 + "\r\n" + "y"
        self.assertEqual(have, want)

        # And one more byte is too long.
        have = self.mpi("{mklist:{left:x,4094,x},y}")
        want = "(@Desc) {MKLIST}: Max string length exceeded."
        self.assertEqual(have, want)

        # A separator alone can overflow: an item that fills the buffer,
        # followed by an empty item, would need a separator and has no room.
        have = self.mpi("{mklist:{left:x,4095,x},}")
        want = "(@Desc) {MKLIST}: Max string length exceeded."
        self.assertEqual(have, want)

    def test_subst(self):
        """Test MPI {subst} / mfn_subst() / string_substitute()

        Characterization tests: these record what the server does today.

        {subst:string,old,new}
        """

        with self.subTest("Replace every occurrence"):
            have = self.mpi("{subst:hello world,o,0}")
            want = "hell0 w0rld"
            self.assertEqual(have, want)

        with self.subTest("Multi-character search text"):
            have = self.mpi("{subst:one two one,one,1}")
            want = "1 two 1"
            self.assertEqual(have, want)

        with self.subTest("The search text is case sensitive"):
            have = self.mpi("{subst:Hello,h,j}")
            want = "Hello"
            self.assertEqual(have, want)

        with self.subTest("An empty replacement deletes the matches"):
            have = self.mpi("{subst:hello,l,}")
            want = "heo"
            self.assertEqual(have, want)

        with self.subTest("An empty search text changes nothing"):
            have = self.mpi("{subst:hello,,X}")
            want = "hello"
            self.assertEqual(have, want)

        with self.subTest("An empty string stays empty"):
            have = self.mpi("{subst:,a,b}")
            want = ""
            self.assertEqual(have, want)

        with self.subTest("Search text longer than the string never matches"):
            have = self.mpi("{subst:abc,abcd,X}")
            want = "abc"
            self.assertEqual(have, want)

        with self.subTest("No match leaves the string alone"):
            have = self.mpi("{subst:abc,z,X}")
            want = "abc"
            self.assertEqual(have, want)

        with self.subTest("Matches are taken left to right and don't overlap"):
            have = self.mpi("{subst:aaa,aa,b}")
            want = "ba"
            self.assertEqual(have, want)

        with self.subTest("Replaced text is not scanned again"):
            have = self.mpi("{subst:abab,ab,ba}")
            want = "baba"
            self.assertEqual(have, want)

        with self.subTest("The replacement may contain the search text"):
            have = self.mpi("{subst:aaaa,a,aa}")
            want = "a" * 8
            self.assertEqual(have, want)

        with self.subTest("Too few arguments"):
            have = self.mpi("{subst:abc,b}")
            want = "(@Desc) {SUBST}: Too few arguments"
            self.assertEqual(have, want)

        with self.subTest("Too many arguments"):
            have = self.mpi("{subst:abc,b,c,d}")
            want = "(@Desc) {SUBST}: Too many arguments"
            self.assertEqual(have, want)

        with self.subTest("Truncation may occur in the middle of a substitution"):
            have = self.mpi("{subst:{left:x,1025,x},x,abcd}")
            want = "abcd" * 1023 + "abc"
            self.assertEqual(have, want)

        with self.subTest("A replacement that outgrows the buffer is cut off"):
            have = self.mpi("{subst:{left:x,4000,x},x,yy}")
            want = "y" * 4095
            self.assertEqual(have, want)

    def test_bug_sb008_mpi_subst_unchecked_copy(self):
        """
        In #SB008, after a substitution had expanded oldstr to a longer newstr,
        the copying of subsequent unchanged characters could continue beyond the
        end of the output buffer.
        """
        # An expansion followed by unchanged text that just fits: "zz" plus
        # 4093 "y" is 4095 characters, the most the buffer holds.
        have = self.mpi("{subst:x{left:y,4093,y},x,zz}")
        want = "zz" + "y" * 4093
        self.assertEqual(have, want)

        # One more unchanged character. The old code copied it, then wrote the
        # terminator one byte past the end of the buffer.
        have = self.mpi("{subst:x{left:y,4094,y},x,zz}")
        want = "zz" + "y" * 4093
        self.assertEqual(have, want)

        # The case from the bug report: the first "x" expands to 4000 "Y",
        # then 3999 unchanged "a" follow, about 3900 bytes past the end on the
        # old code. Now the output stops when the buffer is full.
        have = self.mpi("{subst:{left:x,4000,a},x,{left:Y,4000,Y}}")
        want = "Y" * 4000 + "a" * 95
        self.assertEqual(have, want)

    def test_bug_SB043_mpi_error_how_overflow(self):
        """
        MPI error messages start with the value of the "how" variable, and were
        written into a 4096-byte buffer with no length limit. A list function
        whose loop variable is named "how" replaces that value with the current
        item, so a long item overflowed the buffer. "how" is now cut to 512
        characters in error messages.
        """
        x = "x" * 512

        self.maxDiff = None

        # ABORT_MPI, from {filter}'s length check: the second item is 4070
        # characters, and "how" holds it when the abort happens.
        have = self.mpi("{filter:how,a{nl}{left:x,4070,x},1,{nl},{left:y,30,y}}")
        want = f"{x} {{FILTER}}: Max string length exceeded."
        self.assertEqual(have, want)

        # mesg_parse's "Unrecognized function." message, then CHECKRETURN
        # in {filter}.
        have = self.mpi("{filter:how,{left:x,4080,x},{nosuch}}")
        want = f"{x} {{nosuch}}: Unrecognized function.\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # mesg_parse's "Too few arguments" message, then CHECKRETURN in
        # {filter}.
        have = self.mpi("{filter:how,{left:x,4080,x},{left}}")
        want = f"{x} {{LEFT}}: Too few arguments\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # mesg_parse's "Too many arguments" message, then CHECKRETURN in
        # {filter}.
        have = self.mpi("{filter:how,{left:x,4080,x},{left:a,b,c,d}}")
        want = f"{x} {{LEFT}}: Too many arguments\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # CHECKRETURN in {commas}.
        have = self.mpi("{commas:{left:x,4080,x}{nl}b, and ,how,{nosuch}}")
        want = f"{x} {{nosuch}}: Unrecognized function.\r\n{x} {{COMMAS}} (arg 3)"
        self.assertEqual(have, want)

        # {with} builds its own error message.
        have = self.mpi("{with:how,{left:x,4080,x},{nosuch}}")
        want = f"{x} {{nosuch}}: Unrecognized function.\r\n{x} {{WITH}} (arg 2)"
        self.assertEqual(have, want)

        # mesg_parse's "Unrecognized variable." message.
        have = self.mpi("{filter:how,{left:x,4080,x},{&nosuch}}")
        want = f"{x} {{&nosuch}}: Unrecognized variable.\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # mesg_parse's "(arg N)" message, when an argument that mesg_parse
        # evaluates for a function fails.
        have = self.mpi("{filter:how,{left:x,4080,x},{null:{nosuch}}}")
        want = f"{x} {{nosuch}}: Unrecognized function.\r\n{x} {{NULL}} (arg 1)\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # mesg_parse's "(returned string)" message: {lit} passes "{nosuch}"
        # through, and {eval} evaluates what it returns.
        have = self.mpi("{filter:how,{left:x,4080,x},{eval:{lit:{nosuch}}}}")
        want = f"{x} {{nosuch}}: Unrecognized function.\r\n{x} {{EVAL}} (returned string)\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # mesg_parse's "End brace not found." messages, for a function and
        # for a macro. Unbalanced MPI can't be typed inline, so it is stored
        # in a property and run with {exec}.
        self.assertEqual(self.wiz.eval("@set me=_msgmacs/mymac:[{:1}]"), "Property set.")
        self.assertEqual(self.wiz.eval("@set me=_bad1:{left:a"), "Property set.")
        self.assertEqual(self.wiz.eval("@set me=_bad2:{mymac:a"), "Property set.")

        have = self.mpi("{filter:how,{left:x,4080,x},{exec:_bad1}}")
        want = f"{x} {{left}}: End brace not found.\r\n{x} {{EXEC}} (propval)\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        have = self.mpi("{filter:how,{left:x,4080,x},{exec:_bad2}}")
        want = f"{x} {{mymac}}: End brace not found.\r\n{x} {{EXEC}} (propval)\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

        # Debug output of evaluated text. The text has to be long enough to push
        # the line past the buffer.
        have = self.mpi("{filter:how,{left:x,4080,x},{debug:aaaaaaaaaaaaaaaaaaaa}}")
        want = f'{x}   "{"a" * 20}"\r\n' + "x" * 4080
        self.assertEqual(have, want)

        # Debug output of a function call. Only a few bytes follow "how" on
        # this line, so "how" itself has to be nearly the whole buffer. The
        # layout is involved, so check only that every debug line starts
        # with "how" cut to 512 characters.
        have = self.mpi("{filter:how,{left:x,4090,x},{debug:{null:a}}}")
        for line in have.split("\r\n"):
            self.assertRegex(line, r"\Ax{512}(?!x)")

        # mesg_parse's "Instruction limit exceeded." message. @tune
        # mpi_max_commands lowers the limit for the rest of the test, so it goes
        # last.
        self.assertTrue(self.wiz.eval("@tune mpi_max_commands=4").startswith("Parameter set."))
        have = self.mpi("{filter:how,{left:x,4080,x},{null}{null}{null}}")
        want = f"{x} {{NULL}}: Instruction limit exceeded.\r\n{x} {{FILTER}} (arg 3)"
        self.assertEqual(have, want)

    def test_bug_SB043_mpi_muf_command_name_overflow(self):
        """
        {muf} copied the "how" variable, plus "(MPI)", into the global
        match_cmdname buffer with no length limit, as the name of the command
        the MUF program sees. Setting a loop variable named "how" holding a long
        item overflowed it. "how" is now cut to 512 characters there too.
        """

        # Start by creating a MUF program:
        ret = self.wiz.eval("@prog cmdname.muf")
        m = re.fullmatch(r"Program cmdname\.muf created with number (\d+)\.\r\nEntering editor\.", ret)
        self.assertIsNotNone(m)
        dbref = m.group(1)
        self.assertEqual(self.wiz.eval("i"), "Entering insert mode.")
        self.wiz.send(": main pop command @ ;")
        self.wiz.send(".")
        self.assertEqual(self.wiz.eval("c"), "Compiler done.")
        self.assertEqual(self.wiz.eval("q"), "Editor exited.")

        # Drop it so it doesn't show up as Carrying: in "look me".
        self.assertEqual(self.wiz.eval("drop cmdname.muf"), "Dropped.")

        # Normally the command name is "how" plus "(MPI)".
        have = self.mpi(f"{{muf:#{dbref},}}")
        want = "(@Desc)(MPI)"
        self.assertEqual(have, want)

        # A 4093-character "how" plus "(MPI)" is longer than the buffer.
        have = self.mpi(f"{{commas:{{left:x,4093,x}},,how,{{muf:#{dbref},}}}}")
        want = "x" * 512 + "(MPI)"
        self.assertEqual(have, want)

    def test_bug_SB004_mpi_dangling_variable(self):
        """
        {with} and other functions that define variables register a buffer in
        their own stack frame, and many of their error paths returned without
        removing it. Now mesg_parse handles cleaning up the variables instead of
        relying on every function to do it correctly.
        """

        # Variables work normally. {set} returns the value it sets.
        self.assertEqual(self.mpi("{with:x,1,{&x}{set:x,2}{&x}}"), "122")

        # {with} left "how" dangling on abort:
        #   - {with} registers "how", pointing into its own stack frame.
        #   - {nosuch} fails and {with} aborts, leaving "how" dangling.
        #   - {null} is a parsep/preparse function; the outer mesg_parse() then
        #     calls get_mvar("how") for its error message.
        #
        # In the old code, this would cause mesg_parse to read from the old
        # stack frame. Now {with}'s "how" is gone, and it finds the correct
        # (@Desc) "how".
        #
        # {null}'s mesg_parse() will try to read "how" and trigger the ASan
        # error if the SB004 fix regresses.
        have = self.mpi("{null:{with:how,{nosuch},z}}")
        want = " {nosuch}: Unrecognized function.\r\n {WITH} (arg 2)\r\n(@Desc) {NULL} (arg 1)"
        self.assertEqual(have, want)

    def test_fold(self):
        """Test MPI {fold} / mfn_fold()"""

        #
        # {fold:accvar,itemvar,list,expr[,sep]}
        #
        # The "Too many variables" limit is not covered: reaching it trips
        # #SB006.
        #

        with self.subTest("expr combines the result so far with each item"):
            have = self.mpi("{fold:a,b,{mklist:1,2,3},{&a}+{&b}}")
            want = "1+2+3"
            self.assertEqual(have, want)

        with self.subTest("accvar is the result so far, itemvar the item"):
            have = self.mpi("{fold:a,b,{mklist:x,y,z},{&b}{&a}}")
            want = "zyx"
            self.assertEqual(have, want)

        with self.subTest("Summing a list"):
            have = self.mpi("{fold:a,b,{mklist:1,2,3,4},{add:{&a},{&b}}}")
            want = "10"
            self.assertEqual(have, want)

        with self.subTest("The result of the last pass is returned"):
            have = self.mpi("{fold:a,b,{mklist:1,2,3},{&b}}")
            want = "3"
            self.assertEqual(have, want)

        with self.subTest("Variable names are evaluated"):
            have = self.mpi("{fold:{lit:a},{lit:b},{mklist:1,2},{&a}+{&b}}")
            want = "1+2"
            self.assertEqual(have, want)

        #
        # Short lists
        #

        with self.subTest("One item is returned without evaluating expr"):
            have = self.mpi("{fold:a,b,only,{nosuch}}")
            want = "only"
            self.assertEqual(have, want)

        with self.subTest("An empty list gives empty output"):
            have = self.mpi("[{fold:a,b,,X}]")
            want = "[]"
            self.assertEqual(have, want)

        #
        # Separators
        #

        with self.subTest("A one-character separator"):
            have = self.mpi("{fold:a,b,1;2;3,{&a}+{&b},;}")
            want = "1+2+3"
            self.assertEqual(have, want)

        with self.subTest("A multi-character separator"):
            have = self.mpi("{fold:a,b,1::2::3,{&a}+{&b},::}")
            want = "1+2+3"
            self.assertEqual(have, want)

        with self.subTest("The separator is evaluated"):
            have = self.mpi("{fold:a,b,1;2;3,{&a}+{&b},{lit:;}}")
            want = "1+2+3"
            self.assertEqual(have, want)

        with self.subTest("The separator is not stripped"):
            have = self.mpi("{fold:a,b,{mklist:1,2},X, }")
            want = "1\r\n2"
            self.assertEqual(have, want)

        with self.subTest("An empty separator is an error"):
            have = self.mpi("{fold:a,b,1;2,X,}")
            want = "(@Desc) {FOLD}: Can't use Null seperator string"
            self.assertEqual(have, want)

        #
        # Items
        #

        with self.subTest("A leading separator gives an empty first item"):
            have = self.mpi("{fold:a,b,{nl}1{nl}2,[{&a}+{&b}]}")
            want = "[[+1]+2]"
            self.assertEqual(have, want)

        with self.subTest("A trailing separator does not add an item"):
            have = self.mpi("{fold:a,b,1{nl}2{nl},[{&a}+{&b}]}")
            want = "[1+2]"
            self.assertEqual(have, want)

        with self.subTest("Two separators in a row give an empty item"):
            have = self.mpi("{fold:a,b,1{nl}{nl}2,[{&a}+{&b}]}")
            want = "[[1+]+2]"
            self.assertEqual(have, want)

        with self.subTest("The list is not stripped"):
            have = self.mpi("{fold:a,b, 1{nl}2 ,[{&a}+{&b}]}")
            want = "[ 1+2 ]"
            self.assertEqual(have, want)

        with self.subTest("An escaped comma stays in the item"):
            have = self.mpi("{fold:a,b,1\\,5{nl}2,{&a}+{&b}}")
            want = "1,5+2"
            self.assertEqual(have, want)

        #
        # Variables
        #

        with self.subTest("The variables are gone afterwards"):
            have = self.mpi("{fold:a,b,{mklist:1,2},{&a}}{&a}")
            want = "(@Desc) {&a}: Unrecognized variable."
            self.assertEqual(have, want)

        with self.subTest("accvar hides an outer variable, which comes back"):
            have = self.mpi("{with:a,X,{fold:a,b,{mklist:1,2},{&a}{&b}}{&a}}")
            want = "12X"
            self.assertEqual(have, want)

        with self.subTest("The same name twice finds itemvar"):
            have = self.mpi("{fold:a,a,{mklist:1,2,3},{&a}}")
            want = "3"
            self.assertEqual(have, want)

        with self.subTest("An empty accvar name is accepted"):
            have = self.mpi("{fold:,b,{mklist:1,2},[{&b}]}")
            want = "[2]"
            self.assertEqual(have, want)

        with self.subTest("Setting accvar in expr does not carry to the next pass"):
            # Each pass resets accvar to the result so far, so the {set} is
            # lost. If it carried over, the result would be "Z3".
            have = self.mpi("{fold:a,b,{mklist:1,2,3},{&a}{&b}{null:{set:a,Z}}}")
            want = "123"
            self.assertEqual(have, want)

        with self.subTest("A 16-character variable name, the longest allowed"):
            # {&name} can't reach a name this long, so use {v:name}.
            have = self.mpi("{fold:abcdefghijklmnop,b,{mklist:1,2},{v:abcdefghijklmnop}}")
            want = "1"
            self.assertEqual(have, want)

        with self.subTest("A 17-character accvar name is an error"):
            have = self.mpi("{fold:abcdefghijklmnopq,b,{mklist:1,2},X}")
            want = "(@Desc) {FOLD}: Variable name too long."
            self.assertEqual(have, want)

        with self.subTest("A 17-character itemvar name is an error"):
            have = self.mpi("{fold:a,abcdefghijklmnopq,{mklist:1,2},X}")
            want = "(@Desc) {FOLD}: Variable name too long."
            self.assertEqual(have, want)

        #
        # Errors in the arguments
        #

        for name, expr, arg in (
            ("accvar", "{fold:{nosuch},b,1{nl}2,X}", 1),
            ("itemvar", "{fold:a,{nosuch},1{nl}2,X}", 2),
            ("list", "{fold:a,b,{nosuch},X}", 3),
            ("expr", "{fold:a,b,1{nl}2,{nosuch}}", 4),
            ("separator", "{fold:a,b,1;2,X,{nosuch}}", 5),
        ):
            with self.subTest(f"An error in the {name} aborts {{fold}}"):
                have = self.mpi(expr)
                want = (
                    "(@Desc) {nosuch}: Unrecognized function.\r\n"
                    f"(@Desc) {{FOLD}} (arg {arg})"
                )
                self.assertEqual(have, want)

        with self.subTest("An error in expr on a later pass aborts {fold}"):
            # The first two passes succeed; the third fails.
            have = self.mpi("{fold:a,b,1{nl}2{nl}3{nl}4,{if:{eq:{&b},4},{nosuch},{&a}+{&b}}}")
            want = (
                "(@Desc) {nosuch}: Unrecognized function.\r\n"
                "(@Desc) {IF} (arg 2)\r\n"
                "(@Desc) {FOLD} (arg 4)"
            )
            self.assertEqual(have, want)

        with self.subTest("An error in expr stops the rest of the message"):
            have = self.mpi("before{fold:a,b,1{nl}2,{nosuch}}after")
            want = (
                "(@Desc) {nosuch}: Unrecognized function.\r\n"
                "(@Desc) {FOLD} (arg 4)"
            )
            self.assertEqual(have, want)

        #
        # Limits
        #

        with self.subTest("512 items, the most it takes"):
            # {subst} turns 511 "x" into "1\r", then a last "1" is appended.
            have = self.mpi("{fold:a,b,{subst:{left:x,511,x},x,1{nl}}1,{add:{&a},{&b}}}")
            want = "512"
            self.assertEqual(have, want)

        with self.subTest("513 items is an error"):
            have = self.mpi("{fold:a,b,{subst:{left:x,512,x},x,1{nl}}1,{add:{&a},{&b}}}")
            want = "(@Desc) {FOLD}: Iteration limit exceeded"
            self.assertEqual(have, want)

        with self.subTest("A result that outgrows the buffer is cut off"):
            # Doubling 2048 characters would give 4096; the buffer holds 4095.
            have = self.mpi("{strlen:{fold:a,b,{mklist:{left:x,2048,x},1},{&a}{&a}}}")
            want = "4095"
            self.assertEqual(have, want)

        with self.subTest("Too few arguments"):
            have = self.mpi("{fold:a,b,{mklist:1,2}}")
            want = "(@Desc) {FOLD}: Too few arguments"
            self.assertEqual(have, want)

        with self.subTest("Too many arguments"):
            have = self.mpi("{fold:a,b,{mklist:1,2},X,{nl},extra}")
            want = "(@Desc) {FOLD}: Too many arguments"
            self.assertEqual(have, want)

    def test_bug_SB050_mpi_fold_ignores_body_error(self):
        """
        {fold} checked the wrong variable after evaluating its expression
        (arg 4), so an error there was ignored: the loop carried on and the
        message succeeded with a wrong value. Now {fold} aborts, as {foreach}
        and {for} do when their bodies fail.
        """

        # A working {fold} is unchanged.
        have = self.mpi("before{fold:a,b,{mklist:1,2,3},{v:a}+{v:b}}after")
        self.assertEqual(have, "before1+2+3after")

        # {foreach} aborts when its body fails; {fold} should do the same.
        have = self.mpi("before{foreach:x,{mklist:1,2},{nosuch}}after")
        want = "(@Desc) {nosuch}: Unrecognized function.\r\n(@Desc) {FOREACH} (arg 3)"
        self.assertEqual(have, want)

        # The old code returned "before1after".
        have = self.mpi("before{fold:a,b,{mklist:1,2},{nosuch}}after")
        want = "(@Desc) {nosuch}: Unrecognized function.\r\n(@Desc) {FOLD} (arg 4)"
        self.assertEqual(have, want)

        # A failure partway through the list, inside {if}. The old code left
        # the accumulator empty and returned "before+3after".
        have = self.mpi("before{fold:a,b,{mklist:1,2,3},{if:{eq:{v:b},2},{nosuch},{v:a}+{v:b}}}after")
        want = (
            "(@Desc) {nosuch}: Unrecognized function.\r\n"
            "(@Desc) {IF} (arg 2)\r\n"
            "(@Desc) {FOLD} (arg 4)"
        )
        self.assertEqual(have, want)
