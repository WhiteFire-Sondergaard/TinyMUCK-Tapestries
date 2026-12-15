(  
    lib-wfcommand 1.4.0
 
    This file is part of the MUF Globals by, Peter A Torkelson.
    Copyright 1993, 1994, 2004, 2023 Peter Torkelson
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
 
    You may contact the author by:
       e-mail:  wfire@fur.com
 
    NOTES:
 
    This library provides several different utility functions for
    handling helpfiles, command parsing and matching, and some misc
    utilities.
)
 
(-------------------------------------------------------------------)
(-------------------------------------------------------------------
 
  This library provides some basic functions to global type
  command MUF, such as cmd-hand. The functions it curently
  provides are:
 
  lib-command-help  [ d s -- ] Muti-subject help system for #help 
        commands.
  
  lib-command-parse [ s -- s s s ] Command to parse the command 
        line of the format: #<command> <arg1>=<arg2>.
 
  lib-command-parse-full [ s -- s s s s ] Command to parse the command 
        line of the format: #<command> <arg1>=<arg2>. 
        last string is arg1/arg2 unparsed.
 
  See docs below for further information.
  [ and yes, they were at one time individual macros. :]
  Also includes:
    PUBLIC wfl-inlist?
    PUBLIC wfl-npop
    PUBLIC wfl-padc
    PUBLIC wfl-rpadc
    PUBLIC wfl-sec-to-text
    PUBLIC wfl-text-to-sec
    PUBLIC wfl-list-strip
  
  No idea which version these were added in, but they were in 1.3.0
 
  Changes:
    1.4.0   Added lib-command-parse-full to include arg1=arg2 unparsed.
    1.3.0   Added partial command matching function. Added
               a number of utility functions:
               npop inlist? padc rpadc sec-to-text text-to-sec
    1.2.0    Fixed the command parser to return #<dbref>
               as an argument rather than a command.
    1.0.1    Added license notice and version numbering.
   
 -------------------------------------------------------------------)
(-------------------------------------------------------------------)
 
( times )
$def minute 60
$def hour 3600
$def day 86400
 
 
( gen-help.muf - 1991-23 WhiteFire                                  )
( Version 1.3.0 - 12-23-23  - lib-command-parse-full                )
( Version 1.2.0 - 1-13-93   - Update to use propdirs and "." props  )
( Version 1.1.0 - 10-1-92   - FB update                             )
( Version 1.0.0 - 10-17-91  - Initial                               )
(                                                                   )
( Parameters: lib-command-help [ d s -- ]                           )
(                                                                   )
( This function is desiged to provide a help system to just tie into)
( your program. You pass it the subject or a "" and the dbref of    )
( where to find the help, and it will look up that subject, and     )
( print it with a defined header and footer. All the text is stored )
( in property lists, they are:                                      )
(                                                                   )
( _help/default:<subject>       Subject to print out if a "" is     )
(                               given as the subject.               )
( _help/subject/<n>:<subject>   A list of subjects, one per line.   )
( _help/header/<n>:<text>       The text of the header.             )
( _help/footer/<n>:<text>       The text of the footer.             )
( _help/txt/<subject>/<n>:<text> The text for each of the subjects. )
(                                                                   )
( Lists may contain lines reading just "." that will come out as a  )
( blank line for use with @archive and other things that use @set   )
( wich does not allow " " as a property value.                      )
 
lvar    subject
lvar    hobj
 
: hgetprop  hobj @ swap getpropstr ;
 
: tell-me   
    dup strip "." stringcmp 0 =
    if
        pop " "
    then
    me @ swap notify 
;
 
: show-list-loop ( s i -- ) 
    over over intostr strcat hgetprop
    dup
    if
        subject @ "%subject" subst
        command @ "%command" subst
        
        tell-me
        1 +
        show-list-loop
    else
        pop pop pop
    then
;
 
: show-list ( d s -- ) 
    1 show-list-loop
;
 
: show-help ( -- ) 
    "_help/header/"                             show-list
    "_help/txt/" subject @ strcat "/" strcat    show-list
    "_help/footer/"                             show-list
;
 
: find-help ( s -- s ) 
    1
    begin
        "_help/subject/" over intostr strcat hgetprop
        dup
        if
            3 pick                      ( s i sx s )
            strlen                      ( s i sx i )
            over                        ( s i sx i sx )
            swap strcut pop             ( s i sx ~sx )
            4 pick                      ( s i sx ~sx s )
            stringcmp 0 =               ( s i sx i )
            if
                ( Found it )            ( s i sx )
                -3 rotate pop pop
                exit
            else
                ( Another? )
                pop
                1 +
            then
        else
            ( out of subjects and out of luck!)
            pop pop
            ""
            exit
        then
    repeat
;
 
: lib-help ( d s -- )
    
    swap hobj !
 
    ( get default subject.. )
    dup not
    if
        pop
        "_help/default" hgetprop
    then
    
    ( Check to see if its a valid help topic.. )
    dup find-help
    dup not 
    if
        pop
        " is not a valid topic." strcat tell-me
        pop
        exit
    else
        swap pop
    then
    
    subject !
    
    show-help
;
 
: lib-command-help
    lib-help
;
 
(-------------------------------------------------------------------)
(-------------------------------------------------------------------)
(
    cmd-command-parse [ s -- command arg1 arg2 ]
    cmd-command-parse-full [ s -- command arg1 arg2 <arg1 and 2 unparsed> ]
 
    This takes a command line in the format of:
 
    #<command> <arg1> = <arg2> 
 
    and returns the individual parts, or "" if for those parts
    that are not present. All are stripped of leading and trailing
    spaces.
)
lvar fullarg
: lib-command-parse-full ( s -- s1 s2 s3 s4 )
 
    strip
 
    ( null argument list )
    dup not
    if
        "" "" "" exit
    then
 
    ( *s1* if it starts with a # or a - strip off the option.. )
    dup "[-#][^0-9]*" smatch
    if
        dup " " instr
        dup
        if
            strcut 
            strip
            swap
            strip
        else
            pop
            ""
            swap
        then
        
        1 strcut swap pop (strip #/-)
    else
        ""
    then
    
    swap ( stack: s1 s )
 
    dup strip fullarg !
    
    ( *s3* Is there a =? )
    dup "=" instr
    dup
    if
        1 -
        strcut 
        1 strcut swap pop ( strip = )
        strip
        swap
    else
        pop
        ""
        swap
    then
    
    ( stack: s1 s3 s )
    
    ( *s2* Finish it.. )
    strip swap
 
    ( add s4 back )
    fullarg @
;
 
: lib-command-parse ( s -- s1 s2 s3 )
    lib-command-parse-full pop
;
 
(-------------------------------------------------------------------)
(-------------------------------------------------------------------)
 
( See if something is in a list. ) 
: wfl-inlist? ( s s -- i )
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
 
( pop off N items on the stack. )
: wfl-npop ( x1 .. xn n -- )
    dup
    if
        swap pop
        1 -
        wfl-npop
    else
        pop
    then
;
 
( Pad the end of a string to X characters using specified character. )
: wfl-padc ( s s i -- s )
    ( create append string )
"                                                                         "
    rot " " subst
    ( s i s )
    rot swap strcat
 
    ( cut it )
    swap strcut pop
;
 
( Pad the begining of a string to X characters using specified character. )
: wfl-rpadc ( s i -- s )
    ( create append string )
"                                                                         "
    rot " " subst
    ( s i s )
    rot strcat
 
    ( i s )
    dup strlen 3 rotate -
    strcut swap pop
;
 
( Takes time in seconds and makes it human readable. ) 
: wfl-sec-to-text ( i -- s )
    "" swap
 
    dup day / 
    dup
    if
        dup 1 > if " days " else " day " then
        swap intostr swap strcat
        rot swap strcat
        swap
    else
        pop
    then    
    day %
 
    dup hour / 
    dup
    if
        dup 1 > if " hours " else " hour " then
        swap intostr swap strcat
        rot swap strcat
        swap
    else
        pop
    then    
    hour %
 
    dup minute / 
    dup
    if
        dup 1 > if " minutes " else " minute " then
        swap intostr swap strcat
        rot swap strcat
        swap
    else
        pop
    then    
    minute %
 
    dup 
    if
        dup 1 > if " seconds " else " second " then
        swap intostr swap strcat
        strcat
    else
        pop
    then 
 
    strip
;
 
( Takes user inputed time period and turns it into seconds. ) 
: wfl-text-to-sec ( s -- i )
    strip tolower
 
    dup "[0-9]*" smatch not
    if
        0
        exit
    then
 
    dup atoi swap
 
    dup "*[0-9 ]d*" smatch
    if
        pop day * exit
    then
    
    dup "*[0-9 ]h*" smatch
    if
        pop hour * exit
    then
 
    dup "*[0-9 ]m*" smatch
    if
        pop minute * exit
    then
 
    pop
;
 
( strip dup spaces, trailing-leading spaces, etc. ) 
: wfl-list-strip ( s -- s )
    strip
 
    BEGIN
        dup "  " instr
        WHILE
 
        " " "  " subst
    REPEAT
;
 
(-------------------------------------------------------------------)
(-------------------------------------------------------------------)
 
( Takes a list of commands and determins which one matches the #command ) 
: lib-command-partial-match ( s s -- s )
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
 
(-------------------------------------------------------------------)
(-------------------------------------------------------------------)
 
( help stuff )
PUBLIC lib-command-help
PUBLIC lib-help
 
( command parsing )
PUBLIC lib-command-parse
PUBLIC lib-command-parse-full
PUBLIC lib-command-partial-match
 
( utility code )
PUBLIC wfl-inlist?
PUBLIC wfl-npop
PUBLIC wfl-padc
PUBLIC wfl-rpadc
PUBLIC wfl-sec-to-text
PUBLIC wfl-text-to-sec
PUBLIC wfl-list-strip
 
( test code, normaly safe to ignore. :)
: main
(    trig swap lib-help )
(    lib-command-parse
    rot "Command: #" swap strcat tell-me
    swap "Arg 1: " swap strcat tell-me
    "Arg 2: " swap strcat tell-me )
 
    ( trig swap lib-help )
    lib-command-parse-full
 
    4 rotate "CMD: " swap strcat .tell-me
    3 rotate "ARG1: " swap strcat .tell-me
    2 rotate "ARG2: " swap strcat .tell-me
    "FULLARG: " swap strcat .tell-me
;
