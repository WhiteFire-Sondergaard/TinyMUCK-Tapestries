(
 LIB-KESUSEFUL by kestrel@aye.net last updated 10/17/97
 
  This library contains a number of useful functions that are used in
  my programs plus one added for one muck ,though probably found on
  others as well.
 
  charPad - pads string1 with string2 up to integer length and putting
            spaces if string2 won't fit evenly
   [ s1 s2 i -- s ]
 
  lineFormat - formats string1 to integer length prefixing string2 for
               line after the first and .tells each line as its done,
               breaks at the last space / or - in string1 before
               integer length or at integer if none
   [ s1 s2 i -- ]
  stackShot  - produces a list of the stack when called, can be placed
               anywhere
   [ -- ]
 
  screenWidth - checks for a _prefs/screenwidth prop on caller, if
                found returns this unless its less then 40 then returns
                40. If not found returns 72.
                NOTE: the value returned by this should be stored in
                      a variable if its gonna get used a lot.
   [ -- i ]
 
  wizCheck - checks to see if caller is a wizard and not quelled, also
             checks for a P bit to make sure caller is a player as well
             returns 1 if true and 0 if false
   [ -- i ]
 
  All functions can be called by putting a . before the function name
  like the way a macro is called.
)
 
: charPad ( s1 s2 i -- s )
 
 3 pick strlen dup 3 pick > if 
   pop pop pop exit 
 then                                                   ( s1 s2 i1 i2 )
 - over strlen over over /  rot rot % 
 swap                                                   ( s1 s2 i1 i2 )
 BEGIN
   dup WHILE
   4 rotate 4 pick strcat 4 rotate 4 rotate 4 rotate
   1 -
 REPEAT pop swap pop                                          ( s1 i1 )
 BEGIN
   dup WHILE
   swap " " strcat swap
   1 -
 REPEAT pop                                                      ( s1 )
;
 
: lineFormat ( s1 s2 i -- )
 
 BEGIN
   3 pick strlen over > WHILE
   rot over 1 + strcut swap
   dup " " rinstr 4 pick 1 + = if
     3 pick strcut pop .tell 3 pick swap strcat
   else
     3 pick strcut rot strcat swap
     dup " " rinstr over "/" rinstr over over > if
       pop
     else
       swap pop
     then
     over "-" rinstr over over > if
       pop
     else
       swap pop
     then
     dup 0 = if
       pop 3 pick
     then
     dup 5 pick 10 - < if
       pop 3 pick
     then
     strcut swap .tell swap strcat 3 pick swap strcat
   then
   rot rot
 REPEAT
 pop pop .tell
;
 
: stackShot ( -- )
 
 depth "Depth: " over intostr strcat .tell
 dup not if pop exit then 0
 
 BEGIN
   1 + dup 2 + pick
   dup string? not if intostr then
   "   " 3 pick intostr strcat " : '" strcat
   swap strcat "'" strcat .tell
   over over =
 UNTIL pop pop
;
 
: screenWidth
 
 me @ "_prefs/screenwidth" getpropstr
 dup "" strcmp not if
   pop 72
 else
   atoi dup 40 < if 
     pop 40 
   then
 then
;
 
: wizCheck ( -- i )
 
 me @ dup player? dup not if exit then
 pop dup "quell" flag? dup if exit then
 pop "wizard" flag? 
;
PUBLIC charPad
PUBLIC lineFormat
PUBLIC stackShot
PUBLIC screenWidth
PUBLIC wizCheck
