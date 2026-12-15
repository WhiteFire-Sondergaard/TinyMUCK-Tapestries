#include "config.h"
#include "db.h"
#include "params.h"
#include "tune.h"
#include "interface.h"
#include "externs.h"

#include <assert.h>
#include <crypt.h>
#include <stdarg.h>

static struct object objects[32];
struct object* db = objects;
dbref db_top;
dbref tp_player_start = 0;
int tp_start_pennies = 50;

static char notices[32][BUFFER_LEN];
static int logged;

int number(const char* value)
{
    char* end;

    strtol(value, &end, 10);
    return end != value && *end == '\0';
}

dbref new_object(void)
{
    dbref object = db_top++;

    assert(db_top <= 32);
    memset(&db[object], 0, sizeof db[object]);
    db[object].contents = NOTHING;
    db[object].next = NOTHING;
    db[object].exits = NOTHING;
    return object;
}

void panic(const char* message)
{
    fprintf(stderr, "%s\n", message);
    abort();
}

int notify(dbref player, const char* message)
{
    snprintf(notices[player], sizeof notices[player], "%s", message);
    return 1;
}

void log_status(char* format, ...)
{
    char message[BUFFER_LEN];
    va_list args;

    va_start(args, format);
    vsnprintf(message, sizeof message, format, args);
    va_end(args);
    assert(!strstr(message, "$2"));
    logged++;
}

static dbref
fixture_player(const char* name, int wizard, const char* hash)
{
    dbref player = new_object();

    NAME(player) = alloc_string(name);
    FLAGS(player) = TYPE_PLAYER | (wizard ? WIZARD : 0);
    OWNER(player) = player;
    assert(set_password_hash(player, hash));
    add_player(player);
    return player;
}

static void
reject_login_hash(const char* stored)
{
    dbref player;

    for (player = 1; player <= 4; player += 3) {
        const char* saved = DBFETCH(player)->sp.player.password;
        char target[16];

        snprintf(target, sizeof target, "#%d", player);
        DBFETCH(player)->sp.player.password = stored;
        assert(!check_password(player, NULL));
        assert(!check_password(player, ""));
        assert(!check_password(player, "registration-password"));
        assert(!check_password(player, "password"));
        assert(connect_player(NAME(player), "") == NOTHING);
        assert(connect_player(NAME(player), "registration-password") == NOTHING);
        assert(connect_player(target, "password") == NOTHING);
        if (stored) {
            assert(!check_password(player, stored));
            assert(connect_player(NAME(player), stored) == NOTHING);
        }
        DBFETCH(player)->sp.player.password = saved;
    }
}

static void
reject_hash(const char* hash)
{
    const char* old = DBFETCH(4)->sp.player.password;
    dbref top = db_top;
    dbref contents = DBFETCH(tp_player_start)->contents;
    object_flag_type flags = FLAGS(4);
    int old_logged = logged;

    assert(!ok_password_hash(hash));
    assert(!set_password_hash(4, hash));
    assert(create_player_hashed("Rejected", hash) == NOTHING);
    do_newpassword(2, "#hash Victim", hash);
    assert(strstr(notices[2], "Bad password hash"));
    do_pcreate(2, "#hash Rejected", hash);
    assert(strstr(notices[2], "Bad password hash"));
    assert(DBFETCH(4)->sp.player.password == old);
    assert(FLAGS(4) == flags);
    assert(db_top == top);
    assert(DBFETCH(tp_player_start)->contents == contents);
    assert(logged == old_logged);
    assert(lookup_player("Rejected") == NOTHING);
    reject_login_hash(hash);
}

static void
test_log_redaction(void)
{
    static const struct {
        const char* command;
        const char* expected;
    } cases[] = {
        { "@password old-secret=new-secret", "@password [Password Redacted]" },
        { "@Pa old-secret=new-secret", "@Pa [Password Redacted]" },
        { "@password old-secret", "@password [Password Redacted]" },
        { "@newpassword Victim=new-secret", "@newpassword Victim=[Password Redacted]" },
        { "@pcreate Imported=new-secret", "@pcreate Imported=[Password Redacted]" },
        { "@pcreate #hash Imported=$2b$12$hash-data",
            "@pcreate #hash Imported=[Password Redacted]" },
        { "@newpassword #hash Victim=$2b$12$hash-data",
            "@newpassword #hash Victim=[Password Redacted]" },
        { " \t!@Pc\t#hash Imported = new-secret",
            " \t!@Pc\t#hash Imported =[Password Redacted]" },
        { "@pcreate malformed-secret", "@pcreate [Password Redacted]" },
        { "@newpassword Victim=", "@newpassword Victim=[Password Redacted]" },
        { "@Ne Victim=new-secret", "@Ne Victim=[Password Redacted]" },
        { "@force Wizard=@password old-secret=new-secret",
            "@force Wizard=@password [Password Redacted]" },
        { "@fo Wizard = !@pcreate #hash Imported=hash-data",
            "@fo Wizard = !@pcreate #hash Imported=[Password Redacted]" },
        { "@force Wizard=@force Wizard=@newpassword Victim=new-secret",
            "@force Wizard=@force Wizard=@newpassword Victim=[Password Redacted]" },
        { "say @password old=new", "say @password old=new" },
        { "@pecho Victim=ordinary text", "@pecho Victim=ordinary text" },
        { "@force Wizard=say ordinary text", "@force Wizard=say ordinary text" },
        { "@password", "@password" },
        { "", "" }
    };
    char command[BUFFER_LEN], output[BUFFER_LEN];
    char small[1] = { 'x' };
    size_t i;
    const char* result;

    for (i = 0; i < sizeof cases / sizeof *cases; i++) {
        strcpy(command, cases[i].command);
        result = redact_password_command(command, output, sizeof output);
        assert(!strcmp(result, cases[i].expected));
        assert(!strcmp(command, cases[i].command));
    }

    /* A long prefix must not crowd the marker out of the logging buffer. */
    memset(command, 'x', sizeof command);
    memcpy(command, "@pcreate ", 9);
    strcpy(command + sizeof command - 12, "=new-secret");
    result = redact_password_command(command, output, sizeof output);
    assert(strlen(result) == sizeof output - 1);
    assert(!strcmp(result + strlen(result) - strlen("[Password Redacted]"),
        "[Password Redacted]"));
    assert(!strstr(result, "new-secret"));
    result = redact_password_command("@password old=new", small, sizeof small);
    assert(!strcmp(result, "[Password Redacted]") && small[0] == 'x');
}

int main(int argc, char** argv)
{
    static const char* prefixes[] = { "$2a$", "$2b$", "$2y$" };
    static const char* invalid[] = {
        NULL, "", "!", "!disabled", "plaintext", "*0", "*1", "abJnggxhB/yWI",
        "$1$salt$qJH7.N4xYta3aEG/dfqo/0", "$6$salt$invalid"
    };
    const char* password = "registration-password";
    char hash[61], altered[64], setting[30];
    const char* result;
    dbref created, top;
    int i, cost, before;

    test_log_redaction();
    result = crypt(password, "$2b$10$......................");
    assert(result && strlen(result) == 60);
    strcpy(hash, result);
    assert(new_object() == 0);
    FLAGS(0) = TYPE_ROOM;
    assert(fixture_player("God", TRUE, hash) == 1);
    assert(fixture_player("Wizard", TRUE, hash) == 2);
    assert(fixture_player("Ordinary", FALSE, hash) == 3);
    assert(fixture_player("Victim", FALSE, hash) == 4);
    assert(fixture_player("OtherWizard", TRUE, hash) == 5);

    /* Exercise every supported prefix and cost through the actual login path. */
    for (i = 0; i < 3; i++) {
        for (cost = 10; cost <= 12; cost++) {
            snprintf(setting, sizeof setting, "%s%02d$......................",
                prefixes[i], cost);
            result = crypt(password, setting);
            assert(result && strlen(result) == 60);
            strcpy(hash, result);
            FLAGS(4) &= ~OBJECT_CHANGED;
            do_newpassword(2, "#hash\t  Victim", hash);
            assert(!strcmp(notices[2], "Password changed."));
            assert(!strcmp(DBFETCH(4)->sp.player.password, hash));
            assert(FLAGS(4) & OBJECT_CHANGED);
            assert(connect_player("Victim", password) == 4);
        }
    }
    assert(!check_password(4, "wrong-password"));
    assert(!check_password(4, hash)); /* A hash is not a login credential. */

    {
        const char* saved = DBFETCH(4)->sp.player.password;
        char empty_hash[61];

        result = crypt("", "$2b$10$......................");
        assert(result && strlen(result) == 60);
        strcpy(empty_hash, result);
        assert(ok_password_hash(empty_hash));
        DBFETCH(4)->sp.player.password = empty_hash;
        assert(!check_password(4, ""));
        assert(connect_player("Victim", "") == NOTHING);
        DBFETCH(4)->sp.player.password = saved;
    }

    for (i = 0; i < (int)(sizeof invalid / sizeof *invalid); i++) {
        reject_hash(invalid[i]);
    }
    assert(!ok_password_hash(NULL));
    for (i = 0; i < 60; i++) {
        strcpy(altered, hash);
        altered[i] = '\0';
        reject_hash(altered);
    }
    snprintf(altered, sizeof altered, "%sx", hash);
    reject_hash(altered);
    strcpy(altered, hash);
    altered[2] = 'x';
    reject_hash(altered);
    strcpy(altered, hash);
    altered[4] = '0';
    altered[5] = '9';
    reject_hash(altered);
    strcpy(altered, hash);
    altered[5] = '3';
    reject_hash(altered);
    altered[4] = '3';
    altered[5] = '1';
    reject_hash(altered);
    for (i = 7; i < 60; i++) {
        strcpy(altered, hash);
        altered[i] = '!';
        reject_hash(altered);
    }
    strcpy(altered, hash);
    altered[28] = '/'; /* Nonzero unused salt bits. */
    reject_hash(altered);
    strcpy(altered, hash);
    altered[59] = '/'; /* Nonzero unused checksum bits. */
    reject_hash(altered);

    top = db_top;
    do_pcreate(2, "#hash", hash);
    do_pcreate(2, "#hash Victim", hash);
    assert(db_top == top);
    assert(!strcmp(notices[2], "Create failed."));

    before = logged;
    do_pcreate(3, "#hash Forbidden", hash);
    do_newpassword(3, "#hash Victim", hash);
    assert(strstr(notices[3], "Only a Wizard"));
    FLAGS(3) = TYPE_THING | WIZARD;
    do_pcreate(3, "#hash Forbidden", hash);
    do_newpassword(3, "#hash Victim", hash);
    assert(strstr(notices[3], "Only a Wizard"));
    FLAGS(3) = TYPE_PLAYER;
    FLAGS(2) |= QUELL;
    do_pcreate(2, "#hash Forbidden", hash);
    do_newpassword(2, "#hash Victim", hash);
    FLAGS(2) &= ~QUELL;
    assert(lookup_player("Forbidden") == NOTHING && db_top == top);
    do_newpassword(2, "#hash God", hash);
    assert(strstr(notices[2], "God's password"));
    do_newpassword(2, "#hash OtherWizard", hash);
    assert(strstr(notices[2], "Only God"));
    do_newpassword(2, "#hash Missing", hash);
    assert(!strcmp(notices[2], "No such player."));
    do_newpassword(2, "#hashVictim", hash);
    assert(!strcmp(notices[2], "No such player."));
    assert(logged == before);
    do_newpassword(1, "#hash OtherWizard", hash);
    assert(!strcmp(DBFETCH(5)->sp.player.password, hash));

    do_pcreate(2, "#hash Imported", hash);
    created = lookup_player("Imported");
    assert(created == top);
    assert(!strcmp(DBFETCH(created)->sp.player.password, hash));
    assert(connect_player("Imported", password) == created);
    assert(DBFETCH(created)->location == tp_player_start);
    assert(DBFETCH(created)->sp.player.home == tp_player_start);
    assert(DBFETCH(created)->sp.player.pennies == tp_start_pennies);
    assert(DBFETCH(tp_player_start)->contents == created);
    assert(FLAGS(created) & OBJECT_CHANGED);
    assert(FLAGS(tp_player_start) & OBJECT_CHANGED);

    do_pcreate(2, "Plaintext", password);
    created = lookup_player("Plaintext");
    assert(created != NOTHING);
    assert(strcmp(DBFETCH(created)->sp.player.password, password));
    assert(connect_player("Plaintext", password) == created);
    do_newpassword(2, "Plaintext", "replacement");
    assert(connect_player("Plaintext", "replacement") == created);
    before = logged;
    const char* saved = DBFETCH(created)->sp.player.password;
    object_flag_type saved_flags = FLAGS(created);
    do_newpassword(2, "Plaintext", "");
    assert(!strcmp(notices[2], "Bad password"));
    assert(DBFETCH(created)->sp.player.password == saved);
    assert(FLAGS(created) == saved_flags && logged == before);
    assert(!check_password(created, ""));
    assert(connect_player("Plaintext", "") == NOTHING);
    assert(check_password(created, "replacement"));
    do_newpassword(2, "Plaintext", "bad password");
    assert(!strcmp(notices[2], "Bad password"));
    assert(check_password(created, "replacement"));
    do_newpassword(2, "Plaintext", hash);
    assert(strcmp(DBFETCH(created)->sp.player.password, hash));
    assert(check_password(created, hash)); /* No flag still means plaintext. */

    clear_players();
    for (i = 1; i < db_top; i++) {
        free((void*)NAME(i));
        free((void*)DBFETCH(i)->sp.player.password);
    }
    puts("password hash tests passed");
    return 0;
}
