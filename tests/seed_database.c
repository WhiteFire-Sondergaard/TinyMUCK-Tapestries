#include "config.h"
#include "db.h"
#include "props.h"
#include "externs.h"
#include "tune.h"
#include <assert.h>
#include <string.h>

extern int sanity_violated;
extern short db_conversion_flag, db_decompression_flag;

int main(int argc, char** argv)
{
    assert(argc == 1);
    current_systime = time(NULL);
    init_descriptor_lookup();
    init_descr_count_lookup();
    db_conversion_flag = 1;
    db_decompression_flag = 0;
    assert(init_game("data/std-db.db", "data/harness.db") == 0);
    sanity(NOTHING);
    assert(!sanity_violated);
    assert(db_top == 17);
    assert(tp_player_start == 2);
    assert(get_property_dbref(0, "_reg/lib/editor") == 11);
    assert(strcmp(DBFETCH(1)->sp.player.password, "!") == 0);

    for (dbref i = 0; i < db_top; i++) {
        if (Typeof(i) != TYPE_PROGRAM) {
            continue;
        }
        DBFETCH(i)->sp.program.first = read_program(i);
        do_compile(GOD, i);
        if (!DBFETCH(i)->sp.program.siz) {
            fprintf(stderr, "Seed program #%d (%s) did not compile; inspect logs/muf.\n", i, NAME(i));
            return 1;
        }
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
    assert(saved && !strcmp(uncompress(saved), "A line from the seed integration test."));
    sanity(NOTHING);
    assert(!sanity_violated);
    puts("Seed loader, sanity, all programs, out, @register, and lsedit passed.");
    return 0;
}
