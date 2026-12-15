( ----------------------------------------------------------------- )
(
  @ZoneAdmin
  Allows builders to administrate their zones.
 
  Copyright 2004 Peter Torkelson
  SPDX-License-Identifier: MIT

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files, the "Software", to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
)
( ----------------------------------------------------------------- )
$def VERSION "1.0.0"
$def COPYRIGHT "Copyright 2004 by WhiteFire"
(
1.0.0  - first version
)
( ----------------------------------------------------------------- )
(
Properties:
 
  Zone:
     ~Zone/title: text
     ~Zone/subzones: yes|no|wiz|wiz-parent
     ~Zone/groups/<groupname>/title: test
     ~Zone/groups/<groupname>/players: dbref list
     ~Zone/groups/<groupname>/managed-groups: list-of-groups
     ~Zone/groups/<groupname>/staff-list: yes|no
     ~Zone/groups/<groupname>/admin: yes|no
     ~Zone/groups/<groupname>/sweep: yes|no
     ~Zone/groups/<groupname>/anon: yes|no
     ~Zone/groups/<groupname>/ban: yes|no|time-in-seconds
         - Only membership, not structure
 
     ~Zone/log#/<n>:<time_t>:<by dbref>:<text of action>
 
     ~Zone/ban/<dbref>-<created_t>:<start>:<duration|forever>:<by dbref>
         - Not actually managed by this program
 
Commands:
 
   #setup <parent room>=<zone title> - Create a Zone if possible.
   #info - Information about this Zone.
   #where - What zone are you in.
 
   #title <groupname>=<text> - Set a new title for group.
   #members <groupname>=<[!]player> [<[!]player> ...]
*  #managed <groupname>=<[!]group> [<[!]group> ...]
   #showgroup <groupname>
   #newgroup <groupname>
*  #removegroup <groupname>
   #admin <groupname>
   #!admin <groupname>
   #sweep <groupname>
   #!sweep <groupname>
   #anon <groupname>
   #!anon <groupname>
   #view <groupname>
   #!view <groupname>
   #ban <groupname>[=<timeperiod>]
   #!ban <groupname>
   #stafflist <groupname>
   #!stafflist <groupname>
 
*  #readlog [<timeperiod>] --- Moved to @zoneban
 
* - To Do
 
Lib Functions:
 
   zonelib-whatzone [ dbref -- dbref ]
 
TODO: 
   Managing other groups.
   Library functions.
   Logging.
   Permissions Checks.
   
)
( ----------------------------------------------------------------- $include )
$include $lib/wfcommand
 
( ----------------------------------------------------------------- DEFS )
$define tell-me me @ swap notify $enddef
$define tell-room me @ location swap me @ swap notify_except $enddef
$define zgprop "~Zone/Groups/" zg-name @ strcat "/" strcat swap strcat $enddef
 
$define NEED-ZONE
    me @ zone-find not if "You are not in a Zone." tell-me exit then
$enddef
 
$define NEED-ADMIN
    me @ zone-admin? not 
    if "You are not a admin for the " z-title @ strcat " zone." strcat tell-me exit then
$enddef
 
$define NEED-GROUP ( s -- )
    dup not
    if "You must specify a group." tell-me pop exit then
 
    dup zonegroup-read not
    if " is not a group in the " strcat z-title @ strcat " zone." strcat tell-me exit else pop then
$enddef
 
( ----------------------------------------------------------------- VARS )
( command line stuff )
lvar cmd-option
lvar cmd-arg1
lvar cmd-arg2
 
( zone info )
lvar z-dbref
lvar z-owner
 
lvar z-title
lvar z-subzones
lvar z-groups
 
( zone group info )
lvar zg-name
 
lvar zg-title
lvar zg-staff-list
lvar zg-players
lvar zg-admin
lvar zg-sweep
lvar zg-anon
lvar zg-ban
lvar zg-view
lvar zg-managed-groups
 
( Help System )
lvar command_name
 
( ----------------------------------------------------------------- Utils )
lvar aor-list
lvar aor-remove
lvar aor-add
lvar aor-error
: playerlist-add-or-remove ( error_msg remove_msg add_msg 
                             list player_string -- list )
    swap aor-list !
    swap aor-add !
    swap aor-remove !
    swap aor-error !
    
    " " explode
    BEGIN
        dup
        WHILE
 
        1 - swap
 
        ( check for blanks )
        strip dup not if pop CONTINUE then
 
        ( save a copy of the first character to check for "!" )
        dup 1 strcut pop swap
 
        ( Figure out if we need to strip the first character... )
        over "!" strcmp not if 1 strcut swap pop then
 
        ( figure out if it is a player )
        dup .pmatch dup player? not
        if 
            pop swap pop ( Toss useless stuff )
            aor-error @ swap "%name" subst
            "can not find player" "%error" subst
            tell-me
            CONTINUE
        then
 
        ( Remove the original string, now have dbref )
        swap pop
 
        ( Adding or removing? )
        swap "!" strcmp
        if
            ( add )
            "#" over intostr strcat 
            aor-list @ over wfl-inlist? not
            if
                aor-list @ " " strcat swap strcat aor-list !
                aor-add @ swap name "%name" subst tell-me
            else
                pop
                aor-error @ swap name "%name" subst 
                "player is already in the list" "%error" subst
                tell-me
            then
        else
            " #" over intostr strcat " " strcat
            " " aor-list @ " " strcat strcat
            swap "" swap subst
            strip
            aor-list !
            
            aor-remove @ swap name "%name" subst tell-me
        then
        
    REPEAT
    pop
    
    aor-list @ strip
;
 
lvar dest-str
: list-dbref-to-names ( s -- s )
    "" dest-str !
    " " explode
    BEGIN
        dup
        WHILE
 
        1 - swap
 
        1 strcut swap "#" stringcmp if pop CONTINUE then
        dup number? not if pop CONTINUE then
        atoi dbref
        dup ok? not if pop CONTINUE then
        dup player? not if pop CONTINUE then
        name
        " " swap strcat
        dest-str @ swap strcat dest-str !
 
    REPEAT
    pop
 
    dest-str @ strip
;
 
: yes-no? ( s -- s i )
    1 strcut pop
    dup "y" stringcmp not if pop "yes" 1 exit then
    "n" stringcmp not if pop "no" 1 exit then
    "" 0
;
 
: yes-no-time? ( s -- s i )
    dup yes-no? if swap pop 1 exit then
    pop
    dup number? not if pop "" 0 exit then
    wfl-text-to-sec
    dup 0 > not if pop "" 0 exit then
    intostr 1
;
 
( ----------------------------------------------------------------- GROUP )
: zonegroup-write ( -- )
 
    z-dbref @ "title" zgprop zg-title @ setprop
    z-dbref @ "players" zgprop zg-players @ setprop
    z-dbref @ "managed-groups" zgprop zg-managed-groups @ setprop
    z-dbref @ "staff-list" zgprop zg-staff-list @ setprop
    z-dbref @ "admin" zgprop zg-admin @ setprop
    z-dbref @ "sweep" zgprop zg-sweep @ setprop
    z-dbref @ "anon" zgprop zg-anon @ setprop
    z-dbref @ "ban" zgprop zg-ban @ setprop
    z-dbref @ "view" zgprop zg-view @ setprop
;
 
: zonegroup-read ( name -- ok? )
    zg-name !
 
    z-dbref @ "title" zgprop getpropstr dup not if pop 0 exit then
    zg-title !
    z-dbref @ "players" zgprop getpropstr zg-players !
    z-dbref @ "managed-groups" zgprop getpropstr zg-managed-groups !
    z-dbref @ "staff-list" zgprop getpropstr zg-staff-list !
    z-dbref @ "admin" zgprop getpropstr zg-admin !
    z-dbref @ "sweep" zgprop getpropstr zg-sweep  !
    z-dbref @ "anon" zgprop getpropstr zg-anon !
    z-dbref @ "ban" zgprop getpropstr zg-ban !
    z-dbref @ "view" zgprop getpropstr zg-view !
 
    1
;
 
: zonegroup-print ( -- )
    "-- " zg-name @ strcat " - Zone: " strcat z-title @ strcat " --"
        strcat tell-me
    "Member Title:    "   zg-title @ strcat tell-me
    "Zone Admin?      "   zg-admin @ strcat tell-me
    "May view logs?   "   zg-view @ strcat tell-me
    "Listed as Staff? "   zg-staff-list @ strcat tell-me
(    "Managed Groups:  "   zg-managed-groups @ strcat tell-me )
    "May Sweep?       "   zg-sweep @ strcat tell-me
    "May Ban?         "   zg-ban @ number? 
                          if 
                              zg-ban @ atoi wfl-sec-to-text "Upto " swap strcat 
                          else 
                              zg-ban @
                          then
                          strcat tell-me
    "Anonymously?     "   zg-anon @ strcat tell-me
    "Members:         " zg-players @ list-dbref-to-names strcat tell-me
;
 
( ----------------------------------------------------------------- ZONE )
: zone-read ( zone-dbref -- ok? )
    dup ok? not if pop 0 exit then
    dup room? not if pop 0 exit then
    dup "~Zone/title" getpropstr
    dup not if pop pop 0 exit then
    z-title !
    dup z-dbref !
    owner z-owner !
    z-dbref @ "~Zone/subzones" getpropstr z-subzones !
 
    "" z-groups !
 
    "~Zone/groups/"
    BEGIN
        z-dbref @ swap nextprop
        dup
        WHILE
 
        dup 13 strcut swap pop
        z-groups @ " " strcat swap strcat z-groups !
 
    REPEAT
    pop
 
    z-groups @ strip z-groups !
 
    1
;
 
lvar z-perm
lvar z-perm-prop
lvar z-perm-player
: zone-perm ( player perm_prop -- perm )
    z-perm-prop !
    intostr "#" swap strcat z-perm-player !
    "no" z-perm !
 
    z-groups @ " " explode
    BEGIN
        dup
        WHILE
 
        1 - swap
 
        "~Zone/Groups/" swap strcat "/" strcat
 
        ( is the player in this group )
        z-dbref @ over "players" strcat getpropstr
        z-perm-player @ swap wfl-inlist? not
        if pop CONTINUE then
 
        ( get the requested perm )
        z-dbref @ swap z-perm-prop @ strcat getpropstr
        ( Yes? )
        dup "yes" stringcmp not if z-perm ! CONTINUE then
 
        ( Number? )
        dup number? z-perm @ "no" stringcmp not and if z-perm ! CONTINUE then
 
        ( Nothing to do with a No, so drop it. )
        pop
 
    REPEAT
    pop
    z-perm @
;
 
: zone-admin? ( dbref? -- ok? )
    dup z-owner @ dbcmp if pop 1 exit then
    dup "Wizard" flag? if pop 1 exit then 
    dup "admin" zone-perm "yes" strcmp not if pop 1 exit then
    pop 0
;
 
: zone-write ( -- )
    z-dbref @ "~Zone/Title" z-title @ setprop
    z-dbref @ "~Zone/SubZones" z-subzones @ setprop
;
 
: zone-find ( start-dbref -- found? )
    dup room? not if location then
    "~Zone/title" envprop pop
    dup ok? not if pop 0 exit then
 
    zone-read
;
 
( ----------------------------------------------------------------- PUBLIC )
: zal-getzone ( dbref -- parent_dbref title_string )
    zone-find not if #-1 "" exit then
    z-dbref @ z-title @
;
 
: zal-getperms ( dbref_object dbref_player -- admin sweep ban anon )
    swap zone-find not if pop "no" "no" "no" "no" exit then
    1 pick "admin" zone-perm
    2 pick "sweep" zone-perm
    3 pick "ban" zone-perm
    4 rotate "anon" zone-perm
;
: zal-perm-admin ( dbref_object dbref_player -- perm )
    swap zone-find not if pop "no" exit then
    "admin" zone-perm
;
 
: zal-perm-sweep ( dbref_object dbref_player -- perm )
    swap zone-find not if pop "no" exit then
    "sweep" zone-perm
;
 
: zal-perm-ban ( dbref_object dbref_player -- perm )
    swap zone-find not if pop "no" exit then
    "ban" zone-perm
;
 
: zal-perm-anon ( dbref_object dbref_player -- perm )
    swap zone-find not if pop "no" exit then
    "anon" zone-perm
;
 
: zal-perm-view ( dbref_object dbref_player -- perm )
    swap zone-find not if pop "no" exit then
    "view" zone-perm
;
 
( ----------------------------------------------------------------- #setup )
lvar target
: do-setup
    cmd-arg1 @ match
 
    dup #-1 dbcmp if 
        "Could not find " cmd-arg1 @ strcat "." strcat tell-me exit
    then
    dup #-2 dbcmp if 
        "I don't know which " cmd-arg1 @ strcat " you mean." strcat tell-me exit
    then
    dup #-3 dbcmp if 
        "You can name create a zone with HOME." strcat tell-me exit
    then
    dup room? not if 
        name " is not a room." strcat tell-me exit
    then
    me @ over controls me @ "Wizard" flag? or  not if 
        name " is not controled by you." strcat tell-me exit
    then
 
    ( Ok, the target is good... )
    target !
 
    target @ zone-find not
    if
        target @ unparseobj " is not in a zone." strcat tell-me exit
    then
 
    target @ z-dbref @ dbcmp
    if
        target @ unparseobj " is already a zone." strcat tell-me exit
    then
 
    z-subzones @ "yes wiz wiz-parent" wfl-inlist? 
    me @ "Wizard" flag? or
    not
    if
        "Zone " z-title @ strcat " does not allow subzones." strcat 
          tell-me exit
    then
 
    z-subzones @ "wiz" stringcmp not 
    me @ "Wizard" flag? not
    and
    if
        "Zone " z-title @ strcat 
          " only allows wizards to make subzones." strcat 
          tell-me exit
    then
 
    z-subzones @ "wiz-parent" stringcmp not
    me @ "Wizard" flag? not
    and
    if
        target @ location owner "Wizard" flag? not
        if
            "Zone " z-title @ strcat 
              " requires zone parent to be owned by a wizard." strcat 
              tell-me exit
        then
    then
 
    cmd-arg2 @ strip cmd-arg2 !
    cmd-arg2 @ not
    if
        "You must specify a zone name." tell-me exit
    then
 
    target @ z-dbref !
    cmd-arg2 @ z-title !
    "no" z-subzones !
    "" z-groups !
    target @ owner z-owner !
 
    zone-write
 
    z-dbref @ unparseobj " is now the parent of the \"" strcat
        z-title @ strcat "\" zone." strcat tell-me
 
    ( Create default groups here... )
;
 
( ----------------------------------------------------------------- #newgroup )
: do-newgroup
    NEED-ZONE
    NEED-ADMIN 
 
    cmd-arg1 @ not if "You must supply a group name." tell-me exit then
    cmd-arg2 @ not if "You must supply a group member title." tell-me exit then
 
    cmd-arg1 @ z-groups @ wfl-inlist?
    if "That group already exists." tell-me exit then
 
    cmd-arg1 @ zg-name !
    cmd-arg2 @ zg-title !
    "no" zg-staff-list !
    "" zg-players !
    "no" zg-admin !
    "no" zg-sweep !
    "no" zg-anon !
    "no" zg-ban !
    "no" zg-view !
    "" zg-managed-groups !
 
    zonegroup-write 
 
    "Group " zg-name @ strcat " created in zone " strcat z-title @ strcat
        " with the member title " strcat zg-title @ strcat "." strcat tell-me
;
 
( ----------------------------------------------------------------- #showgroup )
: do-showgroup
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    zonegroup-print 
;
 
( 26 yy )
( ----------------------------------------------------------------- #admin )
: do-admin
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "yes" zg-admin !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may administrate the zone." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #!admin )
: do-not-admin
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-admin !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may not administrate the zone." strcat
        tell-me
;
 
( ---------------------------------------------------------------- #stafflist )
: do-stafflist
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "yes" zg-staff-list !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " are displayed in the staff list." strcat
        tell-me
;
 
( --------------------------------------------------------------- #!stafflist )
: do-not-stafflist
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-staff-list !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " are not displayed in the staff list." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #anon )
: do-anon
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "yes" zg-anon !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may perform sweeps and bans anonymously." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #!anon )
: do-not-anon
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-anon !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may not perform sweeps and bans anonymously." strcat
        tell-me
;
( ----------------------------------------------------------------- #view )
: do-view
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "yes" zg-view !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may view the logs." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #!view )
: do-not-view
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-view !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may not view the logs." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #sweep )
: do-sweep
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "yes" zg-sweep !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may sweep users from the zone." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #!sweep )
: do-not-sweep
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-sweep !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may not sweep users from the zone." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #admin )
: do-ban
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
    "yes" 
    cmd-arg2 @
    if
        cmd-arg2 @ 1 strcut pop "[0-9]" smatch
        if 
            pop cmd-arg2 @ wfl-text-to-sec intostr
        then
    then
    zg-ban !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may ban users " strcat
        zg-ban @ number?
        if
            "for upto " strcat zg-ban @ atoi wfl-sec-to-text strcat " " strcat
        then 
        "from this zone." strcat tell-me
;
 
( ----------------------------------------------------------------- #!admin )
: do-not-ban
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    "no" zg-ban !
    zonegroup-write
 
    "Zone group " zg-name @ strcat " may not ban users from this zone." strcat
        tell-me
;
 
( ----------------------------------------------------------------- #where )
: do-where
    NEED-ZONE
 
    "You are in the " z-title @ strcat " zone owned by " strcat
        z-owner @ name strcat "." strcat tell-me
;
 
( ----------------------------------------------------------------- #info )
: do-info
    NEED-ZONE
    NEED-ADMIN 
 
    "-- " z-title @ strcat " --" strcat tell-me
    "Parent Room:    " z-dbref @ unparseobj strcat tell-me
    "Owner:          " z-owner @ unparseobj strcat tell-me
    "Subzones Types: " z-subzones @ strcat tell-me
    "Groups:         " z-groups @ strcat tell-me
;
 
( ----------------------------------------------------------------- #title )
: do-title
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    cmd-arg2 @ not if "You need to specify a new title." tell-me exit then
 
    cmd-arg2 @ zg-title !
 
    zonegroup-write
 
    "Title for group " zg-name @ strcat " has been changed to " strcat
        zg-title @ strcat tell-me
;
 
( ----------------------------------------------------------------- #members )
: do-members
    NEED-ZONE
    NEED-ADMIN 
    cmd-arg1 @ NEED-GROUP
 
    cmd-arg2 @ not if "You must specify people to add or remove." tell-me then
 
    "%name: %error"
    "%name: Removed from group " zg-name @ strcat "." strcat
    "%name: Added to group " zg-name @ strcat "." strcat
    zg-players @
    cmd-arg2 @
    playerlist-add-or-remove
 
    zg-players !
 
    zonegroup-write
    "Done." tell-me
;
 
( -------------------------------------------------------------- #playerinfo )
: do-playerinfo
    NEED-ZONE
    NEED-ADMIN 
 
    cmd-arg1 @ .pmatch
    dup player? not if "I do not know who you mean." tell-me exit then
 
    cmd-arg1 !
 
    "-- " cmd-arg1 @ name strcat " --" strcat tell-me
    "Zone Admin:     " cmd-arg1 @ "admin" zone-perm strcat tell-me
    "Able to Sweep:  " cmd-arg1 @ "sweep" zone-perm strcat tell-me
    "Able to Ban:    " cmd-arg1 @ "ban" zone-perm 
        dup number? if atoi wfl-sec-to-text then strcat tell-me
    "Anon Sweep/Ban: " cmd-arg1 @ "anon" zone-perm strcat tell-me
    "View Logs:      " cmd-arg1 @ "view" zone-perm strcat tell-me
;
 
( ----------------------------------------------------------------- # )
( : do-
    "Command Not Implemented" tell-me
; )
 
( ----------------------------------------------------------------- #help )
: do-help
    prog cmd-arg1 @ lib-help
;
 
( ----------------------------------------------------------------- #version )
: do-version
    "Version: " VERSION strcat " " strcat COPYRIGHT strcat tell-me
;
 
( ----------------------------------------------------------------- COMMAND )
: as-command
    (
    Parse command line
    )
    lib-command-parse ( #s1 s2=s4 )
    strip cmd-arg2 ! strip cmd-arg1 ! strip cmd-option !
 
    (
    No options, display your requests.
    ) 
    cmd-option @ not
    if
        "where" cmd-option !
    then
 
    (
    Partial Matching
    )
    "setup list stafflist !stafflist showgroup newgroup removegroup "
    "admin !admin sweep !sweep anon !anon ban !ban log readlog " strcat
    "info members playerinfo" strcat
    cmd-option @ lib-command-partial-match
    dup
    if  
        cmd-option !
    else
        pop
    then
 
    (
    Call apropriate command
    )
    cmd-option @ "help"        stringcmp 0 = if do-help exit then
    cmd-option @ "version"     stringcmp 0 = if do-version exit then
 
    cmd-option @ "setup"       stringcmp 0 = if do-setup exit then
    cmd-option @ "info"        stringcmp 0 = if do-info exit then
 
    cmd-option @ "playerinfo"  stringcmp 0 = if do-playerinfo exit then
 
    cmd-option @ "showgroup"   stringcmp 0 = if do-showgroup exit then
    cmd-option @ "title"       stringcmp 0 = if do-title exit then
    cmd-option @ "members"     stringcmp 0 = if do-members exit then
    cmd-option @ "where"       stringcmp 0 = if do-where exit then
    cmd-option @ "newgroup"    stringcmp 0 = if do-newgroup exit then
    cmd-option @ "admin"       stringcmp 0 = if do-admin exit then
    cmd-option @ "!admin"      stringcmp 0 = if do-not-admin exit then
    cmd-option @ "anon"        stringcmp 0 = if do-anon exit then
    cmd-option @ "!anon"       stringcmp 0 = if do-not-anon exit then
    cmd-option @ "view"        stringcmp 0 = if do-view exit then
    cmd-option @ "!view"       stringcmp 0 = if do-not-view exit then
    cmd-option @ "stafflist"   stringcmp 0 = if do-stafflist exit then
    cmd-option @ "!stafflist"  stringcmp 0 = if do-not-stafflist exit then
    cmd-option @ "sweep"       stringcmp 0 = if do-sweep exit then
    cmd-option @ "!sweep"      stringcmp 0 = if do-not-sweep exit then
    cmd-option @ "ban"         stringcmp 0 = if do-ban exit then
    cmd-option @ "!ban"        stringcmp 0 = if do-not-ban exit then
 
    "> \"#" cmd-option @ strcat
        "\" is an unknown command. Try \"" strcat
        COMMAND @ strcat
        " #help\" for help." strcat
        tell-me
;
 
( ----------------------------------------------------------------- QUEUED )
: as-queued-event
    "No queued event support in this program." tell-me
;
 
( ----------------------------------------------------------------- MAIN )
: main
    trigger @ exit? not
    if
        as-queued-event
        exit
    then
 
    trigger @ getlink prog dbcmp not
    if
        as-queued-event
        exit
    then
 
    as-command
;
( ----------------------------------------------------------------- PUBLIC )
PUBLIC zal-getzone
PUBLIC zal-getperms
PUBLIC zal-perm-admin 
PUBLIC zal-perm-ban 
PUBLIC zal-perm-anon 
PUBLIC zal-perm-sweep 
PUBLIC zal-perm-view 
