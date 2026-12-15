( Sq-Funcs.muf  --  7/8/93  by Squirrelly )
(
    omsg-sub  { s -- s }
        Takes a standard o-message [such as on @osucc, @odrop, etc.],
        does pronoun-subbing, and puts the name in front, ready for
        displaying.
    mdisplay  { s -- }
    safecall  { xi ... x2 x1 d i -- }
)
 
: omsg-sub  ( s -- s )
    dup if ME @ swap pronoun_sub ME @ name " " strcat swap strcat then
;
 
( mdisplay  --  5/3/93  by Squirrelly )
(
    { s -- }
    Display a message, or pass it to a program if it's starts
    with an @-sign.  For use on things such as @succ and @fail
    messages.
 
    Format:  [@<nnnnn>] [<text or parameter>]
             [@$<name>] [<text or parameter>]
)
 
: mdisplay  ( s -- )
    dup "@" 1 strncmp if
        dup if .tell else pop then
    else
        1 strcut swap pop
        " " .split
        swap
        dup "$" 1 strncmp if atoi dbref else match then
        dup program? if 1 .safecall else pop .tell then
    then
;
 
( safecall.muf  --  5/3/93  by Squirrelly )
(
    { xi ... x2 x1 d i -- }
    A "stack safe" way to call another program.
    Will call the given program [d], passing it [i] parameters,
    then return to the program calling this one, with [i] number
    of parameters removed from the stack and only that many, or
    else abort if it can't.
)
 
lvar XDEPTH
lvar XME
lvar XLOC
lvar XTRIGGER
lvar XCOMMAND
 
: safecall  ( xi ... x2 x1 d i -- )
    dup 0 < if
        "Invalid count passed." abort
        exit
    then
    2 + depth swap -
    dup 0 < if
        "Insufficient parameters on stack to make call." abort
        exit
    then
    XDEPTH !
    ME @ XME ! LOC @ XLOC ! TRIGGER @ XTRIGGER ! COMMAND @ XCOMMAND !
    call
    XME @ ME ! XLOC @ LOC ! XTRIGGER @ TRIGGER ! XCOMMAND @ COMMAND !
    begin
        depth XDEPTH @ > while
        pop
    repeat
    depth XDEPTH @ < if
        "Called program used too many parameters!" abort
        exit
    then
;
 
( wizmatch.MAC  --  3/9/93  by Squirrelly )
 
: wizmatch  ( s -- d )
    dup not if pop "here" then
    dup "#[-0-9]*" smatch if
        1 strcut swap pop atoi dbref
        exit
    then
    dup "\\*?*" smatch if
        1 strcut swap pop .pmatch
        exit
    then
    match
;
 
(
    nl-repl  { s1 s2 -- s }
        Replaces all hard-coded new-line characters in s1 with
        string s2.
)
 
: nl-repl  ( s1 s2 -- s )
    prog "_nl" getpropstr subst
;
 
(
    nl  { -- s }
    Returns a new-line character such as produced by the MPI
    sequences of "{nl}" and "\r" and can then be used either for
    output or in such commands as 'explode' to process strings
    produced by 'parseprop' or from other means.
)
 
: nl  ( -- s )
    prog "_nl" getpropstr
;
 
public omsg-sub
public mdisplay
public safecall
public wizmatch
public nl-repl
public nl
 
