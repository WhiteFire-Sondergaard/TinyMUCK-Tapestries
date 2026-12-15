( ----------------------------------------------------------------- )
(
  @flag
  Set RP flags for players.
 
  Copyright 2023 Peter Torkelson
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
$def VERSION "1.0.0b1"
$def COPYRIGHT "Copyright 2023 by WhiteFire"
(
1.0.0  - first version
)
( ----------------------------------------------------------------- )
(
Properties:
 
  Zone/#0:
     _Zone/flags?:yes
     _Zone/flags/<flag-tag>/name:<verbose flag name>
     _Zone/flags/<flag-tag>/description:<description of flag>
 
  Player:
     ~RPFlag/default:<flag-tag>
     ~RPFlag/afk?:yes
     ~RPFLag/<zone-dbref>:<flag-tag>
 
Commands:
  <flag-tag> / #set - Set flag.
  <blank> / #show - Show flag.
  #list - List flags
  #verbose - Show flag with description.
  #clear - Clear current flag.
  #help
  #version
  #afk
 
* - To Do
 
TODO: 
   
)
( ----------------------------------------------------------------- $include )
$include $lib/wfcommand
$include $lib/zoneadmin
 
( ----------------------------------------------------------------- DEFS )
$define tell-me me @ swap notify $enddef
$define tell-room me @ location swap me @ swap notify_except $enddef
( DEBUG )
( $define setprop ":" swap strcat strcat swap unparseobj swap strcat "SETPROP: " swap strcat tell-me $enddef )
 
( ----------------------------------------------------------------- VARS )
( command line stuff )
lvar cmd-option
lvar cmd-arg1
lvar cmd-arg2
 
( zone )
lvar zone-dbref
lvar zone-title
lvar zone-exists
 
( ----------------------------------------------------------------- Utils )
: yes? ( s -- i )
    1 strcut pop "y" stringcmp not 
    if 
        1
    else 
        0 
    then
;
 
: load-zone ( d -- )
    ( Zone Info )
    zal-getzone zone-title ! zone-dbref !
    zone-dbref @ room?
    if
        zone-dbref @ "_Zone/flags?" getpropstr yes?
    else
        0
    then
    zone-exists !
;
 
: d-is-afk? ( d -- i )
    "~RPFlag/afk?" getpropstr yes?
;
 
: is-afk? ( -- i )
    me @ d-is-afk?
;
 
: d-get-flag ( -- s )
    dup d-is-afk?
    if
        pop "AFK" exit
    then
 
    zone-exists @
    if
        dup "~RPFlag/" zone-dbref @ intostr strcat getpropstr
        dup
        if
            swap pop exit
        then
        pop
    then
 
    "~RPFlag/default" getpropstr
    dup not
    if
        pop "---"
    then
;
 
: get-flag ( -- s )
    me @ d-get-flag
;
: have-flag? ( -- i )
    get-flag "---" stringcmp 0 = not
;
 
: get-flag-name ( s -- s ) 
    zone-exists @
    if
        "_Zone/flags/" over strcat "/name" strcat zone-dbref @ swap getpropstr
        ( flag name? )
        dup
        if
            swap pop
            exit
        else
            pop
        then
    then
 
    "_Zone/flags/" swap strcat "/name" strcat #0 swap getpropstr
;
 
: get-flag-desc ( s -- s ) 
    zone-exists @
    if
        "_Zone/flags/" over strcat "/description" strcat zone-dbref @ swap getpropstr
        ( flag name? )
        dup
        if
            swap pop
            exit
        else
            pop
        then
    then
 
    "_Zone/flags/" swap strcat "/description" strcat #0 swap getpropstr
;
 
: unparse-flag ( s -- s )
    dup " (" strcat swap get-flag-name strcat ")" strcat 
;
 
( ----------------------------------------------------------------- PUBLIC )
: flib-is-afk ( d -- i )
    dup load-zone
    d-is-afk?
;
 
: flib-get-flag ( d -- s )
    dup load-zone
    d-get-flag
;
 
: flib-get-flag-name ( d -- s )
    dup load-zone
    d-get-flag
    get-flag-desc
;
 
 
( ----------------------------------------------------------------- #list )
: do-list-room ( d -- )
    dup "_Zone/flags/" nextprop
    begin
        dup while
        ( d s )
        ( TAG - Name )
        over over "/name" strcat getpropstr
        " - " swap strcat
        over 12 strcut swap pop swap strcat
        "  " swap strcat
        tell-me
        ( Description )
        over over "/description" strcat getpropstr
        "    " swap strcat tell-me
        over swap nextprop
    repeat
    pop pop
;
: do-list
    "Command Not Implemented" tell-me
    zone-exists @
    if
        "Zone Specific Flags:" tell-me
        zone-dbref @ do-list-room
    then
    "Global Flags:" tell-me
    #0 do-list-room
    "done." tell-me
;
 
( ----------------------------------------------------------------- #clear )
: do-clear
    have-flag? not
    if
        "You have no role-play flag set." tell-me
        exit
    then
    zone-exists @
    if
        me @ "~RPFlag/" zone-dbref @ intostr strcat remove_prop
    then
    me @ "~RPFlag/default" remove_prop
    "Your role-play flag(s) have been cleared." tell-me
;
 
( ----------------------------------------------------------------- #set )
: do-set
    cmd-arg1 @ strip toupper cmd-arg1 !
    cmd-arg1 @ get-flag-name
    not
    if
        cmd-arg1 @ " is an unknown flag name." strcat tell-me
        exit
    then
 
    "Setting role-play flag to " cmd-arg1 @ unparse-flag strcat
 
    zone-exists @
    if
        me @ "~RPFlag/" zone-dbref @ intostr strcat cmd-arg1 @ setprop
        " for zone " strcat zone-title @ strcat "." strcat
 
    else
        me @ "~RPFlag/default" cmd-arg1 @ setprop
        "." strcat
    then
 
    tell-me
;
  
( ----------------------------------------------------------------- #show )
: do-show 
    is-afk?
    if
        "You are set AFK (Away From Keyboard)." tell-me
        exit
    then
    have-flag? not
    if
        "You have no role-play flag set." tell-me
    else
        "Your role-play flag is set to: " get-flag unparse-flag strcat 
            tell-me
    then
;
( ----------------------------------------------------------------- #verbose )
: do-verbose
    do-show
    is-afk? have-flag? not or
    if 
        exit
    then
    ">  " get-flag get-flag-desc strcat tell-me
;
  
( ----------------------------------------------------------------- #afk )
: do-afk
    is-afk?
    if
        me @ "~RPFlag/afk?" remove_prop
        "You are no longer AFK."
        have-flag?
        if 
            " You are set " strcat get-flag unparse-flag strcat 
        then
        tell-me
    else
        me @ "~RPFlag/afk?" "yes" setprop
        "You are now set AFK (Away From Keyboard)." tell-me
    then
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
    ( see if we are in a zone with flags )
    me @ load-zone
 
    (
    Parse command line
    )
    lib-command-parse ( #s1 s2=s4 )
    strip cmd-arg2 ! strip cmd-arg1 ! strip cmd-option !
 
    (
    if afk command and no # command, run afk
    )
    command @ "afk" stringcmp 0 = 
    command @ "@afk" stringcmp 0 = 
    or
    if
        "afk" cmd-option !
    then
 
    (
    No options, display your requests.
    ) 
    cmd-option @ not
    if
        cmd-arg1 @ not
        if
            do-show
        else
            do-set
        then
        exit
    then
  
    (
    Partial Matching
    )
    "list verbose clear set show help version afk" 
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
    cmd-option @ "list"         stringcmp 0 = if do-list exit then
    cmd-option @ "verbose"      stringcmp 0 = if do-verbose exit then
    cmd-option @ "clear"        stringcmp 0 = if do-clear exit then
    cmd-option @ "set"          stringcmp 0 = if do-set exit then
    ( cmd-option @ "global"       stringcmp 0 = if do-global exit then )
    cmd-option @ "show"         stringcmp 0 = if do-show exit then
    cmd-option @ "afk"          stringcmp 0 = if do-afk exit then
    cmd-option @ "help"         stringcmp 0 = if do-help exit then
    cmd-option @ "version"      stringcmp 0 = if do-version exit then
 
    "> \"#" cmd-option @ strcat
        "\" is an unknown command. Try \"" strcat
        COMMAND @ strcat
        " #help\" for help." strcat
        tell-me
;
 
( ----------------------------------------------------------------- MAIN )
: main
    as-command
;
 
( ----------------------------------------------------------------- PUBLIC PROPS )
PUBLIC flib-is-afk
PUBLIC flib-get-flag
PUBLIC flib-get-flag-name
