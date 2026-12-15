( ----------------------------------------------------------------- )
(
  cmd-guild
  Allows users to manage guilds they own and/or who owns them.
 
  Copyright 2002 Peter Torkelson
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
$def VERSION "0.1.0 Beta 2"
$def COPYRIGHT "Copyright 2002 by WhiteFire"
(
0.1.0  - first version
)
( ----------------------------------------------------------------- )
(
)
( ----------------------------------------------------------------- $include )
$include $lib/wfcommand
 
( ----------------------------------------------------------------- DEFS )
$define tell-me me @ swap notify $enddef
 
( times )
$def minute 60
$def hour 3600
$def day 86400
 
( default guild name )
$def default-guild "Independent"
$def owner-guild   "Owned"
 
( where guild props are stored )
$def guild-prop-location #111113
 
( ----------------------------------------------------------------- VARS )
( command line stuff )
lvar cmd-option
lvar cmd-arg1
lvar cmd-arg2
 
( other goodies )
lvar current-guild
lvar current-rank
lvar current-player
lvar current-owner
lvar current-type
 
lvar guild-props
 
lvar temp
( ----------------------------------------------------------------- UTIL )
: npop ( x1 .. xn n -- )
    dup
    if
        swap pop
        1 -
        npop
    else
        pop
    then
;
 
: pad ( s i -- s )
    swap 
"                                                                         "
    strcat
    swap
    strcut pop
;
 
: pad-dash ( s i -- s )
    swap 
"-------------------------------------------------------------------------"
    strcat
    swap
    strcut pop
;
 
: pad-under ( s i -- s )
    swap 
"_________________________________________________________________________"
    strcat
    swap
    strcut pop
;
 
: rpad ( s i -- s )
    swap
 
"                                                                         "
    swap strcat
 
    ( i s )
    dup strlen 3 rotate -
    strcut swap pop
;
 
: list-strip ( s -- s )
    strip
 
    BEGIN
        dup "  " instr
        WHILE
 
        " " "  " subst
    REPEAT
;
 
: partial-command-match ( s s -- s )
    ( pad the front of both strings with a space )
    " " swap strcat
    swap
    " " swap strcat
    swap
 
    ( see if the command is in here )
    over over instr not
    if
        pop pop ""
        exit
    then
   
    ( see if there is more than one match ) 
    over over instr
    3 pick 3 pick rinstr
    = not
    if
        pop pop ""
        exit
    then
 
    ( extract the full version )
    over swap instr
    strcut swap pop
 
    dup " " instr
    dup
    if
        1 - strcut pop
    else
        pop
    then
;
 
: inlist? ( s s -- i )
    ( pad set )
    " " strcat " " swap strcat
    ( pad test string )
    swap
    " " strcat " " swap strcat
    ( test )
    instr
    ( make bool )
    not not
;
 
: inglist? ( s s -- i )
    ( pad set )
    "&" strcat "&" swap strcat
    ( pad test string )
    swap
    "&" strcat "&" swap strcat
    ( make copy )
    over over
    ( lowercase )
    tolower swap tolower swap
    ( test )
    instr
  
    ( return 0 if not ) 
    dup not
    if
        pop pop pop
        0 exit
    then
 
    ( extract the correct string )
    ( search-string list-string position )
    -3 rotate swap rot
    strcut swap pop
    swap strlen 2 - strcut pop
;
 
: fixup-prop
    current-rank @ "%rank" subst
    current-guild @ "%guild" subst
;
 
: remove_guildprop
    fixup-prop
    guild-props @ swap
    remove_prop
;
 
: getguildprop
    fixup-prop
    guild-props @ swap
    getpropstr
;
 
: setguildprop
    swap fixup-prop swap
    guild-props @ -3 rotate
    setprop
;
 
: pmatch-with-error
    dup .pmatch
 
    dup player? not
    if
        swap
        "> Can not find anyone by the name \"" swap strcat "\"" strcat
            tell-me
    else
        swap pop
    then
;
 
: get-player-guild-info
    current-player !
 
    current-player @ "~guild/guild" getpropstr current-guild !
    current-player @ "~guild/rank" getpropstr current-rank !
    current-player @ "~guild/type" getpropstr current-type !
 
    current-guild @
    if
        current-guild @ "#[0-9]*" smatch
        if
            current-guild @ 1 strcut swap pop
            atoi dbref
        
            dup player?
            if
                current-owner !
                owner-guild current-guild !
                1 exit
            then
        else
            current-guild @ "_guild/guild-list" getguildprop inglist?
            if
                #-1 current-owner !
                1 exit
            then
        then
    then
 
    0
;
 
( ----------------------------------------------------------------- #show )
: do-show
    cmd-arg1 @
    if
        cmd-arg1 @ pmatch-with-error
        dup player? not if pop exit then
    else
        me @
    then
 
    get-player-guild-info not
    if
        "> " current-player @ name strcat 
            " is not owned or in a guild." strcat tell-me
        exit
    then
 
    current-owner @ player?
    if
        "> " current-player @ name strcat " is owned by " strcat
            current-owner @ name strcat "." strcat tell-me
    else
        "> " current-player @ name strcat " is a member of: " strcat
            current-guild @ strcat " Guild - " strcat
            "_guild/%guild/desc" getguildprop strcat
            tell-me
        current-type @
        if
            "> " current-player @ name strcat
            current-type @ "Owner" stringcmp 0 =
            if
                " is the Guild Leader."
            else
                " is an Officer."
            then
            strcat
            tell-me
        then
    then
    "> " current-player @ name strcat "'s rank is: " strcat
        current-rank @ strcat " - " strcat
        "_guild/%guild/%rank/desc" getguildprop strcat
        tell-me
    current-player @ "~guild/note" getpropstr
    dup
    if
        current-owner @ if "> Owner's Notes: " else "> Guild Notes: " then
        swap strcat tell-me
    else
        pop
    then
;
 
( ----------------------------------------------------------------- #join )
: do-join
    me @ get-player-guild-info
    if
        "> You are already " 
            current-owner @ player? 
                if "owned." else "a member of a guild." then strcat
            tell-me
        exit
    then
 
    default-guild current-guild !
    "" current-rank !
    #-1 current-owner !
 
    cmd-arg1 @ strip 
    "_guild/%guild/rank-list" getguildprop
        inglist?
 
    dup not
    if
        "> " cmd-arg1 @ strip strcat " is an unknown rank in the guild " strcat
            default-guild strcat "." strcat
            tell-me
        exit
    then
 
    current-rank !
 
    me @ "~guild/guild" current-guild @ setprop
    me @ "~guild/rank" current-rank @ setprop
    
    "> You joined the " current-guild @ strcat " guild as a " strcat
        current-rank @ strcat "." strcat
    tell-me
;
 
( ----------------------------------------------------------------- #quit )
: do-quit
    me @ get-player-guild-info not
    if
        "> You are not part of a guild or owned." tell-me
        exit
    then
 
    me @ "~guild/guild" remove_prop
    me @ "~guild/rank" remove_prop
    me @ "~guild/note" remove_prop
 
    current-owner @ player?
    if
        "> You left the service of " current-owner @ name strcat
            "." strcat tell-me
    else
        "> You quit the " current-guild @ strcat
            " guild." strcat tell-me
    then
;
( ----------------------------------------------------------------- #info )
: do-info
    cmd-arg1 @ strip not
    if
        default-guild current-guild !
    else
        cmd-arg1 @ strip current-guild !
    then
    current-guild @ strip 
    "_guild/guild-list" getguildprop
        inglist?
 
    dup not
    if
        "> " current-guild @ strip strcat
            " is an unkwnon guild." strcat
            tell-me
        exit
    then
    current-guild !
    "> Information for guild " current-guild @ strcat "." strcat tell-me
    "_guild/%guild/leader" getguildprop 1 strcut swap pop atoi dbref
    dup player?
    if
        "> Leader: " swap name strcat "." strcat tell-me
    else
        pop
    then
    "> Description:" tell-me
    "_guild/%guild/desc" getguildprop tell-me
    "> Ranks:" tell-me
    
    "_guild/%guild/rank-list" getguildprop
    "&" explode
    BEGIN
        dup
        WHILE
        1 - swap
        dup current-rank !
        "_guild/%guild/%rank/desc" getguildprop
        " - " swap strcat strcat tell-me
        
    REPEAT
    pop
    "> Done." tell-me
;
 
( ----------------------------------------------------------------- #collar )
: do-enslave
    cmd-arg1 @ not
    cmd-arg2 @ not
    or
    if
        "> #enslave requires both a player and rank." tell-me
        "> Use #info " owner-guild strcat " to list ranks." strcat tell-me
        exit
    then
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info
    if
        "> Player is already owned or in a guild." tell-me
        exit
    then
    current-player @ awake? not
    if
        "> That player is not awake." tell-me
        exit
    then
    current-player @ me @ dbcmp 
    if
        "> That would be a paradox." tell-me
        exit
    then
    owner-guild current-guild !
   
    cmd-arg2 @ "_guild/%guild/rank-list" getguildprop inglist?
    dup not
    if
        pop
        "> " cmd-arg2 @ strcat " is not a valid rank for an owned slave."
            strcat tell-me
        "> Use #info " owner-guild strcat " to list ranks." strcat tell-me
        exit
    else
        current-rank !
    then
    current-player @ "~guild/invite/guild" getpropstr
    if
        "> That player has an outstanding request already." tell-me
        "> They need to #reject it before they can be given another." tell-me
        exit
    then
    current-player @ "~guild/invite/guild" me @ intostr "#" swap strcat setprop
    current-player @ "~guild/invite/who" me @ intostr "#" swap strcat setprop
    current-player @ "~guild/invite/rank" current-rank @ setprop
    "> Invited " current-player @ name strcat " to be your " strcat
        current-rank @ strcat "." strcat
        tell-me
    "> You have been invited by " me @ name strcat
        " to be their " strcat
        current-rank @ strcat "." strcat
        current-player @ swap notify
    "> You may use guild #accept to accept, or guild #reject to reject."
        current-player @ swap notify
;
( ----------------------------------------------------------------- #invite )
: do-invite
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    me @ "~guild/type" getprop not
    if
        "> You are not a guild leader or officer." tell-me
        exit
    then
    cmd-arg1 @ not
    cmd-arg2 @ not
    or
    if
        "> #invite requires both a player and rank." tell-me
        "> Use #info " current-guild @ strcat " to list ranks." strcat tell-me
        exit
    then
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info
    if
        "> Player is already owned or in a guild." tell-me
        exit
    then
    current-player @ awake? not
    if
        "> That player is not awake." tell-me
        exit
    then
    current-player @ me @ dbcmp 
    if
        "> That would be a paradox." tell-me
        exit
    then
    me @ "~guild/guild" getprop current-guild !
   
    cmd-arg2 @ "_guild/%guild/rank-list" getguildprop inglist?
    dup not
    if
        pop
        "> " cmd-arg2 @ strcat " is not a valid rank in your guild."
            strcat tell-me
        "> Use #info " current-guild strcat " to list ranks." strcat tell-me
        exit
    else
        current-rank !
    then
    current-player @ "~guild/invite/guild" getpropstr
    if
        "> That player has an outstanding request already." tell-me
        "> They need to #reject it before they can be given another." tell-me
        exit
    then
    current-player @ "~guild/invite/guild" current-guild @ setprop
    current-player @ "~guild/invite/who" me @ intostr "#" swap strcat setprop
    current-player @ "~guild/invite/rank" current-rank @ setprop
    "> Invited " current-player @ name strcat " to your guild as a " strcat
        current-rank @ strcat "." strcat
        tell-me
    "> You have been invited by " me @ name strcat
        " to the guild " strcat
        current-guild @ strcat
        " at the rank of " strcat
        current-rank @ strcat "." strcat
        current-player @ swap notify
    "> You may use guild #accept to accept, or guild #reject to reject."
        current-player @ swap notify
;
( ----------------------------------------------------------------- #reject )
: do-reject
    me @ current-player !
    current-player @ "~guild/invite/guild" getpropstr not
    if
        "> You have no request to reject." tell-me
        exit
    then
    "> You reject the request." tell-me
    ( grab a copy before we nuke the props )
    me @ "~guild/invite/who" getpropstr
    ( remove the props before the notify in case the dbref is busted. )
    me @ "~guild/invite/guild" remove_prop    
    me @ "~guild/invite/who" remove_prop    
    me @ "~guild/invite/rank" remove_prop    
    1 strcut swap pop atoi dbref
    "> " me @ name strcat " rejects your request." strcat notify
;
( ----------------------------------------------------------------- #reject )
: do-accept
    me @ current-player !
    current-player @ "~guild/invite/guild" getpropstr not
    if
        "> You have no request to accept." tell-me
        exit
    then
    "> You accept the request." tell-me
    me @ "~guild/invite/guild" getprop
    me @ swap "~guild/guild" swap setprop
    me @ "~guild/invite/rank" getprop
    me @ swap "~guild/rank" swap setprop
    me @ "~guild/invite/who" getpropstr 1 strcut swap pop atoi dbref
    me @ "~guild/invite/guild" remove_prop
    me @ "~guild/invite/who" remove_prop
    me @ "~guild/invite/rank" remove_prop
    "> " me @ name strcat " accepts your request." strcat notify
;
( ----------------------------------------------------------------- #disband )
: do-disband
    cmd-arg1 @ not
    if
        "> You must specify a player." tell-me
        exit
    then
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info not
    if
        "> Player is not owned or in a guild." tell-me
        exit
    then
    current-owner @
    if
        current-owner @ me @ dbcmp not
        if
            "> They are not your slave to disband." tell-me
            exit
        then
    else
        me @ "~guild/guild" getpropstr 
        current-guild @ 
        stringcmp 0 = not
        if
            "> You are not in the same guild." tell-me
            exit
        then
        me @ "~guild/type" getpropstr not
        if
            "> You are not a guild leader or officer." tell-me
            exit
        then
    then
    current-player @ "~guild/rank" remove_prop
    current-player @ "~guild/type" remove_prop
    current-player @ "~guild/guild" remove_prop
    current-player @ "~guild/note" remove_prop
    current-owner @
    if
        "> You have disbanded " current-player @ name strcat
            " from your service." strcat
            tell-me
        current-player @
        "> You have been disbanded from " current-owner @ name strcat
            "'s service." strcat
            notify
    else
        "> You have disbanded " current-player @ name strcat
            " from the guild." strcat
            tell-me
        current-player @
        "> You have been disbanded from the " current-guild @ strcat
            " guild by " strcat me @ name strcat "." strcat
            notify
    then
;
( -------------------------------------------------------------- #createguild )
: do-createguild
    me @ "w" flag? not
    if
        "> Your not a wizard." tell-me
        exit
    then
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info
    if
        "> Player is owned or in a guild." tell-me
        exit
    then
    cmd-arg2 @ strip current-guild !
    current-guild @ not
    if
        "> You must specify a new guild name." tell-me
        exit
    then    
    current-guild @ "*[^A-Za-z0-9 ]*" smatch
    if
        "> Invalid character in guild name." tell-me
        exit
    then
    current-guild @ "_guild/guild-list" getguildprop inglist?
    if
        "> Guild already exists." tell-me
        exit
    then
    "Guild Leader" current-rank !
    "_guild/%guild/owner" "#" current-player @ intostr strcat setguildprop
    "_guild/%guild/desc" "New Guild"  setguildprop
    "_guild/%guild/rank-list" current-rank @ setguildprop
    "_guild/%guild/%rank/desc" "New Guild Guild Leader" setguildprop
    current-player @ "~guild/guild" current-guild @ setprop
    current-player @ "~guild/rank" current-rank @ setprop
    current-player @ "~guild/type" "Owner" setprop
    "_guild/guild-list" getguildprop
    dup if "&" strcat then
    current-guild @ strcat "_guild/guild-list" swap setguildprop
    "> You created the guild " current-guild @ strcat
        " with the guild leader " strcat current-player @ name strcat
        "." strcat tell-me
    "> " me @ name strcat " has created the guild " strcat
        current-guild @ strcat " with you as the leader." strcat
        current-player @ swap notify
;
( ------------------------------------------------------------- #setguildinfo )
: do-setguildinfo
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ "Owner" stringcmp 0 = not
    if
        "> You are not the Guild Leader." tell-me
        exit
    then
    cmd-arg1 @ strip cmd-arg1 !
    cmd-arg1 @ not
    if
        "> You must provide a new guild description." tell-me
        exit
    then
    "_guild/%guild/desc" cmd-arg1 @ setguildprop
    "> You have set the guild description to: " cmd-arg1 @ strcat
        tell-me
;
( ------------------------------------------------------------- #setrankinfo )
: do-setrankinfo
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ "Owner" stringcmp 0 = not
    if
        "> You are not the Guild Leader." tell-me
        exit
    then
    cmd-arg1 @ "_guild/%guild/rank-list" getguildprop inglist? not
    if
        "> That is not a valid rank in your guild." tell-me
        exit
    then
    cmd-arg1 @ current-rank !
    cmd-arg2 @ strip cmd-arg2 !
    cmd-arg2 @ not
    if
        "> You must provide a new guild description." tell-me
        exit
    then
    "_guild/%guild/%rank/desc" cmd-arg2 @ setguildprop
    "> You have set the " current-rank @ strcat
        " rank to: " strcat cmd-arg2 @ strcat
        tell-me
;
( ------------------------------------------------------------- #rank )
: do-rank
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ not
    if
        "> You are not the Guild Leader or an officer." tell-me
        exit
    then
    cmd-arg2 @ "_guild/%guild/rank-list" getguildprop inglist?
    dup cmd-arg2 !
    not
    if
        "> That is not a valid rank in your guild." tell-me
        exit
    then
    current-guild @
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info not
    current-owner not
    or
    if
        "> Player is not in guild." tell-me
        exit
    then
    current-guild @ stringcmp 0 = not
    if
        "> Player is not in your guild." tell-me
        exit
    then
    cmd-arg2 @ current-rank !
    current-player @ "~guild/rank" current-rank @ setprop
    
    "> You changed " current-player @ name strcat
        "'s rank to " strcat current-rank @ strcat
        "." strcat tell-me
    "> " me @ name strcat " has changed your rank to " strcat
        current-rank @ strcat "." strcat
        current-player @ swap notify
;
( ------------------------------------------------------------- #[!]officer )
: do-officer
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ "Owner" stringcmp 0 = not
    if
        "> You are not the Guild Leader." tell-me
        exit
    then
    current-guild @
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    dup me @ dbcmp
    if
        pop
        "> Can't change yourself." tell-me
        exit
    then
    get-player-guild-info not
    current-owner not
    or
    if
        "> Player is not in guild." tell-me
        exit
    then
    current-guild @ stringcmp 0 = not
    if
        "> Player is not in your guild." tell-me
        exit
    then
    cmd-option @ "officer" stringcmp 0 =
    if
        current-player @ "~guild/type" "Officer" setprop
        "> " current-player @ name strcat " is now an officer." strcat
            tell-me
    else
        current-player @ "~guild/type" remove_prop
        "> " current-player @ name strcat " is no longer an officer." strcat
            tell-me
    then
;
( ------------------------------------------------------------- #createrank )
: do-createrank
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ "Owner" stringcmp 0 = not
    if
        "> You are not the Guild Leader." tell-me
        exit
    then
    cmd-arg1 @ current-rank !
    current-rank @ "_guild/%guild/rank-list" getguildprop inglist?
    if
        "> That rank already exists." tell-me
        exit
    then
    current-rank @ "*[^A-Za-z0-9 ]*" smatch
    if
        "> Invalid character in rank name." tell-me
        exit
    then
    cmd-arg2 @ strip cmd-arg2 !
    cmd-arg2 @ not
    if
        "> You must provide a new guild description." tell-me
        exit
    then
    "_guild/%guild/rank-list" getguildprop
    dup
    if
        "&" strcat
    then
    current-rank @ strcat
    "_guild/%guild/rank-list" swap setguildprop
    "_guild/%guild/%rank/desc" cmd-arg2 @ setguildprop
    "> You have created the " current-rank @ strcat
        " rank with the description: " strcat cmd-arg2 @ strcat
        tell-me
;
( ------------------------------------------------------------- #deleterank )
: do-deleterank
    me @ get-player-guild-info not
    current-owner @ player?
    or
    if
        "> You are not in a guild." tell-me
        exit
    then
    current-type @ "Owner" stringcmp 0 = not
    if
        "> You are not the Guild Leader." tell-me
        exit
    then
    cmd-arg1 @ current-rank !
    current-rank @ "_guild/%guild/rank-list" getguildprop inglist? not
    if
        "> That rank does not exists." tell-me
        exit
    then
    "_guild/%guild/rank-list" getguildprop
    "&" strcat "&" swap strcat
    "&"
    current-rank @
    "&" strcat "&" swap strcat
    subst
     
    1 strcut swap pop
    dup strlen 1 - strcut pop
    "_guild/%guild/rank-list" swap setguildprop
    "_guild/%guild/%rank/desc" remove_guildprop
    "> You have deleted the " current-rank @ strcat
        " rank." strcat
        tell-me
;
( ----------------------------------------------------------------- #note )
: do-note
    cmd-arg1 @ not
    if
        "> You must specify a player." tell-me
        exit
    then
    cmd-arg1 @ pmatch-with-error
    dup player? not if exit then
    
    get-player-guild-info not
    if
        "> Player is not owned or in a guild." tell-me
        exit
    then
    current-owner @
    if
        current-owner @ me @ dbcmp not
        if
            "> They are not your slave to describe." tell-me
            exit
        then
    else
        me @ current-player @ dbcmp
        current-guild @ default-guild stringcmp 0 =
        and not
        if
            me @ "~guild/guild" getpropstr 
            current-guild @ 
            stringcmp 0 = not
            if
                "> You are not in the same guild." tell-me
                exit
            then
            me @ "~guild/type" getpropstr not
            if
                "> You are not a guild leader or officer." tell-me
                exit
            then
        then
    then
    cmd-arg2 @ strip cmd-arg2 !
    cmd-arg2 @ not
    if
        current-player @ "~guild/note" remove_prop
        "> Note cleared." tell-me
        exit
    then
    current-owner @ not
    if
        cmd-arg2 @ " (By: " strcat me @ name strcat ")" strcat cmd-arg2 !
    then
    current-player @ "~guild/note" cmd-arg2 @ setprop
    "> Note on player " current-player @ name strcat " set to: " strcat
        cmd-arg2 @ strcat tell-me
;
( ------------------------------------------------------------- #list )
: do-list
    "> Guilds on the system:" tell-me
    "" temp !
    "_guild/guild-list" getguildprop
    "&" explode
    BEGIN
        dup
        WHILE
        1 - swap
        temp @ 
        dup
        if
            ", " strcat
        then
        swap strcat
        temp !
    REPEAT
    pop
    temp @ tell-me
    
    "> Done." tell-me
;
( ----------------------------------------------------------------- #help )
: do-help
    prog 
    cmd-arg1 @ 
(   if
        cmd-arg1 @
    else 
        default-help @
    then )
    lib-help
;
 
( ----------------------------------------------------------------- #version )
: do-version
    "> guild Version: " VERSION strcat " " strcat COPYRIGHT strcat
        tell-me
;
 
( ----------------------------------------------------------------- COMMAND )
: as-command
    (
    Parse command line
    )
    lib-command-parse ( #s1 s2=s4 )
    cmd-arg2 ! cmd-arg1 ! cmd-option !
 
    (
    Match partial option names
    )
    "show info enslave collar accept quit join setrankinfo setguildinfo createrank deleterank officer !officer createguild setrank invite eject status note"
    cmd-option @ partial-command-match
    dup
    if
        cmd-option !
    else
        pop
    then
 
    (
    No options, display list
    ) 
    cmd-option @ not
    if
        "help" cmd-option !
    then
 
    (
    Call apropriate command
    )
    cmd-option @ "note"           stringcmp 0 = if do-note exit then
    cmd-option @ "list"           stringcmp 0 = if do-list exit then
    cmd-option @ "deleterank"     stringcmp 0 = if do-deleterank exit then
    cmd-option @ "createrank"     stringcmp 0 = if do-createrank exit then
    cmd-option @ "officer"        stringcmp 0 = if do-officer exit then
    cmd-option @ "!officer"       stringcmp 0 = if do-officer exit then
    cmd-option @ "rank"           stringcmp 0 = if do-rank exit then
    cmd-option @ "setrankinfo"    stringcmp 0 = if do-setrankinfo exit then
    cmd-option @ "setguildinfo"   stringcmp 0 = if do-setguildinfo exit then
    cmd-option @ "createguild"    stringcmp 0 = if do-createguild exit then
    cmd-option @ "status"         stringcmp 0 = if do-show exit then
    cmd-option @ "show"           stringcmp 0 = if do-show exit then
    cmd-option @ "join"           stringcmp 0 = if do-join exit then
    cmd-option @ "quit"           stringcmp 0 = if do-quit exit then 
    cmd-option @ "info"           stringcmp 0 = if do-info exit then 
    cmd-option @ "collar"         stringcmp 0 = if do-enslave exit then 
    cmd-option @ "enslave"        stringcmp 0 = if do-enslave exit then 
    cmd-option @ "reject"         stringcmp 0 = if do-reject exit then 
    cmd-option @ "accept"         stringcmp 0 = if do-accept exit then 
    cmd-option @ "disband"        stringcmp 0 = if do-disband exit then 
    cmd-option @ "invite"         stringcmp 0 = if do-invite exit then 
    cmd-option @ "version"        stringcmp 0 = if do-version exit then
    cmd-option @ "help"           stringcmp 0 = if do-help exit then
 
    "> \"#" cmd-option @ strcat
        "\" is an unknown command. Try \"" strcat
        COMMAND @ strcat
        " #help\" for help." strcat
        tell-me
;
 
( ----------------------------------------------------------------- QUEUED )
: as-queued-event
    "> No queued event support at this time." tell-me
;
 
( ----------------------------------------------------------------- LIB )
: lib-setup
    "" current-rank !
    "" current-guild !
    #-1 current-player !
    guild-prop-location guild-props !
;
: guild-owner ( d -- d )
    lib-setup
    get-player-guild-info
    if
        current-owner @
    else
        ""
    then
;
: guild-rank ( d -- s )
    lib-setup
    get-player-guild-info
    if
        current-rank @
    else
        ""
    then
;
: guild-notes ( d -- s )
    lib-setup
    get-player-guild-info
    if
        current-player @ "~guild/note" getpropstr
    else
        ""
    then
;
: guild-name ( d -- s )
    lib-setup
    get-player-guild-info
    if
        current-owner @
        if
            current-owner @ name "'s" strcat
        else
            current-guild @
        then
    else
        ""
    then
;
PUBLIC guild-name
PUBLIC guild-rank
PUBLIC guild-notes
PUBLIC guild-owner
( ----------------------------------------------------------------- MPI )
: mpi-guild
    cmd-arg1 !
    "Not Implemented"
;
( ----------------------------------------------------------------- MAIN )
: main
    "" current-rank !
    "" current-guild !
    #-1 current-player !
    guild-prop-location guild-props !
    command @ "(MPI)" instr
    if
        ( MPI call )
        mpi-guild
        exit
    then
 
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
