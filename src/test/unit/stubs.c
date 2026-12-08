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
