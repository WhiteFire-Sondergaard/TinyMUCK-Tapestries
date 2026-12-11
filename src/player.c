/* $Header: /home/foxen/CR/FB/src/RCS/player.c,v 1.1 1996/06/12 02:46:29 foxen Exp $ */

/*
 * $Log: player.c,v $
 * Revision 1.1  1996/06/12 02:46:29  foxen
 * Initial revision
 *
 * Revision 5.14  1994/03/14  12:20:58  foxen
 * Fb5.20 release checkpoint.
 *
 * Revision 5.13  1994/01/18  20:52:20  foxen
 * Version 5.15 release.
 *
 * Revision 5.12  1994/01/06  03:12:12  foxen
 * version 5.12
 *
 * Revision 5.1  1993/12/17  00:07:33  foxen
 * initial revision.
 *
 * Revision 1.6  90/09/28  12:24:42  rearl
 * Added check for NULL in add_hash().
 *
 * Revision 1.5  90/09/18  08:01:03  rearl
 * Hash functions introduced for player lookup.
 *
 * Revision 1.4  90/09/16  04:42:39  rearl
 * Preparation code added for disk-based MUCK.
 *
 * Revision 1.3  90/08/27  03:32:10  rearl
 * Minor initialization stuff for newly created players.
 *
 * Revision 1.2  90/08/11  04:07:12  rearl
 * *** empty log message ***
 *
 * Revision 1.1  90/07/19  23:03:57  casie
 * Initial revision
 *
 *
 */

#include "copyright.h"
#include "config.h"

#include "db.h"
#include "params.h"
#include "tune.h"
#include "interface.h"
#include "externs.h"

/* #include <xcrypt.h> */
#include <crypt.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <fcntl.h>

static hash_tab player_list[PLAYER_HASH_SIZE];

dbref lookup_player(const char* name)
{
    hash_data* hd;

    if ((hd = find_hash(name, player_list, PLAYER_HASH_SIZE)) == NULL) {
        return NOTHING;
    } else {
        return (hd->dbval);
    }
}

dbref connect_player(const char* name, const char* password)
{
    dbref player;

    if (*name == '#' && number(name + 1) && atoi(name + 1)) {
        player = (dbref)atoi(name + 1);
        if ((player < 0) || (player >= db_top) || (Typeof(player) != TYPE_PLAYER)) {
            player = NOTHING;
        }
    } else {
        player = lookup_player(name);
    }

    if (player == NOTHING) {
        return NOTHING;
    }

    if (DBFETCH(player)->sp.player.password
        && *DBFETCH(player)->sp.player.password
        && !check_password(player, password)) {
        return NOTHING;
    }

    return player;
}

static dbref
create_player_internal(const char* name, const char* password, int hashed)
{
    dbref player;

    if (!ok_player_name(name) || !(hashed ? ok_password_hash(password) : ok_password(password))) {
        return NOTHING;
    }

    /* else he doesn't already exist, create him */
    player = new_object();

    /* initialize everything */
    NAME(player) = alloc_string(name);
    DBFETCH(player)->location = tp_player_start; /* home */
    FLAGS(player) = TYPE_PLAYER | PCREATE_FLAGS;
    OWNER(player) = player;
    DBFETCH(player)->sp.player.home = tp_player_start;
    DBFETCH(player)->exits = NOTHING;
    DBFETCH(player)->sp.player.pennies = tp_start_pennies;
    DBFETCH(player)->sp.player.password = NULL; // handle this last
    DBFETCH(player)->sp.player.curr_prog = NOTHING;
    DBFETCH(player)->sp.player.insert_mode = 0;

    /* link him to tp_player_start */
    PUSH(player, DBFETCH(tp_player_start)->contents);
    add_player(player);
    DBDIRTY(player);
    DBDIRTY(tp_player_start);
    if (hashed) {
        set_password_hash(player, password);
    } else {
        set_password(player, password);
    }

    return player;
}

dbref create_player(const char* name, const char* password)
{
    return create_player_internal(name, password, FALSE);
}

dbref create_player_hashed(const char* name, const char* password)
{
    return create_player_internal(name, password, TRUE);
}

void do_password(dbref player, const char* old, const char* newobj)
{
    if (!check_password(player, old)) {
        notify(player, "Sorry");
    } else if (!ok_password(newobj)) {
        notify(player, "Bad new password.");
    } else {
        set_password(player, newobj);
        notify(player, "Password changed.");
    }
}

void clear_players(void)
{
    kill_hash(player_list, PLAYER_HASH_SIZE, 0);
    return;
}

void add_player(dbref who)
{
    hash_data hd;

    hd.dbval = who;
    if (add_hash(NAME(who), hd, player_list, PLAYER_HASH_SIZE) == NULL) {
        panic("Out of memory");
    } else {
        return;
    }
}

// Assumes player is valid
int check_password(dbref player, const char* password)
{
    const char* p = DBFETCH(player)->sp.player.password; // Fetch the password

    // No password? Never true.
    if (!p) {
        return FALSE;
    }

    // Hash the password and compare hashes
    if (strcmp(crypt(password, p), p) == 0) {
        return TRUE;
    }

    return FALSE;
}

int ok_password_hash(const char* password)
{
    static const char alphabet[] = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";

    if (!password || strlen(password) != 60 || password[0] != '$' || password[1] != '2' || !strchr("aby", password[2]) || password[3] != '$' || password[4] != '1' || password[5] < '0' || password[5] > '2' || password[6] != '$' || strspn(password + 7, alphabet) != 53) {
        return FALSE;
    }

    /* Bcrypt's base64 encoding leaves unused bits in these two characters. */
    return strchr(".Oeu", password[28]) != NULL && strchr(".CGKOSWaeimquy26", password[59]) != NULL;
}

static void
store_password(dbref player, const char* password)
{
    const char* copy = alloc_string(password);

    if (DBFETCH(player)->sp.player.password) {
        free((void*)DBFETCH(player)->sp.player.password);
    }
    DBSTORE(player, sp.player.password, copy);
}

int set_password_hash(dbref player, const char* password)
{
    if (!ok_password_hash(password)) {
        return FALSE;
    }

    store_password(player, password);
    return TRUE;
}

// Assumes player is valid, assumes password has been checked by ok_password
void set_password(dbref player, const char* password)
{
    char entropy[16];
    char* newhash;
    int fd;

    // Get sone entropy
    fd = open("/dev/urandom", O_RDONLY);
    if (fd < 0) {
        printf("Can't open /dev/urandom\n");
        abort();
    };
    if (read(fd, entropy, sizeof(entropy)) != sizeof(entropy)) {
        printf("Not enough entropy in the universe.");
        abort();
    };
    close(fd);

    // Make the hash
    newhash = crypt(password, crypt_gensalt("$2a$", 12, entropy, sizeof(entropy)));

    store_password(player, newhash);
}

void delete_player(dbref who)
{
    int result;

    result = free_hash(NAME(who), player_list, PLAYER_HASH_SIZE);

    if (result) {
        int i;

        wall_wizards("## WARNING: Playername hashtable is inconsistent.  Rebuilding it.");
        clear_players();
        for (i = db_top; i-- > 0;) {
            if (Typeof(i) == TYPE_PLAYER) {
                add_player(i);
            }
        }
        result = free_hash(NAME(who), player_list, PLAYER_HASH_SIZE);
        if (result) {
            wall_wizards("## WARNING: Playername hashtable still inconsistent after rebuild.");
        }
    }

    return;
}
