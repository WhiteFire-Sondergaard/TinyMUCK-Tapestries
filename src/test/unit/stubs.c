#include "copyright.h"
/* SPDX-FileCopyrightText: 2026 Verenyx */

/*
 * Link stubs for symbols that the source files under test reference but that
 * live elsewhere in netmuck. They let a single source file be linked into a
 * test binary without the rest of the server.
 *
 * None of these are expected to be reached by the code under test; each one
 * fails the current test if it is. If a test needs real behaviour, replace the
 * stub with a cmocka mock (will_return()/mock()).
 */
#include "unit.h"

#include "config.h"
#include "db.h"
#include "props.h"
#include "externs.h"

/* db.c */
struct object* db = NULL;

/* stringutil.c dependencies */
const char*
envpropstr(dbref* where, const char* propname)
{
    (void)where;
    (void)propname;
    fail_msg("unexpected call to stub envpropstr()");
    return NULL;
}

int genderof(dbref player)
{
    (void)player;
    fail_msg("unexpected call to stub genderof()");
    return 0;
}

const char*
get_property_class(dbref player, const char* type)
{
    (void)player;
    (void)type;
    fail_msg("unexpected call to stub get_property_class()");
    return NULL;
}

const char*
uncompress(const char* s)
{
    (void)s;
    fail_msg("unexpected call to stub uncompress()");
    return NULL;
}
