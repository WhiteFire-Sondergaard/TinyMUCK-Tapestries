#include "copyright.h"
/* SPDX-FileCopyrightText: 2026 Verenyx */

/*
 * Unit tests for stringutil.c.
 */
#include "unit.h"

#include <string.h>

#include "config.h"
#include "db.h"
#include "externs.h"

/*
 * buf_append()
 *
 * Contract: appends str to the NUL-terminated buf (total size buf_size) only
 * if the result, including its terminator, fits. Otherwise buf is unchanged.
 * Returns 1 on append, 0 on refusal.
 */

static void
test_buf_append_to_empty(void** state)
{
    char buf[8] = "";

    (void)state;
    assert_int_equal(buf_append(buf, "abc", sizeof(buf)), 1);
    assert_string_equal(buf, "abc");
}

static void
test_buf_append_concatenates(void** state)
{
    char buf[16] = "foo";

    (void)state;
    assert_int_equal(buf_append(buf, "bar", sizeof(buf)), 1);
    assert_int_equal(buf_append(buf, "baz", sizeof(buf)), 1);
    assert_string_equal(buf, "foobarbaz");
}

static void
test_buf_append_exact_fill(void** state)
{
    /* 3 + 4 = 7 chars + NUL = 8: exactly fills the buffer. */
    char buf[8] = "abc";

    (void)state;
    assert_int_equal(buf_append(buf, "defg", sizeof(buf)), 1);
    assert_string_equal(buf, "abcdefg");
}

static void
test_buf_append_one_over_is_refused(void** state)
{
    /* 3 + 5 = 8 chars: no room for the NUL. */
    char buf[8] = "abc";

    (void)state;
    assert_int_equal(buf_append(buf, "defgh", sizeof(buf)), 0);
    assert_string_equal(buf, "abc");
}

static void
test_buf_append_full_buffer_refuses_more(void** state)
{
    char buf[4] = "abc";

    (void)state;
    assert_int_equal(buf_append(buf, "d", sizeof(buf)), 0);
    assert_string_equal(buf, "abc");
}

static void
test_buf_append_all_or_nothing(void** state)
{
    /*
     * An oversized append must not write a partial prefix. Fill the tail
     * with a sentinel and check that no byte past the original terminator
     * was touched.
     */
    char buf[8];

    (void)state;
    memset(buf, 'X', sizeof(buf));
    strcpy(buf, "ab");
    assert_int_equal(buf_append(buf, "cdefghij", sizeof(buf)), 0);
    assert_string_equal(buf, "ab");
    assert_memory_equal(buf + 3, "XXXXX", 5);
}

static void
test_buf_append_empty_string(void** state)
{
    char buf[4] = "abc";

    (void)state;
    /* Appending "" to a full buffer still fits: 3 + 0 < 4. */
    assert_int_equal(buf_append(buf, "", sizeof(buf)), 1);
    assert_string_equal(buf, "abc");
}

static void
test_buf_append_buffer_len(void** state)
{
    /* Callers in mfuns2.c pass BUFFER_LEN; check the boundary at that size. */
    static char buf[BUFFER_LEN];
    char chunk[BUFFER_LEN];

    (void)state;
    buf[0] = '\0';
    memset(chunk, 'a', BUFFER_LEN - 2);
    chunk[BUFFER_LEN - 2] = '\0';
    assert_int_equal(buf_append(buf, chunk, BUFFER_LEN), 1);
    assert_int_equal(buf_append(buf, "b", BUFFER_LEN), 1);
    assert_int_equal(strlen(buf), BUFFER_LEN - 1);
    assert_int_equal(buf_append(buf, "c", BUFFER_LEN), 0);
    assert_int_equal(strlen(buf), BUFFER_LEN - 1);
}

int main(int argc, char** argv)
{
    const struct CMUnitTest tests[] = {
        cmocka_unit_test(test_buf_append_to_empty),
        cmocka_unit_test(test_buf_append_concatenates),
        cmocka_unit_test(test_buf_append_exact_fill),
        cmocka_unit_test(test_buf_append_one_over_is_refused),
        cmocka_unit_test(test_buf_append_full_buffer_refuses_more),
        cmocka_unit_test(test_buf_append_all_or_nothing),
        cmocka_unit_test(test_buf_append_empty_string),
        cmocka_unit_test(test_buf_append_buffer_len),
    };

    (void)argc;
    (void)argv;
    return cmocka_run_group_tests_name("stringutil", tests, NULL, NULL);
}
