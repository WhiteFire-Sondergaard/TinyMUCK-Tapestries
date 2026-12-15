#include "config.h"
#include "db.h"
#include "props.h"
#include "externs.h"
#include "tune.h"
#include "interp.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>

extern int sanity_violated;
extern short db_conversion_flag;

int main(int argc, char** argv)
{
    assert(argc == 2);
    int expected_programs = atoi(argv[1]);
    assert(expected_programs == 10 || expected_programs == 33);
    current_systime = time(NULL);
    init_descriptor_lookup();
    init_descr_count_lookup();
    db_conversion_flag = 1;
    assert(init_game("data/std-db.db", "data/harness.db") == 0);
    sanity(NOTHING);
    assert(!sanity_violated);
    assert(db_top == (expected_programs == 10 ? 17 : 41));
    assert(tp_player_start == 2);
    dbref editor = get_property_dbref(0, "_reg/lib/editor");
    assert(editor >= 0 && Typeof(editor) == TYPE_PROGRAM && !strcmp(NAME(editor), "lib-editor"));
    assert(strcmp(DBFETCH(1)->sp.player.password, "!") == 0);
    add_property(2, "utf8-test", "Caf\303\251", 0);
    assert(!strcmp(get_property_class(2, "utf8-test"), "Caf\303\251"));

    int programs = 0, failures = 0;
    for (dbref i = 0; i < db_top; i++) {
        if (Typeof(i) != TYPE_PROGRAM) {
            continue;
        }
        programs++;
        DBFETCH(i)->sp.program.first = read_program(i);
        do_compile(GOD, i);
        if (!DBFETCH(i)->sp.program.siz) {
            fprintf(stderr, "Seed program #%d (%s) did not compile; inspect logs/muf.\n", i, NAME(i));
            failures++;
        }
    }
    assert(programs == expected_programs);
    if (failures) {
        return 1;
    }

    char out[] = "out";
    process_command(GOD, out);
    assert(DBFETCH(GOD)->location == 3);

    char registration[] = "@register #2=seed-test";
    process_command(GOD, registration);
    assert(get_property_dbref(0, "_reg/seed-test") == 2);

    char edit[] = "lsedit #2=seed-test-list";
    process_command(GOD, edit);
    assert(FLAGS(GOD) & READMODE);
    handle_read_event(GOD, "A line from the seed integration test.");
    assert(FLAGS(GOD) & READMODE);
    handle_read_event(GOD, ".end");
    assert(!(FLAGS(GOD) & READMODE));
    const char* saved = get_property_class(2, "seed-test-list#/1");
    assert(saved && !strcmp(saved, "A line from the seed integration test."));
    if (expected_programs == 33) {
        int helper_checks = 0;
        for (dbref i = 0; i < db_top; i++) {
            if (Typeof(i) != TYPE_PROGRAM) {
                continue;
            }
            if (!strcmp(NAME(i), "def-pmatch")) {
                strcpy(match_args, "SeedWizard");
                struct inst* result = interp(GOD, DBFETCH(GOD)->location, i, GOD,
                    PREEMPT, STD_HARDUID, 1);
                assert(result && result->type == PROG_OBJECT && result->data.objref == GOD);
                CLEAR(result);
                helper_checks++;
            } else if (!strcmp(NAME(i), ".sls.muf")) {
                strcpy(match_args, "   seed helper");
                struct inst* result = interp(GOD, DBFETCH(GOD)->location, i, GOD,
                    PREEMPT, STD_HARDUID, 1);
                assert(result && result->type == PROG_STRING && result->data.string);
                assert(!strcmp(result->data.string->data, "seed helper"));
                CLEAR(result);
                helper_checks++;
            }
        }
        assert(helper_checks == 2);
    }
    sanity(NOTHING);
    assert(!sanity_violated);
    puts("Seed loader, sanity, all programs, out, @register, and lsedit passed.");
    return 0;
}
